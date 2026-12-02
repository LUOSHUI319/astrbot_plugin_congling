"""自动回评自己说说下面的评论。

挂在从绫插件内部，不是外部脚本。触发路只有每 5 分钟轻量快查
（``tick_fast``，由 ``_autoreply_loop`` 叫）和手动命令
（``/绫 空间 回评`` 调 ``tick``），都走同一个完整检查：

- 快查每 5 分钟读一次说说列表 + 每条的评论详情，把评论 id 跟上次
  见过的比（记在 ``qzone:autoreply:seen``），有没见过的 id 才走完整
  ``tick`` 去回；没新 id 就不调模型。不能只看列表里的评论数：列表
  接口的 ``cmtnum`` 只算顶层评论，嵌套追评不涨这个数，2026-12-02 晚
  就因此漏了安回在机器人回复下面的“这样嘛”（列表数一直是 1，
  详情里其实有 3 条）。
- 每小时定时器（``_qq_daily_tick``）里的回评已在 2026-12-02 晚删掉，
  只留每天说说和换头像；回评不再有每小时兜底。

复用插件现成的东西：

- 登录态 / 读说说 / 读评论 / 发回复：``QzoneBridge``（``own_feed`` /
  ``detail_of`` / ``reply_comment_item``）
- 模型：跟 ``QzoneDaily.compose`` 一样的取法，先 ``memory.llm_provider_id``，
  再退到 AstrBot 当前在用的 provider
- 已回记录：``reply_comment_item`` 发完会把 ``comment_id`` 记进
  ``qzone:replied_comments``，这里读同一份，不会重复回

规矩（都是 Chen 定好的）：

- 总闸是空间主动行为 ``intent``，关掉就全停；写权限也要开着
- 每条新评论都回一句：一个人连评两条回两句，同一条下面接着评也接着回
- 只回 3 天内的新评论，不翻旧账；自己发的评论不回
- 模型调不通就马上重试，**一轮最多 5 次**；5 次都失败这条这次就不回，
  也不记成已回，下次快查（5 分钟后）还会再试；绝不拿固定句顶上
- 每天最多回 5 条（可配）；一条出错只跳过那一条，不影响其他条和插件本身
- 试运行（``qzone_autoreply_dry_run``，默认开）只在日志里写会回哪条、回什么，
  不真发、不记已回，确认没问题后再关掉它
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from astrbot.api import logger

from ..core import clock
from ..core.exc import exc_brief

MAX_ATTEMPTS = 5
RECENT_DAYS = 3
DEFAULT_DAILY_MAX = 5

PROMPT = """你是{name}。有人在你的 QQ 空间说说下面留了言，回他一句。

说说：{post}
{who}说：{comment}

