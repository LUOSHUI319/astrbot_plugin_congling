"""跨插件协作：意图 vs 实际值 的比对。

A 期（本文件当前形态）**只读**：算出每一项「应该归谁」「两边实际是什么」「哪里不对」，
一个字节都不写回配置。写操作留给 B 期的 apply()，且必须走白名单。

为什么单独一个文件，而不是塞进 page_api：
页面只是展示层。哪天要从命令、从启动自检、从快照恢复里复用同一份判定逻辑，
把规则写在 HTTP handler 里就只能复制三遍。这里放规则，page_api 只放序列化。

三项铁律：
1. **只读**。本文件不调 save_config、不写对方的任何键。
2. **不猜**。读不到的一律标 unknown，不拿默认值假装成实际值——
   面板上"看起来正常其实没生效"比"明确告警"危险得多。
3. **不抛**。任何异常都降级成 state=unknown 的一项，页面照常能打开。
"""

from __future__ import annotations

import json
import time
from typing import Any

from astrbot.api import logger

#: 允许写入的键白名单，**带期望类型**。
#:
#: 不在表里的键，任何路径都写不进去——这是防"一个 UI bug 把对方配置写坏"的唯一可靠手段。
#: 类型一并声明，是因为写配置最阴的失败形态不是报错，而是把 `False` 写成字符串 `"false"`
#: （任何 `bool("false")` 都是 True）。写完再也不会生效，但表面上一切正常。
PEER_WRITABLE: dict[str, dict[str, Any]] = {
    "fish": {
        "proactive.enabled": bool,
        "proactive.chat_checkin_enabled": bool,
        "proactive.target_umo": str,
        "proactive.cooldown_hours": (int, float),
        "proactive.daily_limit": int,
        "proactive.min_idle_minutes": int,
        "proactive.memory_recall": bool,
        "proactive.memory_plugins": list,
        "sleep.enabled": bool,
        "inject.enabled": bool,
        "perception.owner_ids": list,
    },
}

#: 本插件自己的可写键（同样白名单 + 类型）。
#: 只列协作页真的会动的那几个，别的一律不给改。
SELF_WRITABLE: dict[str, Any] = {
    "proactive.enabled": bool,
    "night.enabled": bool,
    "close.enabled": bool,
    "compat.yield_emotion": bool,
    "memory.enabled": bool,
    "capability.enabled": bool,
    "collab.accept_peer_send": bool,
    "collab.emotion_gate": bool,
}

#: 意图 → 两边具体配置键。
#:
#: 这是整个协作页的核心：用户只回答一次「这条归谁」，剩下的键位由这里翻译。
#: 每一项都要求**切换后两边自洽**——比如选鱼开口，就必须同时把从绫关掉，
#: 否则两套闸门互不通报，表现就是"刚问完一句过一会儿又来一句"。
WRITE_PLANS: dict[str, dict[str, tuple[tuple[str, str, Any], ...]]] = {
    "proactive": {
        "fish": (
            ("fish", "proactive.enabled", True),
            ("congling", "proactive.enabled", False),
        ),
        "congling": (
            ("congling", "proactive.enabled", True),
            ("fish", "proactive.enabled", False),
            ("fish", "proactive.chat_checkin_enabled", False),
        ),
        "off": (
            ("congling", "proactive.enabled", False),
            ("fish", "proactive.enabled", False),
        ),
    },
    "sleep": {
        "fish": (
            ("fish", "sleep.enabled", True),
            ("congling", "night.enabled", False),
            ("congling", "close.enabled", False),
        ),
        "congling": (
            ("congling", "night.enabled", True),
            ("congling", "close.enabled", True),
            ("fish", "sleep.enabled", False),
        ),
        "off": (
            ("congling", "night.enabled", False),
            ("congling", "close.enabled", False),
            ("fish", "sleep.enabled", False),
        ),
    },
    "state_line": {
        "fish": (
            ("congling", "compat.yield_emotion", True),
            ("fish", "inject.enabled", True),
        ),
        "congling": (
            ("congling", "compat.yield_emotion", False),
            ("fish", "inject.enabled", False),
        ),
        # 没有"两边都不说状态"的写法：yield_emotion 是"让位给鱼"，
        # 关掉它等于从绫自己说，凑不出"都不说"。所以 ITEMS 里这一项只给两态。
    },
    "memory": {
        "congling": (
            ("congling", "memory.enabled", True),
            ("fish", "proactive.memory_recall", True),
            ("fish", "proactive.memory_plugins", ["astrbot_plugin_congling"]),
        ),
        "off": (
            ("congling", "memory.enabled", False),
            ("fish", "proactive.memory_recall", False),
        ),
    },
    "expression": {
        "congling": (("congling", "collab.accept_peer_send", True),),
        "fish": (("congling", "collab.accept_peer_send", False),),
    },
    "tools": {
        "congling": (("congling", "capability.enabled", True),),
        "off": (("congling", "capability.enabled", False),),
    },
}

