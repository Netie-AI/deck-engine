# Learning log

What each round learned from reference decks, what changed in the engine, and what is still open.
Reference material stays private: studies live outside the repo; only patterns, measurements and
fictional examples come in (law 2). Newest round first.

## Same-mode REVIEW_145h (Dec 2026): do not overwrite a correct model answer

Live retest of 3f22187 still lost content because post-processing replaced a proved
model answer with a worse guess.

What failed:
- `_num_near` looked up a number next to each category word, so "7,800 in January,
  8,100 in February" plotted as 8100, 8900, 8900, and "24 July 2026" became 24.0.
- A later fidelity round kept a header-only table because the picture looked closer
  to the sample than the filled one.
- A table row `{a, b, c: "Q3 2026", d}` was treated as `c` cells and split into
  characters.
- KPI cards with "Year" or "Half" stayed. The cover KPI was dropped even when the
  sample had one and 212 stood in the facts. Empty page titles stayed empty.

What changed:
- Chart fill: keep the model's series when every value is in the cited facts; else
  fill from a pipe or tab table matched by row name, keeping all series; else drop.
- `_prefer_proved` and `repair_loop` keep the better proved table or chart, then
  the visual score.
- `rows_of` maps column keys in order. A string is one cell. Fragment rows are
  flagged.
- KPI cards without a figure from the facts are dropped. An empty cover KPI is
  filled from the facts. An empty title is filled from the plan.

Open: the model still has to cite `src` and put real series on a chart. Stub tests
cover the cases above with fictional bakery, ferry, coop and orchard notes.

## Same-mode REVIEW_145g (Dec 2026): flag, do not rewrite

Live retest of 1b8889e kept 4 pages, charts and KPI slots, and filled Word tables, then
failed on silent number edits and chart dump.

What failed:
- `_fix_table_totals` rewrote a stated total to the row sum (73,500 -> 59,000, and
  unrelated 300 -> 6010). A disagreeing total must stay and be flagged.
- Chart fill dumped leftover fact numbers under the sample's category labels (91, 84, 3
  under April/May/June; 22, 22 for three cats).
- KPI detection treated any large or short slot that mentioned a figure as a value slot,
  so a label lost its words.
- A header-only sample table stayed empty while a second table was added.
- Chrome replaced every year on the header line, including Founded 1998. Section numbers
  incremented unnumbered front matter, so the body started at 2.
- A short data row left the sample's leftover cell ("0" instead of cost-neutral).
- Document packs without `type` raised KeyError. `derive` emitted `*` products the
  request did not ask for.

What changed:
- Totals are not rewritten. `report.totals_off` lists a stated total that is not a cell,
  a difference, or the row sum.
- A chart is filled only when each category label has one proved value; otherwise it is
  dropped and `ok` is false. Visible bars are checked after the PPTX is built.
- A KPI slot is one that held the big figure (large type, few leftover letters). A label
  slot keeps its words and is not filled from src.
- An added table is folded into an empty sample table. Header-only, with or without a
  keep flag, fails `ok`.
- Chrome years swap only when they appear in the sample title. Section numbers start at
  the first sample heading that already carried a number.
- Every open table cell is written, so a short row clears leftover sample text.
- Document packs get default `type` and colour tokens. `*` in `derive` is skipped unless
  the subject asks for a derived figure.

Open: the model still has to cite `src` and put one value per chart label. Stub tests
cover the cases above.

## Same-mode REVIEW_145f (Dec 2026): planner, rows, fact-fill

Live same-mode (fictional inputs) lost pages, charts, KPI values and table rows. Causes were
structural, not missing word lists.

What failed:
- The planner treated a kind-guide 1..N list as sample pages and dropped out-of-range likes silently.
  Chart and actions pages of a 4-page sample never got a slot. The same sample page was reused.
- Table builders required `{c: [...]}` objects. A list of lists wrote a header only (decks) or
  nothing (Word).
- Chart series that failed proof were dropped, leaving an empty panel. KPI slots were not tagged,
  so a placeholder or a period token was printed as the value.
