"""收线静默的权限门（close.trigger_mode / close.trigger_whitelist）。

「什么话算结束语」和「谁能让它停下」是两件事。这里只测第二个：
只要权限没过，别人说一百句晚安，它也该醒着。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from astrbot_plugin_congling.core.contracts import Block, PerceivedMessage  # noqa: E402
from astrbot_plugin_congling.night.close import (  # noqa: E402
    close_minutes,
    is_closing,
    spoken_text,
    trigger_allowed,
)

OWNER = "3190568934"
STRANGER = "10001"
GROUP = "577084969"


class Cfg:
    """只实现 close 相关读取的最小配置桩。"""

    def __init__(self, **kv) -> None:
        self.data = {"close.trigger_mode": "whitelist", "close.trigger_whitelist": []}
        self.data.update(kv)

    def str(self, key, default=""):
        return str(self.data.get(key, default))

    def list(self, key, default=None):
        value = self.data.get(key, default if default is not None else [])
        return list(value or [])

    def int(self, key, default=0):
        return int(self.data.get(key, default))

    def bool(self, key, default=False):
        return bool(self.data.get(key, default))


class TriggerWhitelistTest(unittest.TestCase):
    def test_stranger_refused_when_whitelist_given(self):
        cfg = Cfg(**{"close.trigger_whitelist": [OWNER]})
        ok, why = trigger_allowed(STRANGER, cfg, admins=[])
        self.assertFalse(ok)
        self.assertEqual(why, "not_whitelisted")

    def test_whitelist_member_allowed(self):
        cfg = Cfg(**{"close.trigger_whitelist": [OWNER]})
        ok, why = trigger_allowed(OWNER, cfg, admins=[])
        self.assertTrue(ok)
        self.assertEqual(why, "whitelist")

    def test_admin_always_allowed(self):
        cfg = Cfg(**{"close.trigger_whitelist": [OWNER]})
        ok, why = trigger_allowed(STRANGER, cfg, admins=[STRANGER])
        self.assertTrue(ok)
        self.assertEqual(why, "admin")

    def test_empty_whitelist_falls_back_to_admin_only(self):
        cfg = Cfg()
        self.assertFalse(trigger_allowed(STRANGER, cfg, admins=[])[0])
        self.assertTrue(trigger_allowed(STRANGER, cfg, admins=[STRANGER])[0])

    def test_group_id_in_whitelist_opens_whole_group(self):
        cfg = Cfg(**{"close.trigger_whitelist": [GROUP]})
        ok, why = trigger_allowed(STRANGER, cfg, admins=[], session_id=GROUP)
        self.assertTrue(ok)
        self.assertEqual(why, "group")

    def test_group_id_does_not_leak_to_private(self):
        cfg = Cfg(**{"close.trigger_whitelist": [GROUP]})
        ok, why = trigger_allowed(STRANGER, cfg, admins=[], session_id=STRANGER)
        self.assertFalse(ok)

    def test_admin_mode_ignores_whitelist_member(self):
        cfg = Cfg(**{"close.trigger_mode": "admin", "close.trigger_whitelist": [OWNER]})
        self.assertFalse(trigger_allowed(OWNER, cfg, admins=[])[0])
        self.assertTrue(trigger_allowed(OWNER, cfg, admins=[OWNER])[0])

    def test_all_mode_lets_anyone(self):
        cfg = Cfg(**{"close.trigger_mode": "all"})
        ok, why = trigger_allowed(STRANGER, cfg, admins=[])
        self.assertTrue(ok)
        self.assertEqual(why, "all")

    def test_unknown_mode_is_treated_as_whitelist(self):
        cfg = Cfg(**{"close.trigger_mode": "whatever", "close.trigger_whitelist": []})
        self.assertFalse(trigger_allowed(STRANGER, cfg, admins=[])[0])

    def test_blank_entries_do_not_match_blank_sender(self):
        cfg = Cfg(**{"close.trigger_whitelist": ["", "  "]})
        self.assertFalse(trigger_allowed("", cfg, admins=[])[0])


class TriggerKeepsClosingDetectionTest(unittest.TestCase):
    """权限和语义判定互不干扰：白名单里的人照样能靠一句话停下。"""

    def test_closing_still_detected_for_whitelisted(self):
        cfg = Cfg(**{"close.trigger_whitelist": [OWNER], "close.strong_words": [], "close.medium_words": [], "close.weak_words": []})
        closing, strength, word = is_closing("晚安", cfg)
        self.assertTrue(closing)
        self.assertEqual(word, "晚安")
        self.assertTrue(trigger_allowed(OWNER, cfg, admins=[])[0])

    def test_close_minutes_unchanged(self):
        cfg = Cfg(**{"close.noon_mute_minutes": 75, "close.bye_mute_minutes": 30})
        self.assertEqual(close_minutes(cfg, "strong", "晚安"), 0)
        self.assertEqual(close_minutes(cfg, "medium", "午安"), 75)
        self.assertEqual(close_minutes(cfg, "medium", "拜拜"), 30)


class WordMergeTest(unittest.TestCase):
    """词表是「默认 + 配置」合并，不是配置整表覆盖。

    原来 `config.list(...) or list(STRONG)` 只要配置非空就把默认词全废掉，
    「睡觉去」就是这么无声失效的。
    """

    def test_new_sleep_words_work(self):
        cfg = Cfg()
        for word in ("睡觉吧", "去睡觉", "睡吧", "该睡了"):
            closing, strength, hit = is_closing(word, cfg)
            self.assertTrue(closing, f"{word} 没被认成收线")
            self.assertEqual(strength, "strong")

    def test_default_survives_user_word_list(self):
        """用户在配置里只写了几个词，默认的「晚安」不能因此失效。"""
        cfg = Cfg(**{"close.strong_words": ["打烊了"], "close.medium_words": [], "close.weak_words": []})
        self.assertTrue(is_closing("晚安", cfg)[0])
        self.assertTrue(is_closing("打烊了", cfg)[0])

    def test_removed_words_blocks_default(self):
        cfg = Cfg(**{"close.removed_words": ["晚安"]})
        self.assertFalse(is_closing("晚安", cfg)[0])
        # 其余默认词不受影响
        self.assertTrue(is_closing("睡啦", cfg)[0])

    def test_narration_still_blocked(self):
        cfg = Cfg()
        self.assertFalse(is_closing("他说睡觉吧", cfg)[0])

    def test_question_still_blocked(self):
        cfg = Cfg()
        self.assertFalse(is_closing("睡觉吧？", cfg)[0])


class ContextTextTest(unittest.TestCase):
    """收线判定只认「本人打出来的字」。

    踩过的坑：醒来之后又被按回去睡。
      - 引用块里带着被引用原文（她之前那句「晚安」）——`_handle_quote` 把
        原文写进了 block.text，msg.text 拼出来就有；
      - 合并转发展开的整段记录也塞在 msg.text 里；
      - 长文本那条「含第一人称就算收线」原来不设长度，一段记录里必然有「我」。
    """

    def test_quote_block_does_not_count(self):
        msg = PerceivedMessage(
            text="[引用 从绫：晚安] 哈哈",
            blocks=[Block(kind="quote", text="[引用 从绫：晚安]"), Block(kind="text", text="哈哈")],
        )
        self.assertEqual(spoken_text(msg), "哈哈")
        self.assertFalse(is_closing(spoken_text(msg), Cfg())[0])

    def test_forward_block_does_not_count(self):
        line = "他: 我先睡了，晚安\n我: 好，晚安"
        fwd = Block(kind="forward", text=line, meta={"expanded": True})
        msg = PerceivedMessage(text=line, blocks=[fwd])
        self.assertEqual(spoken_text(msg), "")
        self.assertFalse(is_closing(spoken_text(msg), Cfg())[0])

    def test_image_and_voice_text_does_not_count(self):
        msg = PerceivedMessage(
            text="[图片上的字是晚安] 这是啥",
            blocks=[Block(kind="image", text="图片上的字是晚安"), Block(kind="text", text="这是啥")],
        )
        self.assertEqual(spoken_text(msg), "这是啥")
        self.assertFalse(is_closing(spoken_text(msg), Cfg())[0])

    def test_own_words_still_close(self):
        msg = PerceivedMessage(text="晚安", blocks=[Block(kind="text", text="晚安")])
        self.assertEqual(spoken_text(msg), "晚安")
        self.assertTrue(is_closing(spoken_text(msg), Cfg())[0])

    def test_no_blocks_falls_back_to_text(self):
        msg = PerceivedMessage(text="晚安")
        self.assertEqual(spoken_text(msg), "晚安")
        self.assertTrue(is_closing(spoken_text(msg), Cfg())[0])

    def test_first_person_needs_a_short_sentence(self):
        self.assertTrue(is_closing("那我先睡了啊", Cfg())[0])
        # 40 字以内、含「我」也含「夜安」那类词，但是一大段叙述，不是道别
        body = "我今天试了一下那个功能，中间忽然卡住了，后来想到晚安那句就重跑了一遍，结果好了"
        self.assertGreater(len(body), 24)
        self.assertFalse(is_closing(body, Cfg())[0])

    def test_long_text_is_never_a_closing(self):
        self.assertFalse(is_closing("我" + "啊" * 120 + "晚安", Cfg())[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
