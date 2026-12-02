"""The floor: an app.json written by rules, for when there is no Cursor key or Cursor does not answer.

Every table the user gave becomes a table and a records screen. The overview counts rows, totals the columns
that add up (money and quantities, never rates, ages or probabilities), draws a monthly trend on a month spine
when a date column exists and ranks the first short category; each breakdown is tied to its total by a
reconcile and a check. Documents become a docs screen, Q/A lines a quiz. For a tracker or CRM the main table
is editable, its status column gets options from the data and a board. The spec goes through the same checks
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
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
MONTH = re.compile(r"^\d{4}-\d{2}$")
WORDS = {
    "en": {"overview": "Overview", "rows": "Rows", "by_month": "{m} by month", "by": "{m} by {c}", "records": "Records",
           "docs": "Documents", "quiz": "Quiz", "board": "Board", "count": "Rows", "about_rows": "All rows of {t}",
           "about_month": "{m} per month from the first to the last month in the data; empty months as zero; rows without a date left out",
           "about_by": "{m} per {c}; blanks shown as (blank)", "check_by": "{m} by {c} adds up to the total"},
    "zh": {"overview": "总览", "rows": "记录数", "by_month": "按月{m}", "by": "按{c}的{m}", "records": "记录",
           "docs": "文档", "quiz": "测验", "board": "看板", "count": "记录数", "about_rows": "{t} 的全部记录",
           "about_month": "从数据的第一个月到最后一个月，每月{m}；空月为零；没有日期的记录不计",
           "about_by": "每个{c}的{m}；空值显示为 (blank)", "check_by": "按{c}的{m}合计等于总数"},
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


def additive(cn: str, c: dict) -> bool:
    return (c["type"] in ("money", "integer", "number") and not NOT_ADDITIVE.search(cn) and not STOCK.search(cn)
            and (c["type"] == "money" or bool(ADDITIVE.search(cn))))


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
    main = max(tidy, key=lambda ds: len(ds["rows"]))["name"] if tidy else None
    for ds in tidy:
        tn = ident(ds["name"], taken)
        names[ds["name"]] = tn
        cols, ctaken = {}, {"id"} if any(c["key"] != "id" for c in ds["columns"]) else set()
        for c in ds["columns"][:40]:
            cn = c["key"] if SP.IDENT.match(c["key"]) and c["key"] not in ctaken else ident(c["key"], ctaken)
            ctaken.add(cn)
            col = {"type": col_type(c, ds["rows"]), "label": (c.get("label") or c["key"]).replace("_", " ")[:60]}
            col["label"] = col["label"][:1].upper() + col["label"][1:]
            if cn != c["key"]:
                col["from"] = c["key"]
            cols[cn] = col
        if any(cn == "id" for cn in cols) and len({r.get("id") for r in ds["rows"]}) != len(ds["rows"]):
            cols["row_id"] = cols.pop("id")
            cols["row_id"].setdefault("from", "id")
        t = {"label": re.sub(r"\.(csv|tsv|xlsx|xlsm|json)$", "", ds.get("label") or ds["name"], flags=re.I).replace("_", " ")[:60],
             "from": ds["name"], "columns": cols}
        text_cols = sorted((cn for cn, c in cols.items() if c["type"] == "text"), key=lambda cn: bool(CODE.search(cn)))
        if text_cols:
            t["title"] = text_cols[0]
        if editable and ds["name"] == main:
            t["edit"] = True
            if text_cols:
                cols[text_cols[0]]["required"] = True
            for cn, c in cols.items():
                src = c.get("from") or cn
                opts = sorted({str(r.get(src)) for r in ds["rows"] if r.get(src) not in (None, "")})
                if c["type"] == "text" and STATUS.search(cn) and 2 <= len(opts) <= 12:
                    c["options"] = opts
        tables[tn] = t

    overview = []
    if main:
        tn = names[main]
        t = tables[tn]
        cols = t["columns"]
        measures = [cn for cn, c in cols.items() if additive(cn, c)][:3]
        sel = ", ".join(["COUNT(*) AS row_count"] + [f'TOTAL("{m}") AS "{m}"' for m in measures])
        queries["totals"] = {"about": w["about_rows"].format(t=t["label"]), "grain": [], "sql": f'SELECT {sel} FROM "{tn}"'}
        items = [{"label": w["rows"], "query": "totals", "value": "row_count", "format": "int"}]
        items += [{"label": cols[m]["label"], "query": "totals", "value": m, "format": "money" if cols[m]["type"] == "money" else "number"}
                  for m in measures]
        overview.append({"type": "kpis", "items": items})
        m0 = measures[0] if measures else None
        mlabel = cols[m0]["label"] if m0 else w["count"]
        mfmt = ("money" if cols[m0]["type"] == "money" else "number") if m0 else "int"
        val = f'TOTAL("{m0}")' if m0 else "COUNT(*)"
        vname = m0 or "row_count"
        dcol = next((cn for cn, c in cols.items() if c["type"] in ("date", "month")), None)
        if dcol:
            queries["by_month"] = {"about": w["about_month"].format(m=mlabel), "grain": ["month"], "sql": (
                f'WITH RECURSIVE b AS (SELECT MIN(substr("{dcol}", 1, 7)) AS lo, MAX(substr("{dcol}", 1, 7)) AS hi FROM "{tn}" '
                f'WHERE "{dcol}" IS NOT NULL), spine(month, i) AS (SELECT lo, 0 FROM b WHERE lo IS NOT NULL UNION ALL '
                f"SELECT strftime('%Y-%m', date(month || '-01', '+1 month')), i + 1 FROM spine, b WHERE month < b.hi AND i < 119), "
                f'a AS (SELECT substr("{dcol}", 1, 7) AS month, {val} AS v FROM "{tn}" WHERE "{dcol}" IS NOT NULL GROUP BY 1) '
                f'SELECT s.month AS month, COALESCE(a.v, 0) AS "{vname}" FROM spine s LEFT JOIN a ON a.month = s.month ORDER BY s.month')}
            overview.append({"type": "chart", "chart": "line" if m0 else "bar", "title": w["by_month"].format(m=mlabel),
                             "query": "by_month", "x": "month", "y": [vname], "format": mfmt})
        pcol = None if dcol else next((cn for cn, c in cols.items() if c["type"] == "text" and PERIOD.match(cn)), None)
        if pcol:
            queries["by_period"] = {"about": f"{mlabel} per {cols[pcol]['label'].lower()} in the order of the file", "grain": [pcol],
                                    "sql": f'SELECT "{pcol}" AS "{pcol}", {val} AS "{vname}" FROM "{tn}" WHERE "{pcol}" IS NOT NULL '
                                           f'GROUP BY 1 ORDER BY MIN(rowid)'}
            overview.append({"type": "chart", "chart": "line" if m0 else "bar", "title": w["by"].format(m=mlabel, c=cols[pcol]["label"]),
                             "query": "by_period", "x": pcol, "y": [vname], "format": mfmt})
        if dcol:
            bad = (f'date("{dcol}") IS NOT "{dcol}"' if cols[dcol]["type"] == "date"
                   else f'"{dcol}" NOT GLOB \'[0-9][0-9][0-9][0-9]-[0-1][0-9]\'')
            checks.append({"about": f"every {cols[dcol]['label'].lower()} is a real date in ISO form",
                           "sql": f'SELECT COUNT(*) = 0 AS ok FROM "{tn}" WHERE "{dcol}" IS NOT NULL AND {bad}'})
        made = 0
        for cn, c in cols.items():
            if c["type"] != "text" or made >= 2 or PERIOD.match(cn) or not 2 <= _distinct(main, c, cn, tidy) <= 12:
                continue
            qn = f"by_{cn}"[:60]
            queries[qn] = {"about": w["about_by"].format(m=mlabel, c=c["label"]), "grain": [cn],
                           "reconcile": {"with": "totals", "cols": {vname: vname}},
                           "sql": f'SELECT COALESCE("{cn}", \'(blank)\') AS "{cn}", {val} AS "{vname}" FROM "{tn}" GROUP BY 1 ORDER BY 2 DESC'}
            overview.append({"type": "chart", "chart": "hbar", "title": w["by"].format(m=mlabel, c=c["label"]),
                             "query": qn, "x": cn, "y": [vname], "format": mfmt})
            checks.append({"about": w["check_by"].format(m=mlabel, c=c["label"]),
                           "sql": f'SELECT ABS((SELECT TOTAL(v) FROM (SELECT {val} AS v FROM "{tn}" GROUP BY "{cn}")) - '
                                  f'(SELECT {val} FROM "{tn}")) < 0.005 AS ok'})
            made += 1
        if editable:
            st = next((cn for cn, c in cols.items() if c.get("options") and STATUS.search(cn)), None)
            if st:
                screens.append({"id": "board", "title": w["board"], "widgets": [{"type": "board", "table": tn, "group": st}]})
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
            "tables": tables, "queries": queries, "filters": [], "screens": screens[:SP.MAX["screens"]], "checks": checks}


def _distinct(main: str, c: dict, cn: str, tidy: list[dict]) -> int:
    ds = next(d for d in tidy if d["name"] == main)
    src = c.get("from") or cn
    return len({r.get(src) for r in ds["rows"] if r.get(src) not in (None, "")})
