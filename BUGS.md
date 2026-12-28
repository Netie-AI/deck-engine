# Bugs

One line per bug found outside the task in hand. Rule: Netie DR-0005.
Format (enforced by `python scripts/bug_log.py check`):

```
- [open] YYYY-MM-DD place | cause | text
- [#123] YYYY-MM-DD place | cause | text
- [fixed: tests/test_foo.py::test_bar] YYYY-MM-DD place | cause | text
```

A `[fixed:]` path must be a real code or config check, not a .md file.
Mark a bug fixed only when the named test covers that bug on this branch.
Three open lines with one cause, or a cause that came back, is one job at the root.
No security holes, keys, customer data or private hosts here.

## Recurring (this repo, 28 Dec 2026 audit and PR 143-145 reviews)

- [open] 2026-12-28 deck_engine/studio/pagewise.py:33 | front-looks | front page LOOKS has 4 red packs; 18 other deck packs are only CLI or the older editor
- [open] 2026-12-28 deck_engine/studio/photos.py | front-photos | photos.search exists but work/ and pagewise never call it, so front-page decks get no image search
- [open] 2026-12-28 deck_engine/engine.py:157 | craft-skip | engine.preview skips the craft critic, so the front page never runs it
- [open] 2026-12-28 deck_engine/studio/skills_builtin | skill-zh | 12 built-in skills ask in Chinese, so an English request got Chinese questions
- [open] 2026-12-28 deck_engine/studio/pagewise.py | silent-fallback | a variant whose pages have no model canvas still lands in alts as if it were designed (PR 143 e80ba7a). No guard on this branch; canvas_alt lives on #143
- [open] 2026-12-28 deck_engine/studio/same.py | repair-worse | a repair loop wrote every round to the download file, so a worse last round won (PR 145 4ee6aa7). No guard on this branch; the keep-best write lives on #145
- [open] 2026-12-28 deck_engine/studio/look_up.py | wiki-search | live search kept only Wikipedia because junk Bing hits were filtered. tests/test_look_up_search.py keeps a matching non-wiki hit, not the live junk-feed case
- [open] 2026-12-28 tests/test_same_mode.py | fixture-tuned | same_see tests passed on the author's slides and failed on new ones (PR 145 4ee6aa7). Holdout tests live on #145
- [open] 2026-12-28 tests/test_dsh_discover.py | env-leak | DSH pick left DECK_STUDIO_PROVIDER and a dummy key in the process, so later CI tests hit DeepSeek 401. The restore lives on #144
- [fixed: scripts/pstack_lint.py::check_orphan_pack] 2026-12-28 scripts/pstack_lint.py | orphan-growth | a new deck pack not in pagewise.LOOKS fails CI
- [fixed: scripts/pstack_lint.py::check_zh_only_skill] 2026-12-28 scripts/pstack_lint.py | skill-lang | a new built-in skill that is Chinese-only fails CI
- [fixed: tests/test_pstack_lint.py::test_ok_on_failure_past] 2026-12-28 scripts/lint_past/ok_on_failure.py | ok-on-failure | returning ok true with a fails count is a success label on a junk deck (d0c02a9 mcp.py)
- [fixed: tests/test_static_js.py::test_every_static_js_file_parses] 2026-12-28 deck_engine/studio/static/work.js | broken-js | static JS that does not parse, so the front page does not load
- [fixed: tests/test_pstack_lint.py::test_preview_skips_craft_on_engine] 2026-12-28 scripts/pstack_lint.py | craft-copy | a new preview() that skips craft_doms fails CI; engine.preview itself stays open as craft-skip
- [fixed: scripts/bug_log.py] 2026-12-28 BUGS.md | bug-log | a BUGS.md line that is not the canonical form, or a fixed guard that does not exist
- [fixed: scripts/ruff_gate.py] 2026-12-28 ruff.toml | ruff-growth | new ruff findings fail; a gone row or a lower count fails until the baseline shrinks
One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.
- 2026-12-28 | open | same-pick | `variants` on hw-iron-triangle draws its content pages the same for 6 seeds (look distance 0.0 on slide 9): the spec does not opt in to `variety`, and nothing says so | deck_engine/__main__.py variants
- 2026-12-28 | open | same-pick | the KB picker always takes the best scoring page, so the same content gets the same template every time | deck_engine/studio/kb_deck.py build
- 2026-12-28 | open | look-blind | look distance reads 0.05 for a red staircase against a photo page: the grid sees where ink is, not what it is | deck_engine/studio/look.py slide_distance
- 2026-12-28 | open | writer-ceiling | the front page writer is asked for 250 to 450 characters and 2 to 4 blocks and is not told about icons, delta, highlight, target or chart notes, so no model can write a page like hw-iron-triangle (497 to 711 characters); studio/authored.py is the way round, not wired in yet | deck_engine/studio/pagewise.py WRITE, deck_engine/visuals.py SHAPES

