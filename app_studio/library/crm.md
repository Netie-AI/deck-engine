# CRM and everyday business apps

Library note for the App Engine prompt pack. Studied read-only on 2026-12-02: marmelab/atomic-crm (MIT),
twentyhq/twenty (AGPL, docs and data model only, patterns only), krayin/laravel-crm (MIT) and the
baserow/baserow business templates (MIT core). Commits and paths are in oss-crm.json. Everything below is
written in our own words; no code was copied.

How to read it: "Rule" lines are for the model that writes the app spec. "Runtime" lines describe what the
fixed runtime (app_studio/runtime) does today. "Gap" lines are things the runtime does not do yet.

## 0. The rules that matter most

1. The stage list is data. A `stages` table holds name, position, probability and outcome (open, won,
   lost). Probability lives on the stage, never typed per deal. SQL joins on `stages.outcome`; it never
   compares a stage name such as 'Won'.
2. Every open deal has one planned next step: an activity with done = 0 and a due date. "No next step"
   is the first sign of a stale deal.
3. One `activities` table holds calls, emails, meetings, notes and tasks. done = 1 is history,
   done = 0 is a to-do. One form, one timeline, one to-do list.
4. Defaults do the typing: owner = me, date = today, stage = first stage, kind = Call.
5. Every choice is a select (options or ref). No free text where a list exists.
6. Unique columns stop duplicates before they exist: company name, company domain, contact email.
   The error offers "open the existing record", not "try again".
7. Every write is audited (who, when, before, after) and can be undone. A record that other records
   point at cannot be deleted. People archive (active = 0) instead of deleting.
8. Closing a deal asks for the facts: closed on (default today) and, when lost, a reason from a list.
9. Import checks every row before it writes any row, shows new / update / skip / error counts, and
   undoes as one step.
10. A `data_checks` query lists every record that breaks a data rule. An empty list is the goal and the
    manager screen shows it.

## 1. The minimal CRM data model

Six tables cover most small teams. Types are the spec column types (text, integer, number, money,
percent, date, month, boolean, email, phone, url). "Req" means required.

### team (people who own records)

| Column | Type | Req | Notes |
|---|---|---|---|
| name | text, key | yes | The value the app uses for "me"; it must match exactly (see gap 1). |
| email | email, unique | no | |
| role | text, options Rep, Manager | yes | default Rep |
| active | boolean | no | default 1. Leavers are set to 0, never deleted (their history stays). |

### companies

| Column | Type | Req | Notes |
|---|---|---|---|
| id | integer, key | auto | |
| name | text, unique | yes | Duplicate check is case-insensitive. |
| domain | text, unique | no | Stored as example.com: no scheme, no www, no path. Best dedupe key. |
| industry | text, options | no | Short list, "Other" last. |
| size | text, options 1-10, 11-50, 51-200, 201-1000, 1000+ | no | Bands, not a raw number (imports map numbers into bands). |
| city, country | text | no | |
| owner | text, ref team | yes | default me |
| active | boolean | no | default 1; archive flag |
| created_on | date | no | default today |

### contacts

| Column | Type | Req | Notes |
|---|---|---|---|
| id | integer, key | auto | |
| name | text | yes | One name column. Import joins first and last name into it. |
| email | email, unique | no | Lower-case. Main dedupe key. |
| phone | phone | no | Kept as typed. |
| job_title | text | no | |
| company_id | integer, ref companies | no | A person can exist before we know the company. |
| owner | text, ref team | yes | default me |
| active | boolean | no | default 1 |
| created_on | date | no | default today |

### stages (read-only for reps; seeded)

| Column | Type | Req | Notes |
|---|---|---|---|
| name | text, key | yes | Same strings as deals.stage options, same order. |
| position | integer, unique | yes | Board and chart order. |
| probability | integer 0-100, format pct100 | yes | Used for the weighted forecast. |
| outcome | text, options open, won, lost | yes | The only thing SQL tests. |

### deals

| Column | Type | Req | Notes |
|---|---|---|---|
| id | integer, key | auto | |
| name | text | yes | Short: "Northwind renewal". |
| company_id | integer, ref companies | yes | Every deal belongs to one company. |
| contact_id | integer, ref contacts | no | The main contact. Others show through activities. |
| stage | text, options = stage names | yes | default the first open stage |
| amount | money, min 0 | yes | 0 is allowed but listed in data checks. One currency per app (app.currency). |
| expected_close | date | yes | Forecast needs it. |
| owner | text, ref team | yes | default me |
| source | text, options | no | Referral, Website, Outbound, Event, Partner, Other |
| closed_on | date | when won or lost | Gap: stamp it automatically. |
| lost_reason | text, options | when lost | Price, Timing, Competitor, No decision, No budget, Other |
| created_on | date | no | default today; used for cycle time and stale checks |

### activities (log and to-do in one table)

| Column | Type | Req | Notes |
|---|---|---|---|
| id | integer, key | auto | |
| kind | text, options Call, Email, Meeting, Note, Task | yes | default Call |
| subject | text | yes | "What happened" or "what to do". |
| on_date | date | yes | default today. For a to-do it is the due date. |
| done | boolean | no | 1 = it happened, 0 = planned next step |
| deal_id | integer, ref deals | one of the three | Gap: rule "at least one of deal, contact, company". |
| contact_id | integer, ref contacts | one of the three | |
| company_id | integer, ref companies | one of the three | |
| owner | text, ref team | yes | default me |
| notes | text, long | no | |

### Relations

- companies 1 to many contacts (contacts.company_id)
- companies 1 to many deals (deals.company_id, required)
- contacts 1 to many deals as main contact (deals.contact_id)
- stages 1 to many deals (deals.stage = stages.name)
- deals, contacts, companies 1 to many activities (three nullable refs)
- team 1 to many companies, contacts, deals, activities (owner)

Every relation is many-to-one with a single key column, so any join from the child side never multiplies
rows. Totals are always computed from the deals or activities side.

### Left out on purpose

- Many contacts per deal as an array (atomic-crm stores contact_ids as an array): arrays break joins and
  counts. Use the main contact plus activities.
- Notes and tasks that point at several record types through link tables (Twenty's note and task
  "targets"): three nullable refs on one activities table do the same job with plain SQL.
