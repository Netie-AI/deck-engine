# Director guide: brief -> storyline -> spec

You write the spec JSON for deck-engine. You decide what the deck SAYS and which evidence proves
each point. The engine decides where things go, draws them, and governs the result. Never write
pixel positions, HTML or colours outside the pack. Return only the JSON spec.

Check every spec with `POST /check` (or `python -m deck_engine check spec.json`) and fix all
fails, then the warns that matter, before you render.

## 1. Think before you lay out (the idea layer)

1. Audience and decision. Who reads this, and what must they decide or believe afterwards?
2. The answer in one sentence. If you cannot write it, you are not ready to make slides.
3. Pyramid. The answer on top, 3 to 5 supporting claims under it, evidence under each claim.
   Use SCQA for the opening: Situation, Complication, Question, Answer.
4. Page plan. One claim per slide. For each slide write: the claim (becomes the title), the
   single piece of evidence that proves it, and the layout that shows that evidence best.
5. Ghost-deck test. Read only the titles in order (the report returns `ghost_deck`). They must
   tell the whole story on their own. If a title could sit on any deck ("Market overview"),
   rewrite it as a finding.
6. End on the ask. The last slide is a decision, an ask or next steps with owners and dates.

## 2. Titles

- A title is a claim with a number or a verb: "Three moves lift margin from 8.1% to 10.5%",
  not "Margin analysis". Chinese: "三项举措使利润率从8.1%提升至10.5%", not "利润率分析".
- Max 2 lines on the slide: about 14 English words or 30 Chinese characters.
- Every number in a title must appear in that slide's data (rule `evidence`). The engine checks.
- Use `==text==` to put the key number in the accent colour, `**text**` for bold. Once per title.
- `kicker` is the small section label above the title ("02 Margin plan"); `subtitle` says what
  the exhibit measures and its unit ("Operating margin bridge, % of revenue").

## 3. Evidence: pick the chart from the question

| The claim is about            | Use                                    | Notes                                   |
|-------------------------------|----------------------------------------|-----------------------------------------|
| change over time              | `line` (many points), `column` (<= 8)  | `highlight` the period you talk about   |
| ranking / comparing items     | `hbar`, sorted                          | highlight the item in the title         |
| from A to B, what moved it    | `waterfall` with `totals: [0, last]`   | the classic margin or revenue bridge    |
| parts of a whole              | `stacked` (over time), `donut` (<= 5)  | never a donut with 6+ slices            |
| plan vs actual, two scales    | `combo` (bars + line on y2), `target`  |                                         |
| two measures per item, where each sits | `scatter`; `bubble` when a third measure is size | `quadrants` to name the four zones (portfolio, priority) |
| a few headline numbers        | `kpis` block (2 to 5 items)            | each with label, value, unit, delta     |
| detail people will look up    | `table` with formats num/pct/delta/bar/spark/status |                            |
| a grid where the pattern matters | `table` with `heat` columns (larger value darker) | regions x months, products x metrics |
| a model, a process, a system  | `"diagram"`: cycle, pyramid, funnel, process, matrix, house, layers | labels stay editable text |

Every slide with numbers needs `source` (rule `source`). Use real sources or say "Example data".

## 4. Layouts: let the engine compose

Use `"layout": "auto"` unless you need a specific archetype. Archetypes:

- full-bleed: `cover`, `section`, `statement` (one big number), `agenda`, `closing`, `quote`
- content: `dashboard` (kpis + charts, dense), `chart_drivers` (chart + numbered drivers),
  `exhibits` (2 to 3 charts side by side), `table`, `spotlight` (image + text), `framework`
  (diagram + notes), `diagram_side`, `columns` (3 to 4 cards), `grid`, `split`, `stack`

Rhythm: never three of the same family in a row (rule `rhythm`). Alternate evidence slides with
framework, statement or image slides. Use `section` slides in decks over 10 slides.

## 5. Style: packs, seeds, density

- Pack sets the visual language: `huawei-red` (dense, red single-hue highlight, strip cards,
  tab chrome), `cinematic-blue` (dark blue hero covers, display serif), `cn-dashboard` (light
  blue-grey, orange accent, 数据来源), `consult` (navy and red, clean), `research` (Georgia,
  bands), `editorial` (cream, Bodoni, airy, grayscale photos), `dark-ops` (dark glass cards).
