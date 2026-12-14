# deck-engine

deck-engine turns a JSON spec into finished decks and documents: PowerPoint with native text,
charts and tables, Word with real styles, and PDF, HTML and PNG previews.
Every render is laid out and measured in a real browser, then checked by governance rules
(overflow, minimum font size, contrast, source lines, every title number shown on its slide).
A render with a failing check is marked not shippable, and strict mode refuses it. The engine
holds no keys and calls no model.

All data in the examples below is fictional and says so on every slide.

| | |
|---|---|
| ![Margin bridge: waterfall with four labelled moves](assets/screenshots/decks/retail-board-02-margin-bridge.png) | ![Regional growth: heat table with trend lines and a bar ranking](assets/screenshots/decks/portfolio-matrix-04-region-heat.png) |
| `examples/retail-board.json`, slide 2 | `examples/portfolio-matrix.json`, slide 4 |
| ![Before and after: handling time per site as a dumbbell chart](assets/screenshots/decks/before-after-01-handling-time.png) | ![App Studio: a sales insights app built from the insights template](assets/screenshots/apps/insights-overview.png) |
| `examples/before-after.json`, slide 1 | App Studio, `--kind insights` |

The four pictures are one size (1280x720) and live in [assets/screenshots](assets/screenshots/README.md),
grouped as `decks/` and `apps/`; the index there says how each was made.

The same repository holds App Studio, which builds a small full-stack app (a Python server, a
SQLite database with an undo history, and a browser front end) from a template and your tables.

## Install

Windows, Python 3.13, and an installed Chrome or Edge. Playwright drives the browser you
already have, so there is no browser download.

```powershell
git clone https://github.com/Netie-AI/deck-engine.git
cd deck-engine
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

The last line starts like this (34 packages on Windows, 33 on Linux; cut here):

```
Successfully installed XlsxWriter-3.3.5 annotated-doc-0.0.7 annotated-types-0.8.0 anyio-4.16.0 ...
```

## Render a deck

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\retail-board.json -o out\retail
```

```
ok=True score=100.0 fails=0 warns=0
  picture fallback: {'slide': 1, 'kind': 'art', 'why': 'generated artwork (SVG) placed as a picture', 'box': [0, 0, 1920, 1080]}
  picture fallback: {'slide': 1, 'kind': 'picture', 'why': 'gradient scrim', 'box': [0, 0, 1920, 1080]}
wrote contact.png, deck.html, deck.pdf, deck.pptx, report.json to out\retail
```

`deck.pptx` rebuilds every text box, chart and table natively; the two lines above list the only
pictures in it (the cover artwork). `out\retail\slides\` has one PNG per slide and `contact.png`
shows them all.

Check a spec without writing files. The ghost deck is the titles alone, which should tell the story:

```powershell
.venv\Scripts\python.exe -m deck_engine check examples\portfolio-matrix.json
```

```
ok=True score=100.0 fails=0 warns=0
ghost deck (titles alone must tell the story):
   1. [cover] Home and Beauty carry growth; Toys and Apparel need a decision
   2. [auto] Home and Beauty grow fastest at 18.4% and 21.7%; Grocery holds the largest share
   3. [chart_drivers] Beauty pairs the highest margin, 41.0%, with the fastest growth
   4. [auto] Growth slowed in Q3 in every region except the South, which rose to 12.6%
   5. [closing] Decide: fund Home and Beauty, fix or exit Toys and Apparel
```

Documents use the same command:

```powershell
.venv\Scripts\python.exe -m deck_engine render examples\doc-memo.json -o out\doc-memo
```

```
ok=True score=100 fails=0 warns=0
  note: body[4] chart inserted as a picture (python-docx has no native Word charts; data stays in the spec)
