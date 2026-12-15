"""消息防抖（延迟窗口 / 多条合并）。

一条触发消息到达时不立刻让模型开想，先抽一个等待窗口（min~max 秒，用户自己配）。
窗口内的后续消息并进同一批，窗口结束再一次性交给模型。
计时在开窗那一刻就定死，**不因新消息重置** —— 刷屏不会把回复无限往后推，
我们只是把「同一句话分几段打出来」合成一句。

挂在 handler 阶段而不是包 event.send，原因：
- 要合并的是「模型还没开想」的那段空窗；包 send 只能改发送时刻，改不了模型看到的输入；
- 睡在 LLM 之前、session_lock 之外，不堵别的会话；
- 后续那条**不能 stop_event**：那会让同一事件后面的 handler 全都不跑
  （archive_hook 就在里面，会丢记忆原料）。这里只把它的默认 LLM 请求关掉：
  `event.should_call_llm(True)` —— 这个标志在 ProcessStage 里是按 `not event.call_llm`
  判断的，所以传 True 才是「别调 LLM」，名字是反的。
- 窗口之后的空窗（LLM 正在跑时又来消息）由 AstrBot 自带的 follow_up 接手，不用管；
  同 umo 的 LLM 请求本身也被框架的 session_lock 串行着。

与 humanize.reply_delay 的关系：
防抖把这个会话的等待接管了，reply_delay 的 extra_hold 就该归零（见 ReplyDelayer），
否则同一份等待会收两次钱。
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any

from astrbot.api import logger

# 配置键前缀，测试与面板共用
CFG_PREFIX = "humanize.debounce"


@dataclass
class _Entry:
    ts: float
    sender: str
    text: str
    perceived: Any = None
    extras: list[Any] = field(default_factory=list)  # 图片/语音/文件/视频，要搬到领头那条上


@dataclass
class _Window:
    umo: str
    owner: int  # id(event)，只用来认「领头的那条」
    opened_at: float
    deadline: float
    entries: list[_Entry] = field(default_factory=list)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = "timeout"


class Debouncer:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self._windows: dict[str, _Window] = {}
        self._guard = asyncio.Lock()
        self._announced: str | None = None

    # ------------------------------------------------------------ 配置
    def enabled(self) -> bool:
        return self.config.bool(f"{CFG_PREFIX}.enabled", False)

    def _lo(self) -> float:
        value = self.config.float(f"{CFG_PREFIX}.min_seconds", 3.0)
        return max(0.0, min(120.0, value))

    def _hi(self) -> float:
        value = self.config.float(f"{CFG_PREFIX}.max_seconds", 12.0)
        return max(self._lo(), min(300.0, value))

    def _probability(self) -> float:
        try:
            value = self.config.float(f"{CFG_PREFIX}.probability", 1.0)
        except Exception:
            value = 1.0
        return max(0.0, min(1.0, value))

    def _max_messages(self) -> int:
        try:
            value = self.config.int(f"{CFG_PREFIX}.max_messages", 6)
        except Exception:
            value = 6
        return max(1, min(50, value))

    def _allowed(self, session_kind: str) -> bool:
        if session_kind == "private":
            return self.config.bool(f"{CFG_PREFIX}.apply_private", True)
        return self.config.bool(f"{CFG_PREFIX}.apply_group", True)

    def active_for(self, session_kind: str = "private") -> bool:
        """这个会话的等待是不是归防抖管（reply_delay 该不该让位）。"""
        return self.enabled() and self._allowed(session_kind)

    def describe(self) -> str:
        """启动日志里报一次，免得用户以为「调了没反应」。"""
        if not self.enabled():
            self._announced = "off"
            return self._announced
        text = f"{self._lo():g}-{self._hi():g}s"
        if self._announced != text:
            self._announced = text
            logger.info(f"[congling] 消息防抖：开（窗口 {text}，不因新消息重置）")
        return text

    # ------------------------------------------------------------ 入口
    async def handle(self, event: Any) -> bool:
        """在消息 handler 里调。返回 True 表示这条已被纳入窗口（调用方不用再管）。

        领头那条会在这里睡到窗口结束再放行，所以调用方要 await 完整的。
        """
        if not self.enabled():
            return False
        umo = self._umo(event)
        if not umo:
            return False
        kind = self._kind(event)
        if not self._allowed(kind):
            return False
        # 群聊只认 @ 机器人 / 唤醒前缀（私聊默认就是 True，除非框架要求前缀）
        if not bool(getattr(event, "is_at_or_wake_command", False)):
            return False
        if self._skip(event):
            return False
        text = self._text(event)
        extras = self._extras_of(event)
        if not text and not extras:
            return False

        entry = _Entry(
            ts=time.time(),
            sender=self._sender(event),
            text=text,
            perceived=getattr(event, "_congling_perceived", None),
            extras=extras,
        )

        async with self._guard:
            win = self._windows.get(umo)
            if win is not None and win.owner != id(event):
                # 已经有窗口开着 → 并入，不管概率；也不重置 deadline
                win.entries.append(entry)
                self._suppress_llm(event)
                if len(win.entries) >= self._max_messages():
                    win.reason = "max_messages"
                    win.wake.set()
                return True
            if win is not None:
                # 同一个 event 重复进来（不该发生）
                return False
            if random.random() >= self._probability():
                return False
            delay = random.uniform(self._lo(), self._hi())
            now = time.monotonic()
            win = _Window(
                umo=umo,
                owner=id(event),
                opened_at=now,
                deadline=now + delay,
                entries=[entry],
            )
            self._windows[umo] = win
            head_delay = delay

        # 睡到窗口结束（或被 max_messages 提前叫醒）
        try:
            await asyncio.wait_for(win.wake.wait(), timeout=head_delay)
        except asyncio.TimeoutError:
            pass
        finally:
            async with self._guard:
                if self._windows.get(umo) is win:
                    self._windows.pop(umo, None)

        self._apply(event, win)
        logger.debug(
            f"[congling] 防抖窗口关闭（{win.reason}）：{len(win.entries)} 条合并"
        )
        return True

    # ------------------------------------------------------------ 内部
    @staticmethod
    def _umo(event: Any) -> str:
        try:
            umo = event.unified_msg_origin
            if callable(umo):
                umo = umo()
            return str(umo or "")
        except Exception:
            return ""

    @staticmethod
    def _kind(event: Any) -> str:
        try:
            return "group" if event.get_group_id() else "private"
        except Exception:
            return "private"

    @staticmethod
    def _text(event: Any) -> str:
        try:
            return str(event.message_str or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _sender(event: Any) -> str:
        try:
            name = event.get_sender_name()
            if name:
                return str(name)
        except Exception:
            pass
        try:
            return str(event.get_sender_id() or "")
        except Exception:
            return ""

    @staticmethod
    def _extras_of(event: Any) -> list[Any]:
        """这条消息带的媒体组件（图片/语音/文件/视频）。

        纯媒体消息（message_str 为空）也得能进窗口——不然它会被自己那条
        LLM 处理一次，跟「一起想」的语义对不上。

        引用（Reply）只在「同时 @ 了机器人」时才搬：带 @bot 的引用是要接着那句
        说话，得让模型看见原话；没 @ 的引用留在它自己那条上，不往合并链里塞。
        """
        try:
            from astrbot.api.message_components import At, File, Image, Record, Reply, Video
        except Exception:
            return []
        chain = getattr(getattr(event, "message_obj", None), "message", None) or []
        extras = [comp for comp in chain if isinstance(comp, (Image, Record, File, Video))]
        replies = [comp for comp in chain if isinstance(comp, Reply)]
        if not replies:
            return extras
        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            self_id = ""
        at_bot = bool(self_id) and any(
            isinstance(comp, At) and str(getattr(comp, "qq", "")) == self_id
            for comp in chain
        )
        if at_bot:
            extras.extend(replies)
        return extras

    @staticmethod
    def _skip(event: Any) -> bool:
        """指令、已经产出结果的，不碰。

        指令类 handler（Command / CommandGroup / Regex）的 priority 是 0，
        比防抖这个 handler 晚执行——不跳过的话，/status 这种也会被关进窗口睡一会儿。
        """
        try:
            if event.get_result() is not None:
                return True
        except Exception:
            pass
        try:
            handlers = event.get_extra("activated_handlers") or []
        except Exception:
            handlers = []
        for handler in handlers:
            for event_filter in getattr(handler, "event_filters", None) or []:
                name = type(event_filter).__name__
                if name.startswith("Command") or "Regex" in name:
                    return True
        return False

    @staticmethod
    def _suppress_llm(event: Any) -> None:
        """把这条消息的默认 LLM 请求关掉，其余流程（归档等）照常跑。

        注意名字是反的：ProcessStage 里是 `not event.call_llm` 才调 LLM，
        所以传 True 才是不调。
        """
        try:
            event.should_call_llm(True)
        except Exception:
            try:
                event.call_llm = True
            except Exception:
                pass

    def _merge(self, entries: list[_Entry]) -> str:
        """把窗口里的几条拼成一段。同一个人的连发直接换行；不同人就带名字。"""
        senders = {e.sender for e in entries if e.sender}
        same_sender = len(senders) <= 1
        lines: list[str] = []
        for entry in entries:
            text = entry.text
            if not text:
                continue
            if same_sender or not entry.sender:
                lines.append(text)
            else:
                lines.append(f"{entry.sender}：{text}")
        return "\n".join(lines)

    def _apply(self, event: Any, win: _Window) -> None:
        """窗口关闭：把合并后的文本和附件写回领头那条 event。"""
        if len(win.entries) <= 1:
            return
        if getattr(event, '_cl_token', None):
            event._cl_merged = tuple(str(e.perceived.msg_id) for e in win.entries
                                     if getattr(e.perceived, 'msg_id', None))
        merged = self._merge(win.entries).strip()
        extras: list[Any] = []
        for entry in win.entries[1:]:
            extras.extend(entry.extras)
        if not merged and not extras:
            return
        message_obj = getattr(event, "message_obj", None)
        if merged:
            try:
                event.message_str = merged
            except Exception:
                return
            if message_obj is not None:
                try:
                    message_obj.message_str = merged
                except Exception:
                    pass
        if message_obj is not None:
            self._rewrite_components(message_obj, merged, extras)
        # 引用目标跟到最新一条（引用第一条也不坏，但人的习惯是引最后那句）
        last = win.entries[-1].perceived
        if last is not None:
            try:
                setattr(event, "_congling_perceived", last)
            except Exception:
                pass

    @staticmethod
    def _rewrite_components(message_obj: Any, merged: str, extras: list[Any]) -> None:
        """把消息链里的 Plain 合成一条，别的组件（At/Reply/图片）原样留着；
        窗口里后面几条的媒体组件挂到链尾——不然它们的 LLM 被关了，图就丢了。

        memory 的检索 query 来自 perceive() → message_obj.message 里的块转出来的文本，
        只改 event.message_str 的话它还会按旧的那一句去搜。
        """
        try:
            from astrbot.api.message_components import Plain
        except Exception:
            return
        chain = getattr(message_obj, "message", None)
        if not isinstance(chain, list):
            return
        rebuilt: list[Any] = []
        inserted = False
        for comp in chain:
            if isinstance(comp, Plain):
                if not inserted and merged:
                    rebuilt.append(Plain(text=merged))
                    inserted = True
                continue
            rebuilt.append(comp)
        if merged and not inserted:
            rebuilt.insert(0, Plain(text=merged))
        rebuilt.extend(extras)
        try:
            message_obj.message = rebuilt
        except Exception:
            pass
