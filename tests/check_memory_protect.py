"""记忆保护（memory.protect_all）功能自检。

验四件事：
1. 打开时把 archived 全部捞回 active，deleted 不动、forgotten 要显式勾才动；
2. 打开期间 decay() 直接跳过，一条都不改；
3. 曲线在这一档是平的 100%，「该复习」全为 0（面板不能画着往下掉）；
4. 关掉之后衰减立刻接着算，不用等第二天。

跑法（在插件目录下）：
    python tests/check_memory_protect.py
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
for path in (str(PLUGIN_ROOT), str(PLUGIN_ROOT.parent), str(TESTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from _env import isolate_data_dir

isolate_data_dir("congling_protect_test_")

DAY = 86400
_failed = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global _failed
    if ok:
        print(f"  [ok ] {label}")
    else:
        _failed += 1
        print(f"  [FAIL] {label} {detail}")


class FakeStar:
    def __init__(self, name: str) -> None:
        self.name = name
        self.root_dir_name = name
        self.activated = True
        self.star_cls = None


class FakeContext:
    def __init__(self) -> None:
        self.routes: list[tuple] = []
        self.stars = [FakeStar("astrbot_plugin_private_companion")]

    def get_all_stars(self):
        return self.stars

    def register_web_api(self, route, handler, methods, desc):
        self.routes.append((route, handler, methods, desc))

    def get_using_provider(self):
        return None

    def get_provider_by_id(self, provider_id):
        return None

    def get_using_stt_provider(self):
        return None

    def get_config(self):
        return {}


class FakeRequest:
    """替掉 astrbot.api.web.request：脚本里没有 HTTP 上下文。"""

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    async def json(self, default=None):
        return self.payload

    def query(self):
        return {}


async def main() -> int:
    from astrbot_plugin_congling.main import ConglingPlugin
    from astrbot_plugin_congling.memory.forgetting import ForgettingCurve
    from astrbot_plugin_congling.memory.maintenance import Maintenance
    from astrbot_plugin_congling.page_api import memory_v2 as mv

    plugin = ConglingPlugin(FakeContext(), {})
    await plugin.initialize()

    mem = plugin.memory
    store = plugin.store
    api = plugin.page_api
    now = int(time.time())

    # ---------------------------------------------------------------- 造数据
    await store.execute("DELETE FROM mem_atom")
    rows = [
        # text, status, decay, level, created_at, last_hit_at, next_review_at
        ("老三", "active", 1.0, 1, now - 400 * DAY, 0, 0),
        ("归档甲", "archived", 0.40, 3, now - 90 * DAY, now - 40 * DAY, 111),
        ("归档乙", "archived", 0.30, 2, now - 80 * DAY, now - 30 * DAY, 222),
        ("遗忘丙", "forgotten", 0.08, 1, now - 300 * DAY, 0, 333),
        ("删掉的", "deleted", 1.0, 3, now - 10 * DAY, 0, 0),
    ]
    for text, status, decay, level, created, hit, review in rows:
        await store.execute(
            "INSERT INTO mem_atom(persona_id, scope, text, status, decay, mem_level, "
            "created_at, last_hit_at, next_review_at, importance, hit_count) "
            "VALUES('ling','user',?,?,?,?,?,?,?,0.6,0)",
            (text, status, decay, level, created, hit, review),
        )

    async def state():
        got = await store.fetch_all("SELECT text, status, decay, next_review_at FROM mem_atom")
        return {r["text"]: r for r in got}

    # ---------------------------------------------------------------- 1. 初始
    print("\n[1] 初始状态")
    info = (await api.memory_protect())["data"]
    check("默认未开启", info["enabled"] is False, str(info))
    check("归档 2 条", info["archived"] == 2, str(info["archived"]))
    check("遗忘 1 条", info["forgotten"] == 1, str(info["forgotten"]))

    # ---------------------------------------------------------------- 2. 打开
    print("\n[2] 打开保护（只捞归档）")
    mv.request = FakeRequest({"enabled": True})
    saved = (await api.memory_protect_save())["data"]
    check("捞回 2 条", saved["restored"] == 2, str(saved))
    st = await state()
    check("归档甲 → active", st["归档甲"]["status"] == "active", st["归档甲"]["status"])
    check("归档乙 → active", st["归档乙"]["status"] == "active", st["归档乙"]["status"])
    check("遗忘丙 没动", st["遗忘丙"]["status"] == "forgotten", st["遗忘丙"]["status"])
    check("deleted 没动", st["删掉的"]["status"] == "deleted", st["删掉的"]["status"])
    check("decay 复位到 1", abs(float(st["归档甲"]["decay"]) - 1.0) < 1e-9, str(st["归档甲"]["decay"]))
    check("next_review_at 清零", int(st["归档甲"]["next_review_at"]) == 0)
    check("配置已生效", plugin.cfg.bool("memory.protect_all", False) is True)

    # ---------------------------------------------------------------- 3. 曲线
    print("\n[3] 曲线在这一档应该是平的")
    curve = ForgettingCurve(plugin)
    check("protected=True", curve.protected is True)
    pv = curve.preview(45)
    flat = all(abs(v - 1.0) < 1e-9 for series in pv["series"].values() for v in series)
    check("45 天里所有等级都保持 100%", flat)
    check("没有待复习", all(v == 0 for v in pv["review_days"].values()), str(pv["review_days"]))

    # ---------------------------------------------------------------- 4. 不衰减
    print("\n[4] 衰减任务应该整体跳过")
    before = await state()
    maint = Maintenance(plugin, mem.atoms, mem.retriever)
    changed = await maint.decay()
    after = await state()
    check("decay() 返回 0", changed == 0, str(changed))
    check(
        "一条没改",
        all(
            before[k]["status"] == after[k]["status"]
            and abs(float(before[k]["decay"]) - float(after[k]["decay"])) < 1e-9
            for k in before
        ),
    )
    mark = await store.kv_get(
        f"maintenance:decay:{plugin.cfg.persona_id}:{time.strftime('%Y-%m-%d')}", ""
    )
    check("没有占掉「今天已衰减」的标记", mark != "done", str(mark))

    # ---------------------------------------------------------------- 5. 连遗忘一起捞
    print("\n[5] 连遗忘池一起捞回来")
    mv.request = FakeRequest({"enabled": True, "include_forgotten": True})
    saved = (await api.memory_protect_save())["data"]
    check("捞回 1 条", saved["restored"] == 1, str(saved))
    st = await state()
    check("遗忘丙 → active", st["遗忘丙"]["status"] == "active", st["遗忘丙"]["status"])
    check("deleted 仍然没动", st["删掉的"]["status"] == "deleted")

    # ---------------------------------------------------------------- 6. 关掉
    print("\n[6] 关掉之后衰减立刻接着算")
    mv.request = FakeRequest({"enabled": False})
    await api.memory_protect_save()
    check("配置已关闭", plugin.cfg.bool("memory.protect_all", False) is False)
    check("protected=False", ForgettingCurve(plugin).protected is False)
    changed = await maint.decay()
    st = await state()
    check("decay() 有改动", changed > 0, str(changed))
    check("400 天没被想起的掉出 active", st["老三"]["status"] != "active", st["老三"]["status"])
    check("decay 值掉下来了", float(st["老三"]["decay"]) < 0.45, str(st["老三"]["decay"]))

    await plugin.terminate()

    print("\n" + ("通过" if not _failed else f"失败 {_failed} 项"))
    return 1 if _failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
