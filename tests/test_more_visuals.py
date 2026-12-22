"""The drawings for words (swimlane .. roadmap), the lean charts (lollipop .. sankey) and the mark column."""
import io
import json
import re
from pathlib import Path

import pytest

from deck_engine import blocks, charts, charts_more, diagrams, diagrams_more, engine, schema, skills
from deck_engine.studio import content
from deck_engine.style import resolve

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "deck_engine" / "visual_samples.json").read_text(encoding="utf-8"))
NEW_CHARTS = ("lollipop", "slope", "bullet", "waffle", "sankey")
ST = resolve({"pack": "hw-report"})


def deck(*items, layout="stack", pack="hw-report"):
    return {"kind": "deck", "meta": {"title": "t", "lang": "zh"}, "style": {"pack": pack, "seed": 1},
            "slides": [{"title": "t", "layout": layout, "source": "s", "blocks": b if isinstance(b, list) else [b]} for b in items]}


def test_samples_cover_every_kind_and_are_valid():
    assert set(charts.KINDS) | set(diagrams.KINDS) | {"mark_table", "cards", "kpis", "bullets", "timeline", "events"} == set(S)
    for k, b in S.items():
        assert schema.validate(deck(b)) == [], k
        if b["type"] in ("chart", "diagram"):
            assert b[b["type"]] == k


def test_kinds_are_told_to_the_writer():
    f = skills.DECK_FIELDS
    assert all(k in f["diagram"] for k in diagrams_more.KINDS) and all(k + ":" in f["chart"] for k in NEW_CHARTS) and "mark" in f["table"]
    assert set(diagrams_more.KINDS) <= set(skills.catalog()["diagrams"]) and set(NEW_CHARTS) <= set(skills.catalog()["charts"])


@pytest.mark.parametrize("change, words", [
    ({"diagram": "swimlane", "lanes": ["a"], "steps": [{"label": "x", "lane": 0}] * 3}, "2 to 6 lanes"),
    ({"diagram": "swimlane", "lanes": ["a", "b"], "steps": [{"label": "x", "lane": 5}] * 3}, "steps[0].lane"),
    ({"diagram": "swimlane", "lanes": ["a", "b"], "steps": [{"label": "x", "lane": "b", "to": [9]}] + [{"label": "x", "lane": 0}] * 2}, "steps[0].to"),
    ({"diagram": "swimlane", "lanes": ["a", "b"], "steps": [{"label": "x", "lane": 0}] * 3, "phases": [{"label": "p", "span": 4}]}, "spans add up"),
    ({"diagram": "decision", "nodes": [{"id": i, "label": "x"} for i in range(4)], "edges": [{"from": 0, "to": 9}]}, "edges[0]"),
    ({"diagram": "decision", "nodes": [{"id": 1, "label": "x"}] * 4, "edges": [{"from": 1, "to": 1}]}, "own 'id'"),
    ({"diagram": "org", "root": {"label": "a", "children": [{"label": "b", "children": [{"label": "c", "children": [{"label": "d"}]}]}]}}, "3 levels"),
    ({"diagram": "org", "root": {"label": "a", "children": [{"label": str(i)} for i in range(18)]}}, "at most 18"),
    ({"diagram": "fishbone", "bones": [{"label": "a"}] * 3}, ".head"),
    ({"diagram": "mindmap", "center": "c", "branches": [{"label": "a"}] * 9}, "3 to 8 branches"),
    ({"diagram": "venn", "sets": [{"label": "a"}] * 2}, ".overlap"),
    ({"diagram": "onion", "rings": [{"label": "a"}] * 2}, "3 to 5 rings"),
    ({"diagram": "versus", "left": {"title": "a"}, "rows": [{"label": "x", "better": "both"}] * 3}, ".right"),
    ({"diagram": "versus", "left": {"title": "a"}, "right": {"title": "b"}, "rows": [{"label": "x", "better": "both"}] * 3}, "rows[0].better"),
    ({"diagram": "roadmap", "phases": [{"when": "1"}] * 3}, "phases[0]"),
])
def test_diagram_checks_name_the_path(change, words):
    errs = schema.validate(deck({"type": "diagram", **change}))
    assert any(words in e and e.startswith("slides[0].blocks[0]") for e in errs), errs


@pytest.mark.parametrize("change, words", [
    ({"chart": "lollipop", "categories": ["a", "b"], "series": [{"values": [1, 2]}, {"values": [1, 2]}]}, "exactly 1"),
    ({"chart": "slope", "categories": ["a", "b", "c"], "values": [1, 2, 3]}, "2 series"),
    ({"chart": "bullet", "categories": ["a", "b"], "values": [1, 2]}, "targets"),
    ({"chart": "waffle", "categories": ["a"], "values": [120]}, "0 to 100"),
    ({"chart": "sankey", "flows": [{"from": "a", "to": "b", "value": 1}, {"from": "b", "to": "a", "value": 1}]}, "circle"),
    ({"chart": "sankey", "flows": [{"from": "a", "to": "b", "value": 1}, {"from": "b", "to": "c", "value": 0}]}, "above zero"),
    ({"chart": "sankey", "flows": [{"from": x, "to": y, "value": 1} for x, y in ("ab", "bc", "cd")]}, "2 or 3"),
])
def test_chart_checks_name_the_path(change, words):
    errs = schema.validate(deck({"type": "chart", **change}))
    assert any(words in e and e.startswith("slides[0].blocks[0]") for e in errs), errs


