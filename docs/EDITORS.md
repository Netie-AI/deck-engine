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
