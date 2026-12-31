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
- Titles: aim for one line of 25-32 Chinese characters (about 14 English words); never more than 2 lines or 34 characters.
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
| before and after, per item    | `dumbbell` (2 series: before, after)   | each item's change; highlight the one you name |
| before vs after, two sides    | `tornado` (2 series: left, right)      | the butterfly; categories in the middle |
| strengths over 3-10 axes      | `radar` (1-3 series: now, target)      | capability or maturity profile |
| a plan with dates             | `gantt` (start, end; end == start is a milestone) | weeks or months on one scale |
| the few causes that matter    | `pareto` (1 series)                    | sorted bars + cumulative % line |
| mix that differs by size      | `stacked100` (2+ series)               | compares shares when totals differ |
| when an investment pays back  | `payback` (net cash flow per period)   | the engine computes the cumulative line and the payback point |
| parts of a whole              | `stacked` (over time), `donut` (<= 5)  | never a donut with 6+ slices            |
| plan vs actual, two scales    | `combo` (bars + line on y2), `target`  |                                         |
| two measures per item, where each sits | `scatter`; `bubble` when a third measure is size | `quadrants` to name the four zones (portfolio, priority) |
| a few headline numbers        | `kpis` block (2 to 5 items)            | each with label, value, unit, delta     |
| detail people will look up    | `table` with formats num/pct/delta/bar/spark/status |                            |
| a grid where the pattern matters | `table` with `heat` columns (larger value darker) | regions x months, products x metrics |
| a model, a process, a system  | `"diagram"`: cycle, pyramid, funnel, process, matrix, house, layers, treemap (items [{label, value}]) | labels stay editable text |

Every slide with numbers needs `source` (rule `source`). Use real sources or say "Example data".

## 4. Layouts: let the engine compose

Use `"layout": "auto"` unless you need a specific archetype. Archetypes:

- full-bleed: `cover`, `hero_image` (cover/section hero with large image or art + 2 to 4 icon fact chips), `section`, `statement` (one big number), `agenda`, `closing`, `quote`
- content: `dashboard` (kpis + charts, dense), `chart_drivers` (chart + numbered drivers),
  `exhibits` (2 to 3 charts side by side), `table`, `spotlight` (image + text), `framework`
  (diagram + notes), `diagram_side`, `columns` (3 to 4 cards), `grid`, `split`, `stack`,
  `panels` (2 or 3 panels side by side, each an exhibit with its notes under it; blocks carry `col`)
- visual layout presets (built for persuasive sales and pitch decks):
  - `hero_image`: `{"layout": "hero_image", "title": "...", "subtitle": "...", "image": {"art": "topology", "hero": true}, "facts": [{"icon": "map", "label": "Malaysian company"}, {"icon": "agent", "label": "AI agents"}]}`
  - `icon_grid`: `{"layout": "icon_grid", "title": "...", "blocks": [{"type": "cards", "items": [{"icon": "clock", "title": "Repeat work", "text": "..."}]}]}`
  - `kpi_icons`: `{"layout": "kpi_icons", "title": "...", "source": "...", "blocks": [{"type": "kpis", "items": [{"icon": "users", "label": "Roles", "value": "75"}]}]}`
  - `process_icons`: `{"layout": "process_icons", "title": "...", "blocks": [{"type": "cards", "items": [{"icon": "users", "title": "Map roles", "text": "..."}]}]}`
  - `chart_callout`: `{"layout": "chart_callout", "title": "...", "source": "...", "blocks": [{"type": "chart", "chart": "column", "categories": ["Q1", "Q2"], "values": [12, 24]}, {"type": "cards", "items": [{"icon": "trend-up", "title": "Driver", "text": "..."}]}]}`
  - `photo_kpi_overlay`: `{"layout": "photo_kpi_overlay", "title": "...", "source": "...", "image": {"art": "mountains", "hero": true}, "blocks": [{"type": "kpis", "items": [{"icon": "trophy", "label": "Win rate", "value": "47", "unit": "%"}]}]}`
  - `bento`: `{"layout": "bento", "title": "...", "source": "...", "blocks": [...]}` (asymmetric Bento tile grid)

Every content slide needs at least 1 visual (`visual_min`: icon, image, chart, diagram, table or KPI tile; text-only dark slides are blocked unless `live_talk: true`). Set `"auto_icons": true` on the deck to deterministically pick icons from English and Chinese item text without overwriting author-chosen icons.

