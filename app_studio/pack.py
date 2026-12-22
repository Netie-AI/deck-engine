"""The prompt pack: the kinds of full-stack app, their templates (moban) and what a model reads.

Each kind has a folder app_studio/kinds/<kind>/ with spec.json (the template: a complete, checked app.json
that a model copies the shape of) and data/ (fictional example files the template runs on). The templates
are in git, so what a good app looks like does not drift between runs: a change to a template is a reviewed
commit, and every harness round is measured against them (docs/APP-LEARNING-LOG.md).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import spec as SP

ROOT = Path(__file__).resolve().parent / "kinds"

KINDS: dict[str, dict] = {
    "insights": {
        "label": {"en": "Insights dashboard", "zh": "数据洞察看板"},
        "about": {"en": "Figures, trends and breakdowns from your tables, with filters and checks.", "zh": "从表格得到关键数字、趋势和拆分，可筛选，可核对。"},
        "guide": """An insights dashboard answers a manager's question in the first screen.
- Screen 1 (Overview): filters on top (period, region, product...), a KPI row of 3 to 5 figures each compared to the prior
  period or a target, the main trend (line or area by month), then one or two breakdowns (hbar ranking, stacked by month).
- Screen 2 onwards: one screen per question (where, who, what changed): variance vs target (bullet), contribution
  (waterfall from last period to this one), mix (stacked or donut with few parts), correlation (scatter), detail table last.
- Write each measure once in a query and reuse it; every breakdown has a check that ties it to its total.
- Charts by question: trend = line/area over ordered months; ranking = hbar sorted DESC with LIMIT 10; part of whole =
  donut (6 parts or fewer) or stacked; target vs actual = bullet; change bridge = waterfall; distribution or two
  measures = scatter; two categories = heatmap; stages = funnel.
- KPIs compare: prior period value in the same query row (compare), target (target); 'good' says which way is better.""",
    },
    "crm": {
        "label": {"en": "CRM", "zh": "客户管理 CRM"},
        "about": {"en": "Companies, contacts, deals on a board, activities; my day and the manager view.", "zh": "公司、联系人、商机看板、跟进记录；我的待办和管理视图。"},
        "guide": """A CRM is used every day by reps and read weekly by managers. Design for the fewest clicks.
- Tables: companies, contacts (ref companies), deals (ref companies; stage options in order; amount; close date; owner;
  next step and its date), activities (ref deals; kind options Call/Email/Meeting/Note; date default today; owner default
  me; summary). Map the user's columns to these with "from"; keep extra columns they have.
- Screen 'My day' first: KPI row (open pipeline, weighted forecast, open deals, win rate), next steps due this week or
  late (table linked to deals), a quick 'Log an activity' form, recent activity timeline.
- Screen 'Pipeline': a board of deals grouped by stage (drag or pick to move), card shows company, amount, close date.
- Screen 'Manager view': open pipeline by stage (a bar in stage order: a snapshot of open deals is not a funnel; use a
  funnel only for counts that pass from one stage to the next), open and won by owner, won by month, activity per week,
  stale deals (no activity for N days, N a number filter with default 21).
- Records screens for deals, companies, contacts (search, add, open, edit, delete with undo).
- Correct data entry: required fields, options for every status-like column, defaults (owner = me, dates = today),
  unique company name and contact email, refs as pickers. The owner filter has a column so lists follow it.""",
    },
    "tracker": {
        "label": {"en": "Tracker", "zh": "事项跟踪"},
        "about": {"en": "Items with status, owner and due date: board, my items, overdue, add and edit.", "zh": "带状态、负责人和期限的事项：看板、我的事项、逾期、新增与编辑。"},
        "guide": """A tracker keeps work items moving. Table: items (title, status options in order, owner default me, priority
options, due date, notes; plus the user's columns). Screens: 'My items' (KPIs open / overdue / due this week / done this
month, overdue table, quick-add form), 'Board' (by status), 'All items' (records), 'Report' (done per week, open by owner,
overdue by owner). Overdue means due < date('now') and status not in the done statuses, named once from the data's
values. The resolved or done date carries a "stamp" so a board move fills it. 'Done this month' early in a month is
nearly empty: use the last 30 days. Mark the current week as partial in weekly charts.""",
    },
    "handbook": {
        "label": {"en": "Handbook", "zh": "知识手册"},
        "about": {"en": "Your documents as searchable sections with contents.", "zh": "把文档变成带目录、可搜索的章节。"},
        "guide": """A handbook lets people find an answer fast. Screen 1: a docs widget (search and contents over every section). If