- Separate contact_notes and deal_notes tables (atomic-crm): one activities table gives one timeline.
- Custom-field engines (Krayin attribute values, Twenty metadata): the model writes real columns.
- Tags as arrays, products and quotes, several pipelines: add later as their own tables (line items,
  a pipeline column on stages and deals) only when the user asks.

### Normalise on save and on import

- Emails: trim, lower-case.
- Domains: lower-case, drop http(s)://, www. and anything after the first slash (Twenty imports
  https://www.domain.com/about as domain.com).
- Names: trim, collapse double spaces. The runtime already trims text values.
- Money: strip currency signs and thousands separators.

## 2. Stages and probabilities

Default stage list (5 to 7 stages is the range the Twenty docs recommend):

| Stage | Position | Probability | Outcome | Entry rule (put it in the help text) |
|---|---|---|---|---|
| Lead | 1 | 10 | open | A named company and a reason to talk. |
| Qualified | 2 | 25 | open | Need, budget holder and timing confirmed. |
| Proposal | 3 | 50 | open | A priced proposal was sent. |
| Negotiation | 4 | 75 | open | They are discussing terms or contract. |
| Won | 5 | 100 | won | Signed. closed_on required. |
| Lost | 6 | 0 | lost | closed_on and lost_reason required. |

What the sources do, and why we do it differently:

- atomic-crm keeps weights inside the chart code (0.2, 0.5, 0.8 and 0.3 for "delayed"), so users never
  see them and cannot change them.
- Krayin seeds every open stage at 100 percent, which makes the weighted forecast equal the raw pipeline.
- Twenty has no probability field; its docs show adding one by workflow, with 10, 25, 40, 60, 80, 100, 0.
- So: probabilities live in a visible table, rise with position, Won is 100, Lost is 0.
- "Delayed" or "On hold" is not a stage. A slipping deal keeps its stage and gets a later expected
  close date; the stale list shows it.

Runtime: the board takes its lanes from the options of the grouped column, so the stage names exist twice
(deals.stage options and stages rows). Rule: governance checks both lists are equal and in the same order.
Gap: board lanes read from a ref table ordered by a position column, which removes the duplicate.

## 3. Workflows and screens

### 3.1 What a rep does every day, in the fewest clicks

| Task | Where | Clicks | How it stays right |
|---|---|---|---|
| See what to do today | My day (home screen) | 0 | Overdue, today and this week next steps, mine by default (owner filter default me). |
| Log a call | Log form on My day or on the record page | 1 field + 1 click | kind = Call, date = today, owner = me, done = 1 are defaults; pick the deal from a list. |
| Set the next step | Next-step form under the log form | 2 fields + 1 click | kind = Task, done = 0; due date required. Gap: default "tomorrow", quick picks tomorrow / next week (atomic-crm has postpone buttons). |
| Finish a next step | My day row | 2 today (open row, tick Done, save) | Gap: a Done button on the row (1 click) and Snooze. |
| Move a stage | Pipeline board | 1 drag, or the "move to" select on the card | Audit row written; toast with Undo. Won or Lost should ask for closed_on and reason (Krayin shows a small dialog). |
| Add a deal | Deals list "Add" or quick add | 4 fields | Stage, owner, date default. Company picked from a list; a new company goes through the duplicate check first. |
| See my deals that are slipping | My day: "deals that need attention" | 0 | stale_deals query with reasons in words. |
| Fix a wrong value | Record drawer | change + save | Validation message names the field; History shows the change with Undo. |

### 3.2 What a manager reads

| Measure | Definition (the SQL must match these words) | Widget |
|---|---|---|
| Open pipeline | Count and sum of amount of deals whose stage outcome is open. | kpis |
| Pipeline by stage | Same, per open stage, in stage order, zero rows shown as zero. | bar chart (amount, weighted) |
| Weighted forecast | Sum of amount x probability / 100 over open deals, by expected close month. A past expected date counts in the current month and also shows in the stale list. | stacked chart (won, weighted) |
| Won this quarter | Sum of amount of won deals with closed_on in this quarter; compare with last quarter. | kpis with compare |
| Win rate | Won / (won + lost) by count, deals closed in the last 90 days. Open deals never count. Show the number of closed deals next to it; a rate on 2 deals is noise. | kpis, table per owner |
| Stale deals | Open and any of: no next step, next step overdue, close date passed, no done activity for N days (default 14). Reasons listed in words. | table |
| Activity by owner | Done activities in the last 7 days per active team member, by kind, zeros included. | stacked chart |
| Why we lose | Lost deals in the last 180 days by lost_reason, "(no reason given)" counted, not hidden. | hbar chart |
| Data to fix | data_checks query. | table |

Krayin flags a "rotten" deal by days since it was created (default 30). That flags young busy deals and
misses old quiet ones. Measure quiet days from the last done activity, and fall back to created_on only
when there is no activity.

### 3.3 Screens the runtime needs

- My day: kpis (overdue, due today, deals with no next step), next-step table, deals that need attention,
  log form, next-step form. This is the default screen for a rep.
- Pipeline board: lanes = open stages in order, lane header = count and sum; cards show company, amount,
  expected close, owner. Gap: weighted sum per lane, a red mark when the next step is missing or late,
  Won and Lost as narrow drop zones.
- Record page (deal, company, contact): fields with inline edit, related lists (contacts, deals,
  activities), history with undo. Runtime: the record drawer already shows the edit form, related lists
  with Add (the ref is preset) and history with Undo. Gap: related activities sorted newest first as a
  timeline, a Log and a Next-step form preset with the record id, and a stage stepper for deals.
- Lists with saved filters: one records widget per table plus named queries as saved views (My open deals,
  Closing this month, Stale, Won this quarter, Lost this quarter, Contacts without activity for 60 days,
  Companies with open deals). Baserow ships each template with 5 to 20 such named views; they are the
  main way people find work. Gap: show saved views as chips above one list.
- Quick add: only required fields plus a few marked ones (Krayin marks fields with a quick_add flag),
  defaults filled, "save and add another". Runtime: a form widget with a fields list does this today.
