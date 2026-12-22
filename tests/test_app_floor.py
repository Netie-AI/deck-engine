"""The rules floor (app_studio/floor.py) for a person without a key: a tracker is about the table with a status, an owner
and a due date, says what is overdue, and scores 100 on the fictional sample files."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from app_studio.runtime import server
from app_studio import floor, work
from app_studio.__main__ import _build, load_dir, template_data
from deck_engine.studio import data as D

OPS = Path(__file__).resolve().parents[1] / "examples" / "inputs" / "ops-review-zh"


def make(sets, files, kind, lang, out):
    spec = floor.spec({"kind": kind, "lang": lang, "title": work.title_of(kind, lang, "", files, "", sets)}, sets)
    return spec, _build(spec, sets, files, out, False)


def bad(rep):
    return [f"{i['severity']} {i['rule']}: {i['msg']}" for i in rep["issues"] if i["severity"] in ("fail", "warn")]


def test_a_tracker_is_about_the_issue_list_not_the_longest_table(tmp_path):
    sets, files = load_dir([str(OPS)])
    spec, rep = make(sets, files, "tracker", "zh", tmp_path / "app")
    assert rep["score"] == 100, bad(rep)
    assert spec["app"]["title"] == "问题清单事项跟踪"
    main = next(t for t in spec["tables"].values() if t["label"] == "问题清单")
    assert main["edit"] and main["label_one"] == "问题" and main["columns"][main["title"]]["label"] == "问题"
    assert main["columns"]["status"]["options"] == ["未开始", "处理中", "已关闭"]            # workflow order
    assert main["columns"]["status"]["default"] == "未开始"
    actions = next(t for t in spec["tables"].values() if t["label"] == "行动项")
    assert actions["edit"] and "owner" in actions["columns"]                                 # one filter works on both
    assert not next(t for t in spec["tables"].values() if t["label"] == "站点月度KPI").get("edit")
    assert {"board", "overview"} <= {s["id"] for s in spec["screens"]} and [f["param"] for f in spec["filters"]] == ["owner", "status"]


def test_open_and_overdue_are_counted_from_the_rows(tmp_path):
    today = dt.date.today()
    day = lambda n: (today + dt.timedelta(days=n)).isoformat()
    csv = "title,status,owner,due\n" + "\n".join(f"{t},{s},{o},{day(n)}" for t, s, o, n in (
        ("Fix the gate", "Open", "Ana", -3), ("Order parts", "In progress", "Ben", 2), ("Close the audit", "Done", "Ana", -9), ("Paint", "Open", "Ben", 30)))
    sets = D.parse("tasks.csv", csv.encode(), set())
    spec, rep = make(sets, [], "tracker", "en", tmp_path / "app")
    assert rep["score"] == 100, bad(rep)
    con = server.read_conn(tmp_path / "app" / "app.db")          # as the app asks: "now" is the day here, not in Greenwich
    free = {"owner": None, "status": None}
    assert con.execute(spec["queries"]["state"]["sql"], free).fetchone()[:] == (3, 1, 1)
    assert con.execute(spec["queries"]["totals"]["sql"], {"owner": "Ana", "status": None}).fetchone()[:] == (2,)      # the filter reaches every figure
    rows = con.execute(spec["queries"]["by_due"]["sql"], free).fetchall()
    assert [r[1] for r in rows] == ["Fix the gate", "Order parts", "Paint", "Close the audit"] and [r[-1] for r in rows] == [3, None, None, None]
    con.close()


def test_a_task_list_with_empty_notes_is_a_table_not_a_form():
    sets, _files = template_data("tracker")
    assert not sets[0].get("grid") and len(sets[0]["rows"]) == 36


@pytest.mark.parametrize("header,adds", [("成本(万元)", True), ("成本占比(%)", False), ("期末库存金额", False), ("准时率(%)", False)])
def test_a_chinese_header_decides_what_adds_up(header, adds):
    rows = [{"站点": s, header: v} for s, v in (("东湖", 1.5), ("西港", 2.5), ("北园", 3.5))]
    c = next(c for c in D.finish("x", rows, set())["columns"] if c["key"] == header)
    assert floor.additive("t_2", {"type": floor.col_type(c, rows), "label": header}) is adds