the files carry Q/A lines, a second screen with a quiz widget. If a table comes with the documents (a glossary, a
contact list, a price list), a records or table screen for it.""",
    },
    "quiz": {
        "label": {"en": "Quiz and flashcards", "zh": "测验与抽认卡"},
        "about": {"en": "Questions from your files: flip, score, shuffle.", "zh": "从文件中提取问答：翻面、计分、打乱。"},
        "guide": """A quiz: screen 1 is a quiz widget over the Q/A cards the studio extracted; screen 2 a docs widget to read the
source sections. Keep the words in the user's language.""",
    },
    "research": {
        "label": {"en": "Research", "zh": "调研对比"},
        "about": {"en": "Findings with sources and quotes; compare options; every claim cites a page.", "zh": "带来源和原文引用的调研发现；方案对比；每条结论都有出处。"},
        "guide": """A research app answers a business question with findings a reader can check. Tables come from the studio's research
step: findings (entity, topic, claim, value, unit, quote, source_id, published, confidence) and sources (id, title, url,
publisher, published, accessed). Screens: 'Answer' (text bound to queries, compare table of entities by topic),
'Compare' (one row per entity, one column per topic via conditional aggregation), 'Findings' (sources widget grouped by
entity), 'Sources' (table). Every claim must have a quote and a source; numbers come from the value column.""",
    },
}
ORDER = ["insights", "crm", "tracker", "research", "handbook", "quiz"]


def all_kinds() -> list[dict]:
    return [{"key": k, "label": KINDS[k]["label"], "about": KINDS[k]["about"], "template": (ROOT / k / "spec.json").is_file()} for k in ORDER]


NEAREST = {"tracker": "crm", "research": "insights", "handbook": "insights", "quiz": "insights"}   # used only while a kind has no template


def template_kind(kind: str | None) -> str:
    """The kind whose checked template a build follows: its own when kinds/<kind>/spec.json exists, else the nearest
    (a tracker is closest to the CRM: editable items, a board, records, quick-add)."""
    k = SP.kind_of(kind)
    return k if (ROOT / k / "spec.json").is_file() else NEAREST.get(k, "insights")


def spec(kind: str) -> dict:
    return json.loads((ROOT / template_kind(kind) / "spec.json").read_text(encoding="utf-8"))


def data_dir(kind: str | None) -> Path:
    return ROOT / template_kind(kind) / "data"


DAY = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")


def as_of(folder: Path) -> dt.date | None:
    """The date a data folder was written for, from "As of YYYY-MM-DD" in its README (templates whose queries count
    back from today say it)."""
    readme = folder / "README.md"
    m = re.search(r"As of (\d{4}-\d{2}-\d{2})", readme.read_text(encoding="utf-8")) if readme.is_file() else None
    return dt.date.fromisoformat(m.group(1)) if m else None


def moved(text: str, days: int, months: int) -> str:
    """Every YYYY-MM-DD moved by `days`, every YYYY-MM by `months`."""
    def day(m):
        return (dt.date(int(m[1]), int(m[2]), int(m[3])) + dt.timedelta(days=days)).isoformat()

    def month(m):
        n = int(m[1]) * 12 + int(m[2]) - 1 + months
        return f"{n // 12:04d}-{n % 12 + 1:02d}"
    return MONTH.sub(month, DAY.sub(day, text))


def data_today(folder: Path, work: Path, today: dt.date | None = None) -> Path:
    """`folder` as of today: when its README gives an as-of date, a copy in `work` with every date moved by the days
    since then, so a template's "last 12 weeks" or "due this week" still has rows (issue #34). Otherwise `folder`."""
    import shutil
    base = as_of(folder)
    if base is None:
        return folder
    today = today or dt.date.today()
    days, months = (today - base).days, (today.year * 12 + today.month) - (base.year * 12 + base.month)
    dst = work / "data"
    shutil.copytree(folder, dst)
    for f in dst.glob("*.csv"):
        f.write_text(moved(f.read_text(encoding="utf-8"), days, months), encoding="utf-8")
    return dst


