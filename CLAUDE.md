# deck-engine

Spec JSON in, governed decks and documents out: PPTX (native text, charts, tables), DOCX (real Word
styles), PDF, HTML and PNG previews. A standalone service next to Netie DMS. DMS calls it over HTTP
and never imports it. A spec can also name its data (DMS warehouse tables, CSV/JSON files, inline
rows) and the engine fetches and binds it at render time (`sources.py`).

Read docs/WHY.md first: the goal, the five steps of the loop and what waits. Work that shortens no step waits.

## Laws (do not break)

1. DMS talks to the engine over HTTP only (`POST /render`, `/check`, `/best-of`, `/compose`,
   `GET /catalog`, `/skills`, `/sources`). The engine reads DMS over HTTP only, read-only
   (`/v1/library/warehouse/...` under a Space), from the URL in its own setting, never from a spec.
2. No Huawei, JPMorgan or other company wordmarks, logos or templates in the repo, and no code or
   example puts one on a slide. Images are CC0 or Pexels and listed in LICENCES.md. Example data is
   fictional and says so. Private working files stay out of the tree (`.gitignore` holds them).
3. The engine holds no keys and calls no LLM. Idea generation (brief to spec) happens in the caller,
   through OpenVault, using `deck_engine/director.md` as the prompt pack. The one exception is
   the local studio: Deck Studio (`deck_engine/studio/`) and its Doc, App and Media tabs (`doc_studio/`,
   `app_studio/`, `media_engine/` with its Film part `vid_engine/`). Decks and docs call OpenVault over HTTP with a role name (OPENVAULT_KEY), or
   the Cursor API over HTTP when DECK_STUDIO_CURSOR is exactly 1, or with a key of the user's
   own: the Huawei Ascend Model Plaza on the intranet (ASCEND_API_KEY; deepseek-v4.1-flash, falls
   back to qwen4-35b-a3b, vision qwen3.8-27b; the colleague default and the only one for company
   content), DeepSeek (DEEPSEEK_API_KEY), Qwen (DASHSCOPE_API_KEY) or any OpenAI-compatible endpoint
   (DECK_STUDIO_LLM_BASE_URL, _MODEL, _KEY); those send a model id, one model for every job, and a
   fallback is never silent (usage `fallback_from`) (`studio/provider.py`). Apps call the Cursor
   Cloud Agents API (CURSOR_API_KEY) or, without it, the same studio model. The intake and gates
   lanes (`intake/`, `gates/`) are studio family too. It reads keys from the environment, never
   stores, logs or returns them, and binds 127.0.0.1 only. Only the studio family imports `studio/`;
   the engine imports none of it.
4. Every PPTX picture is listed in the report (`pptx_fallbacks`). Charts and tables stay native.
5. Governance decides ship or not: a render with `fails > 0` is not shippable (`strict` refuses it).
6. Estate documents are laptop-ASCII: no em dash, curly quotes or arrow glyphs.
7. Commit or push only when Jian Hong asks.
8. Numbers come from rows. A bound figure is a cell or the declared transform of cells; a dataset
   the engine cannot read in full is refused, never aggregated in part. Over HTTP the engine binds
   only when the request says `bind_data: true`, so a model-written spec cannot carry its own
   numbers past the caller's number guard.

## Three layers

| Layer | Where | What it decides |
|-------|-------|-----------------|
| Idea | `director.md`, `exemplars.json`, `story.py` | the answer, the storyline, one claim per slide, evidence; checks every title number is shown on its slide, ghost deck, answer first, ends on an ask |
| Art direction | `style.py`, `layouts.py`, `packs/*.json`, `art.py` | pack (visual language), seeded choices (title treatment, card style, side swaps, cover composition), density; `best_of` keeps the best composition per slide |
| Governance | `browser.py` (measure), `critic.py`, `docs.review_doc` (+ `docs.measure_width`), `docx_out.check` | overflow, off-slide text, min font 14px, contrast, title lines, coverage, empty areas, source lines, banned words, rhythm, thin pages in dense decks; Word style readback |

## Pipeline

- Data (both kinds, when the spec has `data`): `sources.resolve` fetches each dataset (rows, file,
  dms), runs its transform (derive, filter, group_by, agg, derive_after, select, sort, top), binds
  chart/table/kpis blocks and `{{name.field}}` text, drops `data`, and the report gets `data`
  (origin, table, Space scope, rows read of total, transform, `missing`: empty cells a chart left out; never drawn as 0, and
  `charts.WHOLE_KINDS`, whose figures need all values, are refused). Leftover `{{...}}` fails governance.
- Deck: spec -> `schema.validate` -> `html.build` (absolute boxes on 1920x1080, charts as SVG with
  `data-chart` JSON) -> Chrome via Playwright: fit (shrink to 0.76, grow to 1.3 where marked),
  measure -> `critic.review` (+ `story.check`) -> PNG, PPTX (`pptx_out` rebuilds every marked
  element natively), PDF.