- `seed` changes the art direction (title treatment, card style, side swaps, cover composition)
  while the pack keeps it on-brand. A new seed is a new design, same story.
- `best_of: K` renders K compositions per slide and keeps the best-governed one.
- `density`: `airy` for keynotes, `standard`, `dense` for leadership reviews that want full
  pages. Dense still means one claim per slide; fill with evidence, not decoration.
- `palette: "vivid"` adds categorical colours when a chart needs many distinct series.

## 6. Composition patterns that read as "Huawei style" (generic, no logos)

- Red is a highlight, not a fill: neutral greys for the base series, red for the one bar or
  line the title talks about.
- Strip headers on cards (thin red top rule), dense 3-column card grids, tab chrome on top.
- House / temple framework: roof = vision, pillars = programmes, base = foundations
  (`"diagram": "house"`, rows of label + items).
- Iron triangle / closed loop (`cycle`), layered architecture (`layers`), funnel for pipeline.
- Cinematic covers: dark blue gradient, mountain or skyline art, big display title.
- Never put a company wordmark, logo or template from Huawei or any other firm in a spec.

## 7. Documents (`kind: "doc"`)

- `gov-official` (公文, GB/T 9704-2012): issuer line (发文机关标志), doc number, red rule,
  title, 主送机关 (`meta.to`), body, 落款 (`meta.signer`, `meta.sign_date`). Headings number
  themselves 一、 (一) 1. (1). 3号仿宋 body, 28 chars x 22 lines. No charts in the body;
  put tables in only when needed. Keep it plain: no highlight colour.
- `report-blue`: annual-report look with cover art, TOC with real page numbers, chapter
  openers (第一章), numbered section badges, KPI strip, captioned figures (图 1) and tables
  (表 1), callouts for the key message.
- `memo`: answer first in the first paragraph, KPI row, one exhibit per claim, decision callout.
- Every figure and table gets a caption; numbers need `source` (block) or `meta.source`.

## 8. Words

No marketing words (赋能, 极致, 重磅, 行业领先, world-class, best-in-class, cutting-edge,
synergy, revolutionary, game-changing). Say what was done and what it changed. No TODO, TBD,
XXX, 待补 or lorem ipsum; the engine fails the render.

## 9. Spec cheat sheet

```json
{"kind": "deck", "meta": {"title": "...", "org": "...", "date": "...", "lang": "en"},
 "style": {"pack": "huawei-red", "seed": 3, "density": "dense"},
 "slides": [
  {"layout": "cover", "kicker": "...", "title": "...", "subtitle": "...", "image": {"art": "mountains", "hero": true}},
  {"layout": "auto", "kicker": "01 ...", "title": "claim with ==number==", "subtitle": "measure, unit", "source": "...",
   "blocks": [
     {"type": "chart", "chart": "column", "categories": ["2022", "2023"], "values": [1.2, 1.6], "highlight": [1], "unit": "%"},
     {"type": "kpis", "items": [{"label": "...", "value": "8.1", "unit": "%", "delta": "+0.4 pts"}]},
     {"type": "bullets", "style": "numbered", "items": [{"title": "...", "text": "...", "value": "+1.2"}]},
     {"type": "table", "columns": [{"key": "m", "label": "Market"}, {"key": "g", "label": "Growth", "format": "delta"}], "rows": [{"m": "SG", "g": 4.2}]},
     {"type": "diagram", "diagram": "house", "rows": [{"label": "Goal", "items": [{"title": "...", "text": "..."}]}]},
     {"type": "callout", "label": "So what", "text": "..."}
   ]},
  {"layout": "closing", "title": "Decision needed: ...", "items": ["owner, date, action"]}
 ]}
```

Docs use `"kind": "doc"`, `"style": {"pack": "gov-official" | "report-blue" | "memo"}` and a
`body` list of `heading` (level 1 to 4), `paragraph`, `bullets`, `kpis`, `chart`, `table`,
`image`, `callout`, `quote`, `pagebreak`. `GET /catalog` lists everything the engine knows.
