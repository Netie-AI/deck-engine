# deck-engine

Spec JSON in, finished decks and documents out: PowerPoint with native text, charts and tables,
Word with real styles, PDF, HTML and PNG previews.
Every page is laid out and measured in headless Chrome, then governed (overflow, font size,
contrast, source lines, empty areas); a render with a failure is not shippable.
It runs as a command line tool or a local HTTP service, holds no API keys and calls no model.

## What it makes

All four pictures come from the fictional examples in this repo ("Example data, not real"),
rendered by the commands under [Run](#run).

| | |
|---|---|
| ![Bubble chart with numbered drivers, consult pack](docs/img/slide-consult-bubble.png) | ![Margin bridge waterfall with numbered cards, cinematic-blue pack](docs/img/slide-cinematic-blue-waterfall.png) |
| Deck slide, `consult` pack (`examples/portfolio-matrix.json`, slide 3) | Deck slide, `cinematic-blue` pack (`examples/retail-board.json`, slide 2) |
| ![Before and after dumbbell chart, editorial pack](docs/img/slide-editorial-dumbbell.png) | ![Sales insights web app with KPIs and charts](docs/img/app-insights-overview.png) |
| Deck slide, `editorial` pack (`examples/before-after.json`, slide 1) | Web app built by App Studio (`--kind insights`, fictional orders) |

The slides are the engine's 1920x1080 PNGs scaled to 1280 wide; the app picture is the top of
the screenshot App Studio's own check takes. The same spec renders in any pack: `--pack` changes
the visual language, not the story.

## Requirements

- Windows (checked on Windows 11). The commands below are PowerShell. CI runs the suite on
  Ubuntu too (`.github/workflows/ci.yml`), less two font-dependent pixel goldens.
- Python 3.13 (`py -3.13`) and Git.
- Google Chrome or Microsoft Edge installed. Playwright drives the browser you already have;
  no browser is downloaded.
- The packs name fonts that ship with Windows and Office (Segoe UI, Georgia, Microsoft YaHei,
  SimSun and others). No fonts are bundled.

## Install

```powershell
git clone https://github.com/Netie-AI/deck-engine.git
cd deck-engine
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

The clone prints `Cloning into 'deck-engine'...` and the venv prints nothing. pip took 83 s
here (wheels from the local pip cache); its last install line:

```text
Successfully installed XlsxWriter-3.3.5 annotated-doc-0.0.7 annotated-types-0.8.0 anyio-4.16.0 certifi-2026.11.20 click-8.5.1 colorama-0.4.6 et-xmlfile-2.0.0 fastapi-0.165.0 greenlet-3.5.6 h11-0.16.0 httpcore-1.0.9 httpx-0.29.0 idna-3.21 iniconfig-2.3.1 lxml-6.2.1 numpy-2.5.5 openpyxl-3.1.5 opentelemetry-api-1.45.3 packaging-26.4 pillow-13.0.0 playwright-1.65.2 pluggy-1.7.0 pydantic-2.14.4 pydantic-core-2.50.5 pygments-2.21.0 pypdfium2-5.15.2 pytest-9.2.0 python-docx-1.2.0 python-pptx-1.0.2 starlette-1.10.0 typing-extensions-4.16.0 typing-inspection-0.4.5 uvicorn-0.55.0
```

## Run

Every output below is pasted from a run of that exact command in a fresh clone with a new venv
(commit 63dbdfb, Windows 11, Python 3.13, Chrome installed), run from the `deck-engine` folder.

### Render a deck

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\portfolio-matrix.json -o out\portfolio
```

```text
ok=True score=100.0 fails=0 warns=0
  picture fallback: {'slide': 1, 'kind': 'art', 'why': 'generated artwork (SVG) placed as a picture', 'box': [0, 0, 1920, 1080]}
  picture fallback: {'slide': 1, 'kind': 'picture', 'why': 'gradient scrim', 'box': [0, 0, 1920, 1080]}
wrote contact.png, deck.html, deck.pdf, deck.pptx, report.json to out\portfolio
```

`score` is the governance score and `fails` counts the findings that block shipping. Each
`picture fallback` line is a picture in the PPTX (here the cover art); every other element,
charts and tables included, is native PowerPoint. The folder holds the deck in each format, one
PNG per slide under `slides\`, a contact sheet and the full report:

```powershell
Get-ChildItem out\portfolio -Name
```

```text
slides
contact.png
deck.html
deck.pdf
deck.pptx
report.json
```

### Same story, another pack

`--pack` swaps the visual language and keeps the content. These two commands made two of the
pictures above:

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\before-after.json --pack editorial -o out\before-after-editorial
.venv\Scripts\python.exe -m deck_engine render examples\retail-board.json --pack cinematic-blue -o out\retail-cinematic-blue
```

```text
ok=True score=100.0 fails=0 warns=0
wrote contact.png, deck.html, deck.pdf, deck.pptx, report.json to out\before-after-editorial
```

```text
ok=True score=100.0 fails=0 warns=0
  picture fallback: {'slide': 1, 'kind': 'art', 'why': 'generated artwork (SVG) placed as a picture', 'box': [0, 0, 1920, 1080]}
  picture fallback: {'slide': 1, 'kind': 'picture', 'why': 'gradient scrim', 'box': [0, 0, 1920, 1080]}
wrote contact.png, deck.html, deck.pdf, deck.pptx, report.json to out\retail-cinematic-blue
```

Neutral deck packs to try: `consult`, `editorial`, `cinematic-blue`, `research`, `dark-ops`.
A pack is a JSON file in `deck_engine/packs/`; add one by copying a file and changing values.

### Check a spec without writing files

```powershell
.venv\Scripts\python.exe -m deck_engine check examples\portfolio-matrix.json
```

```text
ok=True score=100.0 fails=0 warns=0
ghost deck (titles alone must tell the story):
   1. [cover] Home and Beauty carry growth; Toys and Apparel need a decision
   2. [auto] Home and Beauty grow fastest at 18.4% and 21.7%; Grocery holds the largest share
   3. [chart_drivers] Beauty pairs the highest margin, 41.0%, with the fastest growth
   4. [auto] Growth slowed in Q3 in every region except the South, which rose to 12.6%
   5. [closing] Decide: fund Home and Beauty, fix or exit Toys and Apparel
```

The ghost deck is the slide titles read alone: they should tell the whole story. `check` exits
with 1 when the spec is not shippable and then prints `repair:` lines a caller can send back to
the model that wrote the spec.

### Render a document

A spec with `"kind": "doc"` becomes Word (real styles, page-number fields, a table of contents),
PDF, HTML and PNG:

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\doc-memo.json -o out\memo
```

```text
ok=True score=100 fails=0 warns=0
  note: body[4] chart inserted as a picture (python-docx has no native Word charts; data stays in the spec)
wrote contact.png, doc.docx, doc.html, doc.pdf, report.json to out\memo
```

### Build a small web app (App Studio)

App Studio builds a full-stack app (a stdlib Python server, SQLite loaded from your files, plain
JavaScript screens) from one `app.json`, then checks its SQL, its figures and its screens in
headless Chrome. `build --kind` builds the checked template for that kind with its fictional
sample data; no model is involved:

```powershell
.venv\Scripts\python.exe -m app_studio build --kind insights -o out\app-insights
```

```text
app folder: out\app-insights
score 100 (100 - 20 per fail - 4 per warning), 0 fail(s), 0 warning(s); data: orders 525/525, targets 48/48
```

The check's screenshots are in `out\app-insights\_check\` (`screen-1-overview.png`,
`screen-2-products.png`, `phone.png`). Run the app, then open http://127.0.0.1:8800/
(leave out `--no-open` to have it open the browser for you; Ctrl+C stops it):

```powershell
.venv\Scripts\python.exe -m app_studio serve out\app-insights --no-open
```

```text
Sales insights is running at http://127.0.0.1:8800/  (Ctrl+C to stop)
```

The kinds:

```powershell
.venv\Scripts\python.exe -m app_studio kinds
```

```text
insights   Insights dashboard           Figures, trends and breakdowns from your tables, with filters and checks.
crm        CRM                          Companies, contacts, deals on a board, activities; my day and the manager view.
tracker    Tracker                      Items with status, owner and due date: board, my items, overdue, add and edit.
research   Research                     Findings with sources and quotes; compare options; every claim cites a page.
handbook   Handbook                     Your documents as searchable sections with contents.
quiz       Quiz and flashcards          Questions from your files: flip, score, shuffle.
```

### HTTP service

```powershell
.venv\Scripts\python.exe -m deck_engine serve --port 8790
```

```text
INFO:     Started server process [29996]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8790 (Press CTRL+C to quit)
```

From a second PowerShell window in the same folder (after the render above, which creates
`out\`):

```powershell
Invoke-RestMethod http://127.0.0.1:8790/health
$body = @{ spec = (Get-Content examples\before-after.json -Raw | ConvertFrom-Json); format = "pptx" } | ConvertTo-Json -Depth 50
$r = Invoke-WebRequest -Method Post -Uri http://127.0.0.1:8790/render -ContentType "application/json; charset=utf-8" -Body $body -OutFile out\before-after.pptx -PassThru
"status $($r.StatusCode), score $($r.Headers['X-Deck-Score']), fails $($r.Headers['X-Deck-Fails'])"
```

```text

  ok
  --
True

status 200, score 100.0, fails 0
```

`out\before-after.pptx` is the deck (46,108 bytes in this run). The server window logs:

```text
INFO:     127.0.0.1:62454 - "GET /health HTTP/1.1" 200 OK
INFO:     127.0.0.1:62459 - "POST /render HTTP/1.1" 200 OK
```

Routes: `POST /render`, `/check`, `/preview`, `/compose`, `/best-of`, `/brand/extract`;
`GET /catalog`, `/skills`, `/sources`, `/health`. A spec editor is served at
http://127.0.0.1:8790/studio. Server mode is locked down: images only as data: URIs or files in
`assets/`, the headless browser makes no network requests, at most 80 slides. A render with
`strict: true` and a governance failure is refused with 422 and the report.

### Deck Studio

A local app on top of the engine: drop in your files (tables, reports, notes), answer a few
questions, and get a deck, a Word or PDF document, or an app. It binds 127.0.0.1 only.

```powershell
.venv\Scripts\python.exe -m deck_engine studio
```

```text
Deck Studio on http://127.0.0.1:8795/  (model: none, set OPENVAULT_KEY)
```

Open http://127.0.0.1:8795/. With no model key it lays your data out by rules; to have a model
write the storyline, see `docs/STUDIO.md` ("The model key").

## Tests

The fast set (the CI `test` job; no browser):

```powershell
.venv\Scripts\python.exe -m pytest tests/test_fast.py tests/test_engine_plan.py tests/test_studio_provider.py tests/test_dumbbell.py tests/test_pdfread.py tests/test_history_gate.py -q
```

```text
............................................................s            [100%]
60 passed, 1 skipped in 25.98s
```

The one skip is the pre-push hook test, which needs `sh` on PATH ("no sh to run the hook").
Git for Windows ships one; put it on PATH for that window and it runs:

```powershell
$env:PATH = "C:\Program Files\Git\bin;" + $env:PATH
.venv\Scripts\python.exe -m pytest tests/test_history_gate.py -q
```

```text
.....                                                                    [100%]
5 passed in 14.04s
```

The full suite: every example renders through Chrome with 0 fails, native PPTX charts and tables,
every PPTX picture listed in the report, API lock-down, DMS binding against a fake DMS, App
Studio builds and walks, and pixel goldens. `-rs` prints why any test skipped:

```powershell
.venv\Scripts\python.exe -m pytest tests -q -rs
```

```text
........................................................................ [ 14%]
........................................................................ [ 28%]
............s........................................................... [ 42%]
........................................................................ [ 56%]
........................................................................ [ 70%]
.........................s.............................................. [ 84%]
........................................................................ [ 98%]
.......                                                                  [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  .\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ===========================
SKIPPED [1] tests\test_history_gate.py:99: no sh to run the hook
SKIPPED [1] tests\test_render.py:106: no approved goldens yet: run python tests/approve_goldens.py
509 passed, 2 skipped, 1 warning in 707.39s (0:11:47)
```

(The clone's absolute path in the warning line is shortened to `.`.) About 12 minutes on a
16 GB laptop. The first skip is the `sh` one above; the second is the pixel golden for
`before-after.json`, which has no approved golden in `tests/golden/` yet.

The pixel goldens in `tests/golden/` were approved on Windows; on Linux the fonts differ, so CI
leaves out the two English golden decks by name. To approve new goldens, look at the slides
first (`out/<name>/contact.png`), then run `tests\approve_goldens.py`.

Before a push, check that no branch reaches the private files removed from history on
2026-12-03:

```powershell
.venv\Scripts\python.exe tests\history_gate.py --all
```

```text
history gate: 48 ref(s) clean
```

## Where things are

| Folder | What |
|--------|------|
| `deck_engine/` | the engine: schema, layouts, charts, Chrome fit and measure, critic, PPTX, DOCX, HTTP API |
| `deck_engine/packs/` | visual languages as JSON (colours, fonts, type scale, title and card styles) |
| `deck_engine/studio/` | Deck Studio, the local app (decks) |
| `doc_studio/`, `app_studio/` | the Doc and App tabs of the studio |
| `examples/` | fictional specs, each marked "Example data, not real" |
| `tests/` | the suite and its goldens |
| `docs/` | `STUDIO.md` (the studio), learning logs, the engine plan, these screenshots |

`CLAUDE.md` holds the laws the repo keeps and the full command list. `CHANGELOG.md` says what
changed and why.

## Rules this repo keeps

- No company wordmarks, logos or slide templates in the repo, and nothing writes one onto a slide.
  Images are CC0 or Pexels and listed in `LICENCES.md`. Example data is fictional and says so.
- The engine holds no keys and calls no model. Writing a spec from a brief happens in the caller;
  `deck_engine/director.md` and `GET /skills` are the prompt pack it reads. The local studio is
  the one place a model key is used, read from the environment and never stored or logged.
- Charts and tables stay native in the PPTX. Every picture in a PPTX is listed in the report.
- Numbers come from rows: a figure bound from data is a cell or a declared transform of cells.