- Find: one box over companies (name, domain), contacts (name, email) and deals (name).
- Sales review: kpis, pipeline by stage, forecast, win rate by owner, activity by owner, stale deals,
  lost reasons, data to fix, latest activity.
- Import: see section 5.
- Empty states lead to the next action (atomic-crm's dashboard is a setup stepper until there is a
  contact, then until there is a first note).

## 4. CRUD rules that keep the data right

Required fields
- Mark only what the business cannot work without (see the model). Each required field has a default
  when one exists (owner, dates, stage, kind), so required rarely means extra typing.
- The form marks required fields and still lets people press Save; the server answers with every
  missing field by label ("required: Company, Expected close").

Choices
- options for short fixed lists (stage, kind, size, reason); ref for lists that grow (company, contact,
  owner). A ref shows the title of the target row and stores its key.
- Never accept a value outside the list. Import maps labels and values case-insensitively (atomic-crm
  matches option value or label); an unknown value is an error to fix, not a silent blank.

Defaults
- owner = me, created_on / on_date = today, stage = first open stage, kind = Call, done = 1 in the log
  form and 0 in the next-step form (form defaults act as hidden fixed values).
- Gap: relative dates (today+1, today+7) and "first open stage" computed from the stages table.

Inline edit
- One click into a field, Enter saves, Escape cancels. A save writes one audit row and shows a toast with
  Undo. Board moves and checkbox ticks are inline edits too.

Validation messages
- Name the field, say what is allowed, show the bad value: "Amount must be a number (got '12k')",
  "Stage must be one of: Lead, Qualified, ...". Show it next to the field and keep what the user typed.
  The runtime already does this for numbers, dates, emails, options, min and max.
- Cross-field rules (Twenty has a rule language for this): closed_on when the outcome is won or lost,
  lost_reason when lost, closed_on empty while open, expected_close not before created_on.
  Gap: required_if and a server-side stamp of closed_on. Until then the data_checks query lists them.

Duplicates
- Check on create and on edit, before saving: company name and domain, contact email (Twenty makes
  domain and primary email unique; Krayin makes person email and phone and company name unique).
- The message links to the existing record ("Company 'Northwind' already exists. Open"). The runtime
  does this for unique columns today.
