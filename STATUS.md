# Status (2026-12-03, 0.10.0)

Working end to end on this laptop: decks (HTML, PNG, native PPTX, PDF), documents (HTML, PDF,
DOCX), CLI, HTTP API, tests. DMS Create drives it over HTTP behind `DMS_CREATE_DECK_ENGINE`
(branch claude/create-deck-engine in C:\netie-src\dms-deck, not merged).

## App Studio full-stack apps (on main since 0.10.0)

- Templates insights and crm score 100 with 0 warnings, browser walk included. Harness rounds 1
  and 2 (six fictional datasets, agents as the caller model) and their findings are in
  docs/APP-LEARNING-LOG.md; round 2's 13 probes all behave (9 errors caught, 4 old false alarms quiet).
- Tests: tests/test_app_studio.py (16, HTTP flow), tests/test_app_checks.py (21, one per rule),
  tests/test_app_server.py (7: stamps, date order, key numbering, busy port).
- Not done: a tracker template (the tracker follows the CRM template); a live run on the Cursor API
  (needs CURSOR_API_KEY in ~/.deck-studio/.env).

## Verified

- 0.3.0 data binding: `dms-warehouse-ops` renders with 0 fails from a live local DMS (port 8091,
  Warehouse Ops Space): 8 datasets, every table read in full, Space grant enforced by DMS
  (Finance sees 4 tables, Warehouse Ops 3). Tests use a fake DMS (paging, 403, unreachable, limits).

- 43 tests pass: schema, storyline evidence, API lock-down, every example renders with 0 fails,
  PPTX has native charts and tables and every picture is listed, DOCX styles read back from Word,
  GB/T 9704 margins and numbering, TOC page numbers match the PDF, goldens.
- hw-business-review (10 slides, Chinese, dense) renders with 0 fails in all 7 deck packs.
- PPTX opened and exported by PowerPoint: matches the Chrome render (text, charts, tables native).
- DOCX opened and exported by Word: same page counts as the engine PDF (gov 3, report 7, memo 2);
  Word embeds FangSong_GB2312 and KaiTi_GB2312 as GB/T 9704 expects.

## Evidence and batch fetching (engine 0.9.0, Deck Studio 0.7.0)

- Passages with ids, local BM25 search (English and Chinese), a table of contents for files that
  do not fit the prompt, four tools Claude calls in batches (search_files, read_passages,
  list_quotes, query_table), a citation check (misquote fails; uncited quotes, figures and close
  sentences go back), sources in speaker notes and an evidence panel in the studio.
- Rebuilt with Claude: proposal 12 slides, 0 fails, every slide cites a passage, 90% grounded
  (85.4: two thin pages, before thin pages could go back a second time); probation defence 10
  slides, 0 fails, 0 warns, Claude queried the 430 hours over all 49 rows itself.
- Scale test (fictional): a 270,000-character review with five buried facts and a 3,000-row
  job log. Run 1: all five found, 34 tool calls. Run 2 (repair rounds get what was fetched): 22
  calls, but it missed the customer quote and wrote that none existed. Run 3 (list_quotes): 14
  calls, all five on the slides and cited, the quote word for word.
- Found on the way: closing-page figures overlapped with a layout score of 99.5 (now sized to
  fit, and any text line wider than its box fails); passages cut from a long paragraph lost the
  space after each full stop.
- Not done: no embedding model (Anthropic has none; a hosted one would send the files out); a
  sentence that claims something is absent is not checked; the ops review sample is still not run.

## Field test against Gemini Notebook (engine 0.8.1)