Rhythm: never three of the same family in a row (rule `rhythm`). Alternate evidence slides with
framework, statement or image slides. Use `section` slides in decks over 10 slides.

## 5. Style presets, story structures, packs, seeds, density

- `style.preset` selects a complete visual family (type scale, density, icon set `house` | `lucide`, icon treatment `soft` | `badge` | `bare`, alternating surfaces, and `visual_min` strictness):
  1. `consulting-light`: client-tintable teal (`#14B8A6`), filled circle icon badges, dense structured tiles (default for enterprise buyers)
  2. `dark-minimal-photo`: `#050505` near-black, warm amber `#E0A458`, hero visuals and large proof numerals
  3. `mixed-slate`: alternating `#1E293B` dark slate and `#F1F2ED` warm cream slides, `#14B8A6` teal + `#4F46E5` indigo, framed product screenshots
  4. `light-executive-insight`: `#14284B` navy cover, serif insight headlines, `#13A389` teal data story
  5. `dark-tech-neon` (same as `netie-dark`): `#07090E` near-black, `#38BDF8` sky-cyan and `#6EFBCB` mint from `netie.ai` CSS
  6. `consulting-red`: dense work-report look (`hw-report` / `huawei-red`)
  7. `minimal-light`: `#F7F9FB` airy top-rule cards, calm blue `#2F6FA8`
  8. `editorial-data`: `#F7F5F0` warm paper, serif display + IBM Plex Sans, `#C4512B` rust and `#184A90` blue
  9. `bento-grid`: `#F5F5F7` rounded Bento tiles (`radius: 20`), icons, UI frames and proof figures
  10. `zukai-diagram`: Japanese 図解 diagram-led (`#1D4ED8` blue + `#0EA5A4` teal + `#F59E0B` highlight), connected flow cards
  11. `launch-event`: stage black (`#050505`), back-row display numerals, `#14B8A6` / `#FF6900` glow, `offer` strike-through reveal
  12. `swiss-grid`: `#FFFFFF` / `#111111` sharp modular grid (`radius: 0`), `#E2231A` red accent
  - Variants: `keynote-minimal`, `keynote-light`, `bento-dark`, `launch-orange`, `data-journalism`, `editorial-magazine`, `glassmorphism`, `zen-image`, and `takahashi` (requires `live_talk: true`).
- `story` selects the narrative arc independently of visual preset:
  - `pyramid` (default, alias `action-title`): Barbara Minto SCQA -- answer first, grouped evidence, decision close.
  - `strategic-narrative`: Andy Raskin's 5 steps -- name a big change in the world, show winners and losers, tease the promised land, introduce capabilities as magic gifts, present real evidence + pilot ask.
  - `classic-pitch`: Sequoia / YC arc -- purpose, problem, solution, product, results/traction, team, ask.
    Named templates (set `story` to the template id, or `story: classic-pitch` plus `pitch`) add beats and a layout per beat:
    `pitch-yc-ten` (intro, problem, solution, market, model, traction, competition, team, financials, ask),
    `pitch-traction-first` (open with the strongest figure), `pitch-problem-circle` (name the pain, return to it on the ask),
    `pitch-demo-day` (7 to 8 slides for a live room). The engine fills each beat: problem as a spotlight, solution as
    versus or split, product as a process plus a framed visual, traction as a chart, competition as a comparison table,
    team as person rows. Consecutive slides do not repeat a page shape. One idea per slide, a visual on every content
    slide, ask last before any appendix. Governance warns `pitch_length`, `pitch_ask_last`, `pitch_beats`, `pitch_open`,
    `pitch_circle`, `pitch_one_idea`, `pitch_plain`, `pitch_words`, `pitch_repeat`, `pitch_empty`. Examples:
    `examples/pitch-yc-ten.json` and the other `pitch-*.json` (fictional companies, labelled as examples).
- Pack sets the base palette when no preset is named: `hw-report` (the work-report look: white page, red mono
  kicker `1.2 · section`, claim title, white hairline cards, mono figures; the default for
  Chinese work reports, reviews and plans), `huawei-red` (dense, red single-hue highlight, strip cards,
  tab chrome), `netie-dark`, `consulting-light`, `cinematic-blue` (dark blue hero covers, display serif), `cn-dashboard` (light
  blue-grey, orange accent, 数据来源), `consult` (navy and red, clean), `research` (Georgia,
  bands), `editorial` (cream, Bodoni, airy, grayscale photos), `dark-ops` (dark glass cards).