RULES = """## How App Studio apps work
You write ONE file: app.json, the spec. App Studio already has the rest and it is fixed: a SQLite database (app.db) that
the studio loads from the user's files, a Python server that runs your named SQL queries read-only and saves edits to
tables you mark "edit": true (validated, every change kept in a history with undo), and a web UI that draws your
screens. Front end, back end and database are wired by the studio; you decide what the app shows and lets people do.

## The user's workflow comes first
- The first screen answers the question the user opens the app for, with their own figures. No welcome page, no logo.
- Every action is one or two clicks: a quick-add form with defaults on the screen where the need arises, a board to move
  status, a record opens on click and edits in place. People should not have to think about where things are.
- Correct data entry: mark required columns; give options for every status, stage, type, priority or category column
  (in workflow order); defaults "me" for owner and "today" for dates; "unique" for names and emails that must not repeat;
  "ref" for links between tables (shown as a picker). Number columns get min and max where they make sense.
- When a status means a date (resolved, closed, won), give that date column "stamp": {"when": "status", "in":
  ["Resolved", "Closed"]}: the server fills it when a row reaches those values (a board move or a form) and clears it
  when the row leaves them, so every figure built on that date follows the board. A date that cannot come before
  another gets "after": "opened". A text key like IT-4129 numbers itself when a new row leaves it empty.
- Use the user's words for titles and labels, in the app's language. Plain labels, no slogans, no questions as headings.

## SQL rules (SQLite). Accuracy is checked on the real data before the app ships.
- Each query is one SELECT or WITH statement. Name every output column in lower_snake_case (AS total_revenue).
- Dates are stored as 'YYYY-MM-DD' text and months as 'YYYY-MM': bucket dates with substr(col, 1, 7); compare with
  date('now', '-30 day'). A column that already holds 'YYYY-MM' is used as it is (type "month"): never strftime it
  (strftime('%Y-%m', '2026-03') is NULL). Never parse other formats.
- Week or period labels ('W1' ... 'W12', 'P3'): order by their number (CAST(substr(week, 2) AS INTEGER)), never by the
  text ('W10' sorts before 'W2').
- Sums: TOTAL(x) (0, not NULL, on no rows). Counts of entities after a join: COUNT(DISTINCT t.id).
- Ratios: 1.0 * a / NULLIF(b, 0) (SQLite integer division truncates). Percents as 0 to 1 with format "percent";
  format "pct100" is for columns that already hold 0 to 100. Never both multiply by 100 and use "percent".
- Rates (pct, rate, ratio, share, margin, accuracy, OTIF, average) are never summed and never plain-averaged across rows
  of different size: rebuild them from their counts (TOTAL(on_time) / NULLIF(TOTAL(orders), 0)) or weight them
  (TOTAL(rate * base) / NULLIF(TOTAL(base), 0)). The base is what the rate is of or per: orders for OTIF, hours worked
  for lines per hour, floor area for sales per sqm. Only when the data has no base: AVG it, list the source column (or
  the name of its AVG output) in the query's "unweighted" and label it "average of ...".
- A column that is already an average (avg_*, an average per row of a table of groups) is weighted by its count when
  averaged again. A duration per item (one row per ticket or order) averages plainly.
- Stocks (headcount, backlog, balance, cash, inventory, open roles, open pipeline, floor area) are a level at a point in
  time: they add up across categories at one date (all departments in one month: SUM), never across periods. Over
  several periods take the latest period's total (WHERE month = (SELECT MAX(month) FROM t)) or the average of the
  per-period totals, and say which in the label ("Headcount, end of {{q.latest_month|month}}"). A stock is never
  "unweighted".
- When people can edit a row, figures that follow from its dates are computed in the query, not read from a stored
  column the edit does not update: (julianday(resolved) - julianday(opened)) * 24 AS resolution_hours when both hold a
  time (datetime). Date-only columns give whole days: count days, or keep the filed hours column for hours.
- Status words come from the data: the profile lists every value of short columns. Name the done statuses once
  (status IN ('Resolved', 'Closed')) and use the same list for open, overdue and done in every query.
- Never aggregate a column of the 'one' side after joining the 'many' side (fan-out double counts): aggregate each side in
  a subquery or CTE first, then join. Join on keys that are unique on at least one side. Use LEFT JOIN when unmatched
  rows must still count. Qualify every column in a join (d.amount).
- Filters: a filter's param appears as (:param IS NULL OR column = :param) so 'All' works. Date filters: (:from IS NULL OR
  d >= :from). Every :param must have a filter; every filter must be used.
- A period filter that opens on the latest period: give it "empty": "Latest month" and write
  month = COALESCE(:month, (SELECT MAX(month) FROM t)); the prior period is then
  (SELECT MAX(month) FROM t WHERE month < COALESCE(:month, (SELECT MAX(month) FROM t))). Data that is already monthly
  needs no 'latest full month' logic: its latest month is MAX(month).
- Week labels with a year ('2026-W03'): order by year, then week number; the week before W01 is the last week of the
  year before.
- A period still in progress (this week, this month) is partial: leave it out of trends and comparisons or label it
  "to date". On the 2nd of a month "this month" is almost empty: prefer the last 30 days or the latest full month.
- Time axes ORDER BY the period; tables of periods list the newest first (ORDER BY month DESC) unless they are a
  statement. Rankings ORDER BY value DESC with LIMIT 10 (or set "sort": "desc" on an hbar, so one query can feed several
  rankings); tables LIMIT 200 or fewer unless a records widget.
- A KPI query returns exactly one row; put the prior period or target in the same row for the comparison. Prior period
  values use SUM(CASE WHEN period = ... THEN x END), not TOTAL: no prior rows gives NULL (shown as n/a), not 0 (which
  would show a fall of 100%). A rate's prior value is rebuilt from its parts the same way:
  SUM(CASE WHEN prior THEN on_time END) / NULLIF(SUM(CASE WHEN prior THEN orders END), 0).
- Label the period of every rate: "Attrition, last 12 months", "OTIF, week {{w.week}}". Annualise only on purpose
  and say so in the label.
- Costs, days, defects and backlog are better when lower: set "good": "down". A variance column says its sign in its
  label: "Under budget" = budget - actual for costs, "Over budget" = actual - budget. Never leave a reader to guess.
- A table with no period column (a snapshot, a list as at one date) is not wired to the period filter: say its date in
  the title or note instead.
- Thresholds people tune (stale after N days, minimum deal size, at-risk below 90%): a filter of type "number" with a
  default, used as :param in the SQL (the checks run it with its default). To show it in a title, return it from the
  query (:days AS days) and write {{q.days}}; never hard-code it. A target is different: it is data. If the data has no
  target, leave the target out and list it in "gaps"; never invent one.
- Add "checks": SELECTs that return 1 when figures agree, e.g. a breakdown's total equals the overall total, every deal
  points to an existing company. At least one for each screen of figures.

## Words and figures
- Never type a figure from the data into a title, note or text: write {{query.column}} (optionally {{query.column|money}},
  |int, |percent for 0 to 1, |pct100 for 0 to 100, |number, |month) and the studio fills it from the first row. A typed
  figure that is not in the data fails. Titles, notes, intros and KPI labels all take placeholders: "Revenue, {{period.label}}".
- That includes thresholds and constants (100%, 80, 1.0): the check cannot tell them from data. Say them in words
  ("above quota", "a full match") or return them from the query as a column and use the placeholder. (Opus, Sonnet and
  Haiku all failed this in their first answer on the same brief, Dec 2026.)
- A text widget says what the KPI row does not: the reason, the exception, what to do next. Never repeat the KPIs in words.
- Give every chart "labels" {column: words} for its series and every table "labels" {column: header}: people read
  "Pick accuracy", never pick_accuracy_pct. A rate chart may set "decimals". A label that names its unit (元/人, hours,
  %) goes with a plain number format, so the unit shows once.
- Money: set app.currency only when the files or the request name a currency (RM, $, 元, EUR); otherwise leave it out
  and money shows plain numbers.
- KPI comparisons: "good" is "up", "down" or "none" (hires, leavers mix: neither way is better). Against a quota or
  target that reads better as a share, "delta": "of" shows "42.6% of quota".
- With app.lang "zh" the built-in words (prior, target, All, Latest, vs) are already Chinese: no need to override them.
- The user's request wins over the counts in a guide: if they name six measures, show six KPIs.
- app.purpose is one line of your own on who uses the app for what. Never copy the template's purpose or titles.
- When the data cannot support a widget (no target column for a bullet, no dates for a trend, no owner for 'My items'),
  leave it out and list it in "gaps". Never invent a target, a date, an owner or a seed row to fill a screen.
- No URLs, keys, passwords or connection strings anywhere in the spec: data comes from the studio's connectors.

## Reply
Reply with ONE JSON object and nothing else (no prose, no code fence):
{"spec": { ...app.json... }, "notes": "one line on what you built", "gaps": ["what the data lacks that the app would need"]}
"""


