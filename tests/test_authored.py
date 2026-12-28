"""Authored dense pages as forms: the sample's words never stay, figures are proved, boxes keep their length."""
import copy
import json

import pytest

from deck_engine import schema
from deck_engine.studio import authored as A


def answer(name):
    """A stand-in writer: every box filled with its own neutral text, no figure."""
    def go(o, key=""):
        if isinstance(o, dict):
            return {k: go(v, k) for k, v in o.items()}
        if isinstance(o, list):
            return [go(x, key) for x in o]
        if isinstance(o, str) and o.startswith("<="):
            return "甲" * max(1, int(float(o[2:]) // 2))
        if o == "icon name":
            return "flag"
        return 5 if isinstance(o, int) and not isinstance(o, bool) else o
    got = go(A.blank(A.form(name)))
    for b in got["blocks"]:
        for k in ("highlight", "delta", "notes", "target", "active", "highlight_rows"):
            b.pop(k, None)
    return got


@pytest.mark.parametrize("name", list(A.FORMS))
def test_a_filled_form_is_valid_and_keeps_no_word_of_the_sample(name):
    s, bad = A.check(name, answer(name))
    assert bad == []
    assert schema.validate(A.deck([s], {"title": "t"})) == []
    words = set()

    def walk(o):
        for v in o.values() if isinstance(o, dict) else o if isinstance(o, list) else ():
            walk(v)
            if isinstance(v, str) and A.size(v) >= 6 and any("\u4e00" <= c <= "\u9fff" for c in v):
                words.add(v)
    walk(A.form(name))
    text = json.dumps(s, ensure_ascii=False)
    assert words and not [w for w in words if w in text]
    for b in s["blocks"]:                      # a table with empty rows once passed every check here
        if b["type"] == "table":
            assert b["rows"] and all(len(r) == len(b["columns"]) for r in b["rows"])


def test_table_rows_written_with_the_forms_old_keys_still_land():
    got = answer("scorecard")
    keys = [c["key"] for c in A.form("scorecard")["blocks"][0]["columns"]]
    got["blocks"][0]["rows"] = [dict(zip(keys, r)) for r in got["blocks"][0]["rows"]]
    s, bad = A.check("scorecard", got)
    assert bad == [] and all(len(r) == 7 for r in s["blocks"][0]["rows"])


def test_an_empty_table_is_a_fault_and_is_not_drawn():
    got = answer("scorecard")
    got["blocks"][0]["rows"] = [{"nope": "x"}] * 3
    s, bad = A.check("scorecard", got)
    assert any("row came back empty" in b for b in bad) and not [b for b in s["blocks"] if b["type"] == "table"]


def test_a_figure_nobody_can_prove_is_taken_out_not_shown():
    got = answer("trend")
    got["blocks"][0]["items"][0]["value"] = "777.7"
    got["blocks"][1]["categories"], got["blocks"][1]["values"] = ["a", "b"], [92.1, 888.8]
    s, left = A.write("trend", "facts", lambda *_: got, sets={"m": [{"k": "a", "v": 92.1}, {"k": "b", "v": 94.4}]}, rounds=1)
    text = json.dumps(s, ensure_ascii=False)
    assert "777.7" not in text and "888.8" not in text
    assert sum("taken out" in x for x in left) == 2 and sum(b["type"] == "chart" for b in s["blocks"]) == 1


def test_an_empty_answer_shows_nothing_instead_of_the_sample():
    s, bad = A.check("summary", {})
    assert "title: missing" in bad and s["blocks"] == [] or all(b.get("type") == "callout" and "text" not in b for b in s["blocks"])


def test_the_sample_sent_back_unchanged_is_refused():
    _, bad = A.check("summary", A.form("summary"))
    assert any("the sample's own words" in b for b in bad)


def test_a_figure_that_is_not_in_the_data_is_reported():
    got = answer("trend")
    got["title"] = "准时率升到==94.4%=="
    sets = {"m": [{"月份": "6月", "准时率": 92.1}, {"月份": "7月", "准时率": 94.4}]}
    assert not [b for b in A.check("trend", got, sets)[1] if "title" in b]
    got["title"] = "准时率升到==97.7%=="
    assert [b for b in A.check("trend", got, sets)[1] if b.startswith("title") and "97.7" in b]


def test_too_long_goes_back_with_the_room_and_the_best_round_is_kept():
    long = answer("summary")
    long["title"] = "长" * 80
    asked = []

    def ask(system, prompt):
        asked.append(prompt)
        return long if len(asked) == 1 else answer("summary")
    s, bad = A.write("summary", "facts", ask)
    assert bad == [] and len(asked) == 2 and "room for" in asked[1] and len(s["title"]) < 40


def test_a_chart_shows_the_decimals_its_figures_have():
    got = answer("trend")
    got["blocks"][1]["categories"], got["blocks"][1]["values"] = ["9月", "10月"], [93.6, 90.3]
    assert A.check("trend", got)[0]["blocks"][1]["decimals"] == 1


def test_charts_with_uneven_lists_are_dropped_not_drawn():
    got = copy.deepcopy(answer("trend"))
    got["blocks"][1]["values"] = [1]
    s, bad = A.check("trend", got)
    assert any("as many values as categories" in b for b in bad) and sum(b["type"] == "chart" for b in s["blocks"]) == 1


def test_a_zero_left_in_the_axis_does_not_flatten_the_line():
    got = answer("trend")
    line = got["blocks"][1]
    line["categories"], line["values"], line["y_min"] = ["9月", "10月"], [93.6, 90.3], 0
    assert "y_min" not in A.check("trend", got)[0]["blocks"][1]
    line["y_min"] = 88
    assert A.check("trend", got)[0]["blocks"][1]["y_min"] == 88
