# Same format: papers in, a new file in the format of any finished one

Reached from the front page (docs/WORK.md) by asking for the same format as a file or by picking a template; API `/api/same/...`,
code `deck_engine/studio/same.py`. A user guide with pictures, in Chinese
and English, is `docs/guide/`.

To add rows to your own workbook and keep what is in it, use the logbook instead (docs/LOGBOOK.md); this page always makes a new file.

## The idea

Three things that people mix up are kept apart:

| Thing | What it gives | How long it lives |
|---|---|---|
| Papers of a project | the content: reports, minutes, CVs, photos, tables of any size | read once into numbered facts, used by every file made afterwards |
| A sample | the format: any finished file, whoever made it (Office, WPS, PDF, picture, scan, web page, text, CSV) | shared by all projects; remembers earlier requests and the rules the person added |
| The request | the job: for whom, how long, what to stress | one run |

A paper is never a format and a sample is never content. That is why one project can make a probation deck, a promotion
poster and a training workbook from the same reports.

## What happens in a run

1. **Papers to facts** (`deck_like.collect`). Every line gets a number (L12). The model returns facts with the lines they stand
   on. Facts are cached under the hash of the papers; a second file costs no reading.
2. **Tables to findings** (`crunch.py`). A file with more than 60 rows of data goes into a SQLite file in the project. The model
   sees columns, types, ranges and a few values, never the rows, and writes 8 to 14 SELECT statements. They run read only with
   a time limit; a failed one goes back once with its error. Each answer is a line of text and is read like any paper.
   Measured on 2,000,000 rows (64 MB): 30 s to load, 9 s for the column summary, 1 s per question.
3. **Sample to slots** (`deck_like.Sample`, `sheet_like.Sheet`, `doc_studio/like.py`). On a slide: text boxes with their looks and
   the characters that fit, tables, native charts, photos, photo walls (3 or more side by side), diagrams (small boxes with
   connectors, SmartArt). `same_map.kin` then reads how the boxes of a dense page hang together (card = name and lines, column, row of
   the same question) and the model answers card by card, so a light model does not mix them. A name may only use the room above its
   lines. On a sheet: title, form cells, header, rows, merged groups, row colours, repeated blocks.
4. **Plan** which sample page carries which facts, which pages are left out or used twice, and what only the person knows. Lines that
   stand on most pages (source, period) are given new words here, once for all pages.
5. **Write** page by page. Each text, row, chart and drawing names its facts.
6. **Prove** (`deck_like.Proof`). A figure that does not stand in the named facts or their lines goes back to the model once and is
   then left out. The report lists it.
7. **Build** in the file itself: new words in the old runs, new numbers in the native chart (type, colours, highlight rule kept),
   rows copied with their style, photos in the old places, drawings as native shapes.
8. **Check** the finished file: every accepted line is there, nothing of the sample's content is left, photo frames still empty,
   blocks that found no room.

## Changing it afterwards (`same_hand.py`)

A wish about a finished file is done in the file. Nothing is written again, so what was right stays.

| Tool | Does |
|---|---|
| `words` | other words in one place, the look stays |
| `lines` | many whole lines at once: another language, shorter, another tone |
| `look` | bold, colour, size, the colour behind a line, a box, a row or a column; the words stay |
| `line` | a line or a smaller sub line in a box, a card or a cell: add, set, drop |
| `row` | a table row: add, set, drop; a new row joins the merged group it follows, or starts a group of its own |
| `card` | a card in a lane: add, set, drop, move; the cards share the width again |
| `lane` | a whole lane with its cards and the boxes below it: add, drop |
| `page` | a page more in the look of this deck, or a page less: add, drop |

- A new page shows the same things in another order: stages one, two, three with their dates (drawn as arrows), by owner, by customer.
  Its title, table and colours are the ones the deck has; a name keeps the colour it has on the other pages (blue stays business).
  What runs through all stages is one wide row. With `all`, a card or a named line of the deck that is missing on the new page
  stops the step, so nothing is lost on the way. The type grows while no line breaks in two and shrinks to 8.5 pt at most.
- Things are found by the words a person sees. Words that stand twice are asked back. No codes on the page, ever.
- After each step the file is measured: text over text, words out of their box, a table past the page. A box may go down to 8.5 pt;
  then the step is taken back and the model hears why.
- A figure has to stand in the papers, on the pages or in the wish.
- What only the person knows is asked: one question with up to four answers, shown as buttons. The answer finishes the same wish.
- A change that cannot be made is said, with the reason. The whole deck is written again only when the person wants another deck.

## What the report says

`photos_needed` marked frames in the file. `asks` what only the person knows. `dropped` lines without evidence. `left` words of the
sample still there (must be empty). `no_room` drawings that did not fit. `open` what the second try did not fix. `over` words
printed over other words, measured in the finished file. `ok` is true when nothing was lost, nothing of the sample is left, no
paper was cut, no text is too long or stands over other text, and every card's lines are about its name.

