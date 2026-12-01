"""群管理：禁言 / 解禁。

原先是独立插件 `astrbot_plugin_group_mute`（91 行），这里搬进从绫原生，
命令名、LLM 工具名都保持不变，避免改口。

为什么值得搬：91 行、两个命令、零钩子、零依赖，独立成插件反而多一层加载开销，
而它和「撤回」几乎总是成对使用（禁完发现禁错了要撤）。
"""

from __future__ import annotations

import re
from typing import Any

from astrbot.api import logger

DEFAULT_SECONDS = 60
MAX_SECONDS = 30 * 24 * 3600


class MuteService:
    """禁言。纯逻辑，不持有插件引用之外的任何状态。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin

    # ---------------------------------------------------------------- 解析
    @staticmethod
    def extract_target(event: Any) -> str:
        """从消息里找被 @ 的人。@全体成员（qq="all"）不算。"""
        try:
            from astrbot.api.message_components import At
        except Exception:
            return ""
        try:
            for seg in event.get_messages():
                if isinstance(seg, At):
                    qq = str(getattr(seg, "qq", "") or "")
                    if qq and qq != "all":
                        return qq
        except Exception:
            pass
        return ""

    @staticmethod
    def extract_seconds(text: str, target: str = "") -> int:
        """取禁言秒数。

        必须剥掉 CQ 码、被 @ 的 QQ 号、以及任何 8 位以上的数字——
        否则「禁言 @1234567890」会把 QQ 号当成 3.8 年。
        """
        raw = text or ""
        raw = re.sub(r"\[CQ:[^\]]*\]", " ", raw)
        if target:
            raw = raw.replace(str(target), " ")
        raw = re.sub(r"target|At|at", " ", raw)
        raw = re.sub(r"\d{8,}", " ", raw)
        nums = re.findall(r"\d+", raw)
        if not nums:
            return DEFAULT_SECONDS
        try:
            return int(nums[-1])
        except (TypeError, ValueError):
            return DEFAULT_SECONDS

    # ---------------------------------------------------------------- 执行
    async def set_ban(self, event: Any, target: str, seconds: int) -> str:
        """seconds=0 即解禁。返回一句人话。"""
        if not target or not str(target).isdigit():
            return "没找到要找的人，@ 一下再发一次"

        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            self_id = ""
        if target == self_id:
            return "这个不行：不能禁言我自己"

        bot = getattr(event, "bot", None)
        try:
            group_id = event.get_group_id()
        except Exception:
            group_id = None
        if bot is None or not group_id:
            return "这个平台没有群禁言"

        seconds = max(0, min(int(seconds), MAX_SECONDS))
        try:
            await bot.call_action(
                "set_group_ban",
                group_id=int(group_id),
                user_id=int(target),
                duration=seconds,
            )
        except Exception as exc:
            logger.warning(f"[congling] 群禁言失败: {exc!r}")
            return f"没禁上：{exc}"

        if seconds <= 0:
            return f"已解禁 {target}"
        if seconds >= 3600:
            return f"已禁言 {target}，{seconds / 3600:.1f} 小时"
        if seconds >= 60:
            return f"已禁言 {target}，{seconds / 60:.1f} 分钟"
        return f"已禁言 {target}，{seconds} 秒"
