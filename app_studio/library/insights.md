# Insights dashboards and SQL accuracy

Rules for the App Engine prompt pack and checker, for the `insights` kind (and any app with KPIs or
charts). Drawn from Evidence (chart props, metrics, comparisons), Lightdash (metric types, fan-out
refusal), Cube (measures, multi-fact joins, time shift), Superset (chart taxonomy, KPI charts), Vanna
(context beats model) and Defog sql-eval (result-based grading, gold SQL idioms). Written in our own
words; no code copied. Source list with commits: `oss-insights.json`.

The SQLite behaviours below were checked on SQLite 3.50 (Python 3.13) against fictional data, and
the exemplar in section 7 passes the checks it describes.

Sections 1 to 4 and 6 are prompt-pack material. Section 5 is the checker. Section 8 lists gaps found
in the current runtime.

---

## 1. Chart catalogue: question shape to chart

Pick the chart from the question, not from the data. Each row lists the runtime kind
(`static/charts.js`: line, area, bar, stacked, hbar, donut, scatter, funnel, bullet, waterfall,
heatmap) and the fields the query must return.

| Question shape | Typical ask | Chart | Required fields | Sort and limit | Notes |
|---|---|---|---|---|---|
| Single figure | "How much this month?" | kpi | value (one cell) | one row | Add a comparison (section 2). |
| Trend | "How is it moving?" | line | x = time bucket, y = 1 to 3 metrics in one unit; series optional (6 values max) | x ascending, no limit | Full run of buckets (a month spine, as in the `trend` query of section 7). Use bar instead when 12 or fewer period totals. |
| Composition over time | "Which channel grew?" | stacked (or area) | x = time bucket, y = 1 metric, series = category | x ascending; series by size | Parts must add up to the total. 6 series max, fold the rest into Other. |
| Ranking | "Which are biggest?" | hbar | x = category, y = 1 metric | value descending, top 10, then an Other row when totals matter | Label the value on the bar. Ties broken by name. |
| Part of whole | "What share?" | donut (6 parts max, one period); hbar with a share column when more parts | x = category, y = 1 metric (share optional) | value descending | Parts disjoint and complete: they sum to the total (checked). No LIMIT without Other. No negative parts. |
| Distribution | "How spread out?" | bar over SQL bins | x = bin label, y = count; a bin_start column for order | bin order | Equal-width bins, 10 to 20 of them. State N and the median in text. |
| Correlation | "Does A move with B?" | scatter | x = number, y2 = number, label = entity; size optional | none | One row per entity, 8 points or more. Text says "moves with", never "causes". |
| Funnel | "Where do we lose them?" | funnel | x = stage, y = distinct count | explicit stage order column | Same entity at every stage; counts should not rise from one stage to the next (warn). Show step and overall conversion. |
| Cohort / retention | "Do new customers stay?" | heatmap | x = periods since start (0..N), y2 = cohort (start month), y = rate | cohort ascending, period ascending | Rate = active / cohort size. Periods not reached yet are NULL, not 0. Put cohort size in a table beside it. |
| Variance / bridge | "Why did it change?" | waterfall | x = step, y = change | start, drivers by size of change, end | First row = start total, last row = end total, middle rows = drivers. Start + drivers = end (checked). 8 drivers max, fold the rest. |
| Target vs actual | "Are we on target?" | bullet per category; line with y = [actual, target] over time; kpi with compare = target | x, y = [actual], target | value descending | Colour by the metric's good direction. Show % of target. |
| Two categories | "Which region in which month?" | heatmap | x, y2 = categories, y = metric | ordinal axes in order | Few cells per side (12 x 12 max). |
| Geo | "Where?" | hbar ranked by region, or heatmap region x month | as ranking | as ranking | No basemap: the app runs offline. A tile map needs bundled shapes; not now. |
| Lookup / detail | "Show me the rows" | table | columns | by impact (largest first), tiebreak on key | Search, sort, export CSV. |

