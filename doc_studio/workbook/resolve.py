"""A workbook spec plus a database -> every table, tile and chart with its values.

Spec (JSON):
  title, subtitle, note, lang (zh|en), accent (#RRGGBB)
  today    "YYYY-MM-DD", only for a book that must come out the same on any day (an example); SQL reads it as today()
  views   [{name, about, sql}]                                     one SELECT each, kept as a table the pages read: the shared definitions
  params  [{id, label, value | sql, fmt, input, note}]            SQL sees them as :id, formulas as {p:id}
  sheets  [{name, group, ask, blocks: [...]}]                      ask: the question the page answers
  checks  [{name, a, b, tol, note}]                                two SELECTs that must give the same figure
Blocks:
  findings {title, sql -> level (bad|warn|good|info), title, text, act, who}
  kpis     {items: [{label, sql | f, fmt, sub (text or SELECT), state (text or SELECT)}]}
  table    {id, title, note, sql, cols: [{key, title, fmt, width, band, f, total, flags, bar, scale, input, list, link}], total, filter}
  matrix   {id, title, sql, rows: [keys], col, val, kind, col_fmt, sum, total, scale} one column per value of `col`
  chart    {of: table id, kind: column|bar|line|stacked|stackedbar|combo (stacked columns under lines)|waterfall|doughnut, x, y: [{key, name, line, dash, color}], title, at: side|below, rows}
  text     {text | sql}
A row whose SQL gives _new = 1 is an empty line to fill in: its cells are inputs.
A cell with a formula has its value computed here. When the SQL gives the same key, both must agree: that is the proof."""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
import time
from pathlib import Path

from . import calc

BLOCKS = {"findings", "kpis", "table", "matrix", "chart", "text"}
KINDS = {"column", "bar", "line", "stacked", "stackedbar", "combo", "waterfall", "doughnut"}
FMTS = {"text", "int", "num", "num1", "num2", "num3", "pct", "pct1", "dpct", "dnum", "dint", "ym", "date", "code"}
LEVELS = {"bad", "warn", "good", "info", "muted"}
MAX_ROWS = 60_000
SECONDS = 60.0
SELECT = re.compile(r"(?is)^\s*(select|with)\b")
WORDS = {"zh": {"total": "合计", "sum": "合计", "none": "（空）"}, "en": {"total": "Total", "sum": "Total", "none": "(blank)"}}


class BookError(ValueError):
    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        super().__init__("; ".join(self.errors[:8]))


def connect(db, views: list[dict] | None = None, errors: list | None = None, today: str | None = None) -> sqlite3.Connection:
    """Read only. The views of the spec are computed once into temporary tables; the file is never written to."""
    if isinstance(db, sqlite3.Connection):
        return db
    c = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
    c.create_function("today", 0, lambda: today or dt.date.today().isoformat())
    for v in views or []:
        s = str(v.get("sql") or "").strip().rstrip(";").strip()
        try:
            if not re.fullmatch(r"\w{1,40}", str(v.get("name") or "")):
                raise BookError("a view name has letters, digits and _ only")
            if not SELECT.match(s) or ";" in re.sub(r"'[^']*'|\"[^\"]*\"", "", s):
                raise BookError("only one SELECT is allowed")
            end = time.monotonic() + SECONDS
            c.set_progress_handler(lambda: time.monotonic() > end, 20_000)
            c.execute(f'CREATE TEMP TABLE "{v["name"]}" AS {s}')
        except (sqlite3.Error, BookError) as e:
            if errors is None:
                raise BookError(f"view {v.get('name')}: {str(e)[:200]}") from None
            errors.append(f"view {v.get('name')}: {str(e)[:200]}")
        finally:
            c.set_progress_handler(None, 0)
    c.execute("PRAGMA query_only = ON")
    return c


def query(con, sql: str, params: dict | None = None, limit: int = MAX_ROWS) -> tuple[list[str], list[tuple]]:
    s = (sql or "").strip().rstrip(";").strip()
    if not SELECT.match(s) or ";" in re.sub(r"'[^']*'|\"[^\"]*\"", "", s):
        raise BookError("only one SELECT is allowed")
    use = {k: v for k, v in (params or {}).items() if re.search(rf":{re.escape(k)}\b", s)}
    end = time.monotonic() + SECONDS
    con.set_progress_handler(lambda: time.monotonic() > end, 20_000)
    try:
        cur = con.execute(s, use)
        rows = cur.fetchmany(limit + 1)
    except sqlite3.Error as e:
        raise BookError("SQL: took longer than the time limit" if "interrupt" in str(e) else f"SQL: {str(e)[:200]}") from None
    finally:
        con.set_progress_handler(None, 0)
    if len(rows) > limit:
        raise BookError(f"more than {limit:,} rows: a workbook page is not cut silently, add a filter or a GROUP BY")
    return [d[0] for d in cur.description], rows


