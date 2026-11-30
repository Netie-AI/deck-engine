# deck-engine

Spec JSON in, governed decks and documents out: PPTX (native text, charts, tables), DOCX (real Word
styles), PDF, HTML and PNG previews. A standalone service next to Netie DMS. DMS calls it over HTTP
and never imports it.

## Laws (do not break)

1. DMS talks to the engine over HTTP only (`POST /render`, `/check`, `/best-of`, `/compose`,
   `GET /catalog`, `/skills`).
2. No Huawei, JPMorgan or other company wordmarks, logos or templates in the repo. Images are CC0
   or Pexels and listed in LICENCES.md. Example data is fictional and says so.
3. The engine holds no keys and calls no LLM. Idea generation (brief to spec) happens in the caller,
   through OpenVault, using `deck_engine/director.md` as the prompt pack.
4. Every PPTX picture is listed in the report (`pptx_fallbacks`). Charts and tables stay native.
5. Governance decides ship or not: a render with `fails > 0` is not shippable (`strict` refuses it).
6. Estate documents are laptop-ASCII: no em dash, curly quotes or arrow glyphs.
7. Commit or push only when Jian Hong asks.

## Three layers

| Layer | Where | What it decides |
|-------|-------|-----------------|
| Idea | `director.md`, `story.py` | the answer, the storyline, one claim per slide, evidence; checks every title number is shown on its slide, ghost deck, answer first, ends on an ask |
| Art direction | `style.py`, `layouts.py`, `packs/*.json`, `art.py` | pack (visual language), seeded choices (title treatment, card style, side swaps, cover composition), density; `best_of` keeps the best composition per slide |
| Governance | `browser.py` (measure), `critic.py`, `docs.review_doc`, `docx_out.check` | overflow, off-slide text, min font 14px, contrast, title lines, coverage, empty areas, source lines, banned words, rhythm; Word style readback |

## Pipeline

- Deck: spec -> `schema.validate` -> `html.build` (absolute boxes on 1920x1080, charts as SVG with
  `data-chart` JSON) -> Chrome via Playwright: fit (shrink to 0.76, grow to 1.3 where marked),
  measure -> `critic.review` (+ `story.check`) -> PNG, PPTX (`pptx_out` rebuilds every marked
  element natively), PDF.
- Doc: spec -> `docs.build_html` (A4 paged CSS, margin boxes for headers and page numbers) ->
  Chrome PDF -> TOC page numbers read back from the PDF (PyMuPDF), second pass -> `docx_out.build`
  (Word styles, odd/even footers with PAGE fields, TOC field pre-filled) -> `docx_out.check`.

## Packs

Decks: huawei-red, consult, research, cn-dashboard, editorial, dark-ops, cinematic-blue.
Docs: gov-official (GB/T 9704-2012), report-blue (annual report), memo.
A pack is JSON: colours, fonts (CSS stacks and Office names), type scale, margins, title styles,
card styles, chrome, hero art. Add a pack by copying one and changing values; no code.

## Commands

```
.venv\Scripts\python.exe -m deck_engine render examples\hw-business-review.json -o out\hw
.venv\Scripts\python.exe -m deck_engine render spec.json --pack cinematic-blue --seed 7 --best-of 4
.venv\Scripts\python.exe -m deck_engine variants spec.json -n 4        (same story, N art directions)
.venv\Scripts\python.exe -m deck_engine check spec.json
.venv\Scripts\python.exe -m deck_engine serve --port 8790
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe tests\approve_goldens.py                      (only after looking at the slides)
```

Setup: `py -3.13 -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt`. Playwright uses
the installed Chrome or Edge; no browser download.

## HTTP API

`POST /render {spec, theme?, seed?, format, strict?, best_of?}` returns the file. Formats: deck
pptx|pdf|html|png|zip, doc docx|pdf|html|png|zip. Headers: X-Deck-Score, X-Deck-Fails,
X-Deck-Warns, X-Deck-Fallbacks. Errors are 422 with `{"error": "spec", "errors": [...]}` or
`{"error": "governance", "report": {...}}`.
`GET /skills?kind=deck|doc` is the versioned skill pack a model reads. `POST /compose {evidence}`
lays governed evidence out with no model (the floor and the fallback). `/check` returns `repair`
lines a caller sends back to its model.
Server mode is locked down: images only as data: URIs or files in `assets/` (or
DECK_ENGINE_ASSETS); the headless browser blocks all network requests; colours must be #RRGGBB;
80 slides or 600 doc blocks max; DECK_ENGINE_WORKERS (default 2) renders at a time.

## Verify a change

1. `pytest tests -q` (fast, api, render, goldens).
2. Look at `out/<name>/contact.png`. Numbers are not enough; read the slides.
3. PPTX: export through PowerPoint and compare with the Chrome PNGs. DOCX: export through Word to
   PDF and compare page counts and layout with the engine PDF.