- `seed` changes the art direction (title treatment, card style, side swaps, cover composition)
  while the pack keeps it on-brand. A new seed is a new design, same story.
- `best_of: K` renders K compositions per slide and keeps the best-governed one.
- `density`: `airy` for keynotes, `standard`, `dense` for full pages, `packed` for leadership
  reviews in the Chinese big-company style (tight gaps, 5+ zones per page). Minimal pages are
  wrong for that audience. Packed still means one claim per slide; fill with evidence, not
  decoration, and never with smaller text.
- `palette: "vivid"` adds categorical colours when a chart needs many distinct series.

## 6. Packed pages (density dense or packed: hw-report, huawei-red, consult, cn-dashboard)

A leadership page is full of evidence, not decoration. Each content slide has:

1. Title: the claim with its number (2 lines at most).
2. `message`: the so-what in one sentence with the figures that prove it. It shows as the
   key-message bar under the title (the same band as a `callout` with `"at": "top"`; use one,
   not both). Only figures this slide shows.
3. Body: 2 to 3 exhibits that each prove the title, or one exhibit on two thirds with a numbered
   findings rail (`bullets`, style numbered, 3 to 4 items, each with a `value`) on one third.
4. `takeaway` on each chart and table: what to see in it, one line.
5. A `callout` (label "So what" / "建议") when the slide leads to an action.
6. `source` on every slide with numbers.

- Tables: every row the evidence has (up to 12 on a table-only slide, at most 8 when the table shares the slide), a `total` row when the rows add up, and a
  `bar`, `delta` or `heat` column for the measure the title talks about. A table of 2 to 6 rows
  next to a chart goes under it (layout auto does this).
- Statement slides carry `facts` (2 to 4 tiles: value, unit, label, text). No decorative image.
- Closing: `items` as {title, text, owner, date}, 3 to 5 actions.
- Never a slide with one chart and nothing else. No pictures on content slides in huawei-red.
- Fill: content covers 65 to 80% of the page inside the margins; white space is even gutters,
  never an empty quadrant. `/check` warns `sparse` when a card is mostly empty.

Page types that read as packed:

| Page | Build it with |
|------|---------------|
| Executive summary | `columns` of 3 cards (situation, findings, recommendation) or 4 to 6 numbered findings with values |
| Chart plus takeaways | chart + numbered `bullets` with values (`chart_drivers`), `message`, `callout` |
| Bridge with drivers | `waterfall` + table (driver, impact, reason, owner) |
| 2x2 with actions | `scatter` or `bubble` with `quadrants` names + numbered actions per quadrant |
| KPI dashboard | `kpis` (4 to 5, delta and spark) + two exhibits with takeaways |
| Risk or scorecard table | table with `heat` and `status` columns, owner and date columns, `highlight_rows` |
| Small multiples | 4 to 6 charts on one scale (`exhibits`), one takeaway each |
| Roadmap | `timeline` + a table of owners and dates |

### Packed pages (density "packed")

Leadership review pages are packed: a reader gets the claim, two pieces of evidence, how to read
each one and the conclusion without turning the page. Measured on 5 reference pages (the skill
pack returns the figures and one working spec per pattern under `exemplars`):

- 4 to 6 zones per page, in 3 to 6 horizontal bands; the main exhibit band is 48% to 61% of height.
- Ink covers 19% to 28% of the page; the accent colour 1.4% to 3.5% (7.1% when a chart uses it).
- Title: one line, 25 to 32 Chinese characters (never over 34), two halves. Write the situation in ink and wrap
  the conclusion half in `==...==`.
- Every panel `title` is a claim ("四家重点客户的算力采购额三年翻倍"), never a label ("采购额").
- Under every exhibit: 2 or 3 notes, each at most 30 characters, subject first, then the number,
  the key word in `**bold**`.
- Close the page: a `callout` (takeaway sentence with its 2 numbers) or a last row of boxes.
  A callout with `"at": "top"` is a lead band that states the advantages before the evidence.
- Charts: print every value, grey for history, accent for the latest period or our result.
- Before and after: same step names, same axis, side by side or one above the other.
- Test conditions, versions and caveats go to `notes`, not into smaller text.

Build a packed page from these parts, top to bottom: KPI strip (4 or 5 figures) or lead band,
2 or 3 panels (exhibit, table or flow, each with notes), takeaway band. Aim for 6 to 9 zones.
When text is dense, make it a table (item, before, after, change), not paragraphs. Keep body text
in one size and colour and spend bold and the accent on the key phrase only.