- Three fictional sample sets in `examples/inputs/` (English business proposal, Chinese
  probation defence, Chinese monthly ops review). The first two ran through the studio with
  Claude writing (key set by Jian Hong in the studio's own .env) and the proposal also through
  Gemini Notebook's Slide deck.
- Proposal: Gemini gave 10 image-only slides with 7 wrong or invented figures (claim volumes,
  handling-time labels, a capacity line, a savings curve) and no source lines. The studio gave
  12 slides, 0 untraced figures, native charts and tables, a source line per page, and asked
  about the brief/data conflict (6.8 against 6.6 min). Studio score 88.2 first build, 97.1 after
  the reader and thin-page fixes; layout 100 with 0 warns after the layout fixes; the PowerPoint
  export matches the Chrome render.
- Probation (Chinese): 12 slides, 4 questions asked, 0 fails, 0 untraced; 94.3 in the studio,
  99.0 after the label and table fixes.
- Not done: the ops review set through either tool; Gemini on the Chinese sets. The before/after
  (dumbbell) chart is in (#26) and the payback chart from rows (#63), where Gemini drew an invented
  savings curve; both PPTX are checked by XML readback only, not yet opened in PowerPoint.

## Deck Studio 0.6.0 (engine 0.8.0)

- Probation defence from the real Probation folder with no model: 13 slides, 0 fails, 0 untraced,
  0 leaks; layout 98.2, content 92.5. The old three-slide empty deck now scores under 50 and fails.
- hw-business-review goldens re-approved after looking at slide 4 (row heights from the merged
  layout code); content and text unchanged.
- Fixed after the merges: number columns read as dates (4402.75), brand logos not found on Windows,
  "example" files classed as exams.
- Not verified: a deck written by Claude (no key found on this laptop); the huawei-review PPTX
  opened in PowerPoint; the Doc and App tabs in a browser (merged in 0.8.0 from
  claude/doc-app-engines-a5080d with their own tests; round 3 of the dense hw pages,
  claude/hw-dense-r3, is not merged).

## Deck Studio (0.4.0)

- `python -m deck_engine serve`, then http://127.0.0.1:8790/studio. Driven end to end in Chromium:
  load, edit, invalid JSON held back, evidence warn, undo, drag reorder, add pattern, export PPTX,
  generate from data, model-spec paste error, reload restores, no sideways scroll at 390 px.
- Not verified: Edge or Chrome on the Windows laptop, and Chinese download file names there (this
  box has no locale; with LANG=C.UTF-8 the name comes through).
- Brand: blue and imported green brands render with 0 fails on the packed pages; the branded PPTX
  carries the logo as a picture and the brand palette and fonts in its theme (read back in tests).
  Not verified: opening the branded PPTX in PowerPoint and checking the theme colour picker there.
- Packed pages: 0 fails in huawei-red, consult, dark-ops, cn-dashboard, research, cinematic-blue;
  editorial fails one page (13.2 px text). hw-business-review slide 4 golden re-approved
  in 0.8.0 after looking at it.
- Not built: visual drag-to-place editing (the inspector edits fields and block JSON), multi-user
  editing, a model call from the UI (law 3: DMS or the caller does that through OpenVault).

## Packed pages (0.3.0)

- Exemplars, `panels` layout, lead callout and the `thin` rule are in; 47 tests (44 pass on the
  Linux cloud box, the 3 golden tests need the Windows fonts and were not re-run on the laptop).
- The 17 existing example slides render pixel-identical before and after the change (same box).
- Exemplar deck at density packed: 0 fails, 0 warns, 696 to 1000 units and 18.5% to 22.2% ink per
  page (reference pages: 19% to 28%). Page 5, the text-only organisation page, is the one under 19%.

## Deck Studio (0.4.0)

- Runs on this laptop at 127.0.0.1:8795 (`studio.cmd`). 14 studio tests: parsing, the figure
  guard, binding, the repair loop with a stand-in model, the HTTP flow down to a PPTX file.
- The no-key path was walked in the browser: upload, brief, style previews, deck, downloads.
- Not yet run against the live Claude API on this laptop: no ANTHROPIC_API_KEY was set in the
  shell that ran the tests. The SDK call matches the documented API (anthropic 2.14.0).

## Deck Studio 0.2.0 (0.5.0)

- The new flow was walked in headless Chrome on a fictional three-month payslip workbook with no
  key: composer, questions, Data tab with cell addresses and masked personal values, build, deck,
  look picker, model picker. Deck: 3 slides, score 98, 0 fails.
- All six format previews render with 0 fails; each format has its own slide layouts.
- The understand and write calls are tested against a stand-in model and the SDK request shape
  against a local stub (structured output, roles, Haiku without fallbacks). Not yet run against
  the live Claude API: no ANTHROPIC_API_KEY was set in the shell that ran the tests.
- PPTX reference pictures need PowerPoint (Windows); without it a PPTX reference gives structure
  only and the note says to upload it as PDF.

## Deck Studio 0.3.0 (0.6.0)

- Files of every kind (Word, PDF, PowerPoint, HTML, text, pictures) are read and listed; scanned
  pages and pictures go to Claude as images. The review panel, the defence format, the cover photo
  picker and the learned house style are tested with fictional data, rules and a stand-in model
  (tests/test_studio_files.py, no network, no real key).
- The defence format preview renders with score 100, 0 warnings; the pack cover photo renders
  with 0 fails.
- Walked in the browser pane with no key on fictional files (a weekly plans CSV, mentor notes, a
  whiteboard picture): all files listed, the parachute cover selected by default, six CC0 or
  public-domain photos found online, the deck built (3 slides, score 100, 0 fails), the panel
  drawer (rules review: not yet, with fixes), the model panel with three roles and the house style.
  The walk found and fixed: Wikimedia thumbnails now come from thumb.wikimedia.org, prose `.txt`
  files read as tables, an empty findings page, "null" printed in empty slots.
- Not yet run against the live Claude API on this laptop: the studio found no key in the
  environment, `%USERPROFILE%\.deck-studio\.env` or the saved Windows variables. Once the user
  saves it in one of those, a restart of the studio picks it up.

## Not done yet

- Studio: per-slide layout variants side by side, bring-your-own-data into a template (column
  mapping), per-slide history, chart override per exhibit (docs/RESEARCH-STUDIO.md, items 9 to 13).

- Packed pages, gaps against the reference pages, closed: `combo` stacks its bars (#57), a short `process`
  fills its panel with step cards (#95), `diagram: tree` draws an org or role chart (#109), slide `links`
  draw an arrow between two panels (#99), titles can be centred (`style.title_align`, #42). Every pack
  still defaults to left titles (4 of 5 reference pages centre them); a pack default is the owner's call.
- DMS exposes raw warehouse rows to the engine (preview route, 500 per page); grouping and sums
  happen in the engine. A governed DMS query route (verified queries, Connect v2) would let DMS do
  the aggregation and the audit; Connect v2 needs Postgres and a bearer, not wired.
- Table cells that clip their text fail `overflow` and columns get room first (#77); before that a
  narrow side-column table could clip cell text with 0 fails (seen while building dms-warehouse-ops).
- DMS Create's spec guard does not look at `data`; the engine's `bind_data` gate covers it today.

- Native Word charts (DOCX charts are pictures, listed in docx_notes).
- Chart target lines: a series in the native PPTX chart on line and area charts (#117); a native line
  shape over bar charts, which stays put if the data is edited in PowerPoint.
- Process chevrons are native PowerPoint shapes (#112); other diagram geometry (cycle, pyramid,
  funnel, hub) is still a listed picture.
- FZXiaoBiaoSong is not installed here; gov titles fall back to STZhongsong (reported).
- One shipped photo (huawei-red cover). Other packs use procedural art; the studio finds free photos
  online per deck (Wikimedia Commons CC0 or public domain, Pexels with a key).
- Live model run not done: it needs the user's ov_ key and Claude in OpenVault (see the DMS
  runbook docs/CREATE_DECK_ENGINE.md). Offline replay through real DMS code passes.
- Scatter labels are placed right of the point (left near the edge); no collision avoidance.
- Native PPTX scatter: quadrant lines and names are shapes over the chart, not chart parts.

## Examples

retail-board (consult, EN), hw-business-review (huawei-red, ZH), portfolio-matrix (consult, EN:
scatter, bubble, heat table), evidence-sales-zh (compose input), doc-gov-notice (gov-official),
doc-annual-report (report-blue), doc-memo (memo), dms-warehouse-ops (dark-ops, EN, bound live to
DMS; needs --dms), before-after (consult, EN: dumbbell charts).
