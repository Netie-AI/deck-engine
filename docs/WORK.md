# The front page: say it in a line, drop the papers

Page `/` (`studio/static/work.html`, `work.css`, `work.js`), API `/api/work/...` (`studio/work/router.py`), logic `studio/work/`.
Decks, documents, workbooks, small apps, posters and short films are six outputs of one place. The editors are for work by hand: slides
`/deck/`, documents `/doc/`, workbooks `/doc/workbook/`, apps `/app/`, posters and video `/media/`. `/cases/` checks review papers
line by line and is reached from Projects. `/same/` and `/claw/` lead to the front page.

## One shell

`static/shell.js` and `shell.css` draw the left side of every page: New chat, Projects, Results, then More (examples, skills,
memory, knowledge, editors). Knowledge lives on the Projects page. Opening a file or a result opens the editor with the chat beside it.
A keyword in the box (知识, 用量, 打开文件直接改, 做海报, 改表格) goes to that place. Then what the page lists, then a foot with what runs now
and a menu for language and look. Under 900 px the side is a drawer behind one button.

- A new page is one line in `NAV` or `MORE` and an empty `<nav class="engines"></nav>` in its HTML. No page writes its own navigation.
- No numbers and no number keys in the navigation: they said nothing about where to go.
- Start is always the box on the front page. A result opens its own editor with "Fine-tune"; nobody has to know the editors to make a file.
- The Deck, Doc and App editors were written in English. `static/zh.js` holds their labels in Chinese; only a whole label is replaced,
  never somebody's content. A label without a line there stays English.

- What was used stands under each result in one line and on `/#/usage` (menu "..."): docs/SPEND.md.

## The first minute: the keys

The home page puts the input and the example cards first. While no model is connected it then shows `static/connect.js` `keyCard()`, the same three boxes (free,
default, max) as `/#/connect`, compact, below the examples: one is enough; a paste moves on to the next empty box, the button or Enter starts. Under each box stands whether its key works.
Once connected the card folds to a chip that opens the same panel.
It shows the search (`GET /api/providers/progress`, card of live.js), then who writes, corrects and reads pictures, and lets the person choose the
writer (`POST /api/providers/{kind}/pick`). The words for each trouble are `autoconnect.WHY`, Chinese and English. Everything else on that page is under More.

## How things hang together

| Thing | What it is | Where it is kept |
|---|---|---|
| Chat | one line of talk; can produce any number of files, each change is a new version with its `parent` | `chats/<id>.json` |
| Project | the papers of one matter, its chats, results and memory | `STORE/same/projects/<id>/` |
| Loose chat | a chat outside a project; it has a hidden project of its own and can be moved into a real one with everything | `project.json` with `"loose": true` |
| Memory | typed local store (user, project, session); the old two shelves still read through `work/memory.py`. Map at `/memory/` (docs/MEMORY.md) | `STORE/memory/memory.sqlite` |
| Knowledge | how things are done, for every project (docs/KNOWLEDGE.md); a question about "how" is answered from it, a file names what it took | `STORE/knowledge/` |
| Skill | how one kind of file is made: pages, questions, rules (docs/SKILLS-CONNECTORS.md) | `skills_builtin/`, `STORE/skillbook/` |
| Template | a finished file whose format is used again (docs/SAME-FORMAT.md) | `STORE/same/samples/` |

Nothing that looks like a key, a password or an ID number is remembered (`memory.SECRET`).

## One message, step by step

1. `brief.rules`: the first thing named is the thing ("an ERP for orders and purchasing" is the ERP app); a kind of work found only among its parts does not decide. Every
   example is checked in tests/test_tiles.py. `brief.intent`: make, change or ask. A question is answered from the facts with its sources. Every result and every answer lists the memories, papers and samples it used; each can be opened or left out, and leaving one out makes it again without that one.
2. `brief.rules` reads the format, a sample, a skill and a matching project off the words and file names; `brief.understand`
   lets the model correct that. The result is the plan card; every line of it can be changed, no question has to be answered.
   A review, a probation or a site survey is offered a project of its own; so is anything whose names match a project.
