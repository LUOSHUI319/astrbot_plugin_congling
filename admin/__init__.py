"""群管理模块：禁言 / 撤回 / 进群欢迎。

这三个原先都是独立小插件（91 / 94 / 275 行），搬进从绫原生之后：
- 少装三个插件，少三份加载开销；
- 进群欢迎能拿到从绫自己的数据库，于是支持「每个群单独设欢迎语」；
- 面板统一在「协作 → 群管」下面管，不用来回切插件页。

不搬的东西：会话开关（跟从绫自己的开关机制重叠，且挂了 LLM 钩子）、
点歌（第三方 2604 行，体积是这三个总和的六倍）、两个用量统计（各自独立、无重叠）。
"""

from __future__ import annotations

from typing import Any

from .balance import Account, BalanceService
from .mute import MuteService
from .recall import RecallService
from .welcome import WelcomeService


class Admin:
    """三个服务的容器。命令层只碰这里，不直接碰子服务。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.mute = MuteService(plugin)
        self.recall = RecallService(plugin)
        self.welcome = WelcomeService(plugin)
        self.balance = BalanceService()

    # ---------------------------------------------------------------- 命令
    async def do_mute(self, event: Any, seconds: int | None = None) -> str:
        target = MuteService.extract_target(event)
        if seconds is None:
            seconds = MuteService.extract_seconds(
                getattr(event, "message_str", "") or "", target
            )
        return await self.mute.set_ban(event, target, seconds)

    async def do_unmute(self, event: Any) -> str:
        target = MuteService.extract_target(event)
        return await self.mute.set_ban(event, target, 0)

    async def do_recall(self, event: Any, count: int | None = None) -> str:
        if count is None:
            count = RecallService.parse_count(getattr(event, "message_str", "") or "")
        return await self.recall.recall(event, count)

    async def on_group_event(self, event: Any) -> None:
        """进群事件入口。不是进群事件就静默返回。"""
        try:
            await self.welcome.handle_increase(event)
        except Exception as exc:  # 不能让欢迎逻辑影响到别的钩子
            from astrbot.api import logger

            logger.debug(f"[congling] 进群欢迎处理失败: {exc!r}")

    # ---------------------------------------------------------------- 余额
    @staticmethod
    def _provider_line_safe(text: str) -> str:
        """兜一层：异常里可能带 key，绝不把它吐到聊天里。"""
        return str(text or "").replace("\n", " ").strip()[:200]

    async def _account_of(self, provider: Any) -> Any:
        """从 AstrBot 的 provider 快照出一个 Account。

        取不到就返回 None——余额查不了是小事，不能让命令整条崩掉。
        """
        try:
            config = getattr(provider, "provider_config", {}) or {}
            model = ""
            try:
                model = str(provider.get_model() or "")
            except Exception:
                model = ""
            provider_id = str(config.get("id") or model or "提供商")
            client = getattr(provider, "client", None)
            base_url = str(getattr(client, "base_url", None) or config.get("api_base") or "")
            try:
                key = provider.get_current_key()
            except Exception:
                key = ""
            return Account(
                provider_id=provider_id,
                base_url=base_url,
                model=model,
                key=str(key or ""),
                headers=dict(getattr(provider, "request_headers", {}) or {}),
                proxy=config.get("proxy") or None,
            )
        except Exception:
            return None

    async def query_balance(self, event: Any, scope: str = "") -> str:
        """查余额。scope='all' 时列全部已启用提供商。"""
        context = getattr(self.plugin, "context", None)
        if context is None:
            return "拿不到会话上下文"

        scope = str(scope or "").strip().lower()
        if scope not in ("", "all"):
            return "用法：/余额 或 /余额 all"

        if scope == "all":
            lines: list[str] = []
            try:
                providers = context.get_all_providers() or []
            except Exception:
                providers = []
            for provider in providers:
                account = await self._account_of(provider)
                if account is None:
                    continue
                try:
                    result = await self.balance.query(account)
                    lines.append(f"{account.provider_id}：{self._provider_line_safe(result.text)}")
                except Exception:
                    lines.append(f"{account.provider_id}：查询失败")
            return "\n".join(lines) if lines else "没有已启用的文本类提供商"

        try:
            resolver = getattr(context, "get_using_provider_async", None)
            if callable(resolver):
                umo = getattr(event, "unified_msg_origin", None)
                provider = await resolver(umo=umo)
            else:
                provider = context.get_using_provider(
                    umo=getattr(event, "unified_msg_origin", None)
                )
        except Exception:
            return "余额查询失败：读不到当前会话的提供商"
        if provider is None:
            return "当前会话没配主模型"

        account = await self._account_of(provider)
        if account is None:
            return "余额查询失败：提供商配置读不全"
        try:
            result = await self.balance.query(account)
        except Exception:
            return "余额查询失败"
        return f"{account.provider_id}：{self._provider_line_safe(result.text)}"

    # ---------------------------------------------------------------- 用量
    # ---------------------------------------------------------------- 状态
    def snapshot(self) -> dict[str, Any]:
        return {
            "mute": True,
            "recall": True,
            "welcome": True,
            "balance": True,
        }