Minimal widget fields (modelled on Evidence's chart props, named as in `spec.py` and `charts.js`):

- `{"type": "chart", "chart": "<kind>", "query", "title"}`
- `x`: category or time column. `y`: list of value columns. `series`: column that splits rows (long
  format). `y2`: scatter y or heatmap second category. `size`, `label`: scatter. `target`: bullet.
- `sort` (proposed): `data` (keep query order, the default), `x`, `value_desc`. Sorting belongs in
  SQL; `sort` only states intent so the checker can confirm the rows arrive that way.
- `limit` (proposed): only as a statement of the SQL's top N; the checker confirms the row count.
- `format`: number, int, money, percent (0..1), pct100 (0..100). `good`: up or down.

Chart rules the checker enforces:

- Every field names a column the query returns. Unknown `chart` fails (the runtime would draw a bar).
- Line and area x ascending with no missing buckets between first and last.
- Ordinal axes (months, stages, bins) in their own order; nominal axes (products, regions) by value.
- One unit per axis. No dual axes: two measures in different units go in two charts.
- The same category keeps the same colour on every chart of the app.

---

## 2. KPI cards

- One figure per card, read from one cell (`query.column`). Never typed, never computed in the page.
- The card names its period ("Oct 2026") and its comparison ("vs Sep 2026", "vs target").
- Comparison kinds:
  - prior period: the same length immediately before (month before, week before);
  - same period last year: for seasonal data;
  - target: from a targets table at the same grain and the same filter scope;
  - benchmark: the average of peers (optional, for per-entity screens).
- Delta: `abs = cur - base`; `pct = (cur - base) / ABS(base)`.
  - base NULL or 0: show "n/a" (or "new"), never +100% (Superset shows +/-100% here; we do not).
  - cur NULL: show "-" and no delta.
- Rates and margins: show the change in percentage points ("+1.4 pp"), not a percent change of a
  percent.
- Ratios are ratios of sums at the card's grain (revenue / distinct orders), never an average of
  per-row or per-group ratios.
- Colour comes from the metric's direction (`good: up | down`, like Evidence's `down_is_good`):
  - good direction beyond the neutral band: green; bad direction: red;
  - inside the neutral band (|pct| < 0.5% by default, or exactly 0): grey;
  - no direction declared: grey always.
  - Colour never works alone: show the sign and a word ("up 4.1%").
- Format: compact on the card (40.7k), exact in the tooltip. Percent change to 1 decimal. Counts
  without decimals. Currency from the app's currency setting.
- Sparkline: same metric, same filters, same grain, the 12 buckets ending at the card's period. No
  axes; mark the last point. It shows shape only; nobody reads values off it.
- Partial periods: the default period is the latest complete one. If the user picks a partial period,
  compare like for like (same number of days in the prior period) or label it "partial".
- Filter scope: when a filter has no column in the targets table (channel in the exemplar), hide
  the target and its delta while that filter is set. Showing a full-region target against one
  channel's sales is a wrong number.
- A row holds 3 to 5 cards, in this order: the outcome against target, then the drivers (volume,
  price), then health (margin, cost, returns).

---

## 3. Metrics: define once, reuse everywhere

What the three layers agree on:

- A metric is an aggregate over one column of one base table, with an optional row filter folded
  into the aggregate (Evidence and Lightdash `filter`, Cube `filters`).
- A derived metric is arithmetic over other metrics (`{revenue} / {orders}`), computed after
  aggregation, at whatever grain is asked for.
- Dimensions are the columns you can group by. One time column per table, with grains chosen at query
  time (day, week, month, quarter, year).
- Format, label, description and direction live with the metric, so every card and chart inherits
  them.
- Non-additive metrics (count distinct, average, ratio) cannot be summed across slices. Totals must
  be recomputed at total grain.
- Joins need a primary key on the "one" side. When two facts share dimensions but not each other
  (orders and targets), each is aggregated on its own and the results are joined on the shared
  dimensions (Cube multi-fact views). A merge that would multiply rows is refused, not repaired
  (Lightdash: "a refusal is the feature working").

### Smallest version for our spec

Tables gain three optional keys; the spec gains a `metrics` map.

```json
{
  "tables": {
    "orders":  {"grain": ["order_id"], "date": "order_date", "columns": {}},
    "targets": {"grain": ["month", "region"], "date": "month", "date_grain": "month", "columns": {}}
  },
  "metrics": {
    "revenue": {"table": "orders", "agg": "sum", "col": "revenue", "format": "money", "good": "up", "label": "Revenue"},
    "cost":    {"table": "orders", "agg": "sum", "col": "cost", "format": "money", "good": "down", "label": "Cost"},
    "web_revenue": {"table": "orders", "agg": "sum", "col": "revenue", "where": "channel = 'Web'", "format": "money"},
    "orders":  {"table": "orders", "agg": "count_distinct", "col": "order_id", "format": "int"},
    "margin":  {"expr": "({revenue} - {cost}) / {revenue}", "format": "percent", "good": "up"},
    "target":  {"table": "targets", "agg": "sum", "col": "target", "dims": ["region"]}
  }
}
```

- `grain`: the columns that make a row unique. Checked at load.
- `date`: the table's time column. `date_grain`: set when the table is already bucketed (targets by
  month), so it can only be compared at that grain or coarser.
- Metric keys: `table`, `agg` (sum, count, count_distinct, avg, min, max), `col`, `where` (a predicate
  on that table only), `expr` (over other metrics, no `where`), `format`, `good`, `label`, `dims` (when
  only some columns are valid slices, as for targets).
- Additive = `sum` or `count` with no `expr`. Everything else is non-additive.

How screens reuse it, in two steps:

- v0 (no compiler): metrics are declarations only. The checker computes each metric from its
  definition at the query's grain and filters, and compares it to any query column with the metric's
  name. That alone traces every figure to rows.
