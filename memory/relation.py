"""人物关系。

和 `affinity` 的分工，一句话说清：

    affinity 是温度计——数值自己会涨、会落，反映「现在有多熟」；
    这张表是户口本——人写的、除非人改否则不动，反映「我们是什么」。

为什么非得分开：好感度掉一档，不该让「她是我恋人」变成「她是我熟人」。
温度可以掉，身份不能。

容量约束：每种关系有人数上限（恋人 1、家人 6……），但不是硬拦，
超了只报告不阻止——数量是心理约束，硬拦会在人最想加的时候咬人一口。
"""

from __future__ import annotations

import json
import time
from typing import Any

from astrbot.api import logger

from ..core.exc import exc_brief

# 配置读不出来时的兜底。格式 (key, 显示名, 人数上限)，上限 0 = 不限
DEFAULT_TYPES: tuple[tuple[str, str, int], ...] = (
    ("partner", "恋人", 1),
    ("family", "家人", 6),
    ("best_friend", "挚友", 3),
    ("friend", "朋友", 20),
    ("colleague", "同事", 20),
    ("mentor", "师徒", 4),
    ("rival", "对手", 5),
    ("acquaintance", "点头之交", 50),
    ("other", "其他", 0),
)

# 「其他」这个 key 有特殊语义：显示名用 custom_label，没填才显示「其他」
OTHER_KEY = "other"

# 关系能写进提示词的字段长度上限，单字段封顶，防止有人往里塞一整篇
MAX_FIELD_CHARS = 40
MAX_BOUNDARY_CHARS = 60