要求：
1. 只回一句，不超过 40 个字
2. 第一人称，口语，像随手回一句，别写成文案、别励志、别总结
3. 不要 emoji，不要话题标签，不要括号注释
4. 只输出回复正文，不要任何前缀说明"""


class QzoneAutoReply:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self.store = plugin.store
        # 手动命令和 5 分钟快查可能撞上同一轮，用一把锁串行，
        # 第二轮读到的已回记录就是第一轮写完的，不会重复回同一条。
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ 配置
    def enabled(self) -> bool:
        try:
            return bool(self.config.bool("qq_extra.qzone_autoreply_own", False))
        except Exception:
            return False

    def dry_run(self) -> bool:
        try:
            return bool(self.config.bool("qq_extra.qzone_autoreply_dry_run", True))
        except Exception:
            return True

    def daily_max(self) -> int:
        try:
            return max(1, min(20, int(self.config.int("qq_extra.qzone_autoreply_max", DEFAULT_DAILY_MAX))))
        except (TypeError, ValueError):
            return DEFAULT_DAILY_MAX

    # ------------------------------------------------------------ 触发
    async def tick(self) -> dict[str, Any]:
        """完整查一次：查自己说说下的新评论，该回的回一句。"""
        async with self._lock:
            return await self._tick_impl()

    async def tick_fast(self) -> dict[str, Any]:
        """5 分钟快查：读说说列表 + 每条的评论详情，比对评论 id。

        不能只看列表里的评论数：列表接口（``need_comment=0``）的
        ``cmtnum`` 只算顶层评论，嵌套追评（回在某条评论下面）不涨这个数
        ——2026-12-02 晚就漏了这样一条，安 18:41 回在机器人回复下面的
        “这样嘛”，列表数一直是 1，详情里其实已经有 3 条。
        所以快查直接读详情拿评论 id，跟上次见过的比（记在
        ``qzone:autoreply:seen``），有没见过的 id 才走完整 tick。
        没新 id 就不调模型、不花 token；每轮固定 1 个列表 + 最多 5 个
        详情请求，比原来多几次小请求，模型花费不变。
        第一次快查没有上次的记录做对照时，所有 id 都算新的，让完整 tick
        用已回记录去过滤，真有新评论才回，不会把旧评论翻出来重回。
        完整检查里没回上的 id（模型 5 次都失败或发送失败，存在
        ``failed`` 里）不记进已见过，下次快查还会再看到、再试一次；
        试运行（dry）不真发，``failed`` 为空，照常全记，免得同一条
        每 5 分钟在日志里重复出现。
        """
        async with self._lock:
            if not self.enabled():
                return {"ok": False, "reason": "自动回评关着"}
            if str(self.plugin.qzone_behavior()) != "intent":
                return {"ok": False, "reason": "空间主动行为没开 intent"}
            bridge = self._bridge()
            if bridge is None or not getattr(bridge, "available", lambda: False)():
                return {"ok": False, "reason": "空间不可用"}
            if not bridge.write_allowed():
                return {"ok": False, "reason": "空间写权限关着呢，先打开才能回评"}
            day = clock.fmt("%Y-%m-%d")
            if await self._today_used(day) >= self.daily_max():
                return {"ok": False, "reason": "今天回评配额已满"}

            result = await bridge.own_feed(limit=5)
            if not result.get("ok"):
                logger.info(f"[congling] 自动回评快查：读说说失败：{result.get('text')}")
                return {"ok": False, "reason": str(result.get("text") or "自己的说说没读出来")}
            items = list(result.get("items") or [])
            # 每条说说当前详情里的评论 id。详情没读出来的那条不算：
            # 既不把它当成有变化，也不更新它上次的记录，下轮再试。
            current: dict[str, list[str]] = {}
            detail_failed: set[str] = set()
            for item in items:
                fid = str(item.get("fid") or "")
                if not fid:
                    continue
                detail = await self._detail(bridge, item)
                if detail is None:
                    logger.info(f"[congling] 自动回评快查：说说 {fid} 详情没读出来，这轮先跳过它")
                    detail_failed.add(fid)
                    continue
                ids: list[str] = []
                for comment in detail.get("comments") or []:
                    cid = str(comment.get("comment_id") or "")
                    if cid and cid not in ids:
                        ids.append(cid)
                current[fid] = ids
            seen = await self._last_seen()
            if not seen:
                # 第一次跑（或 seen 被清空）：没有基准可比，先把当前状态记下来，
                # 不翻旧账 —— 否则开关一打开，她就会把 3 天内的历史评论挨个回一遍。
                await self._save_seen(current, {}, keep_fids=detail_failed)
                logger.info("[congling] 自动回评快查：首次运行，已记下现有评论作为基准，不回历史评论")
                return {"ok": True, "replied": 0, "checked": 0, "fast": True, "cold_start": True}
            new_count = sum(
                1 for fid, ids in current.items() for cid in ids if cid not in seen.get(fid, [])
            )
            if new_count == 0:
                await self._save_seen(current, seen, keep_fids=detail_failed)
                return {"ok": True, "replied": 0, "checked": 0, "fast": True, "changed": 0}
            logger.info(f"[congling] 自动回评快查：发现 {new_count} 条没见过的评论，走完整检查")
            outcome = await self._tick_impl()
            outcome["fast"] = True
            outcome["changed"] = new_count
            if outcome.get("ok"):
                # 完整检查跑完了才更新已见过；它 ok=False 时不更新，
                # 下次快查还会看到这些新 id，相当于自动重试。
                # 没回上的 id（outcome["failed"]）也不记，下次再试；
                # 试运行时 failed 为空，照常全记。
                failed = set(str(x) for x in (outcome.get("failed") or []))
                if failed:
                    logger.info(
                        "[congling] 自动回评快查：这次有新评论没回上，"
                        "那几条先不记成已见过，5 分钟后会再试一次"
                    )
                await self._save_seen(
                    current, seen, keep_fids=detail_failed, exclude=failed
                )
            return outcome

    async def _last_seen(self) -> dict[str, list[str]]:
        try:
            raw = await self.store.kv_get("qzone:autoreply:seen", {}) or {}
            if not isinstance(raw, dict):
                return {}
            out: dict[str, list[str]] = {}
            for fid, ids in raw.items():
                if not isinstance(ids, list):
                    continue
                kept = [str(x) for x in ids if str(x)]
                if kept:
                    out[str(fid)] = kept[:20]
            return out
        except Exception:
            return {}

    async def _save_seen(
        self,
        current: dict[str, list[str]],
        old: dict[str, list[str]],
        keep_fids: set[str] = frozenset(),
        exclude: set[str] = frozenset(),
    ) -> None:
        """保存各条说说见过的评论 id。

        ``current`` 是这轮读到的；``old`` 是上轮存的。``keep_fids`` 是
        这轮详情没读出来的说说，它们的旧记录要留着，下轮继续用它比对；
        其余掉出最近 5 条的旧记录顺手清掉。``exclude`` 是这轮没回上的
        评论 id，绝不记进去，下轮还要再试。
        """
        try:
            merged: dict[str, list[str]] = {}
            for fid, ids in current.items():
                kept = [cid for cid in ids if cid and cid not in exclude]
                for cid in old.get(fid, []):
                    if cid and cid not in kept and cid not in exclude:
                        kept.append(cid)
                merged[fid] = kept[:20]
            for fid in keep_fids:
                if fid not in merged and old.get(fid):
                    merged[fid] = [
                        cid for cid in old[fid] if cid and cid not in exclude
                    ][:20]
            await self.store.kv_set("qzone:autoreply:seen", merged)
        except Exception:
            pass

    async def _tick_impl(self) -> dict[str, Any]:
        """完整检查的本体（tick 加锁后调它，tick_fast 变了也调它）。"""
        if not self.enabled():
            return {"ok": False, "reason": "自动回评关着"}
        if str(self.plugin.qzone_behavior()) != "intent":
            return {"ok": False, "reason": "空间主动行为没开 intent"}
        bridge = self._bridge()
        if bridge is None or not getattr(bridge, "available", lambda: False)():
            return {"ok": False, "reason": "空间不可用"}
        if not bridge.write_allowed():
            return {"ok": False, "reason": "空间写权限关着呢，先打开才能回评"}

        dry = self.dry_run()
        day = clock.fmt("%Y-%m-%d")
        used = await self._today_used(day)
        cap = self.daily_max()
        if used >= cap:
            return {"ok": False, "reason": "今天回评配额已满"}

        try:
            auth = await bridge.auth()
        except Exception as exc:
            return {"ok": False, "reason": f"还没拿到空间登录态：{exc_brief(exc)}"}
        me = int(getattr(auth, "uin", 0) or 0)

        result = await bridge.own_feed(limit=5)
        if not result.get("ok"):
            logger.info(f"[congling] 自动回评：读说说失败：{result.get('text')}")
            return {"ok": False, "reason": str(result.get("text") or "自己的说说没读出来")}
        items = list(result.get("items") or [])
        logger.info(
            f"[congling] 自动回评：读到说说 {len(items)} 条（me={me}）："
            + "；".join(
                f"fid={it.get('fid')} uin={it.get('uin')} {str(it.get('created_text') or '')} "
                f"「{str(it.get('content') or '')[:20]}」评论数={it.get('comment_count')}"
                for it in items
            )
        )
        if not items:
            logger.info("[congling] 自动回评：最近没有说说")
            return {"ok": True, "replied": 0, "checked": 0}

        seen = set(await self._replied_ids())
        # 连续失败 3 次就放弃的评论 id：模型挂着的时候不能每 5 分钟烧一轮 token。
        giveup = set(await self._giveup())
        replied = 0
        checked = 0
        # 试运行不真发、不占配额，所以单独限一下本轮生成数，避免它变成无限额度生成器。
        dry_count = 0
        # 这一轮查到但没回上的评论 id（模型 5 次都失败，或发送失败）。
        # tick_fast 靠它判断哪些 id 不能记成“已见过”，下次快查还要再试。
        failed: list[str] = []
        for item in items:
            if used >= cap:
                break
            if dry and dry_count >= cap:
                break
            detail = await self._detail(bridge, item)
            if detail is None:
                logger.info(f"[congling] 自动回评：说说 {item.get('fid')} 详情没读出来")
                continue
            logger.info(
                f"[congling] 自动回评：说说 {item.get('fid')} 详情读到评论 "
                f"{len(detail.get('comments') or [])} 条"
            )
            for comment in detail.get("comments") or []:
                if used >= cap:
                    break
                if dry and dry_count >= cap:
                    break
                cid = str(comment.get("comment_id") or "")
                if not cid or cid in seen or cid in giveup:
                    continue
                cuin = int(comment.get("uin") or 0)
                if cuin == 0 or (me and cuin == me):
                    continue
                created = int(comment.get("created_at") or 0)
                if created and time.time() - created > RECENT_DAYS * 86400:
                    continue
                content = str(comment.get("content") or "").strip()
                if not content:
                    continue
                checked += 1
                text = await self._compose(item, comment)
                if not text:
                    logger.warning(
                        f"[congling] 自动回评：模型 5 次都没调通，"
                        f"这条先不回（{comment.get('nickname') or cuin} 的评论）"
                    )
                    failed.append(cid)
                    if await self._bump_retry(cid):
                        logger.warning(f"[congling] 自动回评：这条评论已连续失败 3 次，先放弃它")
                    continue
                who = str(comment.get("nickname") or cuin)
                if dry:
                    dry_count += 1
                    logger.info(
                        f"[congling] 自动回评试运行：{who} 在「{(str(item.get('content') or '')[:20])}」"
                        f"下评了「{content[:40]}」，会回「{text}」（没真发）"
                    )
                    continue
                outcome = await bridge.reply_comment_item(item, comment, text)
                if not outcome.get("ok"):
                    logger.warning(f"[congling] 自动回评没发出去：{outcome.get('text')}")
                    failed.append(cid)
                    if await self._bump_retry(cid):
                        logger.warning(f"[congling] 自动回评：这条评论已连续失败 3 次，先放弃它")
                    continue
                seen.add(cid)
                replied += 1
                used += 1
                try:
                    await self.store.kv_set(f"qzone:autoreply:{day}", used)
                except Exception:
                    pass
                logger.info(f"[congling] 自动回评已发：回了 {who}「{text[:30]}」")

        logger.info(
            f"[congling] 自动回评：查完，新评论 {checked} 条，回了 {replied} 条，试运行={dry}"
        )
        return {"ok": True, "replied": replied, "checked": checked, "dry": dry, "failed": failed}

    async def _detail(self, bridge: Any, item: dict[str, Any]) -> dict[str, Any] | None:
        try:
            detail = await bridge.detail_of(item)
        except Exception as exc:
            logger.warning(f"[congling] 自动回评读详情失败: {exc_brief(exc)}")
            return None
        if not detail.get("ok"):
            return None
        return detail

    async def _today_used(self, day: str) -> int:
        try:
            return int(await self.store.kv_get(f"qzone:autoreply:{day}", 0) or 0)
        except Exception:
            return 0

    async def _replied_ids(self) -> list[str]:
        try:
            seen = await self.store.kv_get("qzone:replied_comments", []) or []
            return [str(x) for x in seen if str(x)]
        except Exception:
            return []

    # ------------------------------------------------------------ 失败退避
    async def _giveup(self) -> list[str]:
        """已经连续失败 3 次、本轮周期不再尝试的评论 id。"""
        try:
            raw = await self.store.kv_get("qzone:autoreply:giveup", []) or []
            return [str(x) for x in raw if str(x)]
        except Exception:
            return []

    async def _bump_retry(self, cid: str) -> bool:
        """给某条评论记一次失败。累计到 3 次就加入放弃名单，返回 True。

        没有这一步的话，模型或空间接口挂着的时候，同一条评论会每 5 分钟
        重试 5 次模型调用，一直烧到有人发现。
        """
        try:
            raw = await self.store.kv_get("qzone:autoreply:retry", {}) or {}
            if not isinstance(raw, dict):
                raw = {}
            n = int(raw.get(cid, 0) or 0) + 1
            raw[cid] = n
            if len(raw) > 200:
                raw = dict(list(raw.items())[-200:])
            await self.store.kv_set("qzone:autoreply:retry", raw)
            if n >= 3:
                giveup = await self._giveup()
                if cid not in giveup:
                    giveup.append(cid)
                await self.store.kv_set("qzone:autoreply:giveup", giveup[-200:])
                return True
        except Exception:
            pass
        return False

    # ------------------------------------------------------------ 生成
    async def _compose(self, item: dict[str, Any], comment: dict[str, Any]) -> str:
        """调模型生成一句回评。调不通重试，最多 5 次；5 次都失败返回空串。"""
        provider = self._provider()
        if provider is None:
            logger.warning("[congling] 自动回评：没找到可用的模型")
            return ""
        prompt = PROMPT.format(
            name=await self._name(),
            post=str(item.get("content") or "")[:200],
            who=str(comment.get("nickname") or comment.get("uin") or "某人"),
            comment=str(comment.get("content") or "")[:200],
        )
        last_exc: Exception | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                resp = await provider.text_chat(prompt=prompt, contexts=[])
                text = str(getattr(resp, "completion_text", "") or "").strip()
                text = text.strip("“”\"'").strip()
                text = text.replace("```", "").strip()
                if text:
                    cleaned = self._clean(text[:200])
                    if cleaned:
                        return cleaned
                    logger.warning(f"[congling] 自动回评：模型第 {attempt} 次的回复过完守卫空了")
            except Exception as exc:
                last_exc = exc
                logger.warning(f"[congling] 自动回评：模型第 {attempt} 次没调通: {exc_brief(exc)}")
            if attempt < MAX_ATTEMPTS:
                await asyncio.sleep(2)
        if last_exc is not None:
            logger.warning(f"[congling] 自动回评：模型 5 次都没调通: {exc_brief(last_exc)}")
        return ""

    def _clean(self, text: str) -> str:
        """过一遍她自己的说话风格守卫：去 emoji、去句末句号、禁用语。

        回评挂在她的说说下面，口气跟她平时回话不一致会一眼看穿。
        守卫拿不到（插件未初始化完）就原样返回，不因此丢掉这条回复。
        """
        body = str(text or "").strip()
        guard = getattr(self.plugin, "guard", None)
        if guard is not None:
            try:
                body = str(guard.clean(body) or "").strip()
            except Exception:
                pass
        return body


    def _provider(self) -> Any:
        # 跟 QzoneDaily.compose 一样的取法：先配好的那个，再退到当前在用的。
        provider_id = self.config.str("memory.llm_provider_id", "")
        try:
            if provider_id:
                provider = self.plugin.context.get_provider_by_id(provider_id)
                if provider is not None:
                    return provider
            return self.plugin.context.get_using_provider()
        except Exception:
            return None

    async def _name(self) -> str:
        try:
            book = getattr(self.plugin, "persona", None)
            if book is not None and hasattr(book, "display_name"):
                name = await book.display_name()
                if name:
                    return str(name)
        except Exception:
            pass
        return str(self.config.str("persona.name", "") or "AstrBot 当前人格")

    # ------------------------------------------------------------ 工具
    def _bridge(self) -> Any:
        qqext = getattr(self.plugin, "qqext", None)
        return getattr(qqext, "qzone", None) if qqext is not None else None