The checker warns `thin` when a page has fewer than 3 zones or under 180 units on a dense deck,
and fewer than 5 zones or under 320 units on a packed deck (units = text characters + 8 per
number shown). The reference pages run about 360 to 550 units
(counted by eye); the exemplar specs run 696 to 1000. Packed
never means small: text under 14px fails, and one page still makes one claim.

Patterns in the exemplars: `two-panels-notes`, `asis-tobe-proof`, `architecture-measure-takeaway`,
`lead-band-mapping-compare`, `tier-table-structure-boxes`.

## 7. Composition patterns that read as "Huawei style" (generic, no logos)

- Red is a highlight, not a fill: neutral greys for the base series, red for the one bar or
  line the title talks about.
- Strip headers on cards (thin red top rule), dense 3-column card grids, tab chrome on top.
- House / temple framework: roof = vision, pillars = programmes, base = foundations
  (`"diagram": "house"`, rows of label + items).
- Iron triangle / closed loop (`cycle`), layered architecture (`layers`), funnel for pipeline.
- Cinematic covers: dark blue gradient, mountain or skyline art, big display title.
- Never put a company wordmark, logo or template from Huawei or any other firm in a spec.

### Work-report pages (pack `hw-report`; the house library in `/skills` shows each pattern)

- One page proves one claim with 3 to 5 zones. Read the page top-down: claim title, a one-line
  `message`, then the zones, then a takeaway callout. Never a title over one big empty shape.
- The card row (`cards`) is the workhorse. Every card carries a marker (an `icon` naming its
  subject, or `num` 01-04), a title of 4-8 characters, a figure with its caption when the
  evidence has one, 1-2 sentences, and 2-4 `points`; 40-80 Chinese characters per card; the low end when 4 or more cards share a row or a card sits in a side column. Add
  `tags` (phase, owner) or a `foot` (owner, date) when the plan has them. If you cannot fill four
  cards, use three; if you cannot fill three, use a table or a list instead of cards.
- Icons mark meaning (people, money, time, risk, network, factory), never decoration. Use
  them on cards, KPI tiles, risk lists and event lists; one icon per item, from `catalog.icons`.
- Charts make one point: highlight the bar or line the title talks about, grey the rest,
  label values, and add the annotation that carries the claim (growth arrow with CAGR, a
  target line, a note on the outlier, a bracket for the gap) when the chart fields offer it.
- Text is large and short: write 2 tight sentences rather than 4 loose ones; the engine grows
  text to fill a card, so a short card reads as a bigger, emptier card, never as more content.
- Numbers on every content page: 8 or more figures, each traceable to the evidence.

### Review decks (delivery or technical reviews that follow a fixed chapter template)

- Keep the template's chapter order, but put the chapter name in the `kicker` and a claim in the
  title. A title that only repeats the chapter name is a label, not a claim.
- Sections that do not apply get no slide of their own: list them in one table (section, applies,
  reason) on one slide. The engine warns on a slide that only says "not applicable".
- Template guidance ("click to add", "fill in here", XX, question marks) never ships; the
  engine fails it as a placeholder. An unknown value is written "open" with an owner and a date.
- Verdicts use three states: pass, conditional, fail; the overall verdict sits in the title or the
  top callout.
- One table header style per deck. Tables stay at body size: past about 12 rows, continue the
  table on the next slide (title ending "(2/2)") instead of shrinking it.
- Every number marker on a diagram or picture matches a numbered row on the same slide.
- Every box, circle, arrow and bracket has a name, and the name is exact: what it is called on the plate, on the screen or in
  the drawing ("PDU-A breaker 12", "Send button"), never "here", "Step 1" or "Module A". Where more than one arrow leaves a
  shape, each arrow says when it is taken (yes, no, over 5 days). On a photo or a screenshot use `marks` on the image block.
- The deck ends on a decision page: options, the recommendation, who decides and by when.
- Documents are referenced as text (name, date), never as embedded file icons.

### Layering and opacity (measured on 905 slides of real solution and review decks)

Real pages are rarely flat: 93% carry pictures or line icons, 42% cards, 26% pale tints, 22%
gradients (nearly all fading to clear), 15% soft shadows, 16% dashed frames. Depth comes from a
few quiet layers, never from heavy borders.
- Text-heavy pages: put each section in a `panel: "fade"` block (thin frame, heading on a grey
  strip fading to clear behind a red bar). Two or three of them side by side read as one system.