3. `desk.go` makes the file: `_deck` (page by page or in the format of a sample), `_doc` (doc studio, pack `memo-red`), `workbook`, `_app`; `lanes.py` calls the two
   makers that have a studio of their own:
   - a workbook over data tables goes through the workbook lane (docs/WORKBOOK.md): its questions stand on the plan card with the
     default picked, the result links its dashboard. A list out of papers (risks, actions) stays with `workbook.py`.
   - a poster (docs/MEDIA-ENGINE.md) needs no papers. Only the person's words go on it, and nothing is paid from a chat.
   - a film (docs/VID-ENGINE.md) needs none either: one line is one shot. The card holds the lines; with a line or two and a model, the model cuts them into shots.
   - a picture or a voice line is not made in a talk: the answer opens its page with the words filled in (`brief.media`).
4. `desk.change`: a visual by its name, delete, split, add, rewrite, another look; or `swap` by a click. A poster: "title: ...", a colour, a size, "make it move". A film: "line 2 to ...", "add a line: ...", a size, a look, the music.

When the model does not answer, the reading by rules stands and the card says so; the message is not lost.

## Facts first (`same.read_facts`)

- Papers become numbered facts, once per project. New papers only add facts.
- Every table of figures, small ones too (`crunch.data`), goes into a local SQLite file; the model writes SELECT statements and the
  answers become facts of type `data` as they are, so a page can draw them.
- `deck_like.derive`: the model names a sum, code works it out. Only figures of the named facts may stand in it, and the way it was
  worked out is part of the fact (type `sum`).

## The page writer (`studio/pagewise.py`)

plan -> `gather` (pages with little to say share one) -> write each page side by side, told only the forms that fit what it shows ->
`prove` (an unproved figure takes its item out) -> `once` (nothing twice, a total leaves its parts, two values are tiles, close values
are dots) -> one more round for a page that is half empty -> `arrange`, `visuals.vary`, governance, repair.

A small model gets short questions, so the same harness works with it. Test loop: ten messy cases with a weak stand-in model, every
page looked at. What that showed is in the rules above.

## Visuals (`deck_engine/visuals.py`)

A block is read into its matter (numbers with labels, or worded items); every form that can carry that matter is made from it.
Nothing is rounded, dropped or added, so a swap needs no model. 16 families (trend, compare, share, change, target, relation, schedule,
process, roles, decision, structure, cause, versus, points, figures, detail), about 50 forms. Forms marked auto may be chosen by
`vary`; the others are only offered, because they change the claim a little. To add one: draw it in `charts_more.py` or
`diagrams_more.py`, add it to FORMS or FIXED, SHAPES and PER_FAMILY, and to `forms` and `make`.
In a deck made in the format of a sample the engine's drawings are copied in natively (`studio/graft.py`) and can be swapped too.

## Examples

`studio/work/demos/<id>/`: `demo.json` (words to type, answers, what to say next) and `files/`, all invented. They are the tiles of the
front page, the cases of the guide and the demo script (`python docs/guide/build.py`).

## First steps (`static/guide.js`, `guide.json`, `work/guide.py`)

Six levels on the real buttons: a light on one control, one line beside it, and the step ends when the thing has happened (`done`), never by a
"next". The levels are data. A control is found by `data-guide` (one of many: `data-id`), so a new or moved button keeps its name; tests/test_guide.py
looks up every name and every quoted word and plays all levels on a laptop, a phone and in English.

- Offered once on an empty studio, then only as "First steps 2/6" in the foot of the side. Kept: level ids and dates in `STORE/guide.json`.
- Four levels need no model (the finished example, changes by rules). The other two stop at the plan without one and are marked "later", not done.
- Work that takes minutes is parked: he goes on with another level and is called back. A failed step goes back to where it can be tried again.
- `#/first` lists the levels. The "?" beside Projects and My templates is the same thing in two sentences.
- The papers of an example are indexed by rules (`same.add_file(think=False)`): a click on an example asks no model.

## Not covered

MCP over stdio and OAuth sign-in; tables inside pictures; a sample that is a PDF. Documents have no native Word charts.
