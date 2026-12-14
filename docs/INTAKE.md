# Intake: drop any file, it files itself

A colleague drops a file (PowerPoint, Word, PDF, Excel or CSV, a scan or a screenshot, optionally a
voice note) and says nothing. Intake turns it into text, reads pictures in tiers, works out what kind
of document it is, who sent it (region, dept, team, role), which project and task it belongs to,
masks personal data, and files it in the catalog. It asks one short question only when it is unsure.

Package: `intake/` (studio family: it imports `deck_engine.studio`; the engine imports none of it).
Contract with the other lanes: `docs/LANES.md` (store paths, artifact keys, record shape).

## Security line

- Company content stays on the laptop or the intranet. The original file is never copied into the
  store: a record keeps its path only (null for an HTTP upload, which is read in memory and dropped).
- Text is masked before it is stored, cached or sent to a model.
- A model is called only through `model.ask` / `model.see`, and only when the provider is on the
  intranet list: `INTAKE_PROVIDERS` (comma list), default `ascend` (the Ascend Model Plaza). With any
  other provider (deepseek, qwen, openvault, cursor) intake works without a model and says so in the
  record's notes ("provider 'qwen' is not on the intranet list"). Add `custom` only for an endpoint on
  the laptop or the intranet (a local vLLM). The list is checked against where the text goes, not the
  key's name: with `DECK_STUDIO_LLM_BASE_URL` set to anything but the plaza's own address the provider
  counts as `custom` (`provider.destination()`), even with `ASCEND_API_KEY`. The file name is masked
  before the model sees it, like the text.
- Pictures cannot be masked before tier 2, which is one more reason tier 2 is intranet only.

## Use

```
python -m intake add a.pptx b.pdf scan.png --uploader u1 [--project PX01]
python -m intake watch D:\drop [--uploader u1] [--interval 5] [--once]
python -m intake confirm <id> --artifact site_survey [--project PX01] [--who u1] [--numbers-ok]
python -m intake confirm <id> --type hld            (a doc type key; the artifact follows from it)
python -m intake report --week [--lang zh|en] [--day 2026-12-07] [--json]
python -m intake report --team                     (digest to paste into WeLink)
python -m intake report --mine u1                  (what I gave, where it is, how to delete it)
python -m intake forget --uploader u1              (delete every record u1 gave)
python -m intake import kit.xlsx                   (org and task sheets into org.json / tasks.json)
python -m intake catalog
```

`watch` polls a drop folder. A file in a sub-folder named after a known uploader id
(`drop/u2/report.docx`) is that person's; other files go to `--uploader`. A file is taken once it has
not changed for 2 seconds; Office lock files (`~$...`) and partial downloads are skipped.

On Windows use `.venv\Scripts\python.exe -m intake ...`.

HTTP: `intake/router.py` is a FastAPI APIRouter (the lead mounts it in the studio app):

| Method | Path | Body or query |
|--------|------|---------------|
| POST | /api/intake/files | multipart/form-data (file fields, `uploader`, `project`), or the raw file with `?filename=` |
| GET | /api/intake/catalog | `?uploader= &status= &artifact= &project=` |
| POST | /api/intake/confirm | `{"id", "artifact", "doc_type", "project", "task", "who", "numbers_ok"}` |
| GET | /api/intake/report | `?kind=boss or team or mine or numbers &uploader= &lang= &day=` |
| DELETE | /api/intake/mine | `?uploader=` |

The uploader comes from the request field or query, the `X-Intake-Uploader` header, or
`INTAKE_UPLOADER`. Multipart is parsed with the standard library: no python-multipart needed.

## Steps

1. to_text (`to_text.py`): Word, PowerPoint and HTML through `deck_engine/studio/notes.py`, PDF
   through `deck_engine/pdfread.py` (pypdfium2; no PyMuPDF, it is AGPL), CSV and Excel through
   `deck_engine/studio/data.py`. Output is Markdown with `[page N]`, `[slide N]` and `[sheet NAME]`
   markers. PDF pages under 40 characters, slides under 20 characters with pictures, Word files that
   are only pictures, and image files go to OCR. Audio: a transcript next to the file (same name,
   .txt, .srt or .vtt) is read; otherwise the file is filed by name and the note says why.
