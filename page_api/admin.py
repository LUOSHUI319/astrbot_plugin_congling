"""群管页后端接口。

管三件事：禁言 / 撤回的状态（只读，动手在聊天里），以及**进群欢迎的按群配置**。

为什么欢迎配置要单独做接口：
原来的插件只有一条全局欢迎语 + 一个群白名单，改一次要动配置文件、还要重启。
搬进从绫之后配置存在 kv 表里，这里给页面开读写口，改完立刻生效、不用重载。
"""

from __future__ import annotations

import time as _time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import request

# 本文件自带 _ok / _err / _body（同 collab.py）：
# page_api/__init__.py 先 import 各 mixin、之后才定义 _ok/_err，反过来 import 会撞循环导入。


async def _body() -> dict[str, Any]:
    try:
        payload = await request.json(default={})
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _ok(data: Any = None) -> dict[str, Any]:
    return {"status": "ok", "ok": True, "data": data, "ts": int(_time.time())}


def _err(message: str) -> dict[str, Any]:
    return {
        "status": "error", "ok": False, "message": message, "error": message,
        "data": {}, "ts": int(_time.time()),
    }


def _truthy(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "是", "开"}
    if value is None:
        return default
    return bool(value)


#: 不吞并、只托管的外部插件。
#: 点歌是第三方的（2604 行），两个统计各自维度不同且都依赖各自的存储，
#: 强行合并只会把「按人」和「按时段」两种口径搅在一起。
EXT_CATALOG: dict[str, dict[str, Any]] = {
    "astrbot_plugin_music": {
        "title": "点歌", "kind": "第三方",
        "desc": "多音源点歌、卡片播放、语音、歌词。Zhalslar 的作品，从绫不接管，只在这里显示状态。",
        "commands": ["/点歌", "/查歌词"],
        "note": "它自己带一套播放器与音源配置，改由从绫内置会丢掉上游更新。",
    },
    "astrbot_plugin_token_stats": {
        "title": "会话用量统计", "kind": "兼容",
        "desc": "按会话统计某个时段消耗的 token、缓存命中率和估算花费。",
        "commands": ["/token"],
        "note": "数据源是 AstrBot 自己的 provider_stats 表，插件只是查询界面。",
    },
    "astrbot_plugin_ask_counter": {
        "title": "用量统计", "kind": "兼容",
        "desc": "按群内每个人统计发言条数与 token，区分缓存命中，按高峰/低谷分账。",
        "commands": ["/用量统计", "/提问清零"],
        "note": "存的是按人的明细，和上面那支按会话的口径不是一回事，所以两个都留着。",
    },
}


