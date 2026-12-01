from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from tests._memory_fixture import DatabaseTest, FakePlugin, FakeRequest

from astrbot_plugin_congling.memory.affinity import Affinity, DEFAULT_NAMES
from astrbot_plugin_congling.memory.relation import DEFAULT_TYPES, RelationBook
from astrbot_plugin_congling.page_api import relation as relation_api


class RelationConfigTest(unittest.TestCase):
    def setUp(self):
        self.plugin = FakePlugin(None)
        self.book = RelationBook(self.plugin)

    def test_default_types_and_unknown_keys(self):
        self.assertEqual(
            self.book.types(),
            [{"key": k, "label": label, "max": cap} for k, label, cap in DEFAULT_TYPES],
        )
        self.assertEqual(len(self.book.types()), 9)
        self.assertEqual(self.book.type_of(" partner "),
                         {"key": "partner", "label": "恋人", "max": 1})
        self.assertTrue(self.book.valid_type("friend"))
        for key in ("missing", "", None):
            with self.subTest(key=key):
                self.assertEqual(self.book.type_of(key), {})
                self.assertFalse(self.book.valid_type(key))

    def test_empty_or_unusable_types_fall_back(self):
        expected = self.book.types()
        for raw in ([], "", None, 123, {}, ["", " | |1"]):
            with self.subTest(raw=raw):
                self.plugin.cfg.override("memory.relation.types", raw)
                self.assertEqual(self.book.types(), expected)

    def test_type_parsing_deduplicates_and_normalizes_capacity(self):
        self.plugin.cfg.override("memory.relation.types", [
            " partner | 恋人 | 1 ", "partner|duplicate|9", "family|家人|6",
            "friend||bad", "rival|对手|-2", "bare",
        ])
        self.assertEqual(self.book.types(), [
            {"key": "partner", "label": "恋人", "max": 1},
            {"key": "family", "label": "家人", "max": 6},
            {"key": "friend", "label": "friend", "max": 0},
            {"key": "rival", "label": "对手", "max": 0},
            {"key": "bare", "label": "bare", "max": 0},
            {"key": "other", "label": "其他", "max": 0},
        ])

    def test_label_uses_custom_only_for_other(self):
        for row, expected in (
            ({"primary_type": "partner", "custom_label": "ignored"}, "恋人"),
            ({"primary_type": "other", "custom_label": " 青梅竹马 "}, "青梅竹马"),
            ({"primary_type": "other"}, "其他"),
            ({"primary_type": "other", "custom_label": " "}, "其他"),
        ):
            with self.subTest(row=row):
                self.assertEqual(self.book.label_of(row), expected)

    def test_auto_friend_score_bounds_and_fallback(self):
        self.assertEqual(self.book.auto_friend_score(), 450.0)
        for value, expected in ((0, 0), (-5, 0), ("bad", 450), (None, 450),
                                (1200, 1000), ("470.5", 470.5)):
            with self.subTest(value=value):
                self.plugin.cfg.override("memory.relation.auto_friend_score", value)
                self.assertEqual(self.book.auto_friend_score(), expected)

    def test_stage_name_overrides_and_invalid_rows(self):
        affinity = Affinity(self.plugin)
        names = ["陌生", "心动", "暧昧", "恋人", "热恋", "命定"]
        self.plugin.cfg.override("memory.affinity.stage_names_overrides",
                                 ["partner|" + "|".join(names)])
        self.assertEqual(affinity.names("partner"), names)
        self.assertEqual(affinity.names("family"), DEFAULT_NAMES)
        self.assertEqual(affinity.names(), DEFAULT_NAMES)
        for row in ("partner|one|two|three|four|five", "family|" + "|".join(names)):
            with self.subTest(row=row):
                self.plugin.cfg.override("memory.affinity.stage_names_overrides", [row])
                self.assertEqual(affinity.names("partner"), DEFAULT_NAMES)
        global_names = ["g0", "g1", "g2", "g3", "g4", "g5"]
        self.plugin.cfg.override("memory.affinity.stage_names", global_names)
        self.assertEqual(affinity.names("partner"), global_names)


