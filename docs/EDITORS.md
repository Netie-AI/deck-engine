# Editors: change a finished file by hand

`/edit/` opens a workbook, a document, a deck or a picture and lets a person change it the way he knows from Excel, Word, PowerPoint and a
picture editor. A result of a chat opens there with "自己动手改 / Edit by hand". `deck_engine/studio/edit/` holds the server side, `static/edit/`
the pages.

## The one rule

The file is the truth. A step is applied to the file itself, never to a model of the page that is exported at the end. What an editor does not
know (a chart, a pivot, a theme, a comment, a macro sheet) is still in the file afterwards, byte for byte where possible. The original is
version 0 and is never written to. Every step is one version on disk: undo, redo and history work after a restart.

## Parts

| Part | Does |
|---|---|
| `edit/__init__.py` | open, step, go (undo, redo, any version), 300 versions kept; two windows cannot write over each other |
| `edit/router.py` | `POST /api/edit` (a file), `/api/edit/run` (a result), `GET .../view`, `POST .../step`, `.../go/{n}`, `GET .../file` |
| `edit/<kind>.py` | `kind(name, exts, view, apply)`; `routes(r, store, say)` for what only this kind needs |
| `static/edit/edit.js` | top bar, history, side panel, `ed.step`, `ed.view`, `ed.side`; `<kind>.js` calls `edKind(name, make)` |

A step is plain JSON, so a click and a model's answer go the same way: an AI change is steps like any other and one undo takes it back.
Errors are `EditError("中文 | English")`.

## Slides (`.pptx`)

| Part | Does |
|---|---|
| `slides_zip.py` | the file as its parts; a part nobody touched keeps its packed bytes; what a deleted slide or picture alone used goes with it |
| `slides_draw.py`, `slides_geo.py`, `slides_chart.py` | one slide as HTML from its XML: theme, master, layout, placeholder, groups, tables, charts, SmartArt from its kept drawing. `data-k` names a shape, `data-o` a run |
| `slides_steps.py`, `slides_more.py` | the steps: `place order group ungroup delete twin text fmt fit look table`, then `picture insert paste slides notes replace chart many` |
| `slides_wish.py` | a sentence through the hands of `same_hand.py` on a copy; shown before and after, `take` makes it one step |
| `static/edit/slides*.js` | the sheet, typing, the bar and panels, the show. Text that no longer fits is measured in the browser |

The drawn slide is quick and nearly right. "看真实效果" asks PowerPoint or LibreOffice for the true picture of one slide (seconds). What cannot be drawn is
a box with its name, filled from the true picture when there is one. Not changed here: SmartArt text, animations, transitions, layouts and masters (they stay
in the file), bubble and stock chart numbers. Prove a change: `pytest tests/test_edit_slides.py -q`, then compare ten decks with LibreOffice's pictures and look.

## Word (`edit/word*.py`, `static/edit/word.js`)

| File | Does |
|---|---|
| `word_flat.py` | the package (a part nobody touched keeps its packed bytes) and one paragraph as a string: letters, and one character per picture, tab, break, note mark, formula |
| `word_view.py` | HTML per block with styles, list numbers, table styles, headers, notes, native charts worked out as Word does; what cannot be drawn is a named box and is counted in the foot |
| `word_steps.py` | the steps, written into `document.xml` in place; numbering, styles, relationships and comments are only added to |
| `word_ai.py` | a wish in words: an answer becomes steps he sees first; a new or changed figure stops that line, a missing one is pointed out and not ticked |

- A paragraph is number i on the page (`p[data-p]`) and in the file. A text step says what the page showed (`was`); if the file has something else, nothing is written.
  So a new kind of content goes into `pieces()` first: the view and the steps both read the string from there.
- Steps: `text` (ops `[place, gone, come, format?]`), `retext`, `split`, `del`, `mark`, `para`, `break`, `replace`, `link`, `pic`, `picset`, `paste`, `newtable`, `table`, `track`, `rev`,
  `comment`, `many` (several as one undo). `part` names a header, footer or notes part.
- The page draws typing, Enter and joining at once and sends typing after 1.2 s or when the caret leaves; all else is drawn when the file has it (`hard`). Nothing is sent while
  an input method composes. After steps the page reads the file again and replaces only blocks that differ.
- With tracking on, typed text, deletions, letter and paragraph format, Enter, joining and rows are tracked changes; merged cells, columns and pictures' size are not.
- Not there: editing text inside text boxes, editing formulas and charts, new footnotes, updating the contents table (Word does it with F9), answers to comments.
- After a change: `tests/test_edit_word.py`, `tests/test_edit_word_ui.py` (a browser), and look at a page next to the LibreOffice picture of the same file.
## The workbook (`edit/sheet*.py`, `static/edit/sheet.js`)

| File | Does |
|---|---|
| `sheet_book.py` | the parts of the file; a part that is not touched goes into the new file with its own compressed bytes, of a sheet only the rows that changed are written again |
| `sheet_look.py` | `styles.xml`, read and added to at the end, never changed in the middle |
| `sheet_show.py` | number formats as Excel shows them; what a typed text means |
| `sheet_formula.py`, `sheet_calc.py`, `sheet_fun.py` | tokens and moving references; the values of what hangs on a change (about 170 functions, lists that spill) |
| `sheet_do.py`, `sheet_shift.py`, `sheet_chart.py` | the steps (`DO`): content, looks, rules, filter, sort; rows, columns, tabs; a native chart |
| `sheet_view.py` | the layout of a sheet once, then only the cells on the screen |
| `sheet_ai.py` | a wish in words becomes steps, tried on a copy; the page shows what would change before it counts |

- **Never a guess.** A formula this evaluator does not know keeps its last value, is marked on the page and in the file (`ca="1"`), and so is all that
  hangs on it. The file asks Excel to work everything out when it opens. A new function goes into `F` only with a line in the LibreOffice test.
- A step works on a clone of the parsed version (`Book.clone`), so undo finds the old one in memory. The engine moves on with the newest version.
- A new kind of step: a function with `@do("name")`, a line in `sheet_ai.RULES`, a test that checks the file with `agrees`.
- Not here: refreshing pivot tables, running macros, the look of a chart, writing notes. The page says so under the i at the bottom.
- LibreOffice differs from Excel on purpose-made cases (empty texts in COUNTA, text dates in sums, SUBTOTAL over SUBTOTAL); Excel's way counts.