#: 从绫认识的外部插件目录。
#:
#: 和 probe.KNOWN_PLUGINS 的分工：那张表只回答"扫到谁、我要不要让它"，
#: 是给程序判断用的；这张表回答"扫到了之后具体怎么相处的"，是给人看的。
#: 两者必须一一对应——多一个少一个，面板上就会出现"扫到了但不知道为什么"的情况。
#:
#: level 的含义：
#:   protocol   —— 双向协议。有专门接口，不只是让位（目前只有鱼的心）
#:   yield      —— 让位。检测到它就不抢这块活，避免双人格 / 双延时 / 双写
#:   capability —— 能力借用。用它提供的素材，或让它接管某个输出面
PEER_CATALOG: dict[str, dict[str, Any]] = {
    "astrbot_plugin_fish_heart": {
        "name": "鱼的心",
        "level": "protocol",
        "level_cn": "双向协议",
        "desc": "九维情绪、五档状态、主动开口、作息。目前唯一实现了双向接口的对端。",
        "gives": ["情绪快照（只读，不推进它的状态）", "记忆召回 / 写回协议", "它把主动消息交给本插件代发"],
        "takes": ["状态自述中的「时段」那一句", "主动开口的决策与内容", "作息与睡眠"],
    },
    "astrbot_plugin_private_companion": {
        "name": "Private Companion",
        "level": "yield",
        "level_cn": "让位",
        "desc": "另一个拟人主链路。它在跑时本插件不注入人格，避免两份人设打架。",
        "gives": ["它自己的人格与表达"],
        "takes": ["人格提示词注入"],
    },
    "astrbot_plugin_livingmemory": {
        "name": "LivingMemory",
        "level": "yield",
        "level_cn": "让位",
        "desc": "长期记忆插件。检测到就把记忆整块让出去，避免同一句话写两份。",
        "gives": ["它自己的记忆检索与存储"],
        "takes": ["记忆注入与回写"],
    },
    "astrbot_plugin_memory_companion": {
        "name": "Memory Companion",
        "level": "yield",
        "level_cn": "让位",
        "desc": "同上，记忆类插件，检测到即让位。",
        "gives": ["它自己的记忆能力"],
        "takes": ["记忆注入与回写"],
    },
    "astrbot_plugin_lite_memory": {
        "name": "Lite Memory",
        "level": "yield",
        "level_cn": "让位",
        "desc": "轻量记忆。同上，让位。",
        "gives": ["它自己的记忆能力"],
        "takes": ["记忆注入与回写"],
    },
    "astrbot_plugin_reply_delay": {
        "name": "回复延时",
        "level": "yield",
        "level_cn": "让位",
        "desc": "负责「想一会儿再回」的节奏。它在跑时本插件不再包装 event.send。",
        "gives": ["它自己的延时节奏"],
        "takes": ["发送节奏接管"],
    },
    "astrbot_plugin_no_newline": {
        "name": "不分段",
        "level": "yield",
        "level_cn": "让位",
        "desc": "管换行/分段规矩。它在跑时本插件不重复处理换行。",
        "gives": ["它自己的换行规则"],
        "takes": ["换行守卫"],
    },
    "astrbot_plugin_quote_probability": {
        "name": "引用概率",
        "level": "yield",
        "level_cn": "让位",
        "desc": "管「什么时候引用上一条」。它在跑时本插件不再自己决定引用。",
        "gives": ["它自己的引用策略"],
        "takes": ["引用决策"],
    },
    "astrbot_plugin_stealer": {
        "name": "表情包小偷",
        "level": "capability",
        "level_cn": "能力借用",
        "desc": "表情包库。本插件不重复建库，直接从它那儿取图。",
        "gives": ["表情包素材与检索"],
        "takes": [],
    },
    "astrbot_plugin_qzone_ultra": {
        "name": "空间 Ultra",
        "level": "capability",
        "level_cn": "能力借用",
        "desc": "QQ 空间自动化。检测到就避开，避免两个插件同时发说说。",
        "gives": ["它自己的空间发布流程"],
        "takes": ["空间自动发布"],
    },
    "astrbot_plugin_mmx_cli_tool": {
        "name": "MiniMax 工具",
        "level": "capability",
        "level_cn": "能力借用",
        "desc": "语音/音乐生成。本插件检测到就复用它的能力，不重复造。",
        "gives": ["语音与音乐生成"],
        "takes": [],
    },
    "astrbot_plugin_tts": {
        "name": "TTS",
        "level": "capability",
        "level_cn": "能力借用",
        "desc": "语音合成。检测到就用它发声。",
        "gives": ["语音合成"],
        "takes": [],
    },
}

#: 已经被并进从绫、原插件应当停用的那几个。
#:
#: 为什么要单独列：它们不再出现在「外部插件」里（因为功能在从绫内部了），
#: 但用户在插件列表里还看得见这些停用的插件，页面上不交代一句就会显得莫名其妙——
#: 「这插件停了是坏了还是怎么着？」
ABSORBED_CATALOG: dict[str, dict[str, Any]] = {
    "astrbot_plugin_group_mute": {
        "title": "禁言小工具", "where": "群管",
        "desc": "禁言 / 解禁，命令和 LLM 工具都搬进从绫了",
        "commands": ["/禁言", "/解禁"],
    },
    "astrbot_plugin_recall": {
        "title": "撤回小工具", "where": "群管",
        "desc": "撤回自己刚发的话、引用撤回，命令不变",
        "commands": ["/撤回", "/recall"],
    },
    "astrbot_plugin_group_welcome": {
        "title": "进群欢迎", "where": "群管",
        "desc": "搬进来之后多了一样它原本做不到的：每个群可以有自己的欢迎语",
        "commands": [],
    },
    "astrbot_plugin_balance": {
        "title": "余额", "where": "群管",
        "desc": "查当前模型账户余额，认家逻辑原样保留",
        "commands": ["/余额"],
    },
    "astrbot_plugin_token_stats": {
        "title": "会话用量统计", "where": "协作 → 用量",
        "desc": "按会话看 token 用量。数据改由从绫自己记，因为主库那张表的 token 字段虚高",
        "commands": ["/token"],
    },
    "astrbot_plugin_ask_counter": {
        "title": "用量统计", "where": "协作 → 用量",
        "desc": "按人统计发言与 token。历史累计已导入从绫，新数据从现在开始记",
        "commands": ["/用量统计", "/提问清零"],
    },
}

#: 快照保留份数
SNAPSHOT_KEEP = 20

#: 一键方案。每项只是把若干个「归属」打包，最终仍然走 WRITE_PLANS，
#: 不额外发明任何写入路径——否则"预设改出来的状态"和"逐项改出来的状态"
#: 会变成两套逻辑，迟早对不上。
PRESETS: dict[str, dict[str, Any]] = {
    "emotion": {
        "label": "情绪优先",
        "desc": "开口 / 作息 / 状态自述归鱼，记忆 / 表达 / 工具归从绫",
        "items": {
            "proactive": "fish",
            "sleep": "fish",
            "state_line": "fish",
            "memory": "congling",
            "expression": "congling",
            "tools": "congling",
        },
    },
    "tools": {
        "label": "工具优先",
        "desc": "只让鱼管情绪本身，状态自述与表达都留给从绫",
        "items": {
            "proactive": "fish",
            "sleep": "fish",
            "state_line": "congling",
            "memory": "congling",
            "expression": "congling",
            "tools": "congling",
        },
    },
    "minimal": {
        "label": "全关只看",
        "desc": "谁都不主动、工具全关 —— 只想静静看她说说话",
        "items": {
            "proactive": "off",
            "sleep": "fish",
            "state_line": "fish",
            "memory": "congling",
            "expression": "congling",
            "tools": "off",
        },
    },
    "reset": {
        "label": "交还从绫",
        "desc": "把开口与作息也还给从绫，等同于没装鱼的心时的样子",
        "items": {
            "proactive": "congling",
            "sleep": "congling",
            "state_line": "congling",
            "memory": "congling",
            "expression": "congling",
            "tools": "congling",
        },
    },
}