2. OCR tiers (`ocr.py`), see below.
3. Mask (`mask.py`), see below.
4. Classify (`classify.py`): rules, then the model, then one question.
5. Org and task (`org.py`): the uploader's region, dept, team and role from org.json; the project
   from a key, name or alias in the file name or text; the task by artifact, role and keywords.
6. Catalog and log (`store.py`, `pipeline.py`): the record line, the masked text, one log line.

## OCR tiers

| Tier | What | When |
|------|------|------|
| 0 | native text from the file | always |
| 1 | local RapidOCR on the laptop | pages or pictures with no text layer |
| 2 | the vision model through `model.see` | only pages whose mean tier-1 confidence is below `INTAKE_OCR_ESCALATE` (default 0.6), at most `INTAKE_OCR_MAX_SEE` (default 12) per file, intranet provider only |
| 3 | key numbers flagged | amounts, quantities and dates found in OCR text are listed as "OCR source, not checked" |

- Tier 1 imports `rapidocr` (3.x, PP-OCR models) first and the older `rapidocr_onnxruntime` second.
  When neither imports, the record's notes say "tier 1 unavailable: RapidOCR is not installed" and
  the pages go to tier 2, or stay unread (`ocr.unread_pages`) when tier 2 may not run. Install:
  `pip install rapidocr==3.10.0 onnxruntime==1.32.0`. rapidocr fetches its model files the first
  time it starts; on an intranet laptop run it once where the download is allowed, or copy the
  `rapidocr/models/` folder over. If it cannot start, tier 1 says so and is skipped.
- Later, for tables in scans: rapid-table 3.0.2 and rapid-layout 1.2.1 (not used yet).
- The Markdown labels each OCR block: `(OCR tier 1, confidence 0.87; numbers not checked)`.
- `ocr` in the record: `tier` (the highest tier that ran; 3 when numbers were flagged), `tiers`,
  `pages` (pages read by OCR), `low_conf_pages` (below the threshold at tier 1), `unread_pages`,
  `unchecked` (the tier-3 list: page, kind, value, tier, note). `confirm --numbers-ok` clears the
  list and records who checked.
- Cache: the masked conversion is kept in `STORE/intake/cache/<sha256>.json`. The same bytes are
  never read or OCRed twice; adding the same file again logs a `duplicate` and returns the record;
  adding it with a new `--project` re-files it from the cache.

## Masking

`mask.py` wraps `deck_engine/studio/privacy.py` (Malaysian IC, emails, Malaysian phones, labelled or
zero-led staff numbers) and adds:

| kind | what |
|------|------|
| `nric_fin` | Singapore NRIC / FIN: S, T, F, G or M, 7 digits, a letter |
| `phone` | +65 and 8 digits, or a bare 8-digit number starting 6, 8 or 9 |
| `staff_id` | 8 digits (optionally one letter in front) after a 工号, W3, ID or Staff ID label, or right after a short name |
| `cn_id` | China resident ID (身份证): 18 characters, birth date inside, check digit or X |
| `id_nik` | Indonesia NIK: 16 digits after a NIK or KTP label |
| `email`, `my_ic` | email addresses, Malaysian IC |

Each value becomes `[kind]`; `masked` in the record counts occurrences per kind. Names next to an ID
are kept (only the ID goes). Amounts with separators, dates and order numbers are not touched. A
16-digit number without a NIK or KTP label is not masked.

## Classify

`intake/doc_types.json` holds the types: key, artifact key (docs/LANES.md), a short zh label, and
case-insensitive patterns for the file name, headings and Excel sheet names, plus keywords. Scores:
file name 3, heading 2 (the looser file-name patterns count on the title only), sheet name 2,
keyword 0.5 each up to 6. Confidence is `best / (best + second + 1.5)`, so a file that matches two
types is not sure. Add a type by copying one; no code.

Below `INTAKE_ASK_BELOW` (default 0.6) intake asks the model (role `grain`, a JSON schema whose
`doc_type` is an enum of the known keys, masked text only). An answer off the list is ignored. If the
model is not allowed, not set up, fails, or is below the threshold too, the record gets status `ask`
and one short question: `这是 PX01 项目的 DTRB 材料吗？`, or `这份文件是什么材料？` when there is no
guess.

`confirm` writes a new catalog line (status `confirmed`, confidence 1.0, method `person`) and learns:
the widest word of the file name (Chinese counts double; no numbers, dates, versions, project or
uploader) and the first heading go into `STORE/intake/learned_rules.json` as cues for that type
(weights 8 and 4), so the next file of that kind is filed without a question (method `learned`).
Delete a line in that file to forget a cue.

