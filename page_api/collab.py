"""协作页后端接口（A 期：只读）。

只做两件事：
- `GET  /collab/state`  把 core/reconciler 算出来的快照 + 统计一起返回
- `POST /collab/probe`  强制重新探测对端（清缓存重扫，**不改任何配置**）

写操作（切换归属、应用预设、回滚）属于 B 期，不在本文件里。
放这里的原因是：只读接口先上，页面能看了，再谈让它能改——顺序反了会先在
"按钮按下去没反应"和"改错了没法退"上各踩一次。

统计（stats）放在这里而不是 reconciler：
reconciler 是纯同步的规则判定，一条 SQL 都不该有；这里本来就在 async 上下文里，
而且所有查询都必须能失败——面板宁可不显示数字，也不能因为一条统计拖垮整页。
"""

from __future__ import annotations

import asyncio
import time as _time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import request

# 本文件自带 _ok / _err / _body，不从 . 导入：
# page_api/__init__.py 先 import 各 mixin、之后才定义 _ok/_err，
# 反过来 import 会撞上「partially initialized module」的循环导入。
# 其它 mixin（diary.py / proactive.py …）都是这么处理的，保持一致。


async def _body() -> dict[str, Any]:
    try:
        payload = await request.json(default={})
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _ok(data: Any = None) -> dict[str, Any]:
    return {"status": "ok", "ok": True, "data": data, "ts": int(_time.time())}


def _err(message: str) -> dict[str, Any]:
    return {
        "status": "error",
        "ok": False,
        "message": message,
        "error": message,
        "data": {},
        "ts": int(_time.time()),
    }


def _ago(ts: Any) -> str:
    """时间戳 → 人话。拿不到就空串，不显示"1970"。"""
    try:
        value = float(ts or 0)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    gap = max(0.0, _time.time() - value)
    if gap < 60:
        return "刚刚"
    if gap < 3600:
        return f"{int(gap // 60)} 分钟前"
    if gap < 86400:
        return f"{int(gap // 3600)} 小时前"
    return f"{int(gap // 86400)} 天前"