- Collect trusted a model-written table total that was not the sum of the rows.
- `report.ok` stayed true when a chart/table page was missing or a page was empty apart from its title.
- Document chrome replacement was case-sensitive; section numbers counted the unnumbered front matter.
- Private-style colour checks walked the whole profile (notes like "red" rejected it). Font strings
  overwrote pack body lists. Packs without `fonts` raised. Creativity sat after the guide, so the
  prompt cap dropped it. Same-mode reports had no `report_flags`.

What changed:
- Planner: like is 1..N of the sample only; kind-guide page inventories are stripped; out-of-range
  likes are reported; chart/table roles with matching facts are added; a second use of a page spends
  the extra budget.
- `rows_of` is the one row shape for decks and documents. A header-only table is dropped and fails ok.
- The engine fills chart series and KPI figures from cited fact ids. Explicit drop stays drop. A
  chart or KPI with no proved data is removed.
- Table totals are the sum of source rows.
- `report.ok` is false on missing roles, empty pages, header-only tables, or out-of-range likes.
- Chrome names and years swap case-insensitively. Body section numbers start at 1.
- Colours are validated only in `engine_mapping.pack_overrides.colors` as `#RRGGBB`. Font overrides
  map onto pack keys. Creativity is inserted before the guide. Same-mode reports get `report_flags`.
  The sample look still wins.

Open: live model still has to cite `src`. The stub-model test covers charts, KPI values, table rows
and page count without a live model.

## Round 3 (Dec 2026): dense report pages, human wording, morph

Inputs studied (privately, notes kept outside the repo):
- 9 new screenshots (about 30 slides of consulting-report and work-report pages, plus our own output)
- 10 earlier screenshots, re-read slide by slide (22 large slides)
- 2 uploaded PPTX decks (28 slides): exported through PowerPoint, shapes and XML read
- web research: open-source slide agents and skills, de-AI writing guides (English and Chinese),
  chart-choice references, PowerPoint morph, dense-page craft

What we found (the short version):
- Our pages were plain in four ways: no graphic carried the argument, boxes were 25-30% empty
  inside, the same figure appeared 3-4 times, and red was spread over 8-10 elements.
- Reference pages carry one main graphic (35-75% of the body) plus mini graphics in every cell;
  15-40 figures on evidence pages; each figure once, inside its graphic.
- Report wording: titles state the result with its number; heads are 2-6 character nouns;
  results are from-X-to-Y, gaps carry cause, owner and date; asks carry who, what, by when and
  what happens if not. Questions as headings, slogans and padded verbs read as generated text.
- Both uploaded decks use morph on every slide, with a fade fallback.

What changed:
- New diagrams (`frames.py`): `delta` (before/after circles, growth arrow, rate, note, optional
  mini columns), `stairs` (maturity staircase on depth and breadth axes), `hub` (scenarios round
  one subject, items beside their own sector).
- `arch`: numbered chips turn solid accent with the number inside, the rest go light; the side
  rail is filled, lines up with the bands and takes a note per item.
- Numbered bullets in a wide, low box run across as a timeline (`flow`).
- Governance: the largest empty rectangle is measured and located (warn at 10% of the body,
  fail at 30%); large frames no longer count as content; diagrams count their parts as zones;
  new warnings `ai_tell`, `question_head`, `repeat`.
- PPTX: `style.transition` morph or fade (morph written the way PowerPoint writes it); blocks
  with the same `morph` id on two slides pair up; titles pair automatically.
- Skill pack and director: relationship-first graphic table (with swaps and traps), report
  skeletons, a section on writing like the person who did the work.
- Studio fallback: text-only pages and figure-less findings become numbered rows instead of a
  few lines in a page-size panel.

Harness round 3 (an agent wrote a cold-chain review from the skill pack alone, fictional data):
checks 96.7, render 98.7 then 95.2 with one blank-area fail. Fixed from its notes: the
section-watermark guide no longer suggests question chapters, `transition` is in the spec line,
hw-report is listed with the packed packs, delta mini columns show in shorter cells.

Open (next rounds):
- From the harness: stairs mark labels can touch the first step's text; `weight` has no
  visible effect; no guidance for the space under a short table; KPI strip figures too small
  on 5-wide strips; cover meta labels low-contrast on a pale wash; a P0/P1 priority format.