## Org and tasks

`STORE/intake/org.json`:

```
{"regions": ["SEA"], "depts": ["Delivery"], "teams": ["DC-1"], "roles": ["FAE"],
 "uploaders": {"u1": {"name": "Alice Tan", "region": "SEA", "dept": "Delivery", "team": "DC-1", "role": "FAE"}},
 "projects": [{"key": "PX01", "name": "Fictional DC", "aliases": ["Bintan DC"]}]}
```

`STORE/intake/tasks.json`:

```
{"tasks": [{"id": "T01", "name": "Write the site survey", "dept": "Delivery", "team": "DC-1", "role": "FAE",
            "artifact": "site_survey", "minutes_per_run": 120, "runs_per_month": 4, "keywords": ["rack", "floor load"]}]}
```

(Example values are fictional.) When a JSON file is missing, `org.xlsx` and `tasks.xlsx` in the same
folder are read. An xlsx is read by its header text on any sheet and any of the first 12 rows:
工号/Staff ID, 姓名/Name, 区域/地区部/Region, 部门/Dept, 团队/Team, 角色/岗位/Role, 作业/Task,
作业编号/Task ID, 每次耗时/minutes, 每月次数/runs, 产出物/交付件/Artifact (a key or a zh/en name),
关键词/Keywords, 项目/Project, 别名/Aliases. `python -m intake import kit.xlsx` merges one into the
JSON files, so the AI work replication kit's org and task sheets can be dropped in as they are.

Task match: 0.5 when the artifact matches, plus 0.2 when the role matches, plus 0.3 times the share
of the task's keywords found in the file name or text; a task of another dept or team keeps 80%.
A task needs 0.5. The record keeps `task` and `task_score`.

## Reports

- `report --week`: three lines: files received (by artifact), auto-filed rate (filed by intake on
  arrival, before any person answered), and hours in the matched tasks. The hours are an estimate
  from tasks.json (minutes_per_run times matched files, not measured time) and the line says so.
- `report --team`: who gave what this week, per person and artifact, and what still waits for an
  answer. Plain text for WeLink.
- `report --mine ID`: each file I gave, its label, where its masked text is, my original's path,
  what was masked, and how to delete all of it.
- `forget --uploader ID` (or `DELETE /api/intake/mine`): deletes those catalog lines, their text
  files, cache entries, log lines and the cues learned from those files (`learned_rules.json`), then
  logs one `forget` line with the count.

## Store

| Path | What |
|------|------|
| `STORE/intake/catalog.jsonl` | one record per file; a later line with the same id wins |
| `STORE/intake/text/<id>.md` | masked text |
| `STORE/intake/log.jsonl` | one line per action: `when`, `who`, `action` (add, duplicate, confirm, forget), `id`, `file`, `labels` |
| `STORE/intake/cache/<sha256>.json` | masked conversion and OCR result |
| `STORE/intake/learned_rules.json` | cues from confirmations |
| `STORE/intake/org.json`, `tasks.json` | org and tasks (or `org.xlsx`, `tasks.xlsx`) |

Records carry the LANES.md keys plus: `path`, `sha256`, `kind`, `method` (rules, learned, model,
person), `why`, `task_score`, `notes`, and after a confirmation `confirmed_by`, `confirmed`.

## Settings

| Name | Default | What |
|------|---------|------|
| `DECK_STUDIO_STORE` | `~/.deck-studio` | the store |
| `INTAKE_PROVIDERS` | `ascend` | providers that may see company content |
| `INTAKE_ASK_BELOW` | 0.6 | ask below this confidence |
| `INTAKE_OCR_ESCALATE` | 0.6 | send a page to tier 2 below this tier-1 confidence |
| `INTAKE_OCR_MAX_SEE` | 12 | tier-2 pages per file |
| `INTAKE_UPLOADER` | none | the uploader when an HTTP request names none |

## Tests

```
DECK_STUDIO_ENV=off .venv/bin/python -m pytest -q -p no:warnings tests/test_intake*.py
```

Fixtures are built in temp folders with fictional data; the model is stubbed, and one test runs a
fake Ascend plaza over HTTP on 127.0.0.1. Tier 1 is a fake engine, except one test that uses the
real RapidOCR when it is installed and checks the "tier 1 unavailable" note when it is not.
