# Follow-up edits, challenges and ask-back

Lane of the front-page talk after a deck exists. First-draft generation and the page shell are not this file.

Code: `deck_engine/studio/work/edits.py`, hooked at the start of `desk.change`. Hand moves: `hand.move_block`, `POST .../runs/{rid}/block`.
Scenario suite: `tests/test_scenarios_edits.py` with invented papers in `tests/scenarios_edits/`.

## What a follow-up does

- Add one more point on a full page: squeeze within the readable type the engine already uses, or split onto a new page, and say which.
- A slide plus a paper: say how they relate. If the link is unclear or last year's source is missing, ask (at most 3 choices). If the person has no old report, they pick which figures matter. Then the same layout is filled with the new figures.
- A quarter report: the named quarter leads; earlier quarters stay for comparison, drawn lighter or highlighted. If those quarters are not in the papers, ask, and do not invent them.
- A brief wish (`改一下`, `好看点`): one small reversible change, and say what changed. The whole deck is not rewritten. No new figures.
- A figure that is not in the papers is blocked and named. One undo returns the parent run. A model failure keeps the previous file and says so. An empty page is not written.
- A picture sent with an edit is put on the named page, or the talk says why it was not.

## Live rerun

CI uses the stand-in in `tests/scenarios_edits/standin.py`. On a box with a real model:

```
DECK_SCENARIO_LIVE=1 DECK_STUDIO_PROVIDER=... <the key env for that provider> pytest tests/test_scenarios_edits.py -q
```

Pages are judged by governance fails (overflow, min font, empty) and by looking at the renders. The old quality score is not a pass.
