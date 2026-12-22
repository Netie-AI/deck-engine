"""The app spec (app.json): what a model writes for a full-stack app, and its structural check.

A spec names tables (from the user's datasets, or new empty ones the app fills), read-only SQL queries over
them, filters, and screens of widgets. The runtime (app_studio/runtime/) turns it into a working app; the
studio (stack.py, sqlcheck.py) builds app.db and checks everything before it ships.

    {"version": 1,
     "app": {"title", "kind", "lang": "en|zh", "purpose", "currency"?, "accent"?: "#RRGGBB"},
     "tables": {"<name>": {"label", "label_one"?, "from"?: "<dataset>", "key"?: "id", "title"?: "<column>",
                           "edit"?: bool, "sort"?, "sort_dir"?,
                           "columns": {"<col>": {"type", "label"?, "from"?: "<dataset column>", "options"?: [...],
                                                 "required"?, "unique"?, "ref"?: "<table>", "default"?, "format"?,
                                                 "min"?, "max"?, "long"?, "help"?}}}},
     "queries": {"<name>": {"sql": "SELECT ...", "about": "one line"}},
     "filters": [{"param", "label", "type": "select|date|text|number", "options"?: [...], "options_sql"?,
                  "column"?: "<column records and boards filter on>", "default"?}],
     "screens": [{"id", "title", "intro"?, "widgets": [{"type", ...}]}],
     "checks": [{"about", "sql": "SELECT <expression that is 1 when right> AS ok"}]}

Errors are written as repair lines: each names where, what is wrong, and what to do.
"""
from __future__ import annotations

import re

from .runtime.server import calc, calc_names

IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
RESERVED = {"_docs", "_qa", "_audit", "_meta", "_notes"}
TYPES = {"text", "integer", "number", "money", "percent", "date", "month", "boolean", "email", "phone", "url"}
NUMERIC = {"integer", "number", "money", "percent"}
FORMATS = {"number", "int", "money", "percent", "pct100", "date", "month", "text"}
KINDS = {"insights", "crm", "research", "tracker", "handbook", "quiz", "ops"}
ALIASES = {"dashboard": "insights", "knowledge": "handbook"}
CHARTS = {"bar", "stacked", "hbar", "line", "area", "donut", "scatter", "funnel", "bullet", "waterfall", "heatmap"}
FILTER_TYPES = {"select", "date", "text", "number"}
WIDGETS: dict[str, dict] = {
    "kpis": {"need": ["items"], "about": "a row of figures from one-row queries; items [{query?, value, label, format?, compare?, target?, good?}]"},
    "chart": {"need": ["query", "chart", "x"], "about": "query rows drawn as a chart; y one or more value columns"},
    "table": {"need": ["query"], "about": "query rows as a sortable, searchable table; link {table, key} opens a record"},
    "records": {"need": ["table"], "about": "a table's records: search, add, open, edit, delete with undo"},
    "board": {"need": ["table", "group"], "about": "a kanban board of a table grouped by an option column; drag or pick to move"},
    "form": {"need": ["table"], "about": "a quick-add form for a table with defaults (log a call, add a task)"},
    "text": {"need": ["text"], "about": "words with {{query.column}} figures filled in from the first row of a query"},
    "timeline": {"need": ["query"], "about": "dated rows in order: date, title, body columns"},
    "calendar": {"need": ["query", "date"], "about": "a month calendar of dated rows; a click opens the record, a plus adds one on that day"},
    "space": {"need": ["query"], "about": "a 3D view people turn and zoom: rows with a place and a size (racks in a room, bins in a warehouse, parts of a product)"},
    "docs": {"need": [], "about": "search and contents over the user's documents"},
    "quiz": {"need": [], "about": "flashcards from Q/A lines in the files (or a query with q and a columns)"},
    "sources": {"need": ["table"], "about": "research findings with claim, quote, source and link, grouped"},
}
CHART_NEEDS = {"scatter": ["y2"], "heatmap": ["y2"], "bullet": ["target"]}

# Every field the runtime and the checks read, with what it does: the one list that validation (unknown fields
# warn), the prompt reference and the text-field scans use. A field not here does nothing.
COMMON = {"type": "the widget type", "title": "heading; {{query.column}} placeholders are filled", "note": "a line under the heading",
          "width": "1 to 4 quarters of the row (default: kpis, table, records, board, text, docs 4; chart, form, timeline 2)"}