#: 六项冲突功能。segments 决定面板上的三态按钮有几个、叫什么。
ITEMS: tuple[dict[str, Any], ...] = (
    {
        "key": "proactive",
        "title": "主动开口",
        "desc": "她因为想你才开口，不是打卡",
        "authority_key": "collab.authority_proactive",
        "segments": (("fish", "鱼的心"), ("congling", "从绫"), ("off", "关闭")),
    },
    {
        "key": "sleep",
        "title": "作息睡眠",
        "desc": "会累、会睡、会做梦",
        "authority_key": "collab.authority_sleep",
        "segments": (("fish", "鱼的心"), ("congling", "从绫"), ("off", "关闭")),
    },
    {
        "key": "state_line",
        "title": "状态自述",
        "desc": "她此刻累不累、心情怎样",
        "authority_key": "collab.authority_state_line",
        # 只给两态：没有"两边都不说状态"的可行配置（见 WRITE_PLANS 的注释）
        "segments": (("fish", "鱼的心"), ("congling", "从绫")),
    },
    {
        "key": "memory",
        "title": "长期记忆",
        "desc": "记得你说过什么",
        "authority_key": "collab.authority_memory",
        # 鱼明确声明不建第二套记忆，所以它的格子是禁用的，不给"选了却没这功能"
        "segments": (("fish", "鱼的心"), ("congling", "从绫"), ("off", "关闭")),
        "disabled": ("fish",),
    },
    {
        "key": "expression",
        "title": "表达分流",
        "desc": "分句 / 延时 / 引用 / 表情",
        "authority_key": "collab.authority_expression",
        "segments": (("fish", "鱼的心"), ("congling", "从绫")),
    },
    {
        "key": "tools",
        "title": "工具能力",
        "desc": "查时间 / 天气 / 记忆 / 空间",
        "authority_key": "collab.authority_tools",
        "segments": (("congling", "从绫"), ("off", "关闭")),
    },
)

STATE_OK = "ok"
STATE_WARN = "warn"
STATE_DRIFT = "drift"
STATE_UNKNOWN = "unknown"


def _get(cfg: Any, path: str, default: Any = None) -> Any:
    """点号路径读配置；cfg 可能是 AstrBotConfig / dict / Config 包装。"""
    if cfg is None:
        return default
    try:
        getter = getattr(cfg, "get", None)
        if callable(getter):
            node = cfg
            for part in path.split("."):
                # Config 包装的 get 吃整条点路径
                if not hasattr(node, "get"):
                    return default
                node = node.get(part, None) if node is not cfg else getter(path, default)
                if node is None:
                    return default
            return node if node is not None else default
    except Exception:
        pass
    return default


def _read(cfg: Any, path: str, default: Any = None) -> Any:
    """读配置，两种形态都吃得下。

    AstrBotConfig（对端插件的 config）只接受逐段 `get("proactive")["enabled"]`；
    从绫自己的 `Config` 包装则支持整条 `get("proactive.enabled")`。

    **顺序必须是「先逐段、后整条」**：反过来的话，对 AstrBotConfig 调
    `get("proactive.enabled", default)` 会直接返回 default——而 default 常常是
    True / ""，于是面板上会显示一个看起来正常、其实从没读到的值。
    这个坑踩过一次：`target_umo` 明明配了，页面却报"没有目标会话"。
    """
    if cfg is None:
        return default

    # 1) 逐段下钻
    node: Any = cfg
    walked = True
    for part in path.split("."):
        getter = getattr(node, "get", None)
        try:
            if callable(getter):
                nxt = getter(part, None)
            else:
                nxt = getattr(node, part, None)
        except Exception:
            walked = False
            break
        if nxt is None:
            walked = False
            break
        node = nxt
    if walked and node is not None:
        return node

    # 2) 整条路径（给 Config 这种支持点路径的包装用）
    getter = getattr(cfg, "get", None)
    if callable(getter):
        try:
            value = getter(path, None)
            if value is not None:
                return value
        except Exception:
            pass
    return default


def _bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "是", "开"}
    if value is None:
        return default
    return bool(value)


