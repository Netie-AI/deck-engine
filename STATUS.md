# Status (2026-11-30, 0.2.1)

Working end to end on this laptop: decks (HTML, PNG, native PPTX, PDF), documents (HTML, PDF,
DOCX), CLI, HTTP API, tests. DMS Create drives it over HTTP behind `DMS_CREATE_DECK_ENGINE`
(branch claude/create-deck-engine in C:\netie-src\dms-deck, not merged).

## Verified

- 43 tests pass: schema, storyline evidence, API lock-down, every example renders with 0 fails,
  PPTX has native charts and tables and every picture is listed, DOCX styles read back from Word,
  GB/T 9704 margins and numbering, TOC page numbers match the PDF, goldens.
- hw-business-review (10 slides, Chinese, dense) renders with 0 fails in all 7 deck packs.
- PPTX opened and exported by PowerPoint: matches the Chrome render (text, charts, tables native).
- DOCX opened and exported by Word: same page counts as the engine PDF (gov 3, report 7, memo 2);
  Word embeds FangSong_GB2312 and KaiTi_GB2312 as GB/T 9704 expects.

## Not done yet

- Native Word charts (DOCX charts are pictures, listed in docx_notes).
- Chart target lines are not in the native PPTX chart (the browser render has them).
- FZXiaoBiaoSong is not installed here; gov titles fall back to STZhongsong (reported).
- No photo library; packs use procedural art. Pexels photos can be added to assets/ with licences.
- Live model run not done: it needs the user's ov_ key and Claude in OpenVault (see the DMS
  runbook docs/CREATE_DECK_ENGINE.md). Offline replay through real DMS code passes.
- Scatter labels are placed right of the point (left near the edge); no collision avoidance.
- Native PPTX scatter: quadrant lines and names are shapes over the chart, not chart parts.

## Examples

retail-board (consult, EN), hw-business-review (huawei-red, ZH), portfolio-matrix (consult, EN:
scatter, bubble, heat table), evidence-sales-zh (compose input), doc-gov-notice (gov-official),
doc-annual-report (report-blue), doc-memo (memo).