- Doc: spec -> `docs.build_html` (A4 paged CSS, margin boxes for headers and page numbers) ->
  Chrome PDF -> TOC page numbers read back from the PDF (`pdfread.py`, pypdfium2), second pass ->
  `docx_out.build` (Word styles, odd/even footers with PAGE fields, TOC field pre-filled, native
  Word charts from `docx_charts.py`) -> `docx_out.check`.

## Packs

Decks: hw-report (work-report look, the default for Chinese reviews), hw-vivid (hw-report made fuller and
colourful: red and blue leads, six series colours, red title bar; `look: hw-report` shares its CSS and chart polish), huawei-red,
huawei-review (probation, DRB and monthly reviews), consult, research,
cn-dashboard, editorial, dark-ops, cinematic-blue.
Docs: gov-official (GB/T 9704-2012), report-blue (annual report), memo.
Page shape choices (`style.VARIETY`): a pack lists what it allows (`msg_styles` bar|rail|line|plain, `callout_styles`
note|soft|outline, `bg_tones` white|warm|cool, `interludes` dark statement pages, `chart_styles` grid|focus|labels,
`margin_scales`, plus `title_styles` rail|number and card `top`), the seed picks, `style.<key>` wins. A pack that lists
nothing keeps the old page. The wider lists count only when the style says `variety: true` (every deck the studio makes new); a spec without it
picks from the pack's `classic` lists, so a deck saved before 18 Dec 2026 looks the same when it is made again. `studio/look.py` judges looks by page skeleton (a colour blind grid of used cells and the
background class), so a recoloured copy of one template reads as the same look.
A pack is JSON: colours, fonts (CSS stacks and Office names), type scale, margins, title styles,
card styles, chrome, hero art. Add a pack by copying one and changing values; no code.
`deck_engine/variation/` (docs/VARIATION_ENGINE.md) is a bench for page shapes, off unless DECK_VARIATION_ENGINE=1 and called by nothing:
packs, templates and `style.VARIETY` win; add looks there, not to the bench.

## Exemplars

`deck_engine/exemplars.json` is the packed-page guidance the model reads through `/skills`: measured
figures, principles and one working spec per pattern, all with fictional data. Reference images go
in `refs/` (git-ignored) and never into the repo (law 2). To add a pattern: measure the page,
write a slide with an `exemplar` object, render the file and read the slide.
`deck_engine/house.json` is the house library (pack hw-report): one slide per page pattern learned
from the reference decks, plus composition rules; `/skills` serves it as `house`. Its building blocks:
`cards` (icon or number, title, figure, mini chart, body, points, tags; `rows` for row-band
frameworks, `connect` for process chains), 111 own-drawn line icons (`icons.py`, listed pictures in
PPTX), chart annotations (highlight, cagr, notes, target, delta; native in PPTX), kpis style ring,
zone tints, the `arch` diagram (`arch.py`: dashed or tinted bands, groups of chips, numbered markers,
legend, side rail; the layered solution page), and `frames.py`: `delta` (before/after circles with a
growth arrow and mini columns, the evidence grid), `stairs` (maturity staircase), `hub` (scenarios round
one subject). `style.transition` morph|fade writes PowerPoint morph with a fade fallback; blocks sharing a
`morph` id pair up across slides. docs/LEARNING-LOG.md records each study round. `python -m deck_engine learn <pptx|pdf|folder|bundle> --name X`
measures sample slides into `learned/X/` (private, git-ignored); `compare` scores a render against the
original. `python -m deck_engine.composition x.pptx` reads a deck's layers from its XML (fills, alpha,
gradients, dashes, shadows, panel on panel), numbers only, never text. PPTX keeps what it measured:
gradients with per-stop alpha, dashed and see-through borders, box-shadow as a native outer shadow.

## Progress, the tray and ffmpeg

- `studio/pace.py` watches every job table and answers how far, how long still, is it alive. A lane only has to say what it does through its
  `log` or `stage` ("wrote 3 of 8 pages": the count gives the time). `static/live.js` draws the one card; a page never draws its own.
- `packaging/tray.py` is the Windows icon; `netiedeck.py` starts the server in a thread and has no console: no `input()`, no black windows, `tray.ask` to say something.
  `packaging/try_exe.py` runs the built exe in CI. `media_engine/getff.py` fetches ffmpeg (GPL, never inside the exe), pinned by sha256.
- `studio/spend.py` (docs/SPEND.md) writes one line for every question to a chat model, in `provider._post`. A thread that asks a model comes from `spend.Pool` or
  `spend.carry`, never from a bare pool: that loses the job, the pinned key and the stop. `studio/compare.py` makes one example with every key.
- `/cases/` is written in Chinese; `static/cases-en.js` is its English. New text there needs a line in it (tests/test_cases_english.py).

## Deck Studio (the editor UI)

