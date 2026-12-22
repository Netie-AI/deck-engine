"""SQL governance for a full-stack app: every query runs on the real app.db before the app ships.

Fails (the app is not shippable):
- a query does not run (syntax, unknown or ambiguous column, a write): the SQLite message plus a hint
- a filter set to All (NULL) makes a query return nothing while a value returns rows: the query does not
  handle All; write (:p IS NULL OR col = :p)
- a join on columns that are unique on neither side (many to many): rows multiply
- fan-out: SUM(t.col) through a join totals more than SUM(col) over t itself, so rows were repeated
- a result column is NULL in every row although its tables have rows (unreadable dates, a join that matches
  nothing, a column with no data)
- a declared check does not return 1
- a rate (a percent, ratio or margin column) summed, or averaged over the whole table: a small site counts as
  much as a big one; weight it by its base
- a balance (headcount, backlog, cash, inventory) added up across periods
- a bridge whose first or last step is not the KPI cell it names (reconcile first/last)
Warns: an inner join that drops rows from a summed table, categories that repeat in a chart (not grouped),
a time axis out of order, a ranking not sorted, a ratio that is a whole number in every row (integer
division), a percent out of range, a query with no rows, too many categories or rows for its widget.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from .runtime.server import ApiError, App
from .spec import params_of, _strip_strings

KEYWORDS = {"where", "join", "left", "right", "inner", "outer", "full", "cross", "natural", "on", "using", "group", "order",
            "limit", "having", "union", "select", "as", "and", "or", "window", "except", "intersect"}
FROM = re.compile(r"\b(FROM|JOIN)\s+([A-Za-z_]\w*)(?:\s+(?:AS\s+)?([A-Za-z_]\w*))?", re.I)
ON = re.compile(r"\bON\s+\(?\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)", re.I)
SUM_AS = re.compile(r"\b(SUM|TOTAL)\s*\(\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\)\s+AS\s+([A-Za-z_]\w*)", re.I)
RATIO = re.compile(r"(rate|ratio|pct|percent|share|margin|conversion|avg|average|per_|_per|yield|utili[sz])", re.I)
PCT = re.compile(r"(pct|percent|share)", re.I)
DATEY = re.compile(r"^\d{4}(-\d{2}){0,2}$|^\d{4}-W\d{2}$|^\d{4}-Q[1-4]$")
RATE_COL = re.compile(r"(pct|percent|rate|ratio|share|margin|accuracy|otif|yield|utili[sz]ation|conversion|attainment)", re.I)
STOCK_COL = re.compile(r"(headcount|backlog|balance|cash(?!_?flow)|inventory(?!_accuracy|_turn)|(?<!to_)stock(?!_turn)|on_hand|open_roles|"
                       r"open_pipeline|weighted_pipeline|floor_area|sales_area|selling_area|area_sqm|area_m2|sqm|sq_?ft)", re.I)
STOCK_ZH = re.compile(r"(人数|在职|余额|库存|存量|积压|面积)")
# People who joined or left in a period are a flow that adds up across periods, though the name ends in 人数 (round 3)
FLOW_ZH = re.compile(r"(离职|入职|新增|新招|招聘|流失|辞职|退休|到岗|净增)")
RATE_ZH = re.compile(r"((?<!功)率|占比|比例|比重)")
RATE_NAME = re.compile(r"(pct|percent|share|accuracy|otif|margin|conversion|attainment|ratio|probability)", re.I)
PER_COL = re.compile(r"(_per_|_lph$|_uph$|per_hour|per_day|_rate_[a-z]+$)", re.I)
AVG_COL = re.compile(r"(^avg_|_avg$|^average_|^mean_)", re.I)
DUR_COL = re.compile(r"(_h|_hrs?|_hours?|_days?|_mins?|_minutes)$", re.I)
TARGET_COL = re.compile(r"(^|_)(sla|target|goal|budget|quota|plan|limit|threshold)(_|$)", re.I)
ID_COL = re.compile(r"(^|_)(id|no|code|ref|key|number)$", re.I)


def col_kind(cn: str, c: dict | None = None) -> str | None:
    """What a number column is, from its name, label and source name: 'rate' (a percent or ratio), 'per' (a rate per
    unit: per hour, per sqm), 'stock' (a level at a point in time), 'target' (a goal per item), 'avg' (already an
    average), 'dur' (a duration), or None (a flow or count that adds up)."""
    c = c or {}
    txt = f"{c.get('from') or ''} {c.get('label') or ''}"
    if c.get("type") == "percent" or RATE_NAME.search(cn) or RATE_ZH.search(txt):
        return "rate"
    if PER_COL.search(cn) or re.search(r"[/每]|人效|坪效|客单价", txt):
        return "per"
    if STOCK_COL.search(cn) or (STOCK_ZH.search(txt) and not FLOW_ZH.search(txt)):
        return "stock"
    if RATE_COL.search(cn):
        return "rate"
    if TARGET_COL.search(cn):
        return "target"
    if AVG_COL.search(cn) or re.search(r"(平均|均值)", txt):
        return "avg"
    if DUR_COL.search(cn) or re.search(r"(时长|天数|小时)", txt):
        return "dur"
    return None


def base_of(kind: str | None) -> str:
    return ("base: the hours, days or area the rate is per (labour hours for lines per hour)" if kind == "per"
            else "base: what the rate is of: orders, headcount, revenue")
PERIOD_COL = re.compile(r"^(week|period|quarter|month|year|date|day|as_of|snapshot)$|(_month|_week|_date|_period)$", re.I)
AGG_OF = r"\b(AVG|SUM|TOTAL)\s*\(\s*(?:DISTINCT\s+)?(?:([A-Za-z_]\w*)\.)?\"?{col}\"?\s*\)"


def exprs(sql: str, col: str) -> list[str]:
    """Every expression the SQL names AS col (in any SELECT or CTE), as written."""
    body = _strip_strings(sql)
    out = []
    for m in re.finditer(r"\bAS\s+\"?" + re.escape(col) + r"\"?(?![\w(])", body, re.I):
        i, depth = m.start() - 1, 0
        while i >= 0:
            ch = body[i]
            if ch == ")":
                depth += 1
            elif ch == "(":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and ch == ",":
                break
            elif depth == 0 and body[i:i + 6].lower() == "select" and (i == 0 or not (body[i - 1].isalnum() or body[i - 1] == "_")):
                i += 5
                break
            i -= 1
        e = re.sub(r"^\s*DISTINCT\s+", "", body[i + 1:m.start()], flags=re.I).strip()
        if e:
            out.append(e)
    return out


def _refs(expr: str) -> set[str]:
    return {m.group(2) for m in re.finditer(r"(?:\b([A-Za-z_]\w*)\.)?\b([A-Za-z_]\w*)\b(?!\s*\()", expr)} - {
        "AS", "as", "CASE", "case", "WHEN", "when", "THEN", "then", "ELSE", "else", "END", "end", "NULL", "null", "AND", "and",
        "OR", "or", "NOT", "not", "IS", "is", "IN", "in", "DISTINCT", "distinct"}


def ratio_like(sql: str, col: str, depth: int = 0) -> bool:
    """A column that is a ratio, rate, average or extreme: it does not add up across rows or filter values."""
    if RATE_COL.search(col) or re.search(r"(avg|average|mean|median|_per_|per_|min_|max_|latest|first_|last_)", col, re.I):
        return True
    for e in exprs(sql, col):
        if "/" in e or re.search(r"\b(AVG|MIN|MAX|MEDIAN)\s*\(|COUNT\s*\(\s*DISTINCT", e, re.I):
            return True
        if depth < 3 and not re.search(r"\b(SUM|TOTAL|COUNT)\s*\(", e, re.I):
            if any(r != col and ratio_like(sql, r, depth + 1) for r in _refs(e)):
                return True
    return False


def additive(sql: str, col: str, depth: int = 0) -> bool:
    """A column built from SUM, TOTAL or COUNT (and sums of those): it adds up across filter values."""
    if ratio_like(sql, col):
        return False
    for e in exprs(sql, col):
        if re.search(r"\b(SUM|TOTAL|COUNT)\s*\(", e, re.I):
            return True
        if depth < 3 and any(r != col and additive(sql, r, depth + 1) for r in _refs(e)):
            return True
    return False


def empty_cols(app: App, tables: list[str], cache: dict) -> set[str]:
    """Columns that have no value in any row of their table (a column the data does not have yet)."""
    out = set()
    for t in tables:
        if ("empty", t) not in cache:
            names = list((app.tables.get(t) or {}).get("columns") or {})
            got = set(names) if not table_rows(app.db, t, cache) else set()
            if names and table_rows(app.db, t, cache):
                c = sqlite3.connect(app.db)
                try:
                    row = c.execute("SELECT " + ", ".join(f'COUNT("{n}")' for n in names) + f' FROM "{t}"').fetchone()
                    got = {n for n, k in zip(names, row) if not k}
                except sqlite3.Error:
                    pass
                finally:
                    c.close()
            cache[("empty", t)] = got
        out |= cache[("empty", t)]
    return out


def compared_to_column(sql: str, p: str, used: list[str], app: App) -> bool:
    """True when :p is matched against a column of a queried table (owner = :owner): an empty result for one value
    is then a real answer, not a table that cannot follow the filter."""
    body = _strip_strings(sql)
    cols = {cn for t in used for cn in ((app.tables.get(t) or {}).get("columns") or {})}
    pat = r"(?:\b[A-Za-z_]\w*\.)?\"?([A-Za-z_]\w*)\"?\s*(?:=|IN\b|LIKE\b|>=|<=|<|>)\s*\(?\s*:" + re.escape(p) + r"\b"
    pat2 = r":" + re.escape(p) + r"\b\s*(?:=|>=|<=|<|>)\s*(?:\b[A-Za-z_]\w*\.)?\"?([A-Za-z_]\w*)"
    hits = [m.group(1) for m in re.finditer(pat, body, re.I)] + [m.group(1) for m in re.finditer(pat2, body, re.I)]
    return any(h in cols for h in hits)


def _segment(body: str, pos: int) -> str:
    """The innermost parenthesised SELECT around pos, with nested parentheses blanked."""
    depth, i = 0, pos
    while i > 0:
        i -= 1
        if body[i] == ")":
            depth += 1
        elif body[i] == "(":
            if depth == 0:
                break
            depth -= 1
    start = i + 1 if i > 0 or body[:1] == "(" else 0
    out, depth = [], 0
    for ch in body[start:]:
        if ch == "(":
            depth += 1
            out.append(" ")
            continue
        if ch == ")":
            if depth == 0:
                break
            depth -= 1
            out.append(" ")
            continue
        out.append(ch if depth == 0 else " ")
    return "".join(out)


DIFF_HOURS = re.compile(r"\(\s*julianday\s*\(\s*(?:\w+\.)?(\w+)\s*\)\s*-\s*julianday\s*\(\s*(?:\w+\.)?(\w+)\s*\)\s*\)\s*\*\s*(24|1440)\b", re.I)


def day_hours(app: App, qn: str, sql: str, used: list[str]) -> list[dict]:
    """Hours or minutes from two date-only columns: the difference is whole days, so a ticket opened and resolved the
    same day reads 0 h and the next day 24 h, and a comparison with an SLA in hours is wrong (round 3)."""
    types = {}
    for t in used:
        for cn, c in ((app.tables.get(t) or {}).get("columns") or {}).items():
            types.setdefault(cn, c.get("type"))
    out = []
    for m in DIFF_HOURS.finditer(_strip_strings(sql)):
        a, b, k = m.group(1), m.group(2), m.group(3)
        if types.get(a) == "date" and types.get(b) == "date":
            unit = "hours" if k == "24" else "minutes"
            out.append(_issue("dayhours", "warn", f"queries.{qn}: (julianday({a}) - julianday({b})) * {k} gives {unit}, but {a} and {b} "
                              f"hold dates without a time, so it is whole days times {k} (same day 0, next day {k}). Count in days, or "
                              f"use a filed {unit} column when the data has one", f"queries.{qn}"))
            break
    return out


def rates_and_stocks(app: App, qn: str, sql: str, used: list[str]) -> list[dict]:
    """A rate added up or averaged over a whole table, a stock added across periods or averaged across categories,
    an average of averages."""
    out, where = [], f"queries.{qn}"
    body = _strip_strings(sql)
    derived = {}            # CTE or subquery columns made from a rate: otif_pct / 100.0 AS otif
    for m in re.finditer(r"\bAS\s+\"?([A-Za-z_]\w*)\"?(?![\w(])", body, re.I):
        name = m.group(1)
        for e in exprs(sql, name):
            if any(col_kind(r) in ("rate", "per") for r in _refs(e)) and not re.search(r"\b(SUM|TOTAL|AVG|COUNT)\s*\(|/\s*NULLIF", e, re.I):
                derived[name] = {"type": "percent"}
    seen = set()
    listed = list((app.queries.get(qn) or {}).get("unweighted") or [])
    meant = set(listed)     # the names in "unweighted": source columns, or output names that stand for them
    for u in listed:
        for e in exprs(sql, u):
            meant |= _refs(e)
    for t in used + ["(derived)"]:
        cols = derived if t == "(derived)" else ((app.tables.get(t) or {}).get("columns") or {})
        tcols = {} if t == "(derived)" else cols
        tdef = {} if t == "(derived)" else (app.tables.get(t) or {})
        periods = [cn for cn, c in tcols.items() if c.get("type") in ("date", "month") or PERIOD_COL.search(cn)]
        cats = [cn for cn, c in tcols.items() if (c.get("type") or "text") == "text" and cn not in periods and not ID_COL.search(cn)
                and cn != tdef.get("key")]
        items = any(ID_COL.search(cn) for cn in tcols)       # one row per ticket or order (not per site or week)
        for cn, c in cols.items():
            if c.get("type") not in ("integer", "number", "money", "percent"):
                continue
            kind = "rate" if t == "(derived)" else col_kind(cn, c)
            for m in re.finditer(AGG_OF.format(col=re.escape(cn)), body, re.I):
                if m.start() in seen:
                    continue
                seen.add(m.start())
                fn = m.group(1).upper()
                if fn == "AVG" and cn in meant and kind != "stock":
                    continue
                grouped = bool(re.search(r"\bGROUP\s+BY\b", _segment(body, m.start()), re.I))
                src = "" if t == "(derived)" else f" of {t}"
                if kind in ("rate", "per"):
                    if fn in ("SUM", "TOTAL"):
                        out.append(_issue("rate", "fail", f"{where}: {fn}({cn}) adds up a rate; rates do not add. Weight it by its base: "
                                                          f"TOTAL(base * {cn}) / NULLIF(TOTAL(base), 0), where {base_of(kind)}", where))
                    elif not grouped:
                        out.append(_issue("rate", "fail", f"{where}: AVG({cn}) over all rows{src} counts a small row as much as a big one. "
                                                          f"Weight it by its base: TOTAL(base * {cn}) / NULLIF(TOTAL(base), 0) ({base_of(kind)}). "
                                                          "If the data has no base for it, keep AVG, list it in the query's "
                                                          f"\"unweighted\": [\"{cn}\"] and say 'average of ...' in its label", where))
                    else:
                        out.append(_issue("rate", "warn", f"{where}: AVG({cn}) inside GROUP BY is right only when each group is one row; "
                                                          f"otherwise weight it: TOTAL(base * {cn}) / NULLIF(TOTAL(base), 0)", where))
                elif kind == "stock":
                    others = body[:m.start()] + body[m.end():]
                    pinned = [pc for pc in periods if re.search(r"\b" + re.escape(pc) + r"\b", others, re.I)]
                    if fn in ("SUM", "TOTAL") and periods and not pinned:
                        out.append(_issue("stock", "fail", f"{where}: {fn}({cn}) adds up {cn}, a level at each {periods[0]}, across every "
                                                           f"{periods[0]}. Take the latest: WHERE {periods[0]} = (SELECT MAX({periods[0]}) FROM {t}), "
                                                           f"or group by {periods[0]}", where))
                    elif fn == "AVG" and not grouped and not periods:
                        out.append(_issue("stock", "fail", f"{where}: AVG({cn}) over the rows of {t} gives the {cn} of an average row. {t} "
                                                           f"has no period, so its rows are categories at one date, and a level adds up across "
                                                           f"categories: TOTAL({cn}). For the size of an average row write TOTAL({cn}) / COUNT(*). "
                                                           "(\"unweighted\" does not apply to a level.)", where))
                    elif fn == "AVG" and not grouped and periods and cats and not pinned:
                        out.append(_issue("stock", "warn", f"{where}: AVG({cn}) over all rows of {t} averages each {cats[0]} and {periods[0]} "
                                                           f"row. For the average total {cn}, add up each {periods[0]} first: SELECT AVG(s) FROM "
                                                           f"(SELECT {periods[0]}, TOTAL({cn}) AS s FROM {t} GROUP BY {periods[0]})", where))
                elif fn == "AVG" and not grouped and (kind == "avg" or (kind == "dur" and not items)):
                    what = "is already an average" if kind == "avg" else f"is a duration per row of {t}, and {t} holds groups, not items"
                    out.append(_issue("average", "warn", f"{where}: AVG({cn}) over all rows{src}: {cn} {what}, so a row of 3 items counts as "
                                                         f"much as a row of 300. Weight it by its count: TOTAL(n * {cn}) / NULLIF(TOTAL(n), 0). "
                                                         f"If the data has no count, list it in \"unweighted\": [\"{cn}\"] and say 'average of ...'",
                                                         where))
    # AVG of a ratio written inline: AVG(1.0 * sales / orders) averages per-row ratios instead of dividing the totals
    for m in re.finditer(r"\bAVG\s*\(", body, re.I):
        depth, i = 1, m.end()
        while i < len(body) and depth:
            depth += {"(": 1, ")": -1}.get(body[i], 0)
            i += 1
        arg, after = body[m.end():i - 1], body[i:i + 80]
        flat = re.sub(r"\([^()]*\)", "", arg)
        if "/" not in flat or re.match(r"\s*OVER\b", after, re.I) or re.search(r"\b(SELECT|CASE)\b", arg, re.I):
            continue
        alias = re.match(r"\s*(?:AS\s+)?\"?([A-Za-z_]\w*)", after)
        if alias and alias.group(1) in listed:
            continue
        if re.search(r"\bGROUP\s+BY\b", _segment(body, m.start()), re.I):
            continue
        num, den = (flat.split("/", 1) + [""])[:2]
        out.append(_issue("rate", "fail", f"{where}: AVG({arg.strip()[:60]}) averages a ratio row by row, so a row with a small "
                                          f"{den.strip()[:30] or 'base'} counts as much as one with a big one. Divide the totals: "
                                          f"TOTAL({num.strip()[:40]}) / NULLIF(TOTAL({den.strip()[:40]}), 0). If the average of the "
                                          "rows is what you mean, name the output in \"unweighted\" and say 'average of ...'", where))
    return out


def _issue(rule, severity, msg, where=""):
    return {"rule": rule, "severity": severity, "msg": msg, "file": where}


def hint(msg: str, app: App) -> str:
    m = msg.lower()
    if "no such column" in m:
        col = msg.split(":")[-1].strip()
        have = {n: list((t.get("columns") or {}).keys()) + ([] if "id" in (t.get("columns") or {}) else ["id"]) for n, t in app.tables.items()}
        return f"{msg}. Columns: " + "; ".join(f"{n}({', '.join(c[:14])})" for n, c in have.items()) + f". Is '{col}' spelled as in the tables?"
    if "ambiguous column" in m:
        return f"{msg}. Two joined tables have this column: write alias.column"
    if "no such table" in m:
        return f"{msg}. Tables: {', '.join(app.tables)} (and _docs, _qa)"
    if "not authorized" in m:
        return f"{msg}. Queries only read: SELECT or WITH, no PRAGMA, ATTACH or writes"
    if "misuse of aggregate" in m:
        return f"{msg}. Conditions on aggregates go in HAVING, not WHERE"
    if "took too long" in m:
        return f"{msg}. Avoid cross joins and correlated subqueries over large tables"
    return msg


def aliases(sql: str, tables: dict) -> dict[str, str]:
    out = {}
    for _kw, name, alias in FROM.findall(_strip_strings(sql)):
        if name in tables:
            out[name] = name
            if alias and alias.lower() not in KEYWORDS:
                out[alias] = name
    return out


def unique(db: Path, table: str, col: str, cache: dict) -> bool | None:
    k = (table, col)
    if k not in cache:
        c = sqlite3.connect(db)
        try:
            n, d = c.execute(f'SELECT COUNT("{col}"), COUNT(DISTINCT "{col}") FROM "{table}"').fetchone()
            cache[k] = n == d
        except sqlite3.Error:
            cache[k] = None
        finally:
            c.close()
    return cache[k]


def unique_cols(db: Path, table: str, cols: set[str], cache: dict) -> bool | None:
    """Rows of table are unique on these columns together (one column: unique())."""
    cols = sorted(cols)
    if len(cols) == 1:
        return unique(db, table, cols[0], cache)
    k = (table, tuple(cols))
    if k not in cache:
        c = sqlite3.connect(db)
        q = ", ".join(f'"{x}"' for x in cols)
        try:
            cache[k] = c.execute(f'SELECT COUNT(*) FROM (SELECT 1 FROM "{table}" GROUP BY {q} HAVING COUNT(*) > 1)').fetchone()[0] == 0
        except sqlite3.Error:
            cache[k] = None
        finally:
            c.close()
    return cache[k]


def pinned(body: str, alias: str) -> set[str]:
    """Columns of alias set equal to another column, a subquery or a constant anywhere in the query (not to a :param,
    which is NULL when its filter is on All)."""
    a = re.escape(alias)
    out = set()
    for m in re.finditer(r"\b" + a + r"\.\"?([A-Za-z_]\w*)\"?\s*=\s*(?!:)([A-Za-z_(0-9'\"])", body):
        out.add(m.group(1))
    for m in re.finditer(r"(?<![:\w])[A-Za-z_]\w*\.\"?[A-Za-z_]\w*\"?\s*=\s*" + a + r"\.\"?([A-Za-z_]\w*)", body):
        out.add(m.group(1))
    return out


def table_rows(db: Path, table: str, cache: dict) -> int:
    if ("#", table) not in cache:
        c = sqlite3.connect(db)
        try:
            cache[("#", table)] = c.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        except sqlite3.Error:
            cache[("#", table)] = 0
        finally:
            c.close()
    return cache[("#", table)]


def samples(app: App, param: str) -> list:
    f = app.filters.get(param) or {}
    try:
        opts = app.options(param)
    except ApiError:
        opts = []
    if opts:
        return opts[:2]
    if f.get("type") == "date":
        return ["2000-01-01"]
    if f.get("type") == "number":
        return [0]
    return []


def run(app: App) -> tuple[list[dict], dict[str, dict]]:
    """(issues, results by query name). Results hold columns and rows with every filter on All."""
    issues, results, cache = [], {}, {}
    for qn, qd in app.queries.items():
        where = f"queries.{qn}"
        sql = qd.get("sql") or ""
        ps = params_of(sql)
        base = base_params(app, ps)
        try:
            res = app.run_sql(sql, base)
        except ApiError as e:
            issues.append(_issue("sql", "fail", f"{where}: {hint(e.msg.replace('query failed: ', ''), app)}", where))
            continue
        results[qn] = res
        al = aliases(sql, app.tables)
        used_tables = sorted(set(al.values()))
        filled = any(table_rows(app.db, t, cache) for t in used_tables) if used_tables else True
        waiting = [t for t in used_tables if not (app.tables.get(t) or {}).get("from") and not table_rows(app.db, t, cache)]
        if not res["rows"] and filled:
            if waiting:     # a table people fill in is empty until they use the app: expected, not a defect
                issues.append(_issue("sql-empty", "info", f"{where}: shows nothing until people add {', '.join(waiting)} records", where))
            else:
                issues.append(_issue("sql-empty", "warn", f"{where}: returns no rows with every filter on All", where))
        for p in ps:
            for v in samples(app, p):
                try:
                    r2 = app.run_sql(sql, {**base, p: app.typed_param(p, v)})
                except ApiError as e:
                    issues.append(_issue("sql", "fail", f"{where}: fails with {p} = {v!r}: {hint(e.msg, app)}", where))
                    break
                if not res["rows"] and r2["rows"]:
                    issues.append(_issue("sql-all", "fail", f"{where}: with filter '{p}' on All it returns nothing, but with {v!r} it returns "
                                                            f"{len(r2['rows'])} row(s); write (:{p} IS NULL OR column = :{p})", where))
                    break
                if res["rows"] and not r2["rows"] and (app.filters.get(p) or {}).get("type", "select") == "select" \
                        and not compared_to_column(sql, p, used_tables, app):
                    issues.append(_issue("sql-filter", "warn", f"{where}: with {p} = {v!r} it returns no rows (it has {len(res['rows'])} on All). "
                                                               f"If its table has no {p}, leave :{p} out of this query and say in the title which "
                                                               "period or slice it shows", where))
                    break
        # many-to-many joins and fan-out
        for a1, c1, a2, c2 in ON.findall(_strip_strings(sql)):
            t1, t2 = al.get(a1), al.get(a2)
            if not t1 or not t2:
                continue
            body0 = _strip_strings(sql)     # other equalities on the same alias narrow the join (ON a.store = b.store AND a.month = p.pm)
            u1 = unique_cols(app.db, t1, {c1} | pinned(body0, a1), cache)
            u2 = unique_cols(app.db, t2, {c2} | pinned(body0, a2), cache)
            pairs = t1 == t2 and re.search(rf"\b(?:{a1}\.(\w+)\s*(?:<|>|<>|!=)\s*{a2}\.\1|{a2}\.(\w+)\s*(?:<|>|<>|!=)\s*{a1}\.\2)\b", body0)
            if u1 is False and u2 is False and not pairs:      # a table against itself with a.id < b.id looks for pairs (two bookings at once), on purpose
                issues.append(_issue("fanout", "fail", f"{where}: joins {t1}.{c1} = {t2}.{c2}, unique on neither side, so rows multiply; "
                                                       "aggregate one side in a subquery first, then join", where))
        body = _strip_strings(sql)
        if re.search(r"\bJOIN\b", body, re.I) and not re.search(r"\b(WHERE|HAVING|LIMIT)\b", body, re.I) and res["rows"]:
            for _f, a, col, out in SUM_AS.findall(body):
                t = al.get(a)
                if not t or out not in res["columns"]:
                    continue
                got = sum(float(r[out]) for r in res["rows"] if isinstance(r.get(out), (int, float)))
                try:
                    base = app.run_sql(f'SELECT TOTAL("{col}") AS s FROM "{t}"', {})["rows"][0]["s"] or 0
                except ApiError:
                    continue
                tol = 1e-6 * max(1.0, abs(base))
                if got > base + tol:
                    issues.append(_issue("fanout", "fail", f"{where}: SUM({a}.{col}) adds up to {got:,.6g} here but {t}.{col} totals {base:,.6g}: "
                                                           "the join repeats rows of " + t + "; aggregate it before joining", where))
                elif got < base - tol:
                    issues.append(_issue("dropped", "warn", f"{where}: SUM({a}.{col}) adds up to {got:,.6g} here but {t}.{col} totals {base:,.6g}: "
                                                            f"the join drops rows of {t} that have no match; use LEFT JOIN if they count", where))
        issues += rates_and_stocks(app, qn, sql, used_tables)
        issues += day_hours(app, qn, sql, used_tables)
        # result columns
        if res["rows"] and filled:
            empty = empty_cols(app, used_tables, cache)
            for col in res["columns"]:
                vals = [r.get(col) for r in res["rows"]]
                if all(v is None for v in vals) and not all(table_rows(app.db, t, cache) == 0 for t in used_tables):
                    src = sorted(({col} | {r for e in exprs(sql, col) for r in _refs(e)}) & empty)
                    if src:
                        issues.append(_issue("sql-null", "info", f"{where}: column '{col}' is empty in every row because {', '.join(src)} has no "
                                                                 "values yet (the data does not have it). Fine for a column people fill in; "
                                                                 "keep it and let the screen show it empty", where))
                    else:
                        issues.append(_issue("sql-null", "fail", f"{where}: column '{col}' is empty (NULL) in every row although its source "
                                                                 "has values; check date formats (dates 'YYYY-MM-DD', months 'YYYY-MM'), join "
                                                                 "keys and the column name", where))
                nums = [v for v in vals if v is not None]
                # a count is whole whatever divides inside its FILTER or CASE (round 3: COUNT(*) FILTER (WHERE h / 24.0 > d))
                if nums and any("/" in e and not re.match(r"\s*COUNT\s*\(", e, re.I) for e in exprs(sql, col)) and all(isinstance(v, int) for v in nums):
                    issues.append(_issue("intdiv", "warn", f"{where}: '{col}' is a whole number in every row; if it is a ratio, SQLite "
                                                           "integer division cut it: write 1.0 * a / b", where))
                if nums and PCT.search(col) and all(isinstance(v, (int, float)) for v in nums) and (min(nums) < -100 or max(nums) > 100.5):
                    issues.append(_issue("pct", "warn", f"{where}: '{col}' looks like a percent but runs from {min(nums):,.4g} to {max(nums):,.4g}", where))
    return issues, results


TOL_ABS, TOL_REL = 0.005, 1e-9


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(TOL_ABS, TOL_REL * max(abs(a), abs(b)))


def _colsum(rows, col):
    vals = [r.get(col) for r in rows]
    nums = [v for v in vals if isinstance(v, (int, float))]
    return sum(nums) if nums else (None if all(v is None for v in vals) else 0)


def base_params(app: App, names: list[str]) -> dict:
    """The values a query runs with when the app opens: every filter on All, except a number filter (a threshold,
    a number of days), which starts at its default."""
    out = {}
    for p in names:
        f = app.filters.get(p) or {}
        out[p] = None
        if f.get("type") == "number" and f.get("default") not in (None, ""):
            try:
                out[p] = app.typed_param(p, f["default"])
            except ApiError:
                pass
    return out


def _param_sets(app: App, names: list[str], cap: int = 4) -> list[dict]:
    """Parameter values to run a reconciliation under: all on All, then each sample of each filter alone."""
    base = base_params(app, names)
    sets = [base]
    for p in names:
        for v in samples(app, p)[:cap]:
            try:
                sets.append({**base, p: app.typed_param(p, v)})
            except ApiError:
                pass
    return sets


def grains(app: App, results: dict[str, dict]) -> list[dict]:
    """Declared grains: table rows and query rows are unique on them (SQLite accepts bare columns outside GROUP BY
    and picks an arbitrary row; a duplicate on the grain is how that shows)."""
    out = []
    for name, t in app.tables.items():
        g = t.get("grain")
        if isinstance(g, list) and g and all(isinstance(x, str) for x in g):
            cols = ", ".join(f'"{x}"' for x in g)
            try:
                dup = app.run_sql(f"SELECT {cols}, COUNT(*) AS n FROM \"{name}\" GROUP BY {cols} HAVING COUNT(*) > 1 LIMIT 3", {})["rows"]
            except ApiError as e:
                out.append(_issue("grain", "fail", f"tables.{name}.grain: {e.msg}", f"tables.{name}"))
                continue
            if dup:
                out.append(_issue("grain", "fail", f"tables.{name}.grain: rows repeat on {', '.join(g)} (e.g. "
                                                   + "; ".join(", ".join(str(r[x]) for x in g) + f" x{r['n']}" for r in dup)
                                                   + "): sums over this table would double count", f"tables.{name}"))
    for qn, qd in app.queries.items():
        g, res = qd.get("grain"), results.get(qn)
        if not isinstance(g, list) or res is None:
            continue
        missing = [x for x in g if x not in res["columns"]]
        if missing:
            out.append(_issue("grain", "fail", f"queries.{qn}.grain: the result has no column {', '.join(missing)}", f"queries.{qn}"))
            continue
        if not g and len(res["rows"]) > 1:
            out.append(_issue("grain", "fail", f"queries.{qn}: grain [] means one row, but it returns {len(res['rows'])}", f"queries.{qn}"))
        keys = [tuple(r.get(x) for x in g) for r in res["rows"]]
        if g and len(set(keys)) < len(keys):
            d = next(k for k in keys if keys.count(k) > 1)
            out.append(_issue("grain", "fail", f"queries.{qn}: rows repeat on its grain {', '.join(g)} ({', '.join(map(str, d))}); "
                                               "a column outside GROUP BY or a fan-out join", f"queries.{qn}"))
        if any(k is None for row in keys for k in row):
            out.append(_issue("grain", "warn", f"queries.{qn}: a grain column is empty in some rows; COALESCE it to a label like '(blank)'", f"queries.{qn}"))
    return out


def reconcile(app: App) -> list[dict]:
    """Declared reconciliations, under All and under each filter value: a breakdown sums to its KPI cell, a bridge
    closes. Then partitions: a KPI under each value of a filter adds back up to the KPI under All."""
    out = []
    for qn, qd in app.queries.items():
        rc = qd.get("reconcile")
        if not isinstance(rc, dict):
            continue
        where = f"queries.{qn}.reconcile"
        ps = sorted(set(params_of(qd["sql"])) | (set(params_of(app.queries[rc["with"]]["sql"])) if rc.get("with") in app.queries else set()))
        for pv in _param_sets(app, ps):
            label = ", ".join(f"{k}={v!r}" for k, v in pv.items() if v is not None) or "every filter on All"
            try:
                rows = app.run_sql(qd["sql"], {k: pv.get(k) for k in params_of(qd["sql"])})["rows"]
            except ApiError as e:
                out.append(_issue("reconcile", "fail", f"{where}: query fails with {label}: {e.msg}", where))
                break
            if rc.get("with"):
                kq = app.queries.get(rc["with"])
                if not kq:
                    out.append(_issue("reconcile", "fail", f"{where}.with: no query '{rc['with']}'", where))
                    break
                krow = (app.run_sql(kq["sql"], {k: pv.get(k) for k in params_of(kq["sql"])})["rows"] or [{}])[0]
                bad = False
                for mine, theirs in (rc.get("cols") or {}).items():
                    a, b = _colsum(rows, mine), krow.get(theirs)
                    if isinstance(b, (int, float)) or b is None:
                        if not _close(a, b) and not (a in (0, None) and b in (0, None)):
                            out.append(_issue("reconcile", "fail", f"{qn}: {mine} sums to {a:,.2f} but {rc['with']}.{theirs} is "
                                                                   f"{(b if b is not None else float('nan')):,.2f} with {label} (fan-out, a dropped key or a filter "
                                                                   "applied to one and not the other)", where))
                            bad = True
                if bad:
                    break
            if rc.get("bridge"):
                ys = [c for c in (rows[0].keys() if rows else []) if isinstance(rows[0].get(c), (int, float))]
                col = rc.get("col") or (ys[-1] if ys else None)
                if col and len(rows) >= 2:
                    vals = [r.get(col) or 0 for r in rows]
                    if not _close(vals[0] + sum(vals[1:-1]), vals[-1]):
                        out.append(_issue("reconcile", "fail", f"{qn}: the bridge does not close with {label}: {vals[0]:,.2f} plus changes "
                                                               f"{sum(vals[1:-1]):,.2f} is not {vals[-1]:,.2f}", where))
                        break
                    bad = False
                    for end, val in (("first", vals[0]), ("last", vals[-1])):
                        ref = rc.get(end)
                        if not ref:
                            continue
                        rq, _, rcol = str(ref).partition(".")
                        if rq not in app.queries or not rcol:
                            out.append(_issue("reconcile", "fail", f"{where}.{end}: '{ref}' is not query.column", where))
                            bad = True
                            continue
                        rrow = (app.run_sql(app.queries[rq]["sql"], {k: pv.get(k) for k in params_of(app.queries[rq]["sql"])})["rows"] or [{}])[0]
                        if rcol not in rrow:
                            out.append(_issue("reconcile", "fail", f"{where}.{end}: query {rq} has no column {rcol}", where))
                            bad = True
                        elif not _close(val, rrow[rcol]):
                            out.append(_issue("reconcile", "fail", f"{qn}: the bridge's {end} step is {val:,.2f} but {ref} is "
                                                                   f"{rrow[rcol] if rrow[rcol] is not None else float('nan'):,.2f} with {label}; "
                                                                   "check the signs (a cost over budget lowers profit) and the period", where))
                            bad = True
                    if bad:
                        break
    # partitions
    for qn, qd in app.queries.items():
        g = qd.get("grain")
        if g != []:
            continue
        ps = params_of(qd["sql"])
        try:
            base = app.run_sql(qd["sql"], {p: None for p in ps})["rows"]
        except ApiError:
            continue
        if not base:
            continue
        for p in ps:
            f = app.filters.get(p) or {}
            if f.get("type", "select") != "select" or f.get("partition") is False or f.get("empty"):
                continue
            try:
                opts = app.options(p)
            except ApiError:
                continue
            if not opts or len(opts) > 40:
                continue
            parts = []
            for v in opts:
                parts.append((app.run_sql(qd["sql"], {**{x: None for x in ps}, p: app.typed_param(p, v)})["rows"] or [{}])[0])
            for col, total in base[0].items():
                if not isinstance(total, (int, float)) or sqlcheck_ratio(col) or not additive(qd["sql"], col):
                    continue
                s = sum(r.get(col) or 0 for r in parts if isinstance(r.get(col), (int, float)))
                if not _close(s, total):
                    sev = "fail" if s > total else "warn"
                    out.append(_issue("partition", sev, f"queries.{qn}.{col}: the {len(opts)} values of filter '{p}' add up to {s:,.2f} but All "
                                                        f"gives {total:,.2f}" + (" (double counted)" if s > total else
                                                                                 " (rows with no value for this filter count only under All)"), f"queries.{qn}"))
    return out


def sqlcheck_ratio(col: str) -> bool:
    return bool(RATIO.search(col) or PCT.search(col) or re.search(r"(month|date|week|year|through|prev_|_prev|_ly|^ly_|target|margin|aov)", col, re.I))


def widgets(spec: dict, results: dict[str, dict]) -> list[dict]:
    """Widgets against the columns and rows their queries really return."""
    out = []
    for si, s in enumerate(spec.get("screens") or []):
        for wi, w in enumerate(s.get("widgets") or []):
            where = f"screens[{si}].widgets[{wi}]"
            typ = w.get("type")
            if typ == "kpis":
                for i, it in enumerate(w.get("items") or []):
                    qn = it.get("query") or w.get("query")
                    res = results.get(qn)
                    if not res:
                        continue
                    for k in ("value", "compare", "target"):
                        if it.get(k) and it[k] not in res["columns"]:
                            out.append(_issue("bind", "fail", f"{where}.items[{i}].{k}: query '{qn}' returns no column '{it[k]}' "
                                                              f"(it returns {', '.join(res['columns'])})", where))
                    if len(res["rows"]) > 1:
                        out.append(_issue("kpi-rows", "warn", f"{where}.items[{i}]: query '{qn}' returns {len(res['rows'])} rows; a figure shows the "
                                                              "first only, so aggregate to one row", where))
                    v = res["rows"][0].get(it.get("value")) if res["rows"] else None
                    if res["rows"] and v is not None and not isinstance(v, (int, float)) and (it.get("format") or "number") != "text":
                        out.append(_issue("bind", "warn", f"{where}.items[{i}]: '{it.get('value')}' is text ({str(v)[:30]!r}), not a number", where))
            if typ in ("chart", "kpis", "text") and w.get("query") in results and results[w["query"]].get("truncated"):
                out.append(_issue("truncated", "fail", f"{where}: query '{w['query']}' returns more than 5,000 rows; a figure is drawn from all "
                                                       "rows or not at all: aggregate in SQL", where))
            if typ in ("chart", "table", "timeline", "calendar", "space") and w.get("query") in results:
                res = results[w["query"]]
                cols = res["columns"]
                need = []
                if typ == "chart":
                    ys = w.get("y") if isinstance(w.get("y"), list) else ([w["y"]] if w.get("y") else [])
                    need = [w.get("x")] + ys + [w.get(k) for k in ("series", "y2", "size", "label", "target") if w.get(k)]
                elif typ == "calendar":
                    need = [w.get("date"), w.get("end"), w.get("title_col") or "title", w.get("color"), (w.get("link") or {}).get("key", "id") if w.get("link") else None]
                elif typ == "space":
                    need = [w.get(k) or k for k in "xywdh"] + [w.get("z"), w.get("label"), w.get("tip"), w.get("color"), w.get("shape"), (w.get("link") or {}).get("key", "id") if w.get("link") else None]
                elif typ == "table":
                    need = [c if isinstance(c, str) else (c or {}).get("key") for c in w.get("columns") or []]
                    if isinstance(w.get("link"), dict):
                        need.append(w["link"].get("key") or "id")
                else:
                    need = [w.get("date") or "date", w.get("title_col") or "title"] + ([w["body"]] if w.get("body") else [])
                missing = [k for k in need if k and k not in cols]
                if missing:
                    out.append(_issue("bind", "fail", f"{where} ({typ}): query '{w['query']}' returns no {', '.join(repr(m) for m in missing)} "
                                                      f"(it returns {', '.join(cols)})", where))
                    continue
                rows = res["rows"]
                if typ == "chart" and rows:
                    kind = w.get("chart")
                    ys = w.get("y") if isinstance(w.get("y"), list) else ([w["y"]] if w.get("y") else [])
                    if kind == "scatter":
                        ys = [w.get("y2") or (ys[0] if ys else None), w.get("x")]
                    for y in [y for y in ys if y]:
                        bad = [r[y] for r in rows if r.get(y) is not None and not isinstance(r[y], (int, float))]
                        if bad:
                            out.append(_issue("bind", "fail", f"{where}: '{y}' must be numbers to chart; it holds {str(bad[0])[:30]!r}", where))
                    xs = [r.get(w.get("x")) for r in rows]
                    if kind in ("bar", "hbar", "donut", "funnel", "line", "area", "waterfall", "bullet") and not w.get("series") and len(set(map(str, xs))) < len(xs):
                        dup = next(str(x) for x in xs if list(map(str, xs)).count(str(x)) > 1)
                        out.append(_issue("grain", "warn", f"{where}: '{dup}' appears more than once on the x axis; the rows are not grouped by "
                                                           f"{w.get('x')} (GROUP BY it, or name a series column)", where))
                    if kind in ("line", "area") and all(isinstance(x, str) and DATEY.match(x) for x in xs if x is not None):
                        seq = [x for x in xs if x is not None]
                        if seq != sorted(seq) and not w.get("series"):
                            out.append(_issue("order", "warn", f"{where}: the time axis is out of order; ORDER BY {w.get('x')}", where))
                    if kind in ("line", "area") and ys and len(rows) >= 4:
                        v0 = [r.get(ys[0]) for r in rows]
                        if v0[0] in (0, None) and any(isinstance(v, (int, float)) and v for v in v0[1:]):
                            out.append(_issue("window", "warn", f"{where}: the line starts at {v0[0]!r} for {rows[0].get(w.get('x'))}; if that period "
                                                                "is before the data begins, start the window at the first period with data", where))
                    if kind == "heatmap" and w.get("y2"):
                        cat = [r.get(w["y2"]) for r in rows if r.get(w["y2"]) is not None]
                        if cat and all(isinstance(v, (int, float)) for v in cat):
                            out.append(_issue("bind", "fail", f"{where}: a heatmap's y2 is its row category (a few names: region, store) and y "
                                                              f"its cell value; '{w['y2']}' holds numbers ({cat[0]!r}). Put the value in y and a "
                                                              "category column in y2", where))
                        elif len(set(map(str, cat))) > 30:
                            out.append(_issue("dense", "warn", f"{where}: {len(set(map(str, cat)))} heatmap rows; keep it to 30 or fewer "
                                                               "(group the tail or filter)", where))
                    if kind == "hbar" and ys and w.get("sort") not in ("desc", "asc"):
                        v = [r.get(ys[0]) for r in rows if isinstance(r.get(ys[0]), (int, float))]
                        if v != sorted(v, reverse=True) and v != sorted(v):
                            out.append(_issue("order", "warn", f"{where}: a ranking reads best sorted; ORDER BY {ys[0]} DESC, or \"sort\": \"desc\" on "
                                                               "the chart (one query can then serve several rankings)", where))
                    if kind in ("bar", "stacked") and len(set(map(str, xs))) > 30:
                        out.append(_issue("dense", "warn", f"{where}: {len(set(map(str, xs)))} categories; use hbar with a LIMIT, or group the tail", where))
                    if kind == "donut" and (len(rows) > 12 or any((r.get(ys[0]) or 0) < 0 for r in rows if ys)):
                        out.append(_issue("dense", "warn", f"{where}: a donut needs a few non-negative parts; use hbar", where))
                if typ == "table" and len(rows) > 500:
                    out.append(_issue("dense", "warn", f"{where}: {len(rows)} rows; add a LIMIT or a filter (the table shows 500)", where))
            from .spec import BIND, texts
            for path, txt in texts(w):
                for qn, col, _f in BIND.findall(txt):
                    res = results.get(qn)
                    if res and col not in res["columns"]:
                        out.append(_issue("bind", "fail", f"{where}.{path}: query '{qn}' returns no column '{col}' (it returns {', '.join(res['columns'])})", where))
    return out


def declared(app: App) -> list[dict]:
    out = []
    for i, c in enumerate(app.spec.get("checks") or []):
        where = f"checks[{i}]"
        about = (c or {}).get("about") or "check"
        try:
            res = app.run_sql(c["sql"], {})
        except (ApiError, KeyError, TypeError) as e:
            out.append(_issue("check", "fail", f"{where} ({about}): does not run: {getattr(e, 'msg', e)}", where))
            continue
        v = next(iter(res["rows"][0].values()), None) if res["rows"] else None
        if not v:
            out.append(_issue("check", "fail", f"{where} ({about}): returned {v!r}, not 1; the figures disagree", where))
    return out
