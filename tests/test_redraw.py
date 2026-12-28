"""Notes and pictures to what the pages are drawn from: figures are proved, faults go back, nothing is drawn half read."""
import json
from pathlib import Path

import pytest

from deck_engine import schema
from deck_engine.studio import bloom, redraw

ROOT = Path(__file__).resolve().parents[1]
SHEET = json.loads((ROOT / "examples" / "panorama-library-zh.json").read_text("utf-8"))["slides"][0]
SETS = {"m": [{"month": str(i), "cost": v} for i, v in enumerate((117.7, 116.5, 113.8, 111.1), 6)]}
NOTES = "Cost per order fell every month. Bulk buying saved 23.5 per part. Decide on 2 night shifts."
GOOD = {"claim": "成本四个月都在降，降到111.1元", "metric": "单工单成本", "unit": "元", "series": [["6", 117.7], ["7", 116.5], ["8", 113.8], ["9", 111.1]],
        "drivers": [{"title": "集中采购", "value": "23.5元", "text": "每件省下"}, {"title": "自动巡检", "value": "88.8%", "text": "编的"}], "ask": "是否增加夜班"}


def test_notes_become_pages_and_an_invented_figure_is_taken_out():
    c, out = redraw.content(NOTES, lambda p: json.dumps(GOOD, ensure_ascii=False), SETS)
    assert [d["title"] for d in c["drivers"]] == ["集中采购"] and any("88.8" in x for x in out)
    got = bloom.pick(c, 12, 1)
    assert got["pages"] and any(a["need"] == "drivers" for a in got["asks"])
    assert schema.validate(bloom.deck(c, got["pages"])) == []


def test_one_wrong_point_drops_the_whole_series():
    bad = {**GOOD, "series": [["6", 117.7], ["7", 199.9], ["8", 113.8], ["9", 111.1]]}
    c, out = redraw.content(NOTES, lambda p: json.dumps(bad, ensure_ascii=False), SETS)
    assert "series" not in c and any("199.9" in x for x in out)


def test_a_claim_the_notes_do_not_hold_stops_it():
    with pytest.raises(ValueError, match="no claim"):
        redraw.content(NOTES, lambda p: json.dumps({**GOOD, "claim": "成本降了77.7%"}, ensure_ascii=False), SETS)


def test_a_picture_becomes_an_editable_sheet_and_lists_what_to_check():
    page = {"title": "五个分馆", "footer": "内部资料", "bands": SHEET["blocks"][0]["bands"]}
    spec, rep = redraw.sheet(lambda p: json.dumps(page, ensure_ascii=False))
    assert schema.validate(spec) == [] and spec["meta"]["label"] == "内部资料"
    assert len(rep["read"]) == 10 and "总馆: 182万册 馆藏" in rep["read"]


def test_a_bad_reading_goes_back_with_its_faults_then_stops():
    asked = []

    def ask(p):
        asked.append(p)
        return json.dumps({"title": "x", "bands": [{"kind": "cells", "label": "a", "cols": [{"cells": [{}]}, {"cells": []}]}]})
    with pytest.raises(ValueError, match="did not read"):
        redraw.sheet(ask, rounds=1)
    assert len(asked) == 2 and "same 1 to 4 cells" in asked[1]