- 2026-12-28 | fixed | kb-hidden-pdf-map | LibreOffice omits hidden slides so PDF page i was written onto slide i | kb_extract.pdf_pages, _unhide
- 2026-12-28 | fixed | kb-ph-xfrm | A placeholder with empty spPr had no box, so explode skipped it and the blank kept its words | kb_extract._xfrm, learn._shape_frame
- 2026-12-28 | fixed | kb-ph-anchor | Title valign was guessed bottom because inherited bodyPr anchor was ignored | learn._anchor
- 2026-12-28 | fixed | kb-rgb-before-resolve | Run colour used raw RGB before resolve, so lumMod 50000 on FFFFFF stayed white | learn._run_colour
- 2026-12-28 | fixed | kb-one-style-per-box | Canvas text took the largest size and the first colour and alignment | kb_canvas._text, _paras
- 2026-12-28 | fixed | kb-grad-flat | Gradient and alpha fills became an opaque solid over the photo | learn._fill
- 2026-12-28 | fixed | kb-paint-bars | White text on a coloured bar made clean() paint the bar out | kb_canvas.Pictures.clean glyphs
- 2026-12-28 | fixed | kb-page-num-field | The master's slide-number field was copied as literal # text | learn._is_page_number
- 2026-12-28 | fixed | kb-bar-dir-stacked | Horizontal stacked bars (Gantt) became vertical stacked columns | learn._plots
- 2026-12-28 | fixed | kb-nofill-series | A hidden noFill series was given a theme colour | learn._series_hidden
- 2026-12-28 | fixed | kb-combo-ymax | One value-axis max was applied to every series of a combo | learn._chart_look
- 2026-12-28 | fixed | kb-table-h0 | Stored row height 0 was read as 1 and collapsed the real rows | layouts._row_shares, kb_canvas._table
- 2026-12-28 | fixed | kb-done-anyway | Every rendered page was marked done despite critic fails and a coarse fidelity score | kb_editable.do_pptx, kb_canvas.gate
- 2026-12-28 | fixed | kb-fit-min-critic | Canvas fit_min 0.9 never reached the critic's 0.85 shrink floor, so overflow was silent | critic.py fits, layouts overflow:hidden
- 2026-12-28 | fixed | kb-overlay-dropped | Alpha/gradient wash was skipped so the raw photo was lifted and the page went dark | learn._overlay, kb_canvas._washed
- 2026-12-28 | fixed | kb-gate-few-px | Critic overflow of a few pixels rejected pages that matched the source | kb_canvas.gate OVERFLOW_SKIP
- 2026-12-28 | fixed | kb-contrast-1 | Transparent slide bg was read as black, so dark text reported contrast 1.00 | browser.py bgOf
- 2026-12-28 | fixed | kb-stub-white | Mostly-white source pages skipped the picture gate | kb_canvas._stub_picture
- 2026-12-28 | fixed | kb-lo-timeout | LibreOffice gave up at 100 s on a heavy chunk, so page pictures were missing | kb_extract.lo_timeout


- 2026-12-28 | fixed | chart-label-lookup | `_num_near` shifted Jan to Feb (7800 in January became 8100) and took 24 from a date | lookup deleted; keep model series if values are in the cited facts, else a pipe table by row name, else drop
- 2026-12-28 | fixed | fidelity-overwrite | a later round replaced a filled table with a header-only one because the picture scored higher | `_prefer_proved` and `repair_loop` keep the better proved table/chart
- 2026-12-28 | fixed | keyed-row-split | a dict keyed by column with string `c` was split into characters (Q3 2026 -> Q|3||2) | `rows_of` maps remaining keys in order; never `list(string)`
- 2026-12-28 | fixed | kpi-card-words | KPI cards kept "Year" / "Half" because a value with no figure passed `ok` | kpis items need a non-year figure from the facts; cover KPI is refilled from facts
- 2026-12-28 | fixed | empty-title-left | a dropped title slot stayed empty | fill from the plan page title
- 2026-12-28 | fixed | silent-total-rewrite | a stated table total was replaced with the row sum | deck_engine/studio/deck_like.py `_fix_table_totals` now identity; `_table_total_flags` reports
- 2026-12-28 | fixed | chart-dump-under-labels | leftover fact numbers were plotted on the sample's category labels | `_num_near` deleted; model series or a structured table, else drop
- 2026-12-28 | fixed | kpi-label-as-value | a caption that mentioned a figure was filled with a bare number | `_kpi_slot` is the sample's big-figure box only
- 2026-12-28 | fixed | header-only-plus-add | a sample table stayed a header while a second table was added | fold `add` type=table into the empty sample table; header-only fails ok
- 2026-12-28 | fixed | chrome-year-rewrite | Founded 1998 and other years not in the sample title were rewritten | `_swap_chrome` swaps years that stand in `was` only
- 2026-12-28 | fixed | section-count-from-s0 | unnumbered front matter incremented the body to 2..N | count only headings whose sample heading already had a number
- 2026-12-28 | fixed | leftover-sample-cell | a short data row left the sample cell "0" | `_fill_table` writes every open cell, including empty
- 2026-12-28 | fixed | doc-pack-type-key | gov-official / memo / report-blue raised KeyError: type | `style.resolve` defaults type and colours
- 2026-12-28 | fixed | unasked-product-derive | `*` products were emitted when the request did not ask | `derive` skips `*` unless the subject matches deriv/calculat/算出/推算
