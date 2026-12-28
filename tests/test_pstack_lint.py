"""BUGS.md, pstack lint and ruff: each kept check fails on a real past mistake."""
from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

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


def _ruff():
    spec = importlib.util.spec_from_file_location("ruff_gate", RUFF)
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
    P = _lint()
    hits = P.check_ok_on_failure(ROOT, [PAST / "ok_on_failure.py"])
    assert len(hits) >= 2, hits
    assert all("ok: True" in h and "fails" in h for h in hits)
    fix = ast.parse(
        "def _build_deck(got, pptx, dest):\n"
        "    fails = (got.get('report') or {}).get('fails', 0)\n"
        "    return {'ok': fails == 0, 'path': str(pptx), 'fails': fails}\n"
    )
    assert P._ok_true_with_fails(fix, "fix.py") == []


def test_preview_skips_craft_on_engine():
    P = _lint()
    engine = ROOT / "deck_engine" / "engine.py"
    hits = P.check_preview_skips_craft(ROOT, [engine])
    body = P._fn_source(engine, "preview")
    if "craft_doms" not in body:
        assert hits and "craft_doms" in hits[0]
    else:
        assert not hits
    hits_copy = P.check_preview_skips_craft(ROOT, [PAST / "preview_skip.py"])
    assert hits_copy and "craft_doms" in hits_copy[0]
    fixed = ast.parse(
        "def preview(spec):\n"
        "    from deck_engine import critic\n"
        "    return critic.review(spec, [], [], spec, craft_doms={})\n"
    )
    assert P._preview_skips_craft(fixed, "fix.py") == []


def test_zh_only_skill_past():
    P = _lint()
    hits = P.check_zh_only_skill(PAST / "zh-only-skill")
    assert hits and "questions" in hits[0]
    assert not P.check_zh_only_skill(PAST / "zh-en-skill"), (
        "267b4bd ## Questions must not be flagged"
    )


def test_orphan_pack_past():
    P = _lint()
    hits = P.check_orphan_pack(PAST / "orphan-pack")
    assert hits and "newpack" in hits[0] and "LOOKS" in hits[0]
    assert not P.check_orphan_pack(PAST / "pack-cycle"), (
        "pack_cycle that returns every deck pack must not flag (#143 267b4bd / 7482d3d)"
    )
    partial = P.check_orphan_pack(PAST / "pack-cycle-looks")
    assert partial and "newpack" in partial[0], (
        "pack_cycle that only returns LOOKS must still flag packs it does not yield"
    )


def test_pstack_gate_fails_when_baseline_stale():
    P = _lint()
    base = dict(P.live_sets(ROOT))
    base["orphan-pack"] = list(base["orphan-pack"]) + ["stale-pack-that-never-existed"]
    bad = P.gate(ROOT, base)
    assert any("stale-pack-that-never-existed" in m and "only shrink" in m for m in bad), bad


def test_ruff_gate():
    probe = subprocess.run([sys.executable, "-m", "ruff", "--version"], capture_output=True, text=True)
    if probe.returncode != 0:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("ruff is not installed on CI")
        pytest.skip("ruff is not installed")
    r = _run(RUFF)
    assert r.returncode == 0, r.stdout + r.stderr


def test_ruff_gate_fails_when_baseline_stale():
    probe = subprocess.run([sys.executable, "-m", "ruff", "--version"], capture_output=True, text=True)
    if probe.returncode != 0:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("ruff is not installed on CI")
        pytest.skip("ruff is not installed")
    R = _ruff()
    now = R._run(ROOT)
    now_map = {R._key(p, c): n for (p, c), n in now.items()}
    inflated = dict(now_map)
    inflated["deck_engine/engine.py E999"] = 3
    bad = R.gate(ROOT, inflated, now)
    assert any("E999" in m and "only shrink" in m for m in bad), bad
    gone = dict(now_map)
    gone["no_such_file.py F401"] = 1
    bad = R.gate(ROOT, gone, now)
    assert any("no_such_file.py" in m and "file is gone" in m for m in bad), bad
