"""用户识别库。

记忆里写着「小张说…」，可小张是谁？换个群名片、改个昵称，人还是那个人。
这张表就是拿来回答「这句话说的是谁」的。

判定优先级：真实发言者 ID > 已确认用户的唯一精确别名。
只有真实发言者才可以新建用户，无法确认的文本提及保持未识别。
"""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from astrbot.api import logger
from ..core import clock
from ..core.exc import exc_brief

MAX_ALIASES = 12


def self_names(text: str) -> list[str]:
    """只接受本人独立的称呼声明，不把职业、问句、引用或假设当别名。"""
    out = []
    for sentence in re.split(r"[。！!\n]", str(text or "")):
        sentence = sentence.strip()
        if not sentence or any(x in sentence for x in ("?", "？", "如果", "假如", "要是", "不是")):
            continue
        match = re.match(r"^(?:(?:大家|你们|你)\s*)?(可以叫我|我叫|叫我|我是)\s*[「『“\"]?([\w\u4e00-\u9fff·-]{1,20})[」』”\"]?(?:[，,、;；\s]|$)", sentence)
        if not match:
            continue
        name = match[2].strip()
        if name in GENERIC_NAMES or any(x in name for x in ("的", "了", "吗", "呢", "一个", "一名")):
            continue
        if match[1] == "我是" and (name in NON_NAMES or name.endswith(("老师", "医生", "工程师", "程序员"))):
            continue
        if name not in out:
            out.append(name)
    return out

GENERIC_NAMES = {"我", "用户", "机器人", "bot", "__self__", "他", "她"}
NON_NAMES = {"学生", "老师", "医生", "程序员", "管理员", "群主", "男生", "女生", "中国人",
             "新人", "好人", "坏人", "真的", "假的", "认真的", "累", "困", "开心", "不开心"}


def confirmed_subject_sql(alias: str = "s") -> str:
    return (
        f"{alias}.source='qq' AND {alias}.user_id NOT IN ('bot','__self__','') "
        f"AND {alias}.user_id NOT LIKE 'bot:%' "
        f"AND NOT EXISTS(SELECT 1 FROM msg_archive g WHERE g.session_kind='group' AND g.session_id={alias}.user_id) "
        f"AND NOT EXISTS(SELECT 1 FROM mem_atom g WHERE g.persona_id={alias}.persona_id "
        f"AND g.session_kind='group' AND g.session_id={alias}.user_id)"
    )


