"""消息防抖（延迟窗口合并）。

钉死的行为：
- 窗口里来的后续消息并进同一批，不重置计时；
- 后续那条只关掉自己的默认 LLM 请求（should_call_llm(True)），不 stop_event；
- 群聊只认 @，指令不碰，概率 0 就不延迟；
- 防抖开了之后 reply_delay 的 extra_hold 归零（同一份等待不收两次钱）。
"""

from __future__ import annotations

import asyncio
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from astrbot.api.message_components import At, Image, Plain, Reply  # noqa: E402

from astrbot_plugin_congling.humanize.debounce import Debouncer  # noqa: E402
from astrbot_plugin_congling.humanize.delay import ReplyDelayer  # noqa: E402


class FakeCfg:
    def __init__(self, overrides: dict | None = None) -> None:
        self.data = {
            "humanize.reply_delay.enabled": True,
            "humanize.reply_delay.min_seconds": 2.0,
            "humanize.reply_delay.max_seconds": 8.0,
            "humanize.reply_delay.probability": 1.0,
            "humanize.reply_delay.apply_private": True,
            "humanize.reply_delay.apply_group": False,
            "humanize.reply_delay.night_scale": 1.0,
            "humanize.debounce.enabled": True,
            "humanize.debounce.min_seconds": 0.12,
            "humanize.debounce.max_seconds": 0.12,
            "humanize.debounce.probability": 1.0,
            "humanize.debounce.apply_private": True,
            "humanize.debounce.apply_group": True,
            "humanize.debounce.max_messages": 6,
        }
        self.data.update(overrides or {})

    def _get(self, key, default):
        return self.data.get(key, default)

    def bool(self, k, d=False):
        return bool(self._get(k, d))

    def int(self, k, d=0):
        return int(self._get(k, d))

    def float(self, k, d=0.0):
        return float(self._get(k, d))

    def str(self, k, d=""):
        return str(self._get(k, d))

    def list(self, k, d=None):
        return d or []


class FakePlugin:
    def __init__(self, cfg: FakeCfg) -> None:
        self.cfg = cfg


class FakeProbe:
    def should_yield(self, name: str) -> bool:
        return False


class FakeMessageObj:
    def __init__(self, text: str, media: list | None = None) -> None:
        self.message_str = text
        chain: list = []
        if text:
            chain.append(Plain(text=text))
        chain.extend(media or [])
        self.message = chain


class FakeEvent:
    def __init__(
        self,
        text: str,
        *,
        umo: str = "aiocqhttp:FriendMessage:10001",
        group_id: str | None = None,
        sender: str = "小明",
        sender_id: str = "10001",
        wake: bool = True,
        extra: dict | None = None,
        media: list | None = None,
        self_id: str = "9999",
    ) -> None:
        self.unified_msg_origin = umo
        self.message_str = text
        self.message_obj = FakeMessageObj(text, media)
        self.is_at_or_wake_command = wake
        self.call_llm = False
        self._group_id = group_id
        self._sender = sender
        self._sender_id = sender_id
        self._self_id = self_id
        self._result = None
        self._extras = extra or {}

    def get_self_id(self):
        return self._self_id

    def get_group_id(self):
        return self._group_id

    def get_sender_id(self):
        return self._sender_id

    def get_sender_name(self):
        return self._sender

    def should_call_llm(self, value: bool) -> None:
        self.call_llm = value

    def get_result(self):
        return self._result

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)


