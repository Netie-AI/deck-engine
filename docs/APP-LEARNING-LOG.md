# App Studio learning log

What each harness round found and what changed because of it. A round is: fresh agents play the caller model
(they read the prompt pack from `python -m app_studio prompt --kind <kind> --data <folder>` and reply with one
app.json), the studio builds and governs each reply, and a second set of probes plants known mistakes to see
whether the checker catches them. The templates in `app_studio/kinds/<kind>/spec.json` (moban) must still
score 100 after every change; the tests in `tests/test_app_checks.py` keep each rule below from coming back.

Example data in every round is fictional and says so.

## Round 1 (2026-12)

Datasets: HR attrition (monthly headcount, leavers, hires; departments), ops weekly (OTIF, pick accuracy,
backlog by week and site), finance month end (P&L lines, cash by month), sales pipeline (deals, quota).

### First tries

| Case | Score | Fails | What failed |
|------|-------|-------|-------------|
| HR attrition | 96 | 0 | one warning |
| Ops weekly | 100 | 0 | |
| Finance month end | 100 | 0 | |
| Sales pipeline (CRM) | 0 | 5 | all five were false alarms of the checker |

A score of 100 on three of four looked good until the probes ran: the checker passed specs that showed wrong
figures. The scores were measuring the checker's blind spots as much as the apps.

### Missed errors (the checker passed them; now each fails)

- A bridge (waterfall) whose middle steps had the wrong sign still closed, because only first + changes =
  last was tested. Now `reconcile.first` and `reconcile.last` tie the bridge's ends to named KPI cells.
- A typed figure (97.5, not in the data) in a title passed. Now every number in titles, notes, intros, KPI labels and text must be a data cell (or the cell x 100
  or / 100), a number in the user's own words, a small whole number (31 or less) or a year. Everything else is
  bound with `{{query.column}}`.
- `AVG(otif_pct)` over all rows, also when hidden in a CTE (`otif_pct / 100.0 AS otif`, then `AVG(otif)`).
  Rates are rebuilt from counts or weighted by their base; a plain average is allowed only when the query lists
  the column in `unweighted` and the label says "average of".
- `SUM(headcount)` across months. A stock (headcount, backlog, balance, cash, inventory, open roles, open
  pipeline) is a level at a point in time: take the latest period or an average.
- A placeholder with a typo (`{{totals.revenu}}`) in a title rendered as text. Every text field is now checked
  for placeholders that name a real query column.
- Fields the runtime does not know (`metrics`, `date_grain`, `colour`) did nothing and said nothing. The spec
  now has a field registry (`spec.FIELDS`); an unknown field is a warning that lists the fields that exist.

### False alarms (the checker failed good specs; now fixed)

