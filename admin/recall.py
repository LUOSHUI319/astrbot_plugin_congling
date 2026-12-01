"""群管理：撤回。

原先是独立插件 `astrbot_plugin_recall`（94 行）。命令名 `/撤回`、`/recall`、
LLM 工具名 `recall_my_messages` 全部保持不变。

两个容易错的地方（原插件处理得对，照搬）：
1. 「引用了某条消息再发撤回」优先撤那条，而不是傻撤自己最近几条；
2. 群聊要走 `get_group_msg_history`、私聊走 `get_friend_msg_history`，
   两个接口的参数名不一样（group_id vs user_id）。
"""

from __future__ import annotations

from typing import Any

from astrbot.api import logger

MAX_COUNT = 10


class RecallService:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin

    # ---------------------------------------------------------------- 解析
    @staticmethod
    def reply_id(event: Any) -> str:
        """消息里有没有引用；有就返回被引用消息的 id。"""
        try:
            from astrbot.api.message_components import Reply
        except Exception:
            return ""
        try:
            for seg in event.get_messages():
                if isinstance(seg, Reply):
                    rid = getattr(seg, "id", "") or ""
                    if rid:
                        return str(rid)
        except Exception:
            pass
        return ""

    @staticmethod
    def parse_count(text: str) -> int:
        digits = "".join(ch for ch in (text or "") if ch.isdigit())
        if not digits:
            return 1
        try:
            return max(1, min(int(digits), MAX_COUNT))
        except (TypeError, ValueError):
            return 1

    # ---------------------------------------------------------------- 执行
    async def _recent_self_ids(self, event: Any, count: int) -> list[str]:
        """翻历史消息，找出机器人自己最近说的几条。"""
        bot = getattr(event, "bot", None)
        if bot is None:
            return []
        try:
            group_id = event.get_group_id()
        except Exception:
            group_id = None
        self_id = ""
        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            pass

        try:
            if group_id:
                data = await bot.call_action(
                    "get_group_msg_history",
                    group_id=int(group_id),
                    count=max(20, count * 5),
                )
            else:
                data = await bot.call_action(
                    "get_friend_msg_history",
                    user_id=int(event.get_sender_id()),
                    count=20,
                )
        except Exception as exc:
            logger.debug(f"[congling] 拉取历史消息失败: {exc!r}")
            return []

        msgs = (data or {}).get("messages", []) or []
        ids: list[str] = []
        for item in reversed(msgs):
            sender = str(((item or {}).get("sender") or {}).get("user_id", ""))
            if sender == self_id:
                mid = (item or {}).get("message_id")
                if mid:
                    ids.append(str(mid))
                if len(ids) >= count:
                    break
        return ids

    async def recall(self, event: Any, count: int = 1) -> str:
        bot = getattr(event, "bot", None)
        if bot is None:
            return "这个平台撤不了"

        target = self.reply_id(event)
        ids = [target] if target else await self._recent_self_ids(event, count)
        if not ids:
            return "没找到要撤的消息"

        ok = fail = 0
        for mid in ids:
            try:
                await bot.call_action("delete_msg", message_id=int(mid))
                ok += 1
            except Exception as exc:
                fail += 1
                logger.warning(f"[congling] 撤回 {mid} 失败: {exc!r}")

        if ok and not fail:
            return f"撤了 {ok} 条"
        if ok and fail:
            return f"撤了 {ok} 条，{fail} 条没撤掉"
        return "一条都没撤掉，可能已经过了可撤回时间"
