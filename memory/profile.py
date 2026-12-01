"""用户画像。

把一个人散落在几十条记忆里的东西压成一段「我对 TA 的认识」。
不是简单摘要：关键词数量跟着好感度走——关系越近，值得记住的细节越多。

三道关：总开关 → 黑名单/白名单 → 好感度门槛与概率。哪一关不过都不生成。
"""

from __future__ import annotations

import json
import random
import time
from typing import Any

from astrbot.api import logger
from ..core import clock
from ..core.memory_guard import memory_work
from ..core.exc import exc_brief

PROMPT = """你在整理对一个人（{name}）的认识。下面是从长期记忆里挑出来的条目，按重要程度排过序。

请输出 JSON，不要输出其他文字：
{"summary":"3~5 句话的第一人称认识","keywords":["词"],"fields":{"称呼":"","在意的事":"","雷点":"","日常规律":"","承诺未兑现":"","近况":"","关系标记":""},"custom_fields":{custom_fields_example}}

custom_fields 只填下面列出的板块，key 必须原样照抄，不许自己新增：
{sections}

规则：
1. 只写有依据的，不要推测性格标签，不要编
2. summary 用第一人称，像心里的判断，不要分条列点
3. keywords 最多 {k} 个，越具体越好（地点、人名、口味、时间点都算）
4. fields 里没有依据的字段留空字符串，不要填「未知」
5. 每条不超过 60 字
6. custom_fields 每格不超过 500 字，没依据就留空，不许自己加 key
7. 这次的新证据和老画像冲突时按新的写；没有新证据的部分保留原来的判断，别清空

老画像（可能为空）：
{previous}

记忆：
{atoms}
"""

FIELDS = ["称呼", "在意的事", "雷点", "日常规律", "承诺未兑现", "近况", "关系标记"]

# 内置板块：由代码提供，不入库。
# 为什么不入库：升级时如果重建定义库，会把人改过的标题覆盖掉。
# 内置的稳定，自定义的才存 mem_profile_section。
BUILTIN_SECTIONS = [
    {"key": "basic", "title": "基本认识", "source": "profile",
     "prompt_hint": "这个人是谁、做什么的、怎么称呼", "order": 10},
    {"key": "cares", "title": "在意的事", "source": "profile",
     "prompt_hint": "反复提起、明显在乎的事", "order": 20},
    {"key": "taboo", "title": "雷点", "source": "profile",
     "prompt_hint": "提过会不高兴、明确拒绝的事", "order": 30},
    {"key": "recent", "title": "近况", "source": "profile",
     "prompt_hint": "最近在做什么，只看最近的记忆", "order": 40},
    {"key": "judgement", "title": "心里的判断", "source": "reflect",
     "prompt_hint": "", "order": 50},
    {"key": "relation", "title": "关系", "source": "relation",
     "prompt_hint": "", "order": 60},
]


