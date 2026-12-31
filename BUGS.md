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
- [fixed: .github/workflows/netiedeck.yml] 2026-12-28 .github/workflows/netiedeck.yml | exe-selftest-silent | the build shell stopped at the failed self-test before it printed selftest.txt
- [open] 2026-12-28 packaging/netiedeck.py | exe-selftest-windows | the built exe self-test failed once on combined-test (ad464d9, empty selftest.txt at 16s) and passed on the next commit (1e20e61); it passes on Linux from source
- [fixed: tests/test_taste.py::test_the_pages_called_slop_are_faulted_and_get_louder] 2026-12-29 deck_engine/studio/formbank.py | form-too-big-for-the-text | a form drawn for a packed page was filled with a short text and kept its 14 to 16px type, so the boxes stood half empty (founder: font small, slop)
- [fixed: tests/test_taste.py::test_the_pages_called_slop_are_faulted_and_get_louder] 2026-12-29 deck_engine/studio/taste.py | judge-blind-to-dull | governance and the dense check gave those pages full marks: they ask whether a page is broken, not whether it speaks
- [fixed: tests/test_taste.py::test_one_sentence_cut_in_pieces_and_said_twice_is_faulted] 2026-12-29 deck_engine/studio/taste.py | judge-blind-to-dull | the first taste judge skipped free pages, so pages with one sentence cut in pieces and said twice scored 100
- [fixed: tests/test_taste.py::test_a_difference_is_not_shown_as_a_percentage] 2026-12-29 deck_engine/studio/authored.py | difference-shown-as-percent | a table showed +47,000.0% for a change of 13%: the figure guard proves that a number exists, not that its unit is right
- [fixed: tests/test_formbank.py::test_old_words_reach_neither_the_prompt_nor_the_new_page] 2026-12-29 deck_engine/studio/formbank.py | old-words-in-a-form | a bank saved with the wording kept sent the old page's words to the model and left them on the new page when the writer skipped a box
- [fixed: tests/test_taste.py::test_a_figure_is_never_cut_by_a_line_break] 2026-12-29 deck_engine/studio/bloom.py | figure-cut-by-a-break | a headline broke at the comma inside 12,400
- [open] 2026-12-29 deck_engine/studio/trace.py | unit-not-proved | in kpis, text and chart units a proved number with a wrong unit still passes
- [fixed: tests/test_taste.py::test_more_is_drawn_than_shown] 2026-12-29 deck_engine/studio/work/front.py | page-choice-by-first-fit | the front page drew four forms and showed four, also when one was weak
- [fixed: tests/test_playbook.py::test_a_ready_made_app_can_be_started_from_the_chat_without_papers_or_a_model] 2026-12-29 deck_engine/studio/static/work.js | web-for-own-figures | with the web on by default a report on this month's staffing could start with no papers, and the web cannot know those figures
- [fixed: tests/test_front.py::test_written_papers_become_a_deck_and_not_one_page_four_ways] 2026-12-29 deck_engine/studio/work/front.py | deck-hijacked-by-looks | with a written paper and a plain request for a ppt the front page drew one message four ways and never wrote the deck
- [fixed: tests/test_suite.py::test_a_figure_that_cannot_be_read_on_a_deep_head_is_a_fault] 2026-12-29 deck_engine/browser.py | contrast-blind-to-marks | the contrast check read the line and not the marked words in it, so a red figure on a red head passed
- [fixed: tests/test_agent.py::test_five_circles_become_as_many_as_the_data_has] 2026-12-29 deck_engine/studio/formbank.py | form-never-grows | a form drawn for five told the writer never to give more, so the sixth item was dropped without a word
- [fixed: tests/test_agent.py::test_five_circles_become_as_many_as_the_data_has] 2026-12-29 deck_engine/layouts.py | circle-is-no-ground | white words on a red circle of a free page were reported as unreadable, so a good page was refused
- [fixed: tests/test_agent.py::test_a_range_that_was_set_is_the_range_that_is_drawn] 2026-12-29 deck_engine/charts.py | preview-not-in-powerpoint | an axis range or a bar gap that was set was rounded out in the preview and never reached the PowerPoint chart
- [fixed: tests/test_suite.py::test_one_deck_many_designs_then_a_colleague_uses_it_with_other_papers] 2026-12-29 deck_engine/studio/work/desk.py | pick-only-a-note | choosing a look wrote a note and changed nothing on the deck
- [open] 2026-12-29 deck_engine/html.py | pale-tabs | the section tabs that are not active have a contrast of 1.5 on paper
No security holes, keys or customer data here.

