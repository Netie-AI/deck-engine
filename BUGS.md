# Bugs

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
- 2026-12-29 | open | page-choice-by-first-fit | the front page draws four forms and shows four, also when one is weak; it should draw eight from forms, bloom and layers and take the best four | studio/work/front.py, use studio/taste.py choose
