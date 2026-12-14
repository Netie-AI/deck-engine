"""App runtime: serves one App Studio app on 127.0.0.1. Python standard library only.

    python server.py                 http://127.0.0.1:8800, opens the browser
    python server.py --port 8801 --no-open

The same fixed code ships in every app. The model writes app.json (tables, named SQL queries, filters,
screens); it never writes this file. Layout of an app folder:

    app.json      the spec (validated by App Studio before it ships)
    app.db        SQLite: the user's tables, _docs (full text), _qa, _audit
    server.py     this file
    static/       index.html, app.js, charts.js, app.css (fixed)

API (JSON unless noted):
    GET    /api/spec                          app, tables (no SQL), filters, screens
    GET    /api/q/<query>?<param>=...         {columns, rows}  a named read-only query, params bound
    GET    /api/options/<param>               distinct values for a select filter
    GET    /api/t/<table>?q=&sort=&dir=&limit=&offset=&<col>=<value>   {rows, total}
    GET    /api/t/<table>/<id>                {row, related, history}
    POST   /api/t/<table>                     create (validated)             -> {row, audit}
    PATCH  /api/t/<table>/<id>                update (validated, partial)    -> {row, audit}
    DELETE /api/t/<table>/<id>                delete                         -> {ok, audit}
    POST   /api/undo/<audit id>               undo one change
    GET    /api/docs?q=                       full-text search over the user's documents
    GET    /api/qa                            question and answer cards
    GET    /api/export/q/<query>.csv|.xlsx, /api/export/t/<table>.csv|.xlsx

Reads run on a read-only connection with an authorizer that allows SELECT only; writes go to tables the spec
marks "edit": true, with columns, types, options, required fields and references checked here. Every write
is kept in _audit (who, when, before, after), so any change can be undone.

Workflow rules on columns:
    "stamp": {"when": "status", "in": ["Resolved", "Closed"]}   filled with today (date), now (datetime) or this
             month (month) when the row's status enters one of those values and the column is empty; cleared
             when the status is anything else
    "after": "opened"     the value may not be earlier than that date, datetime or month column of the same row
A text key left empty on a new row numbers itself when the existing keys share one prefix + digits (IT-4129).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import mimetypes
import os
import re
import socket
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

RUNTIME = "1.0"
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_ROWS = 5000
QUERY_SECONDS = 5.0
KEY_NUM = re.compile(r"^(.*?)(\d+)$", re.S)          # IT-4129 -> ("IT-", "4129"); INV0007 -> ("INV", "0007")
KEY_SHARE = 0.9                                       # this share of the keys must follow one prefix to number new ones
GRAIN = {"month": 7, "date": 10}                      # "after" compares at the coarser of the two columns' grains
DENY_FUNCS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "zipfile", "sqlar_compress"}
READ_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}


class ApiError(Exception):
    def __init__(self, status: int, msg: str, **extra):
        super().__init__(msg)
        self.status, self.msg, self.extra = status, msg, extra


def q(name: str) -> str:
    """A quoted identifier; only names that passed IDENT reach here."""
    if not IDENT.match(name or ""):
        raise ApiError(400, f"bad name {name!r}")
    return '"' + name + '"'


def _authorizer(action, a1, a2, _db, _trigger):
    if action in READ_ACTIONS:
        if action == sqlite3.SQLITE_FUNCTION and (a2 or "").lower() in DENY_FUNCS:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ and (a1 or "").lower() == "_audit":
            return sqlite3.SQLITE_IGNORE
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and (a1 or "").lower() == "data_version" and a2 is None:
        return sqlite3.SQLITE_OK          # FTS5 reads it to see whether its cache is fresh; it changes nothing
    return sqlite3.SQLITE_DENY


def read_conn(db: Path, seconds: float = QUERY_SECONDS) -> sqlite3.Connection:
    c = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only = ON")
    try:                                   # "revnue" in double quotes errors instead of becoming the text 'revnue'
        c.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
        c.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DDL, False)
    except (AttributeError, sqlite3.Error):
        pass
    deadline = time.monotonic() + seconds
    c.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 20000)
    c.set_authorizer(_authorizer)
    return c


def today() -> str:
    return dt.date.today().isoformat()


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _instant(v) -> str:
    """A date, datetime or month as text that sorts in time order ("2026-11-05 09:00" and "2026-11-05T09:00" alike)."""
    s = str(v).strip()
    return s[:10] + "T" + s[11:] if len(s) > 10 and s[10] == " " else s


class App:
    """One app folder. The studio uses this class in process for its preview and its checks; the standalone
    server below wraps it in http.server."""

    def __init__(self, root: Path | str, db: Path | str | None = None):
        self.root = Path(root)
        self.db = Path(db) if db else self.root / "app.db"
        self.spec = json.loads((self.root / "app.json").read_text(encoding="utf-8"))
        self.tables: dict = self.spec.get("tables") or {}
        self.queries: dict = self.spec.get("queries") or {}
        self.filters = {f["param"]: f for f in self.spec.get("filters") or [] if isinstance(f, dict) and f.get("param")}
        self.wlock = threading.Lock()

    # ------------------------------------------------------------ reads

    def run_query(self, name: str, params: dict) -> dict:
        qd = self.queries.get(name)
        if not isinstance(qd, dict):
            raise ApiError(404, f"no query {name!r}")
        return self.run_sql(qd["sql"], self.bind(qd, params))

    def bind(self, qd: dict, params: dict) -> dict:
        names = set(re.findall(r"(?<![:\w]):([A-Za-z_]\w*)", qd["sql"]))
        out = {}
        for n in names:
            v = params.get(n)
            v = v[0] if isinstance(v, list) else v
            out[n] = None if v in (None, "") else self.typed_param(n, v)
        return out

    def typed_param(self, name: str, v):
        f = self.filters.get(name) or {}
        if f.get("type") == "number":
            try:
                return float(v) if "." in str(v) else int(v)
            except ValueError:
                raise ApiError(400, f"{name} must be a number") from None
        if f.get("type") == "date" and not DATE.match(str(v)):
            raise ApiError(400, f"{name} must be a date YYYY-MM-DD")
        return str(v)[:200]

    def run_sql(self, sql: str, params: dict | None = None, limit: int = MAX_ROWS) -> dict:
        c = read_conn(self.db)
        try:
            cur = c.execute(sql, params or {})
            cols = [d[0] for d in cur.description or []]
            rows = cur.fetchmany(limit + 1)
        except sqlite3.OperationalError as e:
            msg = "the query took too long" if "interrupted" in str(e) else str(e)
            raise ApiError(400, f"query failed: {msg}") from None
        except sqlite3.DatabaseError as e:
            raise ApiError(400, f"query failed: {e}") from None
        finally:
            c.close()
        return {"columns": cols, "rows": [dict(zip(cols, tuple(r))) for r in rows[:limit]], "truncated": len(rows) > limit}

    def options(self, param: str) -> list:
        f = self.filters.get(param)
        if not f:
            raise ApiError(404, f"no filter {param!r}")
        if f.get("options"):
            return list(f["options"])
        if not f.get("options_sql"):
            return []
        res = self.run_sql(f["options_sql"], {}, limit=500)
        col = res["columns"][0] if res["columns"] else None
        return [r[col] for r in res["rows"] if col and r[col] not in (None, "")]

    def col_options(self, col: dict) -> list | None:
        """A column's allowed values: its options, or live from another table (options_from {table, column, order})."""
        of = col.get("options_from")
        if isinstance(of, dict) and of.get("table") in self.tables and IDENT.match(str(of.get("column") or "")):
            order = of.get("order") if IDENT.match(str(of.get("order") or "")) else of["column"]
            res = self.run_sql(f"SELECT {q(of['column'])} AS v FROM {q(of['table'])} ORDER BY {q(order)}", {}, 200)
            return [r["v"] for r in res["rows"] if r["v"] not in (None, "")]
        return col.get("options")

    def table(self, name: str, edit: bool = False) -> dict:
        t = self.tables.get(name)
        if not isinstance(t, dict) or not IDENT.match(name):
            raise ApiError(404, f"no table {name!r}")
        if edit and not t.get("edit"):
            raise ApiError(403, f"{t.get('label') or name} is read-only in this app")
        return t

    def key(self, name: str) -> str:
        return self.tables[name].get("key") or "id"

    def list_rows(self, name: str, args: dict) -> dict:
        t = self.table(name)
        cols = t.get("columns") or {}
        where, params = [], []
        text = (args.get("q") or [""])[0].strip()
        if text:
            tc = [k for k, c in cols.items() if (c.get("type") or "text") in ("text", "date")]
            if tc:
                where.append("(" + " OR ".join(f"CAST({q(k)} AS TEXT) LIKE ?" for k in tc) + ")")
                params += [f"%{text}%"] * len(tc)
        for k, v in args.items():
            if k in cols and v and v[0] != "":
                where.append(f"{q(k)} = ?")
                params.append(self.coerce(cols[k], v[0], k))
        sort = (args.get("sort") or [""])[0]
        order = ""
        if sort in cols:
            order = f" ORDER BY {q(sort)} {'DESC' if (args.get('dir') or [''])[0] == 'desc' else 'ASC'}, {q(self.key(name))}"
        elif t.get("sort") in cols:
            order = f" ORDER BY {q(t['sort'])} {'DESC' if t.get('sort_dir') == 'desc' else 'ASC'}"
        try:
            limit = max(1, min(int((args.get("limit") or ["200"])[0]), 1000))
            offset = max(0, int((args.get("offset") or ["0"])[0]))
        except ValueError:
            raise ApiError(400, "limit and offset are numbers") from None
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.run_sql(f"SELECT COUNT(*) AS n FROM {q(name)}{w}", tuple(params))["rows"][0]["n"]
        res = self.run_sql(f"SELECT * FROM {q(name)}{w}{order} LIMIT {limit} OFFSET {offset}", tuple(params), limit=limit)
        return {"rows": res["rows"], "total": total, "columns": res["columns"]}

    def get_row(self, name: str, rid: str) -> dict:
        t = self.table(name)
        key = self.key(name)
        res = self.run_sql(f"SELECT * FROM {q(name)} WHERE {q(key)} = ?", (self.coerce(t["columns"].get(key, {}), rid, key),), limit=1)
        if not res["rows"]:
            raise ApiError(404, f"no {t.get('label') or name} {rid}")
        row = res["rows"][0]
        related = []
        for other, ot in self.tables.items():
            for col, c in (ot.get("columns") or {}).items():
                if c.get("ref") == name:
                    order = self.date_col(ot)
                    sql = f"SELECT * FROM {q(other)} WHERE {q(col)} = ?" + (f" ORDER BY {q(order)} DESC" if order else "") + " LIMIT 100"
                    rr = self.run_sql(sql, (row[key],), limit=100)
                    related.append({"table": other, "label": ot.get("label") or other, "via": col, "rows": rr["rows"],
                                    "edit": bool(ot.get("edit"))})
        return {"row": row, "related": related, "history": self.history(name, row[key])}

    def date_col(self, t: dict) -> str | None:
        for k, c in (t.get("columns") or {}).items():
            if c.get("type") in ("date", "datetime"):
                return k
        return None

    def history(self, name: str, rid, limit: int = 50) -> list:
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        try:
            rows = c.execute("SELECT id, at, user, action, before, after FROM _audit WHERE tbl = ? AND rid = ? ORDER BY id DESC LIMIT ?",
                             (name, str(rid), limit)).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            c.close()
        out = []
        for r in rows:
            b, a = json.loads(r["before"] or "null"), json.loads(r["after"] or "null")
            changed = sorted(k for k in set(b or {}) | set(a or {}) if (b or {}).get(k) != (a or {}).get(k))
            out.append({"id": r["id"], "at": r["at"], "user": r["user"], "action": r["action"], "changed": changed,
                        "before": b, "after": a})
        return out

    def search_docs(self, text: str) -> list:
        text = (text or "").strip()
        if not text:
            res = self.run_sql("SELECT doc, title, level, substr(body, 1, 240) AS snippet, pos, body FROM _docs ORDER BY doc, pos LIMIT 400", {}, 400)
            return res["rows"]
        if len(text) >= 3:
            terms = " ".join('"' + t.replace('"', '""') + '"' for t in text.split() if t)
            try:
                return self.run_sql("SELECT doc, title, level, snippet(_docs, 3, '[[', ']]', ' ... ', 16) AS snippet, pos, body "
                                    "FROM _docs WHERE _docs MATCH ? ORDER BY rank LIMIT 60", (terms,), 60)["rows"]
            except ApiError:
                pass
        like = f"%{text}%"
        return self.run_sql("SELECT doc, title, level, substr(body, 1, 240) AS snippet, pos, body FROM _docs "
                            "WHERE title LIKE ? OR body LIKE ? ORDER BY doc, pos LIMIT 60", (like, like), 60)["rows"]

    # ------------------------------------------------------------ writes

    def coerce(self, col: dict, v, name: str):
        """A value for a column, typed, or ApiError with a message a person can act on."""
        typ = col.get("type") or "text"
        label = col.get("label") or name
        if v is None or (isinstance(v, str) and v.strip() == ""):
            return None
        if typ in ("integer", "number", "money", "percent"):
            if isinstance(v, bool):
                raise ApiError(422, f"{label} must be a number", field=name)
            try:
                s = str(v).replace(",", "").strip()
                n = float(s)
            except ValueError:
                raise ApiError(422, f"{label} must be a number (got {str(v)[:30]!r})", field=name) from None
            if typ == "integer":
                if not n.is_integer():
                    raise ApiError(422, f"{label} must be a whole number", field=name)
                return int(n)
            for bound, cmp in (("min", lambda a, b: a < b), ("max", lambda a, b: a > b)):
                if col.get(bound) is not None and cmp(n, col[bound]):
                    raise ApiError(422, f"{label} must be {'at least' if bound == 'min' else 'at most'} {col[bound]}", field=name)
            return int(n) if n.is_integer() else n
        if typ == "date":
            s = str(v).strip()[:10]
            if not DATE.match(s):
                raise ApiError(422, f"{label} must be a date (YYYY-MM-DD)", field=name)
            try:
                dt.date.fromisoformat(s)
            except ValueError:
                raise ApiError(422, f"{label} is not a real date ({s})", field=name) from None
            return s
        if typ == "month":
            s = str(v).strip()
            m = re.match(r"^(\d{4})[-/.](\d{1,2})(?:[-/.]\d{1,2})?$", s)
            if not m:
                mm = re.match(r"^([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$", s)
                names = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
                if mm and mm.group(1).lower() in names:
                    return f"{mm.group(2)}-{names.index(mm.group(1).lower()) + 1:02d}"
                raise ApiError(422, f"{label} must be a month (YYYY-MM)", field=name)
            if not 1 <= int(m.group(2)) <= 12:
                raise ApiError(422, f"{label} is not a real month ({s})", field=name)
            return f"{m.group(1)}-{int(m.group(2)):02d}"
        if typ == "boolean":
            return 1 if str(v).lower() in ("1", "true", "yes", "on", "y") else 0
        s = str(v).strip()
        if len(s) > int(col.get("max_length") or 4000):
            raise ApiError(422, f"{label} is too long", field=name)
        opts = self.col_options(col)
        if opts and s not in [str(o) for o in opts]:
            raise ApiError(422, f"{label} must be one of: {', '.join(map(str, opts))}", field=name)
        if typ == "email" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", s):
            raise ApiError(422, f"{label} is not an email address", field=name)
        return s

    def validate(self, name: str, body: dict, user: str, current: dict | None = None, conn: sqlite3.Connection | None = None) -> dict:
        """The columns to write, typed and checked. `conn` is the write connection when the caller holds the write
        transaction (create does), so a self-numbered text key is read and written in one transaction."""
        t = self.table(name, edit=True)
        cols = t.get("columns") or {}
        key = self.key(name)
        if not isinstance(body, dict):
            raise ApiError(400, "send a JSON object")
        unknown = [k for k in body if k not in cols]
        if unknown:
            raise ApiError(422, f"unknown field(s): {', '.join(unknown[:5])}")
        row = {}
        key_empty = str(body.get(key) if body.get(key) is not None else "").strip() == ""
        ktype = (cols[key].get("type") or "text") if key in cols else "integer"     # as stack.ddl builds the table
        auto_key = current is None and ktype == "integer" and key_empty
        if current is None and key_empty and ktype == "text":
            nk = self.next_key(name, conn)
            if nk is not None:
                body = {**body, key: nk}
        for k, c in cols.items():
            if k == key and auto_key:
                continue
            if c.get("computed"):
                continue
            if k in body:
                row[k] = self.coerce(c, body[k], k)
            elif current is None:
                d = c.get("default")
                row[k] = user if d == "me" else today() if d == "today" else now() if d == "now" else d
                if row[k] is not None:
                    row[k] = self.coerce(c, row[k], k)
        self.stamp(cols, row, current)
        merged = {**(current or {}), **row}
        missing = [c.get("label") or k for k, c in cols.items()
                   if (c.get("required") or (k == key and not auto_key)) and merged.get(k) in (None, "") and not (k == key and auto_key)]
        if missing:
            raise ApiError(422, f"required: {', '.join(missing)}", fields=missing)
        for k, c in cols.items():
            other = c.get("after")
            if not isinstance(other, str) or other not in cols or other == k:
                continue
            if current is not None and k not in row and other not in row:
                continue                   # neither date is being written; an old row is not refused for an unrelated edit
            a, b = merged.get(k), merged.get(other)
            if a in (None, "") or b in (None, ""):
                continue
            n = min(GRAIN.get(c.get("type"), 64), GRAIN.get(cols[other].get("type"), 64))
            if _instant(a)[:n] < _instant(b)[:n]:
                raise ApiError(422, f"{c.get('label') or k} ({a}) cannot be before {cols[other].get('label') or other} ({b})", field=k)
        for k, c in cols.items():
            if c.get("ref") and row.get(k) is not None:
                target = c["ref"]
                if target in self.tables:
                    tk = self.key(target)
                    hit = self.run_sql(f"SELECT 1 FROM {q(target)} WHERE {q(tk)} = ?", (row[k],), 1)["rows"]
                    if not hit:
                        raise ApiError(422, f"{c.get('label') or k}: '{row[k]}' is not in {self.tables[target].get('label') or target} "
                                            "yet; add it there first", field=k)
            if c.get("unique") and row.get(k) not in (None, ""):
                sql = f"SELECT {q(key)} AS id FROM {q(name)} WHERE lower(CAST({q(k)} AS TEXT)) = lower(?)"
                args = [str(row[k])]
                if current is not None:
                    sql += f" AND {q(key)} <> ?"
                    args.append(current[key])
                hit = self.run_sql(sql, tuple(args), 1)["rows"]
                if hit:
                    raise ApiError(409, f"{c.get('label') or k} {row[k]!r} already exists", field=k, existing=hit[0]["id"])
        return row

    @staticmethod
    def stamp(cols: dict, row: dict, current: dict | None) -> None:
        """Columns with "stamp": {"when": <column>, "in": [values]}: on the row as it will be after this write, fill
        an empty stamp when `when` is one of `in` (today, now or this month by the column's type) and clear it when
        `when` is anything else (a reopened ticket has no resolved date). Writes into `row`, so the audit and undo
        see the stamped value like any other change."""
        merged = {**(current or {}), **row}
        for k, c in cols.items():
            st = c.get("stamp")
            if not isinstance(st, dict) or st.get("when") not in cols or c.get("computed"):
                continue
            ins = st.get("in")
            ins = [ins] if isinstance(ins, str) else ins if isinstance(ins, list) else []
            on = merged.get(st["when"])
            hit = on not in (None, "") and str(on).strip().casefold() in {str(x).strip().casefold() for x in ins}
            if hit and merged.get(k) in (None, ""):
                typ = c.get("type") or "date"
                row[k] = now() if typ == "datetime" else today()[:7] if typ == "month" else today()
            elif not hit and merged.get(k) not in (None, ""):
                row[k] = None

    def next_key(self, name: str, conn: sqlite3.Connection | None = None) -> str | None:
        """The next text key when the table's keys follow one pattern, prefix + digits (IT-4129, D-116, INV0007), for at
        least KEY_SHARE of them: prefix + (largest number + 1), zero padded like the others. None otherwise. Read on
        `conn` (inside the caller's write transaction) when given, so two creates at once cannot take the same key."""
        key = self.key(name)
        sql = f"SELECT CAST({q(key)} AS TEXT) FROM {q(name)} WHERE {q(key)} IS NOT NULL AND CAST({q(key)} AS TEXT) <> ''"
        c = conn or read_conn(self.db)
        try:
            keys = [str(r[0]).strip() for r in c.execute(sql)]
        finally:
            if conn is None:
                c.close()
        groups: dict[str, list[str]] = {}
        for k in keys:
            m = KEY_NUM.match(k)
            if m:
                groups.setdefault(m.group(1), []).append(m.group(2))
        if not groups:
            return None
        prefix, nums = max(groups.items(), key=lambda kv: len(kv[1]))
        if len(nums) < KEY_SHARE * len(keys):
            return None
        width = max(len(d) for d in nums) if any(len(d) > 1 and d[0] == "0" for d in nums) else 0
        return prefix + str(max(int(d) for d in nums) + 1).zfill(width)

    def _wconn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _audit(self, c, name, rid, action, before, after, user) -> int:
        cur = c.execute("INSERT INTO _audit (at, user, tbl, rid, action, before, after) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (now(), user, name, str(rid), action, json.dumps(before, ensure_ascii=False) if before is not None else None,
                         json.dumps(after, ensure_ascii=False) if after is not None else None))
        return cur.lastrowid

    def _one(self, c, name, rid):
        r = c.execute(f"SELECT * FROM {q(name)} WHERE {q(self.key(name))} = ?", (rid,)).fetchone()
        return dict(r) if r else None

    def create(self, name: str, body: dict, user: str) -> dict:
        self.table(name, edit=True)
        with self.wlock:
            c = self._wconn()
            try:
                try:
                    c.execute("BEGIN IMMEDIATE")      # the write lock first: a self-numbered key is read and used in one transaction
                except sqlite3.OperationalError as e:
                    raise ApiError(503, f"not saved: the data is busy ({e}); try again") from None
                row = self.validate(name, body, user, conn=c)
                cols = list(row)
                cur = c.execute(f"INSERT INTO {q(name)} ({', '.join(q(k) for k in cols)}) VALUES ({', '.join('?' * len(cols))})",
                                [row[k] for k in cols])
                key = self.key(name)
                rid = row.get(key) if row.get(key) is not None else cur.lastrowid
                after = self._one(c, name, rid)
                aid = self._audit(c, name, rid, "create", None, after, user)
                c.commit()
            except sqlite3.IntegrityError as e:
                c.rollback()
                raise ApiError(409, f"not saved: {e}") from None
            except ApiError:
                c.rollback()
                raise
            finally:
                c.close()
        return {"row": after, "audit": aid}

    def update(self, name: str, rid: str, body: dict, user: str) -> dict:
        t = self.table(name, edit=True)
        key = self.key(name)
        rid_v = self.coerce(t["columns"].get(key, {}), rid, key)
        with self.wlock:
            c = self._wconn()
            try:
                before = self._one(c, name, rid_v)
                if not before:
                    raise ApiError(404, f"no {t.get('label') or name} {rid}")
                body = {k: v for k, v in (body or {}).items() if k != key}
                row = self.validate(name, body, user, current=before)
                if row:
                    c.execute(f"UPDATE {q(name)} SET {', '.join(q(k) + ' = ?' for k in row)} WHERE {q(key)} = ?",
                              [*row.values(), rid_v])
                after = self._one(c, name, rid_v)
                aid = self._audit(c, name, rid_v, "update", before, after, user) if before != after else None
                c.commit()
            except sqlite3.IntegrityError as e:
                c.rollback()
                raise ApiError(409, f"not saved: {e}") from None
            finally:
                c.close()
        return {"row": after, "audit": aid}

    def delete(self, name: str, rid: str, user: str) -> dict:
        t = self.table(name, edit=True)
        key = self.key(name)
        rid_v = self.coerce(t["columns"].get(key, {}), rid, key)
        with self.wlock:
            c = self._wconn()
            try:
                before = self._one(c, name, rid_v)
                if not before:
                    raise ApiError(404, f"no {t.get('label') or name} {rid}")
                for other, ot in self.tables.items():
                    for col, cd in (ot.get("columns") or {}).items():
                        if cd.get("ref") == name:
                            n = c.execute(f"SELECT COUNT(*) FROM {q(other)} WHERE {q(col)} = ?", (rid_v,)).fetchone()[0]
                            if n:
                                raise ApiError(409, f"{n} {ot.get('label') or other} still point to this record; "
                                                    "move or delete them first")
                c.execute(f"DELETE FROM {q(name)} WHERE {q(key)} = ?", (rid_v,))
                aid = self._audit(c, name, rid_v, "delete", before, None, user)
                c.commit()
            finally:
                c.close()
        return {"ok": True, "audit": aid}

    def undo(self, aid: int, user: str) -> dict:
        with self.wlock:
            c = self._wconn()
            try:
                a = c.execute("SELECT * FROM _audit WHERE id = ?", (aid,)).fetchone()
                if not a or a["action"] not in ("create", "update", "delete") or a["tbl"] not in self.tables:
                    raise ApiError(404, "nothing to undo")
                name = a["tbl"]
                self.table(name, edit=True)
                key = self.key(name)
                before, after = json.loads(a["before"] or "null"), json.loads(a["after"] or "null")
                rid = (after or before)[key]
                cur = self._one(c, name, rid)
                if after is not None and cur != after:
                    raise ApiError(409, "the record changed again since; undo the later change first")
                if a["action"] == "create":
                    c.execute(f"DELETE FROM {q(name)} WHERE {q(key)} = ?", (rid,))
                elif a["action"] == "update":
                    c.execute(f"UPDATE {q(name)} SET {', '.join(q(k) + ' = ?' for k in before)} WHERE {q(key)} = ?",
                              [*before.values(), rid])
                else:
                    c.execute(f"INSERT INTO {q(name)} ({', '.join(q(k) for k in before)}) VALUES ({', '.join('?' * len(before))})",
                              list(before.values()))
                nid = self._audit(c, name, rid, "undo", cur, self._one(c, name, rid), user)
                c.commit()
            except sqlite3.IntegrityError as e:
                c.rollback()
                raise ApiError(409, f"cannot undo: {e}") from None
            finally:
                c.close()
        return {"ok": True, "audit": nid}

    # ------------------------------------------------------------ HTTP-shaped entry (used by both servers)

    def public_spec(self) -> dict:
        s = self.spec
        tables = {n: {k: v for k, v in t.items() if k not in ("from", "seed")} for n, t in self.tables.items()}
        for n, t in tables.items():
            t["columns"] = {k: ({**c, "options": self.col_options(c)} if c.get("options_from") else c) for k, c in (t.get("columns") or {}).items()}
            kc = t["columns"].get(t.get("key") or "id")
            if t.get("edit") and kc is not None and (kc.get("type") or "text") == "text":
                try:                       # the key a new row gets when its key is left empty (a hint for the form)
                    nk = self.next_key(n)
                except sqlite3.Error:
                    nk = None
                if nk:
                    t["auto_key"] = nk
        queries = {n: {"params": sorted(set(re.findall(r"(?<![:\w]):([A-Za-z_]\w*)", qd["sql"]))), "about": qd.get("about", "")}
                   for n, qd in self.queries.items()}
        return {"runtime": RUNTIME, "app": s.get("app") or {}, "tables": tables, "queries": queries,
                "filters": s.get("filters") or [], "screens": s.get("screens") or [], "sources": s.get("sources") or []}

    def handle(self, method: str, path: str, query: str = "", body: bytes | None = None, user: str = "") -> tuple[int, str, bytes]:
        """(status, content type, body) for one request under /api/."""
        args = parse_qs(query or "", keep_blank_values=True)
        user = (user or "local user")[:60]
        parts = [unquote(p) for p in path.strip("/").split("/")]
        try:
            if parts[:1] != ["api"]:
                raise ApiError(404, "not found")
            p = parts[1:]
            data = None
            if body:
                try:
                    data = json.loads(body.decode("utf-8"))
                except ValueError:
                    raise ApiError(400, "the body is not JSON") from None
            if method == "GET" and p == ["spec"]:
                return self._json(self.public_spec())
            if method == "GET" and len(p) == 2 and p[0] == "q":
                return self._json(self.run_query(p[1], args))
            if method == "GET" and len(p) == 2 and p[0] == "options":
                return self._json({"options": self.options(p[1])})
            if p[:1] == ["t"] and len(p) == 2:
                if method == "GET":
                    return self._json(self.list_rows(p[1], args))
                if method == "POST":
                    return self._json(self.create(p[1], data or {}, user), 201)
            if p[:1] == ["t"] and len(p) == 3:
                if method == "GET":
                    return self._json(self.get_row(p[1], p[2]))
                if method in ("PATCH", "PUT"):
                    return self._json(self.update(p[1], p[2], data or {}, user))
                if method == "DELETE":
                    return self._json(self.delete(p[1], p[2], user))
            if method == "POST" and len(p) == 2 and p[0] == "undo":
                try:
                    aid = int(p[1])
                except ValueError:
                    raise ApiError(404, "nothing to undo") from None
                return self._json(self.undo(aid, user))
            if method == "GET" and p == ["docs"]:
                return self._json({"rows": self.search_docs((args.get("q") or [""])[0])})
            if method == "GET" and p == ["qa"]:
                return self._json(self.run_sql("SELECT q, a, doc FROM _qa ORDER BY id", {}, 2000))
            if method == "GET" and len(p) == 3 and p[0] == "export" and p[2].endswith(".xlsx"):
                nm = p[2][:-5]
                res = self.run_query(nm, args) if p[1] == "q" else self.list_rows(nm, {**args, "limit": ["1000"]}) if p[1] == "t" else None
                if res is None:
                    raise ApiError(404, "not found")
                return (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        xlsx_bytes(res["columns"], res["rows"], nm))
            if method == "GET" and len(p) == 3 and p[0] == "export" and p[2].endswith(".csv"):
                nm = p[2][:-4]
                res = self.run_query(nm, args) if p[1] == "q" else self.list_rows(nm, {**args, "limit": ["1000"]}) if p[1] == "t" else None
                if res is None:
                    raise ApiError(404, "not found")
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(res["columns"])
                for r in res["rows"]:
                    w.writerow(["" if r.get(k) is None else r.get(k) for k in res["columns"]])
                return 200, "text/csv; charset=utf-8", ("﻿" + buf.getvalue()).encode("utf-8")
            raise ApiError(404, "not found")
        except ApiError as e:
            return self._json({"error": e.msg, **e.extra}, e.status)

    @staticmethod
    def _json(obj, status: int = 200) -> tuple[int, str, bytes]:
        return status, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")