- Columns that are empty in the source were flagged as an app bug; now a warning that names the source column.
- A partition check (the filter's values add up to All) ran on ratio columns, which never add up; it now runs on
  additive columns only (flows, counts, money), judged from the column's own SQL expression.
- Integer division is now judged by the output column's own expression, not by any division in the query.

### Screen defects (read from the screenshots, now fixed in the runtime)

- Month axes cut to "2026-." on bar charts. Month, date and week categories now print as Jan, Feb with the
  year under the first label and at each change of year; other labels wrap to two lines before they are cut.
- Legends and table headers showed raw column names (`pick_accuracy_pct`), and one table header showed another
  table's label for a column with the same name. Labels now come from the widget's `labels`, then the table that
  owns the column, then a label every table agrees on, else the name made readable with acronyms (OTIF, KPI,
  YTD, EBITDA).
- OTIF and pick accuracy (92% to 99%) were drawn on a 0 to 100% axis, so the line looked flat. A line axis now
  fits the data unless zero is close; an area chart still starts at zero.
- A half-width widget left alone in a row left an empty half panel; the last widget in a row now takes the rest.
- "Set your name" showed on a read-only dashboard; it now shows only when a filter or an editable column uses
  `me`, and a form that needs the name asks for it before saving (no "local user" in the history).
- KPI deltas: rates show percentage points, a zero base shows the difference instead of "n/a", a change that
  rounds to zero is neutral (no red 0.0%), and `target_label` names the target ("vs quota").
- Table columns show the same number of decimals on every row (no "1%" next to "0.9%"); `total_col` rows are
  bold; `sortable: false` keeps a statement's order.

Found while reading the screens after those fixes, and fixed too:

- Axis ticks on a 2.5 step printed 102.5 as "103"; ticks now step by 1, 2 or 5 and carry the digits their
  step needs. Money axes said "RM 0.0"; small money values keep their cents (RM 12.50).
- The latest month was dropped when axis labels thinned out; the last label is now always drawn and the one
  before it gives way.
- Months inside text, KPI comparisons, tables and bridge labels printed raw ("vs 2026-10", "Headcount
  2025-12" broken across two lines); they now read "vs Oct 2026" and stay on one line.
- Order numbers printed with thousands separators (10,512); identifier columns (_id, _no, _code) print as
  they are and align left.
- A donut stretched to a full row put its values at the far edge; a short ranking or bullet chart next to a
  taller chart left half its panel empty. Values now sit next to the names, and few-row charts spread their
  rows (bars keep their thickness).
- A month column was a plain text box in forms, so the browser walk's save failed (and a person had to know
  to type 2026-11). It is now a month picker, with YYYY-MM as the hint where a browser has none.

### Prompt pack changes

`pack.RULES` gained: month columns used as they are (no strftime on 'YYYY-MM'), week labels ordered by number,
rate weighting, stocks never added across periods, prior period with SUM so a missing prior is n/a, cost
variance signs, snapshot tables kept off the period filter, thresholds as number filters, labels for every
chart and table, placeholders in titles, purpose in the model's own words, and "leave it out and list it in
gaps" when the data cannot support a widget. The CRM guide now asks for a bar (not a funnel) for open deals
by stage. `pack.column_notes()` adds per-column notes to the prompt (months, week labels, rates with their
scale, per-hour figures, stocks), so the model reads the rule next to the column it applies to.

### Round-1 final specs re-checked with the new rules (browser walk included)

| Case | Score | Fails | Warnings |
|------|-------|-------|----------|
| HR attrition | 92 | 0 | 2: unknown fields `metrics`, `date_grain` |
| Ops weekly | 76 | 1: plain AVG of inventory accuracy over the sites | 1: unknown field |
| Finance month end | 80 | 0 | 5: unknown fields; three snapshot queries wired to the month filter go empty |
| Sales pipeline (CRM) | 76 | 0 | 6: the data has no activities, contacts or next steps, so those widgets are empty |

The templates (insights, crm) score 100 with 0 warnings. A round-1 spec that scored 100 before now shows
what it got wrong; that is the point of the new rules, and round 2 measures whether the new pack prevents it.

## Round 2 (2026-12)

Fresh agents played the caller model again: no Cursor API key yet, and the round was asked to run without it. Same
four datasets, plus two new ones: IT service desk tickets (kind tracker, which has no template of its own and follows
the CRM template) and a Chinese monthly store report (lang zh, Chinese headers such as 销售额(元)). Each agent read only
the prompt pack, wrote app.json, ran the check, repaired up to three times, built the app, read the screenshots and
recounted the figures from the CSV by hand.

### First tries

| Case | Round 1 first try | Round 2 first try | Round 2 final |
|------|-------------------|-------------------|---------------|
| HR attrition | 96 | 100 | 100 |
| Ops weekly | 100 | 16: plain AVG of pick rate and inventory accuracy over sites (4 fails) | 100 after 1 repair |
| Finance month end | 100 | 100 | 100 |
| Sales pipeline (CRM) | 0 (5 false alarms) | 52: 1 false alarm (a number filter run as NULL) | 72: 7 warnings for columns people fill in |
| IT tickets (new, tracker) | - | 100 | 100 |
| Chinese stores (new, zh) | - | 52: a false alarm on a two-key join; a store name charted as a number | 100, with an unreadable heatmap |

Round 1 first tries scored high because the checker was blind. In round 2 the ops first try scored 16 because the
new rules held the model to weighting, and one repair fixed it. Every final figure the agents recounted by hand was
right (attrition 13.7%, 15 open and 10 overdue tickets, 46.2% within SLA, open pipeline 6,720, store sales 2,256,100
against 2,346,000). What round 2 found was a checker that still passed one wrong spec shape, raised two false alarms,
and a runtime that left people stuck in their workflow.

### Missed errors (now caught)

- A level averaged across categories. The column note put `avg_headcount` under "per item: label it average of", so
  the HR probe wrote `AVG(avg_headcount)` over departments, listed it in `unweighted`, and showed 68.5% attrition
  for 13.7%. Columns are now classed once (`sqlcheck.col_kind`: rate, per-unit rate, stock, target, average,
  duration), a stock is judged before an `avg_` name, the note says a stock adds up across categories at one date,
  and an AVG of a stock over a table with no period fails whether or not it is listed in `unweighted`.
- A ratio averaged row by row, written inline: `AVG(1.0 * sales / orders)` for 客单价 or `AVG(sales / area)` for
  坪效. It fails with "divide the totals".
- An average of averages, or of a duration per row in a table of groups (`AVG(dock_to_stock_h)` over sites), warns.
  A duration per item (per ticket) and a target per item (`sla_hours`) average plainly and stay quiet.
- A rate per unit (lines per hour) got "base: orders, headcount, revenue" in its repair line; it now says hours.
- Heatmap: the pack said y2 is the value, the runtime draws y2 as the row category. The zh agent followed the pack
  and shipped 88 rows labelled 0.8815... at a score of 100. The field doc is corrected, a numeric y2 fails and more
  than 30 rows warn.
- Status values the data does not use (a guessed New and Assigned) were a warning while 13 tickets matched no lane
  or filter. Now a fail that names the data's own values.
- The templates set MYR and the finance agent copied it though no file named a currency. A currency the files and
  the request do not name is now a warning; template data says its currency in a README.
- A label that names its unit (人效（元/人）) with format money showed the unit twice: a warning.

### False alarms (now quiet)

- Number filters ran as NULL in the checks, so `:min_age AS threshold` failed as "empty in every row". Checks now
  run a number filter at its default.
- A join on two keys (`ON pr.store = r.store AND pr.month = per.pm`) failed as a fan-out because only the first
  equality was read. Every equality on a joined alias now counts toward its key (not a `:param`, which is NULL on All).
- Columns and tables people fill in (next step, activities) cost 4 points each, so an honest CRM topped out at 72
  and a model chasing the score would delete its activity log. They are now info lines that cost nothing, and a
  screen widget that waits for such a table is info too.

### Workflow gaps (now in the runtime)

- Moving a ticket to Resolved left its resolved date empty, so it never counted as resolved anywhere. A date column
  can now carry `"stamp": {"when": "status", "in": ["Resolved", "Closed"]}`: the server fills it when the row
  reaches those values (board or form) and clears it on reopen, with history and undo. `"after": "opened"` refuses
  a resolved date before the opened date.
- Text keys like IT-4129 number themselves when a new row leaves them empty; the form shows the next number.
- A required choice starts empty instead of silently taking the first option (Category was always Access).
- A 'my' screen opened before the person has a name says it shows everyone, with the button to set the name.
- Board: lane headers say what they count ("7 deals · RM 826,000", not "4 690"); seven lanes fit without sideways
  scroll; done lanes show their latest 6 cards and "Show N more" (a 57-card Resolved lane made a 5,000 px page);
  overdue cards are marked.
- Pickers list by name, not by the table's sort. `serve` refused nothing when a second app took a busy port on
  Windows; the server now asks for exclusive use and moves to the next free port. The phone screenshot is taken
  before the walk adds its test record.

### Screen defects (fixed)

- Tables: headers wrap, long text wraps, more than 7 columns tighten, and a wide table shows a shadow on the side
  with more columns. The 9-column ops site table and the 16-column zh detail now fit.
- Compact labels keep 3 significant digits (13.4K, ¥2.74万, not 13K four times).
- A rate line spans at least 5 points: pick accuracy from 99.2% to 99.8% no longer looks like a collapse.
- A waterfall whose steps are small next to its totals starts at a baseline with a break mark; `good: down` and
  `none` colour the steps.
- Chinese screens: label widths count CJK characters wide (store names stay in the card), months read 2026年10月,
  the bullet reads 目标达成 104.4%, and Other and "% of previous" are in Chinese.
- Scatter labels no longer overlap, bubbles clear the axis labels, and `x_format` gives the x axis its own format
  (margin % against revenue in RM).
- hbar draws several series with a legend, and `"sort": "desc"` lets one query feed several rankings.
- KPI: `"delta": "of"` shows "42.6% of quota", `"good": "none"` is neutral, rates in words keep one decimal (15.0%).
- Thinned axis labels count back from the last label, so the spacing is even.

### Prompt pack changes

- Data profile: rows spread over the file (start, middle, end), not only the oldest; every value of short columns
  with its count, so statuses and stages come from the data; ASCII keys mapped with "from" for Chinese headers.
- Column notes per class: rate (with its scale), per-unit rate (weight by the unit), stock (adds across categories,
  not periods, never unweighted), target, average, duration (computed from dates when people edit them).
- RULES: the base of a per-unit rate; averages of averages; stocks across categories; durations computed from
  dates; done statuses named once from the data; the latest-period COALESCE pattern; week labels across a year;
  partial periods; tables of periods newest first; hbar sort; prior rates rebuilt from their parts; every rate says
  its period; thresholds (number filters, shown via a query column) against targets (data, never invented);
  `|pct100`; a text line says what the KPIs do not; a unit in a label means format number; currency only when named;
  good none and delta of; zh built-in words; the request wins over a guide's counts; status stamps, after, auto keys.
- Tracker guide: done statuses from the data, a stamped done date, the last 30 days instead of an early-month
  "this month", the current week marked partial.
- Templates (still 100, browser walk included): the CRM stale rule is a number filter shown in its title (no
  hard-coded 21), the insights bridge names its value column, its text line no longer repeats the KPIs, its scatter
  formats each axis, and each template's data folder says it is fictional and names its currency.

### Probes (round 2)

Planted in copies of the round-2 final specs and checked on the round-2 data (`out/r2fix/probes/run.py`): 13 of 13
behave. Since then they live in the repo as a CI test: `tests/probes/probes.json` on four small
fictional sets (hr, ops, stores, tickets), run by `tests/test_app_probes.py` (CI job `render`); each base scores 100
first, and each probe hits only its own rule.

| Probe | Expected | Result |
|-------|----------|--------|
| AVG(avg_headcount) over departments, listed unweighted (HR) | fail | caught |
| TOTAL(staff) across months (员工人数) | fail | caught |
| AVG(1.0 * sales / orders) for 客单价 | fail | caught |
| AVG(1.0 * sales / area) for 坪效 | fail | caught |
| AVG(pick_rate_lph) over sites | fail, base hours | caught |
| AVG(dock_to_stock_h) over sites | warning | caught |
| Guessed statuses New, Assigned | fail | caught |
| Heatmap y2 a number column | fail | caught |
| Currency set though nothing names one | warning | caught |
| `:min_age AS threshold` with a number filter (CRM first try) | quiet | quiet |
| Self-join on store and prior month (zh first try) | quiet | quiet |
| AVG(sla_hours) over tickets | quiet | quiet |
| AVG(resolution_hours) over tickets | quiet | quiet |

### Round-2 final specs under the new rules (browser walk)

| Case | Score | What it says |
|------|-------|--------------|
| HR | 100 | |
| Ops | 96 | 1 warning: AVG of a per-site duration; list it in unweighted (its label already says "average of") |
| Finance | 100 | |
| CRM | 100 (was 72) | 6 info lines for columns and tables people fill in |
| IT tickets | 100 | rebuilt with stamps on the resolved date |
| Chinese stores | 72 | the heatmap fail and the unit shown twice (2 warnings); with the heatmap fixed, 92 |

Tests: `tests/test_app_checks.py` (21, one per rule above and round 1's), `tests/test_app_server.py` (7: stamps,
after, key numbering, link message, busy port).

### Still open

- Region rows rounded one by one add to 3,551 against the KPI's 3,549; a total row or a note would settle it.
- Tracker template added (`app_studio/kinds/tracker/`, issue #22): stamped done date, `after` date order, numbered
  keys (TRK-101), overdue and due in 7 days from today, done in the last 30 days, the current week marked so far,
  owner rows reconciled to the team total. 100 with 0 warnings; its browser walk runs in CI.
- A plain-text account column turned into a companies table (from the deals dataset, keyed on the account) works
  but is neither documented nor tested.
- `mid` (a heatmap that turns at 100%) works in the runtime but no checked spec uses it yet.

### Next round

Round 3: add the tracker template first, then the six datasets plus one new kind of data, fresh agents (or the
Cursor API once a key is in `~/.deck-studio/.env`), and compare first tries and probes with rounds 1 and 2.

## Round 3 (2026-12-03, issue #39)

Fresh agents (Claude Code subagents on plan usage, no API key) acted as the caller model. Each read only the prompt
the studio writes (`python -m app_studio prompt --kind K --data D --brief B`) and returned app.json; the studio
checked it on the same data. Data: the four fictional probe sets in `tests/probes/data` (hr, ops, stores in Chinese,
tickets) and one new kind of data for the new tracker template (the tickets set as a tracker). Checks ran without
the browser walk on the VM; the walk runs in CI. Reports and specs are in `out/r3/` (not in the repo).

### First tries

| Case | Kind | First try | After repair | Rounds |
|------|------|-----------|--------------|--------|
| HR (departments + monthly staff, 员工人数 / 离职人数) | insights | 100 | | 0 |
| Ops (sites, pick rate, dock to stock) | insights | 100 | | 0 |
| Stores (zh: 销售额, 客单价, 坪效) | insights | 100 | | 0 |
| IT tickets as a tracker | tracker | 100, then 88 under rule `dayhours` | 92, then 100 once `intdiv` stopped a false alarm | 1 |

All four first tries scored 100 under the round-2 rules, so the score alone hid the two real errors below. Each
spec and each agent's notes were read by hand.

### Missed errors (now caught or fixed)

- **Hours from date-only columns.** The tracker agent judged SLA as `(julianday(resolved) - julianday(opened)) * 24 >
  sla_hours` on columns that hold dates without a time, so a ticket opened and closed the next day reads 24 h (T-1:
  filed 6 h, shown 24 h, counted as a breach of its 8 h SLA). The prompt pack itself told it to compute durations
  from dates. New rule `dayhours` (warning) in `sqlcheck.day_hours`; the pack line and the duration column note now
  say date-only columns give whole days. After the repair the agent used the filed `resolution_hours` and fell back
  to days.
- **离职人数 read as a stock.** Any column whose Chinese name holds 人数 was a stock, so leavers (a flow that adds up
  over months) were too: the column note told the HR agent never to total leavers across months (its app has no
  leavers-over-the-period figure), and a correct `TOTAL(leavers)` over months failed `stock`. `col_kind` now leaves
  flows (离职, 入职, 新增, 新招, 招聘, 流失, 辞职, 退休, 到岗, 净增) out of stocks; 员工人数 is still a stock.

### False alarms (now quiet)

- `intdiv` fired on `COUNT(*) FILTER (WHERE ... sla_hours / 24.0 ...)`: the slash is in the filter, the column is a
  count. A COUNT column is no longer read as a ratio; a real whole-number division still warns.

### Probes (round 3)

Five probes added to `tests/probes/probes.json` (18 in all with round 2's 13; each runs in CI): leavers summed across
months stays quiet; hours from date-only columns warns; days from date-only columns stays quiet; a COUNT with a
division in its filter stays quiet; a real integer division still warns. The first two fail on the round-2 code.

### Harness findings (not about specs)

- A CI job for the App Studio suites (issue #20, now part of job `render`) found the browser walk itself flaky: about 1 run in 6 the app server stopped
  answering mid-walk (requests to `api/q/...` and `api/t/...` pending, two server threads stuck inside
  `sqlite3.connect` / `PRAGMA query_only`), reported as "the records list has no Add button". Only when the walk ran
  in the same process as the earlier studio tests. Fix (issue #38): the walk runs the app's own `server.py` in its
  own process, as people run it. See PR #28 for the counts.
- Templates that count back from `date('now')` rot on static data (issue #34): the CRM template drops to 96 about 90
  days after its data ends. The template test moves dated data to today.

### Next round

Round 4: the six round-2 datasets (not on this VM; bring them from the laptop as fictional copies into
`tests/probes/data`), a research or handbook kind, and the Cursor API once a key is set. Read every spec, not just
the score: round 3's two real errors both scored 100.

## Battle on the hard pack with the Claude shim, 15 Dec 2026

Data: examples/inputs/hc-hard-zh (fictional, the shapes of the real monthly 资源管控 files: snapshot sheets
with a summary block above the header, months as columns, a two-row header, a headerless sheet, text
numbers). Writer: `DECK_STUDIO_PROVIDER=shim` (Claude through Anthropic's OpenAI-compatible endpoint):
Haiku writes and makes the first repair, Sonnet the later repairs. `python -m app_studio.battle`.

| Case (kind) | Round 1: first -> final | Round 2: first -> final |
|---|---|---|
| insights 资源管控看板 | 76 -> 76 (warnings never sent back) | 8 (3 fails) -> 100 after 2 rounds (Haiku, Sonnet) |
| release 释放计划 (tracker) | 40 (3 fails) -> 100 after 1 | 100 first answer |
| supplier 分包供应商 (crm) | studio crashed (spec.validate bug) | 100 first answer |
| visa 工签到期 (tracker) | 60 (1 fail) -> 80 after 1 | 100 first answer |
| settle 结算分析 (insights) | 56 (2 fails) -> 100 after 1 | 100 first answer |

What changed between the rounds (Opus reading round 1):
- Hard sheets are made tidy by rules before the model sees them (`studio/shape.py`): the round 1 model
  got tables that were already tidy, so this is in both rounds; without it the snapshot sheets read as
  "untidy" and the worklog header was a data row.
- Repairs now run until the score reaches DECK_STUDIO_APP_TARGET (90), not only until no fail: round 1
  insights stopped at 76 with six warnings (partitions that did not add up).
- The repair keeps the better of (fails, score), and escalates to the strong route from round 2.
- `spec.validate` crashed on a text column typed as number (map object sliced): fixed.
- The UI walk sets the user's name first (the app asks for it in the top right), as a person would: the
  visa form was failing on "请先设置你的名字", which no spec change could fix.
- lessons.py carried round 1's first-answer fails (grain of list queries) into round 2's prompt: the three
  trackers and the CRM were right the first time.

Cross-check: the Haiku-written dashboard shows 1,108.2 人月 for 2026 (932.2 settled + 176.0 forecast) and
773.2 额度, 143.3%; the rules path (exports.compute) and the Excel SUMIFS recalculated in LibreOffice and in
Excel give the same numbers.

Checked in the real apps on the MSI laptop: Excel opens the workbook, formulas compute the same totals,
charts needed three fixes found only there (axes hidden by openpyxl's delete flag, text categories written as
numbers, a single-series line listing every month in the legend; charts side by side overlapped; legend over
the title). PowerPoint opens the deck; it labels empty stacked segments 0.0 where Chrome did not (now left
empty). Word: not checked, a Microsoft account sign-in window opened over Word and computer use may not
close it.

## Driving the App tab without a key, 22 Dec 2026

Data: examples/inputs/ops-review-zh through the page, request: track issues and actions, filter by status and owner, see what is
overdue. The rules floor scored 96 and answered a different question: the longest table (monthly KPIs) became the editable list.
Fixed in `floor.py`: the main table is chosen by role (status 4, due 2, owner 1, then length); roles and additive columns are read from
the header too, since a Chinese header gets a made-up column name; due list with days late, open rows first; filters reach every
figure. `data.untidy` read a task list with sparse notes as a form, so the tracker template's own CSV gave an empty notes app.
Score after: 100 on the eight sample sets tried. The lesson is the one of round 3: a high score does not say the app answers the request.
