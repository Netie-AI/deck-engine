# Project decks: papers in, the team's own deck out

Page `/cases/` in the studio and in DeckStudio.exe. Everything runs and stays on the user's computer. No model is needed;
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

## Any file, and the graphs and pictures inside

- `formats.py` opens what is dropped: zip (names in GBK too), eml and msg with their attachments, doc xls ppt and WPS
  through the Office on that computer or LibreOffice (xls also without either), heic, svg, macro files without the
  macros. The content decides, not the ending. What cannot be opened is refused with the next step in plain words.
- Scanned pages and photos of papers are read on the computer (RapidOCR, models inside the exe). Every place read that
  way carries the mark in `papers.SCAN`, and the finished deck lists each figure that came from a scan.
- `assets.py` takes every graph, picture and drawing with the words around it. A graph with numbers in the file is built
  again as a native chart (`better`: sorted bars, a line for time, a limit kept as a limit) with a title worked out from
  its own numbers (`say`). A graph that is only a picture is shown as it is; numbers are never read off it. A drawing made
  of shapes is moved shape by shape with its connectors (`drawing.py`) and stays editable.
- `assets.place` picks the page by the caption, the heading, the words around it and the paper's role. The person can
  move or drop each one on the page. What is not used is listed with the reason. Pictures out of an old deck and scanned
  pages are only used when the person says so.
- `exhibits.py` lays them out: two small ones share a page, the paper's words stand under them. `Deck._fill` joins short
  tables, so no page holds two lines.
- In a team's own deck an old chart gets the new figures or becomes a marked gap: its workbook held the old project's
  numbers. New pages are added for what finds no frame.

## Pages a model writes (`compose.py`)

Real papers of an early project hold drawings, a pasted quotation and empty delivery pages. Rules alone make a thin deck of
that, so with "let AI review first" (style new) a model reads the papers as numbered lines and does three jobs:

1. Review: what contradicts, what is claimed but not in the quotation, what a board would stop at, each with its lines and a
   fix. And at most 8 questions with answers to pick from. The page shows both; an answer changes the next deck.
2. Write: pages of one chapter at a time. A page that would stand a third empty is asked for once more.
3. Prove (code, not the model): every figure stands in the lines it cites, every product code somewhere in the papers. What
   fails is taken off and listed. A proposal of the model says so on the slide and may hold no new figure or date.

Also: of two versions of the same paper the newer counts and the change is listed; a quotation pasted as a picture is read
cell by cell once and kept (`ocr/`); a model number one digit off the quotation is a failed check; words the person does not
want on the deck (`ban`) are enforced by the same proof.

A kind with `"written": true` is always made this way and needs a model. `defence` (probation defence) is the first: roles for
weekly reports, scores, training and project papers, awards, talks with the manager; page order of the usual bilingual form;
only pictures that a sentence needs. Finished decks of the same kind are ranked (titles that say something, full pages,
something to look at, no blanks, length for the time) and the best one, from 40 points, lends its page plan, never its content.

## What the papers cannot answer (`needs.py`)

Specs, site entry rules, qualifications, compliance answers, acceptance cases, service codes, lifecycle dates and lessons of
similar projects are rarely in a project's own papers. A kind lists them under `sources`: when a request is open (a field
missing, a paper type missing, a word in the papers, or always), which pages it feeds, where people get it (knowledge base,
internal model, product documentation site, customer, site survey, HR, a colleague), a prompt for each, and which paper types
answer it. Product requests are made once per product of the quotation.

The project page lists the open requests with prompts to copy and a public search link, and offers them all as one Markdown
help pack. What comes back is dropped in as a file or pasted as an answer (saved as a txt paper). It closes the request it is
about (same product code and topic, or a first line naming the request) and no other. Documents brought back are read by the writer and
proved like any paper, but never set the project's own facts (`ref` roles). Prompts carry product names, the scene and the
place, never the customer or the figures. Nothing is sent from the tool: the person asks, in the tools their company allows.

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

First real papers, 22 Dec 2026 (Claude as the model, masked copies, nothing kept): an SRB deck in two versions gave 8 facts and 67
of 67 quantities of its pasted quotation, and a 19 page DTRb with 0 failed checks, 82 lines of it marked as proposals; 9 papers of
one new employee gave a 14 page defence with 0 failed checks. Looked at slide by slide after a LibreOffice render. Not measured: a
finished project against its own approved deck, the Ascend models on these prompts, PowerPoint itself.

Second reader version (any file, scans, pictures), same day: the second set reads 351 of 360 right, 2 wrong, 7 not found. The
first set can no longer be scored against its answers: the simulator that makes the answer key changed after those papers were
written (wrong answers stand in none of the papers). Old and new reader give the same result on it, line by line.

Graphs and pictures, same day, invented data: 120 random charts in PowerPoint, Excel and old xls: 1118 of 1118 numbers
right, 119 taken (the last holds one number and is listed as such). 12 stress decks of random graphs, long names
and photos: 297 slides, all 915 chart numbers found again in the PPTX, 1 layout failure (a very long title), fixed. Not measured: real papers,
Word and Visio files with drawn shapes through a real Office, OCR on poor phone photos.

## Commands

```
python -m deck_engine.studio.cases.simulate OUT -n 5          five invented projects with their papers
python -m deck_engine.studio.cases.simulate -n 60 --seed 500  read them back and score
python -m deck_engine.studio.cases.foreign OUT -n 20          papers written by a model (needs one); add --measure to score
python -m deck_engine.studio.cases.share merge FOLDER -o cases-pack.zip
```
