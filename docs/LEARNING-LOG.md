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

## How to feed the engine more examples

1. Drop reference decks or screenshots in `refs/` (git-ignored) or the Drive folder.
2. `python -m deck_engine learn <file|folder> --name X` measures them into `learned/X/`
   (private); `python -m deck_engine.composition x.pptx` reads layers from the XML.
3. A study pass writes, per slide: zones, components, the relationship each shows, treatment,
   text forms and counts. Patterns that repeat become a diagram kind, a block option, a pack
   value or a critic rule, and one fictional exemplar in `house.json`.
4. Every change is judged by rendering, exporting through PowerPoint and reading the slides.