- Tile grid with drill-down brackets from a ranked chart (the strongest reference page).
- Three-tone bar coding (key, drilled, context) as a chart option.
- Panel heights from content: a short block in a tall column still leaves blank space.
- Scatter with stage bands and thresholds.
- Run the harness again with the real model through the studio once a key is set.

## Studio scale round 1 (Dec 2026, laptop)

PROVIDER: claude-cli. The studio ran unchanged against a local OpenVault stand-in on 127.0.0.1
(a scratch script, not in the repo, never shipped) that answers each role through `claude -p` on
the plan login; Sonnet wrote, Opus read the files. Eleven briefs, all fictional data, eight decks
and three docs, through the real studio HTTP flow (upload, understand, storyline, build, repair).

| Case | Format, pack | Score | Fails | Read on the page |
|------|--------------|-------|-------|------------------|
| cold-chain review (en) | review, consult | 93.5 | 0 | scatter under a table drawn as an 82px strip |
| campus network review (zh) | review, hw-report | 99.8 | 0 | figures all trace to rows |
| platform progress (zh) | progress, hw-report | 85.1 | 0 | squeezed chart; net closed 3 shown as +3% |
| probation defense (zh) | defense, huawei-review | 90.6 | 0 | agenda title wraps mid-word; plan page a third blank |
| SaaS pitch (en) | pitch, cinematic-blue | 75.3 | 8 | false untraced (310k from a `_k_usd` column); spotlight half blank |
| forecast proposal (en) | proposal, research | 95.2 | 0 | numbers checked against rows: right |
| library service note (en) | minimal, editorial | 67.5 | 0 | layout 100, content 50: the content score penalises the minimal format |
| bike-share report (zh) | report, cn-dashboard | 95.7 | 5 | one stacked page overflows after all repair rounds |
| weekly report (zh doc) | weekly, memo | 94 | 0 | CJK font fallback warning only |
| minutes (en doc) | minutes, memo | 100 | 0 | |
| learning summary (zh doc) | learning, report-blue | 100 | 0 | seven pages, most a third full |

Every figure checked against its rows was right. The failures were layout and two guard gaps.

Fixed (tests in `tests/test_chart_axes.py`, `tests/test_doc_pages.py`, `tests/test_studio.py`):
- A line in a narrow band far above zero (93 to 96) starts its axis just under the band; a
  scatter axis does the same. `zero true` keeps zero; wide bands and area charts keep zero.
- Scatter point labels try right, left, above, below and keep clear of other dots and labels;
  the PPTX data label takes the same side.
- A chart's floor counts its own axis titles, legend and labels (`charts.plot_overhead`), so the
  plot inside keeps 115px; a plot still drawn under 110px is `squeezed_chart` (warn, fail under
  90px), measured in Chrome, so the studio sends it back for repair.
- `spotlight` with no picture block uses the slide image, and with nothing to show stacks the
  blocks instead of leaving half the slide empty.
- Figure guard: a scale in a column name (`_k`, `thousand`, `m`, `bn`, and the Chinese ten-thousand and hundred-million suffixes) lets 310k or
  309,000 trace to a cell of 310 in `burn_k_usd`; a plain column still refuses 371k.
- Skill pack: table `format delta` adds % unless `unit` is set (counts take unit '').
- Docs: report-blue starts each chapter on a new page; when most chapters end on a page under
  half full, the chapters now follow on (PDF and DOCX), and the report says so. A spec can set
  `style.chapter_break`. New warning `thin_page`: a page under 35% full in the middle of the text.
  The learning summary went from seven pages to four; the annual-report example from seven to five.

Re-rendered after the fixes: pitch 75.3 to 98.0, platform 85.1 to 99.2. Cold-chain slide 6 now
fails on table overflow instead of drawing a strip: honest, and the studio's repair rounds
restructure it.

Open (next rounds):
- A figure whose scale sits in the column name shows without its unit in text (371 where the column counts ten-thousands).
- The minimal format scores 67.5 on content with a clean layout; the content target should
  follow the format.
- CJK agenda titles wrap mid-word; plan pages leave the lower half blank (warn only).
- The bike-share stacked page (bar, table, steps) still overflows after repair; the repair line
  should name which block to drop.
- The same cover photo on every hw-report and huawei-review deck.

## Studio scale round 2 (Dec 2026, laptop)

