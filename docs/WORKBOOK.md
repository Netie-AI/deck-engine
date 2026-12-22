# Workbook lane: files and a sentence in, a proven Excel workbook and dashboard out

Code: `doc_studio/workbook/`. Page: `/doc/workbook/`. Tests: `tests/test_workbook.py`.

## What it promises

1. Every figure is SQL over the files. Totals, shares, growth and rates are also live Excel formulas.
2. Where a column has both, the engine computes the formula itself (`calc.py`) and compares it with the SQL, cell by cell.
   One difference and the book is not written.
3. When LibreOffice is on the computer, the finished file is recalculated with the cached values taken out, and every formula
   cell must give the same value. Without it the report says so (`recalculated: null`). It is never shown as a pass.
4. Every book carries a check against the file: what the pages count plus what was left out equals the raw column total.
5. What the files cannot tell is asked. Nobody has to answer: each question has a default, and the book lists question, answer
   and who gave it (page Definitions).

Months that are not over (the current one, and planned months after it) are asked about and left out by default.

Not promised: that the definition is the right one. SQL and formula can agree on a wrong rule. That is what the questions are for.

## Steps (each saved by `studio/harness.py`, a stopped run resumes)

| Step | Does | Without a model |
|------|------|-----------------|
| read | xlsx, csv, sqlite or DMS rows into SQLite; joins two-row headers, keeps codes as text, leaves total rows out and counts them, adds a long table when months are columns (whole-row figures such as "used so far" stay out of it, they would be added once per month) | same |
| ontology | role of each column (key, code, time, dimension, measure, stock, rate, person, text), what one row is, how tables join with the share of rows that find a partner | same, all measured |
| understand | figure, plan, time, splits, then the questions | rules |
| outline | pages and shared views; every view must run | the rules' layout |
| page | one page at a time; errors go back up to 3 times; a page that never holds is left out and named | the rules' layout |
| build, verify | workbook, dashboard, report.json | same |

The rules' layout is always built first and must hold. A model only replaces it with pages that run. The model gets column names,
roles, ranges, and the values of dimensions; never rows, names of people, codes or free text (`onto.text`). A figure typed into
words is refused (`plan.typed`). A parameter nobody gave is marked "Assumed, please confirm" and is a yellow cell.

## Spec

`resolve.py` has the field list. A spec is JSON: `views` (one definition, one place), `params` (yellow cells, `:id` in SQL and
`{p:id}` in formulas), `sheets` of blocks (findings, kpis, table, matrix, chart, text) and `checks` (two SELECTs that must agree).
Formulas are written over names (`={now}/{was}-1`), never over cell addresses. `spec.json` next to the workbook is what next
month needs: `rerun` runs it on new files and refuses, by name, when a table or column is gone.

## Commands

```
python -m doc_studio.workbook guess  orders.csv targets.csv -p "Quarterly revenue by region, what is growing"
python -m doc_studio.workbook build  orders.csv targets.csv -p "..." -a red=10% -o out/book
python -m doc_studio.workbook rerun  out/book/spec.json orders.csv targets.csv -o out/next
python -m doc_studio.workbook build  --dms http://127.0.0.1:8091 --space SPACE --table TABLE -p "..."
python -m doc_studio.workbook prompt orders.csv          (exactly what a model would read)
```

The model is the studio's (`studio/provider.py`), including any OpenAI-compatible address such as the CLI shim:
`DECK_STUDIO_PROVIDER=custom`, `DECK_STUDIO_LLM_BASE_URL`, `DECK_STUDIO_LLM_MODEL`.

## Examples and the demo pack

`doc_studio/workbook/examples/`: `catalog.json` lists them (files, request, answers, what to look at), `data.py` writes the
manpower files from a fixed seed, `review.json` and `rolling.json` are the two full specs, `expected.json` holds the figures of
every example. All data is invented.

| Example | Files | Made by |
|---------|-------|---------|
| manpower-review | 7 (need sheet, timesheets, projects, quota, last year, forecasts, calendar) | its spec, 14 pages |
| manpower-rolling | the same 7 | its spec, one yellow sheet that departments fill in |
| need-ask | the need sheet alone | rules, after 6 questions |
| sales-quarter | orders and targets | rules |
| settlement-quota | two small tables | rules |

```
python -m doc_studio.workbook demo -o out/demo                        build all, compare with expected.json, name what moved
python -m doc_studio.workbook demo -o out/demo --zip out/demo-pack.zip   the demo pack: data, requests, finished books, a guide
python -m doc_studio.workbook demo --approve                          write expected.json anew, after looking at the books
```

The same files, request and date give the same bytes (`today` in the spec fixes the date). In the page, one click on an example
loads its files and request. `data.truth()` works out what was planted (two rows written twice, a wrong staff number, five people
without an order, over-hours, self-approval, an unplanned November) without the engine; a test looks for each in the workbook.
To add one: a line in `catalog.json`, files or a spec, then `demo ID --approve`.

## How to ask for a hard one

Say these five things and leave the layout to the engine. It asks for the rest.

1. Goal: the decision it is for. "Stop teams from using more support days than their quota without anyone noticing."
2. Readers and rhythm: "The head on the 10th of each month, each team lead before that, the coordinator every day."
3. Judgements: what is bad and who acts. "Over quota, growing 20 percent, or plan and actual apart: red, with the team's name."
4. Rules only your company knows: "One month of work is approved hours over working days times 8. A person without an order may not book."
5. Limits: "Days only, no money. Keep last month's pages."

## Limits

- A check compares two ways to a figure. It cannot see a month that is filled with a forecast instead of the settled value; only
  somebody who knows the file can say so.
- 60,000 rows per page, one minute per query. More is refused, not cut.
- Formula functions are a fixed list; no macros, no pivot tables, no links to other workbooks.
- `resolve`, `calc`, `book`, `dash` and `verify` import nothing from the studio, so another tool can carry them.