def _xcol(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def xlsx_bytes(columns: list, rows: list, sheet: str = "Sheet1") -> bytes:
    """A formatted Excel file with the standard library only (the runtime has no extra packages):
    bold tinted header, frozen header row, filter on every column, widths from the content,
    numbers kept as numbers, thousands separators on whole numbers and two decimals on the rest."""
    from xml.sax.saxutils import escape as _e
    import zipfile as _z

    def num(v):
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)):
            return v
        return None

    def wlen(v) -> float:
        t = "" if v is None else str(v)
        return sum(2 if ord(c) > 0x2E80 else 1 for c in t)

    widths = [min(60, max(8, wlen(c) + 2, *[wlen(r.get(c)) + 2 for r in rows[:500]])) for c in columns]
    xml_rows = ['<row r="1">' + "".join(f'<c r="{_xcol(j)}1" t="inlineStr" s="1"><is><t>{_e(str(c))}</t></is></c>'
                                        for j, c in enumerate(columns)) + "</row>"]
    for i, r in enumerate(rows, start=2):
        cells = []
        for j, c in enumerate(columns):
            v = r.get(c)
            ref = f"{_xcol(j)}{i}"
            n = num(v)
            if n is not None:
                st = 2 if float(n).is_integer() else 3
                cells.append(f'<c r="{ref}" s="{st}"><v>{n}</v></c>')
            elif v is not None and v != "":
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{_e(str(v))}</t></is></c>')
        xml_rows.append(f'<row r="{i}">' + "".join(cells) + "</row>")
    last = f"{_xcol(max(0, len(columns) - 1))}{max(1, len(rows) + 1)}"
    ws = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
          '<cols>' + "".join(f'<col min="{j + 1}" max="{j + 1}" width="{w:.1f}" customWidth="1"/>' for j, w in enumerate(widths)) + '</cols>'
          '<sheetData>' + "".join(xml_rows) + '</sheetData>'
          f'<autoFilter ref="A1:{last}"/></worksheet>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF1F4E79"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
              '<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
              '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              '</styleSheet>')
    name = _e((re.sub(r"[\\/*?:\[\]]", "_", sheet) or "Sheet1")[:31])
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          f'<sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets>'
          f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">\'{name}\'!$A$1:${last.rstrip("0123456789")}${last.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}</definedName></definedNames></workbook>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/workbook.xml": wb, "xl/worksheets/sheet1.xml": ws, "xl/styles.xml": styles,
    }
    buf = io.BytesIO()
    with _z.ZipFile(buf, "w", _z.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


# ---------------------------------------------------------------- the standalone server

CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")


def make_handler(app: App):
    static = (app.root / "static").resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "AppRuntime/" + RUNTIME

        def log_message(self, fmt, *a):
            pass

        def _send(self, status, ctype, blob, extra=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(blob)

        def _dispatch(self):
            u = urlparse(self.path)
            if u.path.startswith("/api/"):
                if self.command not in ("GET", "HEAD") and self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}"):
                    return self._send(403, "application/json", b'{"error": "cross-site request refused"}')
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1_000_000:
                    return self._send(413, "application/json", b'{"error": "too large"}')
                body = self.rfile.read(n) if n else None
                st, ct, blob = app.handle(self.command, u.path, u.query, body, unquote(self.headers.get("X-User") or ""))
                extra = {"Content-Disposition": "attachment"} if ct.startswith(("text/csv", "application/vnd.openxmlformats")) else None
                return self._send(st, ct, blob, extra)
            rel = unquote(u.path).lstrip("/") or "index.html"
            f = (static / rel).resolve()
            if not str(f).startswith(str(static)) or not f.is_file():
                f = static / "index.html"
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            return self._send(200, ctype, f.read_bytes())

        do_GET = do_HEAD = do_POST = do_PATCH = do_PUT = do_DELETE = _dispatch

    return Handler


class AppServer(ThreadingHTTPServer):
    """One app per port. On Windows SO_REUSEADDR lets a second socket bind a port another server is listening on,
    so it is off there and the socket asks for exclusive use. Elsewhere SO_REUSEADDR only lets a restart bind
    while old connections wait out TIME_WAIT (two listeners still cannot share a port), so it stays on."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        """A browser that leaves the page mid-reply closes the connection; that is normal, not an error to print."""
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def _answered(host: str, port: int) -> bool:
    """Something already accepts connections there. Catches a server bound to all addresses (0.0.0.0), which on
    Windows does not stop a bind to 127.0.0.1 on the same port. A refused or slow connect means free."""
    try:
        socket.create_connection((host, port), timeout=0.25).close()
        return True
    except OSError:
        return False


def serve(root: Path, port: int = 8800, open_browser: bool = True, host: str = "127.0.0.1", quiet: bool = False) -> ThreadingHTTPServer:
    app = App(root)
    for p in range(port, port + 20):
        if _answered(host, p):
            continue
        try:
            httpd = AppServer((host, p), make_handler(app))
            break
        except OSError:
            continue
    else:
        raise SystemExit(f"ports {port} to {port + 19} are all taken; start with --port to pick another")
    url = f"http://{host}:{httpd.server_address[1]}/"
    if not quiet:
        if port and httpd.server_address[1] != port:
            print(f"Port {port} is taken by another program, so this app uses port {httpd.server_address[1]}.", flush=True)
        print(f"{app.spec.get('app', {}).get('title') or 'App'} is running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    return httpd


def main(argv: list[str]) -> None:
    port, open_browser = 8800, True
    it = iter(argv)
    for a in it:
        if a == "--port":
            port = int(next(it))
        elif a == "--no-open":
            open_browser = False
    httpd = serve(Path(__file__).resolve().parent, port, open_browser)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main(sys.argv[1:])
