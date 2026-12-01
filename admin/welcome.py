"""群管理：新人进群欢迎（支持每个群单独配置）。

原先是独立插件 `astrbot_plugin_group_welcome`（275 行），只有一条全局欢迎语 +
一个群白名单。搬进来之后加了一件它原来做不到的事：**每个群可以有自己的欢迎语**。

优先级：群配置 > 全局配置 > 内置默认。

存储：
- 全局默认放在插件配置里（`admin.welcome_*`），改起来走设置页；
- 按群覆盖放在 kv 表（`admin.welcome.groups`），结构是
  {群号: {"text": str, "image": bool, "enabled": bool}}。
  只存被改过的群，"没配过"和"配成和默认一样"是两回事，这样删配置才能干净回落。
"""

from __future__ import annotations

import os
import time
from typing import Any

from astrbot.api import logger

PLUGIN_LABEL = "congling"
KV_GROUPS = "admin.welcome.groups"

DEFAULT_TEXT = (
    "欢迎 {nickname} 进群\n"
    "有不懂的直接问我，@ 一下就行，别不好意思\n"
    "群文件、群公告里也有教程，翻一眼能省不少事"
)

CARD_LINES = [
    "有不懂的，直接 @ 我 问",
    "新手教程和常见问题在群文件、群公告里",
    "问题越具体，我答得越快",
]

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]

INCREASE_SUBTYPES = {"approve", "invite"}