class RelationBook:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self.store = plugin.store
        # user_id -> (row, cached_at)。关系几乎是只读的高频查询：
        # 每轮对话问一次提示词，不缓存就是每轮一次 SQL。
        self._cache: dict[str, tuple[dict[str, Any], float]] = {}
        self._cache_ttl = 60.0

    # ================================================================ 配置
    def enabled(self) -> bool:
        try:
            return bool(self.config.bool("memory.relation.enabled", True))
        except Exception:
            return True

    def inject_prompt(self) -> bool:
        try:
            return bool(self.config.bool("memory.relation.inject_prompt", True))
        except Exception:
            return True

    def max_prompt_chars(self) -> int:
        try:
            return max(40, min(400, self.config.int("memory.relation.max_prompt_chars", 120)))
        except Exception:
            return 120

    def auto_friend_score(self) -> float:
        """好感度到多少就自动记成朋友。0 = 关掉自动。"""
        try:
            return max(0.0, min(1000.0, self.config.float("memory.relation.auto_friend_score", 450.0)))
        except Exception:
            return 450.0

    def types(self) -> list[dict[str, Any]]:
        """解析 `key|显示名|上限`。

        故意用字符串而不是嵌套对象：AstrBot 的配置面板对 list 就是逐行文本框，
        嵌套 object 的编辑能力没有先例可依，谁也不敢保证存得进去。
        """
        raw = []
        try:
            raw = self.config.list("memory.relation.types", [])
        except Exception:
            raw = []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw:
            parts = [str(x).strip() for x in str(item).split("|")]
            if not parts or not parts[0] or parts[0] in seen:
                continue
            key = parts[0]
            label = parts[1] if len(parts) > 1 and parts[1] else key
            try:
                cap = int(parts[2]) if len(parts) > 2 and parts[2] else 0
            except (TypeError, ValueError):
                cap = 0
            out.append({"key": key, "label": label, "max": max(0, cap)})
            seen.add(key)
        if not out:
            out = [{"key": k, "label": l, "max": m} for k, l, m in DEFAULT_TYPES]
            seen = {item["key"] for item in out}
        # 「其他」永远留一个位置，不然用户没法手填特殊关系。
        # 注意这里不能只看 seen：兜底填默认表时 seen 还是循环留下的空集，
        # 而默认表本身就带着 other，只看 seen 会把它加两遍。
        if not any(item["key"] == OTHER_KEY for item in out):
            out.append({"key": OTHER_KEY, "label": "其他", "max": 0})
        return out

    def type_of(self, rel_type: str) -> dict[str, Any]:
        key = str(rel_type or "").strip()
        for item in self.types():
            if item["key"] == key:
                return item
        return {}

    def valid_type(self, rel_type: str) -> bool:
        return bool(self.type_of(rel_type))

    # ================================================================ 读写
    async def get(self, user_id: str) -> dict[str, Any]:
        """取一个人的关系。没有就返回空壳，不抛异常。"""
        key = str(user_id or "").strip()
        if not key:
            return self._blank("")
        now = time.monotonic()
        hit = self._cache.get(key)
        if hit and now - hit[1] < self._cache_ttl:
            return dict(hit[0])
        try:
            row = await self.store.fetch_one(
                "SELECT * FROM mem_relation WHERE persona_id=? AND user_id=?",
                (self.config.persona_id, key),
            )
        except Exception as exc:
            logger.debug(f"[congling] 读关系失败: {exc_brief(exc)}")
            row = None
        data = self._hydrate(row, key)
        self._cache[key] = (data, now)
        return dict(data)

    async def get_many(self, user_ids: list[str]) -> dict[str, dict[str, Any]]:
        """批量取，列表页用，避免 N+1 次查询。"""
        keys = [str(x).strip() for x in user_ids if str(x or "").strip()]
        if not keys:
            return {}
        marks = ",".join("?" for _ in keys)
        out: dict[str, dict[str, Any]] = {}
        try:
            rows = await self.store.fetch_all(
                f"SELECT * FROM mem_relation WHERE persona_id=? AND user_id IN ({marks})",
                (self.config.persona_id, *keys),
            )
        except Exception as exc:
            logger.debug(f"[congling] 批量读关系失败: {exc_brief(exc)}")
            return {}
        for row in rows:
            uid = str(row.get("user_id") or "")
            out[uid] = self._hydrate(row, uid)
        return out

    async def has(self, user_id: str) -> bool:
        data = await self.get(user_id)
        return bool(data.get("exists"))

    async def upsert(self, user_id: str, **fields: Any) -> dict[str, Any]:
        """写入或更新一条关系。

        `custom_label` 只在 primary_type == 'other' 时保留，
        切回正常类型就清掉，免得列表里冒出「恋人（青梅竹马）」这种拼接。
        """
        key = str(user_id or "").strip()
        if not key:
            raise ValueError("缺 user_id")
        if not self.enabled():
            raise PermissionError("人物关系已关闭")

        current = await self.get(key)
        types_in = fields.get("rel_types")
        if types_in is None:
            rel_types = list(current.get("rel_types") or [])
        else:
            rel_types = []
            for item in (types_in if isinstance(types_in, (list, tuple)) else [types_in]):
                t = str(item or "").strip()
                if t and self.valid_type(t) and t not in rel_types:
                    rel_types.append(t)

        primary = str(fields.get("primary_type") or current.get("primary_type") or "friend").strip()
        if not self.valid_type(primary):
            primary = rel_types[0] if rel_types else "friend"
        if primary not in rel_types:
            rel_types.insert(0, primary)

        custom_label = str(fields.get("custom_label", current.get("custom_label", "")) or "").strip()[:20]
        if primary != OTHER_KEY:
            custom_label = ""

        def _pick(name: str, limit: int) -> str:
            value = fields.get(name, current.get(name, ""))
            return str(value or "").strip()[:limit]

        floor_raw = fields.get("affinity_floor", current.get("affinity_floor"))
        try:
            floor = float(floor_raw) if floor_raw not in (None, "") else None
        except (TypeError, ValueError):
            floor = None
        if floor is not None:
            floor = max(0.0, min(1000.0, floor))

        row = {
            "rel_types": json.dumps(rel_types, ensure_ascii=False),
            "primary_type": primary,
            "custom_label": custom_label,
            "my_call": _pick("my_call", MAX_FIELD_CHARS),
            "their_call": _pick("their_call", MAX_FIELD_CHARS),
            "tone": _pick("tone", MAX_FIELD_CHARS * 2),
            "boundary": _pick("boundary", MAX_BOUNDARY_CHARS),
            "affinity_floor": floor,
            "freeze_affinity": 1 if fields.get("freeze_affinity", current.get("freeze_affinity", 0)) else 0,
            "pinned": 1 if fields.get("pinned", current.get("pinned", 0)) else 0,
            "note": _pick("note", 120),
            "source": str(fields.get("source") or current.get("source") or "manual")[:20],
        }
        now = int(time.time())
        await self.store.execute(
            "INSERT INTO mem_relation(persona_id, user_id, rel_types, primary_type, custom_label, "
            "my_call, their_call, tone, boundary, affinity_floor, freeze_affinity, pinned, note, "
            "source, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(persona_id, user_id) DO UPDATE SET "
            "rel_types=excluded.rel_types, primary_type=excluded.primary_type, "
            "custom_label=excluded.custom_label, my_call=excluded.my_call, "
            "their_call=excluded.their_call, tone=excluded.tone, boundary=excluded.boundary, "
            "affinity_floor=excluded.affinity_floor, freeze_affinity=excluded.freeze_affinity, "
            "pinned=excluded.pinned, note=excluded.note, source=excluded.source, "
            "updated_at=excluded.updated_at",
            (
                self.config.persona_id, key, row["rel_types"], row["primary_type"],
                row["custom_label"], row["my_call"], row["their_call"], row["tone"],
                row["boundary"], row["affinity_floor"], row["freeze_affinity"],
                row["pinned"], row["note"], row["source"], now, now,
            ),
        )
        self._cache.pop(key, None)
        return await self.get(key)

    async def delete(self, user_id: str) -> bool:
        """解除关系。只删这一行，不碰好感度、不碰画像、不碰记忆。"""
        key = str(user_id or "").strip()
        if not key:
            return False
        try:
            # 注意：store.execute 返回的是 lastrowid，不是受影响行数，
            # 所以先查存在性再删，不能拿返回值判断「删掉了几个」。
            hit = await self.store.fetch_one(
                "SELECT 1 FROM mem_relation WHERE persona_id=? AND user_id=?",
                (self.config.persona_id, key),
            )
            if not hit:
                self._cache.pop(key, None)
                return False
            await self.store.execute(
                "DELETE FROM mem_relation WHERE persona_id=? AND user_id=?",
                (self.config.persona_id, key),
            )
        except Exception as exc:
            logger.warning(f"[congling] 删除关系失败: {exc_brief(exc)}")
            return False
        self._cache.pop(key, None)
        return True

    # ================================================================ 容量
    async def capacity(self) -> dict[str, dict[str, Any]]:
        """每种关系现在几个人、上限多少。给面板显示「恋人 1/1 已满」。"""
        out: dict[str, dict[str, Any]] = {}
        for item in self.types():
            out[item["key"]] = {"label": item["label"], "max": item["max"], "used": 0,
                               "over": False}
        try:
            rows = await self.store.fetch_all(
                "SELECT primary_type, COUNT(*) c FROM mem_relation "
                "WHERE persona_id=? GROUP BY primary_type",
                (self.config.persona_id,),
            )
        except Exception:
            rows = []
        for row in rows:
            key = str(row.get("primary_type") or "")
            if key in out:
                out[key]["used"] = int(row.get("c") or 0)
                cap = int(out[key]["max"] or 0)
                out[key]["over"] = bool(cap and out[key]["used"] > cap)
        return out

    async def check_capacity(self, rel_type: str, *, ignore_user: str = "") -> dict[str, Any]:
        """能不能再加一个这种关系。

        返回 {"ok": bool, "over": bool, "used": n, "max": n, "label": ""}。
        over=True 表示已经超了，不阻止保存，只让界面提醒。
        """
        item = self.type_of(rel_type)
        if not item:
            return {"ok": True, "over": False, "used": 0, "max": 0, "label": rel_type}
        cap = int(item.get("max") or 0)
        try:
            used = int(await self.store.scalar(
                "SELECT COUNT(*) FROM mem_relation WHERE persona_id=? AND primary_type=? AND user_id<>?",
                (self.config.persona_id, rel_type, ignore_user), 0) or 0)
        except Exception:
            used = 0
        return {
            "ok": (cap == 0) or (used < cap),
            "over": bool(cap and used >= cap),
            "used": used,
            "max": cap,
            "label": item.get("label") or rel_type,
        }

    # ================================================================ 名单
    async def of_type(self, rel_type: str, limit: int = 50) -> list[dict[str, Any]]:
        try:
            rows = await self.store.fetch_all(
                "SELECT * FROM mem_relation WHERE persona_id=? AND primary_type=? "
                "ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                (self.config.persona_id, str(rel_type), max(1, min(500, limit))),
            )
        except Exception:
            return []
        return [self._hydrate(row, str(row.get("user_id") or "")) for row in rows]

    async def list_all(self, limit: int = 300) -> list[dict[str, Any]]:
        try:
            rows = await self.store.fetch_all(
                "SELECT * FROM mem_relation WHERE persona_id=? "
                "ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                (self.config.persona_id, max(1, min(1000, limit))),
            )
        except Exception:
            return []
        return [self._hydrate(row, str(row.get("user_id") or "")) for row in rows]

    async def core_keys(self, types: list[str] | None = None) -> dict[str, str]:
        """按关系取核心人物名单 {user_id: 显示名}。

        只给主动找人加权这类用途用；**永久记忆不认这个**——
        那边保持按好感度判定，别混。
        """
        want = types or ["partner", "family", "best_friend"]
        out: dict[str, str] = {}
        for item in want:
            for rel in await self.of_type(item, limit=20):
                uid = str(rel.get("user_id") or "")
                if uid:
                    out[uid] = self.label_of(rel)
        return out

    # ================================================================ 输出
    def label_of(self, rel: dict[str, Any]) -> str:
        """显示用的关系名。「其他」优先用手填的。"""
        primary = str(rel.get("primary_type") or "")
        if primary == OTHER_KEY:
            custom = str(rel.get("custom_label") or "").strip()
            if custom:
                return custom
        item = self.type_of(primary)
        if item:
            return str(item.get("label") or primary)
        return primary or "未设定"

    async def stage_names_override(self, user_id: str) -> list[str]:
        """这个人的好感阶段名要不要换一套（恋人用「心动/暧昧/恋人/热恋/命定」）。

        配置格式：一行一个 `关系key|六个阶段名`。
        没配或者说不过去就返回空列表，调用方回落到全局那一套。
        """
        rel = await self.get(user_id)
        if not rel.get("exists"):
            return []
        primary = str(rel.get("primary_type") or "")
        if not primary:
            return []
        try:
            raw = self.config.list("memory.affinity.stage_names_overrides", [])
        except Exception:
            raw = []
        for item in raw:
            parts = [str(x).strip() for x in str(item).split("|")]
            if len(parts) < 2 or parts[0] != primary:
                continue
            names = [p for p in parts[1:] if p]
            if len(names) == 6:
                return names
        return []

    async def prompt_hint(self, user_id: str) -> str:
        """给提示词的一句话。

        三条铁律：
        1. 只注入当前会话对端这一条，绝不把人脉表整本塞进 prompt；
        2. 字数封顶，超了截断；
        3. 结果按 user_id 缓存（get 里已经缓存），updated_at 变了才失效。
        """
        if not self.enabled() or not self.inject_prompt():
            return ""
        rel = await self.get(user_id)
        if not rel.get("exists"):
            return ""
        name = ""
        try:
            subj = getattr(self.plugin.memory, "subjects", None)
            if subj is not None:
                name = str(await subj.display_name(user_id) or "")
        except Exception:
            name = ""
        name = name or user_id

        label = self.label_of(rel)
        bits: list[str] = [f"和你说话的是{name}，你的{label}。"]
        my_call = str(rel.get("my_call") or "").strip()
        their_call = str(rel.get("their_call") or "").strip()
        # 不在文案里用「他/她」：性别猜错了比含糊更尴尬，
        # 而「你叫 X，对方叫 Y」这个说法信息一个不少。
        if my_call and their_call:
            bits.append(f"你叫「{my_call}」，对方叫「{their_call}」。")
        elif my_call:
            bits.append(f"你叫「{my_call}」。")
        elif their_call:
            bits.append(f"对方叫「{their_call}」。")
        tone = str(rel.get("tone") or "").strip()
        if tone:
            bits.append(f"{tone}。")
        boundary = str(rel.get("boundary") or "").strip()
        if boundary:
            bits.append(f"禁区：{boundary}。")

        text = "".join(bits)
        limit = self.max_prompt_chars()
        if len(text) > limit:
            text = text[: max(0, limit - 1)] + "…"
        return text

    # ================================================================ 内部
    def from_row(self, row: dict[str, Any] | None, key: str = "") -> dict[str, Any]:
        """把数据库行还原成标准 dict。给接口层用，别让它伸手进 _hydrate。"""
        return self._hydrate(row, key or str((row or {}).get("user_id") or ""))

    def _blank(self, key: str) -> dict[str, Any]:
        return {
            "user_id": key, "exists": False, "rel_types": [], "primary_type": "",
            "custom_label": "", "my_call": "", "their_call": "", "tone": "", "boundary": "",
            "affinity_floor": None, "freeze_affinity": 0, "pinned": 0, "note": "",
            "source": "", "created_at": 0, "updated_at": 0, "label": "",
        }

    def _hydrate(self, row: dict[str, Any] | None, key: str) -> dict[str, Any]:
        if not row:
            return self._blank(key)
        data = dict(row)
        data["user_id"] = str(data.get("user_id") or key)
        data["exists"] = True
        data["rel_types"] = self._loads(data.get("rel_types"), [])
        if not isinstance(data["rel_types"], list):
            data["rel_types"] = []
        data["freeze_affinity"] = int(data.get("freeze_affinity") or 0)
        data["pinned"] = int(data.get("pinned") or 0)
        data["label"] = self.label_of(data)
        return data

    @staticmethod
    def _loads(value: Any, default: Any) -> Any:
        if isinstance(value, (list, dict)):
            return value
        if not value:
            return default
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return default

    def invalidate(self, user_id: str = "") -> None:
        if user_id:
            self._cache.pop(str(user_id), None)
        else:
            self._cache.clear()
