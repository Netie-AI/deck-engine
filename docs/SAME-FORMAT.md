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
| A sample | the format: a finished .pptx, .xlsx or .docx, whoever made it | shared by all projects; remembers earlier requests and the rules the person added |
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
   connectors, SmartArt). On a sheet: title, form cells, header, rows, merged groups, row colours, repeated blocks.
4. **Plan** which sample page carries which facts, which pages are left out or used twice, and what only the person knows. Lines that
   stand on most pages (source, period) are given new words here, once for all pages.
5. **Write** page by page. Each text, row, chart and drawing names its facts.
6. **Prove** (`deck_like.Proof`). A figure that does not stand in the named facts or their lines goes back to the model once and is
   then left out. The report lists it.
7. **Build** in the file itself: new words in the old runs, new numbers in the native chart (type, colours, highlight rule kept),
   rows copied with their style, photos in the old places, drawings as native shapes.
8. **Check** the finished file: every accepted line is there, nothing of the sample's content is left, photo frames still empty,
   blocks that found no room.

## What the report says

`photos_needed` marked frames in the file. `asks` what only the person knows. `dropped` lines without evidence. `left` words of the
sample still there (must be empty). `no_room` drawings that did not fit. `open` what the second try did not fix. `ok` is true when
nothing was lost, nothing of the sample is left and no paper was cut.

Every run keeps `record.md`: files, request, every prompt and answer, seconds, the checks. It never holds a key.

## Learning

- "Always" rules per sample: the person writes one line after seeing a result; it goes into every later prompt for that sample.
- The last five requests for a sample come back as the first draft of the next one.
- Facts are kept per project, so the third file from the same papers is as well informed as the first.

## Safety

- Text goes to a model only when `intake.reach.check()` says yes (INTAKE_PROVIDERS, default ascend). Without it the page says so.
- Uploads go to disk as they arrive (3 GB for tables, 100 MB for papers). The database is opened read only behind an authorizer;
  only one SELECT per question.
- Samples, papers and results stay in the store on this computer. None of them belongs in the repo.

## Limits known today

- Waterfall and combination charts are redrawn as a plain chart. Pictures of charts are pictures.
- Sample decks saved as .ppt must be saved as .pptx first.
- Preview pictures need Office or LibreOffice on the computer; the file itself does not.
- A deck-engine made sample has 20 to 45 text boxes a page; that costs a longer prompt than a hand made one.

## Tests

`tests/test_same_format.py`, invented data only: slots, charts on two pages from one sample page, figures without evidence, long text,
room, workbook forms and merges, SQL safety, the HTTP flow, no model.