- Near duplicates (case, spaces, "Ltd" vs "Limited") go to data_checks with both ids. Merging is a
  manual step: keep the older record, move child rows to it, archive the other (atomic-crm merges contacts
  this way and keeps the target's values when both have one).

Undo
- Every create, update, delete and board move returns an audit id; the toast offers Undo for a few
  seconds and History offers it per change later. atomic-crm uses the same delayed-undo pattern for
  deleting notes; Baserow keeps undo and redo per session.

Audit trail
- One audit row per write: when, who, table, row, action, before, after. The record page lists it
  newest first with the changed fields named. Baserow and Twenty both show a per-record history built
  this way. Runtime: _audit table and History already exist; queries cannot read _audit.

Delete and archive
- Business records are archived (active = 0), not deleted. Lists hide archived rows by default. A lost
  deal is a stage, not a delete.
- Delete is for mistakes (test rows, true duplicates after a merge). It is refused while other rows point
  at the record, with the count ("3 Deals still point to this record"). The runtime does this today.
- Never cascade. atomic-crm deletes a company's contacts and deals with it. Krayin started that way and
  later moved to restrict (a person with leads) and set-null (a company). Twenty clears the link. We refuse.
- Gap: a "show archived" toggle on records widgets.

Computed values
- Weighted amount, days quiet, win rate and totals are query results, never stored columns, so they
  cannot drift.

Dates and money
- Dates are YYYY-MM-DD, shown in the user's format. Money is a plain number in app.currency.

Two people editing
- Today the last save wins and History shows both. Gap: send the value the form loaded and refuse the
  save if the row changed since ("Ana changed Amount at 10:42. Reload?").

## 5. Spreadsheet import

Steps, the same for the first load in App Studio and for later imports:

1. Upload CSV or XLSX. Detect the header row and show the first rows.
2. Map columns. Auto-match by header name, known synonyms (Company / Account / Organisation,
   Email / E-mail, Amount / Value / Deal size) and by content (dates, numbers, emails). For each column
   show 3 to 5 sample values and a choice: a field, or "do not import". Unknown columns are skipped and
   listed, never invented as new fields (Twenty: fields must exist before import).
3. Convert and check every row before writing anything (Twenty and Krayin both validate first):
   - numbers: strip currency signs, spaces and thousands separators; "12k" is an error, not 12;
   - dates: YYYY-MM-DD and ISO first. For slash dates, look at the whole column: if any day part is
     above 12 the order is known; if it is still ambiguous, ask once for the column (Twenty reads slash
     dates month first, so DD/MM/YYYY is misread or rejected);
   - booleans: yes/no, true/false, 1/0, case-insensitive;
   - options: match value or label, case-insensitive; else error;
   - refs: match by natural key (company by domain, then by name; contact by email); an unknown company
     is created only when the user ticks "create missing companies (N)";
   - first name + last name join into name; a raw headcount maps into a size band (atomic-crm does).
4. Show the result in the grid: rows with problems highlighted, the bad cell named with the reason.
   The user fixes a cell in place or drops the row (Twenty's import works this way).
5. Duplicates: within the file (same email twice) is an error to resolve. Against the database, the
   default is "update the existing record", with "skip" and "create anyway" as choices. Twenty also counts
   archived or deleted rows and restores them; we show them as "matches an archived record".
6. Summary before writing: "120 new, 14 updates, 3 skipped, 0 errors". Default is to stop while any
   error remains. Importing only the valid rows is an explicit choice that names the count (Krayin has
   stop-on-error and skip-errors with an error limit).
7. Write in one transaction, in parent-first order: companies, contacts, deals, activities.
   The whole import is one undo step.
8. Keep a report: file, mapping, counts, and a CSV of rejected rows with an error column (Krayin writes an
   error file; Baserow keeps a failing-rows report). In App Studio the governance report states rows read and rows loaded per
   table, the same way deck-engine reports data it binds.

Limits: about 10,000 rows per file (Twenty's advice); bigger files are split.

## 6. Other business apps on the same runtime

Each is the same shape: a few tables with refs, one status column with options for the board, owner =
me, dates default today, saved views for the work queues, and a review screen. Table and view ideas
checked against the Baserow templates named in oss-crm.json.

- Inventory: items (sku unique, name, category, unit, reorder_level), locations, stock_moves (item,
  location, qty in or out, reason, date, owner). Stock on hand is a query over moves, never a typed
  number. Screens: stock by item and location, below reorder level, moves log, receive and issue forms.
- Helpdesk tickets: customers, tickets (subject, customer, priority options, status New / Open /
  Waiting / Solved / Closed, assignee = me, opened_on, due_on, solved_on), replies as activities.
  Screens: my queue, unassigned, overdue against due_on, board by status, solved per week and median
  time to solve.
- Recruiting pipeline: positions (title, department, open boolean, budget), candidates (name, email
  unique), applications (candidate, position, stage options Applied / Screen / Interview / Offer / Hired
  / Rejected, owner, next step), interviews (application, interviewer, date, score options, notes).
  Screens: board by stage per position, interviews this week, offers out, time to hire.
- Project tracker: projects (name, client, lead, start, due, status), tasks (project, title, assignee,
  due, status To do / Doing / Blocked / Done, estimate), time or notes as activities. Screens: my tasks,
  board by status, overdue tasks, projects at risk (due soon with open tasks).
- Expense approvals: employees with supervisor, expense types, expenses (date, type, amount, receipt
  link, status Draft / Submitted / Approved / Rejected / Paid, approver, decided_on, reason). Screens:
  my claims, waiting for my approval, approved not paid, spend by type per month. Approval writes
  approver and decided_on; rejected needs a reason.
- Asset register: assets (tag unique, serial unique, category, cost, bought_on, warranty_until, status
  In use / Spare / Repair / Retired), assignments (asset, person, from, to, return condition), repairs.
  Screens: who has what, available, warranty ending in 90 days, repairs open, value by category.
- Purchase requests: suppliers, parts, requests (supplier, status Request / Quote / Order / Delivered /
  Closed, dates per step), request lines (part, qty, unit price). Screens: open requests by status,
  waiting for approval, late deliveries.
- Contracts: parties, contracts (party, type, value, start, end, status, owner, file link). Screens:
  ending in 30 / 60 / 90 days, by party, renewals board.

## 7. Runtime gaps found while writing the exemplar

In order of impact:

0. Seed rows: the exemplar's stages table carries a `seed` list. The runtime already strips `seed`
   from /api/spec, but stack.py does not load it yet, so the table would be empty. Load `seed` rows
   for small lookup tables (stages, reasons), or ship them as a small dataset with `from`.
1. Who is "me": the app asks people to type their name, and owner columns ref the team table, so
   "ana" fails where the team row says "Ana Lim" ("Owner: no Team member ana"). Let people pick their
   name from the team list on first open (and add themselves if missing).
2. Timeline widget: the key `title` is read both as the card heading and as the row-title column, so a
   titled timeline shows blank items. The exemplar leaves its timeline untitled. Rename the row key.
3. Row actions on query tables: Done (done = 1) and Snooze (on_date + 1 or + 7) in one click.
4. Conditional rules on write: required_if (lost_reason when stage is Lost; closed_on when the outcome
   is not open), stamp (closed_on = today when a deal enters Won or Lost, cleared when reopened), and
   one_of (an activity needs a deal, a contact or a company).
5. Board lanes from a ref table ordered by position, lane totals for a second value (weighted), and a
   marker per card from a query (no next step, overdue).
6. Record page settings: related lists sorted by a date column with chosen columns, a timeline of
   activities, and forms preset with the record id.
7. Relative date defaults (today+1, today+7).
8. Archive toggle on records widgets (hide active = 0 by default).
9. Import preview: mapping, per-cell errors, duplicate decisions, one undo group.
10. Version check on save to stop silent overwrites.

## 8. Exemplar: a small-team CRM spec

Valid JSON. Key names follow app_studio/spec.py, runtime/server.py and runtime/static/app.js as of
2026-12-02: tables use "edit": true (the earlier sketch called it editable), columns use ref, options,
required, unique, default (me, today), min, max, long, help, format; widgets are kpis, chart, table (with
link), records, board, form (fields and defaults) and timeline; `checks` are SELECTs that return 1 when the
figures agree. It passes spec.validate with no errors or warnings. Every query and check was run on a
fictional SQLite copy under a SELECT-only authorizer, with and without the owner filter; all ran, the totals
were checked by hand, all four checks returned 1, and the deals.stage options equal the stage seed in
order. Example data is fictional.

How the screens map to the workflows: My day = rep daily work; Pipeline = board and this month's
closes; Deals, Companies, Contacts = lists that open the record drawer (related lists, history, undo);
Sales review = manager measures and data checks; Find = one search box.

```json
{
  "version": 1,
  "app": {"title": "Sales CRM", "kind": "crm", "lang": "en", "currency": "USD", "purpose": "Keep companies, contacts and deals in one place, log every call and next step, and show the pipeline, forecast and win rate. Example data is fictional."},
  "tables": {
    "team": {
      "label": "Team", "label_one": "Team member", "key": "name", "title": "name", "edit": true, "sort": "name",
      "columns": {
        "name": {"type": "text", "label": "Name", "required": true},
        "email": {"type": "email", "label": "Email", "unique": true},
        "role": {"type": "text", "label": "Role", "options": ["Rep", "Manager"], "required": true, "default": "Rep"},
        "active": {"type": "boolean", "label": "Active", "default": 1}
      }
    },
    "companies": {
      "label": "Companies", "label_one": "Company", "key": "id", "title": "name", "edit": true, "sort": "name",
      "columns": {
        "id": {"type": "integer", "label": "ID"},
        "name": {"type": "text", "label": "Company", "required": true, "unique": true},
        "domain": {"type": "text", "label": "Web domain", "unique": true, "help": "Just the domain, like example.com: no web prefix, no www, no path."},
        "industry": {"type": "text", "label": "Industry", "options": ["Software", "Manufacturing", "Retail", "Finance", "Health", "Education", "Public sector", "Other"]},
        "size": {"type": "text", "label": "Employees", "options": ["1-10", "11-50", "51-200", "201-1000", "1000+"]},
        "city": {"type": "text", "label": "City"},
        "country": {"type": "text", "label": "Country"},
        "owner": {"type": "text", "label": "Owner", "ref": "team", "required": true, "default": "me"},
        "active": {"type": "boolean", "label": "Active", "default": 1},
        "created_on": {"type": "date", "label": "Added", "default": "today"}
      }
    },
    "contacts": {
      "label": "Contacts", "label_one": "Contact", "key": "id", "title": "name", "edit": true, "sort": "name",
      "columns": {
        "id": {"type": "integer", "label": "ID"},
        "name": {"type": "text", "label": "Name", "required": true},
        "email": {"type": "email", "label": "Email", "unique": true},
        "phone": {"type": "phone", "label": "Phone"},
        "job_title": {"type": "text", "label": "Job title"},
        "company_id": {"type": "integer", "label": "Company", "ref": "companies"},
        "owner": {"type": "text", "label": "Owner", "ref": "team", "required": true, "default": "me"},
        "active": {"type": "boolean", "label": "Active", "default": 1},
        "created_on": {"type": "date", "label": "Added", "default": "today"}
      }
    },
    "stages": {
      "label": "Stages", "label_one": "Stage", "key": "name", "title": "name", "edit": false, "sort": "position",
      "columns": {
        "name": {"type": "text", "label": "Stage", "required": true},
        "position": {"type": "integer", "label": "Order", "required": true, "unique": true},
        "probability": {"type": "integer", "label": "Win probability", "format": "pct100", "min": 0, "max": 100, "required": true},
        "outcome": {"type": "text", "label": "Outcome", "options": ["open", "won", "lost"], "required": true}
      },
      "seed": [
        {"name": "Lead", "position": 1, "probability": 10, "outcome": "open"},
        {"name": "Qualified", "position": 2, "probability": 25, "outcome": "open"},
        {"name": "Proposal", "position": 3, "probability": 50, "outcome": "open"},
        {"name": "Negotiation", "position": 4, "probability": 75, "outcome": "open"},
        {"name": "Won", "position": 5, "probability": 100, "outcome": "won"},
        {"name": "Lost", "position": 6, "probability": 0, "outcome": "lost"}
      ]
    },
    "deals": {
      "label": "Deals", "label_one": "Deal", "key": "id", "title": "name", "edit": true, "sort": "expected_close",
      "columns": {
        "id": {"type": "integer", "label": "ID"},
        "name": {"type": "text", "label": "Deal", "required": true},
        "company_id": {"type": "integer", "label": "Company", "ref": "companies", "required": true},
        "contact_id": {"type": "integer", "label": "Main contact", "ref": "contacts"},
        "stage": {"type": "text", "label": "Stage", "options": ["Lead", "Qualified", "Proposal", "Negotiation", "Won", "Lost"], "required": true, "default": "Lead"},
        "amount": {"type": "money", "label": "Amount", "required": true, "min": 0},
        "expected_close": {"type": "date", "label": "Expected close", "required": true},
        "owner": {"type": "text", "label": "Owner", "ref": "team", "required": true, "default": "me"},
        "source": {"type": "text", "label": "Source", "options": ["Referral", "Website", "Outbound", "Event", "Partner", "Other"]},
        "closed_on": {"type": "date", "label": "Closed on", "help": "Fill in when the stage is Won or Lost."},
        "lost_reason": {"type": "text", "label": "Lost reason", "options": ["Price", "Timing", "Competitor", "No decision", "No budget", "Other"], "help": "Required when the stage is Lost."},
        "created_on": {"type": "date", "label": "Added", "default": "today"}
      }
    },
    "activities": {
      "label": "Activities", "label_one": "Activity", "key": "id", "title": "subject", "edit": true, "sort": "on_date", "sort_dir": "desc",
      "columns": {
        "id": {"type": "integer", "label": "ID"},
        "kind": {"type": "text", "label": "Type", "options": ["Call", "Email", "Meeting", "Note", "Task"], "required": true, "default": "Call"},
        "subject": {"type": "text", "label": "What happened or what to do", "required": true},
        "on_date": {"type": "date", "label": "Date (due date if not done)", "required": true, "default": "today"},
        "done": {"type": "boolean", "label": "Done", "default": 1},
        "deal_id": {"type": "integer", "label": "Deal", "ref": "deals"},
        "contact_id": {"type": "integer", "label": "Contact", "ref": "contacts"},
        "company_id": {"type": "integer", "label": "Company", "ref": "companies"},
        "owner": {"type": "text", "label": "Owner", "ref": "team", "required": true, "default": "me"},
        "notes": {"type": "text", "label": "Notes", "long": true}
      }
    }
  },
  "queries": {
    "kpis": {"about": "Headline numbers for the pipeline. One row. Open deals only for pipeline; won and lost deals by close date.", "sql": "WITH d AS (SELECT d.amount, d.closed_on, s.outcome, s.probability FROM deals d JOIN stages s ON s.name = d.stage WHERE (:owner IS NULL OR d.owner = :owner)), q AS (SELECT date('now','localtime','start of month', '-' || ((CAST(strftime('%m','now','localtime') AS INTEGER) - 1) % 3) || ' months') AS qs) SELECT (SELECT COUNT(*) FROM d WHERE outcome = 'open') AS open_deals, (SELECT COALESCE(SUM(amount), 0) FROM d WHERE outcome = 'open') AS open_pipeline, (SELECT ROUND(COALESCE(SUM(amount * probability / 100.0), 0), 2) FROM d WHERE outcome = 'open') AS weighted_pipeline, (SELECT COALESCE(SUM(amount), 0) FROM d, q WHERE outcome = 'won' AND closed_on >= q.qs) AS won_this_quarter, (SELECT COALESCE(SUM(amount), 0) FROM d, q WHERE outcome = 'won' AND closed_on >= date(q.qs, '-3 months') AND closed_on < q.qs) AS won_last_quarter, (SELECT ROUND(100.0 * SUM(outcome = 'won') / NULLIF(COUNT(*), 0), 1) FROM d WHERE outcome IN ('won','lost') AND closed_on >= date('now','localtime','-90 days')) AS win_rate_90d, (SELECT ROUND(AVG(amount), 0) FROM d WHERE outcome = 'won' AND closed_on >= date('now','localtime','-90 days')) AS avg_won_90d"},
    "my_counts": {"about": "Counts for one person's day: next steps due today, overdue, and open deals with no next step planned.", "sql": "SELECT (SELECT COUNT(*) FROM activities WHERE done = 0 AND on_date = date('now','localtime') AND (:owner IS NULL OR owner = :owner)) AS due_today, (SELECT COUNT(*) FROM activities WHERE done = 0 AND on_date < date('now','localtime') AND (:owner IS NULL OR owner = :owner)) AS overdue, (SELECT COUNT(*) FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open' AND (:owner IS NULL OR d.owner = :owner) AND NOT EXISTS (SELECT 1 FROM activities a WHERE a.deal_id = d.id AND a.done = 0)) AS no_next_step"},
    "my_day": {"about": "Planned activities (done = 0) due in the next 7 days or overdue, for the chosen owner.", "sql": "SELECT a.id, a.on_date AS due, CASE WHEN a.on_date < date('now','localtime') THEN 'Overdue' WHEN a.on_date = date('now','localtime') THEN 'Today' WHEN a.on_date = date('now','localtime','+1 day') THEN 'Tomorrow' ELSE 'This week' END AS status, a.kind, a.subject, d.name AS deal, c.name AS contact, a.owner FROM activities a LEFT JOIN deals d ON d.id = a.deal_id LEFT JOIN contacts c ON c.id = a.contact_id WHERE a.done = 0 AND a.on_date <= date('now','localtime','+7 days') AND (:owner IS NULL OR a.owner = :owner) ORDER BY a.on_date, a.id"},
    "pipeline_by_stage": {"about": "Open deals per stage in stage order: count, amount, and amount weighted by the stage probability.", "sql": "SELECT s.name AS stage, s.probability, COUNT(d.id) AS deals, COALESCE(SUM(d.amount), 0) AS amount, ROUND(COALESCE(SUM(d.amount), 0) * s.probability / 100.0, 2) AS weighted FROM stages s LEFT JOIN deals d ON d.stage = s.name AND (:owner IS NULL OR d.owner = :owner) WHERE s.outcome = 'open' GROUP BY s.name, s.position, s.probability ORDER BY s.position"},
    "forecast_by_month": {"about": "Won amount by close month for the last 6 months, and weighted open amount by expected close month. Open deals whose date has passed count in the current month.", "sql": "SELECT month, ROUND(SUM(won), 2) AS won, ROUND(SUM(weighted), 2) AS weighted, ROUND(SUM(open_amount), 2) AS open_amount FROM (SELECT strftime('%Y-%m', d.closed_on) AS month, d.amount AS won, 0 AS weighted, 0 AS open_amount FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'won' AND d.closed_on >= date('now','localtime','start of month','-5 months') AND (:owner IS NULL OR d.owner = :owner) UNION ALL SELECT strftime('%Y-%m', max(d.expected_close, date('now','localtime'))), 0, d.amount * s.probability / 100.0, d.amount FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open' AND (:owner IS NULL OR d.owner = :owner)) GROUP BY month ORDER BY month"},
    "win_rate_by_owner": {"about": "Deals closed in the last 90 days per active team member: won, lost, win rate by count, won value.", "sql": "SELECT t.name AS owner, COUNT(x.id) AS closed, COALESCE(SUM(x.outcome = 'won'), 0) AS won, COALESCE(SUM(x.outcome = 'lost'), 0) AS lost, ROUND(100.0 * SUM(x.outcome = 'won') / NULLIF(COUNT(x.id), 0), 1) AS win_rate_pct, COALESCE(SUM(CASE WHEN x.outcome = 'won' THEN x.amount END), 0) AS won_value FROM team t LEFT JOIN (SELECT d.id, d.owner, d.amount, s.outcome FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome IN ('won','lost') AND d.closed_on >= date('now','localtime','-90 days')) x ON x.owner = t.name WHERE t.active = 1 GROUP BY t.name ORDER BY won_value DESC, t.name"},
    "activity_by_owner": {"about": "Done activities in the last 7 days per active team member, split by type.", "sql": "SELECT t.name AS owner, COALESCE(SUM(a.kind = 'Call'), 0) AS calls, COALESCE(SUM(a.kind = 'Email'), 0) AS emails, COALESCE(SUM(a.kind = 'Meeting'), 0) AS meetings, COALESCE(SUM(a.kind = 'Note'), 0) AS notes, COUNT(a.id) AS total FROM team t LEFT JOIN activities a ON a.owner = t.name AND a.done = 1 AND a.on_date >= date('now','localtime','-6 days') WHERE t.active = 1 GROUP BY t.name ORDER BY total DESC, t.name"},
    "stale_deals": {"about": "Open deals that need attention: no next step, next step overdue, close date passed, or no done activity for :days days (default 14).", "sql": "WITH last AS (SELECT deal_id, MAX(on_date) AS last_done FROM activities WHERE done = 1 AND deal_id IS NOT NULL GROUP BY deal_id), nxt AS (SELECT deal_id, MIN(on_date) AS next_due FROM activities WHERE done = 0 AND deal_id IS NOT NULL GROUP BY deal_id), base AS (SELECT d.id, d.name, co.name AS company, d.stage, d.amount, d.expected_close, d.owner, l.last_done, n.next_due, CAST(julianday(date('now','localtime')) - julianday(COALESCE(l.last_done, d.created_on)) AS INTEGER) AS days_quiet FROM deals d JOIN stages s ON s.name = d.stage LEFT JOIN companies co ON co.id = d.company_id LEFT JOIN last l ON l.deal_id = d.id LEFT JOIN nxt n ON n.deal_id = d.id WHERE s.outcome = 'open' AND (:owner IS NULL OR d.owner = :owner)) SELECT id, name, company, stage, amount, expected_close, owner, last_done, next_due, days_quiet, rtrim((CASE WHEN next_due IS NULL THEN 'no next step; ' WHEN next_due < date('now','localtime') THEN 'next step overdue; ' ELSE '' END) || (CASE WHEN expected_close < date('now','localtime') THEN 'close date passed; ' ELSE '' END) || (CASE WHEN days_quiet >= COALESCE(:days, 14) THEN 'quiet ' || days_quiet || ' days; ' ELSE '' END), '; ') AS reason FROM base WHERE next_due IS NULL OR next_due < date('now','localtime') OR expected_close < date('now','localtime') OR days_quiet >= COALESCE(:days, 14) ORDER BY days_quiet DESC, amount DESC"},
    "closing_this_month": {"about": "Open deals expected to close by the end of this month (including passed dates), with weighted amount.", "sql": "SELECT d.id, d.name, co.name AS company, d.stage, d.amount, s.probability, ROUND(d.amount * s.probability / 100.0, 2) AS weighted, d.expected_close, d.owner FROM deals d JOIN stages s ON s.name = d.stage LEFT JOIN companies co ON co.id = d.company_id WHERE s.outcome = 'open' AND d.expected_close <= date('now','localtime','start of month','+1 month','-1 day') AND (:owner IS NULL OR d.owner = :owner) ORDER BY d.expected_close, d.amount DESC"},
    "lost_reasons": {"about": "Lost deals in the last 180 days by reason: count and amount.", "sql": "SELECT COALESCE(d.lost_reason, '(no reason given)') AS reason, COUNT(*) AS deals, COALESCE(SUM(d.amount), 0) AS amount FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'lost' AND d.closed_on >= date('now','localtime','-180 days') AND (:owner IS NULL OR d.owner = :owner) GROUP BY 1 ORDER BY deals DESC, amount DESC"},
    "recent_activity": {"about": "The last 30 done activities, newest first, with what they were about.", "sql": "SELECT a.on_date AS date, a.kind || ': ' || a.subject AS title, COALESCE(d.name, c.name, co.name, '-') || ' (' || a.owner || ')' AS body FROM activities a LEFT JOIN deals d ON d.id = a.deal_id LEFT JOIN contacts c ON c.id = a.contact_id LEFT JOIN companies co ON co.id = a.company_id WHERE a.done = 1 AND (:owner IS NULL OR a.owner = :owner) ORDER BY a.on_date DESC, a.id DESC LIMIT 30"},
    "data_checks": {"about": "Records that break a data rule. An empty result means the data is clean.", "sql": "SELECT 'Deal' AS record, d.id, d.name, 'Won or lost but no close date' AS problem FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome <> 'open' AND d.closed_on IS NULL UNION ALL SELECT 'Deal', d.id, d.name, 'Lost without a reason' FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'lost' AND d.lost_reason IS NULL UNION ALL SELECT 'Deal', d.id, d.name, 'Open but has a close date' FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open' AND d.closed_on IS NOT NULL UNION ALL SELECT 'Deal', d.id, d.name, 'Open with amount 0' FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open' AND d.amount = 0 UNION ALL SELECT 'Deal', d.id, d.name, 'Stage ' || d.stage || ' is not in the stage list' FROM deals d LEFT JOIN stages s ON s.name = d.stage WHERE s.name IS NULL UNION ALL SELECT 'Contact', c.id, c.name, 'No email and no phone' FROM contacts c WHERE c.active = 1 AND COALESCE(c.email, '') = '' AND COALESCE(c.phone, '') = '' UNION ALL SELECT 'Company', c.id, c.name, 'Same name as company ' || o.id FROM companies c JOIN companies o ON lower(trim(o.name)) = lower(trim(c.name)) AND o.id < c.id UNION ALL SELECT 'Activity', a.id, a.subject, 'Not linked to a deal, contact or company' FROM activities a WHERE a.deal_id IS NULL AND a.contact_id IS NULL AND a.company_id IS NULL ORDER BY 1, 4, 2"},
    "find": {"about": "Find companies, contacts and deals whose name, email or domain contains :q.", "sql": "SELECT 'Company' AS kind, id, name, COALESCE(domain, '') AS detail FROM companies WHERE :q IS NOT NULL AND (name LIKE '%' || :q || '%' OR domain LIKE '%' || :q || '%') UNION ALL SELECT 'Contact', id, name, COALESCE(email, '') FROM contacts WHERE :q IS NOT NULL AND (name LIKE '%' || :q || '%' OR email LIKE '%' || :q || '%') UNION ALL SELECT 'Deal', id, name, stage FROM deals WHERE :q IS NOT NULL AND name LIKE '%' || :q || '%' ORDER BY 1, 3 LIMIT 50"}
  },
  "filters": [
    {"param": "owner", "label": "Owner", "column": "owner", "default": "me", "options_sql": "SELECT name FROM team WHERE active = 1 ORDER BY name"},
    {"param": "days", "label": "Quiet for (days)", "type": "number", "default": 14},
    {"param": "q", "label": "Find", "type": "text"}
  ],
  "screens": [
    {"id": "today", "title": "My day", "widgets": [
      {"type": "kpis", "items": [{"query": "my_counts", "value": "overdue", "label": "Overdue next steps", "format": "int"}, {"query": "my_counts", "value": "due_today", "label": "Due today", "format": "int"}, {"query": "my_counts", "value": "no_next_step", "label": "Open deals with no next step", "format": "int"}, {"query": "kpis", "value": "weighted_pipeline", "label": "My weighted pipeline", "format": "money", "sub": "open_deals"}]},
      {"type": "table", "title": "Next steps: overdue, today, this week", "query": "my_day", "columns": ["status", "due", "kind", "subject", "deal", "contact"], "link": {"table": "activities", "key": "id"}},
      {"type": "table", "title": "My deals that need attention", "query": "stale_deals", "columns": ["name", "company", "stage", "amount", "expected_close", "next_due", "reason"], "link": {"table": "deals", "key": "id"}},
      {"type": "form", "title": "Log a call, email, meeting or note", "table": "activities", "fields": ["kind", "subject", "deal_id", "contact_id", "on_date"], "defaults": {"done": 1, "kind": "Call", "on_date": "today", "owner": "me"}, "submit": "Log it"},
      {"type": "form", "title": "Plan the next step", "table": "activities", "fields": ["subject", "deal_id", "on_date"], "defaults": {"done": 0, "kind": "Task", "owner": "me"}, "submit": "Plan it"}
    ]},
    {"id": "pipeline", "title": "Pipeline", "widgets": [
      {"type": "kpis", "items": [{"query": "kpis", "value": "open_pipeline", "label": "Open pipeline", "format": "money", "sub": "open_deals"}, {"query": "kpis", "value": "weighted_pipeline", "label": "Weighted", "format": "money"}, {"query": "kpis", "value": "won_this_quarter", "label": "Won this quarter", "format": "money", "compare": "won_last_quarter"}]},
      {"type": "board", "title": "Deals by stage", "table": "deals", "group": "stage", "value": "amount", "card": ["company_id", "amount", "expected_close", "owner"]},
      {"type": "table", "title": "Closing this month", "query": "closing_this_month", "columns": ["name", "company", "stage", "amount", "weighted", "expected_close", "owner"], "link": {"table": "deals", "key": "id"}}
    ]},
    {"id": "deals", "title": "Deals", "widgets": [
      {"type": "records", "title": "All deals", "table": "deals", "columns": ["name", "company_id", "stage", "amount", "expected_close", "owner"], "sort": "expected_close"}
    ]},
    {"id": "companies", "title": "Companies", "widgets": [
      {"type": "records", "title": "Companies", "table": "companies", "columns": ["name", "industry", "size", "city", "owner"], "sort": "name"}
    ]},
    {"id": "contacts", "title": "Contacts", "widgets": [
      {"type": "records", "title": "Contacts", "table": "contacts", "columns": ["name", "company_id", "job_title", "email", "phone", "owner"], "sort": "name"}
    ]},
    {"id": "review", "title": "Sales review", "widgets": [
      {"type": "kpis", "items": [{"query": "kpis", "value": "open_pipeline", "label": "Open pipeline", "format": "money", "sub": "open_deals"}, {"query": "kpis", "value": "weighted_pipeline", "label": "Weighted forecast", "format": "money"}, {"query": "kpis", "value": "won_this_quarter", "label": "Won this quarter", "format": "money", "compare": "won_last_quarter"}, {"query": "kpis", "value": "win_rate_90d", "label": "Win rate, last 90 days", "format": "pct100"}, {"query": "kpis", "value": "avg_won_90d", "label": "Average won deal, 90 days", "format": "money"}]},
      {"type": "chart", "title": "Open pipeline by stage", "query": "pipeline_by_stage", "chart": "bar", "x": "stage", "y": ["amount", "weighted"], "format": "money"},
      {"type": "chart", "title": "Won and weighted forecast by month", "query": "forecast_by_month", "chart": "stacked", "x": "month", "y": ["won", "weighted"], "format": "money"},
      {"type": "table", "title": "Win rate by owner, last 90 days", "query": "win_rate_by_owner", "columns": ["owner", "closed", "won", "lost", {"key": "win_rate_pct", "label": "Win rate", "format": "pct100"}, {"key": "won_value", "label": "Won value", "format": "money"}]},
      {"type": "chart", "title": "Activity by owner, last 7 days", "query": "activity_by_owner", "chart": "stacked", "x": "owner", "y": ["calls", "emails", "meetings", "notes"], "format": "int"},
      {"type": "table", "title": "Stale deals", "query": "stale_deals", "columns": ["name", "company", "owner", "stage", "amount", "last_done", "days_quiet", "reason"], "link": {"table": "deals", "key": "id"}},
      {"type": "chart", "title": "Why we lose, last 180 days", "query": "lost_reasons", "chart": "hbar", "x": "reason", "y": ["deals"], "format": "int"},
      {"type": "table", "title": "Data to fix", "query": "data_checks", "columns": ["record", "id", "name", "problem"]},
      {"type": "timeline", "query": "recent_activity", "date": "date", "body": "body"}
    ]},
    {"id": "find", "title": "Find", "widgets": [
      {"type": "table", "title": "Results", "query": "find", "columns": ["kind", "name", "detail"]}
    ]}
  ],
  "checks": [
    {"about": "Every deal's stage is in the stage list, so no deal drops out of the pipeline and forecast.", "sql": "SELECT COUNT(*) = 0 AS ok FROM deals d LEFT JOIN stages s ON s.name = d.stage WHERE s.name IS NULL"},
    {"about": "The stage list has exactly one won and one lost stage and probabilities between 0 and 100.", "sql": "SELECT SUM(outcome = 'won') = 1 AND SUM(outcome = 'lost') = 1 AND MIN(probability) >= 0 AND MAX(probability) <= 100 AS ok FROM stages"},
    {"about": "Forecast by month adds up to the weighted pipeline in the KPI.", "sql": "SELECT abs((SELECT COALESCE(SUM(d.amount * s.probability / 100.0), 0) FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open') - (SELECT COALESCE(SUM(w), 0) FROM (SELECT strftime('%Y-%m', max(d.expected_close, date('now','localtime'))) AS m, SUM(d.amount * s.probability / 100.0) AS w FROM deals d JOIN stages s ON s.name = d.stage WHERE s.outcome = 'open' GROUP BY m))) < 0.01 AS ok"},
    {"about": "Pipeline by stage adds up to the open pipeline in the KPI.", "sql": "SELECT abs((SELECT COALESCE(SUM(amount), 0) FROM deals WHERE stage IN (SELECT name FROM stages WHERE outcome = 'open')) - (SELECT COALESCE(SUM(a), 0) FROM (SELECT SUM(d.amount) AS a FROM stages s LEFT JOIN deals d ON d.stage = s.name WHERE s.outcome = 'open' GROUP BY s.name))) < 0.01 AS ok"}
  ]
}
```

Notes on the exemplar:

- All SQL uses `(:owner IS NULL OR x.owner = :owner)`, so an empty filter means everyone and the owner
  filter defaults to the current user.
- `stale_deals` and `data_checks` return reasons in words, so the table needs no legend.
- `win_rate_by_owner` and `activity_by_owner` start from `team`, so people with zero still show.
- `forecast_by_month` moves open deals with a passed date into the current month instead of hiding them.
- Quarter start in SQLite: date('now','localtime','start of month', '-' || ((month - 1) % 3) || ' months'),
  checked for all twelve months.
