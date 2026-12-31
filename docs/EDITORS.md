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
