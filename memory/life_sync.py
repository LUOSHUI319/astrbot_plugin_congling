"""生活记忆同步：把生活插件的手札拉过来，存进从绫自己的 life_note 表。

2026-12-14 望山定的方向：**检索不做在生活里**，手札全量同步进从绫，
检索由从绫的记忆管线负责。

几条硬规矩：
- 生活插件不在 / use_congling 没开 / 人格不同名 → 什么都不做，**也不清本地数据**；
- 30 秒一次，扫到才跑（调它的只读出口 life_memory_export_v1，不写对面一个字节）；
- 独立表 `life_note`，不进 `mem_atom`：手札是整篇叙述，不是"原子事实"，
  也不该被遗忘 / 衰减 / 主体合并那套机制动；
- 撤权（生活里归档了那条）= 本地置 `withdrawn`，保留行、不参与检索；
- 30 秒太密，任何异常都吞掉只记一句，不能把记忆调度器带崩。
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import time
from typing import Any

from astrbot.api import logger

from ..core.exc import exc_brief
from ..core.peer_read11 import diary_link

INTERVAL = 30.0                  # 望山：扫到生活插件在跑就 30 秒一次
PULL_LIMIT = 500
KV_WATERMARK = "life_memory:watermark"   # 已经拉到哪儿（written_at 毫秒）
KV_STATE = "life_memory:state"           # 上一次同步的结果，面板直接读


def _stamp(ms: Any) -> str:
    """毫秒 → 'YYYY-MM-DD HH:MM'（本地时区）。时间要写全，不省成年月或昨天。"""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ms or 0) / 1000))
    except Exception:
        return ""


def note_hash(item: dict[str, Any]) -> str:
    """改没改过看这个：正文 / 未竟 / 重要度 / 标签 / 日期 / 分类，任何一个变了都算改过。"""
    parts = [str(item.get(k, '') or '') for k in
             ('day', 'level', 'text', 'unfinished', 'importance', 'tool', 'topic','topic_name','author','revision','edited_by','occurred_at','life_id')]
    return hashlib.sha1('\x1f'.join(parts).encode('utf-8')).hexdigest()


class LifeMemorySync:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self.store = plugin.store
        self._last_poll = 0.0
        self._running = False

    # ------------------------------------------------------------ 开关
    def enabled(self) -> bool:
        try:
            return self.config.bool('collab.enabled',True) and self.config.bool('collab.life_memory',True)
        except Exception:
            return True

    # ------------------------------------------------------------ 轮询
    async def poll(self) -> None:
        """记忆调度器每 15 秒叫一次，这里自己节流成 30 秒。"""
        now = time.monotonic()
        if now - self._last_poll < INTERVAL:
            return
        self._last_poll = now
        if not self.enabled():
            return
        try:
            await self.sync(rebuild=False)
        except Exception as exc:
            logger.debug(f"[congling] 生活记忆同步失败: {exc_brief(exc)}")

    async def _remember(self, state: dict[str, Any]) -> None:
        try:
            await self.store.kv_set(KV_STATE, state)
        except Exception:
            pass

    # ------------------------------------------------------------ 同步
    async def sync(self, rebuild=True) -> dict[str, Any]:
        """拉一次。返回 {installed, enabled, supported, pulled, added, updated, withdrawn}。"""
        if self._running:
            return {"busy": True}
        self._running = True
        stamp = int(time.time())
        try:
            inst, pid, status = await asyncio.wait_for(diary_link(self.plugin), 1.0)
            if inst is None:
                await self._remember({"installed": False, "at": stamp})
                return {"installed": False}
            if not status.get("enabled") or not self.enabled():
                await self._remember({"installed": True, "enabled": False, "at": stamp})
                return {"installed": True, "enabled": False}
            if not pid or status.get('persona')!=pid:
                raise ValueError('双方人格不一致，保留上次副本')
            fn2=getattr(inst,'life_memory_export_v2',None)
            if callable(fn2):
                return await self._sync_pages(inst,pid,fn2,stamp,rebuild)
            fn = getattr(inst, "life_memory_export_v1", None)
            if not callable(fn):
                await self._remember({"installed": True, "enabled": True,
                                      "supported": False, "at": stamp})
                return {"installed": True, "enabled": True, "supported": False}

            key=KV_WATERMARK+':'+pid
            watermark = int(await self.store.kv_get(key, 0) or 0)
            since = max(0, watermark - 1)      # -1：同一毫秒里写了两条也不漏
            # life_memory_export_v1 是 async 方法：必须 await 它本身。
            # 之前用 asyncio.to_thread 去调，拿回来的是一个没人 await 的协程对象，
            # isinstance(data, dict) 为假 → 当成空数据 → 永远是「同步 0 条」。
            called = fn(pid, since, PULL_LIMIT)
            if inspect.isawaitable(called):
                data = await asyncio.wait_for(called, 5.0)
            else:                     # 兼容以后改成同步实现的可能
                data = called
            if not isinstance(data,dict) or not data.get('now') or not isinstance(data.get('valid_refs'),list) or not isinstance(data.get('items'),list):
                raise ValueError('导出未完成，保留上次副本')
            items = data.get("items") or []
            valid = data.get("valid_refs") or []
            result = await self._apply(pid, items, valid)

            top = max([int(x.get("written_at") or 0) for x in items] or [watermark])
            if top > watermark:
                await self.store.kv_set(key, top)
            out = {"installed": True, "enabled": True, "supported": True,
                   "pulled": len(items), **result, "at": stamp}
            await self._remember(out)
            return out
        except Exception as exc:
            logger.debug(f"[congling] 生活记忆同步异常: {exc_brief(exc)}")
            # 出错时别谎报"装了"：沿用上一次探测到的状态，只把错误记上
            prev = {}
            try:
                prev = await self.store.kv_get(KV_STATE, {}) or {}
            except Exception:
                prev = {}
            await self._remember({**prev, "error": exc_brief(exc), "at": stamp})
            return {"installed": bool(prev.get("installed")), "error": exc_brief(exc)}
        finally:
            self._running = False

    async def _sync_pages(self,inst,pid,fn,stamp,rebuild):
        info=await asyncio.wait_for(fn(pid,0,1),5)
        if not info.get('ok') or not info.get('life_id') or info.get('persona')!=pid:raise ValueError('来源身份不可用')
        life_id=info['life_id'];key=f'{KV_WATERMARK}:v2:{life_id}:{pid}'
        last=await self.store.kv_get(key,{}) or {}
        rebuild=rebuild or last.get('seq',0)>info['seq'] or last.get('generation')!=info.get('generation')
        cursor=0 if rebuild else int(last.get('cursor',0))
        items=[]
        while True:
            page=await asyncio.wait_for(fn(pid,cursor,PULL_LIMIT),5)
            if (page.get('ok') is not True or page.get('v')!=2 or page.get('seq')!=info['seq'] or
                page.get('persona')!=pid or page.get('life_id')!=life_id or not isinstance(page.get('valid_refs'),list) or
                not isinstance(page.get('items'),list) or type(page.get('more'))!=bool or
                set(page['valid_refs'])!=set(info['valid_refs'])):raise ValueError('同步期间来源已变化，下一轮重试')
            if page['items'] and page['cursor']<=cursor:raise ValueError('无效的同步游标')
            items.extend(dict(i,life_id=life_id) for i in page['items'])
            cursor=page['cursor']
            if not page['more']:break
            if not page['items']:raise ValueError('分页未前进')
        other,now_pid,status=await diary_link(self.plugin)
        if other is not inst or pid!=now_pid or status.get('persona')!=pid or not status.get('enabled') or not self.enabled():raise ValueError('协作状态已变化')
        if rebuild and {i['ref'] for i in items}!=set(page['valid_refs']):raise ValueError('完整核对失败')
        result=await self._apply(pid,items,page['valid_refs'],life_id,page.get('archived_refs',[]))
        await self.store.kv_set(key,{'cursor':cursor,'seq':page['seq'],'generation':page.get('generation')})
        out=dict(installed=True,enabled=True,supported=True,pulled=len(items),at=stamp,**result)
        await self._remember(out)
        return out

    # ------------------------------------------------------------ 落库
    async def _apply(self, persona_id: str, items: list[dict[str, Any]],
                     valid: list[str],life_id='',archived=()) -> dict[str, int]:
        """upsert + 对账。整段在一个事务里：要么全成，要么什么都不改。"""
        added = updated = withdrawn = 0
        now = int(time.time())
        valid_set = {str(x) for x in (valid or [])}

        def run(conn):
            nonlocal added, updated, withdrawn
            if life_id and archived:
                conn.executemany("UPDATE life_note SET life_id=? WHERE persona_id=? AND ref=? AND life_id='' AND status='active'",
                                 [(life_id,persona_id,ref) for ref in archived])
            for item in items:
                if not isinstance(item, dict):
                    continue
                ref = str(item.get("ref") or "").strip()
                if not ref:
                    continue
                digest = note_hash(item)
                row = conn.execute(
                    "SELECT id, text_hash, status FROM life_note WHERE persona_id=? AND ref=?",
                    (persona_id, ref)).fetchone()
                values = (
                    str(item.get("record_id") or ref), int(item.get("revision") or 0),
                    str(item.get("day") or ""), str(item.get("level") or "note"),
                    str(item.get("text") or ""), str(item.get("unfinished") or ""),
                    int(item.get("written_at") or 0),
                    item.get("importance") if isinstance(item.get("importance"), int) else None,
                    str(item.get("tool") or ""), str(item.get("topic") or ""),
                    str(item.get("topic_name") or ""), digest, now,
                )
                if row is None:
                    conn.execute(
                        "INSERT INTO life_note(persona_id, ref, record_id, revision, day_key, level,"
                        " text, unfinished, written_at, importance, tool, topic, topic_name,"
                        " text_hash, synced_at, status)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active')",
                        (persona_id, ref) + values)
                    added += 1
                elif str(row[1] or "") != digest or str(row[2] or "") != "active":
                    conn.execute(
                        "UPDATE life_note SET record_id=?, revision=?, day_key=?, level=?, text=?,"
                        " unfinished=?, written_at=?, importance=?, tool=?, topic=?, topic_name=?,"
                        " text_hash=?, synced_at=?, status='active' WHERE id=?",
                        values + (row[0],))
                    updated += 1
                if life_id:
                    conn.execute('UPDATE life_note SET author=?,edited_by=?,occurred_at=?,life_id=? WHERE persona_id=? AND ref=?',
                        (item.get('author',''),item.get('edited_by',''),item.get('occurred_at',0),life_id,persona_id,ref))
            # 对账：本地还 active、但对方已经不再给（生活里归档了）→ withdrawn
            live = [str(x[0]) for x in conn.execute(
                "SELECT ref FROM life_note WHERE persona_id=? AND status='active' AND life_id=?", (persona_id,life_id))]
            for ref in live:
                if ref not in valid_set:
                    conn.execute("UPDATE life_note SET status='withdrawn', synced_at=?"
                                 " WHERE persona_id=? AND ref=?", (now, persona_id, ref))
                    withdrawn += 1
        await self.store.transaction(run)
        return {"added": added, "updated": updated, "withdrawn": withdrawn}

    # ------------------------------------------------------------ 注入
    async def prompt_block(self, query: str, persona_id=None) -> str:
        """按当前这句话，从生活记忆里挑几条挂进提示词（第一人称 + 完整时间）。

        2026-12-14 望山定的口径：这些是**我自己写的**，不是这次对话里说的；
        时间要写全（YYYY-MM-DD HH:MM）。
        没有单独一路 RRF：生活手札是整篇叙述，跟记忆原子混排会互相挤掉
        top_k，所以自己成一个独立段落，条数由 memory.life_note_top_k 管。
        """
        try:
            top_k = int(self.config.int("memory.life_note_top_k", 3))
            weight = float(self.config.float("memory.life_note_weight", 0.6))
        except Exception:
            top_k, weight = 3, 0.6
        if top_k <= 0 or weight <= 0:
            return ""
        q = str(query or "").strip()
        if not q:
            return ""
        try:
            from .retrieve import tokenize
            terms = [t for t in set(tokenize(q)) if len(str(t)) >= 2]
        except Exception:
            terms = [t for t in set(q.split()) if len(t) >= 2]
        if not terms:
            return ""

        pid = persona_id if persona_id is not None else await self._pid()
        if not pid:return ''
        sql = ("SELECT id, day_key, text, unfinished, written_at, importance, tool, topic_name,author,occurred_at"
               " FROM life_note WHERE status='active'")
        args: list[Any] = []
        if pid:
            sql += " AND persona_id=?"
            args.append(pid)
        sql += " ORDER BY written_at DESC LIMIT 2000"
        try:
            rows = await self.store.fetch_all(sql, args)
        except Exception:
            return ""
        scored = []
        for row in rows:
            hay = " ".join(str(row.get(k) or "") for k in
                           ("text", "unfinished", "topic_name", "tool", "day_key"))
            hits = sum(1 for t in terms if t in hay)
            if hits <= 0:
                continue
            scored.append((hits + weight*int(row.get('importance') or 0)/5, int(row.get("written_at") or 0), row))
        if not scored:
            return ""
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        picked = [row for _s, _t, row in scored[:top_k]]
        picked.sort(key=lambda r: int(r.get("written_at") or 0))

        lines = ["【生活手札 · 不是当前对话】"]
        for row in picked:
            text = " ".join(str(row.get("text") or "").split())
            if len(text) > 120:
                text = text[:120] + "……"
            author={'bot':'我的随记','admin':'管理员补充'}.get(row.get('author'),'历史记录')
            lines.append(f"- {_stamp(row.get('occurred_at') or row.get('written_at'))}　{author}：{text}")
        lines.append('（请区分已发生的事、计划和他人补充。）')
        return "\n".join(lines)

    # ------------------------------------------------------------ 读（面板用）
    async def _pid(self) -> str:
        """当前该按哪个人格筛。拿不到就返回空串（不筛，别把列表清空）。"""
        try:
            row=await asyncio.wait_for(self.plugin.context.persona_manager.get_default_persona_v3(),1.0)
            return row.get('name') or ''
        except Exception:
            return ""

    async def list_items(self, q: str = "", limit: int = 60, before: int = 0) -> dict[str, Any]:
        """生活记忆列表 / 搜索。走 LIKE，不走向量那条路（那条留给第三批的召回）。"""
        size = max(1, min(int(limit or 60), 200))
        pid = await self._pid()
        sql = ("SELECT id, ref, day_key, level, text, unfinished, written_at, importance,"
               " tool, topic, topic_name, status FROM life_note WHERE status='active'")
        args: list[Any] = []
        if pid:
            sql += " AND persona_id=?"
            args.append(pid)
        needle = str(q or "").strip()
        if needle:
            sql += " AND (text LIKE ? OR unfinished LIKE ? OR topic_name LIKE ? OR tool LIKE ? OR day_key LIKE ?)"
            args += [f"%{needle}%"] * 5
        if int(before or 0) > 0:
            sql += " AND id<?"
            args.append(int(before))
        sql += " ORDER BY written_at DESC, id DESC LIMIT ?"
        args.append(size)
        try:
            rows = await self.store.fetch_all(sql, args)
        except Exception:
            rows = []
        return {"items": rows, "limit": size}

    async def get_item(self, note_id: int) -> dict[str, Any] | None:
        try:
            return await self.store.fetch_one(
                "SELECT id, ref, record_id, day_key, level, text, unfinished, written_at,"
                " importance, tool, topic, topic_name, status, synced_at"
                " FROM life_note WHERE id=?", (int(note_id),))
        except Exception:
            return None

    # ------------------------------------------------------------ 状态
    async def state(self) -> dict[str, Any]:
        """面板用：装没装、开关、同步了多少条、上次什么时候。"""
        out: dict[str, Any] = {
            "installed": False, "version": "", "enabled": self.enabled(),
            "use_congling": None, "persona_match": False,
            "active": 0, "withdrawn": 0, "last_sync": 0, "error": "",
        }
        try:
            inst, pid, status = await asyncio.wait_for(diary_link(self.plugin), 1.0)
            if inst is not None:
                out["installed"] = True
                out["use_congling"] = status.get("enabled") is True
                out["persona_match"] = bool(pid and status.get('persona')==pid)
                if out['persona_match'] and out['use_congling'] and hasattr(inst,'life_overview_v2'):
                    out['overview']=await asyncio.wait_for(inst.life_overview_v2(pid),.5)
        except Exception:
            pass
        try:
            scan = self.plugin.peer.scan() or {}
            out["version"] = str((scan.get("life") or {}).get("version") or "")
        except Exception:
            pass
        try:
            row = await self.store.fetch_one(
                "SELECT COALESCE(SUM(status='active'),0) AS a,"
                " COALESCE(SUM(status='withdrawn'),0) AS w,"
                " COALESCE(MAX(synced_at),0) AS t FROM life_note")
            if row:
                out["active"] = int(row.get("a") or 0)
                out["withdrawn"] = int(row.get("w") or 0)
                out["last_row_sync"] = int(row.get("t") or 0)
        except Exception:
            pass
        try:
            meta = await self.store.kv_get(KV_STATE, {}) or {}
            out["last_sync"] = int(meta.get("at") or 0)
            out["error"] = str(meta.get("error") or "")
        except Exception:
            pass
        return out
