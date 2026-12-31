# Deck Studio

A local app on top of the engine. Say what the deck is for in your own words, drop in every file
you have (tables, reports, notes, screenshots) and, if you like, a deck whose look you want. Claude reads everything once, says what it understood
and asks a few questions with options. You answer them all at once, and the deck is built:
PowerPoint with native charts and tables, PDF, PNG. It runs on this laptop only (127.0.0.1) and
needs nothing else running: no DMS, no OpenVault.

The front page `/` takes one line and any papers and makes decks, documents, workbooks and apps in one place: docs/WORK.md.
This file is about the slide editor behind it, `/deck/`.

The editor has three tabs, picked at the top of the side bar: Deck (this app), Doc (Word and PDF
documents, `doc_studio/`) and App (small web apps, `app_studio/`). All three share the same store,
job pool, file reading, privacy masking, figure guard and review-panel shape; each has its own
folder, page and HTTP routes. See "Doc tab" and "App tab" below.

## Start it

Double-click `studio.cmd` in the repo folder, or:

```
.venv\Scripts\python.exe -m deck_engine studio --open
```

It opens http://127.0.0.1:8795/. First run of `studio.cmd` creates `.venv` and installs
`requirements.txt`. Chrome or Edge must be installed (the engine renders through it).

## The model key

The studio understands the request, writes the slides and sits the review panel when a provider is set.
The Anthropic SDK was removed: generation is OpenVault over HTTP (a role name, never a model name),
the Cursor API over HTTP when `DECK_STUDIO_CURSOR` is exactly `1`, or a key of your own:
DeepSeek, Qwen (Alibaba Model Studio) or any OpenAI-compatible endpoint (an internal gateway, a
local vLLM). The easiest way: make a text file `%USERPROFILE%\.deck-studio\.env` with one line

```
OPENVAULT_KEY=<your key>
```

or, without OpenVault, one of

```
ASCEND_API_KEY=<your key>            (Huawei Ascend Model Plaza, intranet; use this for company content)
DEEPSEEK_API_KEY=<your key>          (model deepseek-flash)
DASHSCOPE_API_KEY=<your key>         (Qwen, model qwen3.5-35b-a3b, Singapore endpoint)
```

or, for an internal or local endpoint,

```
DECK_STUDIO_LLM_BASE_URL=http://127.0.0.1:8000/v1
DECK_STUDIO_LLM_MODEL=Qwen/Qwen3.5-35B-A3B
DECK_STUDIO_LLM_KEY=<key, only if the endpoint asks for one>
```

Which one answers: `DECK_STUDIO_CURSOR=1` first, then `DECK_STUDIO_PROVIDER` (openvault, ascend,
deepseek, qwen, custom) when set, else the first configured of OpenVault, Ascend, DeepSeek, Qwen, custom.
Ascend Model Plaza: base `http://models.ascend.huawei.com/v1` (plain HTTP on the intranet, the system
proxy is skipped unless `DECK_STUDIO_LLM_PROXY=1`), key from the plaza (W3 login, group auto or
default, not max), model `deepseek-v4.1-flash`; on a timeout, 429, 5xx or "no available channel" it
retries once, then moves to `qwen4-35b-a3b` (`DECK_STUDIO_LLM_FALLBACK` changes the list) and the usage
says which model failed and why. Pictures (OCR, screenshots) go to `qwen3.8-27b`
(`DECK_STUDIO_LLM_VISION_MODEL`). Model ids must match the plaza exactly. An unknown
`DECK_STUDIO_PROVIDER` is refused with a message, never swapped for another. These providers have
no roles, so one model does all three jobs; the figure guard, governance and repair rounds are the
same for every model, so a weaker model costs repair rounds, not wrong numbers. They take
`json_object`, not `json_schema`: the schema goes into the system text and the studio validates
the answer as before. `max_tokens` is capped (32768 for DeepSeek and Qwen, 16384 for custom;
`DECK_STUDIO_LLM_MAX_TOKENS` changes it); a 400 names the setting to change.

and restart the studio. A second line `PEXELS_API_KEY=<key>` adds Pexels to the photo search
(optional). `DECK_STUDIO_ENV` names another file. The studio also reads the checkout's own `.env`
(git ignores it) and, on Windows, the environment variables saved in System Properties or with
`setx` (user first, then system), which a window or app opened before you saved them does not
see. A key already in the environment wins over all of these, so this also works for one
PowerShell window:

```
$env:OPENVAULT_KEY = "<your key>"
.venv\Scripts\python.exe -m deck_engine studio --open
```

Only these names are read from the file: OPENVAULT_KEY, OPENVAULT_URL, OPENVAULT_BASE_URL,
PEXELS_API_KEY, CURSOR_API_KEY, CURSOR_API_BASE, DECK_STUDIO_PROVIDER, DEEPSEEK_API_KEY,
DASHSCOPE_API_KEY, QWEN_API_KEY, DECK_STUDIO_LLM_BASE_URL, DECK_STUDIO_LLM_KEY,
DECK_STUDIO_LLM_MODEL, DECK_STUDIO_LLM_MAX_TOKENS, ASCEND_API_KEY, DECK_STUDIO_LLM_FALLBACK,
DECK_STUDIO_LLM_VISION_MODEL, DECK_STUDIO_LLM_PROXY. The studio never stores, logs or shows a key,
never writes one into a deck and never sends one to the browser; the model panel says only whether
a key was found and where (a file, the saved Windows variables or the environment). Never paste a
key into a chat. `DECK_STUDIO_ENV=off` reads none of these places (the tests set it).

Without a key the studio still works end to end: form-like sheets are read by rules, the questions
are a fixed set (purpose, audience, length, speaker notes), the deck lays out the data with no
storyline, and the panel review is a rules review. Nothing is invented on that path either.

### Without a model on purpose, and testing without a key

Two values of `DECK_STUDIO_PROVIDER` never come from a key or a saved setup; a person has to write them:

| Value | What runs | For |
|-------|-----------|-----|
| `none` | no model call, also when a key is there; rules read and lay out | rules only, validation, UI work |
| `mock` | recorded answers from `DECK_STUDIO_MOCK_DIR` in the wire format, through the same loop as HTTP, tool calls included; `delay_s` scripts a delay, past `DECK_STUDIO_PROVIDER_TIMEOUT` (default 900 s) it is a timeout | tests; refused in the desktop exe |