- [fixed: tests/test_any_sample.py::test_explicit_search_uses_every_source] 2026-12-28 deck_engine/studio/look_up.py | search-timeout | search ran 29-378 s; model calls used 32k tokens and a 900 s provider timeout (look_up.gather, desk._ask)
- [fixed: tests/test_any_sample.py::test_news_google_is_not_a_source] 2026-12-28 deck_engine/studio/look_up.py | news-google-stub | Google News RSS links stayed on news.google.com and saved nothing (11 byte pages) (look_up.search, look_up.is_source)
- [fixed: tests/test_any_sample.py::test_topic_terms_are_not_place_aliases] 2026-12-28 deck_engine/studio/look_up.py | cjk-half-split | Chinese runs of 6+ chars were cut in half; queries and fits used the halves (look_up._parts, look_up.queries)
- [fixed: tests/test_any_sample.py::test_model_judges_fetched_page] 2026-12-28 deck_engine/studio/look_up.py | judge-fallback | a failed or empty model judge still kept the page (look_up.gather, look_up._judge)
- [fixed: tests/test_any_sample.py::test_snippet_keeps_a_page_whose_title_lacks_query_words] 2026-12-28 deck_engine/studio/look_up.py | search-recall | no-model all-or-nothing fits dropped on-topic pages; a model never saw hits that failed the word check (look_up.score, look_up.gather)
- [fixed: tests/test_any_sample.py::test_named_place_pages_are_kept_over_foreign_papers] 2026-12-28 deck_engine/studio/look_up.py | place-not-required | unspaced CJK missed 马来西亚; pages without the named place outranked on-topic ones; junk filled the fetch list (look_up._places, look_up.score, look_up._rank)
- [fixed: tests/test_any_sample.py::test_fetch_keeps_going_past_readable_off_topic_pages] 2026-12-28 deck_engine/studio/look_up.py | rank-drop-wiki | a few passing snippets hid Wikipedia; fetch stopped at 8 readable off-topic pages so heat-pump saved nothing (look_up._rank, look_up._pool_pages)
- [fixed: tests/test_any_sample.py::test_heat_pump_germany_keeps_the_germany_page] 2026-12-28 deck_engine/studio/look_up.py | place-prefix | first 4 CJK chars or first spaced word was treated as a place; contig-4 rejected spaced subject words (look_up._places, look_up.score, look_up._more_queries)
- [open] 2026-12-29 deck_engine/studio/pagewise.py | model-page-shape | #143 lets a model place the boxes of a page and judges the picture; it works against its own copy of pagewise and was not brought over (branch cursor/model-designed-pages-8392, kept)
- [fixed: tests/test_suite.py::test_dense_from_the_chat_wears_the_deck_designs_too] 2026-12-29 deck_engine/studio/dense_mode.py | preview-is-not-the-page | a dense page was stored without its own geometry, so any later change made it overflow
- [fixed: tests/test_pitch.py::test_each_pitch_example_renders_with_no_fails] 2026-12-29 deck_engine/html.py | false-alarm | a statement line in a tall serif was reported as overflowing at any size
- [fixed: tests/test_visual_presets.py::test_netie_pitch_visual_honesty_dense_targets_and_all_14_presets] 2026-12-29 deck_engine/html.py | contrast-blind-to-marks | the unit on a dark tile stayed dark grey (2.67); old, found by the new check of marked words
- [fixed: tests/test_agent.py::test_steps_and_the_cards_under_them_grow_together_whatever_the_draw] 2026-12-29 deck_engine/studio/fit.py | form-never-grows | one draw in three gave the path a sixth step and left five cards under it
- [fixed: tests/test_learnkit.py::test_a_chinese_sentence_is_not_a_term_and_there_are_three_questions_at_most] 2026-12-29 deck_engine/studio/learnkit/knowledge.py | question-without-sense | the plan card asked what a piece of the sentence means, in English, as a fourth question
- [fixed: tests/test_learnkit.py::test_after_brief_asks_sources_from_plan_and_papers] 2026-12-29 deck_engine/studio/learnkit/knowledge.py | question-without-sense | the plan card asked where a month in the papers comes from
- [fixed: tests/test_playbook.py::test_the_annotator_stops_on_a_mark_that_is_not_exact] 2026-12-29 docs/guide/annotate.py | look-blind | a guide picture marked a button that was covered by the message box
- [fixed: tests/test_suite.py::test_a_long_title_stays_clear_of_the_chapter_in_the_corner] 2026-12-29 deck_engine/layouts.py | corner-not-reserved | a long title ran under the chapter label in packs whose tabs have a bar of their own
- [open] 2026-12-29 tests/golden | golden-linux-drift | on this Linux VM, retail-board, portfolio-matrix and before-after slides differ from tests/golden by more than 0.012; the same diffs fail on claude/one-version
- [fixed: tests/test_workbook.py::test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is] 2026-12-29 doc_studio/workbook/demo.py | workbook-example-drift | manpower-review findings say 11 month actual is 211% of plan; expected.json still says 210%; the same mismatch fails on claude/one-version
- [fixed: tests/test_same_map.py::test_the_answer_to_a_card_fills_both_boxes] 2026-12-29 deck_engine/studio/deck_like.py | boxes-without-kin | a dense sample page went to the model as loose boxes, so a light model put one card's name over another card's lines
- [fixed: tests/test_same_map.py::test_the_room_of_a_card_name_ends_where_its_lines_start] 2026-12-29 deck_engine/studio/deck_like.py | room-ignores-inner-box | the name of a card was given the room of the whole card and ran over its lines
- [fixed: tests/test_same_map.py::test_a_finished_file_with_covered_text_is_never_ok] 2026-12-29 deck_engine/studio/deck_like.py | ok-not-measured | the report said ok with text over text, too long text and mixed cards
- [fixed: tests/test_same_map.py::test_a_blank_to_fill_is_not_a_short_label] 2026-12-29 deck_engine/studio/deck_like.py | placeholder-as-label | a box with "xx" in the sample took two characters at most
- [fixed: tests/test_same_map.py::test_a_proved_table_survives_an_empty_second_answer] 2026-12-29 deck_engine/studio/deck_like.py | guard-never-ran | keeping the fuller proved table looked for slots in the wrong dict, so an empty second answer won
- [fixed: tests/test_same_map.py::test_a_row_left_bare_goes_back_and_is_never_ok] 2026-12-29 deck_engine/studio/deck_like.py | ok-not-measured | a light model left 13 boxes of a dense page empty and the report did not say so
- [open] 2026-12-29 tests/test_render.py | golden-chrome | approved slide PNGs differ from this Linux Chrome by more than 0.012; the same diffs fail on claude/one-version fb02994
- [fixed: tests/test_workbook.py::test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is] 2026-12-29 tests/test_workbook.py | month-share | manpower-review expected findings still say 211 percent; the demo now writes 210 percent; same fail on claude/one-version fb02994
- [fixed: tests/test_studio_zh.py::test_deck_load_does_not_wait_on_google_fonts] 2026-12-29 deck_engine/studio/static/index.html | fonts-block-load | /deck/ loaded Inter and Fraunces from Google Fonts, so a stalled fonts.gstatic.com request kept window load from firing and Playwright goto timed out waiting for load
- [fixed: tests/test_studio_zh.py::test_deck_load_does_not_wait_on_google_fonts] 2026-12-29 deck_engine/studio/static/studio.js | preview-block-load | lazyImg set src on a detached image before window load, so a cold format-preview render held /deck/ load and the fonts test timed out at 30s under a full suite
- [fixed: tests/test_agent.py::test_a_refused_design_is_said_and_the_page_is_kept] 2026-12-29 deck_engine/studio/work/desk.py | silent-swap | when every design tool call is refused the wish goes to the page rewriter and the answer says the page was changed, not that the design was not; also makes tests/test_agent.py::test_what_a_person_types_under_a_deck_goes_to_the_tools fail about 1 run in 4
- [open] 2026-12-29 tests/golden/linux | golden-drift | retail-board, portfolio-matrix and before-after differ from the linux goldens by 0.016 to 0.035 on this machine; the same three fail on claude/one-version fb02994
- [fixed: tests/test_workbook.py::test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is] 2026-12-29 doc_studio/workbook/examples/expected.json | figure-drift | manpower-review now reports 11 month actual as 210% of plan; expected.json still says 211%; the same fail is on claude/one-version fb02994
- [open] 2026-12-29 tests/test_render.py | golden-chrome | four golden slides differ on this VM (retail-board, hw-business-review, portfolio-matrix, before-after); the same diffs stand on claude/one-version fb02994
- [fixed: tests/test_workbook.py::test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is] 2026-12-29 tests/test_workbook.py | manpower-211 | manpower-review expected 210% and the book now says 211%; the same mismatch stands on claude/one-version fb02994
- [open] 2026-12-29 tests/test_render.py | linux-golden-fonts | on this Linux VM, goldens retail-board, portfolio-matrix and before-after differ from the approved PNGs; the same diffs fail on origin/main
- [fixed: tests/test_workbook.py::test_a_half_is_shown_the_way_excel_shows_it_whatever_the_last_bit_is] 2026-12-29 tests/test_workbook.py | linux-percent-round | on this Linux VM, manpower-review reports 211% where the saved finding is 210%; the same miss fails on origin/main
- [fixed: tests/test_same_hand.py::test_a_wish_changes_the_file_and_the_deck_is_not_written_again] 2026-12-30 deck_engine/studio/work/desk.py | rewrite-for-an-edit | "add a row" to a deck in the format of a sample wrote the whole deck again, and right things from the last version were gone
- [fixed: tests/test_same_hand.py::test_a_card_moves_and_a_lane_left_with_one_card_is_still_a_lane] 2026-12-30 deck_engine/studio/same_map.py | boxes-without-kin | a lane left with one card was no longer read as a lane
- [fixed: tests/test_tiles.py::test_the_words_of_every_example_lead_to_its_lane] 2026-12-31 deck_engine/studio/work/brief.py | skill-before-ready | the ERP example of the front page is read as purchase papers for a deck, because the word for purchasing triggers the skill po-pack and its output stops ready.match; the plan card then asks for papers
- [fixed: tests/test_sent_once.py::test_every_line_of_a_paper_stands_once_in_a_question] 2026-12-31 deck_engine/studio/work/desk.py | echo-in-prompt | the material of a form holds the program's own files (index.sqlite, ontology.json, project.json) and every line of the paper a second time as remembered lines; a short transcript is sent twice in each question
- [fixed: tests/test_nobody_answers.py::test_a_question_nobody_answers_costs_a_stated_number_of_calls] 2026-12-31 deck_engine/studio/kb_fill.py | retry-storm | a key at its limit gets about 12 questions for one: ask() tries three times and each try walks the whole chain again with a retry
- [fixed: tests/test_plan_sort.py::test_keep_the_names_is_not_read_as_no_names] 2026-12-31 deck_engine/studio/require.py | words-across-clauses | "do not scatter it. Keep the names" was read as "no names", so customers and projects were taken off the pages
- [fixed: tests/test_plan_sort.py::test_a_head_in_new_words_is_not_a_lost_row] 2026-12-31 deck_engine/studio/deck_like.py | head-counted-as-row | a table whose head got new words always failed with "table dropped rows"
- [open] 2026-12-31 deck_engine/studio/same_fidelity.py | score-is-look-only | the fidelity score says how like the sample a page looks; an unusable page and one a person accepted differ by two points, so no loop should steer by it alone
- [fixed: tests/test_plan_sort.py::test_a_box_that_begins_below_a_lane_by_chance_is_no_row_of_it] 2026-12-31 deck_engine/studio/same_map.py | chance-neighbour | a box far below a narrow lane that began at the same place was read as a row of that lane
- [fixed: tests/test_plan_sort.py::test_a_mistake_that_stays_is_asked_about_and_then_named_never_handed_over_as_done] 2026-12-31 deck_engine/studio/plan_pack.py | dead-model-path | the old path that let the model fill slots by number is only reached by tests/test_plan_live*.py since plan_sort; delete both together
- [open] 2026-12-31 deck_engine/studio/work/router.py | move-while-busy | a chat can be moved into a project while its job runs; the folder goes away and the job ends in FileNotFoundError
- [fixed: tests/test_sent_once.py::test_uploads_ask_nothing_and_a_paper_is_read_once_by_the_work_that_needs_it] 2026-12-31 deck_engine/studio/project_space.py | upload-asks-model | every upload indexes all papers of the project again with the model, inside the upload request, and an unusable answer goes through the whole model chain; the page waits
- [fixed: tests/test_nobody_answers.py::test_an_answer_nobody_can_use_is_said_in_plain_words] 2026-12-31 deck_engine/studio/work/desk.py | raw-error-text | a model that does not answer shows '没有做成：RuntimeError: the model gave no usable JSON ...' in the chat, developer English to a reader of Chinese
- [open] 2026-12-31 deck_engine/studio/work/desk.py | swap-rule-zh | the rule kept after a swap is Chinese in an English project ('第 3 页：Columns 换成Bars')
- [open] 2026-12-31 deck_engine/studio/static/work.css | phone-send-wrap | at 390 px the send button of the big box drops to a second line on the left
- [open] 2026-12-31 deck_engine/studio/same.py:995 | openapi-500 | GET /openapi.json answers 500: the request model Vary is a class inside a function, so pydantic cannot find it by name. Pages do not use it
- [fixed: tests/test_page_flaws.py::test_a_new_page_holds_every_line_it_was_given] 2026-12-31 deck_engine/studio/same_hand.py | words-lost-in-pattern | a new page copies the look of a cell; when that cell had a bold word, the second half of every line pair in a row through all columns was lost without a word
- [fixed: tests/test_page_flaws.py::test_a_covered_cell_that_stands_on_its_own_again_shows_no_hidden_colour] 2026-12-31 deck_engine/studio/deck_like.py | hidden-cell-fill | a cell covered by a merge keeps a fill nobody saw; standing on its own again it was dark under dark words
- [open] 2026-12-31 deck_engine/studio/refs.py | viewer-pdf-letters | the PDF that LibreOffice 24 writes puts letters of clean Chinese runs on top of each other here and there, its own PNG of the same page is right; plan_pack draws PNGs now, render_libreoffice (previews of every other deck) still goes through the PDF
- [open] 2026-12-31 deck_engine/studio/same.py | shelf-not-in-plan-pack | make() hands a plan pack over before it reads `how`, so what the knowledge shelf gives never reaches the two pages