- Separate panels with `panel: "halo"` (soft all-round shadow) or `"lift"` (drop shadow) instead
  of more lines; use one panel look per slide.
- Number cards: `cards` with `style: "float"` (white cards on a floor shadow) for 3-6 short
  points that each carry a figure.
- Fact tables (label, value pairs; specs): `table` with `style: "glass"` (translucent header,
  tinted key column, white gaps).
- The takeaway under a dense page: `callout` with `tone: "lift"` and the key phrase in
  `==highlight==`.
- Group related items with one pale `tint` per group; give a table row and its callout the same
  tint to key them together.
- Architecture pages: the `arch` diagram (dashed bands for zones, tinted groups, chips, numbered
  markers explained in a legend, a side rail for cross-cutting parts).

## 8. Documents (`kind: "doc"`)

- `gov-official` (公文, GB/T 9704-2012): issuer line (发文机关标志), doc number, red rule,
  title, 主送机关 (`meta.to`), body, 落款 (`meta.signer`, `meta.sign_date`). Headings number
  themselves 一、 (一) 1. (1). 3号仿宋 body, 28 chars x 22 lines. No charts in the body;
  put tables in only when needed. Keep it plain: no highlight colour.
- `report-blue`: annual-report look with cover art, TOC with real page numbers, chapter
  openers (第一章), numbered section badges, KPI strip, captioned figures (图 1) and tables
  (表 1), callouts for the key message.
- `memo`: answer first in the first paragraph, KPI row, one exhibit per claim, decision callout.
- Every figure and table gets a caption; numbers need `source` (block) or `meta.source`.

## 8b. Name the relationship, then pick the graphic

Before choosing a chart or diagram, write down which relationship the block shows. The graphic
follows from that, and each one has a swap and a trap.

| Relationship | First choice | Swap with | Trap |
|---|---|---|---|
| change over time | `column` (<= 8 points), `line` | `delta` series, `area` for a growing stock | a dual axis |
| growth between two points | `delta` pair with the rate under the arrow | two columns, a slope line | using it for more than two points |
| ranking | `hbar` sorted, the one you talk about highlighted | table with a `bar` column | unsorted bars |
| part of a whole | `stacked` 100%, `donut` (<= 5 parts) | the share as one big number | a pie of 6+ slices |
| deviation from plan | `waterfall`, table with `delta` and `status` | `combo` with a target line | colour without a legend |
| order of steps | `process`, numbered bullets (flow) | timeline, `stairs` when steps rise | numbering things that have no order |
| maturity, stages | `stairs` | `process` with an active step | equal steps when the gaps differ |
| hierarchy, scope narrowing | `pyramid`, `funnel` | indented list | an unordered list drawn as a pyramid |
| peers round one goal | `cycle` with a center | `hub` | four or more items in a triangle |
| coverage of scenarios | `hub` | cards grid, table | outer labels too long to read |
| who reports to whom, a new role | `tree` | cards in rows | more than two levels under the root, or more than 8 boxes in a row |
| the whole system on one dense page: figures per area, layers people feed, systems under them | `panorama` (bands of `cells`, `lanes`, `zones`) | `arch` | hand-placed boxes on a canvas |
| how a system stacks | `arch`, `layers` | `house` | identical chips with no grouping |
| position on two measures | `scatter`, `bubble` with `quadrants` | heat table | no labels on the points |

A page usually pairs one main graphic (35-75% of the body) with one or two supporting blocks
(a table of the remaining detail, a short list of conditions, a risk card). Every zone carries at
least one non-text element: a number, a mini chart, an icon or a numbered circle.
Each figure appears once on a page, inside the graphic that proves it. The title may repeat the
headline figure; a closing bar that repeats the title's numbers is noise.

## 8c. Report skeletons

- Progress or review deck (复盘, 周报, 述职): one-page answer (status vs plan, the main result, the
  main gap) -> results (target, actual, rate; red-amber-green) -> what is not done and why
  (gap, concrete cause, action taken, owner, date) -> method or lessons -> next period (P0/P1/P2,
  output, owner, date) -> risks and asks (who, what, by when, what happens if not).
- Solution deck: the answer -> current pain with numbers -> target architecture (`arch`) -> what
  changes, stage by stage (`stairs` or `process`) -> cost and payback -> plan and decisions needed.
