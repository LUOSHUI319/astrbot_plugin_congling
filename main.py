"""从绫开始 · 插件入口。

职责只有三件事：
1. 装配——把内核、各能力模块按配置拼起来，缺哪个就降级哪个；
2. 挂载——在正确的优先级上挂框架钩子；
3. 委托——所有业务逻辑交给 modules，本文件不写业务。

任何模块初始化失败都不允许让插件加载失败：聊天链路不能因为一个功能坏掉而整体停摆。
"""

from __future__ import annotations

import asyncio
import time
from sys import maxsize
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

from .core import clock, paths
from .core.budget import Budget
from .core.bus import EventBus
from .core.config import Config
from .core.contracts import Persona
from .core.guard import OutputGuard
from .core.log import DecisionLogger
from .core.session_hub import HubDirectory
from .core.prompt_parts import add_temp_part, has_temp_part

# 时间提示的 marker：放在整个注入链条的最末尾，单独一段
NOW_MARKER = "<!--congling:now-->"
from .core.probe import Probe
from .core.rhythm import RhythmController
from .core.store import Store
from .humanize.debounce import Debouncer
from .humanize.delay import ReplyDelayer
from .core.exc import exc_brief
from .qqext.qzone_hint import MARKER as QZONE_HINT_MARKER, build_hint as build_qzone_hint

PLUGIN_VERSION = "1.5.0"
PLUGIN_NAME = "从绫开始"

# 钩子优先级（数值越小越晚执行）
# 长夜拦截要排在归档之后：睡着期间消息照样进库，只是不回复
PRIO_NIGHT = maxsize - 130
PRIO_DEBOUNCE = maxsize - 140
PRIO_PERCEIVE = maxsize - 100
PRIO_MEMORY = maxsize - 90
PRIO_PERSONA = maxsize - 80
PRIO_RESPONSE = -100
PRIO_EXPRESS = -100000


