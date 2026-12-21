# KB bundle: the knowledge base exploded into parts a database can take as is

`python -m deck_engine.studio.kb_extract run SRC... --out DIR --budget 140` turns every pptx, pdf, docx
and xlsx under the sources (zips opened) into one folder. Run it where the files are (the MSI laptop or
the NAS). Company content never goes into this repo or to an outside model; the code calls no model.

## Layout

| Path | What |
|---|---|
| `<set>/<item>/pNNN.json` | template spec: archetype, counts per role, slots (id, role, box 0-1, char budget, size pt, colour, bold, instruction), assets used, layout fingerprint, labels (function, chart types from the library index), quality, `editable` (blank deck + slide) |
| `<set>/<item>/pNNN.page.jpg` | the page as it was, 1280 px wide |
| `<set>/<item>/pNNN.blank.jpg` | same page, every word lifted off, art kept, brand marks and chart numbers removed |
| `<set>/<item>/pNNN.text.json` | masked words per slot (intake/mask.py); tables as rows of cells |
| `<set>/<item>/item.json` | the file: sha256, type, pages, masked source path |
| `_decks/<item>-pNNN.blank.pptx` | editable blank slides; every slot shape is named `S3 header` etc. |
| `_assets/<sha16>.<ext>`, `_assets/assets.jsonl` | every picture once, full size: kind (photo, icon, logo, screenshot, art), size, palette, where used; logos are `reusable: false` |
| `manifest.jsonl` | one row per page (the rows to upload) |
| `kb.sqlite` | tables `items`, `pages`, `slots`, `assets`, `page_assets` (the same rows) |
| `inventory.csv` | every file seen: sha256, path, type, bytes, pages, status (new, duplicate of, error) |

Sets: `library` (the Deck-Library pages filed by function), `uploads` (everything else), `engine`
(pages the engine made; never picked as a template). Dedupe is two-level: same file hash, then same
page (shapes, words and pictures).

## Use

- Deck Studio reads `<store>/kb` as it is (`kb.local_catalog`); a page is a template once its json and
  blank picture exist.
- `kb_deck.py` picks templates per slide and fills them: canvas slides (blank art + native text, charts,
  tables) for the engine render, and `kb_extract.fill_native` for the fully editable slide (the
  template's own shapes, fonts and colours; tables and charts get the real rows).
- Database upload: load `kb.sqlite` or `manifest.jsonl`; pictures and decks are files next to them.

## First run, 15 Dec 2026 (MSI laptop)

Sources: Deck-Library (by-function 6 files, reference decks, merged page files, engine decks) and
Deck-Engine-private-assets (8 zips). Results: 134 files, 132 unique, 3,831 pages read, 668 duplicate
pages dropped, 3,163 template pages (2,657 editable pptx, 506 pdf), 3,114 with a blank picture, 57,165
slots, 2,333 pictures (2,220 reusable, 113 logos held back), 2,332 distinct layouts. Copied to
`C:\Users\oojia\.deck-studio\kb` next to the 49 hand-cut templates.

NAS Huawei-KB (`/mnt/user/appdata/personal/huawei-kb`, 15 Dec 2026): 281 office files, 250 unique
(208 pptx, 17 pdf, 34 docx, 22 xlsx before dedupe). Of the 204 unique pptx and pdf, 90 already have
hub templates (167 .tpl folders, 1,217 template pages) and 114 do not. Backfill: run kb_extract in a
container on the NAS with LibreOffice, for example
`docker run --rm -v /mnt/user/appdata/personal/huawei-kb:/kb -v DE:/de python:3.13 sh -c "apt-get update && apt-get install -y libreoffice-impress && pip install -r /de/requirements.txt && cd /de && python -m deck_engine.studio.kb_extract run /kb/store /kb/incoming --out /kb/exploded"`.

## Picture and PDF pages as editable slides

`python -m deck_engine.studio.kb_editable pictures --bundle /kb --images claude|see --min-quality 3 --workers 3 --rounds 2`
takes the good picture pages (by the quality on their card, best first; screenshots and logs are left alone), rebuilds each
one as native text, tables and charts at the same places, and keeps the best round. Values read off a chart are marked as
estimated. Such a page becomes a template like any other once `kb_fill dissect` has read it. `see` sends the page picture to
Ascend, or to the Claude shim on this machine (127.0.0.1 only) under the owner's 15 Dec 2026 decision; any other address is refused.
