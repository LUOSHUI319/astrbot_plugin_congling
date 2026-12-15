"""0.5.0 新增页面接口：记忆等级 / 遗忘曲线 / 好感度 / 用户画像 / 头像库。

单独放一个 mixin，PageApi 继承它。这样新功能不往 4000 行的老文件里堆。
返回格式跟老接口一致：{status, ok, data|message, ts}。
"""

from __future__ import annotations

import re
import time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import request

from ..core.contracts import level_of
from ..memory.grade import BOOST, CAP, FLOOR, HARD, KNOWN_TAGS, LEVEL_NAMES, STRENGTH, TAG_LABELS


def _ok(data: Any = None) -> dict[str, Any]:
    return {"status": "ok", "ok": True, "data": data, "ts": int(time.time())}


def _err(message: str) -> dict[str, Any]:
    return {
        "status": "error",
        "ok": False,
        "message": message,
        "error": message,
        "data": {},
        "ts": int(time.time()),
    }


async def _body() -> dict[str, Any]:
    payload = await request.json(default={})
    return payload if isinstance(payload, dict) else {}


async def _params() -> dict[str, Any]:
    data: dict[str, Any] = {}
    try:
        raw = getattr(request, "query", None)
        if callable(raw):
            raw = raw()
        items = getattr(raw, "items", None)
        if callable(items):
            for key, value in items():
                data[str(key)] = value
    except Exception:
        pass
    try:
        payload = await request.json(default={})
        if isinstance(payload, dict):
            data.update(payload)
    except Exception:
        pass
    return data