A request no fixture matches fails; with `DECK_STUDIO_MOCK_RECORD=<dir>` it is saved there first. A fixture carries a
`label`: `SIMULATED` (acted out, not checked against a model), `VERIFIED-claude-cli` or `VERIFIED-api`. The model
button says MOCK, and a deck built on recorded answers says so in its notes. The recorded session (read, write, panel
review of a fictional warehouse table) is `tests/fixtures/provider/studio-flow/`; run_flow.py there runs it. For real
answers on your own machine use `studio/cli_shim.py` (docs/HARNESS.md).

### Connect: address and key in, the rest is found (`studio/autoconnect.py`)

`POST /api/providers/{kind}/connect {base, paste, keys: {free, def, max}, proxy}` lists the models of every key, asks the chat models one
short question, checks with a random number which one really reads pictures, and gives each job a model and a chain of
models that step in. Per-task models (video, image, speech) are listed and never called. The setup is looked at again at start when it is
older than 20 hours; off the company network the last one stays. Keys live only in ~/.deck-studio/.env.

- The card has three boxes, free, default and max; one is enough. Each new key is tried first. Its group is known when the public price list
  (`/api/pricing`) shows the max group and exactly one group has just the models the key lists. Then the group decides where the key is saved, also
  when it came in another box; with no group known the box decides. More keys in one box, and `paste`, are keys without a box.
  A second key of a group is kept as a spare (`ASCEND_API_KEY`). A refused key is not saved. A saved key that works is replaced only by one typed
  into its own box. The answer's `new` says for each key its `box`, the `slot` it went to and what became of it.
- `keys` (saved as `tried`) says per key how many models it lists and `why` it does not work: with more than one key, each is asked one question by
  itself, so a key at its limit shows even when the next one answered. `PUT /api/providers/ascend/key {key: "", slot}` removes one.
- Cost: free, default, unlabelled, max last. A model only the max key opens becomes writer, fast or stand-in only when no cheaper one answered.
  Hard corrections and pictures take it when no cheaper model is of the strong kind, or can see. A choice by hand (`/pick`) always wins and stays.
- A key that is refused, has no such model or is at its limit (429) is followed by the next, and `usage.fallback_from` names it.
- What goes wrong comes back as `why: {code, zh, en}` (`autoconnect.WHY`): network, key, empty, login, busy, silent, text, full.

## The flow

1. Ask. One box: what the deck is for, to whom, what it must make them do. Add files: select all
   of them at once (tables, Word, PDF, PowerPoint, notes, pictures). For copy mode, use "Copy a
   deck's look", or click "content" on a PPTX, PDF or picture chip to make it a look to copy. Pick
   a format if you want one; pick a look (colours and type) if you want one. Ctrl+Enter starts.
2. Claude reads it once (the "understand" model). It sees the request, every table, every
   form-like sheet as a cell grid with personal values masked, and up to 8 reference slides as
   pictures, plus every document's text (masked) and up to 8 pictures from your files. It answers
   with a structured object: a short summary, the deck it would make (format, audience, language,
   length), what each file is and whether to use it (with the words it read off each picture), a
   cell-anchored mapping for form-like sheets, data to add, a search phrase for a cover photo, and
   two to five questions with options, the one it recommends marked.
3. You answer. Question cards with option pills (or "Other..."), plus "Anything else?". Under the
   understanding, pick the cover photo: the look's own, one found online for this deck, or none
   (search for another). The format and look can still change in the bar under the questions. One
   button builds.
4. The deck is built (the "write" model): Claude writes the spec with the format guide, the
   answers and the reference profile; the studio binds every figure to the data, checks layout,
   figures and personal data, and sends problems back for up to `DECK_STUDIO_REPAIRS` rounds.
5. Change it in words. The conversation keeps a box for changes to the whole deck; the deck view
   has one for this slide or the whole deck, the look picker (every pack rendered in this
   format), density and Shuffle. Every action makes a new version.
6. Sit the panel. In the deck view, "Run the panel" reads every slide and your files the way the
   audience would and returns a score out of 100, a verdict, the questions they would ask (with
   answers from your files) and fixes; "Apply the picked fixes" rewrites the deck with them.

## Formats

A format decides how the deck reads: structure, words per slide, density, length. The look
(pack) decides colours and type. Any format works in any look.

| Format | Default look | Density | Slides | Reads like |
|--------|--------------|---------|--------|------------|
| Management review | huawei-red | dense | 10 to 14 | answer first, KPIs, charts and tables on every page |
| Pitch | cinematic-blue | airy | 8 to 12 | one idea per slide, big numbers, ends on the ask |
| Business proposal | consult | standard | 10 to 14 | problem, options, scope, plan, price, next steps |
| Analytical report | research | packed | 12 to 20 | two exhibits a page with takeaways, appendix tables |
| Minimal | editorial | airy | 6 to 10 | one sentence or one number per slide |
| Progress review | consult | standard | 8 to 12 | what was done, learned, next; with a script |
| Probation defence | huawei-red | dense | 10 to 14 | verdict and results first, where the time went, gaps owned, the next 90 days with measures and dates, the support asked for |

`studio/formats.py` holds each format's guide (sent to the model) and three example slides
(fictional data, labelled) that the home page renders as previews.

## Data the studio understands

- Tidy tables: a header row and rows. A column whose filled cells are all numbers with one shared
  unit (%, RM, $, kg) becomes numeric and keeps the unit; `(300)` is -300; codes with leading
  zeros stay text. Nothing is rounded or filled in. Limits: 10,000 rows per table, 96 tables a project (raw sheets and tidy copies included),
  60 columns, 8 MB per file.
- Form-like sheets (payslips, invoices, one-page reports): detected when most headers are empty or
  labels. The raw sheet is kept as a grid with true A1 addresses (`role: raw`, never bound). A tidy
  table is read from it by label: "the first number right of NETT WAGE", resolved on each sheet,
  so a row that moves between months is still found. Sheets of one workbook that share their labels
  become one table, a row per sheet. Without a model every "label ... number" pair is read; with a
  model, Claude chooses the labels and columns, never the values (`studio/extract.py`). The Data
  tab shows each value's cell address. A mapping that finds under half its cells is dropped.