class RelationTest(DatabaseTest):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.book = RelationBook(self.plugin)
        self.affinity = Affinity(self.plugin)
        self.plugin.memory.relations = self.book
        self.api = relation_api.RelationMixin()
        self.api.plugin = self.plugin
        self.api.cfg = self.plugin.cfg

    async def test_crud_and_multiple_types(self):
        self.assertFalse((await self.book.get("missing"))["exists"])
        row = await self.book.upsert("u", primary_type="other", custom_label="同窗",
                                     rel_types=["other", "friend", "friend", "invalid"], note="old")
        self.assertTrue(row["exists"])
        self.assertEqual(row["rel_types"], ["other", "friend"])
        self.assertEqual(row["label"], "同窗")
        row = await self.book.upsert("u", primary_type="partner", note="new")
        self.assertEqual(row["rel_types"], ["partner", "other", "friend"])
        self.assertEqual(row["custom_label"], "")
        self.assertEqual((await self.book.get("u"))["note"], "new")
        await self.affinity.set_manual("u", score=300)
        self.assertTrue(await self.book.delete("u"))
        self.assertFalse((await self.book.get("u"))["exists"])
        self.assertFalse(await self.book.delete("u"))
        self.assertEqual((await self.affinity.get("u"))["score"], 300)

    async def test_pin_toggle_explicit_value_and_list_order(self):
        await self.book.upsert("u", primary_type="partner")
        await self.book.upsert("v", primary_type="family")
        for payload, expected in (({"key": "u"}, 1), ({"key": "u"}, 0),
                                  ({"key": "u", "pinned": True}, 1),
                                  ({"key": "u", "pinned": True}, 1)):
            with patch.object(relation_api, "request", FakeRequest(payload)):
                response = await self.api.relation_pin()
            self.assertTrue(response["ok"], response)
            self.assertEqual(response["data"], {"pinned": expected})
            self.assertEqual((await self.book.get("u"))["pinned"], expected)
        self.assertEqual((await self.book.list_all())[0]["user_id"], "u")

    async def test_capacity_reports_but_does_not_block_save(self):
        for rel_type, cap in (("partner", 1), ("family", 6)):
            with self.subTest(rel_type=rel_type):
                for i in range(cap):
                    await self.book.upsert(f"{rel_type}{i}", primary_type=rel_type)
                capacity = (await self.book.capacity())[rel_type]
                self.assertEqual((capacity["used"], capacity["max"], capacity["over"]),
                                 (cap, cap, False))
                warning = await self.book.check_capacity(rel_type)
                self.assertEqual((warning["ok"], warning["over"], warning["used"]),
                                 (False, True, cap))
                self.assertTrue((await self.book.check_capacity(
                    rel_type, ignore_user=f"{rel_type}0"))["ok"])
                key = f"{rel_type}_extra"
                await self.store.execute(
                    "INSERT INTO mem_subject(persona_id,user_id) VALUES(?,?)",
                    (self.plugin.cfg.persona_id, key))
                with patch.object(relation_api, "request", FakeRequest(
                        {"key": key, "primary_type": rel_type})):
                    response = await self.api.relation_save()
                self.assertTrue(response["ok"], response)
                self.assertTrue(response["data"]["over_capacity"])
                self.assertEqual(response["data"]["capacity"], warning)
                self.assertTrue((await self.book.get(key))["exists"])
                capacity = (await self.book.capacity())[rel_type]
                self.assertEqual(capacity["used"], cap + 1)
                self.assertTrue(capacity["over"])

    async def test_auto_friend_crosses_threshold_both_directions(self):
        # A non-stage threshold allows ordinary add() to cross it downwards.
        self.plugin.cfg.override("memory.relation.auto_friend_score", 470)
        await self.affinity.set_manual("u", score=469)
        self.assertFalse((await self.book.get("u"))["exists"])
        result = await self.affinity.add("u", 1)
        self.assertEqual(result["score"], 470)
        row = await self.book.get("u")
        self.assertEqual((row["primary_type"], row["source"]), ("friend", "auto"))
        await self.affinity.add("u", 1)
        self.assertEqual(await self.book.get("u"), row)
        result = await self.affinity.add("u", -2)
        self.assertEqual(result["score"], 469)
        self.assertFalse((await self.book.get("u"))["exists"])

    async def test_non_auto_relations_never_change(self):
        for source in ("manual", "imported"):
            with self.subTest(source=source):
                before = await self.book.upsert(source, primary_type="rival", source=source,
                                                note="keep", pinned=1)
                for score in (900, 100):
                    await self.affinity.set_manual(source, score=score)
                    self.assertEqual(await self.book.get(source), before)

    async def test_zero_threshold_and_disabled_relations_do_nothing(self):
        self.plugin.cfg.override("memory.relation.auto_friend_score", 0)
        await self.affinity.set_manual("new", score=900)
        self.assertFalse((await self.book.get("new"))["exists"])
        before = await self.book.upsert("old", source="auto")
        await self.affinity._maybe_auto_friend("old", 0)
        self.assertEqual(await self.book.get("old"), before)
        self.plugin.cfg.override("memory.relation.auto_friend_score", 450)
        self.plugin.cfg.override("memory.relation.enabled", False)
        await self.affinity.set_manual("disabled", score=900)
        self.assertFalse((await self.book.get("disabled"))["exists"])

    async def test_missing_relation_module_does_not_break_score_write(self):
        for memory in (None, SimpleNamespace(), SimpleNamespace(relations=None)):
            with self.subTest(memory=memory):
                self.plugin.memory = memory
                result = await self.affinity.add("u", 10)
                stored = await self.store.fetch_one("SELECT score FROM affinity WHERE subject_key='u'")
                self.assertEqual(result["score"], stored["score"])
        self.assertEqual(result["score"], 15)

    async def test_relation_exceptions_do_not_break_affinity_add(self):
        for failing in ("enabled", "auto_friend_score", "get", "upsert", "delete"):
            with self.subTest(failing=failing):
                key = "error_" + failing
                rel = SimpleNamespace(
                    enabled=Mock(return_value=True), auto_friend_score=Mock(return_value=10),
                    get=AsyncMock(return_value={"exists": failing == "delete", "source": "auto"}),
                    upsert=AsyncMock(), delete=AsyncMock())
                getattr(rel, failing).side_effect = RuntimeError("relation unavailable")
                self.plugin.memory.relations = rel
                delta = 5 if failing == "delete" else 10
                result = await self.affinity.add(key, delta)
                self.assertEqual(result["score"], delta)
                self.assertEqual(await self.store.scalar(
                    "SELECT score FROM affinity WHERE subject_key=?", (key,)), delta)
                self.assertGreaterEqual(getattr(rel, failing).call_count, 1)

    async def test_prompt_switch_and_character_limit(self):
        await self.book.upsert("u", primary_type="partner", tone="温柔" * 40, boundary="禁区" * 30)
        await self.book.upsert("v", primary_type="rival", note="private_other_user")
        self.plugin.memory.subjects = SimpleNamespace(display_name=AsyncMock(return_value="小林"))
        self.plugin.cfg.override("memory.relation.max_prompt_chars", 40)
        hint = await self.book.prompt_hint("u")
        self.assertTrue(hint.startswith("和你说话的是小林，你的恋人。"))
        self.assertEqual(len(hint), 40)
        self.assertTrue(hint.endswith("…"))
        self.assertNotIn("private_other_user", hint)
        self.plugin.cfg.override("memory.relation.inject_prompt", False)
        self.assertEqual(await self.book.prompt_hint("u"), "")

    async def test_stage_name_override_changes_no_numeric_state(self):
        await self.book.upsert("u", primary_type="partner")
        await self.affinity.set_manual("u", score=700)
        before = await self.affinity.get("u")
        stored_before = await self.store.fetch_one("SELECT * FROM affinity WHERE subject_key='u'")
        thresholds = self.affinity.thresholds()
        self.plugin.cfg.override("memory.affinity.stage_names_overrides",
                                 ["partner|陌生|心动|暧昧|恋人|热恋|命定"])
        after = await self.affinity.get("u")
        self.assertEqual(before["stage_name"], "亲近")
        self.assertEqual(after["stage_name"], "热恋")
        self.assertEqual(await self.book.stage_names_override("u"), self.affinity.names("partner"))
        self.assertEqual({k: after[k] for k in ("score", "stage", "floor")},
                         {"score": 700, "stage": 4, "floor": 650})
        self.assertEqual(self.affinity.thresholds(), thresholds)
        self.assertEqual(await self.store.fetch_one("SELECT * FROM affinity WHERE subject_key='u'"),
                         stored_before)


if __name__ == "__main__":
    unittest.main()