PROVIDER: claude-cli, through the same local stand-in as round 1 (Sonnet writes, Opus reads the
files). The round 1 open items were fixed first (units, minimal score, CJK line breaks, overflow
plan, cover photo). Then sixteen briefs went through the studio: the eleven from round 1 plus five
new (huawei-red, dark-ops, a Chinese minimal keynote, a probation report and an English weekly).
All data is fictional. The studio process was started before the last word-break change, so the
covers below use the first version of that rule.

| Case | Format, pack | Round 1 | Round 2 | Fails | Read on the page |
|------|--------------|---------|---------|-------|------------------|
| cold-chain review (en) | review, consult | 93.5 | 99.2 | 0 | table and chart side by side; no strip |
| campus network review (zh) | review, hw-report | 99.8 | 100 | 0 | drawn cover art, not the photo |
| platform progress (zh) | progress, hw-report | 85.1 | 89.5 | 0 | content 87.5 was cards counted as empty (now 100) |
| probation defense (zh) | defense, huawei-review | 90.6 | 96.5 | 0 | keeps the pack photo (defense only) |
| SaaS pitch (en) | pitch, cinematic-blue | 75.3 | 83.8 | 0 | layout 100; content 75 against a review's target (now 100) |
| forecast proposal (en) | proposal, research | 95.2 | 97.5 | 0 | raw cell value Savings_inventory shown as a label |
| library service note (en) | minimal, editorial | 67.5 | 100 | 0 | one number or sentence a slide, now scored as such |
| bike-share report (zh) | report, cn-dashboard | 95.7 | 99.8 | 0 | 116px overflow closed by the overflow plan |
| retail review (zh, new) | review, huawei-red | - | 98.6 | 0 | units right first time; one estimate declared as a transform |
| ops progress (en, new) | progress, dark-ops | - | 89.7 | 0 | content 84.4 was cards counted as empty (now 96.9) |
| keynote (zh, new) | minimal, editorial | - | 100 | 0 | |
| weekly report (zh doc) | weekly, memo | 94 | 94 | 0 | false font warning (now 100) |
| minutes (en doc) | minutes, memo | 100 | 100 | 0 | |
| learning summary (zh doc) | learning, report-blue | 100 | 100 | 0 | still seven pages (now four) |
| probation report (zh doc, new) | probation, memo | - | 94 | 0 | false font warning (now 100); names left as placeholders |
| weekly report (en doc, new) | weekly, memo | - | 100 | 0 | lone dot above the title (fixed) |

What the round 1 fixes did, read from the repair requests and the pages:
- Overflow plan: the bike-share stacked page was 116px over on the first build; the repair line
  said word trims would not close it and listed the blocks. The model moved a block and the
  repaired deck had no fails.
- Units: no unit findings in the final decks. The retail deck wrote its sales figures with the
  ten-thousand-yuan unit, from columns named in that unit, on the first build.
- Figure guard: the retail model wrote 596.4 (ten-thousand yuan: the south-west store average
  times four stores) with no source. The guard failed it. The repair declared it as a `derive`
  (`mul:` of the store-average column by 4) and labelled it an estimate on the slide (law 8).
- Minimal format: the library note went from 67.5 to 100 and the Chinese keynote scored 100.
- Photo default: only the defense deck uses the pack photo; reviews get the drawn cover.

Fixed after round 2 (tests in `tests/test_studio_understand.py`, `tests/test_doc_pages.py`,
`tests/test_cjk_lines.py`):
- Content score: `cards` blocks count their figures, mini chart points, bodies and sub-points
  (they counted as empty). Rescored: ops progress 84.4 to 96.9, platform progress 87.5 to 100.
- Content score: the pitch format sets its own target (one big number with its facts, or one
  chart, fills a slide), and a statement's side facts count as figures. The pitch scores 100.
- Docs: the short-chapter rule counts the last chapter too (its end is the last page). The
  learning summary measured 24%, 55%, 76%, 14% and 17%; two of the first four were short, so
  the breaks stayed. With the last chapter it is three of five, and the doc is four pages.
- Docs: a font stack with a Latin face first and the East Asian face next is not a fallback when
  Chinese text is drawn in the East Asian face. Chinese memo docs now score 100. A face outside
  the stack still warns.
