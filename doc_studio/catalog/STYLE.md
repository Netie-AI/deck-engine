# Catalog layout notes

What the catalog harness copies from the reference catalogs: page types, grids and checks.
Reference files are not stored in this repository and are never quoted here, in code, in tests
or in examples. Every example uses fictional companies, fictional products and generated art.

## Page types

- cover: brand mark, catalog title, edition, a full-bleed hero (a photo from the
  input, or generated art as the fallback) and product chips.
- theme / intro: headline, short profile, benefit points with icons, product thumbnails.
- contents: each product once, dotted leader, page number known before render.
- company profile: facts table and stat tiles.
- product family (look `family`): left rail with the series name, two to four model blocks
  (silhouette, name bar, key facts, feature icons), comparison spec table at the bottom.
- product spread (look `spread`): hero and facts on one side, full spec table plus standard
  and optional lists on the other.
- product grid (look `lineup`): four to nine product cards, colour from the category.
- feature copy sits on the theme page; optional items sit on the back cover. A full
  specification page is used only when the comparison table is too long for the family page.

Looks are generic. They work for instruments, software or any other product list.

## Page size

`page.size` is A4 or A3; `page.orient` is portrait or landscape. Defaults: family and brochure
A4 portrait, spread A4 landscape, lineup A3 landscape.

## Specs

A spec row is an item, an optional unit, and a value the caller gave. An empty value prints as
the word missing (缺 in Chinese). The harness never fills a gap. Comparison tables line up one
column per model on the page. Group labels become full-width header rows.

## Images

Every image names a `licence` (`CC0`, `Pexels`, `own`, `ai`). A product photo or screenshot
the caller gave (`image.src`, a table column, or an uploaded file named after the product)
is used as-is. Extra views are only pictures the product actually has; one image is never
repeated as fake thumbnails. Examples fall back to procedural art (`deck_engine/art.py`)
and generated silhouettes (`draw.py`). No third-party mark, photo or product drawing from
the reference catalogs.

## Checks

See `check.py`: leftover `{{...}}`, every product in contents and on a product page, contents
page numbers, untraced figures, missing specs drawn as missing, table type at least 7 pt,
clipped cells, overflow, large empty regions on content pages (warning), page size of the PDF, page
numbers on inner pages. Reference catalog names are refused only in the repo's own examples
and templates (`tests/test_catalog.py`), never in a customer's catalog.