- v1 (small compiler in the studio, runtime unchanged): a widget may say
  `{"metric": "revenue", "by": "region", "grain": "month", "compare": "prior_period"}`. Before the
  checker runs, the studio expands it into a named SQL query in `app.json`, using the fixed SQLite
  templates below. The model writes SQL only for shapes the compiler does not cover, and those
  queries pass the same checks. This is Evidence's `metric=` pattern done at build time.

What the compiler owns (and the model therefore cannot get wrong): the filter idiom, date buckets,
the month spine, the period anchor, prior-period and last-year windows, TOTAL vs SUM, NULLIF on
denominators, ratio of sums, and the multi-fact pattern (aggregate each table to the shared grain,
then join on a key list built from both sides).

### Time grains in SQLite (dates stored as ISO text)

| Grain | Bucket expression | Label sorts correctly |
|---|---|---|
| day | `date(d)` | yes |
| week (Monday start) | `date(d, '-6 days', 'weekday 1')` | yes |
| month | `strftime('%Y-%m', d)` | yes |
| quarter | `strftime('%Y', d) \|\| '-Q' \|\| ((CAST(strftime('%m', d) AS INTEGER) + 2) / 3)` | yes (integer division wanted here) |
| year | `strftime('%Y', d)` | yes |

Do not use `strftime('%W')` for weeks: it splits the week of 2025-12-29 into week 52 and week 00.
Format labels for display in the page ("Oct 2026"), never in SQL, so the sort stays right.

---

## 4. SQL rules for the model (paste into the prompt pack)

The target is SQLite. Every rule here is checked (section 5).

1. Use only the tables and columns in the schema block. Strings in single quotes; double quotes are
   for identifiers only.
2. Declare `grain` for every query: the columns that make one result row unique. Aggregate to
   exactly that grain: every selected column that is not an aggregate is in GROUP BY.
