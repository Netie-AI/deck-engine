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
- [fixed: tests/test_same_mode.py::test_write_best_replaces_last_round] 2026-12-28 deck_engine/studio/same.py | repair-worse | a repair loop wrote every round to the download file, so a worse last round won
- [open] 2026-12-28 deck_engine/studio/look_up.py | wiki-search | live search kept only Wikipedia because junk Bing hits were filtered. tests/test_look_up_search.py keeps a matching non-wiki hit, not the live junk-feed case
- [fixed: tests/test_same_mode.py::test_heldout_line_chart_is_not_a_guessed_column] 2026-12-28 tests/test_same_mode.py | fixture-tuned | same_see tests passed on the author's slides and failed on new ones; holdout fixtures now fail a guessed chart
- [open] 2026-12-28 tests/test_dsh_discover.py | env-leak | DSH pick left DECK_STUDIO_PROVIDER and a dummy key in the process, so later CI tests hit DeepSeek 401. The restore lives on #144
- [fixed: scripts/pstack_lint.py::check_orphan_pack] 2026-12-28 scripts/pstack_lint.py | orphan-growth | a new deck pack not in pagewise.LOOKS fails CI
- [fixed: scripts/pstack_lint.py::check_zh_only_skill] 2026-12-28 scripts/pstack_lint.py | skill-lang | a new built-in skill that is Chinese-only fails CI
- [fixed: tests/test_pstack_lint.py::test_ok_on_failure_past] 2026-12-28 scripts/lint_past/ok_on_failure.py | ok-on-failure | returning ok true with a fails count is a success label on a junk deck (d0c02a9 mcp.py)
- [fixed: tests/test_static_js.py::test_every_static_js_file_parses] 2026-12-28 deck_engine/studio/static/work.js | broken-js | static JS that does not parse, so the front page does not load
- [fixed: tests/test_pstack_lint.py::test_preview_skips_craft_on_engine] 2026-12-28 scripts/pstack_lint.py | craft-copy | a new preview() that skips craft_doms fails CI; engine.preview itself stays open as craft-skip
- [fixed: scripts/bug_log.py] 2026-12-28 BUGS.md | bug-log | a BUGS.md line that is not the canonical form, or a fixed guard that does not exist
- [fixed: scripts/ruff_gate.py] 2026-12-28 ruff.toml | ruff-growth | new ruff findings fail; a gone row or a lower count fails until the baseline shrinks
- [open] 2026-12-28 deck_engine/__main__.py | same-pick | variants on hw-iron-triangle draws its content pages the same for 6 seeds (look distance 0.0 on slide 9): the spec does not opt in to variety, and nothing says so
- [open] 2026-12-28 deck_engine/studio/kb_deck.py | same-pick | the KB picker always takes the best scoring page, so the same content gets the same template every time
- [open] 2026-12-28 deck_engine/studio/look.py | look-blind | look distance reads 0.05 for a red staircase against a photo page: the grid sees where ink is, not what it is
- [open] 2026-12-28 deck_engine/studio/pagewise.py | writer-ceiling | the front page writer is asked for 250 to 450 characters and 2 to 4 blocks and is not told about icons, delta, highlight, target or chart notes, so no model can write a page like hw-iron-triangle; studio/authored.py is the way round, not wired in yet
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_extract.py | kb-hidden-pdf-map | LibreOffice omits hidden slides so PDF page i was written onto slide i
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_extract.py | kb-ph-xfrm | A placeholder with empty spPr had no box, so explode skipped it and the blank kept its words
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-ph-anchor | Title valign was guessed bottom because inherited bodyPr anchor was ignored
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-rgb-before-resolve | Run colour used raw RGB before resolve, so lumMod 50000 on FFFFFF stayed white
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-one-style-per-box | Canvas text took the largest size and the first colour and alignment
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-grad-flat | Gradient and alpha fills became an opaque solid over the photo
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-paint-bars | White text on a coloured bar made clean() paint the bar out
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-page-num-field | The master's slide-number field was copied as literal # text
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-bar-dir-stacked | Horizontal stacked bars (Gantt) became vertical stacked columns
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-nofill-series | A hidden noFill series was given a theme colour
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/learn.py | kb-combo-ymax | One value-axis max was applied to every series of a combo
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/layouts.py | kb-table-h0 | Stored row height 0 was read as 1 and collapsed the real rows
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_editable.py | kb-done-anyway | Every rendered page was marked done despite critic fails and a coarse fidelity score
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/critic.py | kb-fit-min-critic | Canvas fit_min 0.9 never reached the critic's 0.85 shrink floor, so overflow was silent
- [fixed: tests/test_kb_convert.py::test_alpha_overlay_keeps_the_picture_in_the_art] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-overlay-dropped | Alpha/gradient wash was skipped so the raw photo was lifted and the page went dark
- [fixed: tests/test_kb_convert.py::test_no_art_does_not_bake_page_words_into_a_washed_picture] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-wash-no-blank | A washed picture with no blank art was dropped because from_blank crop failed; fall back to the raw blob
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-gate-few-px | Critic overflow of a few pixels rejected pages that matched the source
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/browser.py | kb-contrast-1 | Transparent slide bg was read as black, so dark text reported contrast 1.00
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_canvas.py | kb-stub-white | Mostly-white source pages skipped the picture gate
- [fixed: tests/test_kb_convert.py] 2026-12-28 deck_engine/studio/kb_extract.py | kb-lo-timeout | LibreOffice gave up at 100 s on a heavy chunk, so page pictures were missing
- [fixed: tests/test_same_mode.py::test_chart_keeps_model_series_when_values_are_in_the_facts] 2026-12-28 deck_engine/studio/deck_like.py | chart-label-lookup | _num_near shifted Jan to Feb (7800 in January became 8100) and took 24 from a date
- [fixed: tests/test_same_mode.py::test_shifted_chart_series_is_not_held] 2026-12-28 deck_engine/studio/deck_like.py | chart-shift-held | a series shifted across months was kept because each number appeared somewhere in the facts
- [fixed: tests/test_same_mode.py::test_prefer_proved_keeps_a_filled_table] 2026-12-28 deck_engine/studio/deck_like.py | fidelity-overwrite | a later round replaced a filled table with a header-only one because the picture scored higher
- [fixed: tests/test_same_mode.py::test_keyed_table_rows_map_by_column_and_do_not_split_characters] 2026-12-28 deck_engine/studio/rows.py | keyed-row-split | a dict keyed by column with string c was split into characters, or mapped by key insertion order
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | kpi-card-words | KPI cards kept Year / Half because a value with no figure passed ok
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | empty-title-left | a dropped title slot stayed empty
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | silent-total-rewrite | a stated table total was replaced with the row sum
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | chart-dump-under-labels | leftover fact numbers were plotted on the sample's category labels
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | kpi-label-as-value | a caption that mentioned a figure was filled with a bare number
- [fixed: tests/test_same_mode.py] 2026-12-28 deck_engine/studio/deck_like.py | header-only-plus-add | a sample table stayed a header while a second table was added
- [fixed: tests/test_doc_like.py::test_chrome_replaces_names_and_years_without_regard_to_case] 2026-12-28 doc_studio/like.py | chrome-year-rewrite | header and key-figures years stayed on the sample year; distant years such as Founded 1998 stay
- [fixed: tests/test_doc_like.py::test_section_count_starts_at_the_first_numbered_heading] 2026-12-28 doc_studio/like.py | section-count-from-s0 | unnumbered front matter incremented the body to 2..N
- [fixed: tests/test_doc_like.py] 2026-12-28 doc_studio/like.py | leftover-sample-cell | a short data row left the sample cell 0
- [fixed: tests/test_doc_like.py] 2026-12-28 deck_engine/style.py | doc-pack-type-key | gov-official / memo / report-blue raised KeyError: type
- [fixed: tests/test_doc_like.py] 2026-12-28 deck_engine/studio/deck_like.py | unasked-product-derive | star products were emitted when the request did not ask
- [fixed: tests/test_same_mode.py::test_image_uri_labels_jpeg_and_png] 2026-12-28 deck_engine/studio/any_sample.py | jpeg-as-png | vision check sent JPEG bytes labelled as PNG, so the shim rejected every page
- [fixed: tests/test_same_mode.py::test_fidelity_flags_empty_title_region_and_overlap] 2026-12-28 deck_engine/studio/same_fidelity.py | missing-title-false | layout check reported missing_title on pages whose title words were present in split OCR boxes
- [fixed: tests/test_authored.py] 2026-12-28 deck_engine/studio/authored.py | length-told-not-kept | authored.blank gave block titles the length of their neighbours, fill measured each by itself
- [fixed: tests/test_formbank.py::test_a_powerpoint_page_becomes_a_form_and_is_filled_in_place] 2026-12-28 deck_engine/studio/kb_fill.py | geometry-read-as-figure | line spacing and column widths of a canvas box were judged as figures and good text was removed
- [fixed: tests/test_formbank.py::test_a_real_office_deck_is_read_page_by_page] 2026-12-28 deck_engine/studio/formbank.py | group-dropped | without a page picture the converter leaves out every group with the words in it; the form bank then called the page empty
- [open] 2026-12-28 deck_engine/__main__.py | same-pick | variants on hw-iron-triangle draws content pages the same for 6 seeds
- [open] 2026-12-28 deck_engine/studio/kb_deck.py | same-pick | the KB picker always takes the best scoring page
- [open] 2026-12-28 deck_engine/studio/look.py | look-blind | look distance reads 0.05 for a red staircase against a photo page
- [open] 2026-12-28 deck_engine/studio/pagewise.py | writer-ceiling | the front-page writer is asked for 250 to 450 characters and is not told about icons, delta, highlight, target or chart notes
- [fixed: .github/workflows/netiedeck.yml] 2026-12-28 .github/workflows/netiedeck.yml | exe-selftest-silent | the build shell stopped at the failed self-test before it printed selftest.txt
- [open] 2026-12-28 packaging/netiedeck.py | exe-selftest-windows | the built exe self-test failed once on combined-test (ad464d9, empty selftest.txt at 16s) and passed on the next commit (1e20e61); it passes on Linux from source
One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.
- 2026-12-28 | open | same-pick | `variants` on hw-iron-triangle draws its content pages the same for 6 seeds (look distance 0.0 on slide 9): the spec does not opt in to `variety`, and nothing says so | deck_engine/__main__.py variants
- 2026-12-28 | open | same-pick | the KB picker always takes the best scoring page, so the same content gets the same template every time | deck_engine/studio/kb_deck.py build
- 2026-12-28 | open | look-blind | look distance reads 0.05 for a red staircase against a photo page: the grid sees where ink is, not what it is | deck_engine/studio/look.py slide_distance
- 2026-12-28 | open | writer-ceiling | the front page writer is asked for 250 to 450 characters and 2 to 4 blocks and is not told about icons, delta, highlight, target or chart notes, so no model can write a page like hw-iron-triangle (497 to 711 characters); studio/authored.py is the way round, not wired in yet | deck_engine/studio/pagewise.py WRITE, deck_engine/visuals.py SHAPES
- 2026-12-28 | fixed | length-told-not-kept | authored.blank gave block titles the length of their neighbours, fill measured each by itself | authored.blank
- 2026-12-28 | fixed | geometry-read-as-figure | line spacing and column widths of a canvas box were judged as figures and good text was removed | kb_fill._strings
- 2026-12-28 | fixed | group-dropped | without a page picture the converter leaves out every group with the words in it; the form bank then called the page empty | formbank.standing (kb_canvas.slide still does it for its other callers)
- 2026-12-28 | fixed | exe-selftest-silent | the build shell stopped at the failed self-test before it printed selftest.txt, so the exe job failed twice with no reason shown | .github/workflows/netiedeck.yml
- 2026-12-28 | open | exe-selftest-windows | the self-test of the built exe failed once each on two branches and passed when run again; it passes on Linux from source. The next failure will show why | packaging/netiedeck.py selftest
- 2026-12-29 | fixed | form-too-big-for-the-text | a page form drawn for a packed page was filled with a short text and kept its 14 to 16px type, so the boxes stood half empty (founder: font small, slop) | studio/taste.py settle and judge, studio/layers.py; probe tests/probes/taste/slop-2026-12-28.json
- 2026-12-29 | fixed | judge-blind-to-dull | governance and the dense check gave those pages full marks: they ask whether a page is broken, not whether it speaks | studio/taste.py judge (`voice`: share of the sheet filled by type and charts)
- 2026-12-29 | fixed | difference-shown-as-percent | a table showed "+47,000.0%" for a change of 13%: the figure guard proves that a number exists, not that its unit is right | studio/authored.py _table
- 2026-12-29 | fixed | old-words-in-a-form | a bank saved with the wording kept sent the old page's words to the model and left them on the new page when the writer skipped a box | studio/formbank.py clean, load, write
- 2026-12-29 | fixed | figure-cut-by-a-break | a headline broke at the comma inside 12,400 | studio/bloom.py head
- 2026-12-29 | open | unit-not-proved | the same guard gap in kpis, text and chart units: a proved number with a wrong unit passes | studio/trace.py
- 2026-12-29 | fixed | page-choice-by-first-fit | the front page drew four forms and showed four, also when one was weak; it now draws up to ten and shows the best four | studio/work/front.py best_of
- 2026-12-29 | fixed | judge-blind-to-dull | the taste judge skipped free pages, so four pages with one sentence cut in pieces and said twice scored 100 | studio/taste.py FREE_VOICE and echo; probe tests/probes/taste/echo-2026-12-29.json
- 2026-12-29 | fixed | web-for-own-figures | with the web on by default, "this month's staffing, for the boss" could start with no papers, and the web cannot know those figures | static/work.js ownFigures; tests/test_playbook.py
- 2026-12-29 | fixed | deck-hijacked-by-looks | with a written paper and "make me a ppt", the front page drew one message four ways and never wrote the deck; it only stayed hidden while the model left out the claim | studio/work/front.py story; tests/test_front.py