`deck_engine/studio/index.html`, one static file served by the engine at `/studio` (`/` redirects).
No build step, no CDN. It talks to the engine over HTTP only (`/catalog`, `/preview`, `/render`,
`/compose`, `/best-of`, `/skills`, `/studio/samples`), so it can move to its own repo unchanged:
open it with `?api=http://host:8790` (the engine then needs CORS for that origin).
Edit loop: every change goes to `POST /preview`, which builds, fits and governs the whole deck but
shoots JPEGs only of slides whose content changed (selected slide first). A big deck loads in two
passes: 12 slides, then the rest. Generate: from data through `/compose` (no model), or paste a
spec a model wrote from the `/skills` prompt. The engine still calls no model (law 3).
The tile at the top left is the menu of the other Netie apps. `DECK_SUITE_FILE` names their list (`suite.json`, written by
Netie Crew's page "Netie apps"; contract `docs/SUITE.md` there) and `GET /studio/suite.json` gives what is clean in it. Unset, or
with fewer than two apps, the tile and "Deck Studio" stand there. There is no sign-in here, so everybody who can open the page
sees every app of that file. `studio/netie-bar/` and `deck_engine/suite_list.py` are Netie Crew's own files: never edit a copy.
The page has the one Netie look, light and dark as the system says. Colours, sizes and weights come only from the tokens at its
top; a slide keeps its own colours. `tests/test_app_switcher.py` holds all of this.

## Panorama and bloom

- `panorama.py`: diagram `panorama`, the one-page dense architecture sheet (figures per area, layers, systems). All spacing is whole units
  of `U` (8px, half units inside a chip), peers share one size, one type size per role, never under 14px; a page too full is refused, not squeezed.
- `studio/bloom.py`: one message as many different pages (`python -m deck_engine.studio.bloom labels|pick|make|learn`). Each page has a label:
  what it says, mood, occasions, the facts it needs. Order of rule: the data must fit, then the occasion, then the seed draws, tilted by what this
  person kept (`bloom-taste.json` in the store: page names and two numbers, never content). No model. Not on the front page yet.
- `studio/layers.py`: eight of bloom's pages with depth, for few words: a picture or one colour fills the sheet, things stand in front of and behind each
  other, three of them need only a sentence. A canvas box with role `art` and type of 200px or more is a backdrop: text may stand on it.
- `studio/taste.py`: is the page dull? `judge` measures type size, how much of the sheet speaks, one thing seen first, holes; `settle` sets a slide in the
  largest type that fits (`text_scale` on the slide); `choose` draws more pages than it shows and keeps the best that look different. A page the founder calls
  slop goes into `tests/probes/taste/` and must be faulted before the fix is written.
- `studio/authored.py` (华为密排): the finished pages of examples/hw-iron-triangle.json as fill-in forms. The writer gives words and figures, the design
  is fixed, no word of the sample stays, every figure is proved with `trace.check`. `write(form, facts, ask, sets)` takes any model. Not on the front page yet.
- `studio/formbank.py`: every good page becomes a form by itself (`python -m deck_engine.studio.formbank learn deck.json|deck.pptx`, `merge`, `count`).
  The part that is filled is always masked (a person's own bank keeps the page beside it as `was`, never sent, never shared), each form is rendered full and must hold and look new, `have` + `pick` choose by what the data can carry and
  a seed, `write` fills with any model. `deck_engine/forms.json` is generated from the fictional examples (`learn ... --bank deck_engine/forms.json`), never
  by hand; a person's own forms are `forms.json` in the store. A PPTX page keeps every box in place, without its pictures and without bars or colours drawn from old figures.
- `studio/redraw.py`: what comes before them. `notes` (words and tables to the content bloom draws from; figures proved, missing facts asked for) and
  `picture` (a dense page to an editable panorama; every figure read is listed for a person to check). Any model. Not on the front page yet.

## One design for a whole deck, recipes, and the harness

- `stage.py`: `style.stage` (mast, side, shelf, tray, arc, fold, scene) puts a ground behind dense pages and every block on a sheet in front of it.
  Native shapes, drawn first; `slide.stage` changes or drops it on one page. A ground is not content: the empty-area check ignores it.
- `studio/suite.py`: colour, ground, cover, title and card style chosen together for the whole deck. `draw` deals them (red leads, the request and what the
  person kept tilt the rest), `ask_for` lets a model design its own, `offers` draws them on the real pages and shows only those that pass. `check` guards
  suites from outside. The front page restyles a finished deck without a model (`desk.restyle`), and the project keeps the design.
- `studio/recipe.py`: a finished deck as a way of working: design, pages, forms, and which paper feeds which page. The person's own copy keeps titles and
  file names; `share` builds the travelling copy from an allow list and `check` reads it back (no title, file name, header or figure).
- `studio/fit.py`: the data decides how many. A form drawn for five that gets six draws the sixth (row, column or ring of a PowerPoint page too) or takes the
  shape that carries six; candidates are drawn and measured; what does not fit is said (`short`), never dropped.
- `studio/agent.py`: the harness. A model gets tools on a deck (forms, charts, parts, panels, words, design, tables by SELECT, web, pictures); every step is
  measured and taken back when it breaks a page, and every figure is proved. What a person types under a deck goes here first (`desk._hands`), and a
  new deck gets one look at its weakest pages (`desk._better`). Other agents use the same tools: `python -m deck_engine.studio.agent mcp RUN_FOLDER`.
  A new ability is a `@tool` with a rule in it and a test that the rule holds; never a rule only in the prompt.
- `studio/dense_mode.py` (密排 on the plan card): every section and table of the papers gets a page. Its style says `variety: false`: such pages are packed to the edge, so a
  design gives them colour, cover and depth only (`suite.packed`), and each page keeps all of its own geometry for later changes.
- `studio/learnkit/`: what this laptop learned (catalog, glossary, answers, feedback); `hook.py` is its one door. The plan card asks three questions at most.
- Tests: tests/test_suite.py, tests/test_agent.py. After a change draw two examples in three designs and look.

## Brand

`style.brand = {name, logo, logo_place top-right|footer|none, accent, accent2, font, font_ea}` sits on
top of any pack (`deck_engine/brand.py`). It recolours the pack, keeps text roles at 4.5:1, puts the
logo on every page, and writes the brand palette and fonts into the PPTX theme. The logo comes in the
request (data: URI or an asset file), never from the repo (law 2), and is listed in `pptx_fallbacks`
as `logo` (law 4). `POST /brand/extract {pptx}` reads a brand from a company template.

## Commands

```
.venv\Scripts\python.exe -m deck_engine render examples\hw-business-review.json -o out\hw
.venv\Scripts\python.exe -m deck_engine render spec.json --pack cinematic-blue --seed 7 --best-of 4
.venv\Scripts\python.exe -m deck_engine variants spec.json -n 4        (same story, N art directions)
.venv\Scripts\python.exe -m deck_engine check spec.json
.venv\Scripts\python.exe -m deck_engine serve --port 8790             (editor at http://127.0.0.1:8790/studio)
.venv\Scripts\python.exe -m deck_engine studio --open                  (Deck Studio on 127.0.0.1:8795; or studio.cmd)
.venv\Scripts\python.exe -m deck_engine rebuild deck.pptx -o out\learn\x [--skill out\skills\x]  (rebuild and compare)
.venv\Scripts\python.exe -m deck_engine dms --dms http://127.0.0.1:8091 --space sp_warehouse_ops   (tables + columns)
.venv\Scripts\python.exe -m deck_engine render examples\dms-warehouse-ops.json --dms http://127.0.0.1:8091
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe tests\approve_goldens.py                      (only after looking at the slides)
.venv\Scripts\python.exe tests\history_gate.py --all                   (no ref may reach a removed private path)
```

Setup: `py -3.13 -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt`. Playwright uses
the installed Chrome or Edge; no browser download.

## HTTP API

`POST /render {spec, theme?, seed?, format, strict?, best_of?, bind_data?}` returns the file. Formats: deck
pptx|pdf|html|png|zip, doc docx|pdf|html|png|zip. Headers: X-Deck-Score, X-Deck-Fails,
X-Deck-Warns, X-Deck-Fallbacks. Errors are 422 with `{"error": "spec", "errors": [...]}` or
`{"error": "governance", "report": {...}}`, and for data `{"error": "data", "errors": [...]}` (422, or
502 when DMS is unreachable or returns a partial table).
`POST /preview {spec, shots?, width?, bind_data?}` returns the governance report, block boxes and JPEG data URIs
of the slides asked for (decks only). `POST /brand/extract {pptx}` returns a brand from a template.
`GET /sources?space_id=` lists the adapters and, when DECK_ENGINE_DMS_URL is set, the DMS tables and
columns that Space may read. `/compose {evidence, bind_data}` accepts `data` too: a section's `data`
becomes its rows, a chart's `data` its chart rows.
`GET /skills?kind=deck|doc` is the versioned skill pack a model reads. `POST /compose {evidence}`
lays governed evidence out with no model (the floor and the fallback). `/check` returns `repair`
lines a caller sends back to its model. Every report (`/check`, `/render`, `/preview`) carries `page_text`: per slide
`{slide, text, page_number, markers, ticks}` read from the fitted page (SVG chart labels too), per doc page `{page,
text, page_number}` read from the final PDF. A caller's number guard judges `text`; the footer number, the engine's
own ordinals (`markers`: 01, 02 on agenda, closing, cards; the number of a kicker the engine wrote: hw-report's
"2.1 · Plan" or a slide's `"auto_kicker": true`) and chart axis tick labels (`ticks`) are kept apart. A kicker the spec
wrote is text. Doc pages carry `markers` too: heading and caption numbers the engine gave ("2.1", "表 1") when the rest
of the line is that heading or caption, and TOC page numbers on the contents page; tracked text is read whole. Doc chart axis ticks go to `ticks`.
`tests/test_compose_contract.py` holds the line: every figure in `text` on a composed page traces to the evidence.
Server mode is locked down: images only as data: URIs or files in `assets/` (or
DECK_ENGINE_ASSETS); the headless browser blocks all network requests; colours must be #RRGGBB;
80 slides or 600 doc blocks max; over HTTP also 60 rows per deck table, 500 per doc table, 400 points per
chart series, 200 items per list and 20,000 characters per text (`schema.sizes`, after data binding, before
Chrome; the studio and the CLI are not capped); DECK_ENGINE_WORKERS (default 2) renders at a time, each within
DECK_ENGINE_RENDER_TIMEOUT seconds (default 300, 0 off; past it a 503 `{"error": "timeout"}`; the studio and
the CLI have no such limit). Data: file
sources are refused (CLI only), a spec field `url` is refused, 20 datasets and 10,000 rows per
table max, DECK_ENGINE_DMS_TIMEOUT (default 20 s).

## Deck Studio

`deck_engine/studio/`, docs/STUDIO.md. Tabs Deck | Doc | App: `doc_studio/` writes Word and PDF
documents (learning summary, weekly report, minutes, probation self-review; zh or en) through the
doc path; `app_studio/` builds full-stack apps (see App Studio below). Without a key the Doc tab
lays files out by rules and the App tab builds a rules-made app (`app_studio/floor.py`). Data (CSV, Excel, JSON, paste) -> brief -> storyline
(Claude, editable) -> style (real previews per pack) -> deck. Uploaded tables are datasets the
spec binds by name; derived sets use `{"from": "upload", "upload": name, ...transform}`. The figure
guard (`studio/trace.py`) traces every number left on a slide to a cell or a plain derivation of
cells; an untraced figure is a fail (rule `untraced`) and goes back to the model with the layout
findings (DECK_STUDIO_REPAIRS rounds). No key: the data is laid out through `compose.py`.
Web research (`studio/web_research.py`, opts `web`): a topic with no data gets one model call that searches
the web and returns cited facts and tables; they become datasets (`web_facts`, one row per fact with its URL)
and evidence passages, facts without a source URL are dropped, and ascend (no web) says so and builds without.
Deck battle (`studio/battle_deck.py`): 24 topics x packs x densities x seeds through outline, design, repairs
and render; `studio/dense.py` reports the dense-page checklist per slide.
`battle_deck` deals every case its own pack and look (title treatment, card, cover, palette) and `--variants K` renders one
brief K ways with the pairwise look distance (`studio/look.py`: layout, colour and hash from slide PNGs, 0 same, 0.20+ clearly
different); `studio/battle_rank.py` ranks any decks (battle folders or bare .pptx) by governance, dense score, fails, warns,
look distance and pages.
Dense decks fit before they fill: `studio/budget.py` gives the writer character budgets from the layout geometry (cards, bullets,
tables, KPIs; Latin and Chinese; at fit 0.85, never under 14px) in the prompt and per slide, and in a repair sends the exact
budget of each box ("card 4 body: 96 chars max, now 141"). A slide that overflows, shrinks or sets text under 14px is fixed
first (cut words or split, no shrinking, no new blocks); only a slide that fits may get a block, into a measured blank area
with its own budget. Dense decks get 4 repair rounds, the best round is kept (fails, then dense score, then score), rounds 3 and 4
run on the strong route.
Prompt sizes (`studio/prompts.py`): every studio call is built from sized parts, measured (`prompts.LOG`, `prompts.table()`,
DECK_STUDIO_PROMPT_LOG as JSON lines) and held to a target (writer 40k tokens in, repair 20k; DECK_STUDIO_WRITER_TOKENS and
DECK_STUDIO_REPAIR_TOKENS): lowest priority parts are shortened or cut first and the cuts are logged. The writer gets the director
sections it needs, the fields of the blocks in use, the 3 house patterns and 1 exemplar that match the storyline, budgets for the
block kinds in use, and a long table as its columns and a sample (the binder fills the numbers). A repair sends only the failing
slides (the worst first when they do not all fit) with their repair lines and the model answers with patches that are merged back
(a list splits a slide); data or spec errors still send the whole deck. DECK_STUDIO_PATCH_REPAIRS=0 turns patches off.
`studio/learn.py` rebuilds a reference PPTX with the engine and compares slide by slide (no model);
what can be shared from it is a skill: structure only, no words, numbers or pictures
(`learn.check_skill`). Originals, rebuilds and reports stay in the store or `out/`, never in the repo.

## Playbook, marks and guides

- `docs/README.md` lists every document (tests/test_docs_index.py). `packaging/share.py` makes one folder with every example and guide, `packaging/release.py` the exe
  and the kit. A new ability gets a case in cases.json with a picture (`docs/guide/deck_pics.py`), then `play_pics.py` and `playbook.py`.
- `studio/work/playbook/cases.json` is the one source of the page `/#/play`, the guide and the pack. `[[name]]` is the exact word on a control;
  tests/test_playbook.py looks each one up. A finished file is `demos/<id>/golden.json` or an `examples/*.json`; its figures are proved from the papers.
- `deck_engine/marks.py`: `marks` on an image block (`{shape box|circle|arrow|bracket, at shares of the picture, label, text}`). Every mark has an
  exact name or the spec is refused. `/annotate/` (`studio/annotate.py`) is the page for photos.
- Guides: `docs/guide/studio_shots.py`, `media_shots.py` (marks by selector through `annotate.py`, names read from the page), then `play_pics.py`,
  `playbook.py`, `media_guide.py`, `build.py`. Run them again after a change to a page, and look at the pictures: they find real faults.

## Lanes: template hub, intake, gates (docs/LANES.md is the contract)

Security line for all three: company content stays on the laptop or the intranet; only structure,
code and rules leave; company content goes only to the intranet provider (`ascend`).
- Template hub (docs/HUB.md): `studio/classify.py` labels every slide on the laptop (archetype,
  quality high|mid|low, style huawei|other, density low|mid|high; thresholds QUALITY, STYLE, DENSITY
  need calibration on ~200 real pages); `studio/hub.py` contribute, upload, pull;
  `studio/hub_server.py` the hub (127.0.0.1, sha256-stored tokens, fingerprint dedupe, ed25519-signed
  manifest, owner-only withdraw). `learn.check_skill` (key allow list, enum values only, SKILL.md must
  equal `learn.skill_md`) runs on export, before upload, on the hub and on pull. Pulled packs land in
  STORE/skills/hub-<id>/; `library.text(store, pack)` ranks high quality and matching style first.
  `python -m deck_engine contribute deck.pptx [--upload]`, `hub serve --root DIR`, `hub pull`,
  `hub token add|revoke`. The studio pulls once a day when DECK_STUDIO_HUB_URL is set.
- Intake (docs/INTAKE.md, `intake/`): any file in, a masked, classified record in
  STORE/intake/catalog.jsonl. OCR tiers 0 native, 1 local RapidOCR, 2 `model.see` only for weak
  pages, 3 OCR numbers flagged for the uploader. Models only when the provider is in
  INTAKE_PROVIDERS (default ascend). Originals are never copied into the store; text is masked
  before it is stored or sent. Confirmations teach `learned_rules.json`. `python -m intake
  add|watch|confirm|report|forget|import`; routes /api/intake/... mounted by the studio app.
- Gates (docs/GATES.md, `gates/`): one DRAFT ontology (gates/ontology.json, every gate and check
  confirmed=false until Jian Hong confirms). Rule pre-check over the catalog (pass|fail|unknown with
  citations; unknown never passes), shadow reviewer (GATES_MODEL_PROVIDERS default ascend, hidden from
  authors), human verdicts, agreement (kappa; nothing claimed below 30 cases; a model check reaches
  advisory only at >= 90% precision over >= 30 flags and never blocks), recurring comments become
  draft checks, boss summary as WeLink Markdown, deck spec and doc spec (numbers only from results).
  `python -m gates check|validate|confirm|overlap|shadow|human|agreement|proposals|boss`.

## Project decks (docs/PROJECT-DECKS.md is the contract)

`deck_engine/studio/cases/`, page `/cases/`: papers of a project (PO, SOW, BOQ, minutes, survey, plan) in, the review deck out,
on the user's computer, no model needed. DTRb is the first type (`kinds/dtrb.json`: DRAFT, neutral wording, no company or customer
names). Any team teaches its own type from one past deck and its papers; the deck file itself is refilled, so the look stays.
Conflicts become questions, old values without a new one become marked gaps, leftovers are searched for in the finished file.
What travels (`share.py`) is structure only and is leak-checked. After a change to the reader run `simulate` on new seeds and
`foreign --measure`; a set used for tuning is not a holdout any more.

## The front page (docs/WORK.md is the contract)

`studio/work/` and `static/work.*`, page `/`: one line and any papers in; deck, document, workbook, app, poster or film out. Chats live in projects
and share papers and memory; a loose chat can be moved into one. `brief.py` understands the line, `desk.py` makes and changes, `memory.py`
has two shelves (person, project) and refuses secrets. Slides come from `studio/pagewise.py` (plan, page by page, proof, arrange, vary) and
`visuals.py` (families of forms; a swap loses nothing and needs no model). Skills and connectors: docs/SKILLS-CONNECTORS.md.
The navigation of every page is `static/shell.js` (one line per page, no numbers); the editors' Chinese labels are `static/zh.js`.
The first key: `static/connect.js` over `studio/autoconnect.py` (docs/STUDIO.md, Connect). The slide editor is at `/deck/`. After a change run tests/test_work.py, tests/test_visuals.py and look at the pages of two examples.

## Memory (docs/MEMORY.md is the contract)

`deck_engine/memory/` is the one local store every agent reads and writes: typed memories, scopes (user, project, session),
versioned facts, retrieve by relevance + recency + importance within a token budget, extract with a rules fallback,
fold of formbank / taste / lessons / same-mode / media, consolidation, write-back after accept or edit. Page `/memory/`.
Project spaces call `deck_engine.memory.open(store)`. The engine calls no model; pass `ask` from the studio when one is there.
SQLite lives under the user data dir, never in git.

## Project spaces (docs/PROJECT-SPACE.md is the contract)

`deck_engine/project/`: one folder per project, ontology with provenance quotes, cited answers, two-page action map.
Studio chats stay in `same/projects/`. Memory is only `deck_engine.memory.open(store)`; do not build a second store here.
`python -m deck_engine project demo -o out/project-demo`.

## Editors (docs/EDITORS.md is the contract)

`studio/edit/` and `static/edit/`, page `/edit/`: open a finished .xlsx, .docx, .pptx or picture and change it by hand. A step is applied to the file
itself (never export a model of the page), the original stays, every step is a version. An AI change is steps too. After a change: tests/test_edit*.py,
then open the result in Office or LibreOffice and look.

## Knowledge (docs/KNOWLEDGE.md is the contract)

`studio/know/`, page `/knowledge/`: process books in, one shelf for every project (a project index of its own). Facts of type `how` prove only what names
them. "Only me" never leaves: `share.gate` reads the finished file. Scripts of a page are never run. After a change: tests/test_know.py (the book in it is invented).

## Same format (docs/SAME-FORMAT.md is the contract)

`studio/same.py`, used by the front page: a project holds the papers, a sample holds the format, one request says who it is
for. Any file can be the sample (`any_sample.py` rebuilds it as Office first); links and internet search bring content (`look_up.py`: only typed words leave). `deck_like.py` (slides), `sheet_like.py` (workbooks), `doc_studio/like.py` (Word), `crunch.py` (big tables to SQLite, SELECT only).
Every figure names its facts and is proved (`Proof`); what is not proved goes back once and is then left out and listed.
Nothing of the sample's content may stay: words, chart numbers, notes on charts, source lines on every page, photos, author.
Independent questions go out side by side (DECK_STUDIO_PARALLEL, 3). Samples and papers are never committed.
A change to a finished file goes through `same_hand.py`: tools on the file itself (words, line and sub line, row and sub row, card, lane, page), found by
the words on the page, measured, taken back when they break it; one question back when only the person knows. Never codes on a page.
User guide: `python docs/guide/build.py` (zh and en, invented data, pictures in docs/guide/pics).

## KB toolbox and the App Engine run

- `studio/kb_extract.py` explodes a knowledge base into page pictures, blank pictures, editable blank
  slides (slots named `S3 header`), masked text, deduped pictures, `manifest.jsonl` and `kb.sqlite`
  (docs/KB-BUNDLE.md). Runs where the files are, in time-boxed resumable runs (`--budget`).
- `studio/kb_pack.py` shares the KB with every user (docs/KB-DISTRIBUTION.md): de-identified pages only (no text,
  no file names, no photos), leak gate over every part, ed25519-signed versioned releases, delta by content hash,
  served as static files from the company server (`deploy/kb-server/`). The studio and DeckStudio.exe update at start
  and daily, import `kb-pack-*.zip` found on disk, and the exe swaps in a newer signed build.
- `studio/kb_deck.py` rebuilds a bound deck on KB templates (pick by slot fit, fill every slot, native
  blocks in the template's chart and table slots, `fill_native` for the editable slide).
- `app_studio/pipeline.py`: guess (`intent.py`) -> confirm -> rules-built app (`plan_app.py`) -> Excel,
  PPT, Word from the same figures (`exports.py`) -> verify, all on `studio/harness.py` (docs/HARNESS.md).

## Media Studio (`media_engine/`, docs/MEDIA-ENGINE.md)

Posters, pictures, clips and voice at `/media/`. A picture model draws the scene, never a word: type, QR and logo are
set by the browser and read back from the finished file. `plan.py` (brief to spec, fact guard), `prompts.py`, `plaza.py`
(task API, FREE key first, an uncertain order is never sent twice), `check.py` (every gate; a check that did not run is
`skipped`, never a pass), `render.py` (repair loop, PNG JPG PDF PPTX), `film.py` (ffmpeg), `work.py` (on `harness.Run`),
`tools.py` (the same jobs for Claw). Studio family: it may import `studio/`; the engine imports none of it.
`python -m media_engine poster brief.txt`. Film (`vid_engine/`, docs/VID-ENGINE.md, page `/video/`, reached from Media, never a tab of its
own): `plain.py` makes a film only from the person's lines, `voices.py` reads with the plaza (free first), `tools.py` is the one place
for ffmpeg, temp folders and web pages. `planner.py`, `floor.py` and `motion/` hold ready-made example stories: not for a colleague's brief.
A poster asked for on the front page is the same item (`studio/work/lanes.py`). `refer.py` copies the look of a finished poster, never its words.

## Workbook lane (`doc_studio/workbook/`, docs/WORKBOOK.md is the contract)

Files plus one request to a proven Excel workbook and an offline dashboard, at `/doc/workbook/`. `store.py` files or DMS rows to
SQLite, `onto.py` measured ontology, `plan.py` questions, rules' layout (always built, always holds) and the model's pages on
`harness.Run`, `resolve.py` runs the SQL and proves each formula (`calc.py`) against it, `book.py` xlsx, `dash.py` html,
`verify.py` LibreOffice recalculation. A formula that differs from its SQL stops the book. A model never sees rows or names of
people. After a change: `pytest tests/test_workbook.py -q` and `python -m doc_studio.workbook demo -o out/demo` (every example must give the
figures in `examples/expected.json`; `--approve` only after looking), then open a built workbook and its dashboard and look.

## App Studio (full-stack apps)

The model (Cursor Cloud Agents, CURSOR_API_KEY from ~/.deck-studio/.env, or without it the studio
model through `model.ask` with any key) writes one file, app.json;
the runtime is fixed and copied into every app: `app_studio/runtime/server.py` (stdlib HTTP, named
read-only queries, validated edits with an audit history and undo), SQLite app.db loaded from the
user's files, and `runtime/static/` (vanilla JS screens and SVG charts). Kinds: insights, crm,
tracker, research, handbook, quiz; insights, crm and tracker have a checked template in `app_studio/kinds/<kind>/`
(the moban: change it only by a reviewed commit, and it must keep scoring 100).
- Prompt pack: `pack.py` (RULES, kind guides, per-column notes) + `spec.reference()` (FIELDS).
- Ready-made apps: `app_studio/ready/` (docs/READY-APPS.md), one module per app through `_dsl.py`; every one scores 100 in both languages, with rows and
  empty. After a change: tests/test_ready_apps.py, then `python -m app_studio ready --thumbs`. Dates count from today.
- Build loop: `fullstack.py` (spec -> assemble -> govern -> repair rounds, best kept). No key:
  `floor.py`.
- Governance: `spec.validate` (unknown fields warn), `stack.figures` (typed figures must be cells
  or the request's numbers), `sqlcheck` (SQL runs, grains, reconcile incl. bridge ends tied to KPI
  cells, partitions on additive columns, rates weighted, stocks not added across periods nor
  averaged across categories, no AVG of an inline ratio, heatmap rows a category, data values
  inside options, currency only when named), API round trip, headless Chrome walk with
  screenshots in `<app>/_check/`. Info lines (columns people fill in) cost no points.
- Workflow fields the server enforces: `stamp` (a done date filled when a status is reached),
  `after` (date order), text keys that number themselves.
- Commands: `python -m app_studio build --kind crm -o out/app`, `... check spec.json --data folder`,
  `... prompt --kind insights --data folder`, `... serve out/app`, `... refs [--sync]`.
- Logbook (`app_studio/logbook.py`, docs/LOGBOOK.md, `python -m app_studio logbook learn|notes|fill|check`): adds rows to the
  user's OWN workbook (日报, 周报 tabs, trackers) and keeps everything in it; `studio/sheet_like.py` (tab Same) makes a NEW workbook
  in a sample's format. Look, allowed values, month tabs and contents tab are learned from the file; reruns add nothing; strays go
  to 待整理, never deleted; notes go to a model only when `intake.reach.check()` says yes.
- Harness rounds and what they changed: docs/APP-LEARNING-LOG.md. Tests: tests/test_app_studio.py
  (HTTP flow), tests/test_app_checks.py (one per governance rule), tests/test_app_server.py,
  tests/test_app_templates.py (every kind template scores 100, browser walk included), tests/test_app_probes.py
  (the probe corpus in tests/probes/: each round appends its planted errors to probes.json). CI job `render` runs them
  with the runner's Chrome; off CI a test that needs a browser is skipped with the reason, on CI it fails.

## Verify a change

1. `pytest tests -q` (fast, api, render, goldens).
2. Look at `out/<name>/contact.png`. Numbers are not enough; read the slides.
3. PPTX: export through PowerPoint and compare with the Chrome PNGs. DOCX: export through Word to
   PDF and compare page counts and layout with the engine PDF.

## Bugs: log it, then fix the cause (founder, 2026-12-27; Netie `DR-0005`)

- A bug outside your task is one line in `BUGS.md` with its cause, then you carry on.
- Three open lines with one cause, or a cause that came back: one ticket and one fix at the root, with a test that
  fails without the fix.
- Fix at once instead: a bug in your own change, one that blocks you, lost data, or a wrong figure a customer sees.
- Security holes, keys and customer data never go in the file. Tell the founder.
- Say "pre-existing" only after running the old code and seeing it fail there.

## Rule to check (pstack: architecture, then types, then lint that names the fix, then a test)

A rule with no check is a repeat waiting to happen. `python scripts/bug_log.py check` and
`python scripts/pstack_lint.py check` run in CI. Existing hits are in `scripts/pstack_baseline.json`
and `scripts/ruff-baseline.json` and can only shrink. Do not rewrite the front page in a lint PR.

| Rule | What enforces it |
|---|---|
| BUGS.md line form, and a `[fixed:]` guard that exists | `scripts/bug_log.py check` |
| New deck pack not in LOOKS and not returned by `pack_cycle()` | `pstack_lint.check_orphan_pack` |
| New built-in skill whose English questions (`questions(..., "en")` or `## Questions`) are Chinese | `pstack_lint.check_zh_only_skill` |
| `ok: True` constant next to a `fails` count | `pstack_lint.check_ok_on_failure` (d0c02a9 mcp.py) |
| `preview()` skips `craft_doms` (front page never runs craft) | `pstack_lint.check_preview_skips_craft` |
| Static JS does not parse | `tests/test_static_js.py::test_every_static_js_file_parses` (`node --check` on every `static/*.js`) |
| New ruff findings, or a stale baseline row | `scripts/ruff_gate.py` (baseline can only shrink; gone rows fail) |
| A failure is shown as a failure | same `ok-on-failure` check; `critic.review` sets `ok` from `fails == 0` |
| Front-page orphans (photos, lessons, library, variation) | `pstack_baseline.json` flags; they can only become reachable, never more off |
| Matching non-wiki search hit must be kept | `tests/test_look_up_search.py` (live Wikipedia-only feed is still open) |