class MemoryV2Mixin:
    """记忆 2.0 与头像库的页面接口。"""

    # ------------------------------------------------------------ 工具
    def _mem(self) -> Any:
        return getattr(self.plugin, "memory", None)

    async def _relation_of(self, mem: Any, key: str) -> dict[str, Any]:
        """这个人被标了什么关系。没有就返回空壳，别让详情页因为缺字段炸掉。"""
        rels = getattr(mem, "relations", None)
        if rels is None:
            return {}
        try:
            return await rels.get(key)
        except Exception:
            return {}

    def _int(self, value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _float(self, value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    async def _save_cfg(self, nested: dict[str, Any]) -> bool:
        for group, payload in nested.items():
            for key, value in payload.items():
                if isinstance(value, dict):
                    for sub_key, sub_value in value.items():
                        self.cfg.override(f"{group}.{key}.{sub_key}", sub_value)
                else:
                    self.cfg.override(f"{group}.{key}", value)
        persist = getattr(self, "_persist", None)
        if callable(persist):
            try:
                return bool(await persist(nested))
            except Exception as exc:
                logger.debug(f"[congling] 配置落盘失败: {exc!r}")
        return False

    # ------------------------------------------------------------ 等级
    async def memory_levels(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            counts: dict[int, int] = {}
            try:
                rows = await self.plugin.store.fetch_all(
                    "SELECT mem_level, COUNT(*) AS cnt FROM mem_atom "
                    "WHERE status='active' GROUP BY mem_level"
                )
                for row in rows:
                    counts[level_of(row)] = int(row.get("cnt") or 0)
            except Exception:
                counts = {}
            levels = []
            for level in range(0, 6):
                levels.append(
                    {
                        "level": level,
                        "name": LEVEL_NAMES.get(level, "平常事实"),
                        "count": counts.get(level, 0),
                        "strength": STRENGTH.get(level, 0.65),
                        "keep": "永不衰减" if level == 0 else "",
                    }
                )
            tags = []
            for tag in sorted(KNOWN_TAGS):
                tags.append(
                    {
                        "tag": tag,
                        "label": TAG_LABELS.get(tag, tag),
                        "floor": FLOOR.get(tag, 0),
                        "cap": CAP.get(tag, 0),
                        "boost": BOOST.get(tag, 0),
                        "fixed": HARD.get(tag, -1),
                    }
                )
            return _ok(
                {
                    "enabled": bool(self.cfg.bool("memory.levels.enabled", True)),
                    "manual_edit": bool(self.cfg.bool("memory.levels.manual_edit", True)),
                    "levels": levels,
                    "tags": tags,
                    "total": sum(counts.values()),
                    "forgetting_mode": str(self.cfg.str("memory.forgetting.mode", "balanced")),
                    "affinity_enabled": bool(self.cfg.bool("memory.affinity.enabled", True)),
                }
            )
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_levels_save(self) -> dict[str, Any]:
        try:
            body = await _body()
            payload: dict[str, Any] = {}
            if "enabled" in body:
                payload["enabled"] = bool(body["enabled"])
            if "manual_edit" in body:
                payload["manual_edit"] = bool(body["manual_edit"])
            if "tag_weights" in body and isinstance(body["tag_weights"], dict):
                weights = {
                    str(k): self._float(v, 0)
                    for k, v in body["tag_weights"].items()
                    if str(k) in KNOWN_TAGS
                }
                if weights:
                    payload["tag_weights"] = weights
            saved = await self._save_cfg({"memory": {"levels": payload}}) if payload else False
            return _ok({"saved": saved, "applied": payload})
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_set_level(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            if not self.cfg.bool("memory.levels.manual_edit", True):
                return _err("手动改等级已关闭")
            body = await _body()
            atom_id = self._int(body.get("atom_id") or body.get("id"), 0)
            level = max(0, min(5, self._int(body.get("level"), 3)))
            if not atom_id:
                return _err("缺 atom_id")
            reason = str(body.get("reason") or "手动调整")[:160]
            await mem.atoms.set_fields(
                atom_id,
                {
                    "mem_level": level,
                    "level_source": "manual",
                    "level_reason": reason,
                    "strength": STRENGTH.get(level, 0.65),
                    "protect": 1 if level == 0 else 0,
                },
            )
            return _ok({"atom_id": atom_id, "level": level, "name": LEVEL_NAMES.get(level, "")})
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 遗忘曲线
    async def memory_forgetting(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            from ..memory.forgetting import MODES, ForgettingCurve

            params = await _params()
            days = self._int(params.get("days"), 45)
            curve = ForgettingCurve(self.plugin)
            data = curve.preview(days)
            data["modes"] = list(MODES)
            data["hit_boost"] = curve.hit_boost
            try:
                pending = await self.plugin.store.scalar(
                    "SELECT COUNT(*) FROM mem_atom WHERE status='active' "
                    "AND next_review_at>0 AND next_review_at<=?",
                    (int(time.time()),),
                    0,
                )
                data["due_now"] = int(pending or 0)
            except Exception:
                data["due_now"] = 0
            return _ok(data)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_forgetting_save(self) -> dict[str, Any]:
        try:
            body = await _body()
            from ..memory.forgetting import MODES

            payload: dict[str, Any] = {}
            mode = str(body.get("mode") or "").lower()
            if mode in MODES:
                payload["mode"] = mode
            for key in ("archive_ratio", "forget_ratio", "hit_boost"):
                if key in body:
                    value = self._float(body.get(key), -1)
                    if 0 < value <= 3:
                        payload[key] = value
            if not payload:
                return _err("没有可保存的项")
            saved = await self._save_cfg({"memory": {"forgetting": payload}})
            return _ok({"saved": saved, "applied": payload})
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 记忆保护
    async def memory_protect(self) -> dict[str, Any]:
        """记忆保护的当前状态 + 各状态条数，给面板那颗按钮用。"""
        try:
            store = self.plugin.store
            row = await store.fetch_one(
                "SELECT SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active,"
                " SUM(CASE WHEN status='archived' THEN 1 ELSE 0 END) AS archived,"
                " SUM(CASE WHEN status='forgotten' THEN 1 ELSE 0 END) AS forgotten "
                "FROM mem_atom"
            ) or {}
            try:
                last = await store.kv_get("memory:protect_restored", {}) or {}
            except Exception:
                last = {}
            return _ok(
                {
                    "enabled": bool(self.cfg.bool("memory.protect_all", False)),
                    "active": int(row.get("active") or 0),
                    "archived": int(row.get("archived") or 0),
                    "forgotten": int(row.get("forgotten") or 0),
                    "last_restored": last if isinstance(last, dict) else {},
                }
            )
        except Exception as exc:
            logger.warning(f"[congling] 读记忆保护状态失败: {exc!r}")
            return _err(repr(exc)[:200])

    async def memory_protect_save(self) -> dict[str, Any]:
        """开关记忆保护。

        打开时顺手把归档的全部捞回 active——这是「保护」这个词的实际含义：
        不只是以后别再淡忘，已经淡忘出去的也一并要回来。
        归档原本是「冻住时间」，捞回来还是原来那个分；但既然整体不衰减了，
        强度直接复位到 1，免得关掉开关那天一起塌下来。
        """
        try:
            body = await _body()
            if "enabled" not in body:
                return _err("缺 enabled")
            enabled = bool(body["enabled"])
            include_forgotten = bool(body.get("include_forgotten", False))
            store = self.plugin.store
            restored = 0
            if enabled:
                statuses = ("archived", "forgotten") if include_forgotten else ("archived",)
                marks = ",".join("?" for _ in statuses)
                # execute() 只回 lastrowid，行数得自己先数
                restored = int(
                    await store.scalar(
                        f"SELECT COUNT(*) FROM mem_atom WHERE status IN ({marks})",
                        statuses,
                        0,
                    )
                    or 0
                )
                if restored:
                    await store.execute(
                        f"UPDATE mem_atom SET status='active', decay=1.0, next_review_at=0 "
                        f"WHERE status IN ({marks})",
                        statuses,
                    )
                try:
                    await store.kv_set(
                        "memory:protect_restored",
                        {
                            "at": int(time.time()),
                            "count": restored,
                            "include_forgotten": include_forgotten,
                        },
                    )
                except Exception:
                    pass
            await self._save_cfg({"memory": {"protect_all": enabled}})
            if restored:
                logger.info(f"[congling] 记忆保护已打开，捞回归档记忆 {restored} 条")
            return _ok({"enabled": enabled, "restored": restored})
        except Exception as exc:
            logger.warning(f"[congling] 切换记忆保护失败: {exc!r}")
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 用户识别库
    async def memory_subjects(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            params = await _params()
            keyword = str(params.get("keyword") or "").strip()
            limit = max(1, min(300, self._int(params.get("limit"), 100)))
            items = await mem.subjects.list(keyword, limit)
            for item in items:
                key = str(item.get("user_id") or "")
                try:
                    item["affinity"] = await mem.affinity.get(key)
                except Exception:
                    item["affinity"] = {}
                try:
                    profile = await mem.profiles.get(key)
                    item["has_profile"] = bool(profile.get("exists"))
                except Exception:
                    item["has_profile"] = False
            return _ok(
                {
                    "items": items,
                    "total": len(items),
                    "profile_enabled": bool(self.cfg.bool("memory.user_profile.enabled", True)),
                    "whitelist_enabled": bool(self.cfg.bool("memory.user_profile.whitelist_enabled", False)),
                    "whitelist": self.cfg.list("memory.user_profile.whitelist", []),
                    "blocklist": self.cfg.list("memory.user_profile.blocklist", []),
                }
            )
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_subject_detail(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            params = await _params()
            key = str(params.get("key") or params.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            atoms = await mem.subjects.atoms_of(key, status="", limit=120)
            for row in atoms:
                # embedding 是向量 BLOB（每条几十 KB）。它一旦跟着响应出去，
                # 序列化时会把二进制当字符串 decode，第一个字节不是合法 UTF-8
                # 就直接抛 "utf-8 codec can't decode byte 0xcb" —— 整个详情页白屏。
                # 前端也根本用不到它，这里剔干净。
                row.pop("embedding", None)
                row.pop("source_msg_ids", None)
                try:
                    row["level_tags"] = self._json(row.get("level_tags"), [])
                except Exception:
                    row["level_tags"] = []
            affinity = await mem.affinity.get(key)
            profile = await mem.profiles.get(key)
            return _ok(
                {
                    "key": key,
                    "name": await mem.subjects.display_name(key),
                    "atoms": atoms,
                    "affinity": affinity,
                    "profile": profile,
                    # 阶段名按这个人的关系走：恋人显示「命定」，别人显示「交心」
                    "stage_names": affinity.get("stage_names") or mem.affinity.names(),
                    "rel_type": affinity.get("rel_type") or "",
                    "relation": await self._relation_of(mem, key),
                    "thresholds": mem.affinity.thresholds(),
                    "blocked": key in [str(x) for x in self.cfg.list("memory.user_profile.blocklist", [])],
                    "whitelisted": key in [str(x) for x in self.cfg.list("memory.user_profile.whitelist", [])],
                }
            )
        except Exception as exc:
            return _err(repr(exc)[:200])

    @staticmethod
    def _json(value: Any, default: Any) -> Any:
        import json

        if isinstance(value, (list, dict)):
            return value
        if not value:
            return default
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return default

    # ------------------------------------------------------------ 画像
    async def memory_profile_build(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            if not self.cfg.bool("memory.user_profile.enabled", True):
                return _err("画像总开关关着")
            result = await mem.profiles.build(key, force=True)
            return _ok(result) if result.get("ok") else _err(str(result.get("reason") or "生成失败"))
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 画像补全

    async def memory_profile_missing(self) -> dict[str, Any]:
        """谁还没有画像、够不够门槛。给「一键生成」用。"""
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            threshold = mem.profiles.min_stage()
            names = mem.affinity.names()
            total = int(await self.plugin.store.scalar(
                "SELECT COUNT(*) FROM mem_subject WHERE persona_id=? AND source='qq'",
                (self.cfg.persona_id,), 0) or 0)
            has = int(await self.plugin.store.scalar(
                "SELECT COUNT(*) FROM mem_profile WHERE persona_id=?", (self.cfg.persona_id,), 0) or 0)
            rows = await self.plugin.store.fetch_all(
                "SELECT s.user_id, s.display_name, COALESCE(a.score,0) AS score, "
                "       COALESCE(a.stage,0) AS stage "
                "FROM mem_subject s "
                "LEFT JOIN affinity a ON a.persona_id=s.persona_id AND a.subject_key=s.user_id "
                "WHERE s.persona_id=? AND s.source='qq' "
                "AND NOT EXISTS(SELECT 1 FROM mem_profile p "
                "               WHERE p.persona_id=s.persona_id AND p.subject_key=s.user_id) "
                "ORDER BY COALESCE(a.score,0) DESC, s.last_seen_at DESC LIMIT 300",
                (self.cfg.persona_id,),
            )
            items: list[dict[str, Any]] = []
            eligible = below = 0
            for row in rows:
                stage = int(row.get("stage") or 0)
                ok = stage >= threshold
                eligible += 1 if ok else 0
                below += 0 if ok else 1
                items.append({
                    "key": str(row.get("user_id") or ""),
                    "name": str(row.get("display_name") or "") or str(row.get("user_id") or ""),
                    "score": round(float(row.get("score") or 0), 1),
                    "stage": stage,
                    "stage_name": names[max(0, min(5, stage))],
                    "eligible": ok,
                })
            return _ok({
                "total_people": total,
                "has_profile": has,
                "missing": len(items),
                "eligible": eligible,
                "below_threshold": below,
                "min_stage": threshold,
                "items": items,
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profile_build_missing(self) -> dict[str, Any]:
        """一键给没画像的人补生成。

        `ignore_threshold` 默认 false —— 门槛是用户自己设的，
        一键生成偷偷跨过去，那门槛就是摆设。要全量必须显式传 true。
        """
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            keys = body.get("keys")
            if keys is not None and not isinstance(keys, list):
                return _err("keys 要是列表")
            result = await mem.build_missing_profiles(
                [str(k) for k in keys] if keys else None,
                ignore_threshold=bool(body.get("ignore_threshold")),
                limit=self._int(body.get("limit"), mem.profiles.update_max_per_round()),
            )
            return _ok(result)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profiles_recent(self) -> dict[str, Any]:
        """所有人画像的「最近一次更新」，按更新时间倒序。

        给「近期」页用：一眼看到最近谁被重新认识过、她对他的判断变成了什么。
        """
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            store = getattr(mem, "store", None)
            if store is None:
                return _err("记忆库未就绪")

            def _ago(ts: Any) -> str:
                try:
                    delta = int(time.time()) - int(ts or 0)
                except (TypeError, ValueError):
                    return ""
                if delta < 60:
                    return "刚刚"
                if delta < 3600:
                    return f"{delta // 60} 分钟前"
                if delta < 86400:
                    return f"{delta // 3600} 小时前"
                if delta < 86400 * 30:
                    return f"{delta // 86400} 天前"
                return time.strftime("%Y-%m-%d", time.localtime(int(ts or 0)))

            rows = await store.fetch_all(
                "SELECT subject_key, summary, keywords, fields, updated_at"
                " FROM mem_profile WHERE persona_id=?"
                " ORDER BY updated_at DESC LIMIT ?",
                (self.cfg.persona_id, 60),
            ) or []

            items = []
            for row in rows:
                key = str(row.get("subject_key") or "")
                try:
                    name = await mem.subjects.display_name(key)
                except Exception:
                    name = key
                try:
                    stage = await mem.affinity.stage(key)
                    stage_name = mem.affinity.stage_name(stage) if hasattr(mem.affinity, "stage_name") else ""
                except Exception:
                    stage, stage_name = 0, ""
                kw = row.get("keywords")
                try:
                    kw = json.loads(kw) if isinstance(kw, str) else (kw or [])
                except Exception:
                    kw = []
                items.append({
                    "subject_key": key,
                    "name": name,
                    "stage": stage,
                    "stage_name": stage_name,
                    "summary": str(row.get("summary") or ""),
                    "keywords": list(kw)[:10],
                    "updated_at": int(row.get("updated_at") or 0),
                    "updated_text": _ago(row.get("updated_at")),
                })
            return _ok({"items": items, "total": len(items)})
        except Exception as exc:
            logger.debug(f"[congling] 读近期画像失败: {exc!r}")
            return _err(f"读不出来：{exc}")

    async def memory_profile_sections(self) -> dict[str, Any]:
        """内置板块 + 自定义板块定义。"""
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            getter = getattr(mem.profiles, "sections", None)
            builtin = getter() if callable(getter) else []
            rows = await self.plugin.store.fetch_all(
                "SELECT * FROM mem_profile_section WHERE persona_id=? "
                "ORDER BY sort_order ASC, created_at ASC",
                (self.cfg.persona_id,),
            )
            custom = [{
                "key": str(r.get("section_key") or ""),
                "title": str(r.get("title") or ""),
                "prompt_hint": str(r.get("prompt_hint") or ""),
                "sort_order": int(r.get("sort_order") or 0),
                "enabled": int(r.get("enabled") or 0),
                "builtin": False,
            } for r in rows]
            return _ok({"builtin": builtin, "custom": custom})
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profile_sections_save(self) -> dict[str, Any]:
        """保存自定义板块定义：新增 / 改名 / 改提示词 / 排序 / 启停 / 删除。

        内置板块改不了（由代码提供，升级会覆盖），这里只管自定义的。
        删板块只删定义，**已写的内容留在 custom_fields 里**——
        删定义是「不想再让它自动更新」，不等于「把这些字擦掉」。
        """
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            items = body.get("sections")
            if items is not None and not isinstance(items, list):
                return _err("sections 要是列表")

            persona = self.cfg.persona_id
            now = int(time.time())
            cap = mem.profiles.max_custom_sections()

            # 现有自定义板块
            existing = await self.plugin.store.fetch_all(
                "SELECT section_key FROM mem_profile_section WHERE persona_id=?", (persona,)
            )
            have = {str(r.get("section_key") or "") for r in existing}

            saved = 0
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                key = str(item.get("key") or "").strip()
                title = str(item.get("title") or "").strip()[:24]
                hint = str(item.get("prompt_hint") or "").strip()[:120]
                if not key:
                    continue
                # key 只允许字母数字下划线，避免跟内置 key 撞车、也避免塞奇怪字符
                if not re.fullmatch(r"[a-zA-Z0-9_]{1,32}", key):
                    return _err(f"板块 key 只能字母数字下划线：{key}")
                if not title:
                    return _err(f"{key} 缺标题")
                if key not in have and len(have) >= cap:
                    return _err(f"自定义板块最多 {cap} 个，先删几个")
                try:
                    order = int(item.get("sort_order") or 0)
                except (TypeError, ValueError):
                    order = 0
                enabled = 1 if item.get("enabled", 1) else 0
                await self.plugin.store.execute(
                    "INSERT INTO mem_profile_section(persona_id, section_key, title, prompt_hint, "
                    "source, sort_order, enabled, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(persona_id, section_key) DO UPDATE SET title=excluded.title, "
                    "prompt_hint=excluded.prompt_hint, sort_order=excluded.sort_order, "
                    "enabled=excluded.enabled, updated_at=excluded.updated_at",
                    (persona, key, title, hint, "profile", order, enabled, now, now),
                )
                have.add(key)
                saved += 1

            deleted = 0
            for key in body.get("delete_keys") or []:
                k = str(key or "").strip()
                if not k:
                    continue
                # store.execute 返回的是 lastrowid，不是受影响行数，
                # 所以先确认这行存在再删，别拿 lastrowid 当计数。
                hit = await self.plugin.store.fetch_one(
                    "SELECT 1 FROM mem_profile_section WHERE persona_id=? AND section_key=?",
                    (persona, k),
                )
                if not hit:
                    continue
                await self.plugin.store.execute(
                    "DELETE FROM mem_profile_section WHERE persona_id=? AND section_key=?",
                    (persona, k),
                )
                deleted += 1

            rows = await self.plugin.store.fetch_all(
                "SELECT * FROM mem_profile_section WHERE persona_id=? "
                "ORDER BY sort_order ASC, created_at ASC",
                (persona,),
            )
            return _ok({
                "saved": saved,
                "deleted": deleted,
                "custom": [{
                    "key": str(r.get("section_key") or ""),
                    "title": str(r.get("title") or ""),
                    "prompt_hint": str(r.get("prompt_hint") or ""),
                    "sort_order": int(r.get("sort_order") or 0),
                    "enabled": int(r.get("enabled") or 0),
                    "builtin": False,
                } for r in rows],
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 按人物分

    async def memory_person_atoms(self) -> dict[str, Any]:
        """某人的记忆，跨会话聚合。

        `atoms_of()` 的 SQL 里没有 session 过滤，所以这里天然就把这个人
        在所有群、所有私聊里说的话取全了。分页用 id 游标，不用 offset。
        """
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            params = await _params()
            key = str(params.get("key") or params.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            limit = max(1, min(200, self._int(params.get("limit"), 30)))
            cursor = self._int(params.get("cursor"), 0)
            # 三档：active（默认）/ with_archived / all，列表和会话统计必须同一个口径
            status_q = str(params.get("status") or "active").strip() or "active"
            level_raw = params.get("level")
            level = self._int(level_raw, -1) if level_raw not in (None, "") else None
            if level is not None and level < 0:
                level = None
            rows = await mem.subjects.atoms_of(
                key,
                status=status_q,
                limit=limit + 1,          # 多取一条判断还有没有下一页
                cursor=cursor,
                level=level,
                kind=str(params.get("kind") or ""),
                session=str(params.get("session") or ""),
                include_unread=str(params.get("include_unread") or "") in ("1", "true", "yes"),
                order=str(params.get("order") or "time"),
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            items = []
            for row in rows:
                created = int(row.get("created_at") or 0)
                items.append({
                    "id": int(row.get("id") or 0),
                    "text": str(row.get("text") or ""),
                    "kind": str(row.get("kind") or ""),
                    "mem_level": int(row.get("mem_level") or 3),
                    "created_at": created,
                    # 记忆卡片要用：前端那套 memCard 就是照这个字段名读的
                    "created_text": (
                        time.strftime("%m-%d %H:%M", time.localtime(created)) if created else ""
                    ),
                    "importance": round(float(row.get("importance") or 0.0), 3),
                    "expire_at": row.get("expire_at"),
                    "hit_count": int(row.get("hit_count") or 0),
                    "status": str(row.get("status") or ""),
                    "session_id": str(row.get("session_id") or ""),
                    "session_kind": str(row.get("session_kind") or ""),
                    "session_label": str(row.get("session_label") or ""),
                    # audience=private 的记忆换会话不能直接复述，界面要标出来
                    "audience": str(row.get("audience") or ""),
                    "private_only": str(row.get("audience") or "") == "private",
                })
            groups = await mem.subjects.sessions_of(key, status=status_q)
            unread = 0
            try:
                unread = int(await self.plugin.store.scalar(
                    "SELECT COUNT(*) FROM mem_atom WHERE persona_id=? AND unread=1 "
                    "AND (subject_id=? OR id IN "
                    "  (SELECT atom_id FROM mem_atom_tag WHERE subject_key=?))",
                    (self.cfg.persona_id, key, key), 0) or 0)
            except Exception:
                unread = 0
            # 类型构成：给条形图用（跟「会话记忆」那块同一个组件）
            kinds: list[dict[str, Any]] = []
            try:
                krows = await self.plugin.store.fetch_all(
                    "SELECT kind, COUNT(*) c FROM mem_atom WHERE persona_id=? AND status='active' "
                    "AND (subject_id=? OR id IN "
                    "  (SELECT atom_id FROM mem_atom_tag WHERE subject_key=?)) "
                    "GROUP BY kind ORDER BY c DESC",
                    (self.cfg.persona_id, key, key),
                )
                kinds = [
                    {"kind": str(r.get("kind") or ""), "count": int(r.get("c") or 0)}
                    for r in krows
                ]
            except Exception:
                kinds = []

            total_atoms = sum(int(g.get("c") or 0) for g in groups)
            return _ok({
                "key": key,
                "name": await mem.subjects.display_name(key),
                "items": items,
                "next_cursor": int(rows[-1].get("id") or 0) if has_more and rows else 0,
                "has_more": has_more,
                "total_atoms": total_atoms,
                "kinds": kinds,
                "groups": [{
                    "session_id": str(g.get("session_id") or ""),
                    "session_kind": str(g.get("session_kind") or ""),
                    "session_label": str(g.get("session_label") or ""),
                    "count": int(g.get("c") or 0),
                    "last_at": int(g.get("last_at") or 0),
                } for g in groups],
                "unread": unread,
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_reflect(self) -> dict[str, Any]:
        """每日反思的产物：一段第一人称的「我现在怎么看这个人」。

        1.3.1 里这段早就生成好了，存进 kv 却没人读，所以开关一直默认关着。
        这里把它露出来。
        """
        try:
            params = await _params()
            key = str(params.get("key") or params.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            # 写入端用的键是 subject_id，历史上什么都有：QQ 号、"望山"、
            # "用户的插件" 这类。读的时候只拼 user:{key} 就会漏掉一大半，
            # 表现为"明明反思过却查不到"。这里按可能性依次回退。
            pid = self.cfg.persona_id
            candidates = [
                # 当前格式：写入端用的是 subject_ref（user:qq:3190568934）
                f"reflect:{pid}:user:qq:{key}",
                # 中间格式
                f"reflect:{pid}:user:{key}",
                # 最早期：直接是 QQ 号或显示名
                f"reflect:{pid}:{key}",
            ]
            # 键里存的可能是 display_name，也可能是 aliases 里任意一个别名
            # （实测望山那条叫 reflect:ling:望山，而 display_name 是
            #  "望山（定制插件/远程部署）"）。全都试一遍。
            try:
                mem = self._mem()
                if mem is not None:
                    shown = await mem.subjects.display_name(key)
                    if shown and shown != key:
                        candidates.append(f"reflect:{pid}:{shown}")
                store = getattr(mem, "store", None) if mem is not None else None
                if store is not None:
                    row = await store.fetch_one(
                        "SELECT aliases FROM mem_subject WHERE persona_id=? AND user_id=?",
                        (pid, key),
                    ) or {}
                    raw = row.get("aliases")
                    try:
                        alias_list = json.loads(raw) if isinstance(raw, str) else (raw or [])
                    except Exception:
                        alias_list = []
                    for name in alias_list[:12]:
                        name = str(name or "").strip()
                        if name:
                            cand = f"reflect:{pid}:{name}"
                            if cand not in candidates:
                                candidates.append(cand)
            except Exception as exc:
                logger.debug(f"[congling] 拼 reflect 候选键失败: {exc!r}")

            # 同一个人可能有多个键同时存在（早期用 QQ 号、后来用显示名），
            # 不能"命中就停"——那样会拿到几个月前的旧反思。取 ts 最新的那份。
            data = None
            hit_key = ""
            for cand in candidates:
                got = await self.plugin.store.kv_get(cand, None)
                if not isinstance(got, dict) or not got.get("text"):
                    continue
                if data is None or int(got.get("ts") or 0) > int(data.get("ts") or 0):
                    data, hit_key = got, cand

            if not isinstance(data, dict) or not data.get("text"):
                return _ok({
                    "exists": False, "key": key, "text": "", "ts": 0, "count": 0,
                    "tried": candidates,
                })
            return _ok({
                "exists": True,
                "key": key,
                "text": str(data.get("text") or ""),
                "ts": int(data.get("ts") or 0),
                "count": int(data.get("count") or 0),
                "via": hit_key,
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profile_save(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            result = await mem.profiles.update(
                key,
                summary=body.get("summary") if "summary" in body else None,
                keywords=body.get("keywords") if isinstance(body.get("keywords"), list) else None,
                fields=body.get("fields") if isinstance(body.get("fields"), dict) else None,
                # 自定义板块的内容也允许手改——AI 写的不一定合心意，
                # 但只认「定义过」的 key，瞎传的一律丢弃（在 profiles.update 里过滤）。
                custom_fields=(
                    body.get("custom_fields")
                    if isinstance(body.get("custom_fields"), dict)
                    else None
                ),
            )
            return _ok(result) if result.get("exists", True) else _err("还没有画像")
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profile_delete(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            block = bool(body.get("block", True))
            result = await mem.profiles.delete(key, block=block)
            return _ok(result)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def memory_profile_unblock(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            await mem.profiles.set_block(key, False)
            return _ok({"key": key, "blocked": False})
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 好感度
    async def affinity_get(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            params = await _params()
            key = str(params.get("key") or params.get("user_id") or "").strip()
            data: dict[str, Any] = {
                "enabled": bool(self.cfg.bool("memory.affinity.enabled", True)),
                "editable": bool(self.cfg.bool("memory.affinity.ui_editable", True)),
                "names": mem.affinity.names(),
                "thresholds": mem.affinity.thresholds(),
                "max_daily_delta": mem.affinity.max_delta(),
                "neglect_days": mem.affinity.neglect_days(),
            }
            if key:
                data["one"] = await mem.affinity.get(key)
                data["name"] = await mem.subjects.display_name(key)
                # 前端要据此显示"还会不会被自动加减"，不能由它自己猜
                one = data["one"] or {}
                data["manual"] = int(one.get("manual") or 0)
                data["manual_override"] = bool(self.cfg.bool("memory.affinity.manual_override", False))
                data["effective_frozen"] = bool(data["manual"] and data["manual_override"])
            data["ranking"] = await mem.affinity.leaderboard(10)
            return _ok(data)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def affinity_save(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            if not self.cfg.bool("memory.affinity.ui_editable", True):
                return _err("面板手动调整已关闭")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            score = body.get("score")
            stage = body.get("stage")
            delta = body.get("delta")
            if delta is not None:
                delta = max(-200.0, min(200.0, self._float(delta, 0)))
            result = await mem.affinity.set_manual(
                key,
                score=self._float(score, 0) if score is not None else None,
                stage=self._int(stage, 0) if stage is not None else None,
                delta=delta,
            )
            return _ok(result)
        except PermissionError as exc:
            return _err(str(exc))
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def affinity_remove(self) -> dict[str, Any]:
        """把一个人从好感榜上删掉。

        只删 affinity 这一行——记忆、主体、画像都不动，所以删完她照样记得这个人，
        只是"关系远近"这条归零。下次真的聊起来会被自动结算重新加回来，这是正常的。
        """
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            if not self.cfg.bool("memory.affinity.ui_editable", True):
                return _err("面板手动调整已关闭")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            removed = await mem.affinity.remove(key)
            return _ok({"removed": int(removed or 0), "key": key})
        except PermissionError as exc:
            return _err(str(exc))
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def affinity_save_config(self) -> dict[str, Any]:
        try:
            body = await _body()
            payload: dict[str, Any] = {}
            if "stage_names" in body and isinstance(body["stage_names"], list):
                names = [str(x)[:12] for x in body["stage_names"]][:6]
                if len(names) == 6:
                    payload["stage_names"] = names
            if "stage_thresholds" in body and isinstance(body["stage_thresholds"], list):
                values = [self._float(x, 0) for x in body["stage_thresholds"]][:6]
                if len(values) == 6:
                    payload["stage_thresholds"] = values
            for key in ("max_daily_delta", "neglect_days"):
                if key in body:
                    payload[key] = self._int(body[key], 0) if key == "neglect_days" else self._float(body[key], 15)
            for key in ("enabled", "ui_editable", "manual_override"):
                if key in body:
                    payload[key] = bool(body[key])
            if not payload:
                return _err("没有可保存的项")
            saved = await self._save_cfg({"memory": {"affinity": payload}})
            return _ok({"saved": saved, "applied": payload})
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def affinity_settle(self) -> dict[str, Any]:
        try:
            mem = self._mem()
            if mem is None:
                return _err("记忆模块未就绪")
            result = await mem.affinity.settle_daily(force=True)
            return _ok(result)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def profile_save_config(self) -> dict[str, Any]:
        try:
            body = await _body()
            payload: dict[str, Any] = {}
            for key in ("enabled", "whitelist_enabled"):
                if key in body:
                    payload[key] = bool(body[key])
            for key in ("whitelist", "blocklist"):
                if key in body and isinstance(body[key], list):
                    payload[key] = [str(x).strip() for x in body[key] if str(x).strip()]
            for key in ("min_stage", "max_keywords"):
                if key in body:
                    payload[key] = self._int(body[key], 0)
            if not payload:
                return _err("没有可保存的项")
            saved = await self._save_cfg({"memory": {"user_profile": payload}})
            return _ok({"saved": saved, "applied": payload})
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 头像
    async def avatar_state(self) -> dict[str, Any]:
        try:
            ext = getattr(self.plugin, "qqext", None)
            pool = getattr(ext, "avatar_pool", None) if ext is not None else None
            data: dict[str, Any] = {
                "auto_change": bool(self.cfg.bool("qq_extra.avatar_auto_change", True)),
                "daily_limit": self._int(self.cfg.str("qq_extra.avatar_daily_limit", "1"), 1),
                "pool_limit": self._int(self.cfg.str("qq_extra.avatar_pool_limit", "30"), 30),
                "allow_bot_inject": bool(self.cfg.bool("qq_extra.avatar_allow_bot_inject", True)),
                "allow_user_request": bool(self.cfg.bool("qq_extra.avatar_allow_user_request", True)),
                "max_kb": self._int(self.cfg.str("qq_extra.avatar_max_kb", "512"), 512),
            }
            # avatar.state() 才是"通道到底通不通"的权威来源（available / used_today / last）。
            # 之前只合了 pool.state()，于是前端读 data.available 永远 undefined，
            # 界面就一直显示"现在拿不到 bot 客户端"——跟实际状态无关。
            avatar = getattr(ext, "avatar", None) if ext is not None else None
            if avatar is not None:
                try:
                    data.update(await avatar.state())
                except Exception as exc:
                    logger.debug(f"[congling] 读头像状态失败: {exc!r}")
            if pool is not None:
                data.update(await pool.state())
            else:
                data.update({"items": [], "pending": [], "trusted": 0})
            data.setdefault("available", False)
            data.setdefault("used_today", 0)
            data.setdefault("last", {})
            return _ok(data)
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def avatar_set(self) -> dict[str, Any]:
        try:
            ext = getattr(self.plugin, "qqext", None)
            avatar = getattr(ext, "avatar", None) if ext is not None else None
            if avatar is None:
                return _err("头像模块未就绪")
            body = await _body()
            pool = getattr(ext, "avatar_pool", None)
            item_id = self._int(body.get("id"), 0)
            path = str(body.get("path") or "").strip()
            if item_id and pool is not None:
                item = await pool.get(item_id)
                if not item:
                    return _err("头像库里没这张")
                path = str(item.get("path") or "")
            if not path:
                return _err("缺图片路径或库内 id")
            result = await avatar.set_from_file(path, reason="page")
            return _ok(result) if result.get("ok") else _err(str(result.get("reason") or "换不上"))
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def avatar_pool_save(self) -> dict[str, Any]:
        try:
            ext = getattr(self.plugin, "qqext", None)
            pool = getattr(ext, "avatar_pool", None) if ext is not None else None
            if pool is None:
                return _err("头像库未就绪")
            body = await _body()
            action = str(body.get("action") or "").strip()
            item_id = self._int(body.get("id"), 0)
            if action == "trust" and item_id:
                ok = await pool.trust(item_id, True)
                return _ok({"id": item_id, "trusted": True, "changed": ok})
            if action == "untrust" and item_id:
                ok = await pool.trust(item_id, False)
                return _ok({"id": item_id, "trusted": False, "changed": ok})
            if action == "delete" and item_id:
                ok = await pool.remove(item_id)
                return _ok({"id": item_id, "removed": ok})
            if action == "tags" and item_id:
                tags = [str(x)[:12] for x in (body.get("tags") or [])][:6]
                await pool.set_tags(item_id, tags)
                return _ok({"id": item_id, "tags": tags})
            if action == "add":
                # 面板「存一张」：前端把文件读成 dataURL 传上来。
                # 之前只有 trust/untrust/delete/tags 四个动作，根本没有入库分支，
                # 所以库里永远是空的 —— 页面上那句「先把喜欢的图存进来」一直无处可存。
                raw = str(body.get("data") or "")
                if not raw:
                    return _err("没有图片数据")
                if raw.startswith("data:") and "," in raw:
                    raw = raw.split(",", 1)[1]
                import base64

                try:
                    blob = base64.b64decode(raw)
                except Exception:
                    return _err("图片数据解不开")
                suffix = str(body.get("suffix") or ".jpg").strip().lower()
                if not suffix.startswith("."):
                    suffix = "." + suffix
                if suffix not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
                    suffix = ".jpg"
                tags = [str(x)[:12] for x in (body.get("tags") or [])][:6]
                result = await pool.add_bytes(
                    blob,
                    suffix=suffix,
                    source="user_upload",
                    added_by="page",
                    tags=tags,
                )
                return _ok(result) if result.get("ok") else _err(str(result.get("reason") or "存不进去"))
            return _err("不认识的动作")
        except Exception as exc:
            return _err(repr(exc)[:200])