- Docs: a memo with no org or date no longer prints a lone dot above the title.
- Chinese headings: a single character that opens a clause stays with the next word (the month
  character after a comma was split from the word after it), and adjective prefixes (new, old,
  total and the like) never end a line.

Read in Office (PowerPoint and Word through COM on the laptop):
- The retail and ops decks exported slide by slide match the Chrome renders: native bars, tables,
  KPI cards, the Chinese title breaks. Mean pixel difference per slide 1.3 to 7.8 (of 255).
- Line charts lost their values in PowerPoint in every pack but hw-report: the end value and the
  highlighted value Chrome draws were missing, and every point had a marker. The PPTX writer
  only did this for hw-report's report look. Fixed: every pack writes the end and highlight labels
  and no other markers (`tests/test_pptx_fidelity.py`); the chart SVG is unchanged.
- Word opens the learning summary at four pages and the probation report at two, the same as
  the engine PDF.

App Studio sample (same retail data): the rules-only floor (PROVIDER: none) scores 100 but its
overview charts rows per month, which says nothing. Written by the model through `claude -p`
(PROVIDER: claude-cli, one call, about 90 s) it scores 100 with conclusions first, KPI tiles with
month-on-month change, three trends, a region bubble chart, an action timeline, and five data gaps
named (no targets, no store detail). The negative bar label in its region chart printed over the
category name (fixed: the value now sits right of the names, `tests/test_app_charts.py`).

What the stand-in got wrong in rounds 1 and 2 (found on 2026-12-08 by a second session; the counts
were re-checked against the call log):
- Context: every call also carried the laptop's own global instruction file and account line,
  because `claude -p` loads the user's settings. The first short call cost 2,221 input tokens; the
  same call through a stand-in that loads no settings cost 1,138. None of that text is in the saved
  replies. The model that wrote the decks saw those rules. What that did to the scores was not
  measured.
- Saved pairs: 95 calls were logged and 74 request and reply pairs are on disk. The file counter
  restarted and 21 files were overwritten, so round 2 cannot be replayed in full.
- Tokens: the logged input count left out cache reads. 808,146 input tokens were logged and
  2,391,120 were read from cache on top, so the figure counted the way OpenVault counts (input,
  cache write and cache read) is 3,199,266.

None of this touches the fixes above: they are code with tests that run with no model. It does
mean the scores in the two tables are a reading from one setup, not a benchmark. The next round
should use a stand-in that loads no settings, names its pairs by request and can replay them.

Open (next rounds):
- Labels from raw cell values (`Savings_inventory`) show as written; the skill pack could ask the
  model to label rows in plain words while the cells stay as data.
- Editorial big numbers set their unit (%, k) very small next to the figure.
- The exported deck.html has no word-break marks (Chrome adds them at render time); it is a
  static file with no script.
- In the narrow editorial cover the segmenter splits the word for work order across two lines
  (its own word split, not the rule).
- Plan and risk pages with three or four table rows still leave a band empty under the table
  (warns: empty_area, sparse).
- The rules-only app floor charts row counts when a table has no obvious measure; it should pick
  the first additive column.

## How to feed the engine more examples

1. Drop reference decks or screenshots in `refs/` (git-ignored) or the Drive folder.
2. `python -m deck_engine learn <file|folder> --name X` measures them into `learned/X/`
   (private); `python -m deck_engine.composition x.pptx` reads layers from the XML.
3. A study pass writes, per slide: zones, components, the relationship each shows, treatment,
   text forms and counts. Patterns that repeat become a diagram kind, a block option, a pack
   value or a critic rule, and one fictional exemplar in `house.json`.
4. Every change is judged by rendering, exporting through PowerPoint and reading the slides.

## Shim three ways, 14 Dec 2026 (Opus, Sonnet, Haiku, same briefs, fictional 人力资源管控 data)

Brief: examples/inputs/hc-demo-zh (90 settlement rows, 30 quota rows, fictional). Each model got the exact
studio prompt pack (app: `app_studio prompt --kind insights`; deck: `skills.prompt("deck")` + brief), wrote a
first answer with no checking, then repaired from the check output (at most 2 rounds).

