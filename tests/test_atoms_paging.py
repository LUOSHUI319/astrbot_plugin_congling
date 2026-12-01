from __future__ import annotations

import unittest
from unittest.mock import patch

from tests._memory_fixture import DatabaseTest, FakeRequest

from astrbot_plugin_congling.memory.subject import SubjectBook
from astrbot_plugin_congling.page_api import memory_v2


class AtomsPagingTest(DatabaseTest):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.subjects = SubjectBook(self.plugin)
        self.plugin.memory.subjects = self.subjects
        self.api = memory_v2.MemoryV2Mixin()
        self.api.plugin = self.plugin
        self.api.cfg = self.plugin.cfg
        # Deliberately disagree on id, created_at and recall score.
        rows = [
            (1, "ling", "u", "active", 0, 5, "fact", "a", 900, 1.0),
            (2, "ling", "u", "archived", 0, 2, "event", "a", 800, 0.9),
            (3, "ling", "u", "forgotten", 0, 1, "fact", "b", 700, 0.1),
            (4, "ling", "u", "active", 1, 3, "fact", "b", 1000, 0.8),
            (5, "ling", "other", "active", 0, 2, "event", "b", 600, 0.7),
            (6, "ling", "u", "active", 0, 0, "fact", "a", 100, 0.3),
            (7, "ling", "u", "active", None, 2, "event", "b", 500, 0.2),
            (8, "other_persona", "u", "active", 0, 5, "fact", "a", 2000, 1.0),
            (9, "ling", "unrelated", "active", 0, 5, "fact", "c", 3000, 1.0),
            (10, "ling", "u", "active", 0, 2, "event", "a", 200, 0.1),
            (11, "ling", "u", "archived", 0, 2, "event", "b", 1100, 0.1),
        ]
        for row in rows:
            await self.store.execute(
                "INSERT INTO mem_atom(id,persona_id,subject_id,status,unread,mem_level,kind,"
                "session_id,created_at,decay,text,session_kind,session_label) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,'group',?)", (*row, f"body-{row[0]}", row[7]))
        for atom_id in (1, 5, 8):
            await self.store.execute(
                "INSERT INTO mem_atom_tag(atom_id,subject_key,role,created_at) VALUES(?,'u','subject',0)",
                (atom_id,))

    async def _ids(self, **kwargs):
        return [row["id"] for row in await self.subjects.atoms_of("u", **kwargs)]

    async def _page(self, **kwargs):
        with patch.object(memory_v2, "request", FakeRequest({"key": "u", **kwargs})):
            response = await self.api.memory_person_atoms()
        self.assertTrue(response["ok"], response)
        return response["data"]

    async def test_status_spellings_and_default_active(self):
        self.assertEqual(await self._ids(order="time"), [10, 7, 6, 5, 1])
        for status, expected in (
            ("active", [10, 7, 6, 5, 1]), ("archived", [11, 2]),
            ("with_archived", [11, 10, 7, 6, 5, 2, 1]),
            ("active,archived", [11, 10, 7, 6, 5, 2, 1]),
            ("all", [11, 10, 7, 6, 5, 3, 2, 1]),
            (None, [11, 10, 7, 6, 5, 3, 2, 1]),
            ("", [11, 10, 7, 6, 5, 3, 2, 1]),
        ):
            with self.subTest(status=status):
                self.assertEqual(await self._ids(status=status, order="time"), expected)

    async def test_unread_is_excluded_by_default_and_included_on_request(self):
        rows = await self.subjects.atoms_of("u")
        self.assertEqual({r["text"] for r in rows}, {f"body-{i}" for i in (1, 5, 6, 7, 10)})
        rows = await self.subjects.atoms_of("u", include_unread=True, order="time")
        self.assertEqual([r["id"] for r in rows], [10, 7, 6, 5, 4, 1])
        self.assertEqual(next(r["text"] for r in rows if r["id"] == 4), "body-4")

    async def test_level_kind_and_session_filters_individually_and_combined(self):
        for filters, expected in (
            ({"level": 0}, [6]), ({"level": 2}, [10, 7, 5]),
            ({"kind": "event"}, [10, 7, 5]), ({"session": "a"}, [10, 6, 1]),
            ({"level": 2, "kind": "event", "session": "b"}, [7, 5]),
            ({"level": 2, "kind": "fact", "session": "b"}, []),
        ):
            with self.subTest(filters=filters):
                self.assertEqual(await self._ids(order="time", **filters), expected)

    async def test_direct_and_tagged_subjects_are_deduplicated_and_persona_scoped(self):
        self.assertEqual(await self._ids(order="time"), [10, 7, 6, 5, 1])
        self.assertEqual(await self.subjects.atoms_of("nobody"), [])

    async def test_cursor_forces_id_order_even_when_recall_requested(self):
        self.assertEqual(await self._ids(order="recall"), [1, 5, 6, 7, 10])
        self.assertEqual(await self._ids(cursor=12, order="recall"), [10, 7, 6, 5, 1])
        self.assertEqual(await self._ids(cursor=7, order="recall"), [6, 5, 1])
        self.assertEqual(await self._ids(order="time"), [10, 7, 6, 5, 1])

    async def test_full_cursor_walk_has_no_gaps_or_duplicates(self):
        for order, cursor in (("time", 0), ("recall", 12)):
            with self.subTest(order=order):
                seen = []
                for _ in range(10):
                    page = await self._ids(status="all", include_unread=True,
                                           order=order, cursor=cursor, limit=3)
                    if not page:
                        break
                    seen.extend(page)
                    cursor = page[-1]
                self.assertEqual(seen, [11, 10, 7, 6, 5, 4, 3, 2, 1])
                self.assertEqual(len(set(seen)), len(seen))
                self.assertEqual(page, [])

    async def test_api_has_more_and_next_cursor_match_remaining_records(self):
        for page_size in (1, 2, 5, 20):
            with self.subTest(page_size=page_size):
                remaining = [10, 7, 6, 5, 1]
                seen = []
                cursor = 0
                for _ in range(10):
                    page = await self._page(limit=page_size, cursor=cursor)
                    ids = [r["id"] for r in page["items"]]
                    self.assertEqual(ids, remaining[:page_size])
                    remaining = remaining[page_size:]
                    self.assertEqual(page["has_more"], bool(remaining))
                    self.assertEqual(page["next_cursor"], ids[-1] if remaining else 0)
                    seen.extend(ids)
                    if not page["has_more"]:
                        break
                    cursor = page["next_cursor"]
                self.assertEqual(seen, [10, 7, 6, 5, 1])
                self.assertEqual(remaining, [])
        page = await self._page(cursor=1)
        self.assertEqual((page["items"], page["has_more"], page["next_cursor"]), ([], False, 0))

    async def test_api_cursor_with_recall_keeps_all_remaining_records(self):
        page = await self._page(cursor=12, order="recall", limit=3)
        self.assertEqual([r["id"] for r in page["items"]], [10, 7, 6])
        self.assertEqual((page["has_more"], page["next_cursor"]), (True, 6))
        page = await self._page(cursor=6, order="recall", limit=3)
        self.assertEqual([r["id"] for r in page["items"]], [5, 1])
        self.assertEqual((page["has_more"], page["next_cursor"]), (False, 0))

    async def test_recall_first_page_seeds_lossless_cursor_walk(self):
        # 回归：cursor=0 也必须按 id 排，否则第一页按 recall 分数取、
        # 后面的页按 id 截断，排序键对不上，低 id 的第一页会丢掉高 id 的记录。
        seen = []
        cursor = 0
        for _ in range(10):
            page = await self._page(cursor=cursor, order="recall", limit=2)
            seen.extend(r["id"] for r in page["items"])
            if not page["has_more"]:
                break
            cursor = page["next_cursor"]
        self.assertEqual(sorted(seen), [1, 5, 6, 7, 10])

    async def test_sessions_default_active_counts_and_last_at_order(self):
        # Test the shared status contract separately from the unread discrepancy.
        await self.store.execute("UPDATE mem_atom SET unread=0 WHERE id=4")
        groups = await self.subjects.sessions_of("u")
        self.assertEqual([(g["session_id"], g["c"], g["last_at"]) for g in groups],
                         [("b", 3, 1000), ("a", 3, 900)])
        for status in ("active", "archived", "with_archived", "all", "active,archived"):
            with self.subTest(status=status):
                atoms = await self.subjects.atoms_of("u", status=status)
                groups = await self.subjects.sessions_of("u", status=status)
                expected = {}
                for atom in atoms:
                    count, last = expected.get(atom["session_id"], (0, 0))
                    expected[atom["session_id"]] = (count + 1, max(last, atom["created_at"]))
                self.assertEqual({g["session_id"]: (g["c"], g["last_at"]) for g in groups}, expected)
                times = [g["last_at"] for g in groups]
                self.assertEqual(times, sorted(times, reverse=True))

    async def test_sessions_exclude_unread_like_default_atoms(self):
        # 回归：sessions_of() 必须跟 atoms_of() 默认口径一致，把未补读的也排除，
        # 否则「按会话」顶上的总数会比实际能翻出来的多。
        atoms = await self.subjects.atoms_of("u")
        groups = await self.subjects.sessions_of("u")
        self.assertEqual(sum(g["c"] for g in groups), len(atoms))


if __name__ == "__main__":
    unittest.main()