FIELDS: dict[str, dict[str, str]] = {
    "spec": {"version": "1", "app": "title, kind, lang, purpose, currency, accent", "tables": "{name: table}",
             "queries": "{name: query}", "filters": "[filter]", "screens": "[screen]", "checks": "[check]", "sources": "set by the studio"},
    "app": {"title": "the app's name", "kind": "|".join(sorted(KINDS)), "lang": "en or zh", "purpose": "one line: who uses it for what (your words)",
            "currency": "ISO code (MYR, USD, CNY) for format money", "org": "the organisation's name on printed pages", "accent": "#RRGGBB"},
    "data table": {"label": "plural name", "label_one": "singular name", "from": "the dataset it loads from (omit for a table people fill)",
              "key": "the column that identifies a row (omit: an integer id is added; a text key like IT-4129 numbers itself when a new row leaves it empty)", "title": "the column a record is called by",
              "edit": "true: people add, edit and delete rows (validated, kept in a history with undo)", "sort": "column for records",
              "sort_dir": "asc or desc", "columns": "{name: column}", "grain": "columns a row is unique on; checked",
              "date": "the main date column", "seed": "starting rows for a table with no from (at most 100; shown as starting values to check)",
              "actions": "[{id, label, to: table, map: {its column: value}, lines?: {from, via, to, map}, set?: {column: value}, when?: {column, in}, once?: a ref column of `to`}]: "
                         "hand this record over in one click (order to invoice). Values: \"$column\" of this row (of the line in lines.map; \"-$qty\" turns the sign), \"$new\" the record just made, "
                         "\"$parent\" this record, \"today\", \"today+30\", \"me\", or as written",
              "print": "{title, party: a ref column, party_fields, fields, lines: {table, via, columns, amount}, tax: a percent column, note}: the record as an A4 page",
              "assumption": "true when seed rows are assumptions people should check", "about": "one line"},
    "column": {"type": "|".join(sorted(TYPES)), "label": "header people read", "from": "the dataset column when its name differs",
               "options": "allowed values in workflow order (status, stage, type)", "options_from": "{table, column, order}: options read from a table",
               "required": "true: a record cannot lack it", "unique": "true: no two rows share it (case-insensitive)", "ref": "table this links to (a picker)",
               "default": "value for new rows; 'me' (the person) and 'today' work", "format": "|".join(sorted(FORMATS)),
               "min": "lowest allowed", "max": "highest allowed", "long": "true: a text area", "help": "a hint under the field",
               "stamp": "{when: an option column, in: [its values]}: a date filled with today when the row reaches those values "
                        "(a board move or a form) and cleared when it leaves them",
               "calc": "arithmetic on number columns of the same row (qty * price * (1 - discount)); filled on every save",
               "after": "another date column of the table this one cannot be earlier than"},
    "query": {"sql": "one SELECT or WITH over the tables; :param for filters", "about": "one line: what one row is",
              "grain": "columns each result row is unique on ([] = one row); checked", "reconcile": "{with, cols} or {bridge, first, last, col}; checked",
              "unweighted": "[source columns, or the output names of their AVG]: rates averaged with AVG on purpose because the data has "
                            "no base to weight them by (label them 'average of ...'); never a stock"},
    "reconcile": {"with": "a one-row query this breakdown must add up to", "cols": "{my column: its column}",
                  "bridge": "true: first row + middle rows = last row", "first": "query.column the first step must equal",
                  "last": "query.column the last step must equal", "col": "the value column of the bridge"},
    "filter": {"param": "the :param name", "label": "what people read", "type": "|".join(sorted(FILTER_TYPES)), "options": "fixed values",
               "options_sql": "a SELECT of one column for the values", "column": "the table column records and boards filter on",
               "default": "starting value ('me' works)", "empty": "label for no choice (default 'All'); give one when no choice means a default, "
               "e.g. 'Latest full month'", "partition": "false when the values do not split a total (a month, a scenario)", "note": "a line of help"},
    "screen": {"id": "short id a-z0-9_-", "title": "tab name", "group": "a heading in the side menu; give one to every screen when there are more than 7", "intro": "a line on top", "widgets": "[widget]"},
    "check": {"about": "what it proves", "sql": "SELECT <expression that is 1 when right> AS ok"},
    "kpis": {**COMMON, "items": "[kpi item]", "query": "default query for the items"},
    "kpi item": {"label": "what the figure is", "query": "a one-row query", "value": "its column", "format": "|".join(sorted(FORMATS)),
                 "decimals": "digits after the point (default: 1 for percents)", "compare": "column with the prior period's value",
                 "compare_label": "words for the prior period; {{query.column}} works (default 'prior')", "target": "column with the target",
                 "target_label": "words for the target (default 'target'; e.g. 'budget', 'quota')",
                 "good": "up, down or none: which way is better (costs, days, backlog: down; none colours neither)",
                 "delta": "pct (change in percent, default), pp (percentage points: default for rates), abs (the difference) or "
                          "of (the value as a share of the target: '42.6% of quota')",
                 "spark": "{query, x, y}: a small trend", "sub": "column with a line of text under the figure"},
    "chart": {**COMMON, "query": "the query", "chart": "|".join(sorted(CHARTS)), "x": "category or period column",
              "y": "value column(s), a list (heatmap: [the cell value])", "y2": "scatter: the y-axis measure (x is the x-axis measure); "
              "heatmap: the row category (text, 30 values or fewer; x is the column category)", "size": "bubble size column (scatter)",
              "series": "column that splits the series (long rows)", "label": "column with point labels (scatter)", "target": "target column (bullet)",
              "target_label": "words for the target (bullet; default 'target', e.g. 'quota')", "format": "|".join(sorted(FORMATS)), "decimals": "digits after the point", "good": "up, down or none (bullet, waterfall colours)",
              "labels": "{column: words} for legends and series", "x_label": "axis title", "y_label": "axis title",
              "x_format": "scatter: the x axis format when it differs from format (format is the y axis)",
              "height": "pixels", "end_total": "false: the last waterfall row is a step, not the closing total (default true)",
              "sort": "'data' keeps the query's order; 'desc' or 'asc' orders an hbar by its first value",
              "mid": "heatmap: the value where the colour scale turns (1 for 100% of target)"},
    "table": {**COMMON, "query": "the query", "columns": "[column name or {key, label, format}] to show, in order",
              "labels": "{column: header}", "formats": "{column: format}", "decimals": "{column: digits}", "link": "{table, key}: a row opens that record",
              "search": "false hides the search box", "sortable": "false keeps the query's order (statements with subtotals)",
              "limit": "rows shown", "export": "false hides CSV export", "total_col": "a column that is 'total' or 'subtotal' on total rows (bold)"},
    "records": {**COMMON, "table": "the table", "columns": "[column] to show", "sort": "column", "dir": "asc or desc", "add": "false hides the Add button",
                "search": "false hides search", "limit": "rows", "export": "false hides CSV export"},
    "board": {**COMMON, "table": "an editable table", "group": "the option column whose values are the lanes", "card": "[columns] on a card",
              "value": "number column summed per lane"},
    "form": {**COMMON, "table": "an editable table", "fields": "[columns] in the form", "defaults": "{column: value} ('me', 'today' work)",
             "submit": "button words", "after": "'open' opens the new record"},
    "text": {**COMMON, "text": "words with {{query.column|format}} placeholders filled from the first row; **bold** and - lists work"},
    "timeline": {**COMMON, "query": "the query", "date": "date column", "title_col": "headline column", "body": "text column", "limit": "rows"},
    "calendar": {**COMMON, "query": "the query", "date": "date column", "end": "last day column (optional)", "title_col": "words on the day", "color": "column that picks the colour",
                 "colors": "{value: good|warn|bad|c0..c7}", "link": "{table, key}: a click opens that record", "add": "table whose form a day's plus opens", "add_date": "its date column"},
    "space": {**COMMON, "query": "the query; one row per thing", "x": "column, metres (default x)", "y": "column (default y)", "z": "height above the floor (default z, or 0)",
              "w": "width column (default w)", "d": "depth column (default d)", "h": "height column (default h)", "label": "column with its name", "tip": "column with the words shown when pointed at (default: the label)", "shape": "column: box or cylinder (default box)",
              "color": "column that picks the colour", "colors": "{value: good|warn|bad|c0..c7}", "link": "{table, key}: a click opens that record",
              "unit": "m, cm or mm (words only)", "floor": "false hides the floor", "stl": "true: the shape can be saved as an STL file for a 3D printer or CAD", "height": "pixels"},
    "docs": {**COMMON},
    "quiz": {**COMMON, "query": "optional: a query with q and a columns", "q": "question column", "a": "answer column"},
    "sources": {**COMMON, "table": "the findings table", "group": "column to group by", "claim": "claim column", "quote": "quote column",
                "source": "source name column", "url": "link column", "date": "published column"},
}
TEXT_KEYS = {"title", "note", "intro", "text", "label", "compare_label", "target_label", "x_label", "y_label", "empty", "help", "submit",
             "purpose", "label_one", "about"}