Every run keeps `record.md`: files, request, every prompt and answer, seconds, the checks. It never holds a key.

## Learning

- "Always" rules per sample: the person writes one line after seeing a result; it goes into every later prompt for that sample.
- The last five requests for a sample come back as the first draft of the next one.
- Facts are kept per project, so the third file from the same papers is as well informed as the first.

## Any file as the format (`any_sample.py`)

A sample that is not .pptx, .xlsx or .docx is rebuilt as one first; the report says so (`rebuilt`).

| Given | Becomes | How |
|---|---|---|
| old Office, WPS, ODF, macro files, templates | its new twin | `cases/formats.py` |
| CSV, text, Markdown, web page | workbook, or Word with real headings | by rules |
| upright PDF | Word | lines, sizes, colours, ruled tables, note boxes, running head and page number measured from the page |
| wide PDF | slides | every line a text box in its place, photos as pictures, the rest one background |
| PDF, when a workbook is wanted | workbook | ruled tables of a page and the lines round them on one set of columns |
| picture, scan | what it shows | a vision model plus local tools; without a vision model, `same_see` still reads words, places, palette, charts, tables and alignment |

Old bars never stand behind new figures: a drawing of data is cut out of the background and comes back as a native chart, small trend lines are taken off.
A model that can see finds every chart; without one, local tools (`same_see`) still measure bars, waterfalls, combination charts, tables, palette and alignment from the page or picture, and that reading is passed to the writer for pictures, PDF and PPTX. Pictures of charts can become native charts when the bars are readable. A picture read without a vision model reports that the visual *model* check was skipped; the local fidelity score still runs. Rings, funnels and flows give their place to a new native drawing with as many parts as the new matter has. A printed table calculates again when its columns and totals add up. At most 80 slides are learned (engine cap). Vision-model calls on a long sample are bounded (`DECK_SAME_VISION_BUDGET`, default 12).

Exact-same is a fidelity loop (`same_fidelity.repair_loop`): write, render, score every page (vision model when one is there, else the local score), send leftover gaps back, keep the better round. A repair sees the rendered picture of the failing area and rewrites only those pages. A later round that scores lower is dropped. The score is on the result card. When a chart of the sample is still only in the background picture, the report is not "checked" (`底图里`). A copied page keeps every template shape; an empty slot fails. Text under 9pt fails. The request, the kind and the page count stay as the person and the sample gave them: a 2-page sample makes 2 pages.

An upload is not one fixed output. Exact-same stays the faithful option. The same sample (picture, PDF or PPTX) can also yield several distinct looks (`same_vary` through `same_design.design`): a model designs them from the sample and the new content, the engine renders them, and only pages that pass `quality()` (blank, overlap, overflow, unreadable) are offered. The person picks one and downloads it. Without a model there are no variations. Learned runs become a selectable project type or a style (kept apart), grouped by topic taken from the content, with a document-and-idea needs list. Picking a type or a style in the UI applies it to the next deck. A type exports as a skill template through `cases/share.py` (structure only, with SKILL.md; file names and company names never leave).

Any layout: `sheet_map.py` reads sheets that are not one clean list (several tables, totals and terms under a list, plain forms) and
moves formulas, merges, charts and dropdowns along when a list grows. In Word (`doc_studio/like.py`) signature cells stay, note boxes are
content, a table of contents is rebuilt, pictures of the project take the place of the old ones. Standard wording (a clause, a greeting) may stay
word for word and is listed (`kept`); in files other than minutes a sentence without a figure and without a source may stand and is listed (`loose`).

## New content from links and the internet (`look_up.py`)

- A link in the typed words is always read. The switch on the plan card adds a search; it is on by itself when the words ask for it.
- Only what the person typed leaves the computer, without mail addresses and long numbers: never a paper, a file name or the rewritten request.
- Order: the model's own search when the provider has one (`web_research.can_search`), else `DECK_STUDIO_SEARCH_URL` (a SearXNG address with
  `{q}`), else a free feed and Wikipedia. A result that does not speak about the query is thrown away: free feeds often answer programs with rubbish.
- Pages become papers with address and date, their figures are proved like any other, and the report lists them (`web`). Nothing found is said.
- Without any paper the typed words are the content ("fill this form: ...").
- Live test with invented data: `python -m battletest.clone_any OUT`.

## Safety

- Text goes to a model only when `intake.reach.check()` says yes (INTAKE_PROVIDERS, default ascend). Without it the page says so.
- Uploads go to disk as they arrive (3 GB for tables, 100 MB for papers). The database is opened read only behind an authorizer;
  only one SELECT per question.
- Samples, papers and results stay in the store on this computer. None of them belongs in the repo.

## Limits known today