- A results page states results, not activities: from X to Y against a baseline or target.
- A plan page shows, for every item, the owner and the date when the data has them (a table with
  owner and date columns, or `tags` on each card holding the owner and the date). A plan without
  owners and dates reads as a wish list.
- Cover art matches the subject: abstract art (`mesh`, `rays`, `gradient`) for network, IT and
  operations reports; `skyline` for cities and sites, `containers` or `road` for logistics,
  `aisles` for warehouses. Scenic art (`mountains`) only when the subject is outdoors.

## 9. Words

Write like the person who did the work, in the register of a real work report.

- Results are results, not activities: write "漫游工单从57单降到41单", not "开展了漫游优化工作".
- Name the thing and the actor: product, site, team, document, standard. "无线组3月15日前完成信道规划",
  not "相关团队近期推进相关工作".
- Plain verbs: "优化" not "进行优化"; "提升了" not "实现了...的提升".
- Section heads are short nouns or verb-object pairs (风险, 需要支持, 里程碑, 进入下一阶段的条件).
  Do not write heads as questions ("还差什么？", "为什么？", "下一步怎么办？") and do not write
  slogans. A review states the answer as the title instead.
- A gap row carries: the deviation as a number, the concrete cause (the step that failed),
  what was already done, the owner and the date.
- An ask carries: who, what, by when, and what happens if not ("1月10日前批复38万元；不批则漫游
  目标顺延一季度").
- Planned stays planned and possible stays possible: never turn "计划" into "已完成".
- Avoid the patterns that mark generated text: "不是X而是Y" contrasts, forced groups of three
  adjectives, openers such as "随着...的快速发展", endings such as "未来可期" or "任重道远",
  lead-ins such as "以下几点", vague size words (显著, 大幅, 近期, 大概) where a number exists, and
  confidence claims ("充分体现", "有力支撑") in place of evidence.
- Paired phrases are fine in one callout ("存不下、流不动"); do not stack them on every panel.


No marketing words (赋能, 极致, 重磅, 行业领先, 打造, 助力, 抓手, 全方位, world-class, best-in-class,
cutting-edge, synergy, revolutionary, game-changing). Say what was done and what it changed. No TODO, TBD,
XXX, 待补 or lorem ipsum; the engine fails the render.

## 10. Spec cheat sheet

```json
{"kind": "deck", "meta": {"title": "...", "org": "...", "date": "...", "lang": "en"},
 "style": {"pack": "huawei-red", "seed": 3, "density": "dense"},
 "slides": [
  {"layout": "cover", "kicker": "...", "title": "...", "subtitle": "...", "image": {"art": "mountains", "hero": true}},
  {"layout": "auto", "kicker": "01 ...", "title": "claim with ==number==", "subtitle": "measure, unit", "source": "...",
   "message": "the so-what in one sentence, with this slide's figures",
   "blocks": [
     {"type": "chart", "chart": "column", "categories": ["2022", "2023"], "values": [1.2, 1.6], "highlight": [1], "unit": "%",
      "takeaway": "what to see in this chart"},
     {"type": "kpis", "items": [{"label": "...", "value": "8.1", "unit": "%", "delta": "+0.4 pts"}]},
     {"type": "bullets", "style": "numbered", "items": [{"title": "...", "text": "...", "value": "+1.2"}]},
     {"type": "table", "columns": [{"key": "m", "label": "Market"}, {"key": "g", "label": "Growth", "format": "delta", "unit": "%"}], "rows": [{"m": "SG", "g": 4.2}]},
     {"type": "diagram", "diagram": "house", "rows": [{"label": "Goal", "items": [{"title": "...", "text": "..."}]}]},
     {"type": "callout", "label": "So what", "text": "..."}
   ]},
  {"layout": "statement", "big": {"value": "60", "unit": "kg", "label": "..."}, "title": "...", "source": "...",
   "facts": [{"value": "190", "unit": "kg", "label": "...", "text": "..."}]},
  {"layout": "closing", "title": "Decision needed: ...", "items": [{"title": "action", "text": "why", "owner": "...", "date": "..."}]}
 ]}
```

Docs use `"kind": "doc"`, `"style": {"pack": "gov-official" | "report-blue" | "memo"}` and a
`body` list of `heading` (level 1 to 4), `paragraph`, `bullets`, `kpis`, `chart`, `table`,
`image`, `callout`, `quote`, `pagebreak`. `GET /catalog` lists everything the engine knows.
