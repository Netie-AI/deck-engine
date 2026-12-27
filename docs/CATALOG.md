# Product catalog harness

Code: `doc_studio/catalog/`. Tests: `tests/test_catalog.py`. Examples:
`doc_studio/catalog/examples/` (fictional data, labelled as examples).

Structured company and product data in, a print-quality catalog PDF out. Looks and page sizes
are generic: instruments, software, or any other product list.

A catalog is a Doc Studio format. With no model key, tables and notes map into the catalog
schema (`from_sources`). With a key, the same studio model (OpenVault over HTTP, or a direct
provider) writes prose and look; spec values are then written back from the tables so a model
cannot invent a figure. Empty cells stay empty and print as missing.

## What it promises

1. Specs come only from the input. An empty cell prints as `missing` (or `缺`), never a guess.
2. Every product appears once in the contents and on a product page. Contents rows are the
   product name and page number (use and tags stay on the product page). Names wrap in the
   column; column count and row height come from leftover space and the wrapped name; contents
   paginate or move to their own page when they do not fit. A contents card that clips its
   name or overlaps the footer fails. Page numbers are known at plan time (one HTML page is
   one PDF page) and are checked against the PDF.
3. Tables stay native HTML tables. Table text is at least 7 pt. Clipped cells and overflow fail.
4. Every figure left on a page traces to the input. Large empty regions on content pages warn.
5. Every provided product field (name, series, tagline, use, category, facts, features,
   specs, standard, optional, bullets) appears on that product's pages. id, form and pictures
   are identity or art, not copy.

Not promised: that the caller's specs are the right specs. The harness prints what it was given.

## Looks and paper

| Look | Default paper | Page skeleton |
|---|---|---|
| family | A4 portrait | rail + model blocks + comparison table |
| spread | A4 landscape | hero left, spec table right |
| lineup | A3 landscape | category grid of product cards |
| brochure | A4 portrait | one product, overview, features, full spec |

`page.size` (`A4` or `A3`) and `page.orient` (`portrait` or `landscape`) override the default.

## Commands

```
python -m doc_studio.catalog looks
python -m doc_studio.catalog check  doc_studio/catalog/examples/northline-instruments.json
python -m doc_studio.catalog render doc_studio/catalog/examples/northline-instruments.json -o out/northline
python -m doc_studio.catalog demo -o out/catalog
python -m doc_studio.catalog compose --data products.json notes.md -o out/from-files
python -m doc_studio.catalog compose --example --data products.json notes.md -o out/from-files
```

`demo` renders every example and writes `catalog.pdf`, page PNGs, `contact.png` and `report.json`.

## Input

A JSON object `kind: catalog` with `title`, `brand`, `products`, and optional `company`,
`categories`, `cover`, `look`, `page`, `lang`, `edition`. Products carry `name`, `series`,
`category`, `form` (silhouette), `facts`, `features` (house icon names), `specs` (item, unit,
value, group), `standard`, `optional`. Images need a `licence`. Examples set `example: true`
and a note that the data is not real.

Rendering reuses the document path's Chrome session (`deck_engine.browser`), PDF reader
(`pdfread`) and contact sheet (`engine.contact_sheet`). It does not go through the flowing Word
doc spec: catalog pages are designed pages, not a memo.

## Examples

| File | Look | Paper | What it is |
|---|---|---|---|
| northline-instruments.json | family | A4 portrait | Fictional meters and loggers. Trace-4 leaves Probe ports empty so the table shows missing. |
| pebble-cloud.json | spread | A4 landscape | Fictional operations software. Atlas leaves Sandboxes empty. |
