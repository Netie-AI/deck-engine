# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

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
- 2026-12-28 | fixed | icons-all-or-nothing | _icons dropped every icon in a list when one item had no match | pagewise._icons
- 2026-12-28 | fixed | canvas-icons-skipped | own_slide returned before _icons so canvas pages had no icons | pagewise.own_slide
- 2026-12-28 | fixed | shapes-no-icon | SHAPES for tiles, cards, bullets and process never offered icon | visuals.SHAPES
- 2026-12-28 | fixed | dense-budget-thin | dense writer was told 250-450 chars and never offered icon, delta, highlight, target or chart notes | dense_mode.WRITE
- 2026-12-28 | fixed | dense-clip-mid-sentence | clip tore a sentence when no punctuation sat in the window | dense_mode.clip
- 2026-12-28 | fixed | dense-repeat-cards | cards on one page repeated the same lines | dense_mode.assemble
- 2026-12-28 | fixed | dense-invent-owner | owner and date columns appeared when the notes did not name them | dense_mode.assemble
- 2026-12-28 | fixed | dense-relabel-metric | a title renamed a measure (a contract as revenue) | dense_mode.keep_label
- 2026-12-28 | fixed | dense-recipe-without-data | a named page form was used when the notes could not fill it | dense_mode.pick_recipe
- 2026-12-28 | fixed | authored-empty-table | blank() dropped column keys so every table rendered empty | not copied; exhibits fill cells
- 2026-12-28 | fixed | dense-thousands-split | splitting on ASCII comma tore 8,600 so 合同额 never became a metric | dense_mode.metrics_code
- 2026-12-28 | fixed | dense-pad-leftover | thin pages were padded with leftover notes restated as bullets | dense_mode.densify
- 2026-12-28 | fixed | dense-unproved-stays | a figure still wrong after retry stayed on the page | dense_mode.cut
- 2026-12-28 | fixed | keep_label-repeat | keep_label restated a measure the title already named, then clip dropped the figure | dense_mode.keep_label
- 2026-12-28 | fixed | clip-drop-figure | English clip cut at a space, dropped a figure, or left a hanging preposition | dense_mode.clip
- 2026-12-28 | fixed | csv-not-table | comma- and tab-separated rows were read as headings and bullets | dense_mode.read
- 2026-12-28 | fixed | taste-dead | taste learning was never used and recipes were claimed to shape layout without setting form | dense_mode.assign_recipes
- 2026-12-28 | fixed | clip-label-midword | KPI and base labels were cut mid-word | dense_mode.clip_label
- 2026-12-28 | fixed | series-first-last | a two-year series compared the first point to the last instead of the same period a year earlier | dense_mode.series_from
- 2026-12-28 | fixed | cut-page-only | prove_faults used the page's lines so a split section cut real figures and left blank KPIs | dense_mode.cut
- 2026-12-28 | fixed | keep_label-garble | keep_label still inserted labels into titles | dense_mode.assemble
- 2026-12-28 | fixed | csv-1020 | 1,020 split a CSV row, and plan lines with commas became a table | dense_mode.read
- 2026-12-28 | fixed | print-L16 | KPI feet printed internal line ids; clip cut 1,020 and hanging per | dense_mode.clip
- 2026-12-28 | fixed | card-first-metric | a whole-paragraph line put the first metric and first clauses on every card | dense_mode.assemble
- 2026-12-28 | fixed | writer-delta-mixed | a writer delta compared two different measures on one chart | dense_mode.bind_writer_fields
- 2026-12-28 | fixed | goal-marked-met | a once-only target equal to the value was treated as a met result | dense_mode.metrics_from
- 2026-12-28 | fixed | plan-cut-owners | plan pages dropped actions and missed owners that differed in case | dense_mode.assemble
- 2026-12-28 | fixed | line-id-cjk | \\b missed L17 next to CJK; thousands join broke a 5-col CSV | dense_mode.read
- 2026-12-28 | fixed | fit-count-garble | _fit_count turned 19个百分点 into 1three个百分点 | dense_mode.assemble
- 2026-12-28 | fixed | writer-target-zero | a writer target of 0 replaced the code's 25-minute target | dense_mode.bind_writer_fields
- 2026-12-28 | fixed | line-id-eats-words | LINE_ID ate any preceding word, including L1 cache | dense_mode.drop_ids
- 2026-12-28 | fixed | plan-split-dates | a plan section split across pages and dropped due 30 April 2027 | dense_mode.plan_fix