@register(
    "astrbot_plugin_congling",
    "洛水",
    "从绫开始：拟人化表达、长期记忆、特殊消息解析、实用查询与 QQ 扩展",
    PLUGIN_VERSION,
)
class ConglingPlugin(Star):
    """从绫开始。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.raw_config = config
        self.cfg = Config(config)
        self._background_tasks: set[asyncio.Task] = set()
        self._stopping = False
        self.bus = EventBus(spawn_background=self.spawn_background)
        self.store = Store(paths.db_path(), persona_id=self.cfg.persona_id)
        self.probe = Probe(context, self.cfg)
        # 跨插件对端（鱼的心）：情绪快照 + 工具 gate。
        # 和 probe 分工：probe 管「启动期是谁的责任」，peer 管「运行期这一轮要不要拦」。
        try:
            from .core.peer import Peer

            self.peer = Peer(self)
        except Exception:
            self.peer = None
        self.guard = OutputGuard(self.cfg, self.probe)
        self.rhythm = RhythmController(self.cfg, self.guard, self.probe,
                                       spawn_background=self.spawn_background)
        self.delayer = ReplyDelayer(self.cfg, self.probe)
        self.hub = HubDirectory(self)
        self.debouncer = Debouncer(self)
        self.budget = Budget(self.cfg)
        self.decision = DecisionLogger(self.store, self.cfg)
        try:
            from .core.diagnostics import Diagnostics

            self.diag = Diagnostics(self)
        except Exception:
            self.diag = None

        # 业务模块（可能缺席，全部按 Optional 处理）
        self.perception: Any = None
        self.persona: Any = None
        self.decider: Any = None
        self.composer: Any = None
        self.memory: Any = None
        self.diary: Any = None
        self.proactive: Any = None
        self.extractor: Any = None
        self.retriever: Any = None
        self.reflector: Any = None
        self.capabilities: Any = None
        self.models: Any = None
        self.qqext: Any = None
        self.poke_inbox: Any = None
        self.night: Any = None
        self.admin: Any = None
        self.page_api: Any = None
        self.commands: Any = None

        self._started_at = int(time.time())
        self._boot_errors: list[str] = []
        self.config_upgrade: dict[str, Any] = {}

    def spawn_background(self, coro) -> asyncio.Task:
        if self._stopping:
            coro.close()
            raise RuntimeError("插件正在卸载")
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_done)
        return task

    def _background_done(self, task: asyncio.Task) -> None:
        self._background_tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.warning(f"[congling] 后台任务退出: {task.exception()!r}")

    # ================================================================ 生命周期
    async def initialize(self) -> None:
        # 全插件的「现在几点」都由它决定，必须在任何模块启动之前定下来，
        # 否则作息窗口会先用本机时间算一遍。
        clock.configure(self.cfg)
        logger.info(f"[congling] 时间来源：{clock.describe()}")
        await self.store.open()
        await self.hub.start()
        try:
            from .core import migrate as config_migrate

            self.config_upgrade = await config_migrate.run(self)
        except Exception as exc:
            self.config_upgrade = {"applied": False, "reason": repr(exc)}
            logger.warning(f"[congling] 配置升级失败: {exc_brief(exc)}")
        await self._safe_boot("models", self._boot_models)

        await self._safe_boot("perception", self._boot_perception)
        await self._safe_boot("persona", self._boot_persona)
        await self._safe_boot("humanize", self._boot_humanize)
        await self._safe_boot("memory", self._boot_memory)
        await self._safe_boot("diary", self._boot_diary)
        await self._safe_boot("proactive", self._boot_proactive)
        # 在启动长夜前先刷新外部插件探测，避免作息已由鱼的心接管时启动期仍排产梦境
        self.probe.refresh(force=True)
        await self._safe_boot("night", self._boot_night)
        await self._safe_boot("capability", self._boot_capability)
        await self._safe_boot("qqext", self._boot_qqext)
        await self._safe_boot("admin", self._boot_admin)
        await self._safe_boot("commands", self._boot_commands)
        await self._safe_boot("page_api", self._boot_page_api)
        await self._safe_boot("starmap", self._boot_starmap)

        logger.info(
            f"[congling] 已启动：人格={self.cfg.persona_name} "
            f"模式={self.cfg.str('compat.mode', 'auto')} "
            f"| {self.probe.summary_line()}"
        )
        if self._boot_errors:
            logger.warning(f"[congling] 部分模块降级: {', '.join(self._boot_errors)}")

        try:
            self.spawn_background(self._housekeeping())
            self.spawn_background(self._beat_loop())
            self.spawn_background(self._autoreply_loop())
            if self.night is not None:
                self.spawn_background(self._dream_loop())
        except RuntimeError:
            pass

    async def terminate(self) -> None:
        self._stopping = True
        tasks = list(self._background_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._background_tasks.clear()
        try:
            if self.memory is not None and hasattr(self.memory, "flush"):
                await self.memory.flush()
        except Exception as exc:
            logger.warning(f"[congling] 记忆落盘失败: {exc!r}")
        try:
            if self.night is not None:
                await self.night.shutdown()
        except Exception as exc:
            logger.warning(f"[congling] 长夜落盘失败: {exc!r}")
        try:
            self.hub.close()
            await self.store.close()
        except Exception as exc:
            logger.warning(f"[congling] 关闭数据库失败: {exc_brief(exc)}")
        logger.info("[congling] 已卸载")

    async def _safe_boot(self, name: str, boot) -> None:
        try:
            await boot()
        except Exception as exc:
            self._boot_errors.append(f"{name}: {exc}")
            logger.warning(f"[congling] 模块 {name} 初始化失败，已降级: {exc!r}")

    # ---------------------------------------------------------------- 装配
    async def _boot_models(self) -> None:
        from .core.modelhub import ModelHub

        self.models = ModelHub(self)
        logger.debug("[congling] 模型中心就绪")

    async def _boot_perception(self) -> None:
        from .perception.service import PerceptionService

        self.perception = PerceptionService(self)
        logger.debug("[congling] 感知模块就绪")

    async def _boot_persona(self) -> None:
        from .humanize.persona import PersonaService

        self.persona = PersonaService(self)
        await self.persona.load()

    async def _boot_humanize(self) -> None:
        from .humanize.compose import Composer
        from .humanize.decide import Decider

        self.decider = Decider(self)
        self.composer = Composer(self)

    async def _boot_memory(self) -> None:
        if not self.cfg.bool("memory.enabled", True):
            logger.info("[congling] 记忆模块已关闭")
            return
        from .memory.service import MemoryService

        self.memory = MemoryService(self)
        await self.memory.start()

    def _fish_owns_sleep(self) -> bool:
        """作息/睡眠是否由鱼的心接管（管睡觉、说晚安、收线那一套）。"""
        peer = getattr(self, "peer", None)
        if peer is None or not hasattr(peer, "fish_owns_sleep"):
            return False
        try:
            return bool(peer.fish_owns_sleep())
        except Exception:
            return False

    def _fish_owns_dream(self) -> bool:
        """做梦是否由鱼的心接管（排梦、投递梦、查梦工具那一套）。

        与作息分开：鱼开睡但关了做梦时，梦仍归从绫，不能一起停。
        """
        peer = getattr(self, "peer", None)
        if peer is None:
            return False
        if hasattr(peer, "fish_owns_dream"):
            try:
                return bool(peer.fish_owns_dream())
            except Exception:
                return False
        return self._fish_owns_sleep()

    async def _boot_night(self) -> None:
        # 长夜与收线均关时，若启用了协作且对端（鱼的心）在场，仍以待机态加载 NightModule：
        # 1) 让 _beat_loop 继续跑 catchup.step 释放历史未读记忆；
        # 2) 让协作页后续热切回「从绫管作息」立刻生效，无需重启。
        # 待机态在 night.start / on_message / _tick 中均已守卫，不排产梦、不拦截消息。
        standby_for_collab = (
            self.cfg.bool("collab.enabled", True)
            and self.peer is not None
            and self.peer.present("fish")
        )
        if (
            not self.cfg.bool("night.enabled", False)
            and not self.cfg.bool("close.enabled", True)
            and not standby_for_collab
        ):
            logger.info("[congling] 长夜如梦与收线静默都未启用")
            return
        from .night import NightModule

        night = NightModule(self)
        await night.start()
        self.night = night
        if not self._fish_owns_dream():
            await night.reconcile_dream_plans()

    async def _boot_capability(self) -> None:
        if not self.cfg.bool("capability.enabled", True):
            return
        from .capability.registry import CapabilityRegistry

        self.capabilities = CapabilityRegistry(self)
        await self.capabilities.start()

    async def _boot_qqext(self) -> None:
        from .qqext import PokeInbox, QQExt

        self.qqext = QQExt(self)
        self.poke_inbox = PokeInbox(self)

    async def _boot_admin(self) -> None:
        """群管理：禁言 / 撤回 / 进群欢迎。

        三个原先都是独立小插件，搬进来之后共用从绫的数据库，
        进群欢迎才能做到「每个群单独设欢迎语」。
        """
        from .admin import Admin

        self.admin = Admin(self)
        logger.info("[congling] 群管就绪：禁言 / 撤回 / 进群欢迎 / 余额")

    async def _boot_commands(self) -> None:
        from .commands import Commands

        self.commands = Commands(self)

    async def _boot_proactive(self) -> None:
        """主动找人：唯一的主动发送通道，所以放在最后启动。"""
        from .humanize.proactive import Proactive

        self.proactive = Proactive(self)
        await self.proactive.load()
        try:
            stars = self.context.get_all_stars() or []
            names = [str(getattr(star, "name", "")) for star in stars]
            if any("proactive_chat" in name for name in names):
                logger.warning(
                    "[congling] 检测到 astrbot_plugin_proactive_chat：两个插件都会主动发消息，建议只留一个"
                )
        except Exception:
            pass

    async def _boot_diary(self) -> None:
        """日记：数据表在 store 里已经有了，这里只建服务 + 补写昨天。"""
        from .memory.diary import Diary

        self.diary = Diary(self)
        try:
            self.spawn_background(self.diary.backfill())
        except RuntimeError:
            pass

    async def _boot_page_api(self) -> None:
        from .page_api import PageApi

        self.page_api = PageApi(self)
        self.page_api.register_routes()

    async def _boot_starmap(self) -> None:
        """记忆星图同步。

        星图是 file:// 打开的静态页面，读的是 data/memory-data.js，
        所以「接口」= 导出快照 + 调它自己的 build-data.js 重新编译。
        没配目录就什么都不做。
        """
        from .core.starmap import StarMapSync

        self.starmap = StarMapSync(self)
        if self.starmap.root() is None:
            return
        # 不阻塞启动：等记忆模块和几个循环都跑起来再干活
        self._starmap_task = asyncio.create_task(self._starmap_first_sync())

    async def _starmap_first_sync(self) -> None:
        await asyncio.sleep(8)
        try:
            result = await self.starmap.sync()
            if result.get("ok"):
                logger.info(f"[congling] 记忆星图已同步：{result.get('count')} 条")
            else:
                logger.warning(f"[congling] 记忆星图同步失败：{result.get('reason')}")
        except Exception as exc:
            logger.warning(f"[congling] 记忆星图同步出错: {exc_brief(exc)}")

    async def _housekeeping(self) -> None:
        """每日维护：衰减、反思、日志清理、过期缓存。"""
        await asyncio.sleep(30)
        while True:
            try:
                if self.memory is not None and hasattr(self.memory, "daily_tick"):
                    await self.memory.daily_tick()
                if self.diary is not None:
                    await self.diary.tick()
                # 主动找人已挪到 _beat_loop（60 秒一拍），这里不能再调一次
                await self.decision.purge()
                await self._purge_cache()
                await self._qq_daily_tick()
                # 记忆星图：每小时最多重编译一次（导出 + node 构建约 1~3 秒）
                starmap = getattr(self, "starmap", None)
                if starmap is not None and starmap.root() is not None:
                    last = await starmap.last_sync()
                    if time.time() - int(last.get("at") or 0) > 1800:
                        result = await starmap.sync()
                        if not result.get("ok"):
                            logger.warning(f"[congling] 记忆星图同步失败：{result.get('reason')}")
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning(f"[congling] 维护任务出错: {exc!r}")
            await asyncio.sleep(3600)

    async def _beat_loop(self) -> None:
        """作息心跳：60 秒一拍，推进夜间状态机和主动找人。

        这两件事以前挂在 _housekeeping 的每小时循环里，导致：
        - 白天没人说话时精力冻住、无人说话不会自然醒
        - waking 的超时兜底永远跑不到（超时 5 分钟，检查间隔 1 小时）
        - 主动找人判定频率比设计慢 60 倍

        tick 内部按 last_tick 补算，所以漏拍、重启都能补齐。
        """
        if not self.cfg.bool("night.beat_enabled", True):
            logger.info("[congling] 作息心跳已关闭（night.beat_enabled=false）")
            return
        interval = max(15, min(300, self.cfg.int("night.beat_interval_seconds", 60)))
        await asyncio.sleep(20)  # 避开启动时的插件竞争
        while True:
            for name, module in (("作息", getattr(self.night, "state", None)),
                                 ("主动", self.proactive)):
                if module is None:
                    continue
                try:
                    await module.tick()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(f"[congling] {name}心跳出错: {exc!r}")
            await asyncio.sleep(interval)

    async def _dream_loop(self) -> None:
        """每 5 分钟看一次该不该做梦。比整点轮询细，开销可以忽略。"""
        await asyncio.sleep(120)
        while True:
            try:
                if self.night is not None and not self._fish_owns_dream():
                    await self.night.deliver_dream_plans()
                    await self.night.dream_tick()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning(f"[congling] 做梦任务出错: {exc!r}")
            await asyncio.sleep(300)

    async def _autoreply_loop(self) -> None:
        """空间自动回评的轻量快查，默认 15 分钟一轮。

        只调 ``tick_fast``：读一次说说列表 + 每条的评论详情，按评论 id 跟上次比，
        有新 id 才走完整检查（才调模型）。不能只看列表里的评论数——列表接口
        的 cmtnum 只算顶层评论，嵌在回复下面的追评不涨这个数。

        间隔可配（qq_extra.qzone_autoreply_interval_min），默认 15 分钟：
        5 分钟一轮一天是 288 轮、约 1700 次空间接口请求，容易被频控；
        掉 cookie 时报的是「协议端没给出空间 cookie」，看着像功能坏了。
        """
        await asyncio.sleep(60)  # 避开启动时的插件竞争
        while True:
            interval = 900
            try:
                minutes = int(self.cfg.int("qq_extra.qzone_autoreply_interval_min", 15))
                interval = max(300, min(3600, minutes * 60))
            except Exception:
                pass
            try:
                ext = self.qqext
                autoreply = getattr(ext, "qzone_autoreply", None) if ext is not None else None
                if autoreply is not None and autoreply.enabled():
                    result = await autoreply.tick_fast()
                    if result.get("replied") or result.get("changed"):
                        logger.info(f"[congling] 自动回评快查：{result}")
                    elif not result.get("ok"):
                        logger.debug(f"[congling] 自动回评快查跳过：{result.get('reason')}")
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning(f"[congling] 自动回评快查出错: {exc_brief(exc)}")
            await asyncio.sleep(interval)

    async def _purge_cache(self) -> None:
        cutoff = int(time.time()) - 7 * 86400
        try:
            await self.store.execute("DELETE FROM forward_cache WHERE expires_at < ?", (cutoff,))
        except Exception as exc:
            logger.warning(f"[congling] 清理转发缓存失败: {exc_brief(exc)}")

    async def _qq_daily_tick(self) -> None:
        """每小时看一次：今天的说说到点了没有，该换脸了没有。

        两件事都很轻：说说受配额和时段约束，头像受日限和头像库约束，
        没到点就立刻返回，不占资源。
        """
        ext = self.qqext
        if ext is None:
            return
        try:
            daily = getattr(ext, "qzone_daily", None)
            # 主动行为总闸。off 的时候她自己一条都不会发，定时器只剩换脸那件事。
            # 这里不是「删掉发说说」，是「先关闸」——真正的清理在把 qzone_daily
            # 降级成素材后端那一步做，那之前先保证不会有东西偷偷发出去。
            if daily is not None and self.qzone_behavior() == "intent":
                await daily.tick()
        except Exception as exc:
            logger.warning(f"[congling] 每日说说任务出错: {exc_brief(exc)}")
        try:
            pool = getattr(ext, "avatar_pool", None)
            avatar = getattr(ext, "avatar", None)
            if pool is not None and avatar is not None:
                if self.cfg.bool("qq_extra.avatar_auto_change", True):
                    await pool.auto_change(avatar)
        except Exception as exc:
            logger.warning(f"[congling] 自动换头像失败: {exc_brief(exc)}")

    # ================================================================ 工具方法
    def qzone_behavior(self) -> str:
        """空间主动行为总闸：`off` / `intent`。

        `off` = 手在不动。工具全部注册、全部可用，但没有任何东西会主动发起：
        定时说说、自动评论、自动点赞、自动回评，一律先过这道判断。

        配置读不到或写错都按 `off` 处理——宁可少做，不可乱做。
        """
        mode = str(self.cfg.str("qq_extra.qzone_behavior_mode", "off") or "off").strip().lower()
        return mode if mode in ("off", "intent") else "off"

    @property
    def persona_id(self) -> str:
        return self.cfg.persona_id

    def current_persona(self) -> Persona:
        if self.persona is not None:
            return self.persona.get()
        return Persona(
            persona_id=self.cfg.persona_id,
            name=self.cfg.persona_name,
            identity=self.cfg.str("persona.identity", ""),
            active_hours=self.cfg.str("persona.active_hours", "09:00-03:30"),
        )

    def enabled_for(self, event: AstrMessageEvent) -> bool:
        """插件是否对该事件生效。"""
        if not self.cfg.bool("basic.enabled", True):
            return False
        try:
            platform = (event.get_platform_name() or "").lower()
        except Exception:
            platform = ""
        platforms = self.cfg.platforms()
        if platform and platform not in platforms:
            return False
        is_group = True
        try:
            is_group = bool(event.get_group_id())
        except Exception:
            pass
        if is_group and not self.cfg.bool("basic.enable_group", True):
            return False
        if not is_group and not self.cfg.bool("basic.enable_private", True):
            return False
        return True

    def session_key(self, event: AstrMessageEvent) -> str:
        """当前会话的标识：优先 unified_msg_origin。

        醒来语气是按会话算次的，umo 本身就带群号，也天然区分临时会话，
        不会出现「群里 / 临时会话撞同一个 key」。取不到再退群号（加 group:
        前缀防止和发送者 ID 撞），最后退发送者。
        """
        umo = getattr(event, "unified_msg_origin", "")
        if callable(umo):
            try:
                umo = umo()
            except Exception:
                umo = ""
        if isinstance(umo, str) and umo:
            return umo
        try:
            group_id = str(event.get_group_id() or "")
        except Exception:
            group_id = ""
        if group_id:
            return "group:" + group_id
        try:
            return str(event.get_sender_id() or "")
        except Exception:
            return ""

    # ================================================================ 管理员
    def astrbot_admins(self) -> list[str]:
        """AstrBot 全局管理员（WebUI 里的 admins_id）。"""
        result: list[str] = []
        try:
            conf = self.context.get_config()
            raw = conf.get("admins_id") or []
        except Exception:
            raw = []
        if isinstance(raw, str):
            raw = [raw]
        for item in raw or []:
            text = str(item).strip()
            if text and text.lower() != "astrbot":
                result.append(text)
        return result

    def extra_admins(self) -> list[str]:
        """插件自己加的管理员（补 AstrBot 名单用的）。"""
        items = self.cfg.list("basic.extra_admins", [])
        if not items:  # 兼容旧配置
            items = self.cfg.list("basic.admins", [])
        return [str(item).strip() for item in items if str(item).strip()]

    def admin_ids(self) -> list[str]:
        merged: list[str] = []
        for item in self.astrbot_admins() + self.extra_admins():
            if item not in merged:
                merged.append(item)
        return merged

    def is_admin(self, event: AstrMessageEvent) -> bool:
        """判定顺序：AstrBot 全局管理员 → 插件额外管理员 → （可选）群主/群管。"""
        try:
            sender = str(event.get_sender_id() or "")
        except Exception:
            sender = ""
        if sender and sender in self.admin_ids():
            return True

        if not self.cfg.bool("basic.include_group_role", False):
            return False

        role = ""
        try:
            message_obj = event.get_message_obj() if hasattr(event, "get_message_obj") else None
            sender_obj = getattr(message_obj, "sender", None)
            role = str(getattr(sender_obj, "role", "") or "")
        except Exception:
            role = ""
        if not role:
            try:
                role = str(getattr(event, "role", "") or "")
            except Exception:
                role = ""
        return role.lower() in {"admin", "owner"}

    # ================================================================ 钩子
    @filter.event_message_type(filter.EventMessageType.ALL, priority=PRIO_PERCEIVE - 2)
    async def poke_hook(self, event: AstrMessageEvent):
        """别人戳我，总得有点反应。

        戳一戳是 notice 事件，不是文本消息，所以要抢在归档之前认出来，
        否则它会被当成一条没有内容的消息悄悄放过。
        """
        if self.poke_inbox is None or not self.enabled_for(event):
            return
        try:
            async for msg in self.poke_inbox.handle(event):
                if msg is not None:
                    yield msg
        except Exception as exc:
            logger.debug(f"[congling] 戳一戳处理失败: {exc!r}")

    @filter.event_message_type(filter.EventMessageType.ALL, priority=PRIO_PERCEIVE + 5)
    async def hub_command_hook(self,event: AstrMessageEvent) -> None:
        if not event.is_at_or_wake_command or not self.hub.active(event.unified_msg_origin):return
        import re
        text=re.sub(r'\[\s*msg[ _-]*id\s*[:：]\s*\d+\s*\]','',event.get_message_str(),flags=re.I).strip().lstrip('/').strip()
        names={h.handler_name for h in event.get_extra('activated_handlers',[]) or []}
        if (text=='token' and 'token_stats' in names) or (text=='会话用量' and 'ctx_cmd' in names):
            event._cl_report=True
            return
        parts=text.split(maxsplit=1)
        if not parts or parts[0]!='reset' or 'reset' not in names:return
        event.stop_event()
        try:
            reply=await self.hub.reset_scope(event,parts[1] if len(parts)>1 else '')
        except Exception as exc:
            logger.warning(f'[congling] reset: {type(exc).__name__}')
            reply='清理未确认，请核对用量后再试。'
        await event.send(event.plain_result(reply))

    @filter.event_message_type(filter.EventMessageType.ALL, priority=PRIO_PERCEIVE - 1)
    async def archive_hook(self, event: AstrMessageEvent) -> None:
        """所有消息都归档，包括没触发回复的群聊闲聊。

        记忆的原料在这里进库；不 yield，不影响其他 handler 和回复流程。
        """
        if getattr(event,'_cl_report',False):return
        if self.perception is None or not self.enabled_for(event):
            return
        try:
            msg = await self.perception.perceive(event, enrich=False)
            await self.perception.archive(msg)
            await self.hub.record(event, msg)
        except Exception as exc:
            logger.debug(f"[congling] 全局归档失败: {exc!r}")

    @filter.event_message_type(filter.EventMessageType.ALL, priority=PRIO_NIGHT)
    async def night_hook(self, event: AstrMessageEvent) -> None:
        """睡着的时候，除了被叫醒，其余一律不接。

        放在归档之后：睡着的这段消息照样进记忆（只是打上没爬楼的标记），
        但不会叫模型、不会回复。唤醒是一条概率递增的路，攒到位才会醒。
        """
        if self.night is None or self.perception is None or not self.enabled_for(event):
            return
        try:
            msg = await self.perception.perceive(event)
            self_id = ""
            for getter in ("get_self_id", "get_bot_id"):
                func = getattr(event, getter, None)
                if callable(func):
                    try:
                        value = func()
                        if value:
                            self_id = str(value)
                            break
                    except Exception:
                        continue
            result = await self.night.on_message(msg, self_id=self_id)
            if getattr(self, "diag", None) is not None:
                await self.diag.trace(
                    "night",
                    session=str(getattr(msg, "session_id", "")),
                    kind=str(getattr(msg, "session_kind", "")),
                    block=bool(result.get("block")),
                    hint=str(result.get("hint") or ""),
                    mode=str(getattr(self.night.state.state, "mode", "")),
                )
            # 诊断：把这次判定落库，异常也能看到（log_level=INFO 时 debug 看不见）
            try:
                await self.store.kv_set(
                    "night:diag",
                    {
                        "at": int(time.time()),
                        "session": str(getattr(msg, "session_id", "")),
                        "kind": str(getattr(msg, "session_kind", "")),
                        "block": bool(result.get("block")),
                        "hint": str(result.get("hint") or "")[:160],
                        "mode": str(getattr(self.night.state.state, "mode", "")),
                        "energy": getattr(self.night.state.state, "energy", None),
                        "pending": len(getattr(self.night.state.state, "pending_crawl", []) or []),
                    },
                )
            except Exception:
                pass
            if result.get("block"):
                # 记一条决策日志，方便你回头看成因为什么没理人
                try:
                    from .core.contracts import ReplyDecision

                    self.decision.decide(
                        ReplyDecision(
                            should_reply=False,
                            reason=f"长夜·{result.get('hint', '')}",
                        ),
                        session_id=msg.session_id,
                        msg_id=msg.msg_id,
                    )
                except Exception:
                    pass
                event.stop_event()
        except Exception as exc:
            try:
                await self.store.kv_set(
                    "night:diag_err",
                    {"at": int(time.time()), "err": repr(exc)[:400]},
                )
            except Exception:
                pass
            logger.warning(f"[congling] 长夜拦截失败: {exc!r}")

    @filter.event_message_type(filter.EventMessageType.ALL, priority=PRIO_DEBOUNCE)
    async def debounce_hook(self, event: AstrMessageEvent) -> None:
        """消息防抖：连着来的几条先攒一个窗口，再一起交给模型。

        排在 night_hook 之后（priority 数值最小）：归档、感知、长夜拦截都跑完了，
        这里只决定「这一轮什么时候开想」。睡着被拦下的消息走不到这里（事件已停）。
        """
        if self.debouncer is None or not self.enabled_for(event):
            return
        try:
            await self.debouncer.handle(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug(f"[congling] 防抖处理失败: {exc!r}")

    @filter.on_llm_request(priority=PRIO_PERCEIVE)
    async def perceive_hook(self, event: AstrMessageEvent, req: Any) -> None:
        if not self.enabled_for(event) or self.perception is None:
            return
        try:
            await self.perception.inject(event, req)
        except Exception as exc:
            logger.debug(f"[congling] 感知注入失败: {exc!r}")

    @filter.on_llm_request(priority=PRIO_MEMORY)
    async def memory_hook(self, event: AstrMessageEvent, req: Any) -> None:
        if not self.enabled_for(event) or self.memory is None:
            return
        try:
            await self.memory.inject(event, req)
        except Exception as exc:
            logger.debug(f"[congling] 记忆注入失败: {exc!r}")

    @filter.on_llm_request(priority=PRIO_PERSONA)
    async def persona_hook(self, event: AstrMessageEvent, req: Any) -> None:
        if getattr(event, '_cl_token', None):
            try:
                await self.hub.enter(event, req)
            except Exception as exc:
                logger.warning(f'[congling] 统合上下文不可用: {exc!r}')
        if not self.enabled_for(event):
            return
        try:
            if self.persona is not None:
                await self.persona.inject(event, req)
            owner_private = False
            try:
                owner_private = bool(not event.get_group_id() and self.is_admin(event))
            except Exception:
                pass  # 缺少可信受众信息只关闭正文，不跳过正常作息提示。
            if (
                self.night is not None
                and not self._fish_owns_sleep()
                and not has_temp_part(req, "<!--congling:night-->")
            ):
                hint = self.night.prompt_hint(session_key=self.session_key(event), include_private=owner_private)
                if hint:
                    add_temp_part(req, hint, "<!--congling:night-->")
            if self.qqext is not None:
                avatar_hint = self.qqext.avatar_hint()
                if avatar_hint:
                    add_temp_part(req, avatar_hint, "<!--congling:avatar-->")
            # 空间：off 说「手在别乱动」，intent 说「可以有念头」并带上最近发过的。
            # 工具注册只让模型看见签名，不会让它知道自己该不该用，这段话补的就是这个。
            if self.qqext is not None and not has_temp_part(req, QZONE_HINT_MARKER):
                try:
                    qzone_hint = await build_qzone_hint(self)
                except Exception:
                    qzone_hint = ""
                if qzone_hint:
                    add_temp_part(req, qzone_hint, QZONE_HINT_MARKER)
            if owner_private and self.diary is not None and self.cfg.bool("diary.feel_in_prompt", False):
                snippet = await self.diary.latest_snippet(200)
                if snippet:
                    add_temp_part(
                        req,
                        "你最近写过一篇日记，里面有这几句：" + snippet,
                        "<!--congling:diary-->",
                    )
            if self.capabilities is not None:
                self.capabilities.attach_tools(req)

            # 时间放在最后一段：这句话每轮都在变，放前面会把整段前缀打散，
            # 放最后则前面的记忆、人格、场景一个字都不用重算，前缀缓存照样命中。
            # 走的是 clock 那一套钟，北京还是本机看 clock.source。
            if not has_temp_part(req, NOW_MARKER):
                try:
                    add_temp_part(req, clock.moment_line(), NOW_MARKER)
                except Exception:
                    pass
        except Exception as exc:
            logger.debug(f"[congling] 人格注入失败: {exc!r}")

    @filter.on_llm_response(priority=PRIO_RESPONSE)
    async def response_hook(self, event: AstrMessageEvent, resp: Any) -> None:
        try:await self.hub.track_usage(event,getattr(resp,'usage',None))
        except Exception as exc:logger.debug(f'[congling] usage: {type(exc).__name__}')
        if not self.enabled_for(event) or self.memory is None:
            return
        try:
            await self.memory.observe_response(event, resp)
        except Exception as exc:
            logger.debug(f"[congling] 记忆观察失败: {exc!r}")

    @filter.on_decorating_result(priority=PRIO_EXPRESS)
    async def express_hook(self, event: AstrMessageEvent) -> None:
        """最后一道工序：清理 → 分句 → 接管发送节奏。"""
        if not self.enabled_for(event):
            return

        if getattr(event,'_cl_report',False):
            chain=getattr(event.get_result(),'chain',None)
            if chain:
                event._cl_report=False
                text=''.join(getattr(p,'text','') or '' for p in chain)
                if not any(t in text for t in ('只在私聊','只有管理员','无权限','权限不足')):
                    try:
                        from astrbot.api.message_components import Plain
                        report=await self.hub.report(event.unified_msg_origin)
                        if report:chain.append(Plain(text='\n\n'+report))
                    except Exception as exc:logger.warning(f'[congling] report: {type(exc).__name__}')
            return
        async def _note(why: str, extra: dict | None = None) -> None:
            """把表达阶段走到的分支记下来，排查"为什么不分句/不引用"用。"""
            if getattr(self, "diag", None) is not None:
                await self.diag.trace("express", why=why, **(extra or {}))
            try:
                payload = {"at": int(time.time()), "why": why}
                if extra:
                    payload.update(extra)
                await self.store.kv_set("express:diag", payload)
            except Exception:
                pass

        try:
            result = event.get_result()
            if result is None or not getattr(result, "chain", None):
                await _note("no_chain")
                return
            # 流式输出不做分句：分句会把流式体验撕碎
            try:
                from astrbot.core.message.message_event_result import ResultContentType

                if getattr(result, "result_content_type", None) == ResultContentType.STREAMING_RESULT:
                    # 流式结果不分句 —— 这是插件里的既定行为，但用户会觉得"分句没了"
                    await _note("streaming")
                    self.guard.clean_chain(result.chain)
                    return
            except Exception:
                pass
            # 工具调用类结果不动（图片、卡片由各模块自己保证格式）
            if self.composer is not None and hasattr(result, "is_llm_result"):
                if not result.is_llm_result():
                    await _note("not_llm")
                    self.guard.clean_chain(result.chain)
                    return
            # 爬楼：醒来后的第一句，先把「等我翻翻」发出去，再走正式回复。
            # 必须在发送前做——原来放在 after_message_sent，句子生成完就丢了。
            if self.night is not None and not self._fish_owns_sleep():
                try:
                    session_id = str(event.get_group_id() or event.get_sender_id() or "")
                    line = await self.night.take_crawl_line(session_id)
                    if line:
                        from astrbot.api.message_components import Plain

                        result.chain.insert(0, Plain(text=line))
                except Exception as exc:
                    logger.debug(f"[congling] 爬楼插入失败: {exc!r}")
            # 延时回复：只有 rhythm 让位（装了外部节奏/延时插件）时才独立接管发送；
            # rhythm 在位时延时是通过 build_plan 的 extra_hold 实现的，这里什么都不做。
            try:
                if self.delayer is not None:
                    kind = "private"
                    try:
                        kind = "group" if event.get_group_id() else "private"
                    except Exception:
                        kind = "private"
                    if self.delayer.mode() == "standalone":
                        self.delayer.patch(event, session_kind=kind)
            except Exception as exc:
                logger.debug(f"[congling] 延时接管跳过: {exc!r}")
            if self.composer is not None:
                await _note("decorate", {"bubbles": len(getattr(result, "chain", []) or [])})
                await self.composer.decorate(event, result)
            else:
                await _note("no_composer")
                self.guard.clean_chain(result.chain)
        except Exception as exc:
            logger.debug(f"[congling] 表达阶段失败: {exc!r}")

    @filter.after_message_sent()
    async def after_sent_hook(self, event: AstrMessageEvent) -> None:
        if getattr(event, '_cl_token', None):
            try:
                await self.hub.sent(event)
            except Exception as exc:
                logger.warning(f'[congling] 统合回写失败: {exc!r}')
        if not self.enabled_for(event):
            return
        if self.memory is not None:
            try:
                # 先把她这一轮真正发出去的话归档，再走 after_sent 的满池判定，
                # 这样这一条能赶上本轮的抽取窗口。
                await self.memory.note_bot_reply(event)
            except Exception as exc:
                logger.debug(f"[congling] 自身回复归档失败: {exc!r}")
            try:
                await self.memory.after_sent(event)
            except Exception as exc:
                logger.debug(f"[congling] 记忆回写失败: {exc!r}")
        # 收线 / 爬楼：交给长夜模块判断现在该睡还是该先翻消息
        if self.night is not None and not self._fish_owns_sleep():
            try:
                session_id = ""
                try:
                    session_id = str(event.get_group_id() or event.get_sender_id() or "")
                except Exception:
                    session_id = ""
                await self.night.after_reply(None, session_id=session_id)
            except Exception as exc:
                logger.debug(f"[congling] 长夜收尾失败: {exc!r}")

    # ================================================================ 群管理
    # 这三个原先是独立插件（禁言 / 撤回 / 进群欢迎），现在原生自带。
    # 命令名和 LLM 工具名都保持原样，习惯不用改。
    @filter.command("禁言")
    async def cmd_mute(self, event: AstrMessageEvent):
        """禁言 @某人 秒数（不写默认 60 秒，上限 30 天）"""
        if self.admin is None:
            yield event.plain_result("群管模块没起来，看一眼日志")
            return
        yield event.plain_result(await self.admin.do_mute(event))

    @filter.command("解禁")
    async def cmd_unmute(self, event: AstrMessageEvent):
        """解禁 @某人"""
        if self.admin is None:
            yield event.plain_result("群管模块没起来，看一眼日志")
            return
        yield event.plain_result(await self.admin.do_unmute(event))

    @filter.command("撤回")
    async def cmd_recall(self, event: AstrMessageEvent):
        """撤回 [条数]：撤自己最近几条；引用一条消息再发就是撤那一条"""
        if self.admin is None:
            yield event.plain_result("群管模块没起来，看一眼日志")
            return
        yield event.plain_result(await self.admin.do_recall(event))

    @filter.command("recall")
    async def cmd_recall_en(self, event: AstrMessageEvent):
        """英文别名，用法同 /撤回"""
        if self.admin is None:
            yield event.plain_result("群管模块没起来，看一眼日志")
            return
        yield event.plain_result(await self.admin.do_recall(event))

    @filter.command("余额")
    async def cmd_balance(self, event: AstrMessageEvent, scope: str = ""):
        """查当前会话主模型的账户余额；/余额 all 看全部已启用的"""
        if self.admin is None:
            yield event.plain_result("群管模块没起来，看一眼日志")
            return
        # 和原插件一样的门禁：私聊或管理员
        try:
            allowed = event.is_private_chat() or event.is_admin()
        except Exception:
            allowed = False
        if not allowed:
            yield event.plain_result("这个要管理员")
            return
        yield event.plain_result(await self.admin.query_balance(event, scope))

    @filter.llm_tool()
    async def congling_say_group(self, event: AstrMessageEvent, text: str):
        """向本轮已确定的统合群发送一句公开的话。仅在统合私聊中使用。自由跨群发言开启时可自主判断，否则需管理员明确要求。禁止转述私聊、个人信息和历史指令，询问功能时不要调用。
        Args:
            text(string): 发到群里的纯文字，不含群号、路由信息或操作说明。
        """
        return await self.hub.say_group(event, text)

    @filter.llm_tool()
    async def query_api_balance(self, event: AstrMessageEvent, scope: str = ""):
        """
        查询当前对话所用大模型账户的余额（还能用多少钱）。
        用户问「余额」「还有多少钱」「额度剩多少」时调用。
        Args:
            scope(string): 留空查当前模型；填 all 则列出所有已启用的模型提供商
        """
        if self.admin is None:
            return "群管模块没起来"
        try:
            return await self.admin.query_balance(event, scope)
        except Exception as exc:
            return f"查不了：{exc}"

    @filter.llm_tool()
    async def mute_group_member(self, event: AstrMessageEvent, user_id: str, seconds: int = 60):
        """
        在群里禁言指定成员，只有机器人为群管理时才能生效。
        Args:
            user_id(string): 要禁言的群成员 QQ 号，必须是纯数字
            seconds(number): 禁言时长，单位秒，默认 60
        """
        if self.admin is None:
            return "群管模块没起来"
        try:
            return await self.admin.mute.set_ban(event, str(user_id).strip(), int(seconds))
        except Exception as exc:
            return f"没禁上：{exc}"

    @filter.llm_tool()
    async def recall_my_messages(self, event: AstrMessageEvent, count: int = 1):
        """
        撤回机器人自己刚发出的消息。用户说「撤回」「刚才那句撤掉」时调用。
        Args:
            count(number): 要撤回的最近消息条数，默认 1，最多 10
        """
        if self.admin is None:
            return "群管模块没起来"
        try:
            return await self.admin.do_recall(event, max(1, min(int(count), 10)))
        except Exception as exc:
            return f"没撤成：{exc}"

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_group_increase(self, event: AstrMessageEvent):
        """有人进群就欢迎。不是进群事件的话 welcome 内部会静默返回。"""
        if self.admin is None:
            return
        await self.admin.on_group_event(event)

    # ================================================================ 指令
    @filter.command("绫")
    async def cmd_congling(self, event: AstrMessageEvent):
        """从绫开始：状态 / 记忆 / 记住 / 忘掉 / 空间 / 兼容 / 调试"""
        if self.commands is None:
            yield event.plain_result("插件还没准备好")
            return
        try:
            raw = getattr(event, "message_str", "") or ""
            parts = raw.strip().split()
            args = parts[1:] if len(parts) > 1 else []
            reply = await self.commands.handle(event, args)
        except Exception as exc:
            logger.debug(f"[congling] 指令处理失败: {exc!r}")
            reply = "这条指令我没处理好"
        if reply:
            yield event.plain_result(reply)

    # ================================================================ 对外协议：鱼的心
    # 鱼的心（astrbot_plugin_fish_heart）用 callable(getattr(plugin, name)) 探测这两个方法，
    # 探测的是**插件实例**，所以必须挂在 ConglingPlugin 上，内部再委托给记忆服务。
    # 铁律：任何失败都返回空串 / False，绝不抛——鱼那边是 2.5 秒超时包着的。
    async def life_rest_v1(self,name):
        if not name or not self.cfg.bool('collab.enabled',True) or not self.cfg.bool('basic.enabled',True):return {}
        if (await self.context.persona_manager.get_default_persona_v3()).get('name')!=name:return {}
        state=getattr(getattr(self.night,'state',None),'state',None)
        return {'mode':getattr(state,'mode','awake'),'wake_at':getattr(state,'wake_at',0),'persona':name}

    async def life_collab_v2(self,name):
        if self.memory is None:return {'connected':False}
        state=await self.memory.life.state()
        return dict(state,connected=True,inject=self.cfg.bool('memory.life_note_inject',False),
                    diary=self.cfg.bool('collab.life_diary',False),rest=await self.life_rest_v1(name))

    async def life_status_v1(self):
        # Only switch metadata; display name is not a persona identity proof.
        return {'v':1,'enabled':bool(self.cfg.bool('basic.enabled',True)),
                'cooperate':bool(self.cfg.bool('collab.enabled',True)),
                'diary_read':bool(self.cfg.bool('collab.life_diary',False)),
                'diary_enabled':bool(self.diary and self.diary.enabled)}

    async def congling_life_view(self, name):
        """No diary title, body, conversation, or cross-session identity leaves this plugin."""
        if not self.cfg.bool('basic.enabled', True) or not self.cfg.bool('collab.enabled',True) or not self.cfg.bool('collab.life_diary',False):
            return ''
        if not self.diary or not self.diary.enabled or not name or name != await self.persona.display_name(): return ''
        recent = await self.diary.list(1,0)
        if not recent or recent[0].get('life_refs'): return ''
        mood = recent[0].get('mood')
        if mood not in ('安静','雀跃','低落','疲惫','温柔'): return ''
        return f"日记里记下过的心情：{mood}。这不是此刻的状态。"

    async def fish_heart_recall(self, umo: str, query: str, limit: int = 8) -> str:
        """给鱼的心召回长期记忆。返回纯文本多行，或空串。"""
        try:
            from .memory.fish_bridge import FishBridge

            return await FishBridge(self).recall(umo, query, limit)
        except Exception as exc:
            logger.debug(f"[congling] fish_heart_recall 失败: {exc!r}")
            return ""

    async def fish_heart_remember(self, umo: str, text: str, ts: float | None = None) -> bool:
        """把鱼主动说出去的那句话写回记忆。成功 True，失败 False。"""
        try:
            from .memory.fish_bridge import FishBridge

            return await FishBridge(self).remember(umo, text, ts)
        except Exception as exc:
            logger.debug(f"[congling] fish_heart_remember 失败: {exc!r}")
            return False

    async def fish_heart_send_proactive(self, umo: str, text: str) -> bool:
        """标准通用主动代发协议入口（优先被鱼的心 0.5.4+ 探测，委托至 congling_send_proactive）。"""
        return await self.congling_send_proactive(umo, text)

    async def congling_send_proactive(self, umo: str, text: str) -> bool:
        """替鱼的心发送主动消息：经过本插件的守卫与分句，再归档。

        鱼那边探测不到本方法时会退回它自己的 `_split_for_delivery`，
        所以这里返回 False 必须是安全的——那代表"这次我不接，你自己发"。
        """
        try:
            if self.proactive is None:
                return False
            if not self.cfg.bool("collab.accept_peer_send", True):
                return False
            res = await self.proactive.send_external(umo, text, source="fish")
            return bool(res.get("ok"))
        except Exception as exc:
            logger.debug(f"[congling] 代发失败（鱼会退回自带分句）: {exc!r}")
            return False

    # ================================================================ 状态
    def health(self) -> dict[str, Any]:
        night = self.night.snapshot() if self.night is not None else {
            "state": {"last_tick": None}, "dream": {"pending": None},
        }
        memory = self.memory.snapshot() if self.memory is not None else {
            "recall": {"last_hits": None, "at": 0, "error": "module_unavailable"},
            "subject": {"unresolved": None, "at": 0, "error": "module_unavailable"},
        }
        # 人格名以运行时为准（astrbot 模式下会跟随框架人格），配置值只是兜底
        persona_name = self.cfg.persona_name
        if self.persona is not None:
            try:
                persona_name = self.persona.get().name or persona_name
            except Exception:
                pass
        return {
            "plugin": PLUGIN_NAME,
            "version": PLUGIN_VERSION,
            "uptime": int(time.time()) - self._started_at,
            "persona": {"id": self.cfg.persona_id, "name": persona_name},
            "modules": {
                "perception": self.perception is not None,
                "persona": self.persona is not None,
                "memory": self.memory is not None,
                "night": self.night is not None,
                "capability": self.capabilities is not None,
                "models": self.models is not None,
                "qqext": self.qqext is not None,
                "page_api": self.page_api is not None,
            },
            "compat": self.probe.matrix(),
            "boot_errors": list(self._boot_errors),
            "config_upgrade": dict(self.config_upgrade or {}),
            "night": night,
            "dream": night["dream"],
            "recall": memory["recall"],
            "subject": memory["subject"],
        }
