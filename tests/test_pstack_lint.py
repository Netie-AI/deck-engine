"""BUGS.md, pstack lint and ruff: each new check fails on a real past mistake."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from deck_engine.keep_best import pick

ROOT = Path(__file__).resolve().parents[1]
LINT = ROOT / "scripts" / "pstack_lint.py"
BUG = ROOT / "scripts" / "bug_log.py"
RUFF = ROOT / "scripts" / "ruff_gate.py"
PAST = ROOT / "scripts" / "lint_past"


def _lint():
    spec = importlib.util.spec_from_file_location("pstack_lint", LINT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(script: Path, *args, cwd=None):
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd or ROOT, capture_output=True, text=True,
    )


def test_bug_log_check():
    r = _run(BUG, "check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip().startswith("ok ")


def test_pstack_lint_live_tree():
    r = _run(LINT, "check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_pstack_prove_each_rule_fails_on_past_mistake():
    r = _run(LINT, "prove")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ok prove" in r.stdout


def test_ok_on_failure_past():
    r = _run(LINT, "prove")
    assert r.returncode == 0, r.stdout
    P = _lint()
    hits = P.check_ok_on_failure(ROOT, [PAST / "ok_on_failure.py"])
    assert hits and "ok: True" in hits[0] and "fails" in hits[0]


def test_silent_fallback_past():
    P = _lint()
    hits = P.check_silent_fallback(ROOT, [PAST / "silent_fallback.py"])
    assert hits and "arrange()" in hits[0]


def test_repair_worse_past():
    P = _lint()
    hits = P.check_repair_worse(ROOT, [PAST / "repair_worse.py"])
    assert hits and "keep_best.pick" in hits[0]


def test_wiki_only_search_past():
    P = _lint()
    hits = P.check_wiki_only_search(ROOT, [PAST / "wiki_only_search.py"])
    assert hits and "Wikipedia" in hits[0]


def test_zh_only_skill_past():
    P = _lint()
    hits = P.check_zh_only_skill(PAST / "zh-only-skill")
    assert hits and "Chinese only" in hits[0]


def test_orphan_pack_past():
    P = _lint()
    hits = P.check_orphan_pack(PAST / "orphan-pack")
    assert hits and "newpack" in hits[0] and "LOOKS" in hits[0]


def test_preview_skips_craft_past():
    P = _lint()
    hits = P.check_preview_skips_craft(ROOT, [PAST / "preview_skip.py"])
    assert hits and "craft_doms" in hits[0]


def test_fixture_tuned_past():
    P = _lint()
    hits = P.check_fixture_tuned(ROOT, [PAST / "test_see_tuned.py"])
    assert hits and "holdout" in hits[0]


def test_keep_best_does_not_return_a_worse_last_round():
    assert pick([(8.0, "blank"), (81.0, "sample"), (61.0, "recolour")]) == "sample"
    assert pick([(50.0, "a"), (50.0, "b")]) == "a"
    with pytest.raises(ValueError):
        pick([])


def test_ruff_gate():
    probe = subprocess.run([sys.executable, "-m", "ruff", "--version"], capture_output=True, text=True)
    if probe.returncode != 0:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("ruff is not installed on CI")
        pytest.skip("ruff is not installed")
    r = _run(RUFF)
    assert r.returncode == 0, r.stdout + r.stderr
