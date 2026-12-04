"""Every checked App Studio template (app_studio/kinds/<kind>/) keeps scoring 100 on its own fictional data, as
CLAUDE.md requires: 0 fails and 0 warnings from the static checks, and again with the headless Chrome walk (every
screen clicked, network blocked). A new kind folder is picked up here without a test change.

A template whose queries count back from today (date('now')) says "As of YYYY-MM-DD" in its data README; the test
moves every date in its files by the days since then, so the template is checked as it was written and the gate does
not start failing on a later date with no change to the code."""
from __future__ import annotations

import datetime as dt
import re
import shutil

import pytest

from app_studio import pack as K
from app_studio.__main__ import _build, load_dir

KINDS = [k["key"] for k in K.all_kinds() if k["template"]]


DAY = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
MONTH = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")


def as_of(folder):
    m = re.search(r"As of (\d{4}-\d{2}-\d{2})", (folder / "README.md").read_text(encoding="utf-8"))
    return dt.date.fromisoformat(m.group(1)) if m else None


def moved(text, days, months):
    def day(m):
        return (dt.date(int(m[1]), int(m[2]), int(m[3])) + dt.timedelta(days=days)).isoformat()

    def month(m):
        n = int(m[1]) * 12 + int(m[2]) - 1 + months
        return f"{n // 12:04d}-{n % 12 + 1:02d}"
    return MONTH.sub(month, DAY.sub(day, text))


def data_today(kind, tmp):
    """The template's data folder, with its dates moved to today when its README gives an as-of date."""
    src = K.data_dir(kind)
    base = as_of(src)
    if base is None:
        return src
    today = dt.date.today()
    days = (today - base).days
    months = (today.year * 12 + today.month) - (base.year * 12 + base.month)
    dst = tmp / "data"
    shutil.copytree(src, dst)
    for f in dst.glob("*.csv"):
        f.write_text(moved(f.read_text(encoding="utf-8"), days, months), encoding="utf-8")
    return dst


def test_dates_move_by_days_and_months():
    assert moved("2026-11-30,2027-02-06,2026-11,id 12-34", 3, 1) == "2026-12-03,2027-02-09,2026-12,id 12-34"
    assert moved("2026-12-31", 1, 0) == "2027-01-01"


def _check(kind, out, browser):
    sets, files = load_dir([str(data_today(kind, out.parent))])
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
