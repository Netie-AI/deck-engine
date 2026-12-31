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