| Model | App first | App final | Deck first | Deck final |
|---|---|---|---|---|
| Opus | 40 (3 fails) | 100 after 1 round | 95.2 (0 fails) | 100 after 1 round |
| Sonnet | 76 (1 fail) | 96 after 1 round | 91.0 (0 fails) | 93.7 after 2 rounds |
| Haiku | 80 (1 fail) | 100 after 1 round | spec error (chart "bar") | 93.7 after 2 rounds |

What the checks caught: all three typed a constant (100%) in app text (figure guard); Sonnet double counted a
partition; Haiku used a chart kind that does not exist; deck warnings were thin pages, icons, a title figure not
shown on its slide.

Changes from this round: app pack rule on typed constants; lessons store (`studio/lessons.py`, first-answer
fails lead the next prompt); `invented_text` rule (a layout may not show words the spec never gave it; fail on
zh decks, warn on en); formatted xlsx export in the app runtime; table columns as strings are a spec error.
Demos kept: examples/hc-review-zh.json and examples/apps/hc-insights-zh.json (Opus finals, fictional data).

Not solved: decks still use the engine's own layouts, not the owner's reference templates. That needs the
Huawei-KB extraction (docs/KB-MSI-RUN.md) so `kb.find_templates` has real templates to fill.

## KB exploded and used, 15 Dec 2026

What was built: `kb_extract.py` (every page: page picture, blank picture, editable blank slide with named
slots, masked text, deduped pictures; manifest.jsonl and kb.sqlite), `kb_deck.py` (a bound deck rebuilt on
KB templates), App Engine `intent.py` + `plan_app.py` + `exports.py` + `pipeline.py`, and `harness.py`.
Numbers in docs/KB-BUNDLE.md and docs/HARNESS.md.

What the first deck on real templates taught (hc-review-zh, rules writer, no model):
- The 49 hand-cut infographic templates (podiums, VS, hubs) are art, not data pages: filled with review
  content they read as noise. The library's work-report pages (function labels Table, Chart, Cards) fit.
- Picking by slot fit alone chose pages with 90 slots for 12 items; spare slots now cost, and pages that
  are mostly short labels (diagrams) cost more.
- Chart and table slots the content does not use showed the neutral placeholder chart: now covered with
  the slot's own ground colour.
- Text sized to fit its box instead of the template's size: governance fails fell from 162 to 17-24.
- Cover, agenda and closing come from the library's function labels; an agenda page with fewer slots
  than items is refused (the engine's agenda is used).
- Still weak: the rules writer repeats short fragments in spare slots; a model pass (one JSON call per
  slide, numbers checked) is the next step on the Ascend plaza. The editable native slides keep the
  template's neutral chart data until chart rows are passed in.

## 2026-12-15: shared KB pack (kb_pack), first real build on the MSI KB

Built from the MSI KB (library + uploads sets), one time-boxed run under 140 s, signed:
- 2,788 pages seen, 1,531 shared (1,025 with an editable blank slide), 102 scrubbed decks, 2,693 objects,
  281 MB full zip. Client update from a local server: 3.7 s; second check: no change; fill_native on a
  shared page works.
- Dropped: 1,076 pages with photos or screenshots, 49 with no blank picture, 2 with words inside pictures,
  130 by the leak gate (staff ids such as `h0061xxxx`, customer and project names from file names, 机密, 报价).
- Independent audit of the shipped zip (every deck part, embedded workbooks, every spec string): 0 hits.

What the first builds taught:
- Alt text on layout pictures carried WeLink paths with a staff id (`C:\Users\<id>\AppData\...`): alt
  text, titles and shape names are now stripped in every part, not only slides.
- File-name words as deny terms were mostly generic ("the", "board", "level", "blue"): substring matching
  dropped 1,151 pages in one round. Latin terms now match whole words, generic words are skipped, and
  `--allow` / `--deny` lists tune it; `gate_hits` in the owner-only report shows what cost pages.
- Theme and layout names ("Huawei ...") and notes-master prompts held back whole decks: now made generic.
- Bare 8-digit numbers are dates and chart values far more often than phones: PII patterns need a letter
  prefix (staff id), separators or a country code (phones).
- Scrubbed decks are byte-stable (fixed dates and zip times), so an unchanged KB gives an empty delta.
