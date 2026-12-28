# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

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
- 2026-12-28 | fixed | kb-contrast-1 | Transparent slide bg was read as black, so dark text reported contrast 1.00 | browser bgOf, kb_canvas CONTRAST_UNKNOWN
- 2026-12-28 | fixed | kb-stub-white | Mostly-white source pages skipped the picture gate | kb_canvas._stub_picture
- 2026-12-28 | fixed | kb-lo-timeout | LibreOffice gave up at 100 s on a heavy chunk, so page pictures were missing | kb_extract.lo_timeout