def check_shape(spec: dict) -> list[str]:
    """What is wrong with the spec before any SQL runs."""
    err, ids, names = [], set(), set()
    if not isinstance(spec, dict) or not spec.get("title"):
        return ["the spec needs a title"]
    if not isinstance(spec.get("sheets"), list) or not spec["sheets"]:
        return ["the spec needs sheets"]
    if spec.get("today") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(spec["today"])):
        err.append("today is a date, YYYY-MM-DD")
    for p in spec.get("params") or []:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", str(p.get("id") or "")):
            err.append(f"param id {p.get('id')!r}: letters, digits and _ only")
    for s in spec["sheets"]:
        n = str(s.get("name") or "")
        if not n or len(n) > 31 or re.search(r"[\[\]:*?/\\']", n):
            err.append(f"sheet name {n!r} is empty, over 31 characters or has one of []:*?/\\'")
        if n.lower() in names:
            err.append(f"sheet name {n} is used twice")
        names.add(n.lower())
        if not s.get("blocks"):
            err.append(f"sheet {n} has no blocks")
        for i, b in enumerate(s.get("blocks") or []):
            at, t = f"{n}[{i}]", b.get("type")
            if t not in BLOCKS:
                err.append(f"{at}: unknown block {t!r}")
                continue
            if t in ("table", "matrix"):
                if not b.get("id") or b["id"] in ids:
                    err.append(f"{at}: needs an id of its own")
                ids.add(b.get("id"))
            if t in ("table", "matrix", "findings") and not b.get("sql"):
                err.append(f"{at}: needs sql")
            if t == "matrix" and not (b.get("rows") and b.get("col") and b.get("val")):
                err.append(f"{at}: a matrix needs rows, col and val")
            if t == "chart" and (b.get("kind") not in KINDS or not b.get("of") or not b.get("x") or not b.get("y")):
                err.append(f"{at}: a chart needs of, x, y and a kind out of {', '.join(sorted(KINDS))}")
            if t == "chart" and len(b.get("y") or []) > 8:
                err.append(f"{at}: more than 8 series, group the rest")
            for c in b.get("cols") or []:
                if not c.get("key"):
                    err.append(f"{at}: a column without a key")
                if c.get("fmt") and c["fmt"] not in FMTS:
                    err.append(f"{at}.{c.get('key')}: unknown fmt {c['fmt']}")
                for f in c.get("flags") or []:
                    if f.get("style") not in LEVELS:
                        err.append(f"{at}.{c.get('key')}: flag style must be one of {', '.join(sorted(LEVELS))}")
    for s in spec["sheets"]:
        for b in s.get("blocks") or []:
            if b.get("type") == "chart" and b.get("of") not in ids:
                err.append(f"{s.get('name')}: the chart reads table {b.get('of')!r}, which does not exist")
    return err


def _fmt_guess(key: str, vals: list) -> str:
    nums = [v for v in vals if isinstance(v, (int, float))]
    if not nums or len(nums) < .8 * sum(v is not None for v in vals):
        return "text"
    if all(isinstance(v, int) for v in nums):
        return "ym" if all(190001 <= v <= 210012 and 1 <= v % 100 <= 12 for v in nums) else "int"
    if re.search(r"率|占比|比例|同比|share|rate|ratio|pct|%", key, re.I) and max(map(abs, nums)) <= 20:
        return "pct"
    return "num1"


class Table:
    """One table with its values; a formula cell is computed the first time it is asked for."""

    def __init__(self, book: "Book", sheet: str, block: dict, cols: list[dict], rows: list[dict], kinds: dict):
        self.book, self.sheet, self.block, self.id = book, sheet, block, block["id"]
        self.cols, self.rows, self.kinds = cols, rows, kinds
        self.by_key = {c["key"]: c for c in cols}
        self.order = [c["key"] for c in cols]
        self.memo: dict = {}
        self.has_total = bool(block.get("total"))

    def _ref(self, i):
        def ref(kind, name, end):
            if kind == "p":
                if name not in self.book.params:
                    raise calc.CalcError(f"no parameter {name}")
                return self.book.params[name]
            if kind == "#":
                return self.column(name)
            if kind == "t":
                t, k = name.rsplit(".", 1)
                if t not in self.book.tables:
                    raise calc.CalcError(f"no table {t}")
                return self.book.tables[t].column(k)
            if end:
                a, b = self._at(name), self._at(end)
                return [self.value(i, k) for k in self.order[a:b + 1]]
            return self.value(i, name)
        return ref

    def _at(self, key):
        if key not in self.by_key:
            raise calc.CalcError(f"table {self.id} has no column {key}")
        return self.order.index(key)

    def column(self, key) -> list:
        self._at(key)
        return [self.value(i, key) for i in range(len(self.rows))]

    def value(self, i, key):
        """i is a row number, or "T" for the total row."""
        self._at(key)
        if (i, key) in self.memo:
            v = self.memo[i, key]
            if v is Ellipsis:
                raise calc.CalcError(f"{self.id}.{key} refers to itself")
            return v
        c = self.by_key[key]
        f = c.get("total") if i == "T" else c.get("f")
        self.memo[i, key] = Ellipsis
        if i == "T" and f == "sum":
            v = sum(x for x in self.column(key) if isinstance(x, (int, float)))
        elif f and f != "none":
            try:
                v = calc.evaluate(f, self._ref(i))
            except calc.XlError as e:
                self.book.errors.append(f"{self.sheet} / {self.id}.{key}" + (f" row {i + 1}" if i != "T" else " total") + f": {e}")
                v = None
            if i != "T" and key in self.rows[i]:
                self.book.prove(self, i, key, self.rows[i][key], v)
        else:
            v = None if i == "T" else self.rows[i].get(key)
        self.memo[i, key] = v
        return v