def unknown(obj, kind: str, where: str, W: list) -> None:
    """Warn about fields that do nothing (a typo, or a field from another widget)."""
    if not isinstance(obj, dict) or kind not in FIELDS:
        return
    extra = [k for k in obj if k not in FIELDS[kind]]
    if extra:
        W.append(f"{where}: {', '.join(repr(k) for k in extra[:4])} {'is not a field' if len(extra) == 1 else 'are not fields'} of a {kind}; "
                 f"{'it does' if len(extra) == 1 else 'they do'} nothing. Fields: {', '.join(FIELDS[kind])}")


UNIT_WORD = re.compile(r"(元|RM|USD|MYR|CNY|RMB|[$¥€£])")


def texts(w) -> list[tuple[str, str]]:
    """(path, words) for every field people read in a widget, screen or item (placeholders allowed)."""
    out = []

    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                p = f"{path}.{k}" if path else k
                if k in TEXT_KEYS and isinstance(v, str):
                    out.append((p, v))
                elif k == "labels" and isinstance(v, dict):
                    out.extend((f"{p}.{kk}", vv) for kk, vv in v.items() if isinstance(vv, str))
                elif k in ("items", "columns", "spark") or isinstance(v, (dict, list)) and k not in ("defaults", "formats", "decimals", "link", "reconcile"):
                    walk(v, p)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    walk(w, "")
    return out
BIND = re.compile(r"\{\{\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)(?:\|([a-z0-9]+))?\s*\}\}")
PARAM = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")
SECRET = re.compile(r"(?:sk-[A-Za-z0-9_\-]{16,}|key_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|"
                    r"(?:password|passwd|api[_-]?key|secret|token)\s*[=:]\s*\S{6,})", re.I)
