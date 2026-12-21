# Project decks: papers in, the team's own deck out

Page `/cases/` in the studio and in NetieDeck.exe. Everything runs and stays on the user's computer. No model is needed;
with an allowed one (`INTAKE_PROVIDERS`, default ascend) it finds more and rewords old sentences.

## What a person does

1. Teach once: drop one past deck and the papers it was made from. Answer five questions (name, team, how often, which deck is
   the template, anything else). The tool lists every page, where its content comes from, and what to do with it next time.
2. Every project after that: drop the new papers, answer what is missing or in conflict, press one button.
3. Read the list "before you send it", then download the PPT.
4. Give back: one small zip with the structure that was learned. The owner merges all of them into a pack for everyone.

DTRb ships with the app as the first type, so step 1 is optional for it.

## How it works (`deck_engine/studio/cases/`)

| File | Does |
|------|------|
| `kinds/dtrb.json` | what a delivery review holds: 28 facts, 16 tables, 4 lists, 24 pages, 20 checks, 13 kinds of file, and which paper wins for each fact |
| `papers.py` | any file to rows with their place; the type of paper; facts, tables and lists by rules |
| `agree.py` | one value per fact; conflicts and gaps become questions; the reviewer's checks |
| `teach.py` | a deck to a type: pages, chapters, tables, facts, guidance lines, what repeats; refill; leftovers |
| `deck.py` | the engine's own layout from the same facts, the same input gives the same deck |
| `ai.py` | the model's two jobs and their guards |
| `desk.py`, `router.py`, `static/cases.html` | store, HTTP, page |
| `share.py` | give, merge, install |
| `simulate.py`, `foreign.py` | invented projects with known answers, and papers a model wrote for them |

Three ways to make the deck: the team's own file refilled; the engine's layout by rules; the company's redrawn pages chosen and
filled by a model (only with an allowed model and a pack that holds the pages).

## Rules that hold

- A conflict is never settled in silence. The winning paper is used, the other value stands beside it, the deck says so.
- An old value with no new one becomes a marked gap, never stays. Old attachments, links, notes, author and guidance text go.
- After a refill the finished file is opened again and searched for the old project's names, dates and amounts, on the slides
  and in the raw package (embedded files, alt text, properties, link targets). Text inside old pictures is not read: those
  pictures are listed for the person.
- A model's value counts only when its quote stands in the paper and holds that value. A reworded line may hold no new figure.
- `old.json` and `template.pptx` never leave the computer unless the person ticks "originals". The give zip is checked for
  names, long numbers, amounts, links and addresses before it is written, and refused when one is left.
- A pack from outside is data: checked for shape and for patterns that could hang the reader. It never replaces a type the
  person taught.

## Measured on 21 Dec 2026

| Test | Result |
|------|--------|
| Papers written by a model in its own words, 20 projects, 140 papers, never used for tuning, rules only | 466 of 480 facts right, 0 wrong, 14 not found; 804 of 813 table rows |
| Same, second fresh set, 15 projects, 105 papers, final rules | 350 of 360 right, 3 wrong, 7 not found; 601 of 601 rows |
| That second set with a model (Claude) looking for what the rules missed | 357 of 360 right, 3 wrong, 0 not found |
| Same, first try before tuning (15 other projects) | 234 of 360 right, 10 wrong |
| Papers from our own simulator, 60 unseen seeds | 1500 of 1500 (same author as the reader, so this only shows nothing broke) |
| Another team's type learned from one example, refilled with a new project, 6 pairs, own simulator | 617 of 617 cells right, 0 leftovers |

Not measured: real papers of real projects. Scans have no text and are named as such.

## Commands

```
python -m deck_engine.studio.cases.simulate OUT -n 5          five invented projects with their papers
python -m deck_engine.studio.cases.simulate -n 60 --seed 500  read them back and score
python -m deck_engine.studio.cases.foreign OUT -n 20          papers written by a model (needs one); add --measure to score
python -m deck_engine.studio.cases.share merge FOLDER -o cases-pack.zip
```