class AdminMixin:
    """群管页。"""

    def _extensions(self) -> list[dict[str, Any]]:
        """探测那几个「不吞并、只托管」的插件现在什么状态。

        和 peer_report 的做法一致：装了但被禁用 / 根本不存在，是两种完全不同的情况，
        混成一句「未生效」用户就没法判断下一步该干嘛。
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
        for key, meta in EXT_CATALOG.items():
            if key in activated:
                status, status_cn = "running", "运行中"
            elif key in installed:
                status, status_cn = "disabled", "已安装 · 当前被禁用"
            else:
                status, status_cn = "absent", "未安装"
            rows.append({
                "key": key,
                "title": meta["title"],
                "kind": meta["kind"],
                "desc": meta["desc"],
                "commands": list(meta.get("commands") or []),
                "note": meta.get("note", ""),
                "status": status,
                "status_cn": status_cn,
            })
        order = {"running": 0, "disabled": 1, "absent": 2}
        rows.sort(key=lambda r: (order.get(r["status"], 9), r["title"]))
        return rows

    # ---------------------------------------------------------------- 用量
    # ---------------------------------------------------------------- 自检
    @staticmethod
    def _congling_handlers() -> list[dict[str, Any]]:
        """列出本插件实际注册到 AstrBot 的 handler。

        命令有没有真的挂上，光看代码没用——这个函数是唯一能确认的地方。
        """
        out: list[dict[str, Any]] = []
        try:
            from astrbot.core.star.star_handler import star_handlers_registry
        except Exception:
            return out
        try:
            for handler in star_handlers_registry:
                module = str(getattr(handler, "handler_module_path", "") or "")
                if "astrbot_plugin_congling" not in module:
                    continue
                name = str(getattr(handler, "handler_name", "") or "")
                etype = getattr(handler, "event_type", "")
                commands = getattr(handler, "command_name", "") or ""
                out.append({
                    "handler": name.split(".")[-1],
                    "event": str(getattr(etype, "name", etype) or ""),
                    "command": str(commands),
                })
        except Exception as exc:
            logger.debug(f"[congling] 读 handler 注册表失败: {exc!r}")
        out.sort(key=lambda x: (x["event"], x["handler"]))
        return out

    # ---------------------------------------------------------------- 总览
    async def admin_overview(self) -> dict[str, Any]:
        try:
            admin = getattr(self.plugin, "admin", None)
            if admin is None:
                return _err("群管模块没起来")

            welcome = admin.welcome
            groups = await welcome.known_groups(60)
            overridden = [g for g in groups if g.get("overridden")]
            glob = welcome._global()

            return _ok({
                "ready": True,
                "features": [
                    {
                        "key": "mute", "title": "禁言",
                        "desc": "群里 @ 人发「禁言 60」；不写秒数默认 60，上限 30 天",
                        "commands": ["/禁言", "/解禁"],
                        "tool": "mute_group_member",
                        "native": True,
                    },
                    {
                        "key": "recall", "title": "撤回",
                        "desc": "发「撤回」撤自己最近几条；引用一条再发就是撤那一条",
                        "commands": ["/撤回", "/recall"],
                        "tool": "recall_my_messages",
                        "native": True,
                    },
                    {
                        "key": "welcome", "title": "进群欢迎",
                        "desc": "有人进群自动欢迎，每个群可以有自己的欢迎语",
                        "commands": [],
                        "tool": "",
                        "native": True,
                    },
                    {
                        "key": "balance", "title": "余额",
                        "desc": "查当前会话主模型账户还剩多少钱；/余额 all 看全部提供商",
                        "commands": ["/余额"],
                        "tool": "query_api_balance",
                        "native": True,
                    },
                ],
                "extensions": self._extensions(),
                "welcome": {
                    "default_text": str(glob.get("text") or ""),
                    "enabled": bool(glob.get("enabled", True)),
                    "image": bool(glob.get("image", True)),
                    "groups_total": len(groups),
                    "groups_overridden": len(overridden),
                },
                "groups": groups,
                "handlers": self._congling_handlers(),
            })
        except Exception as exc:
            logger.debug(f"[congling] 群管总览失败: {exc!r}")
            return _err(f"读不出来：{exc}")

    # ---------------------------------------------------------------- 单群
    async def admin_save_welcome(self) -> dict[str, Any]:
        """body: {group_id, text?, image?, enabled?}  只传要改的字段。"""
        try:
            admin = getattr(self.plugin, "admin", None)
            if admin is None:
                return _err("群管模块没起来")
            body = await _body()
            group_id = str(body.get("group_id") or "").strip()
            if not group_id:
                return _err("缺少群号")

            patch: dict[str, Any] = {}
            if "text" in body:
                text = str(body.get("text") or "").strip()
                # 留空 = 回落到全局，不写空串进 kv
                if text:
                    try:
                        text.format(nickname="测试")
                    except (KeyError, IndexError, ValueError) as exc:
                        return _err(f"欢迎语里的占位符有问题：{exc}")
                    patch["text"] = text[:600]
                else:
                    patch["text"] = ""
            if "image" in body:
                patch["image"] = _truthy(body.get("image"), True)
            if "enabled" in body:
                patch["enabled"] = _truthy(body.get("enabled"), True)

            if not patch:
                return _err("没有要保存的字段")

            # 文案清空且两个开关都没传，等于恢复默认
            if patch.get("text") == "" and set(patch) == {"text"}:
                cleared = await admin.welcome.clear_group(group_id)
                return _ok({"cleared": cleared, "group_id": group_id})

            item = await admin.welcome.set_group(group_id, **patch)
            return _ok({"group_id": group_id, "saved": item})
        except ValueError as exc:
            return _err(str(exc))
        except Exception as exc:
            logger.warning(f"[congling] 保存群欢迎失败: {exc!r}")
            return _err(f"没存上：{exc}")

    async def admin_reset_welcome(self) -> dict[str, Any]:
        """body: {group_id}  删掉这个群的覆盖配置，回落到全局。"""
        try:
            admin = getattr(self.plugin, "admin", None)
            if admin is None:
                return _err("群管模块没起来")
            body = await _body()
            group_id = str(body.get("group_id") or "").strip()
            if not group_id:
                return _err("缺少群号")
            cleared = await admin.welcome.clear_group(group_id)
            return _ok({"group_id": group_id, "cleared": cleared})
        except Exception as exc:
            return _err(f"没清掉：{exc}")

    # ---------------------------------------------------------------- 预览
    async def admin_preview_welcome(self) -> dict[str, Any]:
        """body: {group_id?, text?} 返回合并后的最终文案（含 {nickname} 替换后的样子）。"""
        try:
            admin = getattr(self.plugin, "admin", None)
            if admin is None:
                return _err("群管模块没起来")
            body = await _body()
            group_id = str(body.get("group_id") or "").strip()
            override = str(body.get("text") or "").strip()

            if override:
                template = override
                source = "编辑中"
            elif group_id:
                cfg = await admin.welcome.config_of(group_id)
                template = str(cfg.get("text") or "")
                source = "群配置" if cfg.get("overridden") else "全局默认"
            else:
                template = str(admin.welcome._global().get("text") or "")
                source = "全局默认"

            try:
                rendered = template.format(nickname="阿水")
            except Exception:
                rendered = template.replace("@@", "@")
            return _ok({"source": source, "template": template, "rendered": rendered})
        except Exception as exc:
            return _err(f"预览失败：{exc}")