URL = re.compile(r"(?:https?|postgres(?:ql)?|mysql|mssql|jdbc|sqlite|file)://", re.I)
MAX = {"tables": 20, "queries": 80, "screens": 16, "widgets": 16, "filters": 8, "options": 60, "checks": 30}


def kind_of(k: str | None) -> str:
    k = ALIASES.get(k or "", k or "")
    return k if k in KINDS else "insights"


def params_of(sql: str) -> list[str]:
    return sorted(set(PARAM.findall(_strip_strings(sql))))


def _strip_strings(sql: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", sql or "")


def _strings(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def validate(spec: dict, datasets: dict[str, dict]) -> tuple[list[str], list[str]]:
    """Structural problems: (errors, warnings). datasets: {name: dataset with columns and rows}."""
    E, W = [], []
    if not isinstance(spec, dict):
        return ["the spec is not a JSON object"], []
    for path, s in _strings(spec):
        if SECRET.search(s):
            E.append(f"{path}: looks like a key or password; specs never carry secrets (the studio holds them)")
        if URL.search(s) and not path.startswith("checks"):
            E.append(f"{path}: has a URL ({URL.search(s).group(0)}...); data comes from the studio's connectors, never from the spec")
    app = spec.get("app") if isinstance(spec.get("app"), dict) else {}
    unknown(spec, "spec", "spec", W)
    unknown(app, "app", "app", W)
    if not isinstance(spec.get("app"), dict):
        E.append("app: missing; give {title, kind, lang, purpose}")
    if not str(app.get("title") or "").strip():
        E.append("app.title: missing")
    if app.get("lang") not in ("en", "zh"):
        E.append("app.lang: must be 'en' or 'zh'")
    if kind_of(app.get("kind")) != ALIASES.get(app.get("kind"), app.get("kind")):
        W.append(f"app.kind: '{app.get('kind')}' is not one of {sorted(KINDS)}; treated as insights")
    if app.get("accent") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(app["accent"])):
        E.append("app.accent: must be #RRGGBB")
    if app.get("currency") and not re.fullmatch(r"[A-Z]{3}", str(app["currency"])):
        E.append("app.currency: a three-letter code such as MYR, USD or CNY")

    tables = spec.get("tables") if isinstance(spec.get("tables"), dict) else {}
    if not isinstance(spec.get("tables"), dict) or not tables:
        E.append("tables: missing; name at least one table (from a dataset, or a new one the app fills)")
    if len(tables) > MAX["tables"]:
        E.append(f"tables: {len(tables)}; at most {MAX['tables']}")
    for name, t in tables.items():
        where = f"tables.{name}"
        if not IDENT.match(name) or name in RESERVED or name.startswith("sqlite_"):
            E.append(f"{where}: table names are lower_snake_case and not {sorted(RESERVED)}")
            continue
        if not isinstance(t, dict):
            E.append(f"{where}: must be an object")
            continue
        unknown(t, "data table", where, W)
        for cn, c in (t.get("columns") or {}).items() if isinstance(t.get("columns"), dict) else []:
            unknown(c, "column", f"{where}.columns.{cn}", W)
        cols = t.get("columns") if isinstance(t.get("columns"), dict) else {}
        if not cols:
            E.append(f"{where}.columns: missing; list the columns the app shows or edits")
        if t.get("seed") is not None:
            if t.get("from"):
                E.append(f"{where}.seed: only for a table with no 'from' (a short list of settings such as stages)")
            elif not isinstance(t["seed"], list) or len(t["seed"]) > 100 or not all(isinstance(r, dict) and set(r) <= set(cols) for r in t["seed"]):
                E.append(f"{where}.seed: up to 100 rows, each an object of its own columns")
            elif not t.get("edit"):
                W.append(f"{where}: seeded rows are assumptions; make the table editable so people can correct them")
        ds = None
        if t.get("from") is not None:
            ds = datasets.get(t["from"])
            if ds is None:
                E.append(f"{where}.from: no dataset '{t['from']}' (datasets: {', '.join(sorted(datasets)) or 'none'})")
        dcols = {c["key"]: c for c in (ds or {}).get("columns") or []}
        key = t.get("key") or "id"
        if t.get("key") and key not in cols:
            E.append(f"{where}.key: '{key}' is not one of its columns")
        if t.get("title") and t["title"] not in cols:
            E.append(f"{where}.title: '{t['title']}' is not one of its columns")
        for opt in ("sort",):
            if t.get(opt) and t[opt] not in cols:
                E.append(f"{where}.{opt}: '{t[opt]}' is not one of its columns")
        for cn, c in cols.items():
            cw = f"{where}.columns.{cn}"
            if not IDENT.match(cn):
                E.append(f"{cw}: column names are lower_snake_case")
                continue
            if not isinstance(c, dict):
                E.append(f"{cw}: must be an object with a type")
                continue
            if c.get("type", "text") not in TYPES:
                E.append(f"{cw}.type: '{c.get('type')}' is not one of {sorted(TYPES)}")
            if c.get("format") and c["format"] not in FORMATS:
                E.append(f"{cw}.format: one of {sorted(FORMATS)}")
            if c.get("options") is not None:
                if not isinstance(c["options"], list) or not c["options"] or len(c["options"]) > MAX["options"]:
                    E.append(f"{cw}.options: a list of 1 to {MAX['options']} values")
                elif len(set(map(str, c["options"]))) != len(c["options"]):
                    E.append(f"{cw}.options: has duplicates")
            of = c.get("options_from")
            if of is not None and (not isinstance(of, dict) or of.get("table") not in tables
                                   or of.get("column") not in ((tables.get(of.get("table")) or {}).get("columns") or {})):
                E.append(f"{cw}.options_from: {{table, column, order}} naming a table and one of its columns")
            if c.get("ref") and c["ref"] not in tables:
                E.append(f"{cw}.ref: no table '{c['ref']}'")
            src = c.get("from") or cn
            if ds is not None and src not in dcols and not (cn == key and key == "id") and not c.get("calc"):
                if c.get("from"):
                    E.append(f"{cw}.from: dataset '{t['from']}' has no column '{src}' (it has {', '.join(list(dcols)[:12])})")
                else:
                    flat = cn.replace("_", "").lower()
                    near = [k for k in dcols if flat and (flat in str(k).replace("_", "").lower() or str(k).replace("_", "").lower() in flat)]
                    if near:
                        W.append(f"{cw}: not in dataset '{t['from']}', which has '{near[0]}'; map it with \"from\": \"{near[0]}\" if it is that")
                    else:
                        W.append(f"info: {cw}: not in dataset '{t['from']}', so it starts empty and people fill it in")
            if ds is not None and src in dcols:
                dt = dcols[src].get("type")
                if c.get("type") in NUMERIC and dt != "number":
                    E.append(f"{cw}: typed {c.get('type')} but the data column '{src}' holds text "
                             f"(e.g. {', '.join(list(map(str, dcols[src].get('examples') or []))[:3])}); type it text or clean the data")
        for cn, c in cols.items():
            if not isinstance(c, dict):
                continue
            cw = f"{where}.columns.{cn}"
            st = c.get("stamp")
            if st is not None:
                oc = cols.get(st.get("when")) if isinstance(st, dict) else None
                if c.get("type") not in ("date", "datetime", "month"):
                    E.append(f"{cw}.stamp: only a date, datetime or month column can be stamped")
                elif not isinstance(st, dict) or not isinstance(oc, dict) or not isinstance(st.get("in"), list) or not st["in"]:
                    E.append(f"{cw}.stamp: {{\"when\": \"<a column of this table with options>\", \"in\": [its done values]}}")
                elif oc.get("options") and [v for v in st["in"] if str(v) not in map(str, oc["options"])]:
                    E.append(f"{cw}.stamp.in: {[v for v in st['in'] if str(v) not in map(str, oc['options'])]} are not options of {st['when']}")
                elif c.get("required") or cn == key:
                    E.append(f"{cw}.stamp: a stamped date is empty until the status gets there, so it cannot be required or the key")
            if c.get("after") is not None and ((cols.get(c["after"]) or {}).get("type") not in ("date", "datetime", "month")
                                               or c.get("type") not in ("date", "datetime", "month")):
                E.append(f"{cw}.after: names another date column of {name}, and both are dates")
        for cn, c in cols.items():
            if isinstance(c, dict) and c.get("calc"):
                try:
                    names = calc_names(c["calc"])
                    calc(c["calc"], {n: 1 for n in names})
                except (ValueError, SyntaxError) as e:
                    E.append(f"{where}.columns.{cn}.calc: {e}")
                    continue
                bad = [n for n in names if (cols.get(n) or {}).get("type") not in NUMERIC or n == cn]
                if bad:
                    E.append(f"{where}.columns.{cn}.calc: {', '.join(bad)} is not a number column of {name}")
        E += _handover(name, t, tables)
        if t.get("edit") and not any(c.get("required") for c in cols.values() if isinstance(c, dict)):
            W.append(f"{where}: editable but no column is required; mark the ones a record cannot lack")

    queries = spec.get("queries") if isinstance(spec.get("queries"), dict) else {}
    if len(queries) > MAX["queries"]:
        E.append(f"queries: {len(queries)}; at most {MAX['queries']}")
    for qn, qd in queries.items():
        where = f"queries.{qn}"
        if not IDENT.match(qn):
            E.append(f"{where}: query names are lower_snake_case")
            continue
        unknown(qd, "query", where, W)
        if isinstance(qd, dict) and isinstance(qd.get("reconcile"), dict):
            unknown(qd["reconcile"], "reconcile", f"{where}.reconcile", W)
        sql = qd.get("sql") if isinstance(qd, dict) else None
        if not isinstance(sql, str) or not sql.strip():
            E.append(f"{where}.sql: missing")
            continue
        body = _strip_strings(sql).strip().rstrip(";").strip()
        if ";" in body:
            E.append(f"{where}.sql: one statement only")
        if not re.match(r"^(SELECT|WITH)\b", body, re.I):
            E.append(f"{where}.sql: must start with SELECT or WITH (queries only read)")
        if len(sql) > 6000:
            E.append(f"{where}.sql: too long; split it or use a CTE")

    filters = spec.get("filters") or []
    if not isinstance(filters, list):
        E.append("filters: must be a list")
        filters = []
    fparams = set()
    all_cols = {cn for t in tables.values() if isinstance(t, dict) for cn in (t.get("columns") or {})}
    for i, f in enumerate(filters[:MAX["filters"]]):
        where = f"filters[{i}]"
        if not isinstance(f, dict) or not IDENT.match(str(f.get("param") or "")):
            E.append(f"{where}.param: a lower_snake_case name used as :param in queries")
            continue
        fparams.add(f["param"])
        unknown(f, "filter", where, W)
        if f.get("type", "select") not in FILTER_TYPES:
            E.append(f"{where}.type: one of {sorted(FILTER_TYPES)}")
        if f.get("type", "select") == "select" and not f.get("options") and not f.get("options_sql"):
            E.append(f"{where}: a select filter needs options or options_sql")
        if f.get("column") and f["column"] not in all_cols:
            E.append(f"{where}.column: no table has a column '{f['column']}'")
    used_params = set()
    for qn, qd in queries.items():
        if isinstance(qd, dict) and isinstance(qd.get("sql"), str):
            for p in params_of(qd["sql"]):
                used_params.add(p)
                if p not in fparams:
                    E.append(f"queries.{qn}.sql: uses :{p} but no filter has param '{p}'; add the filter or drop the parameter")
    for p in sorted(fparams - used_params):
        if not any(f.get("param") == p and f.get("column") for f in filters if isinstance(f, dict)):
            W.append(f"filters: '{p}' is used by no query and has no column; it does nothing")

    screens = spec.get("screens") if isinstance(spec.get("screens"), list) else []
    if not screens:
        E.append("screens: missing; at least one screen with widgets")
    if len(screens) > MAX["screens"]:
        E.append(f"screens: {len(screens)}; at most {MAX['screens']}")
    seen = set()
    for si, s in enumerate(screens):
        where = f"screens[{si}]"
        if not isinstance(s, dict):
            E.append(f"{where}: must be an object")
            continue
        sid = str(s.get("id") or "")
        if not re.fullmatch(r"[a-z0-9_\-]{1,40}", sid) or sid in seen:
            E.append(f"{where}.id: a unique short id (a-z, 0-9, _ or -)")
        seen.add(sid)
        unknown(s, "screen", where, W)
        for path, txt in texts({k: s.get(k) for k in ("title", "intro") if s.get(k)}):
            for qn, _c, _f in BIND.findall(txt):
                if qn not in queries:
                    E.append(f"{where}.{path}: {{{{{qn}...}}}} names no query")
        if not str(s.get("title") or "").strip():
            E.append(f"{where}.title: missing")
        ws = s.get("widgets") if isinstance(s.get("widgets"), list) else []
        if not ws:
            E.append(f"{where}.widgets: empty")
        if len(ws) > MAX["widgets"]:
            E.append(f"{where}.widgets: {len(ws)}; at most {MAX['widgets']} (split the screen)")
        for wi, w in enumerate(ws):
            E += _widget(w, f"{where}.widgets[{wi}]", tables, queries, W)

    checks = spec.get("checks") or []
    if not isinstance(checks, list):
        E.append("checks: must be a list")
    else:
        for i, c in enumerate(checks[:MAX["checks"]]):
            if not isinstance(c, dict) or not isinstance(c.get("sql"), str) or not re.match(r"^\s*(SELECT|WITH)\b", c["sql"], re.I):
                E.append(f"checks[{i}]: {{about, sql}} where sql is a SELECT returning 1 when the figures agree")
    return E, W


def _handover(name: str, t: dict, tables: dict) -> list[str]:
    """Actions and the printed page: every table and column they name exists, so a click never fails on a typo."""
    E, cols = [], t.get("columns") or {}

    def mapped(m, to, src, where, extra=()):
        tc = (tables.get(to) or {}).get("columns") or {}
        if not isinstance(m, dict) or not m:
            E.append(f"{where}: {{column of {to}: value}}")
            return
        for k, v in m.items():
            if k not in tc:
                E.append(f"{where}: '{k}' is not a column of {to}")
            v = v[1:] if isinstance(v, str) and v.startswith("-$") else v
            if isinstance(v, str) and v.startswith("$") and v[1:] not in src and v[1:] not in extra:
                E.append(f"{where}.{k}: '{v}' is not a column of the row it copies from")
        short = [k for k, c in tc.items() if isinstance(c, dict) and c.get("required") and k not in m and c.get("default") is None and not c.get("calc") and k != (tables[to].get("key") or "id")]
        if short:
            E.append(f"{where}: {to} needs {', '.join(short)}")
    seen = set()
    for i, a in enumerate(t.get("actions") or []):
        w = f"tables.{name}.actions[{i}]"
        if not isinstance(a, dict) or not re.fullmatch(r"[a-z0-9_]{1,40}", str(a.get("id") or "")) or a["id"] in seen or not a.get("label"):
            E.append(f"{w}: a unique id (a-z, 0-9, _) and a label")
            continue
        seen.add(a["id"])
        if (tables.get(a.get("to")) or {}).get("edit") is not True:
            E.append(f"{w}.to: names a table with \"edit\": true")
            continue
        if a.get("map"):
            mapped(a["map"], a["to"], cols, f"{w}.map", ("id",))
        ln = a.get("lines")
        if ln:
            if not isinstance(ln, dict) or ln.get("from") not in tables or ln.get("via") not in (tables[ln["from"]].get("columns") or {}) or (tables.get(ln.get("to")) or {}).get("edit") is not True:
                E.append(f"{w}.lines: {{from: table, via: its column that points here, to: an editable table, map}}")
            else:
                mapped(ln.get("map"), ln["to"], tables[ln["from"]]["columns"], f"{w}.lines.map", ("new", "parent", "id"))
        if not a.get("map") and not ln:
            E.append(f"{w}: makes nothing; give map or lines")
        for k, v in (a.get("set") or {}).items():
            if k not in cols:
                E.append(f"{w}.set: '{k}' is not a column of {name}")
            elif cols[k].get("options") and v not in cols[k]["options"]:
                E.append(f"{w}.set.{k}: {v!r} is not one of its options")
        if a.get("set") and not t.get("edit"):
            E.append(f"{w}.set: {name} is read-only")
        wh = a.get("when")
        if wh and (not isinstance(wh, dict) or wh.get("column") not in cols or not isinstance(wh.get("in"), list)):
            E.append(f"{w}.when: {{column, in: [values]}}")
        elif wh and cols[wh["column"]].get("options") and [v for v in wh["in"] if v not in cols[wh["column"]]["options"]]:
            E.append(f"{w}.when.in: values that are not options of {wh['column']}")
        if a.get("once") and ((tables[a["to"]].get("columns") or {}).get(a["once"]) or {}).get("ref") != name:
            E.append(f"{w}.once: a column of {a['to']} that points to {name}")
    p = t.get("print")
    if p:
        w = f"tables.{name}.print"
        if not isinstance(p, dict) or not p.get("title"):
            return E + [f"{w}: needs a title"]
        ref = (cols.get(p.get("party")) or {}).get("ref") if p.get("party") else None
        if p.get("party") and not ref:
            E.append(f"{w}.party: a column of {name} that points to another table")
        E += [f"{w}.fields: '{k}' is not a column of {name}" for k in (p.get("fields") or []) + ([p["tax"]] if p.get("tax") else []) if k not in cols]
        E += [f"{w}.party_fields: '{k}' is not a column of {ref}" for k in p.get("party_fields") or [] if ref and k not in ((tables.get(ref) or {}).get("columns") or {})]
        ln = p.get("lines")
        if ln:
            lc = (tables.get(ln.get("table")) or {}).get("columns") or {}
            E += [f"{w}.lines: '{k}' is not a column of {ln.get('table')}" for k in [ln.get("via"), *(ln.get("columns") or []), *([ln["amount"]] if ln.get("amount") else [])] if k not in lc]
    return E


COLOURS = {"good", "warn", "bad", *(f"c{i}" for i in range(8))}


def _widget(w, where: str, tables: dict, queries: dict, W: list) -> list[str]:
    E = []
    if not isinstance(w, dict):
        return [f"{where}: must be an object"]
    typ = w.get("type")
    if typ not in WIDGETS:
        return [f"{where}.type: '{typ}' is not one of {sorted(WIDGETS)}"]
    unknown(w, typ, where, W)
    for i, it in enumerate(w.get("items") or [] if typ == "kpis" else []):
        unknown(it, "kpi item", f"{where}.items[{i}]", W)
        if isinstance(it, dict) and it.get("delta") not in (None, "pct", "pp", "abs", "of"):
            E.append(f"{where}.items[{i}].delta: pct, pp, abs or of")
        if isinstance(it, dict) and it.get("good") not in (None, "up", "down", "none"):
            E.append(f"{where}.items[{i}].good: up, down or none")
        if isinstance(it, dict) and it.get("format") == "money" and UNIT_WORD.search(str(it.get("label") or "")):
            W.append(f"{where}.items[{i}]: the label names its unit and format money adds the currency again; use format number")
    for path, txt in texts(w):
        for qn, _c, _f in BIND.findall(txt):
            if qn not in queries:
                E.append(f"{where}.{path}: {{{{{qn}...}}}} names no query")
    for need in WIDGETS[typ]["need"]:
        if w.get(need) in (None, "", []):
            E.append(f"{where} ({typ}): needs {need}")
    if w.get("width") is not None and w["width"] not in (1, 2, 3, 4):
        E.append(f"{where}.width: 1 to 4 (quarters of the row)")
    if w.get("query") and w["query"] not in queries:
        E.append(f"{where}.query: no query '{w['query']}'")
    if w.get("table") and w["table"] not in tables:
        E.append(f"{where}.table: no table '{w['table']}'")
    t = tables.get(w.get("table")) or {}
    cols = t.get("columns") or {}
    if typ == "kpis":
        for i, it in enumerate(w.get("items") or []):
            qn = (it or {}).get("query") or w.get("query")
            if not qn or qn not in queries:
                E.append(f"{where}.items[{i}]: needs a query (on the item or the widget) that exists")
            if not (it or {}).get("value"):
                E.append(f"{where}.items[{i}].value: the column of the query to show")
            if (it or {}).get("format") and it["format"] not in FORMATS:
                E.append(f"{where}.items[{i}].format: one of {sorted(FORMATS)}")
    if typ == "chart":
        if w.get("chart") not in CHARTS:
            E.append(f"{where}.chart: one of {sorted(CHARTS)}")
        if w.get("chart") not in ("scatter",) and not w.get("y"):
            E.append(f"{where} (chart): needs y, the value column(s)")
        for need in CHART_NEEDS.get(w.get("chart"), []):
            if not w.get(need):
                E.append(f"{where} ({w['chart']}): needs {need}")
    if typ in ("chart", "kpis") and w.get("format") and w["format"] not in FORMATS:
        E.append(f"{where}.format: one of {sorted(FORMATS)}")
    if typ in ("records", "board", "form") and t:
        for k in (w.get("columns") or []) + (w.get("card") or []) + (w.get("fields") or []):
            k = k if isinstance(k, str) else (k or {}).get("key")
            if k not in cols:
                E.append(f"{where}: '{k}' is not a column of {w['table']}")
    if typ == "board" and t:
        g = cols.get(w.get("group"))
        if not g:
            E.append(f"{where}.group: '{w.get('group')}' is not a column of {w['table']}")
        elif not g.get("options") and not g.get("options_from"):
            E.append(f"{where}.group: '{w['group']}' needs options (the lanes, in order)")
        if not t.get("edit"):
            W.append(f"{where}: the board's table is read-only, so cards cannot move")
        if w.get("value") and (cols.get(w["value"]) or {}).get("type") not in NUMERIC:
            E.append(f"{where}.value: '{w['value']}' must be a number column")
    if typ == "form" and t and not t.get("edit"):
        E.append(f"{where}: a form needs a table with \"edit\": true")
    if typ == "form" and t:
        for k in (w.get("defaults") or {}):
            if k not in cols:
                E.append(f"{where}.defaults: '{k}' is not a column of {w['table']}")
    if typ in ("calendar", "space"):
        if [v for v in (w.get("colors") or {}).values() if v not in COLOURS]:
            E.append(f"{where}.colors: each value is good, warn, bad or c0 to c7")
        if w.get("add") and ((tables.get(w["add"]) or {}).get("edit") is not True or w.get("add_date") not in ((tables.get(w["add"]) or {}).get("columns") or {})):
            E.append(f"{where}.add: an editable table, with add_date its date column")
    if typ in ("table", "calendar", "space") and w.get("link"):
        lk = w["link"]
        if not isinstance(lk, dict) or lk.get("table") not in tables:
            E.append(f"{where}.link: {{table, key}} where table exists and key is the query column holding its key")
    return E


def reference(kind: str | None = None) -> str:
    """The spec reference for a prompt: every object and every field it may have (a field not listed does nothing
    and is reported), widget types, chart kinds, types and formats."""
    lines = ["## Every field (a field not listed here does nothing and the check reports it)"]
    for obj in ("spec", "app", "data table", "column", "query", "reconcile", "filter", "screen", "check"):
        lines.append(f"{obj}: " + "; ".join(f"{k} ({v})" for k, v in FIELDS[obj].items()))
    lines.append("Widgets (every widget also takes " + ", ".join(f"{k} ({v})" for k, v in COMMON.items() if k != "type") + "):")
    for k, v in WIDGETS.items():
        own = {f: d for f, d in FIELDS[k].items() if f not in COMMON}
        lines.append(f"- {k}: {v['about']}" + (f". Needs {', '.join(v['need'])}" if v["need"] else "") +
                     (". Fields: " + "; ".join(f"{f} ({d})" for f, d in own.items()) if own else ""))
    lines.append("kpi item: " + "; ".join(f"{k} ({v})" for k, v in FIELDS["kpi item"].items()))
    lines += [f"Chart kinds: {', '.join(sorted(CHARTS))}.", f"Column types: {', '.join(sorted(TYPES))}.",
              "Formats: number, int, money (with app.currency), percent (a 0 to 1 value shown as 12.5%), pct100 (a value already "
              "0 to 100 shown as 12.5%), date, month (a 'YYYY-MM' shown as Nov 2026), text.",
              f"Filter types: {', '.join(sorted(FILTER_TYPES))}."]
    return "\n".join(lines)