class CollabMixin:
    """协作页：只读状态 + 统计。"""

    async def collab_state(self) -> dict[str, Any]:
        try:
            from ..core.reconciler import Reconciler

            data = Reconciler(self.plugin).snapshot()
        except Exception as exc:
            logger.debug(f"[congling] 协作快照失败: {exc!r}")
            return _err(f"协作快照没算出来：{exc}")

        # 统计单独兜住：一条查不出来就少一个数字，页面照常
        try:
            data["stats"] = await self._collab_stats()
        except Exception as exc:
            logger.debug(f"[congling] 协作统计失败: {exc!r}")
            data["stats"] = {}

        # 生活协作也单独兜住：没装生活 / 生活没起来，都不该拖垮整页
        try:
            data["life"] = await self._life_state()
        except Exception as exc:
            logger.debug(f"[congling] 生活协作体检失败: {exc!r}")
            data["life"] = {}
        return _ok(data)

    async def collab_probe(self) -> dict[str, Any]:
        """强制重新探测对端。只清缓存重扫，不写任何配置。"""
        try:
            peer = getattr(self.plugin, "peer", None)
            if peer is not None and hasattr(peer, "scan"):
                peer.scan(force=True)
            probe = getattr(self.plugin, "probe", None)
            if probe is not None and hasattr(probe, "refresh"):
                probe.refresh(force=True)
            return await self.collab_state()
        except Exception as exc:
            logger.debug(f"[congling] 协作重新探测失败: {exc!r}")
            return _err(f"重新探测失败：{exc}")

    # ---------------------------------------------------------------- 写入（B 期）
    async def collab_authority(self) -> dict[str, Any]:
        """切换一项归属。body: {key, value}

        这是本插件**唯一**会写另一个插件配置的入口。
        所有真正动手的规则都在 core/reconciler.apply() 里（白名单 + 类型 + 快照），
        这里只负责收参数、把 ValueError 翻译成人话。
        """
        try:
            body = await _body()
            key = str(body.get("key") or "").strip()
            value = str(body.get("value") or "").strip()
            if not key or not value:
                return _err("缺少 key 或 value")
            from ..core.reconciler import Reconciler

            result = Reconciler(self.plugin).apply(key, value)
            snapshot = (await self.collab_state()).get("data") or {}
            return _ok({**result, "state": snapshot})
        except ValueError as exc:
            return _err(str(exc))
        except Exception as exc:
            logger.warning(f"[congling] 协作切换失败: {exc!r}")
            return _err(f"切换失败：{exc}")

    async def collab_preset(self) -> dict[str, Any]:
        """一键方案。body: {name}  —— name 取 emotion / tools / minimal / reset"""
        try:
            body = await _body()
            name = str(body.get("name") or "").strip()
            if not name:
                return _err("缺少方案名")
            from ..core.reconciler import Reconciler

            result = Reconciler(self.plugin).apply_preset(name)
            state = (await self.collab_state()).get("data") or {}
            return _ok({**result, "state": state})
        except ValueError as exc:
            return _err(str(exc))
        except Exception as exc:
            logger.warning(f"[congling] 应用方案失败: {exc!r}")
            return _err(f"应用方案失败：{exc}")

    async def collab_snapshots(self) -> dict[str, Any]:
        try:
            from ..core.reconciler import Reconciler

            return _ok({"items": Reconciler(self.plugin).list_snapshots(20)})
        except Exception as exc:
            return _err(f"读取快照失败：{exc}")

    async def collab_restore(self) -> dict[str, Any]:
        """回滚到某份快照。body: {id}"""
        try:
            body = await _body()
            snapshot_id = str(body.get("id") or "").strip()
            if not snapshot_id:
                return _err("缺少快照 id")
            from ..core.reconciler import Reconciler

            result = Reconciler(self.plugin).restore(snapshot_id)
            state = (await self.collab_state()).get("data") or {}
            return _ok({**result, "state": state})
        except ValueError as exc:
            return _err(str(exc))
        except Exception as exc:
            logger.warning(f"[congling] 协作回滚失败: {exc!r}")
            return _err(f"回滚失败：{exc}")

    # ------------------------------------------------------------ 生活（手札协作）
    async def _life_state(self) -> dict[str, Any]:
        """体检只问开关、版本和人格；绝不请求手札或推算授权总数。"""
        import asyncio
        from ..core.peer_read11 import diary_link
        out = dict(installed=False, version='', grants=None, notes=[], match=False, persona='',
                   solo_persona='', use_congling=None, diary_enabled=self.cfg.bool('diary.enabled', False),
                   life_diary=self.cfg.bool('collab.life_diary', False),
                   cooperate=self.cfg.bool('basic.enabled', True) and self.cfg.bool('collab.enabled', True))
        try:
            row = self.plugin.peer.scan(force=True).get('life', {})
            out.update(installed=bool(row), version=row.get('version', ''))
            inst, pid, status = await asyncio.wait_for(diary_link(self.plugin), .5)
            if inst is not None and inst is row.get('instance'):
                out.update(persona=pid or '', solo_persona=status.get('persona') or '',
                           use_congling=status.get('enabled') is True, match=bool(pid and pid == status.get('persona')))
        except Exception:
            pass
        return out

    async def collab_life(self) -> dict[str, Any]:
        """GET /collab/life —— 生活协作体检，配合 /collab/state 用。"""
        try:
            return _ok({"life": await self._life_state()})
        except Exception as exc:
            return _err(f"生活状态没取到：{exc}")

    async def collab_life_toggle(self) -> dict[str, Any]:
        """POST /collab/life/toggle  body: {enabled: bool}

        只写从绫自己的 collab.life_diary，不碰生活的任何配置——
        跨插件写配置是 reconciler 的地盘，这里不开第二个口子。
        """
        try:
            body = await _body()
            if "enabled" not in body:
                return _err("缺少 enabled")
            enabled = bool(body.get("enabled"))
            raw = getattr(self.plugin, "raw_config", None)
            if isinstance(raw, dict):
                group = raw.get("collab")
                if not isinstance(group, dict):
                    group = {}
                    raw["collab"] = group
                group["life_diary"] = enabled
                save = getattr(raw, "save_config", None)
                if callable(save):
                    try:
                        save()
                    except Exception as exc:
                        logger.warning(f"[congling] 写配置失败: {exc!r}")
            self.cfg.apply({"collab": {"life_diary": enabled}})
            return _ok({"enabled": enabled, "life": await self._life_state()})
        except Exception as exc:
            logger.warning(f"[congling] 切换生活协作失败: {exc!r}")
            return _err(f"没改成：{exc}")

    # ---------------------------------------------------------------- 统计
    async def _collab_stats(self) -> dict[str, Any]:
        """两边各捡几个能一眼看懂的数字。每个都独立 try。"""
        out: dict[str, Any] = {}

        # ---- 从绫：记忆 / 归档 / 主动
        try:
            memory = getattr(self.plugin, "memory", None)
            if memory is not None:
                out["memory_atoms"] = int(await memory.atoms.count())
        except Exception:
            pass

        store = getattr(self.plugin, "store", None)
        if store is not None:
            try:
                row = await store.fetch_one("SELECT COUNT(*) AS c FROM msg_archive")
                out["archive_msgs"] = int((row or {}).get("c") or 0)
            except Exception:
                pass
            try:
                row = await store.fetch_one(
                    "SELECT COUNT(*) AS c FROM proactive_log WHERE at >= ?",
                    (int(_time.time()) - 86400,),
                )
                out["proactive_24h"] = int((row or {}).get("c") or 0)
            except Exception:
                pass
            try:
                row = await store.fetch_one(
                    "SELECT at, text FROM proactive_log ORDER BY at DESC LIMIT 1"
                )
                if row:
                    out["proactive_last"] = {
                        "ago": _ago(row.get("at")),
                        "text": str(row.get("text") or "")[:80],
                    }
            except Exception:
                pass
            # 最近 7 天的开口次数：拿去画迷你柱状图。
            # 时间戳分天放在 Python 里做——SQLite 的 date(...,'localtime')
            # 依赖进程时区，而本插件有自己的 clock（可配北京时间），
            # 两边一旦不一致，柱子就会整体错一格。
            try:
                since = int(_time.time()) - 7 * 86400
                rows = await store.fetch_all(
                    "SELECT at FROM proactive_log WHERE at >= ?", (since,)
                )
                buckets: dict[str, int] = {}
                for item in rows or []:
                    ts = int((item or {}).get("at") or 0)
                    if ts <= 0:
                        continue
                    key = _time.strftime("%m-%d", _time.localtime(ts))
                    buckets[key] = buckets.get(key, 0) + 1
                daily: list[dict[str, Any]] = []
                for offset in range(6, -1, -1):
                    stamp = _time.time() - offset * 86400
                    key = _time.strftime("%m-%d", _time.localtime(stamp))
                    daily.append({"day": key, "count": buckets.get(key, 0)})
                out["proactive_daily"] = daily
            except Exception:
                pass

        # ---- 工具数量
        try:
            registry = getattr(self.plugin, "capabilities", None)
            out["tools"] = len(getattr(registry, "caps", {}) or {})
        except Exception:
            pass

        # ---- 鱼：只读它内存里的 state（不写、不推进）
        try:
            peer = getattr(self.plugin, "peer", None)
            inst = peer.instance("fish") if peer is not None else None
            state = getattr(inst, "state", None)
            if isinstance(state, dict):
                thoughts = state.get("thoughts")
                items: list[str] = []
                if isinstance(thoughts, list):
                    for item in thoughts[:3]:
                        if isinstance(item, dict):
                            text = str(item.get("text") or item.get("title") or "").strip()
                        else:
                            text = str(item or "").strip()
                        if text:
                            items.append(text[:40])
                out["fish"] = {
                    "last_proactive_ago": _ago(state.get("last_proactive")),
                    "thoughts": items,
                    "awaiting_reply": bool(state.get("awaiting_reply")),
                    "desire": round(float(state.get("desire", 0.0) or 0.0), 1),
                }
        except Exception:
            pass

        return out
