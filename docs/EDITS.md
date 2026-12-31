# Follow-up edits, challenges and ask-back

Lane of the front-page talk after a deck exists. First-draft generation and the page shell are not this file.

Code: `deck_engine/studio/work/edits.py`, hooked at the start of `desk.change`. Hand moves: `hand.move_block`, `POST .../runs/{rid}/block`.
Scenario suite: `tests/test_scenarios_edits.py` with invented papers in `tests/scenarios_edits/`.

## What a follow-up does

- Add one more point on a full page: use the words the person named. Shrink type within the readable minimum (never under 14px), or split onto a new page with the full text. Sentences are never cut. The same rule holds when a block moves to another page.
- A slide plus a paper: detected when a paper is uploaded onto a similar slide, not only from a few fixed phrases. Say how they relate. If the link is unclear or last year's source is missing, ask (at most 3 choices). If the person has no old report, they pick which figures matter. Each figure keeps its own label. When last year's slide is weekly and this year's paper is annual, old weekly tables are dropped and the reply says so. Every page is rebuilt from the new paper. The cover title and subtitle are rebuilt from the new paper. A plan question, a note, a figure or a staff detail stays only when the new paper supports it. A block stays only when every figure, Latin name and Chinese pair is in the new paper. Wording overlap is not enough. Years, old figures and old questions leave the cover, the other pages, the speaker notes and the saved plan (`asks`, `meta`). A page is not dropped unless the reply says so. Rebuilt pages take the paper's real lines and figures. A content page with fewer than 2 real items is merged into the page beside it, and the reply says so. Figures keep the thousands separators from the paper. The source line names the new paper.
- A quarter report: the named quarter leads; earlier quarters stay for comparison, drawn lighter or highlighted. Units come from the papers (单, 人次, and so on). Thousands separators stay. If those quarters are not in the papers, ask, and do not invent them.
- A brief wish keeps every figure and the full meaning of each title. `改一下` changes structure and keeps each page's own conclusion. The conclusion is shown once, not copied into the key message. `好看点` changes the look (layout, hierarchy, emphasis). The two wishes do different work. The whole deck is not rewritten. No new figures.
- A question about a page (`现在第 2 页是哪一页？`) is answered from the deck. A question about the page's data is answered in plain sentences from that page's figures, table rows and chart values. The file is not changed. Explicit no-edit wording (`只回答，不要修改`) is read-only even when the question mark is not at the end. A polite edit (`可以把第 2 页再加一点吗？`) still edits. When the desk is waiting for an answer to its own ask-back, the next line still goes to that change, even if it ends with a question mark.
- A figure that is not in the papers is blocked and named. One undo returns the parent run. A model failure keeps the previous file and says so. An empty page is not written.
- A picture sent with an edit is put on the named page, or the talk says why it was not.
- The viewer shows the last chat reply. A line typed in the bottom chat waits until the drag or the last job is done, including while the progress card is showing, then shows the reply that was accepted and refreshes the page now open. If the server still says the last job is running, the line waits and is sent again. A file opened from Results uses the same editable viewer, with chat. An uploaded paper opens a preview when clicked. A PowerPoint paper shows page thumbnails.
- Repair shots are labelled with the real picture type (JPEG stays JPEG).

## Live rerun

CI uses the stand-in in `tests/scenarios_edits/standin.py`. On a box with a real model:

```
DECK_SCENARIO_LIVE=1 DECK_STUDIO_PROVIDER=... <the key env for that provider> pytest tests/test_scenarios_edits.py -q
```

Pages are judged by governance fails (overflow, min font, empty) and by looking at the renders. The old quality score is not a pass.
