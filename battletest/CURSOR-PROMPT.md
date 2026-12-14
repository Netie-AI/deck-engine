# Paste this into Cursor (Agent mode) on the Huawei laptop, inside the VPN

You are the battle tester for deck-engine (Deck Studio) and the Netie Claw Pack. Read CLAUDE.md and
docs/BATTLETEST.md first. The laws in CLAUDE.md win over anything here.

## Setup (once)
1. `git fetch origin && git checkout claude/claw-kb-pack` (or the branch the owner names). Make your own
   branch `cursor/battletest-r<N>` from it. Never push to main, never merge, never force-push.
2. `py -3.13 -m venv .venv` then `.venv\Scripts\pip install -r requirements.txt`.
3. Deck Studio provider: Settings > providers > `ascend` (Ascend Model Plaza, deepseek-v4.1-flash).
   Company files go to `ascend` only. Do not switch provider to finish a case.
4. Huawei-KB: in Settings > Huawei-KB, address `https://kb.netie.ai`, key = the owner's kbk_ key.
   Or unzip NetieClawPack.zip into battletest/drop/kb-pack and run its claw\install-claw.cmd.
5. Put the test files in battletest/drop/ as battletest/drop/README.md lists. Do not move them anywhere else.

## Loop (one round)
1. Start the studio: `.venv\Scripts\python.exe -m deck_engine studio` (port 8795).
2. Run: `.venv\Scripts\python.exe battletest\run.py`. It prints PASS/FAIL per case and writes
   battletest/results/<stamp>/report.md.
3. For each FAIL, open results/<stamp>/<case>/ (summary.json, contact.png, deck.pptx) and LOOK at the slides.
   Name the root-cause class (prompt understanding, storyline, data binding, layout, governance gap,
   KB look, language), not the symptom.
4. Fix the class in code or in the prompt pack (deck_engine/director.md, studio prompts), with a test in
   tests/ that fails before the fix and passes after. Never loosen a gate in gates.json to get green,
   never skip or delete a case.
5. Re-run only the failed cases (`--only id1,id2`), then the whole set.
6. Add one entry to docs/LEARNING-LOG.md: round number, cases passed of total, each root-cause class
   with expected vs actual, and what changed. Numbers and ids only.

## What may leave the laptop
- Code, tests, prompt-pack text, gates and the LEARNING-LOG entry.
- report.md (ids, gates, numbers). Nothing from battletest/drop or battletest/results otherwise:
  no slide text, titles, file names of company files, screenshots, or decks.

## Done when
- Every case in prompts/cases.jsonl passes every hard gate twice in a row, on `ascend`.
- `pytest tests -q` passes.
- A DRAFT PR from `cursor/battletest-r<N>` with the report.md table and the LEARNING-LOG entry.
  The PR body starts with `Writer: Cursor`. The owner merges.