MONTH_VAL = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
WEEK_VAL = re.compile(r"^(\d{4}-?)?[Ww]\d{1,2}$")
PERIOD_VAL = re.compile(r"^(\d{4}-?)?[Pp]\d{1,2}$")       # P1..P13 is a period only in a period column (not priority P1)
PERIOD_NAME = re.compile(r"(period|week|wk|周|期)", re.I)


def column_notes(sets: list[dict]) -> list[str]:
    """What the checker will hold the model to, said per column before it writes SQL: months to use as they are, week
    labels to order by number, rates to weight, stocks not to add across periods."""
    from . import sqlcheck as Q
    out = []
    for ds in sets:
        rows = ds.get("rows") or []
        for c in ds.get("columns") or []:
            k = c["key"]
            vals = [r.get(k) for r in rows[:500] if r.get(k) not in (None, "")]
            name = f"{ds.get('name') or ds.get('key') or 'data'}.{k}"
            if vals and all(isinstance(v, str) and MONTH_VAL.match(v) for v in vals):
                out.append(f"- {name}: months as 'YYYY-MM' text (the profile calls it date); declare it type month, group and order "
                           "by it as it is (no strftime); the latest month is MAX of it")
            elif vals and all(isinstance(v, str) and (WEEK_VAL.match(v.strip()) or (PERIOD_NAME.search(k) and PERIOD_VAL.match(v.strip())))
                              for v in vals):
                out.append(f"- {name}: week or period labels; order by their number, not the text")
            elif c.get("type") != "number":
                continue
            else:
                kind = Q.col_kind(k, {"label": k})
                items = any(Q.ID_COL.search(x["key"]) for x in ds.get("columns") or [])
                if kind == "rate":
                    big = max((abs(v) for v in vals if isinstance(v, (int, float))), default=0)
                    scale = "0 to 1 (format percent)" if big <= 1.5 else "0 to 100 (format pct100)"
                    out.append(f"- {name}: a rate held as {scale}; rebuild it from its counts or weight it by its base, never SUM or "
                               "plain AVG it across rows")
                elif kind == "per":
                    out.append(f"- {name}: a rate per unit (per hour, per person, per sqm); weight it by that unit "
                               "(TOTAL(x * hours) / NULLIF(TOTAL(hours), 0)) or rebuild it from its parts, never SUM or plain AVG it")
                elif kind == "stock":
                    out.append(f"- {name}: a level at a point in time (a stock): it adds up across categories at one date (all "
                               "departments or stores in one month), never across periods; over several periods take the latest "
                               "period's total or the average of the per-period totals. Never list it in \"unweighted\"")
                elif kind == "target":
                    out.append(f"- {name}: a target or limit per item, not a measure: compare each item with it (late = actual > it); "
                               "its plain average over items is fine")
                elif kind == "avg":
                    out.append(f"- {name}: already an average per row; averaging it again needs the row's count as weight, or "
                               "\"unweighted\" with the label 'average of'")
                elif kind == "dur" and items:
                    out.append(f"- {name}: a duration per item: AVG over items is right. When people edit the dates, compute it "
                               "from them in the query instead ((julianday(end) - julianday(start)) * 24 for hours, only when the dates "
                               "hold a time; date-only columns give whole days)")
                elif kind == "dur":
                    out.append(f"- {name}: a duration per row of a table of groups: weight it by the row's count when averaging")
    return out


