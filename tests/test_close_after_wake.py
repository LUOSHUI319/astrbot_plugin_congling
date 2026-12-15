"""醒来那一刻不判收线。

踩过的坑：她已经睡着，来了一条正好含收线词的消息（引用里带着她之前那句
「晚安」）把它叫醒 —— 同一条消息马上又被当成「对方收线」，于是刚醒就又被
按回去睡，看起来就是「醒一下又睡、来回复读」。

两处一起修：
  1. 收线判定喂的是 `spoken_text(msg)`（只认本人打出来的字），
     引用块 / 转发展开 / 图片描述都不算；
  2. 刚刚被这条消息叫醒（waking）时，这一次跳过收线判定。
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from astrbot_plugin_congling.core.contracts import Block, PerceivedMessage  # noqa: E402
from astrbot_plugin_congling.night import NightModule  # noqa: E402
from astrbot_plugin_congling.night import state as state_mod  # noqa: E402
from astrbot_plugin_congling.tests.test_global_silence import (  # noqa: E402
    FakePlugin,
    make_cfg,
)

OWNER = "3190568934"


def night_module(**over):
    """手工装配一个 NightModule：只接 on_message 用得上的那几个零件。"""
    plugin = FakePlugin(make_cfg(**over))
    nm = object.__new__(NightModule)
    nm.plugin = plugin
    nm.config = plugin.cfg
    nm.store = plugin.store
    nm.state = state_mod.NightService(plugin)
    nm.breaker = SimpleNamespace(check=lambda *a, **k: (False, ""))
    nm._waking_started = {}
    nm.pending_sleep = None
    nm.morning_dream = None
    return nm


class WakingSkipsCloseTest(unittest.TestCase):
    def test_woken_by_a_quoted_sleep_word_does_not_sleep_again(self):
        async def scenario():
            nm = night_module()
            await nm.state.load()
            await nm.state._do_sleep(reason="talk", kind="night")
            self.assertTrue(nm.state.state.is_asleep())
            woke = SimpleNamespace(allowed=True, woke=True, reason="test")
            msg = PerceivedMessage(
                session_id="p1",
                session_kind="private",
                sender_id=OWNER,
                text="[引用 从绫：晚安] 嗯",
                blocks=[
                    Block(kind="quote", text="[引用 从绫：晚安]"),
                    Block(kind="text", text="嗯"),
                ],
            )
            with patch.object(nm.state.waker, "check", return_value=woke):
                result = await nm.on_message(msg)
            return nm, result

        nm, result = asyncio.run(scenario())
        self.assertFalse(nm.state.state.is_asleep(), "这条消息应该把她叫醒")
        self.assertIsNone(nm.pending_sleep, "刚醒就被同一条消息又按回去睡了")
        self.assertFalse(result.get("closing"))

    def test_plain_sleep_word_still_closes_when_awake(self):
        """功能本身不能坏：夜间（睡眠时段里）说一句晚安，照样挂上「回完这句就睡」。"""

        async def scenario():
            nm = night_module()
            await nm.state.load()
            msg = PerceivedMessage(
                session_id="p1",
                session_kind="private",
                sender_id=OWNER,
                text="晚安",
                blocks=[Block(kind="text", text="晚安")],
            )
            with patch("astrbot_plugin_congling.night.energy.now_minute", return_value=23 * 60 + 45):
                result = await nm.on_message(msg)
            return nm, result

        nm, result = asyncio.run(scenario())
        self.assertTrue(result.get("closing"))
        self.assertIsNotNone(nm.pending_sleep)

    def test_daytime_sleep_word_does_not_put_her_to_sleep(self):
        """非睡眠期不睡：中午十二点说一句晚安，只安静一会儿，不躺下去。

        原来一句「晚安」就是一路睡到第二天早上的起床点，一句话把一整天聊没了。
        """

        async def scenario():
            nm = night_module()
            await nm.state.load()
            msg = PerceivedMessage(
                session_id="p1",
                session_kind="private",
                sender_id=OWNER,
                text="晚安",
                blocks=[Block(kind="text", text="晚安")],
            )
            with patch("astrbot_plugin_congling.night.energy.now_minute", return_value=12 * 60):
                result = await nm.on_message(msg)
            return nm, result

        nm, result = asyncio.run(scenario())
        self.assertIsNone(nm.pending_sleep, "白天说晚安不该把人按睡")
        self.assertFalse(nm.state.state.is_asleep())
        self.assertTrue(result.get("closing"))
        self.assertTrue(result.get("quiet_until"))
        self.assertIn("不在睡眠时段", str(result.get("hint")))
        # 强档在白天也不能按时钟的「起床点」安静到明早，只按分钟数
        self.assertTrue(nm.state.is_quiet())
        self.assertLess(nm.state.quiet_left_minutes(), 24 * 60)

    def test_panel_button_still_works_outside_sleep_hours(self):
        """非睡眠时间还能睡的唯一入口：面板上人自己点的那个「让她睡」。"""

        async def scenario():
            nm = night_module()
            await nm.state.load()
            with patch("astrbot_plugin_congling.night.energy.now_minute", return_value=12 * 60):
                await nm.state.sleep_now(reason="manual", by_user=True)
            return nm.state.state.is_asleep()

        self.assertTrue(asyncio.run(scenario()))

    def test_window_switch_off_restores_old_behaviour(self):
        """把这条限制关掉，白天说晚安照样睡 —— 老行为回得来。"""

        async def scenario():
            nm = night_module(**{"night.close_sleep_only_in_window": False})
            await nm.state.load()
            msg = PerceivedMessage(
                session_id="p1",
                session_kind="private",
                sender_id=OWNER,
                text="晚安",
                blocks=[Block(kind="text", text="晚安")],
            )
            with patch("astrbot_plugin_congling.night.energy.now_minute", return_value=12 * 60):
                result = await nm.on_message(msg)
            return nm, result

        nm, result = asyncio.run(scenario())
        self.assertTrue(result.get("closing"))
        self.assertIsNotNone(nm.pending_sleep)

    def test_awake_quote_of_sleep_word_does_not_close(self):
        """醒着也一样：引用里那句「晚安」是旧话，不是此刻的道别。"""

        async def scenario():
            nm = night_module()
            await nm.state.load()
            msg = PerceivedMessage(
                session_id="p1",
                session_kind="private",
                sender_id=OWNER,
                text="[引用 从绫：晚安] 哈哈",
                blocks=[
                    Block(kind="quote", text="[引用 从绫：晚安]"),
                    Block(kind="text", text="哈哈"),
                ],
            )
            result = await nm.on_message(msg)
            return nm, result

        nm, result = asyncio.run(scenario())
        self.assertFalse(result.get("closing"))
        self.assertIsNone(nm.pending_sleep)


if __name__ == "__main__":
    unittest.main(verbosity=2)
