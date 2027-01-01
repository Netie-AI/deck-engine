"""Whole-number percents in workbook findings use ROUND, not SQLite printf.

SQLite printf('%.0f', 210.83) truncates to 210 on some builds and rounds to 211 on others.
The manpower review finding is 25.3 / 12.0 = 210.83%, which must read 211% on every computer.
"""
import sqlite3
from pathlib import Path

from doc_studio.workbook import demo

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "doc_studio" / "workbook" / "examples" / "review.json"


def test_sqlite_printf_whole_percent_is_not_portable():
    con = sqlite3.connect(":memory:")
    printed = con.execute("SELECT printf('%.0f%%', 100.0 * 25.3 / 12.0)").fetchone()[0]
    rounded = con.execute("SELECT CAST(ROUND(100.0 * 25.3 / 12.0) AS INT) || '%'").fetchone()[0]
    assert rounded == "211%"
    # the finding SQL must not depend on printf rounding
    sql = REVIEW.read_text(encoding="utf-8")
    plan = (ROOT / "doc_studio" / "workbook" / "plan.py").read_text(encoding="utf-8")
    assert "printf('%.0f%%'" not in sql
    assert "printf('%.0f%%'" not in plan
    assert "CAST(ROUND(100.0 * a / p) AS INT)" in sql
    assert printed in {"210%", "211%"}


def test_manpower_review_findings_keep_the_rounded_percent(tmp_path):
    got = demo.one(demo.example("manpower-review"), tmp_path / "m", check=False)
    titles = got["figures"]["findings"]
    assert "bad: 11 月实际是计划的 211%" in titles, titles
    assert "bad: 白桦部 全年预计超额度 37%" in titles, titles
    assert got["moved"] == [], got["moved"]