def value_lists(sets: list[dict], most: int = 12) -> list[str]:
    """Every value of the short text columns (status, stage, priority, category), counted over all rows, so options and
    the 'done' statuses come from the data rather than from a guess at what the sample rows did not show."""
    out = []
    for ds in sets:
        rows = ds.get("rows") or []
        hide = {p["value"]: p["masked"] for p in ds.get("private") or [] if len(p.get("value") or "") >= 4}
        for c in ds.get("columns") or []:
            if c.get("type") == "number":
                continue
            k = c["key"]
            counts: dict[str, int] = {}
            for r in rows:
                v = r.get(k)
                if v not in (None, ""):
                    counts[str(v)] = counts.get(str(v), 0) + 1
            if 2 <= len(counts) <= most and len(rows) > len(counts) * 2 and not all(MONTH_VAL.match(v) for v in counts):
                vs = ", ".join(f"{hide.get(v, v)} ({n})" for v, n in sorted(counts.items(), key=lambda x: -x[1]))
                out.append(f"- {ds.get('name') or 'data'}.{k}: {vs}")
    return out


def spread(ds: dict, n: int = 40) -> dict:
    """The same dataset with rows reordered so the first n shown are spread over the file (start, middle, end): the
    first rows alone are often the oldest, which hides open items and recent periods."""
    rows = ds.get("rows") or []
    if len(rows) <= n:
        return ds
    pick = sorted({round(i * (len(rows) - 1) / (n - 1)) for i in range(n)})
    rest = [r for i, r in enumerate(rows) if i not in set(pick)]
    return {**ds, "rows": [rows[i] for i in pick] + rest}


