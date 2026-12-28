# Bugs

One line per bug found outside the task in hand. Rule: Netie `docs/decisions/DR-0005-log-bugs-then-fix-the-cause.md`.
Format: `- YYYY-MM-DD | open or fixed | cause-slug | what happens | where`. Three open lines with one cause means one fix at the root.
No security holes, keys or customer data here.

- 2026-12-28 | fixed | search-timeout | search ran 29-378 s; model calls used 32k tokens and a 900 s provider timeout | look_up.gather, desk._ask
- 2026-12-28 | fixed | news-google-stub | Google News RSS links stayed on news.google.com and saved nothing (11 byte pages) | look_up.search, look_up.is_source
- 2026-12-28 | fixed | cjk-half-split | Chinese runs of 6+ chars were cut in half; queries and fits used the halves | look_up._parts, look_up.queries
- 2026-12-28 | fixed | judge-fallback | a failed or empty model judge still kept the page | look_up.gather, look_up._judge
- 2026-12-28 | fixed | search-recall | no-model all-or-nothing fits dropped on-topic pages; a model never saw hits that failed the word check | look_up.score, look_up.gather
- 2026-12-28 | fixed | place-not-required | unspaced CJK missed 马来西亚; pages without the named place outranked on-topic ones; junk filled the fetch list | look_up._places, look_up.score, look_up._rank
- 2026-12-28 | fixed | rank-drop-wiki | a few passing snippets hid Wikipedia; fetch stopped at 8 readable off-topic pages so heat-pump saved nothing | look_up._rank, look_up._pool_pages
- 2026-12-28 | fixed | place-prefix | first 4 CJK chars or first spaced word was treated as a place; contig-4 rejected spaced subject words | look_up._places, look_up.score, look_up._more_queries