3. Joins:
   - join only on columns that are unique on one side (a table's `grain`);
   - to combine facts at different grains (daily orders, monthly targets), aggregate each in its own
     CTE to the shared grain, then join;
   - build the key list from both sides (`SELECT k FROM a UNION SELECT k FROM t`) and LEFT JOIN each
     side to it, so a region with a target and no sales still shows.
4. Filters: `(:region IS NULL OR region = :region)`. An empty filter binds NULL. Parameters only,
   never string building. A table with no column for a filter (targets have no channel) returns NULL
   for its figures while that filter is set.
5. Dates:
   - stored as ISO text; bucket with the expressions in section 3;
   - relative windows anchor on the data, `(SELECT MAX(order_date) FROM orders)`, never `date('now')`,
     so the app shows the same numbers tomorrow;
   - the default period is the latest complete one.
6. Counting entities: `COUNT(DISTINCT order_id)` when the table is at line grain. `COUNT(*)` only
   when one row is one entity.
7. Ratios:
   - ratio of sums: `TOTAL(revenue - cost) / NULLIF(TOTAL(revenue), 0)`;
   - when both sides are integers, multiply by `1.0` or `CAST(... AS REAL)` first (`7/2` is 3 in
     SQLite).
8. NULLs:
   - actuals where none means zero: `TOTAL(x)` or `COALESCE(SUM(x), 0)`;
   - targets where none means unknown: `SUM(x)`, which stays NULL;
   - group keys: `COALESCE(region, '(blank)')`;
   - exclusions: `NOT EXISTS`, not `NOT IN` (one NULL in the list returns no rows);
   - `region != 'North'` also drops NULL regions; say `region IS NOT 'North'` if NULLs should stay.
9. WHERE filters rows before grouping. HAVING is only for conditions on aggregates.
10. Every query that feeds a chart or table has ORDER BY with a tiebreak (`ORDER BY revenue DESC,
    product`). LIMIT only with ORDER BY. Top N folds the rest into Other when shares or totals matter.
11. In any query with a join, qualify every column with its table alias.
12. Name output columns after the metric (`revenue`, `target`, `margin`), snake case.
13. Available: window functions, `FILTER (WHERE ...)` on aggregates, recursive CTEs. Avoid FULL OUTER
    JOIN (needs SQLite 3.39); use the key-list pattern in rule 3.

Give the model context, not cleverness. Vanna's tests went from about 3% to about 80% correct
by adding schema, column notes and verified example queries. Sql-eval puts metric definitions into
the question as instructions. So the prompt carries:

- the schema with `grain` and date columns;
- 10 sample values per text column;
- the metric definitions;
- 2 or 3 verified queries from the exemplar in section 7.

---

## 5. SQL checks on SQLite (the checker)

Run each query with every parameter set to NULL, then once per option of each select filter (cap
12 options per filter), then one mixed combination. Use a read-only connection with double-quoted
string literals switched off (`conn.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)`, Python 3.12
or later). Tolerance for equal sums: 0.005 absolute or 1e-9 relative.

FAIL means the build does not ship. WARN goes back to the model as a repair line and shows in the
report.

### Load time (once per app.db)

| Check | How | Level |
|---|---|---|
| Table grain is unique | `SELECT cols, COUNT(*) FROM t GROUP BY cols HAVING COUNT(*) > 1 LIMIT 1` returns nothing | FAIL |
| Number columns hold numbers | `SELECT COUNT(*) FROM t WHERE typeof(col) NOT IN ('integer','real','null')` = 0. Text numbers sort and compare as text: MAX of '9','10','100' is '9' | FAIL |
| Date columns are ISO | `COUNT(*) WHERE col IS NOT NULL AND date(col) IS NOT col` = 0 (month columns: `strftime('%Y-%m', col \|\| '-01') = col`). '03/15/2026' buckets to NULL | FAIL |
| Dates are plausible | MIN and MAX between 1900 and 2100 | WARN |
| Many NULLs in a dimension | share of NULL > 5% in a column used by a filter or group | WARN |

### Per query

| Error | What goes wrong | Cheap check | Level |
|---|---|---|---|
| Does not compile | missing table or column, syntax | `EXPLAIN <sql>` with all params NULL | FAIL |
| Writes or escapes | INSERT, PRAGMA, ATTACH, load_extension | prepare under an authorizer that allows read actions only | FAIL |
| Unbound parameters | `:p` not declared as a filter or query param; declared param unused | regex `(?<![:\w]):([A-Za-z_]\w*)` against declared names | FAIL |
| Double-quoted string or typo | `"revnue"` silently becomes the text 'revnue' | DQS off at prepare: it errors instead | FAIL |
| Ambiguous column | two tables share a name | SQLite errors at prepare; also lint unqualified columns in joins | prepare: FAIL; lint: WARN |
| Wrong grain / missing GROUP BY column | SQLite accepts bare columns and picks an arbitrary row: `SELECT region, product, SUM(revenue) ... GROUP BY region` runs | result rows unique on declared `grain` | FAIL |
| Fan-out join | rows multiply; joining daily orders to monthly targets counted the October target about 44 times (3,454,000 vs 78,000) | (a) uniqueness probe on the joined table's ON columns; (b) reconciliation below | (a) WARN; (b) FAIL |
| Breakdown does not add up | fan-out, inner join dropping keys, filter in the wrong place | for additive measures, SUM over rows = the KPI query's cell, same params (`reconcile`) | FAIL |
| Filter wired wrong or ignored | figures do not move with the filter, or double count | partition: sum over options of KPI(filter = option) = KPI(filter NULL). Short of the total while the column has NULLs: the NULL rows cannot be picked | over or short with no NULLs: FAIL; short with NULLs: WARN |
| Widget ignores a global filter | query has no `:param` for a filter on the screen | static | WARN (page shows "not filtered by Channel") |
| Integer division | `SUM(units) / COUNT(*)` truncates | a column with format percent, or a ratio or avg metric, whose non-NULL values are all integers; lint `/` without `1.0`, CAST or a REAL operand | probe: FAIL; lint: WARN |
| Division by zero | SQLite returns NULL silently | lint: denominator not wrapped in NULLIF | WARN |
| Average of averages | AVG over a column that is already an average or ratio | ratio metric recomputed from its parts at the query's grain vs the query's value | FAIL when it differs |
| COUNT vs COUNT DISTINCT | orders counted per line | metric agg vs table grain: COUNT(*) on a table whose grain is not the counted entity; v0 metric comparison catches the number | lint: WARN; metric mismatch: FAIL |
| Non-additive metric summed | sum of per-product distinct customers > total | never reconcile non-additive measures by sum; a table total row is recomputed at total grain | FAIL if a total row sums them |
| HAVING on a row column | `HAVING product = 'Kettle'` runs and gave North 90 where the true Kettle figure is 60 | lint: HAVING term not inside an aggregate and not in GROUP BY | WARN |
| NULL handling | NOT IN with a NULL returns nothing; `!=` drops NULL rows; SUM of no rows is NULL | lint NOT IN (subquery); KPI cell NULL with all params NULL | lint: WARN; NULL KPI: FAIL |
| NULL group keys | a blank bar or a dropped bucket | any NULL in `grain` columns of the result | WARN |
| String dates | text compare and bucketing go wrong | load-time ISO check above; lint `date('now')` and `CURRENT_DATE` | load: FAIL; 'now': WARN |
| Gaps in a time series | missing months connect across the gap | buckets between first and last x are complete | WARN |
| Partial last period | October full vs November half compared | the period's last bucket ends after the data's MAX date | WARN |
| Bridge does not close | waterfall ends at a different total | first + sum(middle) = last, and first and last equal their KPI cells | FAIL |
| Part of whole incomplete | donut of top 5 shown as 100% | donut or share query with LIMIT and no Other row, or parts not summing to total, or a negative part | FAIL |
| Nondeterministic rows | LIMIT without ORDER BY | static | FAIL |
| Unstable order | ORDER BY on a value with ties and no tiebreak | static, on queries with LIMIT | WARN |
| Truncated result | runtime returns 5000 rows max with `truncated: true` | a chart, KPI or text query truncated | FAIL (detail table: WARN, and the table says "first 5000") |
| Slow | runtime limit is 5 s | time on the full data | over 2 s: WARN; over 5 s: FAIL |
| Empty first screen | query returns no rows with all params NULL | static run | FAIL |
| Chart fields missing | `x`, `y`, `series`, `target` not in the result columns | compare names | FAIL |
| Text binding missing | `{{q.col}}`: q unknown, col unknown, or q returns more than one row | compare names and row count | FAIL |

Report line per check, in the style of the deck engine's `repair` lines, for example:
`by_region: revenue sums to 81430.00 but kpi.revenue is 40715.00 with month=2026-10 (fan-out or
double count)`.

---

## 6. Dashboard layout (manager first)

Top to bottom, first screen:

1. Header: the title, the period shown and the data date ("October 2026, data through 18 Nov 2026").
   Filters in one row: period first, then 2 or 3 dimensions, then reset. Every widget follows the
   filters, or says it does not.
2. One-line answer, bound to query cells: on or off target, by how much, and the biggest mover.
3. KPI row: 3 to 5 cards. The first is the outcome against target. The first one or two carry a
   sparkline.
4. Main chart, full width: the headline metric over the last 12 buckets against target or last
   year.
5. Breakdowns, two per row:
   - where the gap is: bullet by region against target;
   - why it changed: waterfall from last period to this one;
   - mix: top products (hbar), channel share (donut).
6. Detail table: the rows behind the figures, largest first, with search and CSV export.
7. Footer: source files, row counts, metric definitions, the data date.

Rules:

- The first screen answers "are we OK, where not, why". Deeper slices go on a second screen.
- 8 widgets at most on the first screen. One period and one set of filters for all of them.
- Titles say what is shown ("Revenue against target, last 12 months"). The answer line carries the
  finding.
- Sort categories by value. Keep ordinal axes (months, stages, bins) in order.
- At 360 px wide, cards wrap two per line and charts stack. Tables scroll inside their box.

---

## 7. Exemplar: insights dashboard spec (fictional sales data)

Tables: `orders(order_id, order_date, region, product, channel, units, revenue, cost)` and
`targets(month, region, target)`. All names and figures are fictional.

Tested on generated data (Jan 2025 to 18 Nov 2026, 4 regions, 12 products, 3 channels):

- every query compiles with DQS off;
- grain is unique in every result;
- by_region, by_product, by_channel, product_mix and detail sum to `kpi.revenue`, and by_region sums
  to `kpi.target`, for month in {latest default, 3 named months} x region in {all, North} x channel
  in {all, Web};
- the bridge closes; the region partition adds up;
- margin and aov come back REAL;
- the default month is 2026-10, because November is partial;
- `spec.validate` (the work-in-progress `app_studio/spec.py`) returns no errors and no warnings.

The period anchor CTE is repeated in each query on purpose: SQLite has no variables and each named
query must stand alone.

```json
{
  "version": 1,
  "app": {"title": "Sales insights (fictional data)", "kind": "insights", "lang": "en", "currency": "USD",
          "purpose": "Is revenue on target this month, where is the gap, and what changed since last month?"},
  "tables": {
    "orders": {"label": "Order lines", "key": "order_id", "grain": ["order_id"], "date": "order_date",
      "columns": {
        "order_id": {"type": "text", "label": "Order"},
        "order_date": {"type": "date", "label": "Date"},
        "region": {"type": "text", "label": "Region"},
        "product": {"type": "text", "label": "Product"},
        "channel": {"type": "text", "label": "Channel", "options": ["Web", "Store", "Partner"]},
        "units": {"type": "integer", "label": "Units"},
        "revenue": {"type": "money", "label": "Revenue"},
        "cost": {"type": "money", "label": "Cost"}}},
    "targets": {"label": "Monthly targets", "grain": ["month", "region"], "date": "month", "date_grain": "month",
      "columns": {
        "month": {"type": "month", "label": "Month"},
        "region": {"type": "text", "label": "Region"},
        "target": {"type": "money", "label": "Target"}}}
  },
  "metrics": {
    "revenue": {"table": "orders", "agg": "sum", "col": "revenue", "format": "money", "good": "up", "label": "Revenue"},
    "cost": {"table": "orders", "agg": "sum", "col": "cost", "format": "money", "good": "down", "label": "Cost"},
    "gross_profit": {"expr": "{revenue} - {cost}", "format": "money", "good": "up", "label": "Gross profit"},
    "margin": {"expr": "{gross_profit} / {revenue}", "format": "percent", "good": "up", "label": "Gross margin"},
    "orders": {"table": "orders", "agg": "count_distinct", "col": "order_id", "format": "int", "good": "up", "label": "Orders"},
    "aov": {"expr": "{revenue} / {orders}", "format": "money", "good": "up", "label": "Average order value"},
    "target": {"table": "targets", "agg": "sum", "col": "target", "format": "money", "label": "Target",
               "dims": ["region"], "note": "set per month and region; no channel split"}
  },
  "filters": [
    {"param": "month", "label": "Month", "type": "select",
     "options_sql": "SELECT DISTINCT strftime('%Y-%m', order_date) AS month FROM orders ORDER BY 1 DESC",
     "empty": "Latest full month"},
    {"param": "region", "label": "Region", "type": "select",
     "options_sql": "SELECT DISTINCT region FROM orders WHERE region IS NOT NULL ORDER BY 1"},
    {"param": "channel", "label": "Channel", "type": "select",
     "options_sql": "SELECT DISTINCT channel FROM orders WHERE channel IS NOT NULL ORDER BY 1",
     "note": "targets have no channel split, so target figures hide while a channel is chosen"}
  ],
  "queries": {
    "kpi": {
      "about": "One row: the chosen month (default: latest full month) against prior month, same month last year and target.",
      "grain": [],
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), per AS (SELECT m, strftime('%Y-%m', date(m || '-01', '-1 month')) AS pm, strftime('%Y-%m', date(m || '-01', '-12 months')) AS ly FROM p), o AS (SELECT strftime('%Y-%m', order_date) AS month, order_id, revenue, cost FROM orders WHERE (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel)) SELECT per.m AS month, per.pm AS prev_month, (SELECT MAX(order_date) FROM orders) AS data_through, TOTAL(o.revenue) FILTER (WHERE o.month = per.m) AS revenue, TOTAL(o.revenue) FILTER (WHERE o.month = per.pm) AS revenue_prev, TOTAL(o.revenue) FILTER (WHERE o.month = per.ly) AS revenue_ly, CASE WHEN :channel IS NULL THEN (SELECT SUM(t.target) FROM targets t WHERE t.month = per.m AND (:region IS NULL OR t.region = :region)) END AS target, COUNT(DISTINCT o.order_id) FILTER (WHERE o.month = per.m) AS orders, COUNT(DISTINCT o.order_id) FILTER (WHERE o.month = per.pm) AS orders_prev, TOTAL(o.revenue - o.cost) FILTER (WHERE o.month = per.m) / NULLIF(TOTAL(o.revenue) FILTER (WHERE o.month = per.m), 0) AS margin, TOTAL(o.revenue - o.cost) FILTER (WHERE o.month = per.pm) / NULLIF(TOTAL(o.revenue) FILTER (WHERE o.month = per.pm), 0) AS margin_prev, TOTAL(o.revenue) FILTER (WHERE o.month = per.m) / NULLIF(COUNT(DISTINCT o.order_id) FILTER (WHERE o.month = per.m), 0) AS aov, TOTAL(o.revenue) FILTER (WHERE o.month = per.pm) / NULLIF(COUNT(DISTINCT o.order_id) FILTER (WHERE o.month = per.pm), 0) AS aov_prev FROM per LEFT JOIN o ON o.month IN (per.m, per.pm, per.ly) GROUP BY per.m, per.pm, per.ly"
    },
    "trend": {
      "about": "Revenue and target for the 12 months up to the chosen month, one row per month, empty months as zero.",
      "grain": ["month"],
      "sql": "WITH RECURSIVE p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), spine(month, i) AS (SELECT m, 0 FROM p UNION ALL SELECT strftime('%Y-%m', date(month || '-01', '-1 month')), i + 1 FROM spine WHERE i < 11), a AS (SELECT strftime('%Y-%m', order_date) AS month, TOTAL(revenue) AS revenue FROM orders WHERE (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1), t AS (SELECT month, SUM(target) AS target FROM targets WHERE (:region IS NULL OR region = :region) GROUP BY 1) SELECT s.month, COALESCE(a.revenue, 0) AS revenue, CASE WHEN :channel IS NULL THEN t.target END AS target FROM spine s LEFT JOIN a ON a.month = s.month LEFT JOIN t ON t.month = s.month ORDER BY s.month"
    },
    "spark_revenue": {
      "about": "Same 12 months as trend, revenue only, for the KPI sparkline.",
      "grain": ["month"],
      "sql": "WITH RECURSIVE p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), spine(month, i) AS (SELECT m, 0 FROM p UNION ALL SELECT strftime('%Y-%m', date(month || '-01', '-1 month')), i + 1 FROM spine WHERE i < 11), a AS (SELECT strftime('%Y-%m', order_date) AS month, TOTAL(revenue) AS revenue FROM orders WHERE (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1) SELECT s.month, COALESCE(a.revenue, 0) AS revenue FROM spine s LEFT JOIN a ON a.month = s.month ORDER BY s.month"
    },
    "by_region": {
      "about": "Chosen month: revenue against target per region. Regions with a target and no sales still show.",
      "grain": ["region"],
      "reconcile": {"with": "kpi", "cols": {"revenue": "revenue", "target": "target"}},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), a AS (SELECT COALESCE(region, '(blank)') AS region, TOTAL(revenue) AS revenue FROM orders, p WHERE strftime('%Y-%m', order_date) = p.m AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1), t AS (SELECT region, SUM(target) AS target FROM targets, p WHERE month = p.m AND (:region IS NULL OR region = :region) GROUP BY 1), k AS (SELECT region FROM a UNION SELECT region FROM t) SELECT k.region, COALESCE(a.revenue, 0) AS revenue, CASE WHEN :channel IS NULL THEN t.target END AS target, CASE WHEN :channel IS NULL THEN COALESCE(a.revenue, 0) / NULLIF(t.target, 0) END AS pct_of_target FROM k LEFT JOIN a ON a.region = k.region LEFT JOIN t ON t.region = k.region ORDER BY revenue DESC, k.region"
    },
    "bridge": {
      "about": "Prior month revenue, the change by region, chosen month revenue. First plus changes equals last.",
      "grain": ["step"],
      "reconcile": {"bridge": true, "first": "kpi.revenue_prev", "last": "kpi.revenue"},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), per AS (SELECT m, strftime('%Y-%m', date(m || '-01', '-1 month')) AS pm FROM p), o AS (SELECT COALESCE(region, '(blank)') AS region, strftime('%Y-%m', order_date) AS month, revenue FROM orders, per WHERE strftime('%Y-%m', order_date) IN (per.m, per.pm) AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel)), r AS (SELECT o.region, TOTAL(o.revenue) FILTER (WHERE o.month = per.m) - TOTAL(o.revenue) FILTER (WHERE o.month = per.pm) AS change FROM o, per GROUP BY o.region), steps AS (SELECT 0 AS ord, 0 AS sk, per.pm AS step, (SELECT TOTAL(revenue) FROM o WHERE month = per.pm) AS change FROM per UNION ALL SELECT 1, -ABS(change), region, change FROM r UNION ALL SELECT 2, 0, per.m, (SELECT TOTAL(revenue) FROM o WHERE month = per.m) FROM per) SELECT step, change FROM steps ORDER BY ord, sk, step"
    },
    "by_product": {
      "about": "Chosen month: top 10 products by revenue, the rest folded into Other, with share of the month.",
      "grain": ["product"],
      "reconcile": {"with": "kpi", "cols": {"revenue": "revenue"}},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders), a AS (SELECT COALESCE(product, '(blank)') AS product, TOTAL(revenue) AS revenue FROM orders, p WHERE strftime('%Y-%m', order_date) = p.m AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1), r AS (SELECT product, revenue, ROW_NUMBER() OVER (ORDER BY revenue DESC, product) AS rk FROM a) SELECT CASE WHEN rk <= 10 THEN product ELSE 'Other' END AS product, TOTAL(revenue) AS revenue, TOTAL(revenue) / NULLIF((SELECT TOTAL(revenue) FROM a), 0) AS share FROM r GROUP BY 1 ORDER BY MIN(rk)"
    },
    "by_channel": {
      "about": "Chosen month: revenue by channel (part of whole, every channel, sums to the month).",
      "grain": ["channel"],
      "reconcile": {"with": "kpi", "cols": {"revenue": "revenue"}},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders) SELECT COALESCE(channel, '(blank)') AS channel, TOTAL(revenue) AS revenue FROM orders, p WHERE strftime('%Y-%m', order_date) = p.m AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1 ORDER BY revenue DESC, channel"
    },
    "product_mix": {
      "about": "Chosen month: per product revenue, gross margin and units, for the scatter.",
      "grain": ["product"],
      "reconcile": {"with": "kpi", "cols": {"revenue": "revenue"}},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders) SELECT COALESCE(product, '(blank)') AS product, TOTAL(revenue) AS revenue, TOTAL(revenue - cost) / NULLIF(TOTAL(revenue), 0) AS margin, TOTAL(units) AS units FROM orders, p WHERE strftime('%Y-%m', order_date) = p.m AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) GROUP BY 1 ORDER BY revenue DESC, product"
    },
    "detail": {
      "about": "Chosen month: the order lines behind every figure above, largest first.",
      "grain": ["order_id"],
      "reconcile": {"with": "kpi", "cols": {"revenue": "revenue"}},
      "sql": "WITH p AS (SELECT COALESCE(:month, CASE WHEN strftime('%d', date(MAX(order_date), '+1 day')) = '01' THEN strftime('%Y-%m', MAX(order_date)) ELSE strftime('%Y-%m', date(MAX(order_date), 'start of month', '-1 day')) END) AS m FROM orders) SELECT order_id, order_date, region, product, channel, units, revenue, cost, revenue - cost AS gross_profit FROM orders, p WHERE strftime('%Y-%m', order_date) = p.m AND (:region IS NULL OR region = :region) AND (:channel IS NULL OR channel = :channel) ORDER BY revenue DESC, order_id"
    }
  },
  "checks": [
    {"about": "one target per month and region (a duplicate would double the target)",
     "sql": "SELECT COUNT(*) = 0 AS ok FROM (SELECT month, region FROM targets GROUP BY month, region HAVING COUNT(*) > 1)"},
    {"about": "every order date is an ISO date",
     "sql": "SELECT COUNT(*) = 0 AS ok FROM orders WHERE order_date IS NOT NULL AND date(order_date) IS NOT order_date"}
  ],
  "screens": [
    {"id": "overview", "title": "Overview", "widgets": [
      {"type": "text", "text": "{{kpi.month}}: revenue {{kpi.revenue|money}} against a target of {{kpi.target|money}}. Data through {{kpi.data_through}}."},
      {"type": "kpis", "items": [
        {"label": "Revenue vs target", "query": "kpi", "value": "revenue", "target": "target", "format": "money", "good": "up", "spark": {"query": "spark_revenue", "x": "month", "y": "revenue"}},
        {"label": "Revenue vs prior month", "query": "kpi", "value": "revenue", "compare": "revenue_prev", "compare_label": "{{kpi.prev_month}}", "format": "money", "good": "up"},
        {"label": "Gross margin", "query": "kpi", "value": "margin", "compare": "margin_prev", "delta": "pp", "format": "percent", "good": "up"},
        {"label": "Orders", "query": "kpi", "value": "orders", "compare": "orders_prev", "format": "int", "good": "up"},
        {"label": "Average order value", "query": "kpi", "value": "aov", "compare": "aov_prev", "format": "money", "good": "up"}]},
      {"type": "chart", "chart": "line", "title": "Revenue against target, last 12 months", "query": "trend", "x": "month", "y": ["revenue", "target"], "format": "money"},
      {"type": "chart", "chart": "bullet", "title": "Region: revenue against target", "query": "by_region", "x": "region", "y": ["revenue"], "target": "target", "format": "money", "good": "up"},
      {"type": "chart", "chart": "waterfall", "title": "What changed since last month, by region", "query": "bridge", "x": "step", "y": ["change"], "format": "money"},
      {"type": "chart", "chart": "hbar", "title": "Top products by revenue", "query": "by_product", "x": "product", "y": ["revenue"], "format": "money", "sort": "data"},
      {"type": "chart", "chart": "donut", "title": "Revenue by channel", "query": "by_channel", "x": "channel", "y": ["revenue"], "format": "money"},
      {"type": "table", "title": "Order lines this month", "query": "detail", "formats": {"revenue": "money", "cost": "money", "gross_profit": "money"}}
    ]},
    {"id": "products", "title": "Products", "widgets": [
      {"type": "chart", "chart": "scatter", "title": "Revenue against gross margin by product", "query": "product_mix", "x": "revenue", "y2": "margin", "size": "units", "label": "product", "format": "money"},
      {"type": "table", "title": "Product mix", "query": "product_mix", "formats": {"revenue": "money", "margin": "percent", "units": "int"}}
    ]}
  ]
}
```

Names follow `spec.py` and `runtime/server.py` as they stood on 2026-12-02:

- `edit` (not `editable`), `options_sql` (not `from_sql`);
- widget `kpis` with items, `chart` for the chart kind, `format`;
- column type `integer`;
- `checks` for spec-level assertions.

New keys this outline proposes (not yet read by `spec.py`):

- `tables.*.grain`, `tables.*.date`, `tables.*.date_grain`;
- `metrics`;
- `queries.*.grain`, `queries.*.reconcile`;
- `filters.*.empty`;
- KPI item fields `compare_label`, `delta: "pp"`, `spark`;
- chart `sort`;
- table `formats`.

Until the checker reads `reconcile`, the same rule can be written as a `checks` entry. That works only
with filters empty, so the reconcile key is still worth adding.

---

## 8. Gaps found in the current runtime (`runtime/server.py`, `static/charts.js`)

- `Charts.draw` falls back to a bar chart for an unknown `kind`. The checker must reject unknown
  kinds.
- `waterfall` reads a NULL step as 0 and does not check that the bridge closes. The checker does
  that (section 5).
- `bullet` colours actual below target as bad whatever the metric. Cost or days-late targets need
  `good: down`.
- `run_sql` caps rows at 5000 and only sets `truncated`. KPI, chart and text widgets must refuse a
  truncated result, not draw part of it (Law 8).
- `bind` sends an empty parameter as NULL, so the `(:p IS NULL OR col = :p)` idiom is required.
  `options_sql` usually leaves out NULL, so NULL rows can only be seen with the filter empty.
- `read_conn` could switch off double-quoted string literals
  (`setconfig(SQLITE_DBCONFIG_DQS_DML, False)`, Python 3.12 or later), so a typo in a column name
  fails instead of returning the typo as text.