class ProfileBook:
    def __init__(self, plugin: Any, subject_book: Any, affinity: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self.store = plugin.store
        self.subjects = subject_book
        self.affinity = affinity

    # ------------------------------------------------------------ 开关
    def enabled(self) -> bool:
        try:
            return bool(self.config.bool("memory.user_profile.enabled", True))
        except Exception:
            return True

    def whitelist_enabled(self) -> bool:
        try:
            return bool(self.config.bool("memory.user_profile.whitelist_enabled", False))
        except Exception:
            return False

    def whitelist(self) -> list[str]:
        return [str(x).strip() for x in self.config.list("memory.user_profile.whitelist", []) if str(x).strip()]

    def blocklist(self) -> list[str]:
        return [str(x).strip() for x in self.config.list("memory.user_profile.blocklist", []) if str(x).strip()]

    def min_stage(self) -> int:
        try:
            return max(0, min(5, self.config.int("memory.user_profile.min_stage", 2)))
        except Exception:
            return 2

    def max_keywords(self) -> int:
        try:
            return max(4, min(60, self.config.int("memory.user_profile.max_keywords", 32)))
        except Exception:
            return 32

    def ignore_relation_threshold(self) -> bool:
        """手标了关系的人要不要免门槛。默认关。"""
        try:
            return bool(self.config.bool("memory.user_profile.min_stage_ignore_relation", False))
        except Exception:
            return False

    def update_interval_hours(self) -> int:
        try:
            return max(1, min(720, self.config.int("memory.user_profile.update_interval_hours", 24)))
        except Exception:
            return 24

    def update_max_per_round(self) -> int:
        try:
            return max(1, min(50, self.config.int("memory.user_profile.update_max_per_round", 5)))
        except Exception:
            return 5

    def max_profiles(self) -> int:
        try:
            return max(1, min(500, self.config.int("memory.user_profile.max_profiles", 30)))
        except Exception:
            return 30

    def sections(self) -> list[dict[str, Any]]:
        """内置板块定义。自定义板块存在 mem_profile_section 表里，由接口层去查。"""
        return [dict(item, builtin=True) for item in BUILTIN_SECTIONS]

    async def custom_sections(self, only_enabled: bool = True) -> list[dict[str, Any]]:
        """自定义板块定义。

        只有 source='profile' 的板块让模型填；reflect / relation / manual
        是别的来源，模型不该动它们。
        """
        sql = (
            "SELECT section_key, title, prompt_hint, source, sort_order, enabled "
            "FROM mem_profile_section WHERE persona_id=?"
        )
        if only_enabled:
            sql += " AND enabled=1"
        sql += " ORDER BY sort_order ASC, created_at ASC"
        try:
            rows = await self.store.fetch_all(sql, (self.config.persona_id,))
        except Exception as exc:
            logger.debug(f"[congling] 读自定义板块失败: {exc_brief(exc)}")
            return []
        out: list[dict[str, Any]] = []
        for row in rows:
            key = str(row.get("section_key") or "").strip()
            if not key:
                continue
            out.append({
                "key": key,
                "title": str(row.get("title") or key),
                "prompt_hint": str(row.get("prompt_hint") or ""),
                "source": str(row.get("source") or "profile"),
                "order": int(row.get("sort_order") or 0),
                "enabled": int(row.get("enabled") or 0),
                "builtin": False,
            })
        return out

    def max_custom_sections(self) -> int:
        try:
            return max(1, min(40, self.config.int("memory.user_profile.max_custom_sections", 12)))
        except Exception:
            return 12

    async def has_relation(self, subject_key: str) -> bool:
        """这个人有没有被手动标过关系。"""
        rels = getattr(getattr(self.plugin, "memory", None), "relations", None)
        if rels is None:
            return False
        try:
            return bool((await rels.get(subject_key)).get("exists"))
        except Exception:
            return False

    async def is_due(self, subject_key: str) -> bool:
        """这个人的画像该更新了吗。

        没有画像 → 该建；有画像 → 看距上次更新够不够久。
        不这么判断的话，自动轮询每次都会把所有人重算一遍。
        """
        key = str(subject_key or "").strip()
        if not key:
            return False
        try:
            row = await self.store.fetch_one(
                "SELECT updated_at FROM mem_profile WHERE persona_id=? AND subject_key=?",
                (self.config.persona_id, key),
            )
        except Exception:
            return True
        if not row:
            return True
        last = int(row.get("updated_at") or 0)
        if last <= 0:
            return True
        return (int(time.time()) - last) >= self.update_interval_hours() * 3600

    async def allowed(
        self,
        subject_key: str,
        *,
        roll: bool = True,
        stage: int | None = None,
        ignore_threshold: bool = False,
    ) -> tuple[bool, str]:
        key = str(subject_key or "").strip()
        if not key:
            return False, "空主体"
        if not self.enabled():
            return False, "画像总开关关着"
        if key in self.blocklist():
            return False, "在不再构建名单里"
        if self.whitelist_enabled() and key not in self.whitelist():
            return False, "不在白名单"
        if stage is None:
            stage = await self.affinity.stage(key)
        if stage < self.min_stage():
            # 两条豁免：调用方显式要求（一键补生成点「强制执行」），
            # 或者配置里允许「手标了关系的人免门槛」。默认都不开。
            bypass = ignore_threshold or (
                self.ignore_relation_threshold() and await self.has_relation(key)
            )
            if not bypass:
                return False, f"好感度只到 {self.affinity.stage_name(stage)}，没到门槛"
        if roll:
            chance = min(1.0, 0.15 + 0.15 * stage)
            if random.random() > chance:
                return False, "这次没掷中"
        return True, ""

    # ------------------------------------------------------------ 生成
    @memory_work
    async def build(
        self, subject_key: str, *, force: bool = False, ignore_threshold: bool = False
    ) -> dict[str, Any]:
        key = str(subject_key or "").strip()
        stage = await self.affinity.stage(key)
        ok, reason = await self.allowed(
            key, roll=not force, stage=stage, ignore_threshold=ignore_threshold
        )
        if not ok:
            return {"ok": False, "reason": reason}

        # 画像吃 recent_weighted：近一周的记忆会被抬到前面，
        # 免得「三个月前的高等级记忆」永远压着「昨天刚发生的事」。
        atoms = await self.subjects.atoms_of(key, limit=120, order="recent_weighted")
        if len(atoms) < 3:
            return {"ok": False, "reason": "记忆太少，还画不出什么"}

        provider = self._provider()
        if provider is None:
            return {"ok": False, "reason": "没有可用的模型"}

        limit = min(self.max_keywords(), 8 + stage * 4)
        body = "\n".join(f"- {str(a.get('text') or '')[:120]}" for a in atoms[:60])
        name = await self.subjects.display_name(key)

        # 自定义板块：只取让模型填的那几类
        custom_defs = [
            s for s in await self.custom_sections() if s.get("source") == "profile"
        ][: self.max_custom_sections()]
        if custom_defs:
            sections_desc = "\n".join(
                f'- key="{s["key"]}"，标题「{s["title"]}」：'
                f'{s["prompt_hint"] or "（没写提示，按标题理解）"}'
                for s in custom_defs
            )
            cf_example = json.dumps({s["key"]: "" for s in custom_defs}, ensure_ascii=False)
        else:
            sections_desc = "（这次没有自定义板块，custom_fields 返回空对象 {}）"
            cf_example = "{}"

        # 把老画像一起喂进去：不给的话模型每轮都从零写，
        # 你手改过的内容会被它顺手抹掉。
        old = await self.get(key)
        prev_bits: list[str] = []
        if old.get("exists"):
            if str(old.get("summary") or "").strip():
                prev_bits.append("总评：" + str(old["summary"])[:300])
            for fk, fv in (old.get("fields") or {}).items():
                if str(fv or "").strip():
                    prev_bits.append(f"{fk}：{str(fv)[:120]}")
            for ck, cv in (old.get("custom_fields") or {}).items():
                if str(cv or "").strip():
                    prev_bits.append(f"{ck}：{str(cv)[:200]}")
        previous = "\n".join(prev_bits)[:1500] or "（还没有画像，这是第一次）"

        prompt = (
            PROMPT.replace("{name}", name)
            .replace("{k}", str(limit))
            .replace("{sections}", sections_desc)
            .replace("{custom_fields_example}", cf_example)
            .replace("{previous}", previous)
            .replace("{atoms}", body[:6000])
        )
        try:
            resp = await provider.text_chat(prompt=prompt, contexts=[])
            raw = str(getattr(resp, "completion_text", "") or "")
        except Exception as exc:
            logger.warning(f"[congling] 画像生成失败: {exc_brief(exc)}")
            return {"ok": False, "reason": "模型调用失败"}

        data = self._parse(raw)
        if not data:
            return {"ok": False, "reason": "模型返回的不是 JSON"}

        summary = str(data.get("summary") or "").strip()[:600]
        keywords = [str(x)[:20] for x in (data.get("keywords") or []) if str(x).strip()][:limit]
        fields_raw = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        # 模型漏返的字段保留旧值：漏返是常态（它只答自己觉得有证据的那几格），
        # 而空串覆盖等于把手工维护过的画像抹掉——prompt 里明明写着「别清空」。
        # 只有模型**明确**给了这个键（哪怕是空串）才算它想改。
        old_fields = old.get("fields") or {}
        fields = {
            name_key: (
                str(fields_raw.get(name_key) or "")[:200]
                if name_key in fields_raw
                else str(old_fields.get(name_key) or "")[:200]
            )
            for name_key in FIELDS
        }

        # 自定义板块：只认定义过的 key，模型自己编的一律丢弃。
        # 总量封顶 4000 字，防止有人写二十个板块把 prompt 撑爆。
        cf_raw = data.get("custom_fields") if isinstance(data.get("custom_fields"), dict) else {}
        old_cf = old.get("custom_fields") or {}
        custom_fields: dict[str, str] = {}
        budget = 4000
        for section in custom_defs:
            ck = section["key"]
            if ck in cf_raw:
                cv = str(cf_raw.get(ck) or "").strip()[:500]
                if budget <= 0:
                    cv = ""
                elif len(cv) > budget:
                    cv = cv[:budget]
                budget -= len(cv)
            else:
                # 这次没提这个板块 → 原样留着。旧内容是已经存在库里的，
                # 不占这一轮的新预算，也不该因为模型少说一句就被清空。
                cv = str(old_cf.get(ck) or "").strip()[:500]
            custom_fields[ck] = cv
        # 老的自定义内容：这次没重新生成 / 板块被禁用或删掉的，一律原样留着。
        # 删板块是定义层的事，不该顺手把内容也抹了。
        for ck, cv in (old.get("custom_fields") or {}).items():
            if ck not in custom_fields:
                custom_fields[ck] = cv

        await self.store.execute(
            "INSERT INTO mem_profile(persona_id, subject_key, fields, keywords, summary, "
            "source_atom_ids, custom_fields, updated_at) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(persona_id, subject_key) DO UPDATE SET fields=excluded.fields, "
            "keywords=excluded.keywords, summary=excluded.summary, "
            "source_atom_ids=excluded.source_atom_ids, "
            "custom_fields=excluded.custom_fields, updated_at=excluded.updated_at",
            (
                self.config.persona_id,
                key,
                json.dumps(fields, ensure_ascii=False),
                json.dumps(keywords, ensure_ascii=False),
                summary,
                json.dumps([int(a.get("id") or 0) for a in atoms[:60]]),
                json.dumps(custom_fields, ensure_ascii=False),
                int(time.time()),
            ),
        )
        return {
            "ok": True,
            "subject_key": key,
            "name": name,
            "stage": stage,
            "summary": summary,
            "keywords": keywords,
            "fields": fields,
            "custom_fields": custom_fields,
            "source_count": len(atoms[:60]),
        }

    # ------------------------------------------------------------ 读改删
    @staticmethod
    def _loads(raw: Any, default: Any) -> Any:
        """把库里存的 JSON 文本还原成对象。

        这个方法以前压根不存在，凡是有画像数据的人一调 get() 就
        AttributeError，整个画像功能等于不可用。
        """
        if raw in (None, "", b""):
            return default
        if not isinstance(raw, str):
            return raw
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return default

    async def get(self, subject_key: str) -> dict[str, Any]:
        key = str(subject_key or "").strip()
        row = await self.store.fetch_one(
            "SELECT * FROM mem_profile WHERE persona_id=? AND subject_key=?",
            (self.config.persona_id, key),
        )
        if not row:
            return {"subject_key": key, "exists": False}
        return {
            "subject_key": key,
            "exists": True,
            "summary": str(row.get("summary") or ""),
            "keywords": self._loads(row.get("keywords"), []),
            "fields": self._loads(row.get("fields"), {}),
            # 1.4.0：自定义板块的内容。老库没这列时 _loads 会给 {}，不会炸。
            "custom_fields": self._loads(row.get("custom_fields"), {}),
            "source_count": len(self._loads(row.get("source_atom_ids"), [])),
            "updated_at": int(row.get("updated_at") or 0),
            "updated_text": clock.fmt(
                "%Y-%m-%d %H:%M", int(row.get("updated_at") or 0)
            ),
        }

    async def update(
        self,
        subject_key: str,
        *,
        summary: str | None = None,
        keywords: list[str] | None = None,
        fields: dict[str, str] | None = None,
        custom_fields: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        key = str(subject_key or "").strip()
        current = await self.get(key)
        if not current.get("exists"):
            return {"ok": False, "reason": "还没有画像"}
        new_summary = current["summary"] if summary is None else str(summary)[:600]
        new_keywords = current["keywords"] if keywords is None else [str(x)[:20] for x in keywords][: self.max_keywords()]
        new_fields = dict(current["fields"] or {})
        if fields:
            for name_key in FIELDS:
                if name_key in fields:
                    new_fields[name_key] = str(fields[name_key])[:200]
        # 自定义板块：只认定义过的 key，模型或前端瞎传的丢掉
        new_cf = dict(current.get("custom_fields") or {})
        if custom_fields:
            allowed = {s["key"] for s in await self.custom_sections(only_enabled=False)}
            for ck, cv in custom_fields.items():
                if ck in allowed:
                    new_cf[str(ck)] = str(cv)[:500]
        await self.store.execute(
            "UPDATE mem_profile SET summary=?, keywords=?, fields=?, custom_fields=?, updated_at=? "
            "WHERE persona_id=? AND subject_key=?",
            (
                new_summary,
                json.dumps(new_keywords, ensure_ascii=False),
                json.dumps(new_fields, ensure_ascii=False),
                json.dumps(new_cf, ensure_ascii=False),
                int(time.time()),
                self.config.persona_id,
                key,
            ),
        )
        return await self.get(key)

    async def delete(self, subject_key: str, *, block: bool = True) -> dict[str, Any]:
        """删画像。默认顺手加进「不再构建」名单，免得下次又自己长回来。"""
        key = str(subject_key or "").strip()
        await self.store.execute(
            "DELETE FROM mem_profile WHERE persona_id=? AND subject_key=?",
            (self.config.persona_id, key),
        )
        blocked = False
        if block:
            blocked = await self.set_block(key, True)
        return {"ok": True, "subject_key": key, "blocked": blocked}

    async def set_block(self, subject_key: str, blocked: bool) -> bool:
        key = str(subject_key or "").strip()
        if not key:
            return False
        items = self.blocklist()
        if blocked and key not in items:
            items.append(key)
        elif not blocked:
            items = [x for x in items if x != key]
        else:
            return True
        try:
            self.config.override("memory.user_profile.blocklist", items)
            raw = getattr(self.plugin, "raw_config", None)
            if isinstance(raw, dict):
                node = raw.setdefault("memory", {})
                if isinstance(node, dict):
                    profile = node.setdefault("user_profile", {})
                    if isinstance(profile, dict):
                        profile["blocklist"] = items
                        save = getattr(raw, "save_config", None)
                        if callable(save):
                            save()
        except Exception as exc:
            logger.debug(f"[congling] 写入不再构建名单失败: {exc!r}")
        return True

    # ------------------------------------------------------------ 注入
    async def prompt_hint(self, subject_key: str) -> str:
        data = await self.get(subject_key)
        if not data.get("exists"):
            return ""
        parts: list[str] = []
        if data.get("summary"):
            parts.append(str(data["summary"]))
        fields = data.get("fields") or {}
        extra = [f"{k}：{v}" for k, v in fields.items() if v]
        if extra:
            parts.append("、".join(extra[:4]))
        words = data.get("keywords") or []
        if words:
            parts.append("关键词：" + "、".join(str(w) for w in words[:12]))
        return "。".join(parts) if parts else ""

    # ------------------------------------------------------------ 工具
    def _provider(self) -> Any:
        provider_id = self.config.str("memory.llm_provider_id", "")
        try:
            if provider_id:
                provider = self.plugin.context.get_provider_by_id(provider_id)
                if provider is not None:
                    return provider
            return self.plugin.context.get_using_provider()
        except Exception:
            return None

    @staticmethod
    def _parse(raw: str) -> dict[str, Any] | None:
        text = (raw or "").strip()
        if not text:
            return None
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