- Personal data (`studio/privacy.py`): identity, passport, tax, EPF, SOCSO, employee and account
  numbers, phones, emails, names and addresses are found by pattern or by the label next to them.
  The model and the browser see them masked. A slide that prints an identifier fails governance
  (rule `sensitive`); a name is a warn. Speaker notes are not checked.

## Reading the files with no model (`studio/ontology.py`)

Report sheets rarely start at row 1. At upload the reader looks in the first 8 rows for the real
header (three or more column names it knows, in Chinese or English: week, date, type, item,
measure, result, stage, status, hours, owner, deadline, conclusion, suggestion and others), copies
the table under canonical ASCII keys, drops total rows (Total, Subtotal and their Chinese forms) so nothing is counted twice,
and gives it a role: ledger (a work log), stats (plans and reflections per week), schedule (a
training timetable with hours), review (comments and conclusions), actions, findings, insights,
progress, agenda. The sheet it came from is kept as raw. People lists and glossaries are kept
raw and never become slides.

From the tables and the documents it also reads the person, team, mentors and period (labels such
as Name, Team, Mentor, Report period), classes each file by name first (courseware, weekly report,
minutes, review, exam, learning summary, template, award), and takes win, gap and plan lines only
from the person's own files (weekly reports, minutes, learning summaries, awards), never from
courseware. Award pictures are found by name (Best Team, Daily Star). The summary of all this goes
first in the model's prompt; with no key it drives the probation-defence writer below.

## What the document needs (`studio/needs.py`)

