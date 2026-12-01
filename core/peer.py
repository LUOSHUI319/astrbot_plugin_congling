"""跨插件对端（peer）探测与情绪 gate。

为什么单独一个模块，而不是塞进 probe.py：
- `probe.py` 只回答「谁在跑、我要不要让它」——它是启动期的责任划分。
- 这里回答「对方现在什么状态、这个动作要不要拦」——它是运行期逐轮的策略查询。

设计铁律（和记忆桥一致）：
1. 纯 `getattr` 探测，**绝不 import 对方模块**。对方没装/被禁用/版本不匹配，
   一律当作"不存在"，让本插件照常跑。
2. **fail-open**。gate 出任何异常都返回"放行"，绝不因为读不到情绪
   就把工具全禁掉——那是最糟的失败形态（工具静默失效，日志里还看不出为什么）。
3. 只读对方。不写对方配置、不推进对方状态、不调对方的写方法。
"""

from __future__ import annotations

import time
from typing import Any

from astrbot.api import logger

#: 对端键 → 识别用的名字片段（模块名 / 插件名都会比对）
PEERS: dict[str, tuple[str, ...]] = {
    "fish": ("astrbot_plugin_fish_heart", "fish_heart", "鱼的心"),
}

#: 探测结果缓存多久（秒）。热路径每次工具调用都会问，不能每次遍历插件列表。
SCAN_TTL = 30.0

# ------------------------------------------------------------------ gate 规则
# 结构：能力名 → [(条件, 系数, 说明)]
# 系数 0 = 直接拒绝；0<r<1 = 按概率拒绝；>=1 = 放行
# 条件用 lambda 读快照，返回 True 表示命中。
#
# 只列"明确该拦"的项。没列举的能力一律放行——宁可少拦，也不要误伤。
GATE_RULES: dict[str, list[tuple[str, float, str]]] = {
    # 空间写操作：生气/回避时没心情发说说
    "qzone.post": [
        ("mode==angry", 0.0, "这会儿正生气，没心情发说说"),
        ("mode==shut", 0.0, "现在不想说话"),
        ("tired", 0.35, "太累了，懒得发"),
    ],
    # 换头像：回避期不该换（像是在刷存在感）
    "avatar.change": [
        ("mode==shut", 0.0, "现在不想动这些"),
    ],
    # 外部查询类：疲惫/回避时不想干活
    "life.weather": [
        ("tired", 0.3, "今天懒得查了"),
        ("mode==shut", 0.3, "不想查"),
    ],
    "knowledge.web_peek": [
        ("tired", 0.3, "今天懒得翻"),
        ("mode==angry", 0.5, "现在没心思看这个"),
    ],
    "game.mc_status": [
        ("tired", 0.5, "懒得看服务器了"),
    ],
    "life.translate": [
        ("tired", 0.5, "脑子转不动了"),
    ],
}


def _cond(name: str, snap: dict) -> bool:
    """把规则里的字符串条件求值。不认识的条件一律 False（=不拦）。"""
    if name == "tired":
        return bool(snap.get("tired"))
    if name == "in_nap":
        return bool(snap.get("in_nap"))
    if name.startswith("mode=="):
        return str(snap.get("mode") or "") == name.split("==", 1)[1].strip()
    return False


class Peer:
    """对端插件探测 + 情绪快照 + gate 判定。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self._cache: dict[str, Any] | None = None
        self._stamp = 0.0

    # ------------------------------------------------------------ 探测
    def _scan(self) -> dict[str, Any]:
        found: dict[str, Any] = {}
        try:
            stars = self.plugin.context.get_all_stars() or []
        except Exception as exc:
            logger.debug(f"[congling] peer 扫描失败: {exc!r}")
            return found
        for meta in stars:
            if not bool(getattr(meta, "activated", True)):
                continue
            names = (
                str(getattr(meta, "name", "") or ""),
                str(getattr(meta, "root_dir_name", "") or ""),
            )
            for key, needles in PEERS.items():
                if any(n and n in name for name in names for n in needles):
                    found[key] = {
                        "name": names[0],
                        "dir": names[1],
                        # 版本要从 metadata 上取——插件实例的 config 里没有 version 字段，
                        # 用 getattr(config, "version") 永远是空，面板上就显示成 "v?"
                        "version": str(getattr(meta, "version", "") or ""),
                        "instance": getattr(meta, "star_cls", None),
                        "config": getattr(meta, "config", None),
                    }
        return found

    def scan(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        if not force and self._cache is not None and (now - self._stamp) < SCAN_TTL:
            return self._cache
        self._cache = self._scan()
        self._stamp = now
        if self._cache:
            logger.debug(f"[congling] peer 就绪: {', '.join(self._cache)}")
        return self._cache

    def present(self, key: str = "fish") -> bool:
        return key in self.scan()

    def instance(self, key: str = "fish") -> Any | None:
        return (self.scan().get(key) or {}).get("instance")

    # ------------------------------------------------------------ 情绪
    def emotion(self, key: str = "fish") -> dict:
        """读对端的情绪快照。拿不到就是 {}，调用方据此放行。"""
        inst = self.instance(key)
        if inst is None:
            return {}
        fn = getattr(inst, "emotion_snapshot", None)
        if not callable(fn):
            return {}
        try:
            snap = fn()
            return snap if isinstance(snap, dict) else {}
        except Exception as exc:
            logger.debug(f"[congling] 读对端情绪失败: {exc!r}")
            return {}

    def gate(self, capability_name: str) -> tuple[float, str]:
        """这个能力现在能不能跑。返回 (系数, 说明)。

        系数 >=1 放行；0 < 系数 < 1 按概率拒绝；<=0 直接拒绝。
        **任何异常都返回 (1.0, "")** —— fail-open，绝不静默禁掉工具。
        """
        try:
            if not self.plugin.cfg.bool("collab.enabled", True):
                return 1.0, ""
            if not self.plugin.cfg.bool("collab.emotion_gate", False):
                return 1.0, ""
            rules = GATE_RULES.get(capability_name)
            if not rules:
                return 1.0, ""
            snap = self.emotion()
            if not snap:
                return 1.0, ""
            # 生气档下只对"她自己想做的事"敏感；纯事实查询不受影响，
            # 否则一吵架连时间都查不了，反而出戏。
            for cond, factor, reason in rules:
                if _cond(cond, snap) and factor < 1.0:
                    return factor, reason
            return 1.0, ""
        except Exception as exc:
            logger.debug(f"[congling] gate 判定失败（放行）: {exc!r}")
            return 1.0, ""

    # ------------------------------------------------------------ 汇报
    def snapshot(self) -> dict[str, Any]:
        """给面板看的一份摘要。"""
        peers = self.scan()
        out: dict[str, Any] = {"peers": {}, "emotion": {}}
        for key, info in peers.items():
            out["peers"][key] = {
                "name": info.get("name") or "",
                "dir": info.get("dir") or "",
                "instance": info.get("instance") is not None,
                "config": info.get("config") is not None,
            }
        if peers.get("fish"):
            snap = self.emotion()
            if snap:
                out["emotion"] = snap
        return out