class Reconciler:
    """把「意图 / 两边实际 / 问题」算成一份可直接喂给前端的数据。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.cfg = plugin.cfg

    # ------------------------------------------------------------ 对端
    def _peer(self) -> dict[str, Any]:
        """读对端（鱼的心）的元信息与配置对象。拿不到就是空。"""
        info: dict[str, Any] = {"present": False}
        try:
            peer = getattr(self.plugin, "peer", None)
            if peer is None:
                return info
            raw = peer.scan()
            entry = (raw or {}).get("fish")
            if not entry:
                return info
            inst = entry.get("instance")
            conf = entry.get("config")
            drivers = []
            for name in ("emotion_snapshot", "fish_heart_capabilities"):
                if callable(getattr(inst, name, None)):
                    drivers.append(name)
            # 诊断：实例到底是什么、上面有哪些相关方法。
            # 探测不到接口时，光看 drivers=[] 分不清是"没加载新代码"还是"拿错了对象"。
            debug: dict[str, Any] = {}
            try:
                debug["inst_type"] = type(inst).__name__ if inst is not None else None
                debug["inst_module"] = type(inst).__module__ if inst is not None else None
                debug["has_emotion_snapshot"] = hasattr(inst, "emotion_snapshot")
                debug["has_capabilities"] = hasattr(inst, "fish_heart_capabilities")
                debug["related_attrs"] = [
                    n for n in dir(inst)
                    if ("emotion" in n.lower() or "fish_heart" in n.lower() or "congling" in n.lower())
                ][:12]
                debug["conf_type"] = type(conf).__name__ if conf is not None else None
                debug["conf_keys"] = list(conf.keys())[:8] if hasattr(conf, "keys") else None
            except Exception as exc:
                debug["error"] = repr(exc)[:120]
            return {
                "present": True,
                # 面板上要显示"鱼的心"而不是"astrbot_plugin_fish_heart"——
                # meta.name 是插件目录名，给人看的东西得从目录表里取。
                "name": (PEER_CATALOG.get("astrbot_plugin_fish_heart") or {}).get("name")
                or str(entry.get("name") or "鱼的心"),
                "dir": str(entry.get("dir") or ""),
                "version": str(entry.get("version") or ""),
                "instance": inst is not None,
                "config": conf is not None,
                "drivers": drivers,
                "debug": debug,
                # 能被本插件代发的通道存在与否，决定表达那一项能不能真的收口
                "accepts_send": callable(getattr(self.plugin, "fish_heart_send_proactive", None))
                or callable(getattr(self.plugin, "congling_send_proactive", None)),
            }
        except Exception as exc:
            logger.debug(f"[congling] 协作页读对端失败: {exc!r}")
            return info

    def _peer_cfg(self) -> Any:
        try:
            peer = getattr(self.plugin, "peer", None)
            if peer is None:
                return None
            entry = (peer.scan() or {}).get("fish") or {}
            return entry.get("config")
        except Exception:
            return None

    def _emotion(self) -> dict[str, Any]:
        try:
            peer = getattr(self.plugin, "peer", None)
            if peer is None:
                return {}
            snap = peer.emotion()
            return snap if isinstance(snap, dict) else {}
        except Exception:
            return {}

    # ------------------------------------------------------------ 各项判定
    def _authority(self, item: dict[str, Any]) -> str:
        try:
            value = str(self.cfg.str(item["authority_key"], "") or "").strip()
        except Exception:
            value = ""
        if not value:
            # 没配过就按「鱼管情绪、从绫管其余」的默认意图推一个
            value = "fish" if item["key"] in ("proactive", "sleep", "state_line") else "congling"
        return value

    def _item_proactive(self, peer: dict, theirs: Any) -> dict[str, Any]:
        authority = self._authority({"key": "proactive", "authority_key": "collab.authority_proactive"})
        ours_on = _bool(_read(self.cfg, "proactive.enabled", True), True)
        their_on = _bool(_read(theirs, "proactive.enabled", True), True) if peer["present"] else None
        target = str(_read(theirs, "proactive.target_umo", "") or "").strip() if peer["present"] else ""
        cooldown = _read(theirs, "proactive.cooldown_hours", None) if peer["present"] else None
        daily = _read(theirs, "proactive.daily_limit", None) if peer["present"] else None

        facts: list[str] = []
        issues: list[dict[str, str]] = []
        if peer["present"]:
            facts.append(f"鱼：{'开' if their_on else '关'}")
            if their_on:
                if target:
                    facts.append(f"目标会话 {target}")
                if cooldown is not None:
                    facts.append(f"冷却 {cooldown}h")
                if daily is not None:
                    facts.append(f"日限 {daily} 条")
                else:
                    pass
                if not target:
                    issues.append({
                        "level": "high",
                        "text": "选了鱼开口，但鱼没有目标会话 —— 实际发不出去",
                        "key": "fish.proactive.target_umo",
                    })
        else:
            facts.append("鱼未运行")
        facts.append(f"从绫：{'开' if ours_on else '关'}")

        state = STATE_OK
        if authority == "fish" and peer["present"]:
            if their_on and not ours_on:
                state = STATE_OK
            elif their_on and ours_on:
                state = STATE_DRIFT
                issues.append({
                    "level": "high",
                    "text": "两边都在主动开口，会重复打扰",
                    "key": "congling.proactive.enabled",
                })
            else:
                state = STATE_DRIFT
                issues.append({
                    "level": "high",
                    "text": "意图是鱼开口，但鱼关着 —— 现在没人会主动找她",
                    "key": "fish.proactive.enabled",
                })
        elif authority == "congling":
            if ours_on and not their_on:
                state = STATE_OK
            else:
                state = STATE_DRIFT
                issues.append({
                    "level": "high",
                    "text": "意图是从绫开口，但两边的开关对不上",
                    "key": "congling.proactive.enabled",
                })
        elif authority == "off":
            if not ours_on and not their_on:
                state = STATE_OK
            else:
                state = STATE_WARN
                issues.append({"level": "mid", "text": "意图是关闭，但还有一边开着", "key": ""})
        if not peer["present"] and authority == "fish":
            state = STATE_WARN
            issues.append({
                "level": "high",
                "text": "意图交给鱼开口，但鱼不在运行 —— 她不会主动找你",
                "key": "",
            })
        return {"authority": authority, "state": state, "facts": facts, "issues": issues}

    def _item_sleep(self, peer: dict, theirs: Any) -> dict[str, Any]:
        authority = self._authority({"key": "sleep", "authority_key": "collab.authority_sleep"})
        ours_night = _bool(_read(self.cfg, "night.enabled", False), False)
        ours_close = _bool(_read(self.cfg, "close.enabled", True), True)
        their_sleep = _bool(_read(theirs, "sleep.enabled", True), True) if peer["present"] else None

        facts = []
        issues = []
        if peer["present"]:
            facts.append(f"鱼：{'开' if their_sleep else '关'}")
        facts.append(f"从绫长夜：{'开' if ours_night else '关'}")
        facts.append(f"收线静默：{'开' if ours_close else '关'}")

        state = STATE_OK
        if authority == "fish":
            if peer["present"] and their_sleep and not ours_night and not ours_close:
                state = STATE_OK
            elif not peer["present"]:
                state = STATE_WARN
                issues.append({
                    "level": "high",
                    "text": "作息交给鱼，但鱼不在运行 —— 她现在不会累也不会睡",
                    "key": "",
                })
            elif not their_sleep:
                state = STATE_DRIFT
                issues.append({"level": "high", "text": "意图是鱼管作息，但鱼关着", "key": "fish.sleep.enabled"})
            elif ours_night:
                state = STATE_DRIFT
                issues.append({
                    "level": "high",
                    "text": "两套作息同时开着，会各算各的",
                    "key": "congling.night.enabled",
                })
            elif ours_close:
                state = STATE_DRIFT
                issues.append({
                    "level": "mid",
                    "text": "作息交给鱼，但从绫收线静默还开着（运行期已自动避让，建议点切换收口）",
                    "key": "congling.close.enabled",
                })
        elif authority == "congling":
            if ours_night and not their_sleep:
                state = STATE_OK
            else:
                state = STATE_DRIFT
                issues.append({"level": "mid", "text": "意图是从绫管作息，但开关对不上", "key": "congling.night.enabled"})
            if getattr(self.plugin, "night", None) is None:
                state = STATE_WARN
                issues.append({
                    "level": "mid",
                    "text": "长夜模块未随启动加载，重载插件后生效",
                    "key": "congling.night.enabled",
                })
            if not ours_close:
                issues.append({
                    "level": "mid",
                    "text": "收线静默关着 —— 你说晚安之后她还会继续接话",
                    "key": "congling.close.enabled",
                })
        else:
            if not ours_night and not their_sleep and not ours_close:
                state = STATE_OK
            else:
                state = STATE_WARN
                issues.append({"level": "mid", "text": "意图关闭作息，但还有一边或收线静默开着", "key": ""})
        return {"authority": authority, "state": state, "facts": facts, "issues": issues}

    def _item_state_line(self, peer: dict, theirs: Any) -> dict[str, Any]:
        item_key = "state_line"
        authority = self._authority({"key": item_key, "authority_key": "collab.authority_state_line"})
        yield_emotion = _bool(_read(self.cfg, "compat.yield_emotion", True), True)
        their_inject = _bool(_read(theirs, "inject.enabled", True), True) if peer["present"] else None

        facts = []
        issues = []
        facts.append(f"从绫让位：{'开' if yield_emotion else '关'}")
        if peer["present"]:
            facts.append(f"鱼心境注入：{'开' if their_inject else '关'}")

        # 让位是否真的生效，取决于「开关」+「鱼在跑」+「鱼真的会注入」三者同时成立
        yielding = yield_emotion and peer["present"] and bool(their_inject)
        state = STATE_OK
        if authority == "fish":
            if not peer["present"]:
                state = STATE_WARN
                issues.append({
                    "level": "mid",
                    "text": "意图是鱼说状态，但鱼不在运行 —— 她这轮不会说累不累",
                    "key": "",
                })
            elif not their_inject:
                state = STATE_DRIFT
                issues.append({"level": "mid", "text": "意图是鱼说状态，但鱼关着心境注入", "key": "fish.inject.enabled"})
            elif not yield_emotion:
                state = STATE_DRIFT
                issues.append({
                    "level": "mid",
                    "text": "两边都在说状态，可能互相打脸（一边说你困，一边说想黏你）",
                    "key": "congling.compat.yield_emotion",
                })
        elif authority == "congling":
            if not yield_emotion:
                state = STATE_OK
            else:
                state = STATE_DRIFT
                issues.append({"level": "mid", "text": "意图是从绫说状态，但让位还开着", "key": "congling.compat.yield_emotion"})
        else:
            state = STATE_WARN if (yield_emotion or (their_inject or False)) else STATE_OK
        return {"authority": authority, "state": state, "facts": facts, "issues": issues,
                "yielding": yielding}

    def _item_memory(self, peer: dict, theirs: Any) -> dict[str, Any]:
        authority = self._authority({"key": "memory", "authority_key": "collab.authority_memory"})
        ours_on = _bool(_read(self.cfg, "memory.enabled", True), True)
        probe = getattr(self.plugin, "probe", None)
        actually_yielded = bool(probe.should_yield("memory")) if probe is not None and hasattr(probe, "should_yield") else False
        lm_present = (
            bool(probe.present("astrbot_plugin_livingmemory"))
            if probe is not None and hasattr(probe, "present")
            else False
        )
        recall = _bool(_read(theirs, "proactive.memory_recall", False), False) if peer["present"] else None
        plugins = _read(theirs, "proactive.memory_plugins", None) if peer["present"] else None
        if peer["present"] and plugins is None:
            plugins = []
        bridged = False
        auto_bridged = False
        if isinstance(plugins, list):
            bridged = any("congling" in str(x) for x in plugins)
            # 鱼的心 0.5.4+ 在 memory_plugins 留空且未命中 LivingMemory 时自动发现协议插件
            if (
                not plugins
                and not actually_yielded
                and not lm_present
                and "fish_heart_capabilities" in (peer.get("drivers") or ())
            ):
                auto_bridged = True

        facts = [f"从绫记忆：{'开' if ours_on else '关'}"]
        issues: list[dict[str, str]] = []
        if actually_yielded:
            providers = probe.providers("memory") if probe is not None and hasattr(probe, "providers") else []
            facts.append(f"已让位给：{'、'.join(providers) or '外部记忆插件'}")
        if peer["present"]:
            facts.append(f"鱼开口前召回：{'开' if recall else '关'}")
            if bridged:
                facts.append("召回来源：从绫（白名单）")
            elif auto_bridged:
                facts.append("召回来源：从绫（自动发现）")
            else:
                facts.append("召回来源：未指向从绫")
            if recall and not bridged and not auto_bridged and not actually_yielded:
                issues.append({
                    "level": "mid",
                    "text": "鱼开着召回，但没指向从绫 —— 它读不到这边的记忆",
                    "key": "fish.proactive.memory_plugins",
                })

        state = STATE_OK if ours_on else STATE_WARN
        if issues and any(i["level"] == "high" for i in issues):
            state = STATE_DRIFT
        mem_connected = bool(
            peer["present"]
            and ours_on
            and not actually_yielded
            and recall
            and (bridged or auto_bridged)
        )
        return {
            "authority": authority,
            "state": state,
            "facts": facts,
            "issues": issues,
            "mem_connected": mem_connected,
        }

    def _item_expression(self, peer: dict, theirs: Any) -> dict[str, Any]:
        authority = self._authority({"key": "expression", "authority_key": "collab.authority_expression"})
        accept = _bool(_read(self.cfg, "collab.accept_peer_send", True), True)
        yield_h = _bool(_read(self.cfg, "compat.yield_humanize", True), True)
        facts = [f"接受代发：{'开' if accept else '关'}"]
        issues: list[dict[str, str]] = []

        # 从绫对 private_companion 的让位是不是真的生效，取决于对方有没有在跑
        provider = None
        try:
            provider = getattr(self.plugin, "probe", None)
            if provider is not None:
                providers = provider.providers("humanize") if hasattr(provider, "providers") else []
                provider = "、".join(providers) if providers else None
        except Exception:
            provider = None
        if provider:
            facts.append(f"表达已让给 {provider}")
        else:
            facts.append("表达由从绫自己管")

        if authority == "congling" and peer["present"] and not accept:
            issues.append({
                "level": "mid",
                "text": "鱼的主动消息不会走这边的守卫，句末句号和表情会和回复不一致",
                "key": "congling.collab.accept_peer_send",
            })
        state = STATE_OK if (accept or authority != "congling") else STATE_WARN
        return {"authority": authority, "state": state, "facts": facts, "issues": issues}

    def _item_tools(self, peer: dict, theirs: Any) -> dict[str, Any]:
        authority = self._authority({"key": "tools", "authority_key": "collab.authority_tools"})
        enabled = _bool(_read(self.cfg, "capability.enabled", True), True)
        gate = _bool(_read(self.cfg, "collab.emotion_gate", False), False)
        facts = [f"能力集：{'开' if enabled else '关'}", f"情绪 gate：{'开' if gate else '关'}"]
        issues: list[dict[str, str]] = []
        try:
            registry = getattr(self.plugin, "capabilities", None)
            count = len(getattr(registry, "caps", {}) or {})
            facts.append(f"已注册 {count} 项")
        except Exception:
            pass
        state = STATE_OK if enabled else STATE_WARN
        if gate and not peer["present"]:
            issues.append({
                "level": "low",
                "text": "情绪 gate 开着但鱼不在运行 —— 判定会一律放行",
                "key": "congling.collab.emotion_gate",
            })
        return {"authority": authority, "state": state, "facts": facts, "issues": issues}

    # ------------------------------------------------------------ 数据流
    def _flows(
        self,
        peer: dict,
        emotion: dict,
        yielding: bool,
        *,
        mem_connected: bool = False,
    ) -> list[dict[str, Any]]:
        has_emotion = bool(emotion) and emotion.get("enabled") is not False
        accept = _bool(_read(self.cfg, "collab.accept_peer_send", True), True)
        gate = _bool(_read(self.cfg, "collab.emotion_gate", False), False)
        return [
            {
                "from": "情绪", "to": "状态自述",
                "ok": yielding and has_emotion,
                "note": "通" if (yielding and has_emotion) else ("鱼未运行" if not peer["present"] else "让位未开"),
            },
            {
                "from": "情绪", "to": "工具 gate",
                "ok": gate and has_emotion,
                "note": "通" if (gate and has_emotion) else ("未开启" if not gate else "鱼未运行"),
            },
            {
                "from": "情绪", "to": "表达",
                "ok": bool(peer["present"]) and accept,
                "note": "通（代发通道就绪）" if (peer["present"] and accept) else "断",
            },
            {
                "from": "记忆", "to": "情绪",
                "ok": bool(mem_connected),
                "note": "通（开口前召回）" if mem_connected else "断",
            },
        ]

    # ------------------------------------------------------------ 写入（B 期）
    def _nested(self, path: str, value: Any) -> dict[str, Any]:
        """'proactive.enabled' → {'proactive': {'enabled': value}}"""
        out: dict[str, Any] = {}
        node = out
        parts = path.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        return out

    @staticmethod
    def _type_ok(expected: Any, value: Any) -> bool:
        if isinstance(expected, tuple):
            return any(Reconciler._type_ok(one, value) for one in expected)
        if expected is bool:
            # bool 是 int 的子类，但反过来不行；这里必须严格
            return isinstance(value, bool)
        if expected is int:
            return isinstance(value, int) and not isinstance(value, bool)
        if expected is float:
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected is str:
            return isinstance(value, str)
        if expected is list:
            return isinstance(value, list)
        if expected is dict:
            return isinstance(value, dict)
        return True

    def _peer_conf(self) -> Any:
        return self._peer_cfg()

    def _target_conf(self, target: str) -> Any:
        if target == "congling":
            return getattr(self.plugin, "raw_config", None)
        return self._peer_conf()

    def _deep_set(self, container: Any, path: str, value: Any) -> None:
        """逐段下钻再赋值，缺的中间层补出来。AstrBotConfig 是 dict 子类，可以直接下标。"""
        node = container
        parts = path.split(".")
        for part in parts[:-1]:
            nxt = None
            try:
                nxt = node.get(part, None) if hasattr(node, "get") else getattr(node, part, None)
            except Exception:
                nxt = None
            if not isinstance(nxt, dict):
                nxt = {}
                try:
                    node[part] = nxt
                except Exception:
                    setattr(node, part, nxt)
            node = nxt
        node[parts[-1]] = value

    def _write_one(self, target: str, path: str, value: Any) -> bool:
        """写一个键并落盘。返回是否成功写进配置文件。"""
        conf = self._target_conf(target)
        if conf is None or not hasattr(conf, "__setitem__"):
            return False
        try:
            self._deep_set(conf, path, value)
        except Exception as exc:
            logger.warning(f"[congling] 协作写入失败 {target}.{path}: {exc!r}")
            return False

        saved = False
        save = getattr(conf, "save_config", None)
        if callable(save):
            try:
                save()
                saved = True
            except Exception as exc:
                logger.warning(f"[congling] 协作写入后落盘失败 {target}: {exc!r}")

        # 本插件自己的 Config 是 _merge 出来的副本，必须再灌一次才能立刻生效
        if target == "congling":
            try:
                self.cfg.apply(self._nested(path, value))
            except Exception as exc:
                logger.debug(f"[congling] Config.apply 失败（重启后仍会生效）: {exc!r}")
        # 鱼的 _cfg 是"每次现读 self.cfg"，而 self.cfg 就是 conf 这个对象，
        # 所以改完立刻生效，不需要通知它，也不需要重载。这一点前提 1 里验证过。
        return saved

    def _snapshot_dir(self):
        from ..core import paths

        path = paths.data_dir() / "collab_snapshots"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _dump(self, conf: Any) -> Any:
        try:
            if conf is None:
                return None
            return json.loads(json.dumps(conf, ensure_ascii=False, default=str))
        except Exception:
            try:
                return dict(conf)
            except Exception:
                return None

    def make_snapshot(self, reason: str) -> str:
        """写之前先把两边配置整个存一份。返回快照文件名（空串表示没存成）。"""
        try:
            base = self._snapshot_dir()
            stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
            name = f"{stamp}_{int(time.time() * 1000) % 1000:03d}.json"
            payload = {
                "at": int(time.time()),
                "reason": reason,
                "congling": self._dump(getattr(self.plugin, "raw_config", None)),
                "fish": self._dump(self._peer_conf()),
            }
            (base / name).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            # 只留最近 N 份，别把磁盘攒满
            olds = sorted(base.glob("*.json"))
            for stale in olds[:-SNAPSHOT_KEEP]:
                try:
                    stale.unlink()
                except Exception:
                    pass
            return name
        except Exception as exc:
            logger.warning(f"[congling] 协作快照失败（继续写入）: {exc!r}")
            return ""

    def list_snapshots(self, limit: int = 20) -> list[dict[str, Any]]:
        try:
            base = self._snapshot_dir()
        except Exception:
            return []
        out: list[dict[str, Any]] = []
        for item in sorted(base.glob("*.json"), reverse=True)[:limit]:
            reason = ""
            at = 0
            try:
                meta = json.loads(item.read_text(encoding="utf-8"))
                reason = str(meta.get("reason") or "")
                at = int(meta.get("at") or 0)
            except Exception:
                pass
            time_text = ""
            if at:
                try:
                    time_text = time.strftime("%m-%d %H:%M", time.localtime(at))
                except (ValueError, OSError):
                    time_text = ""
            out.append({"id": item.name, "reason": reason, "at": at, "time_text": time_text})
        return out

    def _authority_key_of(self, key: str) -> str:
        for spec in ITEMS:
            if spec["key"] == key:
                return str(spec["authority_key"])
        return ""

    def apply(self, key: str, value: str, *, snapshot: bool = True) -> dict[str, Any]:
        """把一项归属落到两边的真实配置上。

        顺序：**全量校验 → 快照 → 逐个写 → 记意图**。
        校验在写之前就做完，任何一项不合法就一条都不写，避免"改了一半"。
        """
        plan = WRITE_PLANS.get(key)
        if not plan:
            raise ValueError("这个功能项不支持切换")
        steps = plan.get(value)
        if not steps:
            raise ValueError("这个选项不可用")

        # 1) 全量校验
        for target, path, _ in steps:
            table = SELF_WRITABLE if target == "congling" else PEER_WRITABLE.get(target, {})
            expected = table.get(path)
            if expected is None:
                raise ValueError(f"{target} 不允许写 {path}")
            if target != "congling" and not self._peer_conf():
                raise ValueError("对端没在运行，写不进去")

        # 2) 快照（失败也继续——不能因为备份不了就不让改）
        snap = self.make_snapshot(f"{key}={value}") if snapshot else ""

        # 3) 逐个写
        written: list[dict[str, Any]] = []
        for target, path, new_value in steps:
            table = SELF_WRITABLE if target == "congling" else PEER_WRITABLE.get(target, {})
            if not self._type_ok(table[path], new_value):
                written.append({"target": target, "path": path, "ok": False,
                                "error": "类型不符，已跳过"})
                continue
            ok = self._write_one(target, path, new_value)
            written.append({"target": target, "path": path, "value": new_value, "ok": ok})

        # 4) 记意图（只作展示与自检依据）
        authority_key = self._authority_key_of(key)
        if authority_key:
            try:
                self.cfg.apply(self._nested(authority_key, value))
                raw = getattr(self.plugin, "raw_config", None)
                if isinstance(raw, dict):
                    self._deep_set(raw, authority_key, value)
                    save = getattr(raw, "save_config", None)
                    if callable(save):
                        save()
            except Exception as exc:
                logger.debug(f"[congling] 记录协作意图失败: {exc!r}")

        # 切到鱼管作息或关闭作息时，立即清理本插件内存残留的安静期与待入睡标记，
        # 避免改完开关后仍需等到次日起床才解除收线拦截。
        if key == "sleep" and value in ("fish", "off"):
            night = getattr(self.plugin, "night", None)
            if night is not None:
                try:
                    night.pending_sleep = None
                    st_svc = getattr(night, "state", None)
                    st_obj = getattr(st_svc, "state", None)
                    if st_obj is not None:
                        st_obj.quiet_until = 0
                        st_obj.quiet_word = ""
                except Exception as exc:
                    logger.debug(f"[congling] 清理作息残留安静态失败: {exc!r}")

        return {"key": key, "value": value, "snapshot": snap, "written": written}

    def apply_preset(self, name: str) -> dict[str, Any]:
        """一键方案：按预设逐项切换。

        **只存一份快照**（在开头），因为一次预设会连改六项；
        每项各存一份的话，用户想退回去得连点六次，等于没有回滚。
        """
        preset = PRESETS.get(name)
        if not preset:
            raise ValueError("没有这个方案")
        items = preset.get("items") or {}

        snap = self.make_snapshot(f"preset={name}")
        results: list[dict[str, Any]] = []
        for key, value in items.items():
            try:
                one = self.apply(key, value, snapshot=False)
                results.append({
                    "key": key, "value": value,
                    "ok": all(w.get("ok") for w in one.get("written", [])),
                    "written": one.get("written", []),
                })
            except Exception as exc:
                results.append({"key": key, "value": value, "ok": False, "error": str(exc)})
        return {
            "preset": name,
            "label": preset.get("label", name),
            "snapshot": snap,
            "results": results,
        }

    def restore(self, snapshot_id: str) -> dict[str, Any]:
        """把某份快照里的两边配置写回去。"""
        if not snapshot_id or "/" in snapshot_id or "\\" in snapshot_id or ".." in snapshot_id:
            raise ValueError("快照名不合法")
        base = self._snapshot_dir()
        target = base / snapshot_id
        if not target.is_file():
            raise ValueError("找不到这份快照")
        payload = json.loads(target.read_text(encoding="utf-8"))

        result: dict[str, Any] = {"snapshot": snapshot_id, "restored": []}
        missing = object()
        for side in ("congling", "fish"):
            data = payload.get(side)
            if not isinstance(data, dict):
                continue
            conf = self._target_conf(side)
            if conf is None or not hasattr(conf, "__setitem__"):
                continue
            try:
                if side == "fish":
                    # 对端配置回滚严守 PEER_WRITABLE 白名单：绝不清空或覆写鱼的心其他配置键，
                    # 防止擦掉用户后续修改的非协作项或升级新增项（如 sleep.early_sleep_chance）。
                    table = PEER_WRITABLE.get("fish", {})
                    touched = False
                    for path, expected in table.items():
                        val = _read(data, path, missing)
                        if val is missing:
                            continue
                        if not self._type_ok(expected, val):
                            continue
                        self._deep_set(conf, path, val)
                        touched = True
                    if touched:
                        save = getattr(conf, "save_config", None)
                        if callable(save):
                            save()
                        result["restored"].append(side)
                    continue
                if not hasattr(conf, "update"):
                    continue
                # 本插件自身快照恢复：全量写回并同步到 Config 副本
                for stale in list(conf.keys()):
                    try:
                        del conf[stale]
                    except Exception:
                        pass
                conf.update(data)
                save = getattr(conf, "save_config", None)
                if callable(save):
                    save()
                self.cfg.apply(data)
                result["restored"].append(side)
            except Exception as exc:
                logger.warning(f"[congling] 恢复 {side} 失败: {exc!r}")

        # 快照回滚后若作息归鱼或长夜/收线均关，立即同步清理内存残留安静态与待入睡标记
        try:
            night = getattr(self.plugin, "night", None)
            peer = getattr(self.plugin, "peer", None)
            fish_sleep = bool(peer.fish_owns_sleep()) if peer is not None and hasattr(peer, "fish_owns_sleep") else False
            both_off = not self.cfg.bool("night.enabled", False) and not self.cfg.bool("close.enabled", True)
            if night is not None and (fish_sleep or both_off):
                night.pending_sleep = None
                st_svc = getattr(night, "state", None)
                st_obj = getattr(st_svc, "state", None)
                if st_obj is not None:
                    st_obj.quiet_until = 0
                    st_obj.quiet_word = ""
        except Exception as exc:
            logger.debug(f"[congling] 回滚后清理作息残留安静态失败: {exc!r}")
        return result

    # ------------------------------------------------------------ 外部插件清单
    def peer_report(self) -> list[dict[str, Any]]:
        """扫到的 / 装了但没跑的 / 没装的外部插件，连同兼容方式一起列出来。

        三态区分很重要：用户看到"某插件没生效"时，需要知道是**没装**、
        还是**装了但被禁用**、还是**跑着但没对接上**——这三种的处理动作完全不同。
        """
        present: dict[str, Any] = {}
        yield_map: dict[str, Any] = {}
        guard_map: dict[str, Any] = {}
        try:
            probe = getattr(self.plugin, "probe", None)
            if probe is not None:
                matrix = probe.matrix() or {}
                present = matrix.get("present") or {}
                yield_map = matrix.get("yield") or {}
                guard_map = matrix.get("guard_external") or {}
        except Exception as exc:
            logger.debug(f"[congling] 读取探测矩阵失败: {exc!r}")

        installed: set[str] = set()
        activated: set[str] = set()
        try:
            for meta in self.plugin.context.get_all_stars() or []:
                name = str(getattr(meta, "name", "") or "")
                if not name:
                    continue
                installed.add(name)
                if bool(getattr(meta, "activated", True)):
                    activated.add(name)
        except Exception:
            pass

        rows: list[dict[str, Any]] = []
        for key, meta in PEER_CATALOG.items():
            running = key in present
            has = key in installed
            on = key in activated
            if running:
                status, status_cn = "running", "运行中 · 兼容已生效"
            elif has and not on:
                status, status_cn = "disabled", "已安装 · 当前被禁用"
            elif has and on:
                status, status_cn = "loaded", "已加载 · 未检测到兼容点"
            else:
                status, status_cn = "absent", "未安装"

            # 让位状态必须按**这个插件自己的能力标签**判断。
            # 早先版本直接拿全局 yield_map 塞给每个插件，结果所有 plugin 都显示
            # "让位：情绪状态"——因为鱼的心让位了 emotion，而那是个全局标志。
            tags = list((present.get(key) or []))
            yields: list[str] = []
            tag_cn = {
                "humanize": "拟人主链路", "memory": "记忆",
                "rhythm": "发送节奏", "emotion": "情绪状态",
            }
            for tag in tags:
                if tag in tag_cn and yield_map.get(tag):
                    yields.append(tag_cn[tag])
                elif tag == "guard_newline" and guard_map.get("newline"):
                    yields.append("换行守卫")
                elif tag == "guard_quote" and guard_map.get("quote"):
                    yields.append("引用决策")

            rows.append({
                "key": key,
                "name": meta["name"],
                "level": meta["level"],
                "level_cn": meta["level_cn"],
                "desc": meta["desc"],
                "gives": list(meta.get("gives") or []),
                "takes": list(meta.get("takes") or []),
                "status": status,
                "status_cn": status_cn,
                "tags": tags,
                # 只有真正在跑的对端才会让位；否则"让位"只是潜在能力
                "yielding": yields if running else [],
            })

        # 排前面的是"真的在跑"的，其次装了没跑的，最后没装的
        order = {"running": 0, "loaded": 1, "disabled": 2, "absent": 3}
        rows.sort(key=lambda r: (order.get(r["status"], 9), r["name"]))
        return rows

    def absorbed_report(self) -> list[dict[str, Any]]:
        """已被并进从绫的那几个，现在是什么状态。

        健康状态 = 原插件已停用（说明从绫接管到位了）。
        如果它还开着，两边会同时响应同一条命令，那才是要提醒的事。
        """
        installed: set[str] = set()
        activated: set[str] = set()
        try:
            for meta in self.plugin.context.get_all_stars() or []:
                name = str(getattr(meta, "name", "") or "")
                if not name:
                    continue
                installed.add(name)
                if bool(getattr(meta, "activated", True)):
                    activated.add(name)
        except Exception:
            pass

        rows: list[dict[str, Any]] = []
        for key, meta in ABSORBED_CATALOG.items():
            has = key in installed
            on = key in activated
            if not has:
                state, state_cn = "removed", "已卸载"
            elif on:
                state, state_cn = "conflict", "还开着 · 会和从绫抢命令"
            else:
                state, state_cn = "ok", "已停用 · 功能在从绫"
            rows.append({
                "key": key,
                "title": meta["title"],
                "where": meta["where"],
                "desc": meta["desc"],
                "commands": list(meta.get("commands") or []),
                "state": state,
                "state_cn": state_cn,
            })
        order = {"conflict": 0, "ok": 1, "removed": 2}
        rows.sort(key=lambda r: (order.get(r["state"], 9), r["title"]))
        return rows

    # ------------------------------------------------------------ 汇总
    def snapshot(self) -> dict[str, Any]:
        # 强制重扫，不吃 Peer 那 30 秒缓存。
        # 原因：缓存里存的是**实例引用**，对端插件一重载，缓存就还攥着已 terminate
        # 的旧对象——表面上 present=True，实际新加的方法一个都探测不到。
        # 这个坑真踩过：鱼的心明明加了 emotion_snapshot，页面一直报 drivers=[]。
        # 页面刷新是低频操作，多遍历一次插件列表完全不心疼；gate 那条热路径仍走缓存。
        try:
            peer_obj = getattr(self.plugin, "peer", None)
            if peer_obj is not None and hasattr(peer_obj, "scan"):
                peer_obj.scan(force=True)
        except Exception:
            pass
        peer = self._peer()
        theirs = self._peer_cfg()
        emotion = self._emotion()

        builders = {
            "proactive": self._item_proactive,
            "sleep": self._item_sleep,
            "state_line": self._item_state_line,
            "memory": self._item_memory,
            "expression": self._item_expression,
            "tools": self._item_tools,
        }
        items: list[dict[str, Any]] = []
        issues: list[dict[str, Any]] = []
        yielding = False
        mem_connected = False
        for spec in ITEMS:
            key = spec["key"]
            try:
                result = builders[key](peer, theirs)
            except Exception as exc:
                logger.debug(f"[congling] 协作项 {key} 判定失败: {exc!r}")
                result = {"authority": "", "state": STATE_UNKNOWN,
                          "facts": ["读取失败"], "issues": []}
            if key == "state_line":
                yielding = bool(result.get("yielding"))
            elif key == "memory":
                mem_connected = bool(result.get("mem_connected"))
            row = {
                "key": key,
                "title": spec["title"],
                "desc": spec["desc"],
                "segments": [{"value": v, "label": lbl} for v, lbl in spec["segments"]],
                "disabled": list(spec.get("disabled") or []),
                "authority": result["authority"],
                "state": result["state"],
                "facts": result["facts"],
                "issues": result["issues"],
                "editable": True,           # B 期：可切换（写入受白名单约束）
            }
            items.append(row)
            for issue in result["issues"]:
                issues.append({**issue, "item": key, "title": spec["title"]})

        return {
            "enabled": _bool(_read(self.cfg, "collab.enabled", True), True),
            "peer": peer,
            "emotion": emotion,
            "items": items,
            "flows": self._flows(peer, emotion, yielding, mem_connected=mem_connected),
            "issues": issues,
            "snapshots": self.list_snapshots(5),
            "peers": self.peer_report(),
            "absorbed": self.absorbed_report(),
            "presets": [
                {"key": k, "label": v["label"], "desc": v["desc"],
                 "items": dict(v["items"])}
                for k, v in PRESETS.items()
            ],
            "checked_at": int(time.time()),
            "phase": "editable",
        }