class Book:
    def __init__(self, spec: dict, db, tol: float = 5e-6):
        if err := check_shape(spec):
            raise BookError(err)
        self.errors: list[str] = []
        self.spec, self.con, self.tol = spec, connect(db, spec.get("views"), self.errors, spec.get("today")), tol
        try:
            self.lang = spec.get("lang") or "zh"
            self.words = WORDS.get(self.lang, WORDS["en"])
            self.proved = self.differ = 0
            self.params, self.tables, self.sheets = {}, {}, []
            for p in spec.get("params") or []:
                v = p.get("value")
                if v is None and p.get("sql"):
                    v = self._one(p["sql"], f"param {p['id']}")
                self.params[p["id"]] = v
            for s in spec["sheets"]:
                blocks = [self._block(s["name"], b) for b in s["blocks"]]
                self.sheets.append({**s, "blocks": blocks})
            for t in self.tables.values():            # every formula, now that every table is there
                for c in t.cols:
                    try:
                        for i in range(len(t.rows)) if c.get("f") else ():
                            t.value(i, c["key"])
                        if t.has_total and c.get("total"):
                            t.value("T", c["key"])
                    except calc.CalcError as e:
                        self.errors.append(f"{t.sheet} / {t.id}.{c['key']}: {e}")
            for s in self.sheets:
                for b in s["blocks"]:
                    if b["type"] == "chart":
                        t = self.tables[b["of"]]
                        miss = [k for k in [b["x"], *[y["key"] for y in b["y"]]] if k not in t.by_key]
                        if miss:
                            self.errors.append(f"{s['name']}: the chart asks for {', '.join(miss)}, table {t.id} has {', '.join(t.order[:12])}")
                    if b["type"] == "kpis":
                        self._kpis(s["name"], b)
            self.checks = [self._check(c) for c in spec.get("checks") or []]
        except Exception:
            self.close()
            raise

    def close(self):
        """Windows keeps a lock on the file until this runs. Book and Table point at each other, so the collector is too late."""
        con = getattr(self, "con", None)
        if con is not None:
            con.close()
            self.con = None

    # ---- reading
    def _q(self, sql, where):
        try:
            return query(self.con, sql, self.params)
        except BookError as e:
            self.errors += [f"{where}: {x}" for x in e.errors]
            return [], []

    def _one(self, sql, where):
        _c, r = self._q(sql, where)
        return r[0][0] if r else None

    def prove(self, t, i, key, sql_v, f_v):
        if sql_v is None and f_v in (None, "", 0):
            return
        same = (abs(sql_v - f_v) <= max(self.tol, abs(sql_v) * 1e-6)) if isinstance(sql_v, (int, float)) and isinstance(f_v, (int, float)) else str(sql_v or "") == str(f_v if f_v is not None else "")
        self.proved += same
        if not same:
            self.differ += 1
            if self.differ <= 20:
                self.errors.append(f"{t.sheet} / {t.id}.{key} row {i + 1}: the formula gives {f_v}, the SQL gives {sql_v}")

    def _block(self, sheet, b):
        t = b["type"]
        if t == "findings":
            cols, rows = self._q(b["sql"], f"{sheet} findings")
            return {**b, "items": [dict(zip(cols, r)) for r in rows]}
        if t == "table":
            return {**b, "table": self._table(sheet, b)}
        if t == "matrix":
            return {**b, "table": self._matrix(sheet, b)}
        if t == "text" and b.get("sql"):
            return {**b, "text": str(self._one(b["sql"], f"{sheet} text") or "")}
        return dict(b)

    def _table(self, sheet, b):
        got, rows = self._q(b["sql"], f"{sheet} / {b['id']}")
        rows = [dict(zip(got, r)) for r in rows]
        want = b.get("cols") or [{"key": k} for k in got if not k.startswith("_")]
        cols = []
        for c in want:
            if c["key"] not in got and not c.get("f") and got:
                if not c.get("input"):
                    self.errors.append(f"{sheet} / {b['id']}: the SQL gives no column {c['key']} (it gives {', '.join(got[:14])})")
            c = {"title": c["key"], **c}
            c.setdefault("fmt", _fmt_guess(c["key"], [r.get(c["key"]) for r in rows[:300]]))
            cols.append(c)
        t = Table(self, sheet, b, cols, rows, {})
        self.tables[b["id"]] = t
        return t

    def _matrix(self, sheet, b):
        got, raw = self._q(b["sql"], f"{sheet} / {b['id']}")
        need = [*b["rows"], b["col"], b["val"]]
        miss = [k for k in need if k not in got]
        if miss and got:
            self.errors.append(f"{sheet} / {b['id']}: the SQL gives no column {', '.join(miss)}")
            raw = []
        ix = {k: got.index(k) for k in got}
        heads, lines, kinds = [], {}, {}
        for r in raw:
            key, h = tuple(r[ix[k]] for k in b["rows"]), r[ix[b["col"]]]
            if h is None:
                lines.setdefault(key, {})
                continue
            if h not in heads:
                heads.append(h)
            cell = lines.setdefault(key, {})
            cell[f"c{h}"] = (cell.get(f"c{h}") or 0) + (r[ix[b["val"]]] or 0)
            if b.get("kind") and b["kind"] in ix and r[ix[b["kind"]]]:
                kinds[key, f"c{h}"] = r[ix[b["kind"]]]
        if b.get("sort_cols", True):
            heads.sort(key=lambda x: (isinstance(x, str), x))
        rows = [{**dict(zip(b["rows"], k)), **v} for k, v in lines.items()]
        base = {c["key"]: c for c in b.get("cols") or []}
        cols = [{"title": k, "fmt": "text", **base.get(k, {}), "key": k} for k in b["rows"]]
        vf = b.get("fmt") or _fmt_guess(b["val"], [v for r in rows for k, v in r.items() if k not in b["rows"]])
        cols += [{"key": f"c{h}", "title": h, "title_fmt": b.get("col_fmt"), "fmt": vf, "total": "sum", "width": b.get("col_width", 8.5), "cell": True} for h in heads]
        if b.get("sum", True) and heads:
            cols.append({"key": "_sum", "title": b.get("sum_title") or self.words["sum"], "fmt": vf, "f": f"=SUM({{c{heads[0]}}}:{{c{heads[-1]}}})", "total": "sum", "strong": True})
        cols += [c for c in b.get("cols") or [] if c["key"] not in b["rows"]]
        order = list(lines)
        t = Table(self, sheet, b, cols, rows, {(order.index(k), c): v for (k, c), v in kinds.items()})
        t.heads = [f"c{h}" for h in heads]
        self.tables[b["id"]] = t
        return t

    def _kpis(self, sheet, b):
        for it in b["items"]:
            where = f"{sheet} / {it.get('label')}"
            if it.get("f"):
                try:
                    any_t = next(iter(self.tables.values()), None)
                    def ref(kind, name, end):
                        if kind in ("p", "t"):
                            return any_t._ref(0)(kind, name, end) if any_t else self.params[name]
                        raise calc.CalcError("a tile may only read parameters and table columns")
                    it["value"] = calc.evaluate(it["f"], ref)
                    if it.get("sql"):
                        sv = self._one(it["sql"], where)
                        if isinstance(sv, (int, float)) and isinstance(it["value"], (int, float)) and abs(sv - it["value"]) > max(self.tol, abs(sv) * 1e-6):
                            self.errors.append(f"{where}: the formula gives {it['value']}, the SQL gives {sv}")
                        else:
                            self.proved += 1
                except calc.XlError as e:
                    it["value"] = None
                    self.errors.append(f"{where}: {e}")
                except calc.CalcError as e:
                    it["value"] = None
                    self.errors.append(f"{where}: {e}")
            else:
                it["value"] = self._one(it["sql"], where) if it.get("sql") else it.get("value")
            for k in ("sub", "state"):
                if isinstance(it.get(k), str) and SELECT.match(it[k]):
                    it[k] = self._one(it[k], f"{where} {k}")

    def _check(self, c):
        a, b = self._one(c["a"], f"check {c['name']}"), self._one(c["b"], f"check {c['name']}")
        tol = c.get("tol", .005)
        ok = isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= tol
        return {**c, "a": a, "b": b, "diff": (a - b) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None, "ok": ok}