`usecases.json` lists, per kind of document, the sections a reader expects (what each must show, the evidence it takes:
table, chart data, list, diagram, owner and date), the pictures it needs, the data inputs, the audience, recommended packs
and the knowledge-base archetypes to pull layouts from. `needs.classify(brief, files)` picks the use case by rules (aliases in
Chinese and English, file names count) and asks the studio model only when the rules are unsure and saw some signal.
`needs.check(...)` returns `have`, `missing` (each with `ask`, one question in the user's language, `can_generate` and `how`)
and `ready`. The engine can write a diagram from text, a summary from the other sections or cited web research; it never
draws a site photo or a signature and never makes up a risk list, schedule or figure. `build.design` calls it first: when
a gap only the user can fill is open it returns the questions (`/api/projects/{id}/design` and `/build` job result
`{deck: null, needs}`) instead of a thin deck. The user answers (`needs_answers`, per section id) or says generate anyway
(`generate_anyway`); then each open gap becomes a marked placeholder slide added after the repair rounds, so a repair can never fill
it with invention, and the placeholder rule fails the deck until it is filled. `POST /api/needs`, `GET /api/needs/usecases`,
`python -m deck_engine.studio.needs check --brief "..." --files a.xlsx b.pdf`. Starter templates skip the check.

## Probation defence (`studio/defence.py`)

With the Probation defence format and files that hold at least two of a work log, plan stats, a
training schedule, review comments or insights, the deck follows the CN-EN probation template:
cover, agenda, overview (KPI strip, profile, responsibilities), work by stage, plan execution,
one page per month, training, OJT on a project, insights, recognition (award photos), strengths
and weaknesses from the person's own reflections, the open plans with measures and dates, and a
closing with three asks. Every figure is bound to rows (counts, sums, rates, group totals), so the
figure guard traces all of them. With a key, Claude starts from this draft as a reference and
improves the words; with no key, this draft is the deck. Chinese or English follows the language
choice on the start page (Auto reads the files).

## Content score (`studio/content.py`)

Layout governance measures boxes; it passed three empty slides at 92.5. The content check counts
what each slide carries: figures (KPI values, chart points, numeric cells) and facts (table rows,
points with a full sentence). It fails a content slide with none, a title that is a file name, a
deck far shorter than its format (under 60 percent of the format's minimum), a deck with no figure
although tables were uploaded, and, for the defence and proposal formats, three or more missing
sections (results, time, gaps, plan, ask for a defence). The score is 35 percent layout and 65
percent content, and any content fail caps it at 49. The report keeps `score_layout` and
`score_content`.

## Documents and pictures

Everything that is not a table is read as a file (`studio/notes.py`): Word (headings, paragraphs,
tables), PDF (text pages; pages with no text layer are kept as pictures), PowerPoint (slide text,
tables, notes), HTML (visible text), text and Markdown, and pictures (PNG, JPG, WEBP). Limits: 100
files a project, 40 MB a file, 150,000 characters a file, 12 pictures a file, 8 pictures per model
call. Claude reads the pictures in the understand call and the words it reads are kept with the
file. The deck call gets every file's text, masked, with a share of the budget each.

A figure written in a file (a date, a result, "7 of 9 plans") may be quoted exactly and the slide
names the file in its source line. Counts and rates that a table holds must still be bound to it.
Personal identifiers in the text (identity numbers, emails, phones, labelled staff or employee
numbers, 8-digit numbers with a leading zero) are masked for the model and fail a slide that
prints them. The browser sees each file's name, kind, size and what was found, never its text.

## Cover photos

- The huawei-review and huawei-red packs share the CC0 cover photo `assets/photos/parachute-sky.jpg`
  (see LICENCES.md). A deck uses it when `meta.cover_photo` is true; the studio sets that when the
  cover photo choice is "the look's own". A light photo gets the `wash` cover: a white fade on the
  text side, dark type, the accent bar, the credit at the bottom right. Drawn art on the cover or a
  split section page gives way to the photo; a real photo the spec names wins.
- Online: after the understand call the studio searches free photos for the phrase Claude gave
  (`studio/photos.py`): Wikimedia Commons files marked CC0 or public domain, landscape, at least
  1600 px wide; Pexels too when PEXELS_API_KEY is set. Thumbnails are cached in the project. The
  chosen photo is downloaded from upload.wikimedia.org, thumb.wikimedia.org or images.pexels.com only, re-encoded as
  JPEG, its tone measured (light or dark decides wash or full-bleed), and added to the cover at
  render time as a data: URI. The stored spec never carries it; the renderer still makes no
  network request. Requests carry the search words and a generic client name, nothing else.
- `DECK_STUDIO_PHOTOS=0` turns the search off.

## Review panel

`studio/panel.py` reviews a finished deck the way its audience would. The criteria depend on the
format: a probation defence is scored on Results, Effectiveness (the time spent and whether it went
to the right work), Evidence, Growth, Honesty, Plan and Story; other decks on Answer, Evidence,
Logic, Relevance, Action and Craft, each 1 to 5. The review model (default Opus 5.5, Deep) sees the
deck as text, up to 12 slide pictures, the governance report and your files (masked), and returns
a score out of 100, a verdict (pass, pass with conditions, not yet), the questions the panel would
ask with answers drawn from the files, and fixes by slide. The verdict is strict: a missing
measure, an unexplained gap or a claim with no evidence costs points. Picked fixes go back to the
write model as one change request; every figure is checked again. Without a key a rules review
scores the same criteria from the slides (figures in titles, a dated plan, owned gaps, a time
split) and lists the standard questions. The result is kept as `panel.json` in the deck version.

## House style

The studio keeps what it learns on this laptop (`studio/library.py`, in the store's `library/`):
the profile of every reference deck Claude reads (slide types, chart kinds, words per slide,
patterns, palette; no slide content, no names) and every change you ask for in words. The deck
call gets a short "house style" section: the patterns that recur across references and the changes
you keep asking for, so the next deck starts closer to what you want. No model is trained and
nothing leaves the laptop. The model panel shows what was learned, turns it off, and forgets it.

## Reference slides (copy mode)

Upload a deck or a few slides whose structure you want. PDF pages and images are read as
pictures; a PPTX gives its structure (titles, words, charts by kind, tables, pictures per slide)
and pictures of its slides: through PowerPoint on Windows, else through LibreOffice on any system
when it is installed (`DECK_STUDIO_PPT_RENDER=0` turns both off). LibreOffice substitutes fonts the
deck names but the computer lacks, so its pictures are close, not PowerPoint's own. Claude returns the slide types to mirror (mapped to engine layouts), chart kinds,
density, title style and palette. The deck takes the structure and, when no look was picked, the
main colour as its accent. Logos, wordmarks and company names are never copied. References stay in
the project folder, never in the repo.

## Rebuild and compare a reference deck (`studio/learn.py`)

"Compare" on a PowerPoint reference (or `python -m deck_engine rebuild deck.pptx -o out/learn/x`)
rebuilds the deck with the engine only, no model, and puts each original slide next to its rebuild.

- Reading: every shape with its box on the 1920x1080 frame (group transforms applied), the words
  with their sizes and colours, tables cell by cell (a merged title row becomes the table title, a
  form's blank rows are kept), charts with their data, pictures, lines and connectors. The title
  comes from the title placeholder, a top text box, the largest title-sized text, or the layout's
  own text box. Page numbers, security labels and classification lines are chrome, not content.
- Slide types: cover, agenda (numbered rows, with the current section of a divider), section,
  table, chart, cards (3 to 4 boxes side by side), text, picture, drawing (lines and connectors),
  closing.
- Rebuild: tables and charts stay native. Text becomes lists, cards or a layers diagram (rows of
  short boxes with a label column). The layout keeps the original's arrangement: one above another
  (stack), side by side with the original widths (split, columns), or columns of stacks (panels).
  The person's own pictures (6 percent of the page or more) come over as pictures; logos and icons
  do not. A drawing comes over as a picture cut from the original slide. Accent: the colour the
  titles are set in, else the commonest strong colour; pack: huawei-review for a red brand, else
  consult; density: packed when the original runs over 120 words a content slide.
- Repair: the rebuilt deck is checked once; a slide that overflows, runs off the slide or drops
  under the 14px floor is split into two ("(continued)"), so the rebuild ships with governance as
  strict as ever.
- Scores per slide, 0 to 100: layout (where the ink is, on a 48x27 grid with one cell of slack),
  structure (tables, charts, pictures and text kept), words (the original's words on the rebuild,
  across its parts), colour (the two pictures' colour histograms); overall is 35/25/25/15.
- Output: `original/NN.png`, `rebuilt/` (PNG, PPTX), `spec.json`, `report.json`, `report.html` (one
  self-contained page, original against rebuilt), `deck.json` (the structure, no words).

Measured on five real decks (Dec 2026): a probation review template 79.5, a monthly meeting 76.8,
a technical review 68.5, a training deck 73.4, a dense sales guide 72.0 overall; slides that still
fail governance after the repair: 2 of 10 (the template's own "XXX" placeholders), 0 of 35, 1 of 30,
1 of 11 and 8 of 20.

## Skills: share a deck's structure

"Save as skill" in the compare view (or `learn ... --skill skills/name`) writes a folder with
`SKILL.md` (how to use it with deck-engine), `patterns.json` (per slide: type, element boxes as
fractions of the page, type sizes, table and chart shapes, measured ink, margins, bands, palette)
and `style.json` (pack, accent, palette, fonts, language). A skill carries no words, no numbers and
no pictures: `learn.check_skill` refuses any text in its JSON that is not a slide type, a pack, a
colour or a font, and any picture. Settings lists the skills on this computer, downloads one as a
zip to share, and adds one a colleague shared (checked the same way before it is kept). Every
rebuilt reference and every saved or added skill joins the house style the deck call reads.
Skills live in the store (`skills/`), never in the repo.

## Models

The model chip at the bottom of the side bar opens the picker. Three roles, each with a model and an
effort (Light, Balanced, Deep, Max):

| Role | Default OpenVault role | What it does |
|------|---------|--------------|
| Understand | ontology, Light | reads the request, data and references once; asks the questions |
| Write | reason, Deep | writes and repairs the slides |
| Review | summarize, Deep | the panel that grills the finished deck |

The choice is stored in `settings.json` in the store (OpenVault role names and efforts only).

| Variable | Default | What it does |
|----------|---------|--------------|
| `OPENVAULT_KEY` | none | OpenVault key; without a provider the studio runs on rules |
| `OPENVAULT_URL` | `http://127.0.0.1:5000` | OpenVault base; used when `OPENVAULT_KEY` is set |
| `DECK_STUDIO_CURSOR` | off | exact digit `1` selects the Cursor API over HTTP |
| `DECK_STUDIO_PROVIDER` | first configured | openvault, deepseek, qwen or custom |
| `ASCEND_API_KEY` | none | Ascend Model Plaza key (intranet; the colleague default) |
| `DECK_STUDIO_LLM_FALLBACK` | preset | comma list of models tried after the main one |
| `DECK_STUDIO_LLM_VISION_MODEL` | preset | model that reads pictures |
| `DECK_STUDIO_LLM_PROXY` | preset | `1` uses the system proxy, `0` skips it |
| `DEEPSEEK_API_KEY` | none | DeepSeek key (`https://api.deepseek.com`, model `deepseek-flash`) |
| `DASHSCOPE_API_KEY` | none | Qwen key (Model Studio Singapore, model `qwen3.5-35b-a3b`); `QWEN_API_KEY` also works |
| `DECK_STUDIO_LLM_BASE_URL` | preset | base URL for custom, or to move DeepSeek/Qwen (e.g. the Beijing region) |
| `DECK_STUDIO_LLM_MODEL` | preset | model id for DeepSeek, Qwen or custom |
| `DECK_STUDIO_LLM_KEY` | none | key for a custom endpoint, if it asks for one |
| `DECK_STUDIO_LLM_MAX_TOKENS` | 32768 / 16384 | output cap for DeepSeek, Qwen / custom |
| `CURSOR_API_KEY` | none | Cursor key, used when `DECK_STUDIO_CURSOR` is `1` |
| `DECK_STUDIO_ENV` | `%USERPROFILE%\.deck-studio\.env` | the private file the key is read from |
| `PEXELS_API_KEY` | none | adds Pexels to the photo search |
| `DECK_STUDIO_PHOTOS` | `1` | `0` turns the online photo search off |
| `DECK_STUDIO_REVIEW_MODEL` / `_EFFORT` | `summarize` / `high` | default review OpenVault role |
| `DECK_STUDIO_UNDERSTAND_MODEL` / `_EFFORT` | `ontology` / `low` | default understand OpenVault role |
| `DECK_STUDIO_MODEL` / `DECK_STUDIO_EFFORT` | `reason` / `high` | default write OpenVault role |
| `DECK_STUDIO_OUTLINE_EFFORT` | `medium` | effort for the optional storyline call |
| `DECK_STUDIO_REPAIRS` | `2` | repair rounds when the checker finds problems |
| `DECK_STUDIO_STORE` | `%USERPROFILE%\.deck-studio` | where projects and decks are kept |
| `DECK_STUDIO_WORKERS` | `2` | jobs at a time (one browser renders at a time) |
| `DECK_STUDIO_PREWARM` | `1` | render the format previews at start-up |
| `DECK_STUDIO_PPT_RENDER` | `1` | picture PPTX references through PowerPoint (Windows) |

## How numbers stay right

- Every table is a dataset the spec binds by name. Claude binds charts, tables and KPIs to
  datasets and writes figures in text as references (`{{name.column}}`), so those numbers are
  copied from rows by the engine. A table read from form-like sheets is a dataset like any other.
- Totals, shares and rankings are derived datasets the engine computes from the full rows, the
  same transform as `sources.py`. Claude sees at most 300 rows of a table; the engine always works
  on all of them.
- The figure guard (`studio/trace.py`) traces every number left on every slide to a cell or a
  plain derivation of cells, at the precision shown. An untraced figure is a fail (rule
  `untraced`) and goes back to Claude. A deck that still has fails is marked draft.
- Typed rows, files, DMS tables and URLs in a model-written spec are refused.

## Doc tab

**Same format (`doc_studio/like.py`).** A finished .docx is cut into sections and slots (values, paragraphs, action tables, one-table
forms) with no model. For a new record the model collects decisions, actions, open points and facts with their line numbers, then fills
the slots. Code proves it: a figure must stand in the cited lines, an owner must be named in the material, a line without a
source is taken off, an unknown is written as "to confirm", a decision or action left out is asked for once more and then
reported, and every approved line must stand in the finished file word for word. `skills/minutes.md` holds the minutes rules. Samples stay in
STORE/docs/samples on this computer. Pictures, comments and the author of the sample are not carried. `POST /api/doc/samples`,
`POST /api/doc/projects/{pid}/like`. tests/test_doc_like.py.

`doc_studio/`, at http://127.0.0.1:8795/doc/. Same flow as decks: one box for your words and every
file, Claude reads them once and asks a few questions, the document is written, checked and laid
out, you ask for changes in words, and a review panel scores it. The output is a Word file with real
styles and a PDF, through the engine's document path (`docs.build_html`, Chrome PDF,
`docx_out.build`).

- Formats (`doc_studio/formats.py`): learning summary report (学习总结报告, pack report-blue), weekly
  report (周报, memo), meeting minutes (会议纪要, memo), probation self-review (memo). Each has its
  sections in order, what each must hold, and a length. Any doc pack (memo, report-blue,
  gov-official) can be picked as the look, before or after.
- Language: Chinese or English, picked on the home page or guessed from your words. Chinese
  documents use the East Asian fonts the packs name; English documents drop the packs' Chinese
  heading numbering.
- With a key: the understand call is structured (format, language, audience, period, questions);
  the write call gets the engine's doc skill pack plus the format's outline and returns a doc spec.
  Every figure must trace to a table or a file (studio/trace.py, a fail otherwise) and no personal
  identifier may be printed; problems go back to Claude for DECK_STUDIO_REPAIRS rounds.
- Without a key (`doc_studio/compose.py`): the lines of your files are sorted into the format's
  sections by headings and keywords, in their own words. Lists stay lists, "a | b" rows become
  tables, minutes get a details table and an actions table (action, owner, due), uploaded tables
  are shown as tables. Identifiers are removed, not masked. Nothing is translated or added.
- Review panel: the format's readers (a supervisor, a meeting chair, a probation panel), criteria
  per format, fixes tied to a section. Without a key a rules review checks the sections the format
  needs and whether they hold figures, dates and owners.
- `doc_studio/examples/`: one fictional doc spec per format (the previews on the home page), sample
  inputs, and `STYLE.md`, the structure learned from the reference reports (never their content).

## App tab

`app_studio/`, at http://127.0.0.1:8795/app/. Same flow again; the output is a small static web
app (HTML, CSS, JS) shown live in a sandboxed frame and downloaded as a zip that works offline.
Kinds: dashboard, tracker, handbook, quiz.

- The model is a Cursor cloud agent, through the Cursor Cloud Agents API v1
  (`app_studio/cursor.py`, as documented at docs.grok.com/build/agents-window/cloud-agent/api/;
  cursor.com/docs redirects there): base https://api.cursor.com/v1, `Authorization: Bearer <key>`,
  `POST /v1/agents` with a prompt and no repository (a no-repo agent; the key's account must allow
  it), `GET /v1/agents/{id}/runs/{runId}` polled until FINISHED (its `result` is the reply),
  `POST /v1/agents/{id}/runs` for a follow-up (409 agent_busy is waited out), and
  `GET /v1/agents/{id}/artifacts` with `/artifacts/download` (a presigned storage URL, fetched only
  from the documented host) when the reply does not carry the files. 429 is retried after
  Retry-After.
- The key is `CURSOR_API_KEY`, found the same way as OPENVAULT_KEY (environment,
  `%USERPROFILE%\.deck-studio\.env`, the checkout's `.env`, saved Windows variables). It is sent to
  api.cursor.com only and never stored, logged or shown.
- Variables: `APP_STUDIO_CURSOR_MODEL` (a model id from `GET /v1/models`; default: the account's
  default), `APP_STUDIO_TIMEOUT` (seconds a run may take, default 1200), `APP_STUDIO_POLL` (seconds
  between polls, default 3), `APP_STUDIO_CURSOR_BASE` (the API base, for a proxy).
- One agent per project: the understand run reads the request, the tables and the files (masked)
  and asks the questions; the build and every change are follow-up runs on the same agent. A new
  agent (the old one gone) gets the whole context again. The panel is a fresh agent.
- The data contract: the studio, never the model, writes `data.js`
  (`window.APP_DATA = {title, kind, lang, summary, id, sources, tables, docs, qa}`) from your files,
  with personal identifiers removed. The agent gets its shape and first rows and writes an app that
  reads it; it replies with `{"files": [{path, content}]}`.
- Governance (`app_studio/check.py`): index.html loads data.js; no external URL, no fetch,
  XMLHttpRequest, WebSocket, EventSource, sendBeacon or import(); allowed file types only; at most
  40 files and 2 MB; no identifier in any file; every figure typed into a page traces to the data;
  lang, title and viewport. Then the app is opened in headless Chrome from disk with the network
  blocked and every tab clicked: a script error, a blocked request or an empty first screen is a
  fail. Fails go back to the agent for DECK_STUDIO_REPAIRS rounds; an app that still fails is a
  draft. The score is 100 minus 25 per fail and 6 per warning, as for decks.
- The preview serves the app's files with `Content-Security-Policy: default-src 'none'; script-src
  'self'; connect-src 'none'; sandbox allow-scripts` (and the frame is sandboxed), so an app can
  not reach the network or the studio.
- Without a key (or when Cursor cannot answer): the template app (`app_studio/assets/template/`)
  shows the same data.js: overview figures and a bar chart computed from the rows, a searchable,
  sortable table with a status filter (a tracker adds items, kept in the browser), searchable
  sections from your documents, and flashcards from `Q:` / `A:` (问： / 答：) lines. The kind can be
  switched after the build. Changes in words and applying panel fixes need the key.
- `app_studio/examples/`: fictional inputs for each kind and `STYLE.md`, the rules every app follows.

## Files

```
deck_engine/studio/
  app.py         FastAPI app: projects, files, start/understand/build/panel jobs, photos, settings
  understand.py  the one-glance call (structured output) and its rules-only fallback
  formats.py     the seven formats: guide, length, density, example slides
  notes.py       documents and pictures: read to text, pictures kept for the model
  photos.py      free cover photos: search, download, tone, apply at render time
  panel.py       the review panel (model or rules) and its fixes
  library.py     the house style learned from references and change requests
  extract.py     tidy tables from form-like sheets, cell by cell
  privacy.py     personal data: find, mask, check slides
  refs.py        reference slides: PPTX facts and pictures, PDF pages, images
  build.py       write, bind, check, repair; the no-model path through compose.py
  model.py       env keys and roles; HTTP via provider.py (OpenVault or Cursor)
  provider.py    OpenVault or Cursor HTTP: role name, never a model name
  data.py        uploads and pastes to datasets; the data section of the prompt
  trace.py       the figure guard
  editor.py      the editor's patch mechanism: apply, check, geometry, the chat prompt
  static/        index.html, studio.css, studio.js, workbench.js, editor.js, editor.css (no framework, no build step)

doc_studio/                 the Doc tab; imports deck_engine/studio, never the other way round
  router.py      FastAPI router mounted by studio/app.py: /doc/ and /api/doc/...
  formats.py     the four formats: sections, keywords, what each must hold, default pack
  work.py        understand, write, check (figures, identifiers), repair; rules without a key
  compose.py     the no-key composer: file lines sorted into the format's sections
  panel.py       the review panel per format (model or rules)
  static/        index.html, doc.css, doc.js
  examples/      fictional doc specs per format, sample inputs, STYLE.md

app_studio/                 the App tab
  router.py      FastAPI router: /app/ and /api/app/..., the sandboxed preview, the zip
  cursor.py      the Cursor Cloud Agents API v1 client
  work.py        understand, build, repair and revise through a Cursor agent; template without a key
  template.py    data.js from the files (identifiers removed) and the template app
  check.py       governance: static rules and a locked headless run
  panel.py       the review panel (fresh Cursor agent or rules)
  formats.py     the four kinds
  assets/        template/ (index.html, app.css, app.js)
  static/        index.html, appstudio.css, appstudio.js
  examples/      fictional inputs, STYLE.md
```

The page loads Inter from this server (`/static/inter.woff2`) and falls back to system serif and sans.

A project folder holds `project.json` (request, understanding, answers, style, photo choice),
`data/<name>.json`, `refs/<id>/` (source, pages, meta), `notes/<id>/` (text, pictures, meta),
`photos/` (thumbnails and the chosen photo) and one folder per deck version: `spec.json`,
`bound.json`, `report.json`, `meta.json` (model, tokens, repair rounds), `panel.json`,
`slides/NN.png`, `contact.png`, `deck.pptx`, `deck.pdf`. The store also holds `settings.json` and
`library/`. Doc projects live under `docs/<id>/` (versions hold `doc.docx`, `doc.pdf`, `doc.html`,
`pages/NN.png`) and app projects under `apps/<id>/` (`project.json` keeps the Cursor agent id;
versions hold `site/`, `data.json`, `report.json`, `shot.png`, `app.zip`).

## Model calls

One HTTP request per step (the Anthropic SDK was removed):

- OpenVault: `POST /v1/chat/completions` with `role` (ontology / reason / summarize), never a
  model name, `service_id` deck-studio;
- Cursor: the same path on the Cursor API when `DECK_STUDIO_CURSOR` is exactly `1`;
- understand: `response_format` is a JSON schema (`understand.SCHEMA`);
- write and repair: the engine's skill pack as the system prompt;
- every API error becomes one plain message in the job's stage list. No stack trace.

## Verify a change

1. `.venv\Scripts\python.exe -m pytest tests -q` (test_studio, test_studio_understand and
   test_studio_files: parsing, form sheets, personal data, formats, the questions with rules and a
   stand-in model, reference slides, documents and pictures, cover photos, the house style, the
   review panel, the key file, the guard, the repair loop and the HTTP flows down to a PPTX file),
   test_doc_studio (formats, the no-key composer, identifiers, the stand-in model's repair round,
   the HTTP flow down to Word and PDF) and test_app_studio (the Cursor client against a mocked
   transport, data.js, the checks and the locked run, a stand-in agent's repair round, the HTTP
   flow down to the zip).
2. Start the studio, ask for a deck on a real table, answer, read every slide.
3. Open the PowerPoint file in PowerPoint and compare with the slide PNGs.
4. Doc tab: build each format from the sample inputs, open the Word file in Word and compare with
   the PDF. App tab: build each kind, click through the preview at laptop and phone width, unzip
   the download and open index.html from disk.

## Editor parity with PowerPoint (audit, Dec 2026)

What the deck view had when this audit was written, against PowerPoint. "KB slide" means a slide on
a KB template (layout `canvas`, free boxes); every other slide is laid out by the engine.

| Area | Had | Lacked |
|------|-----|--------|
| Selection | one box at a time, KB slides only, in Arrange mode | multi-select, box (marquee) select, select on laid-out slides |
| Align, distribute | none | align left, centre, right, top, middle, bottom; distribute |
| Z-order, group | none | bring forward or back, to front or back; group and ungroup |
| Copy, paste, duplicate | Duplicate in the Arrange panel | clipboard, paste on another slide, Ctrl+D |
| Undo, redo | Arrange-only undo, no redo; whole versions as a coarse undo | one deep undo and redo for every edit, AI edits included |
| Shortcuts | Left and Right change slide | Ctrl+C, V, D, Z, Y, G, S, A; arrows nudge, Shift+arrows; Delete; Esc |
| Snapping, guides | none | snap to slide edges, centre and other boxes, with guide lines |
| Text format | size, colour, bold, align (KB slides); words of laid-out slides in a form | font, italic, underline, bullets, line spacing, vertical align |
| Insert | text box, picture (KB slides) | shapes (rectangle, rounded, ellipse), table, chart |
| Chart data | none in the UI (spec JSON download only) | edit categories and values in place |
| Slide sorter | film strip, select only | reorder by drag, duplicate, delete, new slide |
| Slide show | none | full screen with transitions and click-by-click animation, presenter view |
| Zoom, rulers | fit to width | zoom in and out, rulers |
| Theme, pack | Look grid, density, shuffle, best of 4 | (had it) |
| Animations | none | entrance, emphasis, exit per element; order, delay, duration, trigger; native PPTX |
| Transitions | `style.transition` morph or fade in the spec and PPTX, no UI, no preview | per slide fade, push, wipe, morph with live preview |
| Export | PPTX, PDF, contact sheet, spec JSON | (had it) |
| Code | spec.json download | edit a slide's JSON in the app, checked before it applies |
| Chat | "Ask for a change": the model rewrites the deck as a new version | AI edits as the same patch as hand edits, with undo |

## The editor (deck view)

The deck view edits the slide in place, the way PowerPoint does. Files: `static/editor.js` and
`static/editor.css` (loaded after `studio.js` and `workbench.js`; no framework, no build step, no CDN).

- One mechanism for change. Every edit (drag, type, align, animate, the Code pane, the AI chat) is a
  JSON patch (RFC 6902) on the version's `spec.json`. The browser applies it to its own copy at once
  and keeps the inverse, so undo and redo go back 300 steps, AI edits included. Edits are saved
  through `POST /api/decks/{id}/patch` (autosave after a pause, or Ctrl+S): the same binding, figure
  guard and governance as every build, then a new version. The status beside the ribbon tabs says
  unsaved, saving, saved or not saved (with the reason).
- Free layout. A slide laid out by the engine shows its render with the title, key message and each
  block selectable (animate them, edit the words, copy a block). Home > Free layout turns it into
  boxes at the places they render: text boxes for the title and message, a box per block (charts and
  tables stay native), the source line. KB template slides are free already. On a free slide every
  box is live: text, shapes and pictures are drawn by the browser; a chart or table box shows its
  last render until the save draws it again.
- Editing: click, Shift or Ctrl+click, drag on empty space to box-select; groups select together.
  Move and resize (eight handles, Shift keeps the shape or the line) with snapping to the slide edges
  and centre and to other boxes, shown as guide lines (Alt moves freely). Align (to the slide for one
  box), distribute, to front, forward, backward, to back, group and ungroup, copy, cut and paste
  between slides, duplicate, delete, nudge. Double-click a text box to type in place. Right-click for
  the menu. Zoom (Ctrl+wheel, Ctrl+plus and minus, View tab), rulers, snap on or off.
- Insert: text box, rectangle, rounded rectangle, ellipse, picture (own, up to 4 MB), table and chart.
  A new table or chart is bound to the first uploaded table when there is one (numbers from rows); a
  typed one is checked by the figure guard like any typed figure.
- Panes (right dock): Format (position and size in px, text: font, size, colour, bold, italic,
  underline, bullets, alignment, line spacing; fill, see-through, line, shape; corner, shadow; chart
  data: the bound table and columns, or typed values), Motion (the animation list in play order:
  effect, trigger, direction, duration, delay, reorder, remove; the transition), Notes (speaker
  notes, shown in presenter view and written into PowerPoint), Code (the slide's JSON, checked as you
  type through `POST /check`, applied as one undo step), plus Review and Templates as before.
- Motion: per element entrance (appear, fade, fly in, wipe, zoom), emphasis (pulse, grow, spin) and
  exit (fade, fly, zoom out), on click, with previous or after previous, with delay and duration;
  per slide transitions fade, push, wipe (direction, duration) and morph (parts with the same name
  move between slides: titles, free boxes by id, blocks with a `morph` id). All are previewed with
  the Web Animations API and written into PowerPoint natively (`deck_engine/motion.py`: p:timing,
  p:transition). LibreOffice reads them too.
- Slide Show tab: from the beginning or this slide, full screen; click, Space or Right steps through
  the animations, then the next slide with its transition; Left goes back; Esc ends. Presenter view
  (or P during the show) opens a window with the notes, the next slide, a clock and clicks left.
- Slides: drag thumbnails to reorder; right-click for new, duplicate, delete, move. Thumbnails show a
  grey mark for a transition and a blue dot for animations.
- AI: "Ask AI" (Format pane, or Home > Ask AI) sends the words to `POST /api/decks/{id}/chat`, which
  returns ops only; the editor applies them like a hand edit (Ctrl+Z takes them back) and saves them
  through `/patch`. With no key the box says so.
- Keys: Ctrl+Z, Ctrl+Y (or Ctrl+Shift+Z), Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+D, Ctrl+G, Ctrl+Shift+G,
  Ctrl+A, Ctrl+S, Delete, arrows (1 px), Shift+arrows (10 px), Page Up and Down, Esc, F5 (Shift+F5
  from this slide).

Spec fields the editor writes (all checked by `schema.validate`): free boxes take `fill`,
`line_color`, `line_w`, `dash`, `radius`, `shape` rect|round|ellipse, `shadow`, `opacity`, `italic`,
`underline`, `font` (sans, serif, arial, yahei, georgia, mono), `line` (spacing), `bullets`, `valign`,
`id`, `group`; slides take `transition` and `animations` (see `deck_engine/motion.py`). The figure
guard reads a free box's words and chart points, never its place, size or motion timings.

Not done yet: rotation, connectors and arrows, crop of pictures, text with mixed formats inside one
box (one style per box; ==accent== and **bold** marks work), rich tables edited cell by cell on the
slide, a grid slide sorter view, motion paths, animation by paragraph, sound. Groups are an editor
idea: PowerPoint gets the shapes, not a group shape.

## HTTP additions (editor)

| Call | What it does |
|------|--------------|
| `GET /api/decks/{id}/spec` | the editor's working copy: `spec`, `geometry` (title, message and block boxes per slide, px on 1920x1080, no browser), `bound` (the words as bound) |
| `POST /api/decks/{id}/check {ops}` | would these ops make a valid deck: `{ok, errors}`; nothing is written |
| `POST /api/decks/{id}/patch {ops, label}` | apply a JSON patch to the spec; 422 with the schema's words, else a job that binds, checks and renders a new version (`kind: patch`) |
| `POST /api/decks/{id}/chat {instruction, slide}` | words in, `{ops, say, errors}` out (one repair round); applies nothing; 409 with no model key |

## HTTP additions (0.5.0)

| Call | What it does |
|------|--------------|
| `GET /api/templates` | the gallery: id, department, name, blurb, slide count, pack, dataset labels, titles |
| `POST /api/templates/{id} {generate}` | a new project from the template; with `generate` the deck job starts at once (no model) |
| `GET /api/template-preview/{id}.png` | the template's answer slide, rendered once and kept |
| `POST /api/projects/{id}/design {best_of, mode}` | `mode: "layout"` lays out with no model call even with a key |
| `GET /api/decks/{id}/text/{n}` | the editable words on slide n (0-based): path, where, value |
| `POST /api/decks/{id}/edit {slide, edits: [{path, value}]}` | saves the edits as a new version, no model |

A storyline row from a template carries `ref` (the template slide it came from). Reordering, cutting
and rewording keep it; a row the user adds gets a section page, or, when its evidence names a table,
that table laid out with no model.

## HTTP additions (0.7.0)

| Call | What it does |
|------|--------------|
| `POST /api/projects/{id}/refs/{rid}/learn` | rebuild and compare a PPTX reference (job: read, render, compare) |
| `GET /api/projects/{id}/refs/{rid}/learn` | the report: per slide archetype, scores, notes, governance |
| `GET /api/projects/{id}/refs/{rid}/learn/report.html` | the self-contained side-by-side page |
| `GET /api/projects/{id}/refs/{rid}/learn/{original,rebuilt}/{n}.png` | one picture |
| `POST /api/projects/{id}/refs/{rid}/learn/skill {name}` | save the structure as a skill (checked) |
| `GET /api/skills`, `GET /api/skills/{name}.zip`, `POST /api/skills?filename=x.zip` | list, share, add a shared skill |

## Language

One rule, `static/lang.js` (`dsLang()`), loaded first on every page: the choice in `ds-lang`, else English in an English browser, else Chinese.
The front page, Media and Project carry both languages in their scripts. Deck, Doc, App and the server lines of the workbook page are written in
English and shown in Chinese by `static/zh.js`: `T` for exact words, `P` for words with a value (`{#0}` a number, `{0}` anything, `{*0}` looked up
itself, `{!0}` the same and required). The scripts never read a shown text back, so nothing depends on the language.
- A new label needs a line in `zh.js`; tests/test_studio_zh.py names the ones that have none.
- Words of the user or of a model get `"data-raw": true` on the smallest element that holds them; `"data-ui": true` inside it turns the table on again.