class SubjectBook:
    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self.config = plugin.cfg
        self.store = plugin.store

    # ------------------------------------------------------------ 识别
    async def observe_names(self, sender_id: str, sender_name: str, text: str) -> None:
        if not str(sender_id or "").strip():
            return
        names = self_names(text)
        if not names:
            return
        key = await self.identify(sender_id=sender_id, sender_name=sender_name)
        if key:
            for name in names:
                await self.add_alias(key, name)

    async def identify(
        self,
        *,
        sender_id: str = "",
        sender_name: str = "",
        subject_text: str = "",
    ) -> str:
        """返回这条记忆该挂的主体 key（通常是 QQ 号）。"""
        sid = str(sender_id or "").strip()
        name = str(sender_name or "").strip()
        text = str(subject_text or "").strip()

        if sid in {"bot", "__self__"} or sid.startswith("bot:"):
            return ""

        if sid:
            if not await self.ensure(sid, name or text or sid, source="qq"):
                return ""
            if name:
                await self.add_alias(sid, name)
            return sid

        for candidate in (text, name):
            if not candidate:
                continue
            hit = await self.find_by_name(candidate)
            if hit:
                key = str(hit.get("user_id") or "")
                if key:
                    return key

        # 自然语言提及不是一个真实发言者，不能据此新建用户。
        return ""

    async def ensure(
        self,
        user_id: str,
        display_name: str = "",
        *,
        source: str = "inferred",
        confidence: float = 0.9,
    ) -> dict[str, Any]:
        key = str(user_id or "").strip()
        if not key or key in {"bot", "__self__"} or key.startswith("bot:"):
            return {}
        if not (key.isascii() and key.isdigit()) and confidence < 0.8:
            return {}
        group = await self.store.fetch_one(
            "SELECT 1 FROM msg_archive WHERE session_kind='group' AND session_id=? "
            "UNION ALL SELECT 1 FROM mem_atom WHERE persona_id=? AND session_kind='group' AND session_id=? LIMIT 1",
            (key, self.config.persona_id, key),
        )
        if group:
            return {}
        persona = self.config.persona_id
        now = int(time.time())
        row = await self.store.fetch_one(
            "SELECT * FROM mem_subject WHERE persona_id=? AND user_id=?", (persona, key)
        )
        if row:
            if source == "qq":
                await self.store.execute(
                    "UPDATE mem_subject SET source='qq', confidence=? WHERE persona_id=? AND user_id=?",
                    (confidence, persona, key),
                )
            if display_name and display_name != row.get("display_name"):
                try:
                    await self.store.execute(
                        "UPDATE mem_subject SET display_name=?, last_seen_at=?, msg_count=msg_count+1 "
                        "WHERE persona_id=? AND user_id=?",
                        (display_name[:40], now, persona, key),
                    )
                except Exception:
                    pass
            else:
                try:
                    await self.store.execute(
                        "UPDATE mem_subject SET last_seen_at=?, msg_count=msg_count+1 "
                        "WHERE persona_id=? AND user_id=?",
                        (now, persona, key),
                    )
                except Exception:
                    pass
            return row

        try:
            await self.store.execute(
                "INSERT INTO mem_subject(persona_id, user_id, display_name, aliases, confidence, "
                "source, first_seen_at, last_seen_at, msg_count) VALUES(?,?,?,?,?,?,?,?,0) "
                "ON CONFLICT(persona_id, user_id) DO NOTHING",
                (
                    persona,
                    key,
                    (display_name or key)[:40],
                    json.dumps([display_name] if display_name else [], ensure_ascii=False),
                    float(confidence),
                    source,
                    now,
                    now,
                ),
            )
        except Exception as exc:
            logger.warning(f"[congling] 建主体失败: {exc_brief(exc)}")
        return await self.store.fetch_one(
            "SELECT * FROM mem_subject WHERE persona_id=? AND user_id=?", (persona, key)
        ) or {}

    async def add_alias(self, user_id: str, alias: str) -> None:
        key = str(user_id or "").strip()
        name = str(alias or "").strip()[:40]
        if not key or not name:
            return
        persona = self.config.persona_id
        def update(conn):
            row = conn.execute("SELECT aliases FROM mem_subject WHERE persona_id=? AND user_id=?",
                               (persona, key)).fetchone()
            if not row:
                return
            aliases = self._loads(row["aliases"], [])
            if not isinstance(aliases, list):
                aliases = []
            if name in aliases:
                return
            aliases = (aliases + [name])[-MAX_ALIASES:]
            conn.execute("UPDATE mem_subject SET aliases=? WHERE persona_id=? AND user_id=?",
                         (json.dumps(aliases, ensure_ascii=False), persona, key))
        # 多会话同时补昵称/自称时，不让读-改-写丢掉另一个别名。
        await self.store.transaction(update)

    async def find_by_name(self, name: str) -> dict[str, Any] | None:
        text = str(name or "").strip()
        if not text:
            return None
        rows = await self.store.fetch_all(
            "SELECT s.* FROM mem_subject s WHERE s.persona_id=? AND " + confirmed_subject_sql(), (self.config.persona_id,)
        )
        matches: list[dict[str, Any]] = []
        for row in rows:
            try:
                aliases = json.loads(row.get("aliases") or "[]")
            except (ValueError, TypeError):
                aliases = []
            if text in [str(row.get("display_name") or "")] + [str(x) for x in aliases]:
                matches.append(row)
        return matches[0] if len(matches) == 1 else None

    async def query_aliases(self, query: str, persona_id: str) -> dict[str, list[str]]:
        """查询里的唯一精确别名仅用作索引，不替换任何历史正文。"""
        rows = await self.store.fetch_all(
            "SELECT s.* FROM mem_subject s WHERE s.persona_id=? AND " + confirmed_subject_sql(), (persona_id,))
        owners: dict[str, set[str]] = {}
        for row in rows:
            aliases = self._loads(row.get("aliases"), [])
            names = [str(row.get("display_name") or "")] + (aliases if isinstance(aliases, list) else [])
            for name in names:
                name = str(name).strip()
                if len(name) < 2 or name not in query:
                    continue
                if name.isascii() and not re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", query):
                    continue
                owners.setdefault(name, set()).add(str(row["user_id"]))
        matches: dict[str, list[str]] = {}
        for name, ids in owners.items():
            if len(ids) == 1:
                matches.setdefault(next(iter(ids)), []).append(name)
        return matches

    async def aliases_of(self, user_id: str) -> list[str]:
        row = await self.store.fetch_one("SELECT aliases FROM mem_subject WHERE persona_id=? AND user_id=?",
                                         (self.config.persona_id, user_id))
        aliases = self._loads((row or {}).get("aliases"), [])
        return [str(a) for a in aliases] if isinstance(aliases, list) else []

    # ------------------------------------------------------------ 关联
    async def link_atom(self, atom_id: int, subject_key: str, role: str = "subject") -> None:
        if not atom_id or not subject_key:
            return
        try:
            await self.store.execute(
                "INSERT INTO mem_atom_tag(atom_id, subject_key, role, created_at) VALUES(?,?,?,?) "
                "ON CONFLICT(atom_id, subject_key) DO NOTHING",
                (int(atom_id), str(subject_key), role, int(time.time())),
            )
        except Exception as exc:
            logger.warning(f"[congling] 记忆打标签失败: {exc_brief(exc)}")

    async def atoms_of(
        self,
        subject_key: str,
        *,
        status: str | None = "active",
        limit: int = 200,
        cursor: int | None = None,
        level: int | None = None,
        kind: str = "",
        session: str = "",
        include_unread: bool = False,
        order: str = "recall",
    ) -> list[dict[str, Any]]:
        """取某个主体名下的记忆。

        status:
          "active" / "archived" / "forgotten" -> 只取该状态
          None 或 ""                           -> 不过滤，全部状态

        以前是把 status 直接绑进 `status=?`，传空串就变成 `status=''`，
        一条也查不到 —— 「不过滤」和「查空」在结果上长得一样，很容易误判。

        1.4.0 新增（全部有默认值，老调用不受影响）：
          cursor          按 id 倒序游标。大表用 offset 会越翻越慢，所以用 id。
                          传 None（默认）表示不分页，走注入用的 recall 排序；
                          传 0 表示从面板第一页开始翻，此时一律按 id 排。
          level / kind    记忆等级、类型筛选，面板上要按这两样分。
          session         只看某个会话（群号或私聊 key）。
          include_unread  默认 False，保持长夜补读语义：没补读的不给正文。
          order           "recall" = 按「该被想起来」排序（注入用，默认，行为同 1.3.x）
                          "time"   = 按时间倒序（面板浏览用，recall 那个排序看着乱）

        注意这里**天然跨会话**：SQL 里没有 session 过滤，
        所以一个人在所有群、私聊里的话都能一次取到。这是特性不是漏洞——
        但只给展示用，注入路径另有跨会话档位和脱敏，别混。
        """
        where = ["persona_id=?"]
        args: list[Any] = [self.config.persona_id]
        if not include_unread:
            where.append("(unread IS NULL OR unread=0)")
        # status 支持四写法：
        #   "active"（默认）/ "archived" / "forgotten"  → 只取这一个状态
        #   "with_archived"                             → active + archived
        #   "all" 或 "" 或 None                         → 不过滤，连遗忘的也算
        #   "active,archived"                           → 逗号分隔，取这几档
        if status:
            st = str(status).strip()
            low = st.lower()
            if low in ("all", "*", ""):
                pass
            elif low == "with_archived":
                where.append("status IN ('active','archived')")
            elif "," in st:
                parts = [p.strip() for p in st.split(",") if p.strip()]
                if parts:
                    where.append("status IN (" + ",".join("?" * len(parts)) + ")")
                    args.extend(parts)
            else:
                where.append("status=?")
                args.append(st)
        where.append(
            "(subject_id=? OR id IN (SELECT atom_id FROM mem_atom_tag WHERE subject_key=?))"
        )
        args.extend([str(subject_key), str(subject_key)])
        # cursor 传 None（默认）= 不分页，保持注入用的 recall 语义；
        # 传 0 = 面板翻第一页。这两种必须分开：都当 0 处理的话，第一页按分数排、
        # 第二页按 id 截断，两个排序键对不上，中间那些记录谁也取不到。
        paging = cursor is not None
        if paging:
            # 游标记的是 id，所以翻页路径一律按 id 排：
            # 排序键和游标键不是同一个东西，就会静默跳过
            # 「id 大于游标、但分数排在后面」的记录——看起来翻完了，实际少一半。
            order = "time"
            cur = int(cursor or 0)
            if cur > 0:
                where.append("id<?")
                args.append(cur)
        if level is not None:
            where.append("mem_level=?")
            args.append(int(level))
        if kind:
            where.append("kind=?")
            args.append(str(kind))
        if session:
            where.append("session_id=?")
            args.append(str(session))
        # 翻页路径已经强制 order="time"，这里不用再改一次；
        # 保留这道判断是为了兼容直接传 order="time" 的老调用。
        if str(order or "").lower() == "recent_weighted":
            # 画像专用：在「该被想起来」的基础上再给新记忆加权。
            # 注入路径不用这个——那里要的是稳定排序，不能让同一条记忆
            # 因为过了几个小时就换位置。
            # 7 天为半衰尺度：一周内的最多 x1.5，一个月前的基本回到 x1.0。
            order_by = (
                "(COALESCE(decay,1.0) * (1.0 + COALESCE(mem_level,3) * 0.2)"
                " * (1.0 + 0.5 * EXP(-MAX(0, strftime('%s','now') - COALESCE(created_at,0))"
                " / 604800.0))) DESC, id DESC"
            )
        elif str(order or "").lower() == "time":
            # 分页游标是 id，排序就必须也按 id，否则「按时间排 + 按 id 截断」
            # 会在翻页时漏掉记录：某条的 created_at 比上一页最后一条新、
            # 但 id 比它小，就永远不会被取到。
            # id 是自增的，跟写入时间基本同步，按它排页面读起来一样是新的在上。
            order_by = "id DESC"
        else:
            order_by = "(COALESCE(decay,1.0) * (1.0 + COALESCE(mem_level,3) * 0.2)) DESC, id DESC"
        args.append(max(1, min(5000, limit)))
        rows = await self.store.fetch_all(
            "SELECT * FROM mem_atom WHERE " + " AND ".join(where) +
            f" ORDER BY {order_by} LIMIT ?",
            tuple(args),
        )
        return rows

    async def sessions_of(
        self, subject_key: str, status: str = "active", limit: int = 2000
    ) -> list[dict[str, Any]]:
        """这个人分布在哪些会话里，各自多少条。给「按会话」视图用。

        一次 GROUP BY 出全部，比前端逐条数强。

        status 的口径必须跟 atoms_of 一致——那边只给 active，这边却数上归档和遗忘，
        顶上就会写「2097 条」而实际只翻出 1026 条，看着像丢数据。
        未补读的也要一起排除：atoms_of 默认 include_unread=False，正文都不给，
        统计里却算一条，同样对不上号。
        """
        cond, cargs = self._status_cond(status)
        cond += " AND (unread IS NULL OR unread=0)"
        try:
            rows = await self.store.fetch_all(
                "SELECT COALESCE(session_id,'') AS session_id, "
                "       COALESCE(session_kind,'') AS session_kind, "
                "       COALESCE(session_label,'') AS session_label, "
                "       COUNT(*) AS c, MAX(created_at) AS last_at "
                "FROM mem_atom WHERE persona_id=? " + cond +
                " AND (subject_id=? OR id IN "
                "  (SELECT atom_id FROM mem_atom_tag WHERE subject_key=?)) "
                "GROUP BY session_id, session_kind, session_label "
                "ORDER BY last_at DESC LIMIT ?",
                (self.config.persona_id, *cargs, str(subject_key), str(subject_key),
                 max(1, min(500, limit))),
            )
        except Exception as exc:
            logger.debug(f"[congling] 统计会话分布失败: {exc!r}")
            return []
        return rows

    @staticmethod
    def _status_cond(status: str) -> tuple[str, tuple[Any, ...]]:
        """把 status 说法翻成 SQL 片段。跟 atoms_of 里那段保持同一套口径。"""
        st = str(status or "").strip()
        low = st.lower()
        if low in ("all", "*", ""):
            return "", ()
        if low == "with_archived":
            return "AND status IN ('active','archived')", ()
        if "," in st:
            parts = [p.strip() for p in st.split(",") if p.strip()]
            if parts:
                return "AND status IN (" + ",".join("?" * len(parts)) + ")", tuple(parts)
            return "", ()
        return "AND status=?", (st,)

    # ------------------------------------------------------------ 列表
    async def list(self, keyword: str = "", limit: int = 100) -> list[dict[str, Any]]:
        persona = self.config.persona_id
        if keyword:
            rows = await self.store.fetch_all(
                "SELECT s.* FROM mem_subject s WHERE s.persona_id=? AND " + confirmed_subject_sql() + " AND (display_name LIKE ? OR user_id LIKE ? OR aliases LIKE ?) "
                "ORDER BY last_seen_at DESC LIMIT ?",
                (persona, f"%{keyword}%", f"%{keyword}%", f"%{keyword}%", max(1, min(300, limit))),
            )
        else:
            rows = await self.store.fetch_all(
                "SELECT s.* FROM mem_subject s WHERE s.persona_id=? AND " + confirmed_subject_sql() + " ORDER BY last_seen_at DESC LIMIT ?",
                (persona, max(1, min(300, limit))),
            )
        out: list[dict[str, Any]] = []
        for row in rows:
            key = str(row.get("user_id") or "")
            count = 0
            try:
                count = int(
                    await self.store.scalar(
                        "SELECT COUNT(*) FROM mem_atom WHERE persona_id=? AND subject_id=? AND status='active' "
                        "AND (unread IS NULL OR unread=0)",
                        (persona, key),
                        0,
                    )
                    or 0
                )
            except Exception:
                count = 0
            item = dict(row)
            item["aliases"] = self._loads(row.get("aliases"), [])
            item["atom_count"] = count
            item["last_text"] = clock.fmt(
                "%Y-%m-%d %H:%M", int(row.get("last_seen_at") or 0)
            )
            out.append(item)
        return out

    # ---------------------------------------------------------------- 修复日志
    async def _ensure_repair_table(self) -> None:
        """合并/修复的前后像。逆转要靠它，不建就只能整库备份回滚。"""
        await self.store.execute(
            "CREATE TABLE IF NOT EXISTS mem_repair_log ("
            " run_id TEXT PRIMARY KEY, kind TEXT, at INTEGER, reversed INTEGER DEFAULT 0, detail TEXT)"
        )

    async def _log_repair(self, run_id: str, kind: str, detail: dict[str, Any]) -> None:
        await self._ensure_repair_table()
        await self.store.execute(
            "INSERT OR REPLACE INTO mem_repair_log (run_id, kind, at, reversed, detail) VALUES (?,?,?,?,?)",
            (run_id, kind, int(time.time()), 0, json.dumps(detail, ensure_ascii=False)),
        )

    async def rollback_merge(self, run_id: str) -> dict[str, Any]:
        """把一次合并整体逆转。之后只要有过新的写入就拒绝，避免把别人的数据带回去。"""
        await self._ensure_repair_table()
        row = await self.store.fetch_one(
            "SELECT kind, at, reversed, detail FROM mem_repair_log WHERE run_id=?", (run_id,)
        )
        if not row:
            return {"ok": False, "error": "找不到这条修复记录"}
        if int(row.get("reversed") or 0):
            return {"ok": True, "already": True, "message": "这条已经逆转过"}
        detail = self._loads(row.get("detail"), {})
        pairs = detail.get("pairs") or []
        if not pairs:
            return {"ok": False, "error": "记录里没有可逆的数据"}

        # 冲突检查：合并之后有没有新记忆落到目标主体上
        since = int(row.get("at") or 0)
        for pair in pairs:
            dst = str(pair.get("to") or "")
            if not dst:
                continue
            hit = await self.store.fetch_one(
                "SELECT COUNT(*) AS c FROM mem_atom WHERE subject_id=? AND created_at>?", (dst, since)
            )
            if int((hit or {}).get("c") or 0) > 0:
                return {
                    "ok": False,
                    "error": f"合并之后「{dst}」上又有新记忆写入，逆转会把它们一起带错，已拒绝",
                }

        persona_id = self.config.persona_id
        await self.store.begin()
        try:
            for pair in pairs:
                src = str(pair.get("from") or "")
                dst = str(pair.get("to") or "")
                atoms = [int(x) for x in (pair.get("atom_ids") or []) if str(x).isdigit()]
                if not atoms:
                    continue
                marks = ",".join("?" * len(atoms))
                await self.store.execute(
                    f"UPDATE mem_atom SET subject_id=?, subject_ref='', ref_status='legacy' WHERE persona_id=? AND id IN ({marks})",
                    (src, persona_id, *atoms),
                )
                # 主体行还原（当初被删掉的那条 inferred 记录）
                restored = pair.get("subject_row")
                if isinstance(restored, dict) and src:
                    await self.store.execute(
                        "INSERT OR IGNORE INTO mem_subject "
                        "(persona_id, user_id, display_name, aliases, confidence, source, first_seen_at, last_seen_at) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (
                            persona_id, src, restored.get("display_name") or src,
                            json.dumps(restored.get("aliases") or [], ensure_ascii=False),
                            float(restored.get("confidence") or 0.5), "inferred",
                            int(restored.get("first_seen_at") or 0), int(restored.get("last_seen_at") or 0),
                        ),
                    )
                # 别名回滚：把这次加进去的旧名再摘掉
                if dst:
                    dst_row = await self.store.fetch_one(
                        "SELECT aliases FROM mem_subject WHERE persona_id=? AND user_id=?", (persona_id, dst)
                    )
                    if dst_row:
                        aliases = [a for a in (self._loads(dst_row.get("aliases"), [])) if a != src]
                        await self.store.execute(
                            "UPDATE mem_subject SET aliases=? WHERE persona_id=? AND user_id=?",
                            (json.dumps(aliases, ensure_ascii=False), persona_id, dst),
                        )
            await self.store.execute(
                "UPDATE mem_repair_log SET reversed=1 WHERE run_id=?", (run_id,)
            )
            await self.store.commit()
        except Exception as exc:
            await self.store.rollback()
            logger.warning(f"[congling] 合并逆转失败: {exc!r}")
            return {"ok": False, "error": repr(exc)[:200]}
        return {"ok": True, "reversed": len(pairs)}

    # ---------------------------------------------------------------- 归并
    @staticmethod
    def _name_set(*values: Any) -> set[str]:
        out: set[str] = set()
        for v in values:
            if isinstance(v, (list, tuple, set)):
                for x in v:
                    s = str(x or "").strip()
                    if s:
                        out.add(s)
            else:
                s = str(v or "").strip()
                if s:
                    out.add(s)
        return out

    @staticmethod
    def _match_item(item: dict[str, Any], qq: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
        mine = SubjectBook._name_set(item.get("key"), item.get("name"), item.get("aliases"))
        if not mine:
            return None, ""
        for cand in qq:
            known = SubjectBook._name_set(cand.get("key"), cand.get("name"), cand.get("aliases"))
            hit = mine & known
            if hit:
                return cand, "别名命中：" + "、".join(sorted(hit)[:3])
        return None, ""

    async def merge_candidates(self, limit: int = 120) -> list[dict[str, Any]]:
        """找出可能属于同一个人的主体对。

        来源有两类：主体表里 source != 'qq' 的行，以及"业务表里有、主体表里没有"
        的孤儿键 —— 后者最容易漏，`affinity` 里可能还挂着一条高分。
        """
        rows = await self.store.fetch_all(
            "SELECT user_id, display_name, aliases, source FROM mem_subject"
        )
        subs: list[dict[str, Any]] = []
        for r in rows:
            subs.append(
                {
                    "key": str(r.get("user_id") or ""),
                    "name": str(r.get("display_name") or ""),
                    "aliases": self._loads(r.get("aliases"), []),
                    "source": str(r.get("source") or ""),
                }
            )
        qq = [x for x in subs if x["source"] == "qq"]
        others = [x for x in subs if x["source"] != "qq"]

        known = {x["key"] for x in subs}
        orphans: set[str] = set()
        for table, col in (("mem_atom", "subject_id"), ("affinity", "subject_key"),
                           ("mem_atom_tag", "subject_key")):
            try:
                for r in await self.store.fetch_all(
                    f"SELECT DISTINCT {col} AS k FROM {table} WHERE {col} IS NOT NULL AND {col}<>''"
                ):
                    k = str(r.get("k") or "")
                    if k and k not in known:
                        orphans.add(k)
            except Exception:
                continue
        for k in orphans:
            others.append({"key": k, "name": k, "aliases": [], "source": "orphan"})

        out: list[dict[str, Any]] = []
        for item in others:
            cand, why = self._match_item(item, qq)
            if cand is None:
                continue
            row = await self.store.fetch_one(
                "SELECT COUNT(*) AS c FROM mem_atom WHERE status='active' AND subject_id=?",
                (item["key"],),
            )
            out.append(
                {
                    "from": item["key"],
                    "to": cand["key"],
                    "to_name": cand["name"],
                    "why": why,
                    "atoms": int((row or {}).get("c") or 0),
                    "source": item["source"],
                }
            )
        out.sort(key=lambda x: -int(x["atoms"]))
        return out[:limit]

    async def _merge_one(self, persona_id: str, src: str, dst: str) -> tuple[int, list[int], dict]:
        """把 src 并进 dst。返回 (条数, 迁走的 atom id, 源主体行快照)，逆转要靠后两个。"""
        rows = await self.store.fetch_all(
            "SELECT id FROM mem_atom WHERE persona_id=? AND subject_id=?", (persona_id, src)
        )
        atom_ids = [int(r.get("id") or 0) for r in rows if r.get("id")]
        src_row = await self.store.fetch_one(
            "SELECT display_name, aliases, confidence, first_seen_at, last_seen_at "
            "FROM mem_subject WHERE persona_id=? AND user_id=?",
            (persona_id, src),
        )
        cur = await self.store.execute(
            "UPDATE mem_atom SET subject_id=?, subject_ref='', ref_status='legacy' WHERE persona_id=? AND subject_id=?", (dst, persona_id, src)
        )
        moved = int(cur or 0)
        await self.store.execute(
            "INSERT OR IGNORE INTO mem_atom_tag (atom_id, subject_key, role, created_at) "
            "SELECT atom_id, ?, role, created_at FROM mem_atom_tag WHERE subject_key=?",
            (dst, src),
        )
        await self.store.execute("DELETE FROM mem_atom_tag WHERE subject_key=?", (src,))

        cols = "score, stage, delta_today, floor, last_talk_at, talk_days_30, manual"
        a_src = await self.store.fetch_one(
            f"SELECT {cols} FROM affinity WHERE persona_id=? AND subject_key=?", (persona_id, src)
        )
        a_dst = await self.store.fetch_one(
            f"SELECT {cols} FROM affinity WHERE persona_id=? AND subject_key=?", (persona_id, dst)
        )
        now = int(time.time())
        if a_src and a_dst:
            merged = (
                max(float(a_src.get("score") or 0), float(a_dst.get("score") or 0)),
                max(int(a_src.get("stage") or 0), int(a_dst.get("stage") or 0)),
                max(float(a_src.get("delta_today") or 0), float(a_dst.get("delta_today") or 0)),
                max(float(a_src.get("floor") or 0), float(a_dst.get("floor") or 0)),
                max(int(a_src.get("last_talk_at") or 0), int(a_dst.get("last_talk_at") or 0)),
                max(int(a_src.get("talk_days_30") or 0), int(a_dst.get("talk_days_30") or 0)),
                max(int(a_src.get("manual") or 0), int(a_dst.get("manual") or 0)),
            )
            await self.store.execute(
                "UPDATE affinity SET score=?, stage=?, delta_today=?, floor=?, last_talk_at=?, "
                "talk_days_30=?, manual=?, updated_at=? WHERE persona_id=? AND subject_key=?",
                (*merged, now, persona_id, dst),
            )
            await self.store.execute(
                "DELETE FROM affinity WHERE persona_id=? AND subject_key=?", (persona_id, src)
            )
        elif a_src:
            await self.store.execute(
                "UPDATE affinity SET subject_key=?, updated_at=? WHERE persona_id=? AND subject_key=?",
                (dst, now, persona_id, src),
            )

        p_src = await self.store.fetch_one(
            "SELECT source_atom_ids, custom_fields FROM mem_profile WHERE persona_id=? AND subject_key=?",
            (persona_id, src),
        )
        p_dst = await self.store.fetch_one(
            "SELECT source_atom_ids, custom_fields FROM mem_profile WHERE persona_id=? AND subject_key=?",
            (persona_id, dst),
        )
        if p_src and p_dst:
            left = self._loads(p_src.get("source_atom_ids"), [])
            right = self._loads(p_dst.get("source_atom_ids"), [])
            merged_ids = sorted({int(x) for x in list(left) + list(right) if str(x).isdigit()})
            # 自定义板块：目标非空的优先，源只补空位。
            # 反过来的话，合并一次就把人手写的内容盖成另一份模型的输出。
            cf_dst = self._loads(p_dst.get("custom_fields"), {})
            cf_src = self._loads(p_src.get("custom_fields"), {})
            if not isinstance(cf_dst, dict):
                cf_dst = {}
            if not isinstance(cf_src, dict):
                cf_src = {}
            merged_cf = dict(cf_dst)
            for ck, cv in cf_src.items():
                if not str(merged_cf.get(ck) or "").strip():
                    merged_cf[ck] = cv
            await self.store.execute(
                "UPDATE mem_profile SET source_atom_ids=?, custom_fields=?, updated_at=? "
                "WHERE persona_id=? AND subject_key=?",
                (json.dumps(merged_ids), json.dumps(merged_cf, ensure_ascii=False), now,
                 persona_id, dst),
            )
            await self.store.execute(
                "DELETE FROM mem_profile WHERE persona_id=? AND subject_key=?", (persona_id, src)
            )
        elif p_src:
            await self.store.execute(
                "UPDATE mem_profile SET subject_key=? WHERE persona_id=? AND subject_key=?",
                (dst, persona_id, src),
            )

        # 1.4.0：人物关系跟着走。
        # 不迁的话，合并两个人之后「恋人」这个身份凭空消失——
        # 而且面板上什么都不会报，等发现时早就想不起是谁了。
        r_src = await self.store.fetch_one(
            "SELECT * FROM mem_relation WHERE persona_id=? AND user_id=?", (persona_id, src)
        )
        r_dst = await self.store.fetch_one(
            "SELECT * FROM mem_relation WHERE persona_id=? AND user_id=?", (persona_id, dst)
        )
        if r_src and r_dst:
            # 两边都写着关系：保留目标那条（他手写的），冲突交给 UI 提示，不静默改写
            note = (
                f"关系冲突：源「{r_src.get('primary_type') or '无'}」"
                f" vs 目标「{r_dst.get('primary_type') or '无'}」，已保留目标"
            )
            logger.info(f"[congling] {note}")
            if isinstance(src_row, dict):
                src_row["relation_conflict"] = note
            await self.store.execute(
                "DELETE FROM mem_relation WHERE persona_id=? AND user_id=?", (persona_id, src)
            )
        elif r_src:
            await self.store.execute(
                "UPDATE mem_relation SET user_id=?, updated_at=? WHERE persona_id=? AND user_id=?",
                (dst, now, persona_id, src),
            )

        await self.store.execute(
            "UPDATE mem_diary SET affinity_subject=? WHERE affinity_subject=?", (dst, src)
        )
        await self.store.execute("UPDATE mem_edge SET src=? WHERE src=?", (dst, src))
        await self.store.execute("UPDATE mem_edge SET dst=? WHERE dst=?", (dst, src))

        row_dst = await self.store.fetch_one(
            "SELECT aliases, display_name, user_id FROM mem_subject WHERE persona_id=? AND user_id=?",
            (persona_id, dst),
        )
        row_src = await self.store.fetch_one(
            "SELECT aliases, display_name, user_id FROM mem_subject WHERE persona_id=? AND user_id=?",
            (persona_id, src),
        )
        if row_dst and row_src:
            merged_alias: list[str] = []
            for name in (
                list(self._loads(row_dst.get("aliases"), []))
                + list(self._loads(row_src.get("aliases"), []))
                + [row_src.get("display_name"), row_src.get("user_id")]
            ):
                s = str(name or "").strip()
                if s and s not in merged_alias:
                    merged_alias.append(s)
            await self.store.execute(
                "UPDATE mem_subject SET aliases=?, last_seen_at=? WHERE persona_id=? AND user_id=?",
                (json.dumps(merged_alias, ensure_ascii=False), now, persona_id, dst),
            )
            await self.store.execute(
                "DELETE FROM mem_subject WHERE persona_id=? AND user_id=?", (persona_id, src)
            )
        return moved, atom_ids, (dict(src_row) if src_row else {})

    async def merge_subjects(self, pairs: list[dict[str, Any]]) -> dict[str, Any]:
        """按用户勾选执行合并。整批一个事务，中途失败全部回滚。"""
        clean: list[tuple[str, str]] = []
        for pair in pairs or []:
            src = str(pair.get("from") or "").strip()
            dst = str(pair.get("to") or "").strip()
            if src and dst and src != dst:
                clean.append((src, dst))
        if not clean:
            return {"ok": False, "error": "没有要合并的项"}

        persona_id = self.config.persona_id
        moved = 0
        done = 0
        pairs_log: list[dict[str, Any]] = []
        run_id = uuid.uuid4().hex[:12]
        await self._ensure_repair_table()
        await self.store.begin()
        try:
            for src, dst in clean:
                cnt, atom_ids, src_row = await self._merge_one(persona_id, src, dst)
                moved += cnt
                done += 1
                pairs_log.append(
                    {"from": src, "to": dst, "atom_ids": atom_ids, "subject_row": src_row}
                )
            await self._log_repair(run_id, "merge", {"pairs": pairs_log})
            await self.store.commit()
        except Exception as exc:
            await self.store.rollback()
            logger.warning(f"[congling] 主体合并失败已回滚: {exc!r}")
            return {"ok": False, "error": repr(exc)[:200]}
        logger.info(f"[congling] 主体合并完成：{done} 组，迁移记忆 {moved} 条（run_id={run_id}）")
        return {"ok": True, "merged": done, "atoms": moved, "run_id": run_id}

    async def display_name(self, subject_key: str) -> str:
        row = await self.store.fetch_one(
            "SELECT display_name FROM mem_subject WHERE persona_id=? AND user_id=?",
            (self.config.persona_id, str(subject_key)),
        )
        if row and row.get("display_name"):
            return str(row["display_name"])
        return str(subject_key)

    @staticmethod
    def _loads(value: Any, default: Any) -> Any:
        if isinstance(value, (list, dict)):
            return value
        if not value:
            return default
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return default
