"""Every checked App Studio template (app_studio/kinds/<kind>/) keeps scoring 100 on its own fictional data, as
CLAUDE.md requires: 0 fails and 0 warnings from the static checks, and again with the headless Chrome walk (every
screen clicked, network blocked). A new kind folder is picked up here without a test change.

A template whose queries count back from today (date('now')) says "As of YYYY-MM-DD" in its data README; the CLI
and this test move every date in its files by the days since then (pack.data_today, tests/test_app_asof.py), so the template is checked as it was written and the gate does
not start failing on a later date with no change to the code."""
from __future__ import annotations

import pytest

from app_studio import pack as K
from app_studio.__main__ import _build, template_data

KINDS = [k["key"] for k in K.all_kinds() if k["template"]]


def _check(kind, out, browser):
    sets, files = template_data(kind)
    assert sets, f"{kind}: the template folder has no data"
    return _build(K.spec(kind), sets, files, out, browser)


def _bad(rep):
    return [f"{i['severity']} {i['rule']}: {i.get('msg', '')}" for i in rep["issues"] if i["severity"] in ("fail", "warn")]


def test_there_are_templates():
    assert {"insights", "crm"} <= set(KINDS)


@pytest.mark.parametrize("kind", KINDS)
def test_template_scores_100_without_the_browser(kind, tmp_path):
    rep = _check(kind, tmp_path / "app", False)
    assert rep["score"] == 100 and rep["fails"] == 0 and rep["warns"] == 0, _bad(rep)
    for t in rep["data"]["tables"]:   # every table read in full
        assert t["rows"] == t["of"], t


@pytest.mark.parametrize("kind", KINDS)
def test_template_scores_100_with_the_browser_walk(kind, tmp_path, needs_browser):
    out = tmp_path / "app"
    rep = _check(kind, out, True)
    assert not [i for i in rep["issues"] if i["rule"] == "run"], "the browser walk did not run"
    assert rep["score"] == 100 and rep["fails"] == 0 and rep["warns"] == 0, _bad(rep)
    assert list((out / "_check").glob("*.png")), "the walk saved no screenshot"
