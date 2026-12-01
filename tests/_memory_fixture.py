from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
for path in (str(PLUGIN_ROOT), str(PLUGIN_ROOT.parent)):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests._env import isolate_data_dir

# AstrBot imports can create relative data files, even without a live instance.
isolate_data_dir()

from astrbot_plugin_congling.core.config import Config
from astrbot_plugin_congling.core import paths
from astrbot_plugin_congling.core.store import Store


class FakePlugin:
    def __init__(self, store, raw=None):
        self.cfg = Config(raw or {})
        self.store = store
        self.memory = SimpleNamespace()


class DatabaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = isolate_data_dir()
        self.assertEqual(paths._cache.get("root"), root)
        self.assertEqual(Path.cwd(), root)
        directory = tempfile.TemporaryDirectory(prefix="memory_unit_", dir=root)
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "test.db")
        self.addAsyncCleanup(self.store.close)
        await self.store.open()
        self.plugin = FakePlugin(self.store)


class FakeRequest:
    def __init__(self, payload):
        self.payload = payload
        self.query = {}

    async def json(self, default=None):
        return self.payload
