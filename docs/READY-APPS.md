# Ready-made apps

Fourteen whole systems that open in seconds, in Chinese or English, with invented rows or empty. No model and no key.

| Group | Apps |
|-------|------|
| Run the business | `erp`, `expenses`, `contracts` |
| Customers and service | `crm360`, `servicedesk` |
| People and plans | `projects`, `hr`, `bookings`, `goals` |
| Site and equipment | `assets`, `inspections`, `dcroom` (data room in 3D) |
| Design | `parts3d` (3D parts, STL), `designdesk` |

## Open one

1. App page, "Ready-made apps": Open with examples, Start empty, or Tables as CSV (blank tables with the right columns).
2. The front page: "an ERP for orders and stock". It offers the app when there are no papers; with papers it builds from them.
3. `python -m app_studio ready` lists them; `python -m app_studio ready erp --lang zh --empty -o out/erp` writes the folder; `python -m app_studio serve out/erp` runs it.

A downloaded app is a folder with `server.py`, `app.json`, `app.db` and `static/`. It needs Python and nothing else.

## What each of them can do

- Hand-overs: a button that writes the next record (Ship writes a stock move, Make the invoice copies the lines). All of it or none of it, and one undo takes it back.
- Notes with `@` link any record; both sides show the link. `Ctrl+K` searches every table.
- A4 pages to print or save as PDF. Calculated columns. Boards, calendar, charts, exports to CSV and Excel.
- `space`: boxes and cylinders in 3D from the rows of a table, turned by dragging, saved as STL.
- Every change carries a name and a time and can be undone.

## Where the ideas come from

macro.com (AGPL-3.0) was studied for what people can do in it: one search, links in notes, one set of records for mail, tasks and customers.
No code, text or picture of it was used, because the AGPL would then cover this repo. The CRM patterns are in `app_studio/library/crm.md`.

## Add an app

1. Write `app_studio/ready/<id>.py` with `build(lang)` on the helpers in `_dsl.py`; add a line to `APPS` with the words that should find it.
2. Dates are days from today (`a.day(-30)`), so examples never get old.
3. Both languages must score 100, with rows and empty: `pytest tests/test_ready_apps.py`. A list that is empty when all filters are on All is a fault.
4. `python -m app_studio ready --thumbs`, then look at every screen.

## Not in them

No accounts or rights per person, no e-mail sending, no bank or tax filing, one file per app (SQLite, one office). The ERP is not an accounting system: it has
invoices, payments and a simple profit view, no ledger.
