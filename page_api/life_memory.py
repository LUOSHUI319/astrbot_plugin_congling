"""生活记忆（从生活插件同步过来的手札）的页面接口。

2026-12-14：望山定了检索归从绫、生活只负责写。所以这里只干这几件事：
- `GET  /life-memory/state`  同步状态（装没装生活插件、同步了多少条、上次同步/错误）
- `POST /life-memory/sync`   立刻拉一次（不等 30 秒那班车）
- `POST /life-memory/inject` 生活记忆要不要参与对话召回（写 memory.life_note_inject）
- `GET  /life-memory/list`   列表 / 关键词搜
- `GET  /life-memory/item`   单条全文

跟别的 mixin 一样自带 _ok / _err，不从 . 导入，免得撞循环导入。
"""

from __future__ import annotations

import time as _time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import request


def _ok(data: Any = None) -> dict[str, Any]:
    return {"status": "ok", "ok": True, "data": data, "ts": int(_time.time())}


def _err(message: str) -> dict[str, Any]:
    return {"status": "error", "ok": False, "message": message,
            "error": message, "data": {}, "ts": int(_time.time())}


async def _params() -> dict[str, Any]:
    """GET 参数可能在 query，也可能被前端塞进 body，两边都收。

    AstrBot 的 query 是 PluginMultiDict，不是 dict 子类，isinstance 判不过，只认 .items()。
    """
    data: dict[str, Any] = {}
    try:
        raw = getattr(request, "query", None)
        if callable(raw):
            raw = raw()
        if raw is not None:
            items = getattr(raw, "items", None)
            if callable(items):
                for key, value in items():
                    data[str(key)] = value
    except Exception:
        pass
    try:
        payload = await request.json(default={})
        if isinstance(payload, dict):
            data.update(payload)
    except Exception:
        pass
    return data


class LifeMemoryMixin:
    """生活记忆：状态 / 同步 / 召回开关 / 列表 / 单条。"""

    def _life_sync(self) -> Any:
        memory = getattr(self.plugin, "memory", None)
        return getattr(memory, "life", None)

    async def life_memory_state(self) -> dict[str, Any]:
        try:
            sync = self._life_sync()
            if sync is None:
                return _err("生活记忆同步模块还没起来（插件大概还没重载）")
            data = await sync.state()
            try:
                data["inject"] = bool(self.cfg.bool("memory.life_note_inject", False))
            except Exception:
                data["inject"] = False
            return _ok(data)
        except Exception as exc:
            return _err(f"生活记忆状态没取到：{exc}")

    async def life_memory_sync(self) -> dict[str, Any]:
        try:
            sync = self._life_sync()
            if sync is None:
                return _err("生活记忆同步模块还没起来（插件大概还没重载）")
            result = await sync.sync()
            state = await sync.state()
            return _ok({"result": result, "state": state})
        except Exception as exc:
            return _err(f"同步失败：{exc}")

    async def life_memory_inject(self) -> dict[str, Any]:
        """生活记忆要不要参与对话召回。只写本插件自己的 memory.life_note_inject。"""
        try:
            payload = await _params()
            if "enabled" not in payload:
                return _err("缺少 enabled")
            enabled = bool(payload.get("enabled"))
            raw = getattr(self.plugin, "raw_config", None)
            if isinstance(raw, dict):
                group = raw.get("memory")
                if not isinstance(group, dict):
                    group = {}
                    raw["memory"] = group
                group["life_note_inject"] = enabled
                save = getattr(raw, "save_config", None)
                if callable(save):
                    try:
                        save()
                    except Exception as exc:
                        logger.warning(f"[congling] 写配置失败: {exc!r}")
            self.cfg.apply({"memory": {"life_note_inject": enabled}})
            return _ok({"inject": enabled})
        except Exception as exc:
            return _err(f"没改成：{exc}")

    async def life_memory_list(self) -> dict[str, Any]:
        try:
            sync = self._life_sync()
            if sync is None:
                return _err("生活记忆同步模块还没起来（插件大概还没重载）")
            params = await _params()
            try:
                limit = int(params.get("limit") or 60)
            except (TypeError, ValueError):
                limit = 60
            try:
                before = int(params.get("before") or 0)
            except (TypeError, ValueError):
                before = 0
            return _ok(await sync.list_items(str(params.get("q") or ""), limit, before))
        except Exception as exc:
            return _err(f"列表没取到：{exc}")

    async def life_memory_item(self) -> dict[str, Any]:
        try:
            sync = self._life_sync()
            if sync is None:
                return _err("生活记忆同步模块还没起来（插件大概还没重载）")
            params = await _params()
            try:
                note_id = int(params.get("id") or 0)
            except (TypeError, ValueError):
                note_id = 0
            if not note_id:
                return _err("缺少 id")
            row = await sync.get_item(note_id)
            if not row:
                return _err("没有这一条")
            return _ok(row)
        except Exception as exc:
            return _err(f"这条没取到：{exc}")
