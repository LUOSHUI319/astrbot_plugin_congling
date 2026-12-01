"""从绫开始 → 鱼的心 记忆桥（单向）。

鱼的心只认两个协议方法：`fish_heart_recall` / `fish_heart_remember`。
本模块把 from 从绫的记忆库（mem_atom）包成那两个方法的实现。

三条铁律：
1. **只单向**。从绫读自己的库、写自己的库，绝不反过来调鱼的任何方法。
   双向调用会同一件事写两遍，记忆原子立刻翻倍。
2. **失败一律降级**。召回失败返回 ""，写回失败返回 False，不抛。
   鱼侧 `_call_memory_bridge` 用 `asyncio.wait_for(..., 2.5s)` 包着，
   抛异常只是白等 2.5 秒。
3. **不猜平台**。鱼给的 umo 第一段是「平台实例 id」（本机是 `default`），
   不是 platform type（`aiocqhttp`）。拿它去算 session_ref 会算错，
   所以这里只按 scope + subject 检索，ref 一律不传。
"""

from __future__ import annotations

import time
from typing import Any

from astrbot.api import logger

#: 鱼主动说出去的话是她真做过的事，按「重要事实」存，别让遗忘曲线随手清掉
REMEMBER_IMPORTANCE = 0.85

#: 单次召回最多几条（鱼那边还会再按自己的预算截断）
DEFAULT_LIMIT = 8


def parse_umo(umo: str) -> tuple[str, str]:
    """`default:FriendMessage:3190568934` → ("private", "3190568934")。

    只认 MessageType 里带 Group 的算群聊，其余一律私聊。
    拿不到三段就返回 ("", "")，调用方据此直接放弃。
    """
    parts = str(umo or "").strip().split(":")
    if len(parts) != 3 or not all(p.strip() for p in parts):
        return "", ""
    _platform_id, msg_type, session_id = (p.strip() for p in parts)
    kind = "group" if "Group" in msg_type else "private"
    return kind, session_id


class FishBridge:
    """鱼的记忆协议实现。所有方法都不抛。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin

    # ---------------------------------------------------------------- 公共
    async def recall(self, umo: str, query: str, limit: int = DEFAULT_LIMIT) -> str:
        svc = getattr(self.plugin, "memory", None)
        if svc is None:
            return ""
        try:
            if not self.plugin.cfg.bool("memory.enabled", True):
                return ""
        except Exception:
            return ""
        query = str(query or "").strip()
        if not query:
            return ""

        kind, session_id = parse_umo(umo)
        if not session_id:
            logger.debug(f"[congling] 鱼记忆召回跳过：umo 不合法 {umo!r}")
            return ""

        scope, subject = ("group", session_id) if kind == "group" else ("user", session_id)
        try:
            k = max(1, min(20, int(limit or DEFAULT_LIMIT)))
        except (TypeError, ValueError):
            k = DEFAULT_LIMIT

        try:
            hits = await svc.recall(
                query,
                scope=scope,
                subject=subject,
                k=k,
                # 跨会话：同一个人在不同房间里说过的话也该想起来。
                # 传 True 是安全的——subject 已经把范围锁到这个人/这个群，
                # 不会捞到别人的私聊（retriever 里还有一层受众过滤）。
                cross_session=True,
            )
        except Exception as exc:
            logger.debug(f"[congling] 鱼记忆召回失败: {exc!r}")
            return ""

        if not hits:
            return ""
        lines: list[str] = []
        for hit in hits:
            text = str(getattr(hit, "text", "") or "").strip()
            if not text:
                continue
            text = text.replace("\n", " ")
            stamp = ""
            created = int(getattr(hit, "created_at", 0) or 0)
            if created:
                try:
                    stamp = time.strftime("%Y-%m-%d", time.localtime(created))
                except (ValueError, OSError):
                    stamp = ""
            prefix = f"({stamp}) " if stamp else ""
            lines.append(f"- {prefix}{text}")
        return "\n".join(lines)

    async def remember(self, umo: str, text: str, ts: float | None = None) -> bool:
        svc = getattr(self.plugin, "memory", None)
        if svc is None:
            return False
        try:
            if not self.plugin.cfg.bool("memory.enabled", True):
                return False
        except Exception:
            return False

        body = str(text or "").strip()
        if not body:
            return False

        kind, session_id = parse_umo(umo)
        if not session_id:
            logger.debug(f"[congling] 鱼记忆写回跳过：umo 不合法 {umo!r}")
            return False

        scope, subject = ("group", session_id) if kind == "group" else ("user", session_id)
        try:
            await svc.write_text(
                body,
                scope=scope,
                subject=subject,
                kind="fact",
                importance=REMEMBER_IMPORTANCE,
            )
            logger.debug(f"[congling] 已写入鱼的一句话（scope={scope} subject={subject}）")
            return True
        except Exception as exc:
            logger.debug(f"[congling] 鱼记忆写回失败: {exc!r}")
            return False
