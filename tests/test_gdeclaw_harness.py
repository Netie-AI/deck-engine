"""The Claw grader shares the studio pass bar. No engine call, no network."""
from __future__ import annotations

import ast
import json
from pathlib import Path

from deck_engine.studio.gdeclaw_plugin import harness


def _clean(score=80, **extra):
    report = {"fails": 0, "score": score, "untraced": [], "leaks": []}
    report.update(extra)
    return report


def test_score_80_passes_and_lists_the_grade_keys():
    out = harness.grade(_clean(80))
    assert out["pass"] is True
    assert out["reasons"] == []
    assert out["score"] == 80.0
    assert out["minutes"] is None
    assert list(out) == [
        "pass", "fails", "untraced", "leaks", "score", "placeholders", "minutes", "reasons",
    ]


def test_score_79_fails():
    out = harness.grade(_clean(79))
    assert out["pass"] is False
    assert out["score"] == 79.0
    assert "score below 80" in out["reasons"]


def test_one_untraced_fails():
    out = harness.grade(_clean(untraced=[{"figure": "12"}]))
    assert out["pass"] is False
    assert out["untraced"] == 1


def test_one_leak_fails():
    out = harness.grade(_clean(leaks=[{"kind": "name"}]))
    assert out["pass"] is False
    assert out["leaks"] == 1


def test_a_placeholder_in_text_fails():
    out = harness.grade(_clean(), text="total {{units}}")
    assert out["pass"] is False
    assert out["placeholders"] == 1


def test_minutes_10_fails_and_9_9_passes():
    slow = harness.grade(_clean(), minutes=10)
    fast = harness.grade(_clean(), minutes=9.9)
    assert slow["pass"] is False and slow["minutes"] == 10
    assert fast["pass"] is True and fast["minutes"] == 9.9


def test_none_report_fails():
    out = harness.grade(None)
    assert out["pass"] is False
    assert out["reasons"] == ["no studio report"]
    assert out["fails"] == 0 and out["score"] == 0.0


def test_governance_fail_stays_fail_when_the_score_is_high():
    out = harness.grade(_clean(96, fails=1))
    assert out["pass"] is False
    assert out["fails"] == 1
    assert "governance fails" in out["reasons"]
    nested = harness.grade({"report": {"fails": 2, "score": 99}, "leaks": []})
    assert nested["pass"] is False and nested["fails"] == 2 and nested["score"] == 99.0


def test_nested_untraced_is_counted_when_the_top_list_is_empty():
    report = {
        "untraced": [],
        "leaks": [],
        "report": {"score": 80, "fails": 0, "untraced": [{"figure": "9"}]},
    }
    out = harness.grade(report)
    assert out["untraced"] == 1
    assert out["pass"] is False


def test_skills_only_request_has_no_address_and_no_placeholder():
    req = harness.skills_only_request()
    blob = json.dumps(req)
    assert req["mode"] == "skills-only"
    assert "@" not in blob and "{{" not in blob
    assert req["brief"].count(".") == 1
    assert "fictional" in req["brief"]
    assert [n["name"] for n in req["numbers"]] == [
        "fictional closed items", "fictional on-time share",
    ]
    assert req["gates"] == {
        "fails": 0,
        "untraced": 0,
        "leaks": 0,
        "score_min": 80,
        "placeholders": 0,
        "minutes_max": 10,
    }


def test_install_copies_harness_beside_the_plugin(tmp_path, monkeypatch):
    import importlib.util
    from deck_engine.studio.gdeclaw_plugin import plugin
    monkeypatch.setattr(plugin, "hook_console", lambda: [])
    dest = plugin.install(home=tmp_path)
    copied = dest / "harness.py"
    assert copied.is_file()
    spec = importlib.util.spec_from_file_location("copied_harness", copied)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.grade({"fails": 0, "score": 80, "untraced": [], "leaks": []})
    assert out["pass"] is True
    loaded = plugin.load_harness()
    assert loaded.skills_only_request()["mode"] == "skills-only"


def test_harness_imports_neither_the_engine_nor_the_network():
    src = Path(harness.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    banned = {"deck_engine", "socket", "http", "urllib", "requests", "httpx", "aiohttp", "ssl"}
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    assert banned.isdisjoint(found)