- Sample decks saved as .ppt must be saved as .pptx first.
- Preview pictures need Office or LibreOffice on the computer; the file itself does not.
- A deck-engine made sample has 20 to 45 text boxes a page; that costs a longer prompt than a hand made one.
- Local tools estimate chart values from bar heights when labels are missing. Rings, funnels and flows stay drawings.
- Fidelity is a local score (pixels + geometry + palette). A vision model, when present, names leftover gaps for a repair round.

## Plan pack (scattered plan to two pages and one workbook)

When the sample is a 2-slide pptx and a paper is a Word plan spread over several tables, SAME MODE makes the two pages and one workbook that belong together.
The rule: **the model decides words, order, dates, states and groups. The code measures, proves and asks again for the one thing or the one box that fails.
It never rewrites an answer, and an answer that makes the pages worse is not taken.** (`studio/plan_sort.py`, `studio/plan_book.py`)

0. **Ask the person**, one question to the model at the plan card: at most three questions with likely answers, only for what the papers do not say and what changes the pages.
1. **Sort** (`plan_sort`), one question (a long plan: one for each 9,000 characters). The plan goes out as numbered lines; back come *things* with a plain name, their steps
   in time order, and the gaps. Checked: every row of the plan is used or left out with a reason, every figure and date stands in the lines it names, the year lies
   inside the plan, a state does not contradict its line, a name fits the cards of the sample. Only what fails is asked again.
2. **Lay out** (`plan_pages.lay_out`): which lanes with which cards, what each row asks of every lane, what each other place is about, what each table column holds, which things are the
   main ones. The number of lanes and cards may differ from the sample: `same_hand.relane` gives the sample page as many as the matter has before a word is written.
3. **Write**, one question a page, through the same question, proof and builder as every other same-format deck (`deck_like.brief`, `prove`, `build`). Faults are counted box by box
   and only those boxes are asked again; an answer that is no better is not taken. A thing on neither page is asked about once: where does it belong, or is it left out on purpose.
4. **Edit** (`plan_pages.edit`), up to 4 rounds: an editor reads the finished pages box by box (and what a model that sees pictures says about them) against a short list, and changes single
   boxes with the tools of `same_hand`. A step that breaks the page, loses a name or brings a figure from nowhere is taken back. What still does not hold is told to the person.
   Words that do not fit are named with their exact room. What no round solved loses whole lines at its end, each one named in the answer: nothing spills, nothing is set smaller than the sample's smallest words.
   A page whose list still does not hold is held against what it was before: fewer faults win, then two questions to the model with the two versions in changed places; the new one stays only when both say so.
   `studio/page_flaws.py` reads the file for what a reader sees at once: format signs printed as words, words that cannot be told from their fill, letters or lines on each other, a column half
   empty. The writer and the editor are asked about them, a tool that leaves one is taken back, and a file that keeps one is not reported as done.
5. **By time** (`plan_stage`), only when asked for ("按阶段", "多加一页"): the model names the stages with first and last day; a step belongs to the stage its date lies in. One page more with a
   column for each stage, and the workbook sorted by stage. A cell that holds only things of another kind than its row is asked about once.
   Words such as finished or passed are held against the date of the step they speak of: in a stage before that date they are asked about again, and a line that stays wrong is left out and named.
6. **Workbook** (`plan_book`): a summary with one row a thing (by stages: a thing in each stage) and a tracking sheet with one row a step, tied by the name (merged cell, hidden helper columns).
   Status dropdown, live progress, next step, and under which heading of which page the thing stands. No codes or ids unless the request asks for a numbered column.

A run is 8 to 14 questions, 2 to 4 more by stages; no question is asked twice in the same words. Dates stay as the model wrote them; quarters only when the request or the memory asks for
them. Persons' names go only when the request says so ("keep the names" is not a ban), and a file that still holds one is not handed over. Any other fault: the file is there,
the report is not ok and the answer says which box to look at. A model that gives nothing usable gives no file. Without any model `plan_floor` answers the same questions by rules and the answer calls it a draft.

No score of likeness steers anything here: a page full of codes and a page a person accepted differ by two points. Look at the pages.

Demo, invented data: `python -m deck_engine.studio.plan_pack --demo -o out/plan-pack`

## Tests

`tests/test_same_format.py`, invented data only: slots, charts on two pages from one sample page, figures without evidence, long text,
room, workbook forms and merges, SQL safety, the HTTP flow, no model.
`tests/test_same_mode.py`: local vision fallback, fidelity, variations, learning into a type or style, export/install, topic grouping, needs list.
`tests/test_plan_sort.py`: what holds for any answer of the model, with two stand-in writers (`plan_writer.py`) on three plans and layouts.
`tests/test_page_flaws.py`: each flaw is found on an invented page that has it and not on the same page without it.
`tests/test_plan_pack.py`: which papers it takes, a weak model, the files of a SAME MODE run.
`tests/test_same_faults.py`: requirement gate, deck plus Excel, done only when the report is ok, repair keeps the higher score, the model sees the page picture, shape count, page count, text under 9pt.