class DebouncerTest(unittest.TestCase):
    def test_disabled_does_nothing(self) -> None:
        cfg = FakeCfg({"humanize.debounce.enabled": False})
        d = Debouncer(FakePlugin(cfg))
        event = FakeEvent("你好")
        self.assertFalse(asyncio.run(d.handle(event)))
        self.assertEqual(event.message_str, "你好")
        self.assertFalse(event.call_llm)

    def test_two_messages_merge(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent("你好")
            second = FakeEvent("在吗")
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            self.assertTrue(await d.handle(second))
            self.assertTrue(await t)
            return first, second

        first, second = asyncio.run(flow())
        self.assertEqual(first.message_str, "你好\n在吗")
        self.assertEqual(first.message_obj.message_str, "你好\n在吗")
        # 后续那条只关掉自己的默认 LLM 请求，不 stop_event
        self.assertTrue(second.call_llm)

    def test_single_message_untouched(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            event = FakeEvent("只有一句")
            await d.handle(event)
            return event

        event = asyncio.run(flow())
        self.assertEqual(event.message_str, "只有一句")

    def test_deadline_not_reset(self) -> None:
        cfg = FakeCfg({"humanize.debounce.min_seconds": 0.2, "humanize.debounce.max_seconds": 0.2})
        d = Debouncer(FakePlugin(cfg))

        async def flow():
            first = FakeEvent("一")
            second = FakeEvent("二")
            start = time.monotonic()
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.1)
            await d.handle(second)
            await t
            return time.monotonic() - start

        elapsed = asyncio.run(flow())
        # 一直重置的话会跑到 0.30；不重置应该贴着 0.20 收
        self.assertLess(elapsed, 0.27)

    def test_probability_zero_means_no_window(self) -> None:
        cfg = FakeCfg({"humanize.debounce.probability": 0.0})
        d = Debouncer(FakePlugin(cfg))
        event = FakeEvent("直接走")
        start = time.monotonic()
        self.assertFalse(asyncio.run(d.handle(event)))
        self.assertLess(time.monotonic() - start, 0.1)

    def test_max_messages_releases_early(self) -> None:
        cfg = FakeCfg(
            {
                "humanize.debounce.min_seconds": 5.0,
                "humanize.debounce.max_seconds": 5.0,
                "humanize.debounce.max_messages": 2,
            }
        )
        d = Debouncer(FakePlugin(cfg))

        async def flow():
            first = FakeEvent("一")
            second = FakeEvent("二")
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            await d.handle(second)
            await asyncio.wait_for(t, timeout=1.0)
            return first

        first = asyncio.run(flow())
        self.assertEqual(first.message_str, "一\n二")

    def test_group_without_at_ignored(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))
        event = FakeEvent("随便聊聊", umo="aiocqhttp:GroupMessage:999", group_id="999", wake=False)
        self.assertFalse(asyncio.run(d.handle(event)))
        self.assertEqual(event.message_str, "随便聊聊")

    def test_command_skipped(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        class CommandFilter:
            pass

        event = FakeEvent("/status")
        event._extras["activated_handlers"] = [
            SimpleNamespace(event_filters=[CommandFilter()])
        ]
        self.assertFalse(asyncio.run(d.handle(event)))

    def test_group_different_senders_are_labelled(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent(
                "你好", umo="aiocqhttp:GroupMessage:999", group_id="999", sender="小明", wake=True
            )
            second = FakeEvent(
                "在吗", umo="aiocqhttp:GroupMessage:999", group_id="999", sender="小红", wake=True
            )
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            await d.handle(second)
            await t
            return first

        first = asyncio.run(flow())
        self.assertEqual(first.message_str, "小明：你好\n小红：在吗")


class MediaMergeTest(unittest.TestCase):
    def test_media_only_message_joins_window(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent("看看这个")
            picture = Image(file="a.jpg")
            second = FakeEvent("", media=[picture])
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            self.assertTrue(await d.handle(second))
            await t
            return first, second, picture

        first, second, picture = asyncio.run(flow())
        self.assertEqual(first.message_str, "看看这个")
        self.assertIn(picture, first.message_obj.message)
        self.assertTrue(second.call_llm)  # 它自己不再单独开一轮

    def test_media_follows_text_when_merged(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent("在吗")
            picture = Image(file="b.jpg")
            second = FakeEvent("看这张", media=[picture])
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            await d.handle(second)
            await t
            return first, picture

        first, picture = asyncio.run(flow())
        self.assertEqual(first.message_str, "在吗\n看这张")
        self.assertIn(picture, first.message_obj.message)


class ReplyMergeTest(unittest.TestCase):
    def _quote(self) -> Reply:
        return Reply(
            id="55",
            sender_id=42,
            sender_nickname="某人",
            time=0,
            message_str="原话",
        )

    def test_reply_moved_when_also_at_bot(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent(
                "接着说", umo="aiocqhttp:GroupMessage:999", group_id="999", wake=True
            )
            quote = self._quote()
            second = FakeEvent(
                "这句",
                umo="aiocqhttp:GroupMessage:999",
                group_id="999",
                wake=True,
                media=[At(qq="9999"), quote],
            )
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            await d.handle(second)
            await t
            return first

        first = asyncio.run(flow())
        self.assertTrue(any(isinstance(c, Reply) for c in first.message_obj.message))

    def test_reply_not_moved_without_at_bot(self) -> None:
        d = Debouncer(FakePlugin(FakeCfg()))

        async def flow():
            first = FakeEvent(
                "接着说", umo="aiocqhttp:GroupMessage:999", group_id="999", wake=True
            )
            quote = self._quote()
            second = FakeEvent(
                "这句",
                umo="aiocqhttp:GroupMessage:999",
                group_id="999",
                wake=True,
                media=[quote],
            )
            t = asyncio.create_task(d.handle(first))
            await asyncio.sleep(0.02)
            await d.handle(second)
            await t
            return first

        first = asyncio.run(flow())
        self.assertFalse(any(isinstance(c, Reply) for c in first.message_obj.message))
        self.assertEqual(first.message_str, "接着说\n这句")


class ReplyDelayYieldTest(unittest.TestCase):
    def test_extra_hold_zero_when_debounce_owns(self) -> None:
        delayer = ReplyDelayer(FakeCfg(), FakeProbe())
        self.assertEqual(delayer.extra_hold("private"), 0.0)
        self.assertFalse(delayer.should_hold("private"))

    def test_extra_hold_kept_when_debounce_off_for_private(self) -> None:
        cfg = FakeCfg({"humanize.debounce.apply_private": False})
        delayer = ReplyDelayer(cfg, FakeProbe())
        self.assertGreaterEqual(delayer.extra_hold("private"), 2.0)


if __name__ == "__main__":
    unittest.main()
