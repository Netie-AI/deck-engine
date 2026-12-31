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
| `edit/<kind>.py` | `kind(name, exts, view, apply)`; `routes(r, store, say)` for what only this kind needs; `keep` and `out` for a kind whose versions are a list (pictures) |
| `static/edit/edit.js` | top bar, history, side panel, `ed.step`, `ed.view`, `ed.side`; `<kind>.js` calls `edKind(name, make)`; `save(button)` when the kind asks what to download |

A step is plain JSON, so a click and a model's answer go the same way: an AI change is steps like any other and one undo takes it back.
Errors are `EditError("中文 | English")`.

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

## Pictures (`edit/image*.py`, `static/edit/image.js`)

| File | Does |
|---|---|
| `image.py` | opening (at most 80 million pixels, 80 MB, looked at before anything is unpacked), the list of what was done, the steps, the routes |
| `image_draw.py` | the list drawn with Pillow: frame, light, letters, shapes, hidden places |
| `image_out.py` | PNG, JPG, WebP, one A4 page as PDF, a slide with PowerPoint's own shapes |
| `image_ai.py` | a wish in words: an answer becomes steps he sees first |

- The one exception to "a version is the file": version 0 is the original, every later one is a small JSON list (`v0001.json`), drawn from the original each time. So undo is
  instant and nothing gets softer by saving. Second pictures lie in `<eid>/pics/` under their checksum, without what the camera wrote.
- The list: `flip`, `turn`, `angle`, `crop`, `long` (longest side of the result), `adj`, `look`, `layers`. Crop and layers are in pixels of the picture after mirror, turn and
  straightening, so a cut moves nothing; a turn takes the layers along (`moved`): marks turn with the picture, words, numbers and added pictures stay upright.
- Steps: `frame` (all of the cut at once), `crop`, `turn`, `flip`, `straighten`, `size`, `adjust`, `look`, `add`, `set`, `del`, `order`, `many` (one undo).
- The page draws the list on a canvas, Pillow draws it for the download. Every rule stands in `image.js` and in `image_draw.py` under the same name. Change both; the
  test `test_the_page_looks_like_the_download` holds one against the other. Letters are placed one by one from their width, so both break lines at the same place.
  Both use the shipped fonts (Noto Sans SC, Noto Serif SC); a letter they lack comes from a font of the computer, and one that nobody has is named in the bar.
- Hidden (`hide`): three rows of large cells of the finished picture under it, with a little noise, or one colour. Nothing else of the place is in a download. On a slide every
  layer under a cover becomes part of the picture (`burnt`), so nobody pulls it out. The original and the undo steps stay in the store of this computer.
- Downloads are written from the pixels alone: no place, time, camera or preview of the original.
- AI: the model gets the picture as it stands (what is hidden stays hidden) and answers with the tools of the page. Places are shares of the picture or they are sent back;
  a model that did not see the picture may not say where something is, only use a corner he named or the place he marked. It makes no new pictures: `media_engine/plaza.py`
  has no way to send a picture to the picture model, so there is no button for it.
- Not there: freehand pen, rubber, picking out a person or a background by its outline, filters on added pictures, a slide or PDF with more than one picture.
- After a change: `tests/test_edit_image.py`, `tests/test_edit_image_ui.py` (a browser; `IMAGE_SHOTS=folder` keeps the pages to look at).
