"""The floor: an app.json written by rules, for when there is no Cursor key or Cursor does not answer.

Every table the user gave becomes a table and a records screen. The overview counts rows, totals the columns
that add up (money and quantities, never rates, ages or probabilities), draws a monthly trend on a month spine
when a date column exists and ranks the first short category; each breakdown is tied to its total by a
reconcile and a check. Documents become a docs screen, Q/A lines a quiz. For a tracker or CRM the main table is
the one with a status, an owner and a due date (not the longest one). Tables like it are editable, get a board, filters
by owner and status, and the overview says what is open, overdue and due next. The spec goes through the same checks
as a model's, so the floor is never worse than "correct and plain".
"""
from __future__ import annotations

import re

from . import spec as SP

ADDITIVE = re.compile(r"amount|revenue|sales|cost|price|value|budget|actual|spend|income|profit|ebitda|quota|pipeline|"
                      r"units|qty|quantity|orders|hours|leavers|hires|volume|count|total|shipped|picked|"
                      r"金额|收入|成本|销售|数量|预算|实际", re.I)
STOCK = re.compile(r"headcount|backlog|balance|cash|inventory|stock|open_|on_hand|人数|余额|库存", re.I)   # a level, not a flow: never summed
NOT_ADDITIVE = re.compile(r"_?(pct|percent|rate|ratio|share|margin|prob|probability|age|days|score|avg|average|index|id|year|"
                          r"month|week|rank|lat|lon|latitude|longitude|lph|_h)$|^(age|score|rate|id|avg|average|mean)(_|$)|率|占比|平均", re.I)
PERIOD = re.compile(r"^(week|period|quarter|year|month|date|day|fiscal_\w+|周|月份?|季度|年份?)$", re.I)
CODE = re.compile(r"(^|_)(id|code|no|num|number|ref|key|uuid)$", re.I)       # an identifier, not a name to show
STATUS = re.compile(r"status|stage|state|priority|phase|step|状态|阶段|优先", re.I)
OWNER = re.compile(r"owner|assignee|responsible|in charge|责任人|负责人|跟进人|处理人|经办人", re.I)
DUE = re.compile(r"\bdue|_due|deadline|target.?date|截止|到期|期限|计划完成", re.I)
CLOSED = re.compile(r"^(done|closed|complete[d]?|resolved|finished|cancel+ed|dropped|won|lost|closed won|closed lost|已?关闭|已?完成|已解决|已取消|已结束|取消|办结|已办结)$", re.I)
FIRST = re.compile(r"^(to.?do|new|open|not started|backlog|lead|未开始|待办|待处理|新建|未处理)$", re.I)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
MONTH = re.compile(r"^\d{4}-\d{2}$")
WORDS = {
    "en": {"overview": "Overview", "rows": "Rows", "by_month": "{m} by month", "by": "{m} by {c}", "records": "Records",
           "docs": "Documents", "quiz": "Quiz", "board": "Board", "count": "Rows", "about_rows": "All rows of {t}",
           "about_month": "{m} per month from the first to the last month in the data; empty months as zero; rows without a date left out",
           "about_by": "{m} per {c}; blanks shown as (blank)", "check_by": "{m} by {c} adds up to the total",
           "open": "Open", "overdue": "Overdue", "soon": "Due in the next 7 days", "late": "Days late", "open_list": "{t}: open first, by due date",
           "about_state": "{t}: open, overdue and due in the next 7 days, as of today", "about_open": "{t} with a due date, open rows first, oldest due date first; days late only for open rows"},
    "zh": {"overview": "总览", "rows": "记录数", "by_month": "按月{m}", "by": "按{c}的{m}", "records": "记录",
           "docs": "文档", "quiz": "测验", "board": "看板", "count": "记录数", "about_rows": "{t} 的全部记录",
           "about_month": "从数据的第一个月到最后一个月，每月{m}；空月为零；没有日期的记录不计",
           "about_by": "每个{c}的{m}；空值显示为 (blank)", "check_by": "按{c}的{m}合计等于总数",
           "open": "未完成", "overdue": "已逾期", "soon": "未来 7 天到期", "late": "逾期天数", "open_list": "{t}：未完成在前，按截止日期",
           "about_state": "{t}：截至今天未完成、已逾期、未来 7 天到期的数量", "about_open": "有截止日期的{t}，未完成在前，截止日期最早的在前；只有未完成的才计算逾期天数"},
}