def test_connectors_go_round_the_boxes():
    boxes = [(c * 200 + 20, r * 120 + 20, 120, 60) for r in range(3) for c in range(4)]
    edges = [(0, 1, 0), (0, 3, 0), (1, 10, 0), (11, 0, 0), (5, 7, 0), (8, 3, 0), (4, 11, 0)]
    for (a, b, _), path in zip(edges, diagrams_more._route(boxes, edges, 820, 400, 12)):
        assert len(path) >= 2
        for (x0, y0), (x1, y1) in zip(path, path[1:]):
            assert abs(x0 - x1) < 0.01 or abs(y0 - y1) < 0.01            # right angles only
            assert not any(diagrams_more._hit(x0, y0, x1, y1, q, -1) for q in boxes), (a, b, path)


def test_a_line_that_closes_a_circle_runs_back():
    layer, back = diagrams_more._layers_of(4, [(0, 1), (1, 2), (2, 0), (2, 3)])
    assert back == {(2, 0)} and layer == [0, 1, 2, 3]


def test_long_words_are_not_called_a_fit():
    assert diagrams_more._lines("Implementation", 20, 60) == 99
    assert diagrams_more._lines("方案评审", 20, 45) == 2


def test_slope_reads_both_shapes():
    a = charts_more.slope_items({"categories": ["x", "y", "z"], "series": [{"name": "before", "values": [1, 2, 3]}, {"name": "after", "values": [4, 5, 6]}]})
    b = charts_more.slope_items({"categories": ["before", "after"], "series": [{"name": n, "values": v} for n, v in (("x", [1, 4]), ("y", [2, 5]), ("z", [3, 6]))]})
    assert a[0] == b[0] == ("before", "after") and [tuple(i) for i in a[1]] == [tuple(i) for i in b[1]]


def test_labels_spread_without_leaving_the_box():
    got = charts_more._spread([10, 11, 12, 90], 20, 5, 100)
    assert all(b - a >= 19.99 for a, b in zip(sorted(got), sorted(got)[1:])) and min(got) >= 5 and max(got) <= 100


def test_waffle_draws_a_hundred_squares():
    svg = charts.render(S["waffle"], 800, 300, ST)
    marks = json.loads(re.search(r'data-chart="([^"]*)"', svg).group(1).replace("&quot;", '"'))["marks"]
    n = [len(m["rects"]) for m in marks if m["t"] == "cells"]
    assert sum(n) == 100 and sorted(n)[-3:] == [15, 27, 58]


def test_mark_cells():
    col = {"key": "a", "format": "mark"}
    one = blocks._fmt_cell(col, "R", ST, 1)[0]
    assert one.count('data-x="box"') == 1 and ">R<" in one
    assert blocks._fmt_cell(col, "R/C", ST, 1)[0].count('data-x="box"') == 2
    assert "gradient" in blocks._fmt_cell(col, "◐", ST, 1)[0]
    assert blocks._fmt_cell(col, "not yet decided", ST, 1)[0] == "<span data-ct>not yet decided</span>"


def test_words_in_a_drawing_count_as_content():
    assert all(content.block_info(S[k])[1] >= 3 for k in diagrams_more.KINDS)
    assert content.block_info(S["bullet"])[0] == 10 and content.block_info(S["sankey"])[0] == 8


def _render(spec, fmt="pptx"):
    return engine.render(spec, formats=[fmt])


def _bad(rep):
    return [(s["i"], x["rule"], x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]


def test_every_new_kind_fits_full_half_and_quarter():
    small = {"type": "table", "title": "t", "columns": [{"key": "a", "label": "a"}, {"key": "b", "label": "b"}], "rows": [{"a": "x", "b": "y"}] * 4}
    names = diagrams_more.KINDS + NEW_CHARTS + ("mark_table",)
    spec = deck(*[S[k] for k in names])
    spec["slides"] += deck(*[[S[k], small] for k in names], layout="split")["slides"]
    spec["slides"] += deck(*[[S[k] for k in names[i:i + 4]] for i in range(0, 12, 4)], layout="grid")["slides"]
    assert _bad(_render(spec)["report"]) == []


def test_pptx_is_native_text_and_shapes():
    from pptx import Presentation
    names = diagrams_more.KINDS + NEW_CHARTS + ("mark_table",)
    res = _render(deck(*[S[k] for k in names]))
    assert res["report"]["pptx_fallbacks"] == []                              # not one picture
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    for k, sl in zip(names, prs.slides):
        words = "".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
        want = {"swimlane": "材料齐全", "decision": "启动应急小组", "org": "联调小组", "fishbone": "备件到货晚5天", "mindmap": "每周面谈30分钟", "venn": "工程师带实操",
                "onion": "离岗当天回收", "versus": "改动当周生效", "roadmap": "接入移动端", "waffle": "三个时区轮值", "sankey": "转研发分析", "mark_table": "R"}
        assert want.get(k, "") in words, k
        kinds = [sh.chart.chart_type for sh in sl.shapes if sh.has_chart]
        assert len(kinds) == (1 if k in ("lollipop", "slope", "bullet") else 0), k
        if k == "bullet":
            ch = next(sh.chart for sh in sl.shapes if sh.has_chart)
            assert [list(s.values) for s in ch.plots[0].series] == [S[k]["targets"], S[k]["values"]]
