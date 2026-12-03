# Learn from sample slides

`deck_engine/learn.py` turns a sample deck into measured facts, and scores an engine render
against it. No network, no keys, no model. Everything it writes goes to `learned/`, which is
private and git-ignored: never copy pages or facts from there into the repo (law 2).

## Commands

```
.venv\Scripts\python.exe -m deck_engine learn <deck.pptx|deck.pdf|bundle.html|folder|page.png> --name <name>
.venv\Scripts\python.exe -m deck_engine compare <original> <render> [--out page.html] [--pairs 47:01,48:02]
```

`learn` writes `learned/<name>/`:

| File | What |
|------|------|
| `pages/01.png ...` | every page at 1920 wide (16:9 pages exactly 1920x1080) |
| `pages.json` | per page: structure facts and pixel facts (numbers only, never slide text) |
| `style-card.json` | the deck in tokens: colours, margins, title band, type sizes, density medians |
| `pack-draft.json` | a draft pack, same shape as `packs/hw-report.json`; review it, then copy it into `packs/` by hand |

`compare` pairs pages by index, or by `--pairs original:generated` page keys (file stems such as
`47` and `01`, or 1-based indexes). The original can be `learned/<name>`, a folder of images or one
image; the render can be a render folder (its `slides/`), a folder or one image. It writes
`learned/<name>/compare.json` and a side-by-side HTML page (one file, images embedded).

## Inputs

- `.pptx`: pictures from PowerPoint (PowerShell COM, a read-only private copy, retried when busy),
  else LibreOffice, else structure facts only. python-pptx reads shapes, text boxes, pictures,
  charts (types), tables (rows x cols), groups, font sizes (pt to px at 1920 wide), fonts,
  colours (theme colours resolved), rounded-corner radii and shape boxes.
- `.pdf`: pypdfium2 (PDFium) renders each page and reads font sizes, fonts, colours, characters, numbers.
- `.html` bundles with `<section data-label>` pages: installed Chrome or Edge, network blocked.
- Images or a folder of images: scaled to 1920 wide.

## Pixel facts (measure)

Background (most common colour), palette (top 6 colours by area, clustered in Lab), accent (the
most saturated palette colour) and its share, ink share (pixels away from the background),
coverage (share of 40 px cells with ink), a 48x27 ink grid, row and column profiles, bands
(header, title, body, footer), body columns and gutters, margins, the largest empty rectangle,
and the tallest title line and typical body line (glyph heights, for pages without text facts).
Edge chrome is left out of bands and margins: small ink islands within 30 px of the edge (page
numbers, logos, corner buttons), thin strips along the top or bottom edge (tab bars), and
screenshot frame lines.

## Score (compare)

Score = 35% layout + 25% palette + 20% density + 20% bands, each 0-100.

- layout: correlation and overlap of the two ink grids (softened by one cell).
- palette: background, top colours and accent, as CIE76 colour distance.
- density: ratios of ink share, coverage, accent share, and characters when both sides have them.
- bands: correlation of the row profiles, and overlap of the title, body and footer bands.

A page compared with itself scores 100. The HTML page shows original | generated | score, the
four parts, an ink difference map (blue: the render has more ink there, orange: less) and up to
six plain differences, for example "generated page has 40% less ink in the lower half".

## Limits

Pixel facts cannot tell text from shapes; type sizes from images are estimates. Screenshots with
viewer buttons are handled as chrome, not content, but a real element hugging the edge can be
taken for chrome. The draft pack never goes into `packs/` by itself.
