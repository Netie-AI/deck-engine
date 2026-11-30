# Changelog

## 0.2.1 (2026-11-30)

Found by reading a deck a model designed through the real DMS Create path (warehouse demo data).

- Heat columns: the largest value is the darkest cell, whatever `higher_is_better` says. A risk
  column marked lower-is-better used to paint the safest supplier darkest.
- Chinese line breaks: a number and its unit stay on one line (`190公斤` no longer splits as
  `190公` / `斤`).
- Donut: the legend sits next to the ring and the pair is centred, so a wide box no longer puts the
  shares a slide-width away from their names. The native PPTX donut has no "Share" title.
- Native PPTX charts write thousands separators (`89,000`, not `89000`).
- `/compose` on a Chinese deck labels columns in Chinese (`capacity_kg` -> `容量（公斤）`, unknown
  words keep the English label), joins sentences without a space, and no longer cuts a note at a
  semicolon (asks still split on it).

## 0.2.0 (2026-11-30)

DMS can drive the engine with a model through OpenVault (BYOK). The engine still holds no keys.

- `GET /skills?kind=deck|doc`: the skill pack a model reads (director guide, field reference,
  catalog, rules, output contract, a worked example) with a 12-hex version.
- `POST /compose {evidence}`: governed evidence (titles, sentences, result rows, asks) laid out
  with no model. Numbers are copied, never made. It is the floor a model spec must beat and the
  fallback when one fails. Column keys become labels (`revenue_wan` -> `Revenue (万)`, or the
  caller's `labels`); with no asks, a last text-only section becomes the closing items.
- `POST /check` adds `repair` (one fix line per failure) and `skill_version`.
- Charts: `scatter` and `bubble` (points with x, y, size; `quadrants` split at the mean or at
  given values, with names), native PowerPoint XY and bubble charts on the same plot box.
- Tables: `heat` column format; text picks ink or white and the tint moves until it reads 4.5:1.
- Fix: `/render` returned 500 for any Chinese title (the filename header was not latin-1); the
  header now has an ASCII `filename` and an RFC 6266 `filename*`.
- Fix: a footer source line says `资料来源：` on a Chinese deck, and no label is added when the
  line already starts with one.
- Fix: a table cell with an inline background no longer gets a shape drawn over it in the PPTX.
- New example `portfolio-matrix` (consult, EN): scatter with quadrants, bubble, heat table.

## 0.1.0 (2026-11-30)

First working engine.

- Decks: 12 content archetypes and 6 full-slide layouts, 14 block types, 8 chart kinds (column,
  stacked, hbar, line, area, combo, waterfall, donut), 7 diagrams (cycle, pyramid, funnel, process,
  matrix, house, layers), 10 procedural CC0 art kinds.
- 7 deck packs (huawei-red, consult, research, cn-dashboard, editorial, dark-ops, cinematic-blue)
  and 3 doc packs (gov-official, report-blue, memo).
- Art direction by seed; `best_of` picks the best composition per slide; `variants` CLI.
- Governance: browser-measured overflow, bounds, fonts, contrast (with data-bg for text on SVG
  shapes), title lines, coverage, empty areas; source, banned words, placeholders, rhythm.
- Storyline checks: title numbers must appear in slide data, answer first, signposts, no repeated
  claims, end on a decision; ghost deck in the report.
- Native PPTX: text boxes, charts (incl. waterfall and combo), tables, sparklines; pictures only
  for art and diagram geometry, each listed.
- Documents: paged HTML to PDF with real page numbers and TOC, DOCX with Word styles, odd/even page
  numbers, GB/T 9704 layout for official documents, readback check of the DOCX.
- HTTP API (render, check, best-of, catalog) with image and network lock-down; CLI.
- Director guide (`deck_engine/director.md`) for the LLM step that writes specs.
- Tests: fast, API, render, goldens.