class WelcomeService:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self._recent: dict[tuple[str, str], float] = {}
        self._groups_cache: dict[str, Any] | None = None

    # ---------------------------------------------------------------- 路径
    def _dir(self):
        from ..core import paths

        path = paths.data_dir() / "welcome"
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ---------------------------------------------------------------- 配置
    def _global(self) -> dict[str, Any]:
        cfg = getattr(self.plugin, "cfg", None)
        getter = getattr(cfg, "str", None)
        booler = getattr(cfg, "bool", None)
        text = ""
        enabled = True
        image = True
        try:
            if callable(getter):
                text = str(getter("admin.welcome_text", "") or "").strip()
            if callable(booler):
                enabled = booler("admin.welcome_enabled", True)
                image = booler("admin.welcome_image", True)
        except Exception:
            pass
        return {"text": text or DEFAULT_TEXT, "image": image, "enabled": enabled}

    async def _all_groups(self) -> dict[str, Any]:
        if self._groups_cache is not None:
            return self._groups_cache
        store = getattr(self.plugin, "store", None)
        data: dict[str, Any] = {}
        if store is not None:
            try:
                raw = await store.kv_get(KV_GROUPS, {})
                if isinstance(raw, dict):
                    data = {str(k): v for k, v in raw.items() if isinstance(v, dict)}
            except Exception as exc:
                logger.debug(f"[congling] 读取欢迎配置失败: {exc!r}")
        self._groups_cache = data
        return data

    def invalidate(self) -> None:
        """外部改了配置就丢缓存。"""
        self._groups_cache = None

    async def config_of(self, group_id: str) -> dict[str, Any]:
        """这个群最终生效的配置（已合并全局）。"""
        base = self._global()
        groups = await self._all_groups()
        own = groups.get(str(group_id)) or {}
        merged = dict(base)
        for key in ("text", "image", "enabled"):
            if key in own and own[key] not in (None, ""):
                merged[key] = own[key]
        merged["overridden"] = bool(own)
        return merged

    async def set_group(self, group_id: str, **kwargs: Any) -> dict[str, Any]:
        """只记传进来的字段，其余保持原样。"""
        gid = str(group_id or "").strip()
        if not gid.isdigit():
            raise ValueError("群号得是纯数字")
        groups = dict(await self._all_groups())
        item = dict(groups.get(gid) or {})
        for key in ("text", "image", "enabled"):
            if key in kwargs and kwargs[key] is not None:
                item[key] = kwargs[key]
        if not item:
            raise ValueError("没有任何要保存的字段")
        groups[gid] = item
        await self._save(groups)
        return item

    async def clear_group(self, group_id: str) -> bool:
        """删掉这个群的覆盖配置，回落到全局。"""
        gid = str(group_id or "").strip()
        groups = dict(await self._all_groups())
        if gid not in groups:
            return False
        groups.pop(gid, None)
        await self._save(groups)
        return True

    async def _save(self, groups: dict[str, Any]) -> None:
        store = getattr(self.plugin, "store", None)
        if store is None:
            raise RuntimeError("数据库未就绪")
        await store.kv_set(KV_GROUPS, groups)
        self._groups_cache = groups

    async def known_groups(self, limit: int = 40) -> list[dict[str, Any]]:
        """列出现有的群：从归档消息里取最近活跃的，附上它自己的欢迎配置。"""
        store = getattr(self.plugin, "store", None)
        rows: list[dict[str, Any]] = []
        if store is not None:
            try:
                rows = await store.fetch_all(
                    "SELECT session_id, COUNT(*) AS n, MAX(ts) AS last "
                    "FROM msg_archive WHERE session_kind='group' "
                    "GROUP BY session_id ORDER BY last DESC LIMIT ?",
                    (max(1, min(200, limit)),),
                ) or []
            except Exception as exc:
                logger.debug(f"[congling] 取群列表失败: {exc!r}")
                rows = []
        groups = await self._all_groups()
        out: list[dict[str, Any]] = []
        for row in rows:
            gid = str(row.get("session_id") or "")
            if not gid:
                continue
            cfg = await self.config_of(gid)
            out.append({
                "group_id": gid,
                "messages": int(row.get("n") or 0),
                "last_at": int(row.get("last") or 0),
                "overridden": bool(groups.get(gid)),
                "enabled": bool(cfg.get("enabled", True)),
                "image": bool(cfg.get("image", True)),
                "text": str(cfg.get("text") or ""),
                "is_default_text": str(cfg.get("text") or "") == str(self._global()["text"]),
            })
        return out

    # ---------------------------------------------------------------- 卡片
    def _render_card(self, nickname: str, lines: list[str] | None = None) -> str | None:
        try:
            from PIL import Image as PILImage, ImageDraw, ImageFont

            def font(size: int):
                for path in FONT_CANDIDATES:
                    if os.path.exists(path):
                        try:
                            return ImageFont.truetype(path, size)
                        except Exception:
                            continue
                return ImageFont.load_default()

            body_lines = list(lines or CARD_LINES)[:4]
            W = 900
            H = 306 + 56 * max(1, len(body_lines)) + 70
            img = PILImage.new("RGB", (W, H), (22, 26, 36))
            d = ImageDraw.Draw(img)
            for y in range(H):
                k = y / max(1, H)
                d.line([(0, y), (W, y)],
                       fill=(int(22 + 18 * k), int(26 + 40 * k), int(36 + 70 * k)))
            accent = (108, 210, 160)
            d.rectangle([0, 0, W, 6], fill=accent)

            d.text((64, 66), "欢迎入群", font=font(46), fill=accent)
            d.text((64, 142), nickname, font=font(62), fill=(240, 244, 252))
            d.text((64, 228), "在这里有问题，先问我就行", font=font(29), fill=(190, 200, 216))

            y = 300
            for line in body_lines:
                d.ellipse([68, y + 10, 82, y + 24], fill=accent)
                d.text((100, y), line, font=font(27), fill=(226, 232, 244))
                y += 56

            d.text((64, H - 58), "群文件里也有教程，翻一眼省事",
                   font=font(22), fill=(140, 150, 168))

            path = self._dir() / f"welcome_{int(time.time() * 1000)}.png"
            img.save(str(path))
            self._cleanup()
            return str(path)
        except Exception as exc:
            logger.warning(f"[congling] 欢迎卡出图失败，退回纯文字: {exc!r}")
            return None

    def _cleanup(self, keep: int = 20) -> None:
        try:
            base = self._dir()
            files = sorted(
                (p for p in base.glob("welcome_*.png")),
                key=lambda p: p.stat().st_mtime,
            )
            for old in files[:-keep]:
                old.unlink(missing_ok=True)
        except Exception:
            pass

    # ---------------------------------------------------------------- 触发
    @staticmethod
    def _raw(event: Any) -> Any:
        obj = getattr(event, "message_obj", None)
        raw = getattr(obj, "raw_message", None)
        if raw is None:
            raw = getattr(event, "raw_message", None)
        return raw

    def _seen(self, key: tuple[str, str]) -> bool:
        """同一个（群, 人）两分钟内只欢迎一次——重复事件很常见。"""
        now = time.time()
        for saved, ts in list(self._recent.items()):
            if now - ts > 120:
                self._recent.pop(saved, None)
        if key in self._recent:
            return True
        self._recent[key] = now
        return False

    async def _nickname(self, event: Any, group_id: str, user_id: str) -> str:
        bot = getattr(event, "bot", None)
        call = getattr(bot, "call_action", None)
        if callable(call):
            try:
                info = await call(
                    "get_group_member_info",
                    group_id=int(group_id), user_id=int(user_id), no_cache=True,
                )
                if isinstance(info, dict):
                    name = str(info.get("card") or info.get("nickname") or "").strip()
                    if name:
                        return name
            except Exception as exc:
                logger.debug(f"[congling] 取群昵称失败: {exc!r}")
        return "新朋友"

    async def handle_increase(self, event: Any) -> bool:
        """判断是不是「有人进群」事件；是就发欢迎，返回是否处理过。"""
        raw = self._raw(event)
        getter = getattr(raw, "get", None)
        if not callable(getter):
            return False

        try:
            if str(getter("post_type") or "").lower() != "notice":
                return False
            if str(getter("notice_type") or "").lower() != "group_increase":
                return False
            sub_type = str(getter("sub_type") or "").lower()
            group_id = str(getter("group_id") or "")
            user_id = str(getter("user_id") or "")
        except Exception:
            return False

        if sub_type and sub_type not in INCREASE_SUBTYPES:
            return False
        if not group_id:
            try:
                group_id = str(event.get_group_id() or "")
            except Exception:
                group_id = ""
        if not group_id or not user_id:
            return False

        try:
            self_id = str(event.get_self_id() or "")
        except Exception:
            self_id = ""
        if self_id and user_id == self_id:
            return False

        cfg = await self.config_of(group_id)
        if not cfg.get("enabled", True):
            return False
        if self._seen((group_id, user_id)):
            return False

        nickname = await self._nickname(event, group_id, user_id)
        template = str(cfg.get("text") or DEFAULT_TEXT)
        try:
            text = template.format(nickname=nickname)
        except Exception:
            text = DEFAULT_TEXT.replace("@@", "@").format(nickname=nickname)

        parts: list[Any] = []
        if cfg.get("image", True):
            card = self._render_card(nickname)
            if card:
                try:
                    from astrbot.api.message_components import Image

                    parts.append(Image(file=card))
                except Exception:
                    pass
        try:
            from astrbot.api.message_components import Plain

            parts.append(Plain(text))
        except Exception:
            return False

        try:
            from astrbot.api.event import MessageChain

            await self.plugin.context.send_message(
                event.unified_msg_origin, MessageChain(parts)
            )
            logger.info(f"[congling] 已欢迎 {user_id} 进入群 {group_id}")
            return True
        except Exception as exc:
            logger.warning(f"[congling] 发送欢迎消息失败: {exc!r}")
            return False
