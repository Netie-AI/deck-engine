# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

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
