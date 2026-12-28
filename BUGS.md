# Bugs

One line per bug found outside the task in hand. Rule: Netie DR-0005.
Format (enforced by `python scripts/bug_log.py check`):

```
- [open] YYYY-MM-DD place | cause | text
- [#123] YYYY-MM-DD place | cause | text
- [fixed: tests/test_foo.py::test_bar] YYYY-MM-DD place | cause | text
```

A `[fixed:]` path must be a real code or config check, not a .md file.
Three open lines with one cause, or a cause that came back, is one job at the root.
No security holes, keys, customer data or private hosts here.

## Recurring (this repo, 28 Dec 2026 audit and PR 143-145 reviews)

- [open] 2026-12-28 deck_engine/studio/pagewise.py:33 | front-looks | front page LOOKS has 4 red packs; 18 other deck packs are only CLI or the older editor
- [open] 2026-12-28 deck_engine/studio/photos.py | front-photos | photos.search exists but work/ and pagewise never call it, so front-page decks get no image search
- [open] 2026-12-28 deck_engine/engine.py:157 | craft-skip | engine.preview skips the craft critic, so the front page never runs it
- [open] 2026-12-28 deck_engine/studio/skills_builtin | skill-zh | 12 built-in skills ask in Chinese, so an English request got Chinese questions
- [fixed: scripts/pstack_lint.py::check_orphan_pack] 2026-12-28 scripts/pstack_lint.py | orphan-growth | a new deck pack not in pagewise.LOOKS fails CI
- [fixed: scripts/pstack_lint.py::check_zh_only_skill] 2026-12-28 scripts/pstack_lint.py | skill-lang | a new built-in skill that is Chinese-only fails CI
- [fixed: tests/test_pstack_lint.py::test_ok_on_failure_past] 2026-12-28 scripts/lint_past/ok_on_failure.py | ok-on-failure | returning ok true with a fails count is a success label on a junk deck
- [fixed: tests/test_pstack_lint.py::test_silent_fallback_past] 2026-12-28 scripts/lint_past/silent_fallback.py | silent-fallback | offering arrange() as a model-designed alternative
- [fixed: tests/test_pstack_lint.py::test_repair_worse_past] 2026-12-28 deck_engine/keep_best.py | repair-worse | a repair loop that writes out.pptx each round left the worse last file
- [fixed: tests/test_pstack_lint.py::test_wiki_only_search_past] 2026-12-28 tests/test_look_up_search.py | wiki-search | search() with only Wikipedia, or dropping a matching non-wiki hit
- [fixed: tests/test_static_js.py::test_static_js_parses] 2026-12-28 deck_engine/studio/static/work.js | broken-js | static JS that does not parse, so the front page does not load
- [fixed: tests/test_pstack_lint.py::test_fixture_tuned_past] 2026-12-28 scripts/lint_past/test_see_tuned.py | fixture-tuned | see/detect tests that only pass on the slides they were tuned on
- [fixed: tests/test_pstack_lint.py::test_keep_best_does_not_return_a_worse_last_round] 2026-12-28 deck_engine/keep_best.py | repair-keep | keep_best.pick must return the highest score, not the last round
- [fixed: tests/test_pstack_lint.py::test_preview_skips_craft_past] 2026-12-28 scripts/pstack_lint.py | craft-copy | a new preview() that skips craft_doms fails CI
- [fixed: scripts/bug_log.py] 2026-12-28 BUGS.md | bug-log | a BUGS.md line that is not the canonical form, or a fixed guard that does not exist
- [fixed: scripts/ruff_gate.py] 2026-12-28 ruff.toml | ruff-growth | new ruff findings fail; the baseline can only shrink