wrote contact.png, doc.docx, doc.html, doc.pdf, report.json to out\doc-memo
```

## Run it as a service

```powershell
.venv\Scripts\python.exe -m deck_engine serve --port 8790
```

```
INFO:     Started server process [23996]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8790 (Press CTRL+C to quit)
```

In a second terminal, wrap a spec in a request body and ask for a PPTX:

```powershell
.venv\Scripts\python.exe -c "import json; json.dump({'spec': json.load(open('examples/before-after.json', encoding='utf-8')), 'format': 'pptx'}, open('out/body.json', 'w', encoding='utf-8'))"
curl.exe -s -o out\before-after.pptx -D - -X POST http://127.0.0.1:8790/render -H "Content-Type: application/json" --data-binary "@out\body.json"
```

```
HTTP/1.1 200 OK
date: Fri, 04 Dec 2026 02:05:50 GMT
server: uvicorn
x-deck-score: 100.0
x-deck-fails: 0
x-deck-warns: 0
x-deck-fallbacks: 0
content-disposition: attachment; filename="The-new-triage-desk-cut-handling-time-at-every-site.pptx"; filename*=UTF-8''The-new-triage-desk-cut-handling-time-at-every-site.pptx
content-length: 46111
content-type: application/vnd.openxmlformats-officedocument.presentationml.presentation
```

The `x-deck-*` headers carry the governance result. Add `"strict": true` to the body and a spec
that fails a check comes back as 422 with the report instead of a file. Pass `--preset` on the CLI
(or `"preset"` in `style` / `/render`) to render the same deck spec across the 12 style presets
(`consulting-light`, `dark-minimal-photo`, `mixed-slate`, `light-executive-insight`, `dark-tech-neon`,
`consulting-red`, `minimal-light`, `editorial-data`, `bento-grid`, `zukai-diagram`, `launch-event`,
`swiss-grid`) and `--story` (`pyramid`, `strategic-narrative`, `classic-pitch`) to select the
narrative arc. Other formats are `pdf`, `html`, `png` and `zip`; `GET /catalog` lists layouts,
presets, story structures and packs. The full API, the laws the engine keeps and the pipeline are
in [CLAUDE.md](CLAUDE.md).

## Build an app

```powershell
.venv\Scripts\python.exe -m app_studio build --kind insights -o out\app
```

```
app folder: out\app
score 100 (100 - 20 per fail - 4 per warning), 0 fail(s), 0 warning(s); data: orders 525/525, targets 48/48
```

```powershell
.venv\Scripts\python.exe -m app_studio serve out\app --port 8800
```

```
Sales insights is running at http://127.0.0.1:8800/  (Ctrl+C to stop)
```

`.venv\Scripts\python.exe -m app_studio kinds` lists the six kinds App Studio can build, one line
each (name, title, description).

## Run the tests

The CI test job runs this fast set (output from Linux):

```powershell
.venv\Scripts\python.exe -m pytest tests/test_fast.py tests/test_engine_plan.py tests/test_studio_provider.py tests/test_dumbbell.py tests/test_pdfread.py tests/test_history_gate.py -q
```

```
.............................................................            [100%]
61 passed in 7.82s
```

The full suite (output from Windows):

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```

```
........................................................................ [ 14%]
........................................................................ [ 28%]
........................................................................ [ 42%]
........................................................................ [ 56%]
........................................................................ [ 70%]
........................................................................ [ 84%]
........................................................................ [ 98%]
.......                                                                  [100%]
(one deprecation warning from the FastAPI test client, cut here)
511 passed, 1 warning in 956.47s (0:15:56)
```

The suite renders every example in Chrome, so it takes minutes, not seconds (6 to 16 here,
depending on free memory). The pixel goldens in `tests/golden` were approved on Windows. On Linux
a plain full run fails the three consult-pack goldens (those decks fall back to other fonts) and,
without the Noto CJK fonts and `docker/fonts.conf` that the CI render job installs, also the
Chinese golden and the exemplar deck's coverage check; the CI render job leaves out the
consult-pack goldens with the three `--deselect` lines in `.github/workflows/ci.yml`.
`.venv\Scripts\python.exe tests\history_gate.py --all` checks that no branch reaches files removed
from this repository's history.

## More

- [CLAUDE.md](CLAUDE.md): the laws, the three layers (idea, art direction, governance), packs, commands and the HTTP API.
- [docs/STUDIO.md](docs/STUDIO.md): Deck Studio, the editor on top of the engine.
- [LICENCES.md](LICENCES.md): every image in `assets/` and its licence (CC0 or Pexels).
- [CHANGELOG.md](CHANGELOG.md): what changed, release by release.
