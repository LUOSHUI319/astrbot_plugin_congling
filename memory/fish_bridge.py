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

#: 鱼主动发出的**日常**消息（晚安、停聊轻问、随口一句）按日常权重写入：
#: 能被正常回忆到，但不会挤占核心用户画像事实的位置。
REMEMBER_IMPORTANCE_DAILY = 0.45

#: 鱼主动说出去的**事实性**内容（她答应过的事、真做过的事）按重要事实写入 ——
#: 原来一刀切 0.85 会让「晚安」这类日常也占满重要档位，
#: 一刀切 0.45 又会让「我答应过给你带糖」被遗忘曲线随手清掉。所以分两档判。
REMEMBER_IMPORTANCE_FACT = 0.80

#: 事实性判定的关键词（喂进来的是鱼已经生成好的一句话，没有类型标注可用）
FACT_HINTS = (
    "答应", "说好", "约好", "承诺", "记得", "别忘",
    "今天去", "我刚", "已经", "明天要", "下周", "以后",
    "买了", "做了", "写了", "发了", "存了", "改了",
)


def importance_of(text: str) -> float:
    """按内容判这次写回该用哪一档权重。"""
    body = str(text or "")
    if any(hint in body for hint in FACT_HINTS):
        return REMEMBER_IMPORTANCE_FACT
    return REMEMBER_IMPORTANCE_DAILY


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

    def _memory_available(self) -> Any | None:
        svc = getattr(self.plugin, "memory", None)
        if svc is None:
            return None
        try:
            if not self.plugin.cfg.bool("memory.enabled", True):
                return None
        except Exception:
            return None
        # 若本插件已将记忆让位给外部记忆插件（如 LivingMemory），协议直接返回空/False，绝不双写或读旧库
        probe = getattr(self.plugin, "probe", None)
        if probe is not None and callable(getattr(probe, "should_yield", None)):
            try:
                if probe.should_yield("memory"):
                    return None
            except Exception:
                pass
        return svc

    # ---------------------------------------------------------------- 公共
    async def recall(self, umo: str, query: str, limit: int = DEFAULT_LIMIT) -> str:
        svc = self._memory_available()
        if svc is None:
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
                # 跨会话交给配置决定：memory.cross_session_recall（总开关）与
                # memory.cross_session_scope（off / same_user / whitelist / all）四档。
                # 不要在这里硬编码 —— 群聊场景本身就拿不到 actor（retrieve._compat_refs
                # 只对私聊填 actor_ref），天然不跨，硬写只会把 all / whitelist 两档架空。
                cross_session=True,
            )
        except Exception as exc:
            logger.debug(f"[congling] 鱼记忆召回失败: {exc!r}")
            return ""

        if not hits:
            return ""
        lines: list[str] = []
        for hit in hits:
            # 过滤检索器在无相关命中时硬塞的高重要度兜底条目，配合鱼的心宁缺毋滥策略
            if getattr(hit, "weak_related", False):
                continue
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
        svc = self._memory_available()
        if svc is None:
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
                importance=importance_of(body),
            )
            logger.debug(f"[congling] 已写入鱼的一句话（scope={scope} subject={subject}）")
            return True
        except Exception as exc:
            logger.debug(f"[congling] 鱼记忆写回失败: {exc!r}")
            return False
