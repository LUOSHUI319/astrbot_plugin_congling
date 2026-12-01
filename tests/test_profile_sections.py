from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from tests._memory_fixture import DatabaseTest

from astrbot_plugin_congling.memory.affinity import Affinity
from astrbot_plugin_congling.memory.profile import ProfileBook
from astrbot_plugin_congling.memory.relation import RelationBook


class ProfileSectionsTest(DatabaseTest):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.affinity = Affinity(self.plugin)
        self.plugin.memory.relations = RelationBook(self.plugin)
        self.subjects = SimpleNamespace(
            atoms_of=AsyncMock(return_value=[
                {"id": 1, "text": "evidence one"}, {"id": 2, "text": "evidence two"},
                {"id": 3, "text": "evidence three"}]),
            display_name=AsyncMock(return_value="Alice"))
        self.provider = SimpleNamespace(text_chat=AsyncMock())
        self.plugin.context = SimpleNamespace(get_using_provider=lambda: self.provider)
        self.book = ProfileBook(self.plugin, self.subjects, self.affinity)
        self.provider.text_chat.return_value = SimpleNamespace(completion_text=json.dumps({
            "summary": "new summary", "fields": {}, "keywords": [], "custom_fields": {}}))
        await self.affinity.set_manual("u", score=300)

    async def _section(self, key, *, source="profile", enabled=1, order=10, created=1,
                       persona="ling"):
        await self.store.execute(
            "INSERT INTO mem_profile_section"
            "(persona_id,section_key,title,prompt_hint,source,enabled,sort_order,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (persona, key, "title_" + key, "hint_" + key, source, enabled, order, created))

    async def _old_profile(self, custom_fields):
        await self.store.execute(
            "INSERT INTO mem_profile(persona_id,subject_key,summary,fields,custom_fields,updated_at) "
            "VALUES(?,?,?,?,?,?)", (self.plugin.cfg.persona_id, "u", "old summary",
                                   json.dumps({"称呼": "old nickname"}),
                                   json.dumps(custom_fields), 1))

    async def _build(self, custom_fields):
        self.provider.text_chat.return_value = SimpleNamespace(completion_text=json.dumps({
            "summary": "new summary", "fields": {}, "keywords": [],
            "custom_fields": custom_fields}))
        result = await self.book.build("u", force=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual((await self.book.get("u"))["custom_fields"], result["custom_fields"])
        self.provider.text_chat.assert_awaited_once()
        self.assertEqual(self.provider.text_chat.call_args.kwargs["contexts"], [])
        return result

    async def test_six_builtin_sections_are_not_database_rows(self):
        sections = self.book.sections()
        self.assertEqual([s["key"] for s in sections],
                         ["basic", "cares", "taboo", "recent", "judgement", "relation"])
        self.assertEqual([s["builtin"] for s in sections], [True] * 6)
        self.assertEqual(await self.book.custom_sections(), [])
        sections[0]["title"] = "changed by caller"
        self.assertNotEqual(self.book.sections()[0]["title"], "changed by caller")

    async def test_custom_sections_enabled_sort_order_and_persona(self):
        await self._section("late", order=30)
        await self._section("disabled", enabled=0, order=0)
        await self._section("tie_new", order=10, created=20)
        await self._section("tie_old", order=10, created=10)
        await self._section("foreign", persona="other", order=-1)
        rows = await self.book.custom_sections()
        self.assertEqual([s["key"] for s in rows], ["tie_old", "tie_new", "late"])
        self.assertEqual([s["builtin"] for s in rows], [False] * 3)
        self.assertEqual(rows[0], {"key": "tie_old", "title": "title_tie_old",
                                  "prompt_hint": "hint_tie_old", "source": "profile",
                                  "order": 10, "enabled": 1, "builtin": False})
        all_rows = await self.book.custom_sections(only_enabled=False)
        self.assertEqual([s["key"] for s in all_rows],
                         ["disabled", "tie_old", "tie_new", "late"])

    async def test_prompt_and_output_only_use_enabled_profile_definitions(self):
        for source in ("profile", "reflect", "relation", "manual"):
            await self._section("custom_" + source, source=source)
        await self._section("disabled", enabled=0)
        result = await self._build({"custom_profile": "accepted", "custom_reflect": "bad",
                                    "custom_relation": "bad", "custom_manual": "bad",
                                    "disabled": "bad", "invented": "bad"})
        prompt = self.provider.text_chat.call_args.kwargs["prompt"]
        self.assertIn('"custom_fields":{"custom_profile": ""}', prompt)
        self.assertIn('key="custom_profile"', prompt)
        self.assertIn("hint_custom_profile", prompt)
        for key in ("custom_reflect", "custom_relation", "custom_manual", "disabled"):
            self.assertNotIn(key, prompt)
        self.assertEqual(result["custom_fields"], {"custom_profile": "accepted"})

    async def test_first_profile_prompt_has_empty_example_and_previous_marker(self):
        result = await self._build({"invented": "discard"})
        prompt = self.provider.text_chat.call_args.kwargs["prompt"]
        self.assertIn('"custom_fields":{}', prompt)
        self.assertIn("（还没有画像，这是第一次）", prompt)
        self.assertNotIn("{previous}", prompt)
        self.assertEqual(result["custom_fields"], {})

    async def test_custom_cells_trim_and_truncate_at_500_characters(self):
        await self._section("long")
        await self._section("short")
        result = await self._build({"long": " " + "文" * 600 + " ", "short": " text "})
        self.assertEqual(result["custom_fields"], {"long": "文" * 500, "short": "text"})

    async def test_custom_fields_share_4000_character_budget_in_section_order(self):
        for i in reversed(range(10)):
            await self._section(f"cell{i}", order=i)
        result = await self._build({f"cell{i}": str(i) * 600 for i in range(10)})
        expected = {f"cell{i}": str(i) * 500 if i < 8 else "" for i in range(10)}
        self.assertEqual(result["custom_fields"], expected)
        self.assertEqual(sum(map(len, result["custom_fields"].values())), 4000)

    async def test_budget_truncates_the_last_nonempty_cell(self):
        for i in range(9):
            await self._section(f"cell{i}", order=i)
        result = await self._build({f"cell{i}": "x" * (450 if i == 0 else 500)
                                    for i in range(9)})
        self.assertEqual([len(v) for v in result["custom_fields"].values()],
                         [450] + [500] * 7 + [50])

    async def test_previous_profile_is_in_prompt_and_unselected_values_survive(self):
        for key in ("updated", "disabled", "deleted", "manual"):
            await self._section(key, source="manual" if key == "manual" else "profile")
        old = {"updated": "replace me", "disabled": " disabled old ",
               "deleted": "deleted old", "manual": "manual old"}
        await self._old_profile(old)
        await self.store.execute("DELETE FROM mem_profile_section WHERE section_key='deleted'")
        await self.store.execute("UPDATE mem_profile_section SET enabled=0 WHERE section_key='disabled'")
        self.assertEqual((await self.book.get("u"))["custom_fields"], old)
        result = await self._build({"updated": "new", "disabled": "bad", "deleted": "bad"})
        prompt = self.provider.text_chat.call_args.kwargs["prompt"]
        self.assertIn("总评：old summary", prompt)
        self.assertIn("称呼：old nickname", prompt)
        for key, value in old.items():
            self.assertIn(f"{key}：{value}", prompt)
        self.assertEqual(result["custom_fields"], dict(old, updated="new"))

    async def test_sections_beyond_generation_limit_keep_old_values(self):
        self.plugin.cfg.override("memory.user_profile.max_custom_sections", 1)
        await self._section("first", order=1)
        await self._section("second", order=2)
        await self._old_profile({"first": "old first", "second": "old second"})
        result = await self._build({"first": "new first", "second": "not selected"})
        self.assertEqual(result["custom_fields"], {"first": "new first", "second": "old second"})

    async def test_omitted_enabled_field_keeps_old_value(self):
        # 回归：模型漏返某个仍启用的自定义板块时，不能拿空串覆盖手维内容。
        await self._section("kept")
        await self._old_profile({"kept": "manually maintained"})
        result = await self._build({})
        self.assertEqual(result["custom_fields"]["kept"], "manually maintained")

    async def test_allowed_stage_threshold_and_explicit_override(self):
        self.assertEqual(await self.book.allowed("u", roll=False), (True, ""))
        await self.affinity.set_manual("u", score=100)
        ok, reason = await self.book.allowed("u", roll=False)
        self.assertFalse(ok)
        self.assertIn("没到门槛", reason)
        self.assertEqual(await self.book.allowed("u", roll=False, ignore_threshold=True), (True, ""))
        result = await self.book.build("u", force=True)
        self.assertFalse(result["ok"])
        self.provider.text_chat.assert_not_awaited()
        result = await self.book.build("u", force=True, ignore_threshold=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual((await self.book.get("u"))["summary"], "new summary")

    async def test_relation_threshold_exemption_requires_both_flag_and_relation(self):
        await self.affinity.set_manual("u", score=0)
        await self.plugin.memory.relations.upsert("u", primary_type="partner", source="manual")
        self.assertFalse((await self.book.allowed("u", roll=False))[0])
        self.plugin.cfg.override("memory.user_profile.min_stage_ignore_relation", True)
        self.assertEqual(await self.book.allowed("u", roll=False), (True, ""))
        await self.plugin.memory.relations.delete("u")
        self.assertFalse((await self.book.allowed("u", roll=False))[0])

    async def test_threshold_override_does_not_bypass_other_gates(self):
        for config, value, reason in (
            ("enabled", False, "画像总开关关着"),
            ("blocklist", ["u"], "在不再构建名单里"),
            ("whitelist_enabled", True, "不在白名单"),
        ):
            with self.subTest(config=config):
                self.plugin.cfg.clear_overrides()
                self.plugin.cfg.override("memory.user_profile." + config, value)
                self.assertEqual(await self.book.allowed("u", roll=False, ignore_threshold=True),
                                 (False, reason))


if __name__ == "__main__":
    unittest.main()
