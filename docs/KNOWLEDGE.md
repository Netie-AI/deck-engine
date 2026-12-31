# Knowledge: how things are done, for every project

Page `/knowledge/`. Code `deck_engine/studio/know/`, API `/api/knowledge/...`, tests `tests/test_know.py`, an invented book `tests/process_book.py`.

A person puts in a process book (pages, Word, Excel, slides, PDF, notes). Decks, documents, workbooks, files in the format of a sample and
questions in a talk then know the steps, name the right roles and papers, and say where it stands. The content is company content: it stays
on the computer, goes to a model only when `intake.reach` allows it (the Ascend plaza), and never into this repo.

## Where it is kept, and why there

`STORE/knowledge/index.sqlite`: one more index of a project (deck_engine/project/store.py, the same tables `units`, `facts`, `links`).
A project index already keeps what is needed: a fact, its quote, its place, links between facts. Memory was the other candidate and does not
fit: a line of memory is one sentence of 400 characters, and every write compares all lines and copies the whole store. Extra tables in
the same file: `sources`, `docs`, `parts` (marks), `answers`, `words` (full text search). Uploaded originals: `STORE/knowledge/files/`; a connected
folder is read where it is.

| Thing | What | Id |
|---|---|---|
| source | a file or zip, a folder (may be watched), a pack from a colleague | 8 hex |
| doc | one file; read again only when its bytes changed | 8 hex |
| part | a chapter, a sheet, a process: the smallest thing with a mark | `doc-part` |
| unit | a line, a row, an object, with its place | `part.number`, address `/knowledge/#/at/<unit>` |

## Reading (`read.py`, `js_data.py`, `flows.py`, `join.py`)

- No page limit; a scan without text is counted and said, not read. Reading runs in its own thread with progress (pace.py).
- A web page is parsed, never opened. `js_data.py` takes plain data (objects, lists, strings) out of its scripts by its own small parser.
  A value that would have to be run is left out. Originals are only given as downloads.
- `flows.py` reads processes, steps in order, roles, inputs, outputs, templates, reviews, who to ask, what comes next: from tables whose heads say
  so, from numbered lists under a process heading, from "label: value" lines, from data objects. Chinese and English words: table `F`.
- `sharpen.py`: a model reads parts told in free sentences. Each name it gives must stand in its line word for word.
- `join.py` makes one book of all sources. The fullest source gives the steps, the others add. Not sure (two orders of steps, two names that may be
  one role, a step or paper with nobody): asked on the page, one tap; answers are kept for later versions of the source.

## Search and answers (`find.py`, `ask.py`)

Names first (any language the book gives, short codes, English initials, pinyin initials), then places by full text. Questions about papers, roles,
steps, templates, time and next process are answered by rules from the joined book, every line with its place. Free questions go to the places
that hold their words; a model may word the answer, and it is dropped when a figure, a role or a paper is not in the places it names. Nothing
there: "I do not find this".

## In files and talks (`use.py`, hooks in `work/desk.py`, `same.py`, `pagewise.py`, `deck_like.py`)

1. `pick` takes the processes a request names (a model may say which chapter is meant), at most 3, inside 7,000 characters. A request about something else gets nothing.
2. They go in as facts K1, K2 ... of type `how`, each beginning "By the process". `deck_like.Proof`: a `how` fact proves a sentence only when the sentence names
   it, so a figure of the process never carries a claim about the project. Documents (no facts by number there) get them as a paper of their own
   with a first line that says what it is; the prompt says so too. That half is a rule for the model, not a proof.
3. The result keeps `how.json`: which facts the file uses and on which pages, shown under it ("places written from the process") and in "I used these". A deck
   page names the chapter in its source line. "Remove" makes the file again without it.
4. Hints: a paper the process wants and nobody has seen, a step nobody mentions while a later one is done, dates in the wrong order (rules); other contradictions
   by a model with a quote from both sides. A hint is shown, it never blocks.
5. In a talk a question about how something is done goes to the shelf, a question about what happened ("our project", "done yet?") to the papers.

Weekly reports and minutes get only the right names of roles and papers. Posters, films, apps, the workbook lane over data tables and the dense mode do not use the shelf.

## Editions (`share.py`)

Everything new is "Only me". A source, a file, a part or a whole process can be "For colleagues". The export shows its list first and is refused when
the shelf changed since. Walls: only units of shared parts; names of private processes and chapters are blotted out of shared lines; then `gate` searches every
private line in the finished file and refuses it when one is there. A private chapter that got a new name stays private. A process that is private in
one source and shared in another is named above the list. On another computer the file is put in like any other; a newer one of the same edition replaces it, an older one is refused.

## Switches

Per source ("Switch off"), per project (tab Papers, `no_knowledge` in project.json), per file (Remove under the result).

## Not covered

Text in pictures and scans; processes drawn as shapes on a slide (their words are found, their arrows are not); old .doc, .xls, .ppt; sentences that mean the
same in words the shelf does not hold, without a model.