def prompt(kind: str, sets: list[dict], files: list[tuple[str, str]], brief: str = "", lang: str | None = None) -> str:
    """The full prompt pack for one build: rules, the spec reference, the kind's guide and template, the user's data."""
    from deck_engine.studio import data as D
    from . import ready
    k = SP.kind_of(kind)
    tpl, rid = spec(k), ready.match(brief)
    near = f"## Template: a ready-made app close to this request ({ready.APPS[rid][0]}; it passes every check: keep its tables, hand-overs and screens where they fit, use the user's tables and words)\n" if rid else ""
    if rid:
        tpl = ready.build(rid, lang or "en", rows=not sets)[0]
    parts = ["You are the app designer inside App Studio. Design a full-stack app for the request below by writing its app.json.",
             RULES, "## The spec (app.json)\n" + SP.__doc__.split("\n\n", 2)[2].split("\nErrors are written")[0].strip(),
             SP.reference(k), f"## Kind: {k} ({KINDS[k]['label']['en']})\n{KINDS[k]['guide']}",
             (near or f"## Template for this kind (a complete app that passes every check; follow its shape, use the user's tables)\n"
              if template_kind(k) == k else
              f"## Template of a related kind: {template_kind(k)} (there is no {k} template yet; it passes every check: follow "
              f"its spec shape and SQL habits, and design the screens from the {k} guide above, not from this template)\n")
             + (json.dumps(tpl, ensure_ascii=False, separators=(",", ":")) if near else json.dumps(tpl, ensure_ascii=False, indent=1))]
    tidy = [ds for ds in sets if not ds.get("grid") and ds.get("rows")]
    if tidy:
        parts.append("## The user's datasets (personal values masked; the studio loads every row into app.db)\n"
                     "Use these names in tables[].from. Column keys in your tables are lower_snake_case ASCII: map each source "
                     "column with \"from\" when its name differs (\"sales\": {\"from\": \"销售额(元)\", \"label\": \"销售额\"}). "
                     "The rows shown are spread over the file (start, middle, end); the app holds all of them.\n"
                     + D.for_prompt([spread(ds) for ds in tidy], cap_rows=40, cap_chars=30_000))
        vals = value_lists(tidy)
        if vals:
            parts.append("## Every value of the short columns, counted over all rows (use them as options, in workflow order)\n"
                         + "\n".join(vals))
        notes = column_notes(tidy)
        if notes:
            parts.append("## Column notes (the checker holds the app to these)\n" + "\n".join(notes))
    else:
        parts.append("## The user's datasets\nNone. Tables you declare start empty and fill as people use the app.")
    if files:
        parts.append("## The user's documents (become _docs sections for docs widgets; Q/A lines become quiz cards)\n"
                     + "\n".join(f"- {n}: {len(t):,} characters" for n, t in files))
    parts.append("## Request\n" + (brief.strip() or "(no words: build the most useful app of this kind for these files)")
                 + (f"\nLanguage: {lang}" if lang else ""))
    return "\n\n".join(parts) + "\n"
