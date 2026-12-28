# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

- 2026-12-28 | fixed | sankey-gantt-dropped | _chart_values looked for items/links so every sankey (flows) and gantt (start/end) was dropped | pagewise._chart_values
- 2026-12-28 | fixed | half-year-scrubbed | _public blanked real labels H1 H2 H100 as if they were fact ids | pagewise._public / _hide_ids
- 2026-12-28 | fixed | fact-card-title-repeat | page_from_facts with no colon used the start of the body as the card title | pagewise._card_item
- 2026-12-28 | fixed | empty-chart-to-table | a chart whose series had no values was swapped into an empty table after tidy | pagewise._tidy / drawable
- 2026-12-28 | fixed | fact-id-on-slide | cards used H40 and "系统按 ... 算出" on the page | pagewise.slide / page_from_facts
- 2026-12-28 | fixed | preview-abort-on-llm-deadline | leftover model time of 0 skipped Chrome, so layout check and slide JPEGs were placeholders | pagewise.safe_preview
- 2026-12-28 | fixed | delta-guess-gap | fill_deltas took a target gap or a mixed-unit footnote as a baseline and wrote +93.4pt / +1.7pt | pagewise.fill_deltas
- 2026-12-28 | fixed | empty-table-kept | a table of null cells was still drawn | pagewise._tidy
- 2026-12-28 | fixed | md-table-prefix | text before the first pipe shifted markdown table columns | pagewise._md_table
- 2026-12-28 | fixed | judge-preview-mock | judge revert test stubbed engine.preview after salvage used safe_preview, so CI render failed | tests/test_judge.py
- 2026-12-28 | fixed | plan-14-page-fail | a 14-page request fell to floor_plan of 6 pages with the request as the cover | pagewise.floor_plan
- 2026-12-28 | fixed | layout-check-starved | compose ate the layout-check reserve so preview timed out | pagewise.write
- 2026-12-28 | fixed | parse-data-prose | parse_data guessed series from sentences, markdown without a header, and 2025Q1 | pagewise.parse_data
- 2026-12-28 | fixed | delta-target-unit | fill_deltas used a target as the baseline and glued long units | pagewise.fill_deltas
- 2026-12-28 | fixed | bubble-unmix-nameless | mixed-unit check skipped bubbles and dropped a series with no unit in its name | pagewise._unmix_chart
- 2026-12-28 | fixed | split-as-second-design | a left-rail split of the same canvas was offered as a second design | pagewise.cheap_design
- 2026-12-28 | fixed | house-preview-timeout | house _onto refused a good page when leftover preview time ran out | hand._onto
- 2026-12-28 | fixed | call-no-cap | one remaining complete() could still take the whole leftover budget | provider.timeout
- 2026-12-28 | fixed | preview-timeout-ok | timed-out preview rebuilt as ok true fails 0 and ranked clean | pagewise.finish
- 2026-12-28 | fixed | provider-no-deadline | one model call ran 176s and ate the 180s budget | provider.timeout
- 2026-12-28 | fixed | proof-small-zero | 0 and filler chart cells passed as small numbers | Proof.ok
- 2026-12-28 | fixed | prove-keeps-title | unproved title fell back to unproved message and stayed | pagewise.prove
- 2026-12-28 | fixed | date-needs-year | real dates without a year were treated as invented figures | deck_like._date_keys
- 2026-12-28 | fixed | prose-ungrounded | figure-free invented claims passed Proof.ok | Proof.ok
- 2026-12-28 | fixed | mix-ferry-words | mixed units used a ferry word list instead of the units | hand._mix
- 2026-12-28 | fixed | house-invents-slots | house adapt filled currency, deltas and a gantt the facts did not give | hand._scrub
- 2026-12-28 | fixed | ground-skips-titles | ground skipped titles and house figures; a growth percent did not match the cited numbers | pagewise.ground
- 2026-12-28 | fixed | house-timeout-discard | house layout timeout threw away dressed pages | desk._kb_first
- 2026-12-28 | fixed | designs-second-pipeline | a second design repeated compose and timed out to designs 1 | pagewise.cheap_design
- 2026-12-28 | fixed | deadline-before-judge | finally cleared the deadline so judge ran unbounded | desk._make
- 2026-12-28 | fixed | parse-flat-years | a year in a sentence became a chart value; one bad cell dropped a category across series | pagewise.parse_data
- 2026-12-28 | fixed | preview-bad-block | one fishbone or a short series crashed engine.preview and lost the deck | pagewise.safe_preview
- 2026-12-28 | fixed | fact-table-repeat | the same source table was on five pages and other tables unused | pagewise.share_facts
- 2026-12-28 | fixed | model-delta-units | KPI deltas trusted the model; % vs pt and target-met were wrong | pagewise.fill_deltas
- 2026-12-28 | fixed | mixed-axis-waterfall | a chart mixed units on one axis; a waterfall started at zero not the baseline | pagewise._unmix_chart
- 2026-12-28 | fixed | dense-review-thin | a dense review left pages thin, without icons, charts or an agenda | pagewise.want_dense
- 2026-12-28 | fixed | layout-check-timeout | a 14-page layout check never finished so failures were not repaired | pagewise.layout_reserve
- 2026-12-28 | fixed | source-filename | the source line was the uploaded file name | pagewise._source