def ident(s: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", (s or "").lower()).strip("_") or "t"
    if not re.match(r"[a-z_]", base):
        base = "t_" + base
    base = base[:50]
    if base in SP.RESERVED or base.startswith("sqlite_"):
        base = "t_" + base
    out, i = base, 2
    while out in taken:
        out, i = f"{base}_{i}", i + 1
    taken.add(out)
    return out


def col_type(c: dict, rows: list[dict]) -> str:
    vals = [r.get(c["key"]) for r in rows if r.get(c["key"]) not in (None, "")]
    name = f"{c['key']} {c.get('label') or ''}"
    if c.get("type") == "number":
        if ADDITIVE.search(name) and re.search(r"amount|revenue|sales|cost|price|value|budget|actual|spend|income|profit|ebitda|cash|quota|pipeline|金额|收入|成本|预算", name, re.I):
            return "money"
        return "integer" if vals and all(float(v).is_integer() for v in vals if isinstance(v, (int, float))) else "number"
    if c.get("type") == "date":
        return "month" if vals and all(MONTH.match(str(v)) for v in vals) else "date"
    if re.search(r"e-?mail|邮箱", name, re.I) or (vals and all(EMAIL.match(str(v)) for v in vals[:50])):
        return "email"
    if re.search(r"phone|mobile|tel\b|电话|手机", name, re.I):
        return "phone"
    return "text"


def says(rx: re.Pattern, cn: str, c: dict) -> bool:
    """The column's name or its header says it: a Chinese header has a made-up ASCII name (t_3), so the name is not enough."""
    head = re.sub(r"\s*[（(][^（()）]*[)）]\s*$", "", str(c.get("label") or c.get("from") or ""))
    return bool(rx.search(cn) or rx.search(head))


def additive(cn: str, c: dict) -> bool:
    return (c["type"] in ("money", "integer", "number") and not says(NOT_ADDITIVE, cn, c) and not says(STOCK, cn, c)
            and (c["type"] == "money" or says(ADDITIVE, cn, c)))


def roles(ds: dict) -> dict:
    """{status, owner, due: column key} of a table of items: what makes it something to track."""
    out: dict = {}
    for c in ds["columns"]:
        name = f"{c['key']} {c.get('label') or ''}"
        vals = {str(r.get(c["key"])) for r in ds["rows"] if r.get(c["key"]) not in (None, "")}
        if c.get("type") == "date" and DUE.search(name):
            out.setdefault("due", c["key"])
        elif c.get("type") not in ("date", "number") and OWNER.search(name):
            out.setdefault("owner", c["key"])
        elif c.get("type") not in ("date", "number") and re.search(r"status|stage|state|状态|阶段", name, re.I) and 2 <= len(vals) <= 12:
            out.setdefault("status", c["key"])
    return out


def main_set(sets: list[dict], kind: str | None) -> dict | None:
    """The table the app is about: for a tracker or CRM the one whose rows are items, else the longest."""
    if not sets:
        return None
    if SP.kind_of(kind) not in ("tracker", "crm"):
        return max(sets, key=lambda ds: len(ds["rows"]))
    weight = {"status": 4, "due": 2, "owner": 1}
    return max(sets, key=lambda ds: (sum(weight[k] for k in roles(ds)), len(ds["rows"])))


def table_label(ds: dict, sets: list[dict]) -> str:
    """The file's name; with the sheet only when the file gave more than one table."""
    label = re.sub(r"\.(csv|tsv|xlsx|xlsm|json)$", "", ds.get("label") or ds["name"], flags=re.I)
    if ds.get("sheet") and ds.get("file") and sum(x.get("file") == ds["file"] for x in sets) == 1:
        label = re.sub(r"\.(xlsx|xlsm)$", "", ds["file"], flags=re.I)
    return label.replace("_", " ")[:60]


def spec(o: dict, sets: list[dict], docs: list[dict] | None = None, qa: list[dict] | None = None) -> dict:
    """o: kind, lang, title, purpose. sets: the tidy datasets. docs, qa: what the studio extracted from the files."""
    kind = SP.kind_of(o.get("kind"))
    lang = "zh" if o.get("lang") == "zh" else "en"
    w = WORDS[lang]
    taken: set[str] = set()
    tables: dict = {}
    queries: dict = {}
    checks: list = []
    screens: list = []
    names: dict[str, str] = {}
    editable = kind in ("tracker", "crm")
    tidy = [ds for ds in sets if not ds.get("grid") and ds.get("rows")][:8]
    main = main_set(tidy, kind)["name"] if tidy else None
    if editable:     # the table the app is about comes first
        tidy.sort(key=lambda ds: ds["name"] != main)
    role: dict[str, dict] = {}
    for ds in tidy:
        tn = ident(ds["name"], taken)
        names[ds["name"]] = tn
        cols, ctaken = {}, {"id"} if any(c["key"] != "id" for c in ds["columns"]) else set()
        what = {v: k for k, v in (roles(ds) if editable else {}).items()}
        items = editable and (ds["name"] == main or len(what) >= 2)
        role[ds["name"]] = {}
        for c in ds["columns"][:40]:
            want = what.get(c["key"])     # one name in every table, so one filter works on all of them
            cn = want if want and want not in ctaken and want not in {x["key"] for x in ds["columns"]} else c["key"] if SP.IDENT.match(c["key"]) and c["key"] not in ctaken else ident(c["key"], ctaken)
            ctaken.add(cn)
            if want:
                role[ds["name"]][want] = cn
            col = {"type": col_type(c, ds["rows"]), "label": (c.get("label") or c["key"]).replace("_", " ")[:60]}
            col["label"] = col["label"][:1].upper() + col["label"][1:]
            if cn != c["key"]:
                col["from"] = c["key"]
            cols[cn] = col
        if any(cn == "id" for cn in cols) and len({r.get("id") for r in ds["rows"]}) != len(ds["rows"]):
            cols["row_id"] = cols.pop("id")
            cols["row_id"].setdefault("from", "id")
        t = {"label": table_label(ds, sets), "from": ds["name"], "columns": cols}
        text_cols = sorted((cn for cn, c in cols.items() if c["type"] == "text"),
                           key=lambda cn: (cn in role[ds["name"]].values(), says(CODE, cn, cols[cn]) or cols[cn]["label"] in ("编号", "序号", "单号")))
        if text_cols:
            t["title"] = text_cols[0]
        if items:
            t["edit"] = True
            one = re.sub(r"(清单|列表|台账|登记表|表)$", "", t["label"])
            if lang == "zh" and one and one != t["label"]:
                t["label_one"] = one
            if text_cols:
                cols[text_cols[0]]["required"] = True
            for cn, c in cols.items():
                src = c.get("from") or cn
                opts = sorted({str(r.get(src)) for r in ds["rows"] if r.get(src) not in (None, "")},
                              key=lambda v: (2 if CLOSED.match(v) else 0 if FIRST.match(v) else 1, v))
                if c["type"] == "text" and (says(STATUS, cn, c) or c["label"] in ("级别", "等级")) and 2 <= len(opts) <= 12:
                    c["options"] = opts
                    if cn == role[ds["name"]].get("status"):      # a new row stands in the first lane of the board
                        c["default"] = opts[0]
        tables[tn] = t

    overview = []
    if main:
        tn = names[main]
        t = tables[tn]
        cols = t["columns"]
        measures = [cn for cn, c in cols.items() if additive(cn, c)][:3]
        sel = ", ".join(["COUNT(*) AS row_count"] + [f'TOTAL("{m}") AS "{m}"' for m in measures])
        ro = role[main]
        flt = _where(ro)     # every figure on the overview follows the owner and status filters
        queries["totals"] = {"about": w["about_rows"].format(t=t["label"]), "grain": [], "sql": f'SELECT {sel} FROM "{tn}"' + (f" WHERE 1 = 1{flt}" if flt else "")}
        fmt = lambda m: "money" if cols[m]["type"] == "money" and not SP.UNIT_WORD.search(cols[m]["label"]) else "number"
        kpis = [{"label": w["rows"], "query": "totals", "value": "row_count", "format": "int"}]
        kpis += [{"label": cols[m]["label"], "query": "totals", "value": m, "format": fmt(m)} for m in measures]
        if ro.get("status") or ro.get("due"):
            state, table = _open_items(tn, t, ro, w)
            queries["state"] = state
            kpis[:0] = [{"label": w[k], "query": "state", "value": v, "format": "int", **({"good": "down"} if k == "overdue" else {})}
                        for k, v in (("open", "open_items"), ("overdue", "overdue"), ("soon", "due_soon")) if f" AS {v}" in state["sql"]]
        overview.append({"type": "kpis", "items": kpis})
        if ro.get("due"):
            queries["by_due"] = table["query"]
            overview.append(table["widget"])
        m0 = measures[0] if measures else None
        mlabel = cols[m0]["label"] if m0 else w["count"]
        mfmt = fmt(m0) if m0 else "int"
        val = f'TOTAL("{m0}")' if m0 else "COUNT(*)"
        vname = m0 or "row_count"
        dcol = next((cn for cn, c in cols.items() if c["type"] in ("date", "month")), None)
        if dcol and dcol != ro.get("due"):      # a trend of due dates says nothing the open list does not
            queries["by_month"] = {"about": w["about_month"].format(m=mlabel), "grain": ["month"], "sql": (
                f'WITH RECURSIVE b AS (SELECT MIN(substr("{dcol}", 1, 7)) AS lo, MAX(substr("{dcol}", 1, 7)) AS hi FROM "{tn}" '
                f'WHERE "{dcol}" IS NOT NULL), spine(month, i) AS (SELECT lo, 0 FROM b WHERE lo IS NOT NULL UNION ALL '
                f"SELECT strftime('%Y-%m', date(month || '-01', '+1 month')), i + 1 FROM spine, b WHERE month < b.hi AND i < 119), "
                f'a AS (SELECT substr("{dcol}", 1, 7) AS month, {val} AS v FROM "{tn}" WHERE "{dcol}" IS NOT NULL{flt} GROUP BY 1) '
                f'SELECT s.month AS month, COALESCE(a.v, 0) AS "{vname}" FROM spine s LEFT JOIN a ON a.month = s.month ORDER BY s.month')}
            overview.append({"type": "chart", "chart": "line" if m0 else "bar", "title": w["by_month"].format(m=mlabel),
                             "query": "by_month", "x": "month", "y": [vname], "format": mfmt})
        pcol = None if dcol else next((cn for cn, c in cols.items() if c["type"] == "text" and says(PERIOD, cn, c)), None)
        if pcol:
            queries["by_period"] = {"about": f"{mlabel} per {cols[pcol]['label'].lower()} in the order of the file", "grain": [pcol],
                                    "sql": f'SELECT "{pcol}" AS "{pcol}", {val} AS "{vname}" FROM "{tn}" WHERE "{pcol}" IS NOT NULL{flt} '
                                           f'GROUP BY 1 ORDER BY MIN(rowid)'}
            overview.append({"type": "chart", "chart": "line" if m0 else "bar", "title": w["by"].format(m=mlabel, c=cols[pcol]["label"]),
                             "query": "by_period", "x": pcol, "y": [vname], "format": mfmt})
        if dcol:
            bad = (f'date("{dcol}") IS NOT "{dcol}"' if cols[dcol]["type"] == "date"
                   else f'"{dcol}" NOT GLOB \'[0-9][0-9][0-9][0-9]-[0-1][0-9]\'')
            checks.append({"about": f"every {cols[dcol]['label'].lower()} is a real date in ISO form",
                           "sql": f'SELECT COUNT(*) = 0 AS ok FROM "{tn}" WHERE "{dcol}" IS NOT NULL AND {bad}'})
        made = 0
        for cn, c in sorted(cols.items(), key=lambda kv: [ro.get("status"), ro.get("owner")].index(kv[0]) if kv[0] in (ro.get("status"), ro.get("owner")) else 2):
            if c["type"] != "text" or made >= 2 or says(PERIOD, cn, c) or not 2 <= _distinct(main, c, cn, tidy) <= 12:
                continue
            qn = f"by_{cn}"[:60]
            queries[qn] = {"about": w["about_by"].format(m=mlabel, c=c["label"]), "grain": [cn],
                           "reconcile": {"with": "totals", "cols": {vname: vname}},
                           "sql": f'SELECT COALESCE("{cn}", \'(blank)\') AS "{cn}", {val} AS "{vname}" FROM "{tn}"{" WHERE 1 = 1" + flt if flt else ""} GROUP BY 1 ORDER BY 2 DESC'}
            overview.append({"type": "chart", "chart": "hbar", "title": w["by"].format(m=mlabel, c=c["label"]),
                             "query": qn, "x": cn, "y": [vname], "format": mfmt})
            checks.append({"about": w["check_by"].format(m=mlabel, c=c["label"]),
                           "sql": f'SELECT ABS((SELECT TOTAL(v) FROM (SELECT {val} AS v FROM "{tn}" GROUP BY "{cn}")) - '
                                  f'(SELECT {val} FROM "{tn}")) < 0.005 AS ok'})
            made += 1
        if editable:
            st = ro.get("status") or next((cn for cn, c in cols.items() if c.get("options") and says(STATUS, cn, c)), None)
            if st:
                card = [ro[k] for k in ("owner", "due") if ro.get(k)]
                screens.append({"id": "board", "title": w["board"], "widgets": [{"type": "board", "table": tn, "group": st, **({"card": card} if card else {})}]})
    if overview:
        screens.insert(0, {"id": "overview", "title": w["overview"], "widgets": overview})
    for ds in tidy:
        tn = names[ds["name"]]
        screens.append({"id": ident(tn, {s["id"] for s in screens}), "title": tables[tn]["label"][:40],
                        "widgets": [{"type": "records", "table": tn}]})
    if docs:
        screens.insert(0 if kind == "handbook" or not tidy else len(screens), {"id": "docs", "title": w["docs"], "widgets": [{"type": "docs"}]})
    if qa:
        screens.insert(0 if kind == "quiz" else len(screens), {"id": "quiz", "title": w["quiz"], "widgets": [{"type": "quiz"}]})
    if not tables:                    # the runtime needs a table: a notes table people fill
        tables["notes"] = {"label": "Notes" if lang == "en" else "笔记", "edit": True, "title": "title",
                           "columns": {"title": {"type": "text", "label": "Title" if lang == "en" else "标题", "required": True},
                                       "body": {"type": "text", "label": "Text" if lang == "en" else "内容", "long": True}}}
        screens.append({"id": "notes", "title": tables["notes"]["label"], "widgets": [{"type": "records", "table": "notes"}]})
    return {"version": 1,
            "app": {"title": (o.get("title") or "App")[:60], "kind": kind, "lang": lang,
                    "purpose": (o.get("purpose") or "")[:300] or ("Built by rules from your files." if lang == "en" else "按规则从你的文件生成。")},
            "tables": tables, "queries": queries, "filters": _filters(tables, role, names, main) if editable and main else [], "screens": screens[:SP.MAX["screens"]], "checks": checks}


def _is_open(ro: dict, t: dict) -> str:
    """SQL: the row is not finished. A table without a status has only open rows as far as the file says."""
    st = ro.get("status")
    done = [v for v in (t["columns"][st].get("options") or []) if CLOSED.match(v)] if st else []
    inside = ", ".join("'" + v.replace("'", "''") + "'" for v in done)
    return f'COALESCE("{st}", \'\') NOT IN ({inside})' if done else "1 = 1"


def _where(ro: dict) -> str:
    return "".join(f' AND (:{k} IS NULL OR "{ro[k]}" = :{k})' for k in ("owner", "status") if ro.get(k))


def _open_items(tn: str, t: dict, ro: dict, w: dict) -> tuple[dict, dict]:
    """The state query (open, overdue, due soon) and the list by due date, open rows first. The list keeps finished
    rows: an owner or a status with nothing open still shows its rows."""
    is_open, due, name = _is_open(ro, t), ro.get("due"), t["label"]
    cols = [f"COUNT(*) FILTER (WHERE {is_open}) AS open_items"]
    if due:
        cols += [f'COUNT(*) FILTER (WHERE {is_open} AND "{due}" < date(\'now\')) AS overdue',
                 f'COUNT(*) FILTER (WHERE {is_open} AND "{due}" >= date(\'now\') AND "{due}" <= date(\'now\', \'+7 day\')) AS due_soon']
    state = {"about": w["about_state"].format(t=name), "grain": [], "sql": f'SELECT {", ".join(cols)} FROM "{tn}" WHERE 1 = 1{_where(ro)}'}
    if not due:
        return state, {}
    show = [cn for cn, c in t["columns"].items() if not c.get("long")][:7]
    if due not in show:
        show = show[:6] + [due]
    sel = ", ".join(f'"{cn}"' for cn in show)
    late = f'CASE WHEN {is_open} AND "{due}" < date(\'now\') THEN CAST(julianday(date(\'now\')) - julianday("{due}") AS INTEGER) END AS days_late'
    q = {"about": w["about_open"].format(t=name),
         "sql": f'SELECT id AS row_key, {sel}, {late} FROM "{tn}" WHERE "{due}" IS NOT NULL{_where(ro)} ORDER BY CASE WHEN {is_open} THEN 0 ELSE 1 END, "{due}", id'}
    return state, {"query": q, "widget": {"type": "table", "title": w["open_list"].format(t=name), "query": "by_due",
                                          "columns": [*show, {"key": "days_late", "label": w["late"], "format": "int"}],
                                          "labels": {cn: t["columns"][cn]["label"] for cn in show}, "link": {"table": tn, "key": "row_key"}}}


def _filters(tables: dict, role: dict, names: dict, main: str) -> list[dict]:
    out = []
    for k in ("owner", "status"):
        cn = role[main].get(k)
        if cn:
            tn = names[main]
            out.append({"param": k, "label": tables[tn]["columns"][cn]["label"], "type": "select", "column": cn,
                        "options_sql": f'SELECT DISTINCT "{cn}" FROM "{tn}" WHERE "{cn}" <> \'\' ORDER BY 1'})
    return out


def _distinct(main: str, c: dict, cn: str, tidy: list[dict]) -> int:
    ds = next(d for d in tidy if d["name"] == main)
    src = c.get("from") or cn
    return len({r.get(src) for r in ds["rows"] if r.get(src) not in (None, "")})
