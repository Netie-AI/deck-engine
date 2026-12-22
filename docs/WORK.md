# The front page: say it in a line, drop the papers

Page `/` (`studio/static/work.html`, `work.css`, `work.js`), API `/api/work/...` (`studio/work/router.py`), logic `studio/work/`.
Decks, documents, workbooks and small apps are four outputs of one place. The slide editor lives at `/deck/`, project decks
at `/cases/`, the older Doc and App pages at `/doc/` and `/app/`, workbooks proved cell by cell at `/doc/workbook/` (docs/WORKBOOK.md); `/same/` and `/claw/` lead to the front page.

## How things hang together

| Thing | What it is | Where it is kept |
|---|---|---|
| Chat | one line of talk; can produce any number of files, each change is a new version with its `parent` | `chats/<id>.json` |
| Project | the papers of one matter, its chats, results and memory | `STORE/same/projects/<id>/` |
| Loose chat | a chat outside a project; it has a hidden project of its own and can be moved into a real one with everything | `project.json` with `"loose": true` |
| Memory | two shelves: the person (role, habits; used everywhere) and the project (scope, people, words, open points; used there) | `STORE/work/memory.json`, `<project>/memory.json` |
| Skill | how one kind of file is made: pages, questions, rules (docs/SKILLS-CONNECTORS.md) | `skills_builtin/`, `STORE/skillbook/` |
| Template | a finished file whose format is used again (docs/SAME-FORMAT.md) | `STORE/same/samples/` |

Nothing that looks like a key, a password or an ID number is remembered (`memory.SECRET`).

## One message, step by step

1. `brief.intent`: make, change or ask. A question is answered from the facts with its sources.
2. `brief.rules` reads the format, a sample, a skill and a matching project off the words and file names; `brief.understand`
   lets the model correct that. The result is the plan card; every line of it can be changed, no question has to be answered.
   A review, a probation or a site survey is offered a project of its own; so is anything whose names match a project.
3. `desk.go` makes the file: `_deck` (page by page or in the format of a sample), `_doc` (doc studio, pack `memo-red`), `workbook`, `_app`.
4. `desk.change`: a visual by its name, delete, split, add, rewrite, another look; or `swap` by a click.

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

## Not covered

MCP over stdio and OAuth sign-in; tables inside pictures; a sample that is a PDF. Documents have no native Word charts.
