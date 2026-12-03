# Learning log

What each round learned from reference decks, what changed in the engine, and what is still open.
Reference material stays private: studies live outside the repo; only patterns, measurements and
fictional examples come in (law 2). Newest round first.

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
| bike-share report (zh) | report, hw-report | 95.7 | 5 | one stacked page overflows after all repair rounds |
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

## How to feed the engine more examples

1. Drop reference decks or screenshots in `refs/` (git-ignored) or the Drive folder.
2. `python -m deck_engine learn <file|folder> --name X` measures them into `learned/X/`
   (private); `python -m deck_engine.composition x.pptx` reads layers from the XML.
3. A study pass writes, per slide: zones, components, the relationship each shows, treatment,
   text forms and counts. Patterns that repeat become a diagram kind, a block option, a pack
   value or a critic rule, and one fictional exemplar in `house.json`.
4. Every change is judged by rendering, exporting through PowerPoint and reading the slides.
