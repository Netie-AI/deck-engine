"""Template data whose queries count back from today (date('now')) is moved to today when the CLI or a test loads it,
so a template does not drop below 100 as its fictional data ages (issue #34)."""
from __future__ import annotations

import datetime as dt
import shutil

from app_studio import pack as K
from app_studio.__main__ import _build, load_dir


def test_dates_move_by_days_and_months():
    assert K.moved("2026-11-30,2027-02-06,2026-11,id 12-34", 3, 1) == "2026-12-03,2027-02-09,2026-12,id 12-34"
    assert K.moved("2026-12-31", 1, 0) == "2027-01-01"


def test_a_folder_without_an_as_of_date_is_used_as_it_is(tmp_path):
    assert K.as_of(K.data_dir("insights")) is None
    assert K.data_today(K.data_dir("insights"), tmp_path) == K.data_dir("insights")


def _aged(tmp_path, days):
    """The CRM data as if it had been written `days` days earlier (same as running the template `days` later)."""
    src = K.data_dir("crm")
    base = K.as_of(src)
    assert base is not None
    dst = tmp_path / "aged"
    shutil.copytree(src, dst)
    for f in dst.glob("*.csv"):
        f.write_text(K.moved(f.read_text(encoding="utf-8"), -days, 0), encoding="utf-8")
    readme = dst / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace(base.isoformat(), (base - dt.timedelta(days=days)).isoformat()),
                      encoding="utf-8")
    return dst


def _score(folder, out):
    sets, files = load_dir([str(folder)])
    return _build(K.spec("crm"), sets, files, out, False)


def test_aged_crm_data_rots_unless_moved_to_today(tmp_path):
    aged = _aged(tmp_path, 120)
    stale = _score(aged, tmp_path / "stale")
    assert stale["score"] < 100 and any(i["rule"] == "sql-empty" for i in stale["issues"])
    work = tmp_path / "work"
    work.mkdir()
    fresh = _score(K.data_today(aged, work), tmp_path / "fresh")
    assert fresh["score"] == 100 and fresh["warns"] == 0, [i["msg"] for i in fresh["issues"] if i["severity"] != "info"]
