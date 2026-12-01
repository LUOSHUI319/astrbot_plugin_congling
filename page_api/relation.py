"""人物关系的页面接口。

在设计上跟好感度分开：好感度自己会变，关系只有人能改。
所以这里的每一处写操作都要求「人点了一下」，没有自动化的入口。

返回格式沿用老约定：{status, ok, data|message, ts}。
handler 自己 try/except，不让 500 冒到前端。
"""

from __future__ import annotations

import re
import time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import request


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
    """GET 参数可能在 query 里，也可能被前端塞进 body，两边都收。

    AstrBot 的 query 是 PluginMultiDict，不是 dict 子类，isinstance 判断会漏，
    所以只认 .items()。
    """
    data: dict[str, Any] = {}
    try:
        raw = getattr(request, "query", None)
        if callable(raw):
            raw = raw()
        if raw is not None:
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


class RelationMixin:
    """关系增删改查 + 类型容量。"""

    # ------------------------------------------------------------ 工具
    def _mem(self) -> Any:
        """记忆门面。自己拿，不依赖兄弟 mixin —— 这个 mixin 单独测试也能跑。"""
        return getattr(self.plugin, "memory", None)

    def _relations(self) -> Any:
        mem = self._mem()
        return getattr(mem, "relations", None)

    async def _subject_exists(self, key: str) -> bool:
        """只允许给「确认过的主体」标关系。

        不自动建主体：关系是人对人的判断，凭空给一个从没说过话的号码
        标「恋人」，那是自己骗自己。
        """
        try:
            row = await self.plugin.store.fetch_one(
                "SELECT 1 FROM mem_subject WHERE persona_id=? AND user_id=?",
                (self.cfg.persona_id, key),
            )
        except Exception:
            row = None
        return bool(row)

    # ------------------------------------------------------------ 列表
    async def relation_list(self) -> dict[str, Any]:
        """名册 + 容量 + 类型表，一次给全。

        前端画关系网和名册都吃这一份，别再拆成两个请求——
        拆了就会出现「图谱已经画好、名单还是空的」那种半截状态。
        """
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            params = await _params()
            keyword = str(params.get("keyword") or "").strip().lower()
            limit = max(1, min(500, self._int(params.get("limit"), 200)))

            # 一次 JOIN 拿名字和好感度，避免 N+1
            # last_talk_at 来自 affinity：这才是「最后一次说话」，
            # relation.updated_at 是「关系最后一次被改」，两回事，别混。
            rows = await self.plugin.store.fetch_all(
                "SELECT r.*, s.display_name AS display_name, s.msg_count AS msg_count, "
                "       a.score AS score, a.stage AS stage, a.last_talk_at AS last_talk_at "
                "FROM mem_relation r "
                "LEFT JOIN mem_subject s ON s.persona_id=r.persona_id AND s.user_id=r.user_id "
                "LEFT JOIN affinity a ON a.persona_id=r.persona_id AND a.subject_key=r.user_id "
                "WHERE r.persona_id=? "
                "ORDER BY r.pinned DESC, COALESCE(a.score,0) DESC, r.updated_at DESC LIMIT ?",
                (self.cfg.persona_id, limit),
            )
            items: list[dict[str, Any]] = []
            for row in rows:
                data = rel.from_row(row)
                score = float(row.get("score") or 0.0)
                stage = int(row.get("stage") or 0)
                rel_type = str(data.get("primary_type") or "")
                name = str(row.get("display_name") or "")
                if keyword and keyword not in name.lower() and keyword not in data["user_id"]:
                    continue
                items.append({
                    "user_id": data["user_id"],
                    "name": name or data["user_id"],
                    "label": data.get("label") or "",
                    "primary_type": rel_type,
                    "rel_types": data.get("rel_types") or [],
                    "custom_label": data.get("custom_label") or "",
                    "my_call": data.get("my_call") or "",
                    "their_call": data.get("their_call") or "",
                    "tone": data.get("tone") or "",
                    "boundary": data.get("boundary") or "",
                    "note": data.get("note") or "",
                    "pinned": int(data.get("pinned") or 0),
                    "freeze_affinity": int(data.get("freeze_affinity") or 0),
                    "affinity_floor": data.get("affinity_floor"),
                    "score": round(score, 1),
                    "stage": stage,
                    "stage_name": rel_affinity_name(rel, rel_type, stage),
                    "msg_count": int(row.get("msg_count") or 0),
                    "last_talk_at": int(row.get("last_talk_at") or 0),
                    "updated_at": int(data.get("updated_at") or 0),
                    # auto = 好感够了脚本自动记的，手动标的一律是 manual
                    "source": str(data.get("source") or "manual"),
                })
            return _ok({
                "items": items,
                "total": len(items),
                "types": rel.types(),
                "capacity": await rel.capacity(),
                "enabled": rel.enabled(),
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 预填建议
    async def relation_suggest(self) -> dict[str, Any]:
        """给关系表单预填几个格子，省得人从零手打。

        规则简单粗暴但有用：能从画像里搬的就搬，搬不到才留空。
        称呼那一格画像里常是群名片（「望山（定制插件/远程部署）」），
        把括号部分剪掉再填，不然写进提示词很难看。
        """
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            params = await _params()
            key = str(params.get("key") or params.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            mem = self._mem()
            profile = {}
            name = ""
            if mem is not None:
                try:
                    profile = await mem.profiles.get(key) or {}
                except Exception:
                    profile = {}
                try:
                    name = str(await mem.subjects.display_name(key) or "")
                except Exception:
                    name = ""
            fields = profile.get("fields") or {}

            def _clean(value: Any) -> str:
                text = re.sub(r"[（(][^)）]*[)）]", "", str(value or "")).strip()
                # 称呼那一栏常被模型写成一句话（「大猫；全平台网名都叫…；本群群主」），
                # 只取第一段，不然预填出来的名字长得没法放进提示词
                for sep in ("；", ";", "，", ",", "、", "|"):
                    if sep in text:
                        text = text.split(sep)[0].strip()
                        break
                return text[:20]

            my_call = _clean(fields.get("称呼")) or _clean(name) or key
            boundary = str(fields.get("雷点") or "").strip()[:60]
            existing = await rel.get(key)
            return _ok({
                "key": key,
                "name": name or key,
                "my_call": str(existing.get("my_call") or "") or my_call,
                "their_call": str(existing.get("their_call") or ""),
                "tone": str(existing.get("tone") or ""),
                "boundary": str(existing.get("boundary") or "") or boundary,
                "primary_type": str(existing.get("primary_type") or ""),
                "has_profile": bool(profile.get("exists")),
            })
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 写
    async def relation_save(self) -> dict[str, Any]:
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            if not await self._subject_exists(key):
                return _err("这个人还没有记忆，不能先标关系")

            primary = str(body.get("primary_type") or "").strip()
            if primary and not rel.valid_type(primary):
                return _err(f"没有这种关系类型：{primary}")

            payload: dict[str, Any] = {}
            for name in ("my_call", "their_call", "tone", "boundary", "note",
                         "custom_label", "primary_type", "source"):
                if name in body:
                    payload[name] = str(body.get(name) or "")
            for name in ("freeze_affinity", "pinned"):
                if name in body:
                    payload[name] = 1 if body.get(name) else 0
            if "rel_types" in body and isinstance(body["rel_types"], list):
                payload["rel_types"] = [str(x) for x in body["rel_types"]]
            if "affinity_floor" in body:
                floor = body.get("affinity_floor")
                payload["affinity_floor"] = None if floor in (None, "") else self._float(floor)

            # 容量：超了也存，只回报，不拦。数量是心理约束，硬拦会在人最想加的时候咬人。
            capacity = {}
            if primary:
                capacity = await rel.check_capacity(primary, ignore_user=key)

            data = await rel.upsert(key, **payload)

            # 冻结好感度结算：关系表这边的开关要落到 affinity 的 manual_override 上，
            # 否则「冻结」只是一句写在表里的话，没人执行。
            if int(data.get("freeze_affinity") or 0):
                try:
                    await self.plugin.store.execute(
                        "UPDATE affinity SET manual=1 WHERE persona_id=? AND subject_key=?",
                        (self.cfg.persona_id, key),
                    )
                except Exception as exc:
                    logger.debug(f"[congling] 冻结好感度失败: {exc!r}")

            return _ok({
                "relation": data,
                "label": data.get("label"),
                "capacity": capacity,
                "over_capacity": bool(capacity.get("over")),
            })
        except PermissionError as exc:
            return _err(str(exc))
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def relation_delete(self) -> dict[str, Any]:
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            # 只删关系这一行：好感度、画像、记忆都不动。
            # 「解除关系」不等于「把这个人删掉」。
            done = await rel.delete(key)
            return _ok({"deleted": bool(done), "key": key})
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def relation_pin(self) -> dict[str, Any]:
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            body = await _body()
            key = str(body.get("key") or body.get("user_id") or "").strip()
            if not key:
                return _err("缺 key")
            current = await rel.get(key)
            if not current.get("exists"):
                return _err("这个人还没标关系")
            pinned = body.get("pinned")
            target = (1 if pinned else 0) if pinned is not None else (0 if current.get("pinned") else 1)
            data = await rel.upsert(key, pinned=target)
            return _ok({"pinned": int(data.get("pinned") or 0)})
        except Exception as exc:
            return _err(repr(exc)[:200])

    # ------------------------------------------------------------ 类型
    async def relation_types(self) -> dict[str, Any]:
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            return _ok({"types": rel.types(), "capacity": await rel.capacity()})
        except Exception as exc:
            return _err(repr(exc)[:200])

    async def relation_types_save(self) -> dict[str, Any]:
        """保存类型表。

        格式 `key|显示名|上限`。调低上限**不会踢掉已有的人**，
        只会让新分配被拒、界面显示超额——先加后减的事得让人自己处理。
        """
        try:
            rel = self._relations()
            if rel is None:
                return _err("记忆模块未就绪")
            body = await _body()
            raw = body.get("types")
            if not isinstance(raw, list):
                return _err("types 要是列表")

            clean: list[str] = []
            seen: set[str] = set()
            for item in raw:
                parts = [str(x).strip() for x in str(item).split("|")]
                if not parts or not parts[0]:
                    continue
                key = parts[0]
                if not key.replace("_", "").isalnum():
                    return _err(f"类型 key 只能字母数字下划线：{key}")
                if key in seen:
                    continue
                seen.add(key)
                label = parts[1] if len(parts) > 1 and parts[1] else key
                try:
                    cap = int(parts[2]) if len(parts) > 2 and parts[2] else 0
                except (TypeError, ValueError):
                    return _err(f"{key} 的人数上限不是数字")
                clean.append(f"{key}|{label}|{max(0, cap)}")
            if not clean:
                return _err("至少要留一种关系类型")

            saved = False
            saver = getattr(self, "_save_cfg", None)
            if callable(saver):
                saved = bool(await saver({"memory": {"relation": {"types": clean}}}))
            return _ok({"types": clean, "saved": saved,
                        "capacity": await rel.capacity() if clean else {}})
        except Exception as exc:
            return _err(repr(exc)[:200])


def rel_affinity_name(rel: Any, rel_type: str, stage: int) -> str:
    """按关系取阶段名。放在模块里，免得 handler 里到处重复取。"""
    try:
        mem = getattr(rel.plugin, "memory", None)
        affinity = getattr(mem, "affinity", None)
        if affinity is not None:
            return affinity.stage_name(stage, rel_type)
    except Exception:
        pass
    return ""
