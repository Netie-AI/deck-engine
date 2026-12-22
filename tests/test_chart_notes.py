"""Report chart options: highlight, cagr, notes, target, delta, value_labels and the hw-report polish.

All example data is fictional. No browser: the SVG and the native chart JSON are read directly, and the
native rebuild is checked on a blank python-pptx slide.
"""
import hashlib
import html as _html
import json
import re

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu

from deck_engine import charts, pptx_out
from deck_engine.style import Style, resolve
from deck_engine.util import Rng

W, H = 800, 440
CATS = ["Q1", "Q2", "Q3", "Q4"]
YEARS = ["FY2022", "FY2023", "FY2024", "FY2025", "FY2026"]

# A style that does not read any pack file, so the identity hashes below only move when charts.py does.
_C = {"paper": "#FFFFFF", "ink": "#111418", "muted": "#6A717C", "line": "#E4E6EA", "card": "#F6F7F9",
      "card_line": "#E4E6EA", "accent": "#C8102E", "accent_ink": "#FFFFFF", "accent_soft": "#FBE8EB",
      "accent2": "#1F4E9E", "good": "#1F7A4D", "bad": "#C8102E", "warn": "#D98E04", "neutral": "#C5CCD6",
      "series": ["#1F4E9E", "#7FA6DB", "#C5D5EC", "#C8102E", "#2B2F36", "#9AA3AF"]}
_T = {"title": 44, "subtitle": 22, "h3": 22, "body": 19, "small": 16, "foot": 14, "kpi": 60, "big": 220}


def frozen():
    return Style(pack={"name": "frozen"}, seed="1", density="standard", c=dict(_C), t=dict(_T), margin=72, gap=28,
                 radius=4, title_style="plain", card="filled", fonts={"body": ["Arial"], "num": ["Arial"]},
                 chrome={}, hero={}, photo_filter="none", rng=Rng("1"))


def report():
    return resolve({"pack": "hw-report", "seed": 3})


def native_of(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def svg_of(doc):
    return doc[doc.index("<svg"):]


# ---------------------------------------------------------------- no new fields: nothing moves

# sha256 of charts.render(spec, 800, 440, frozen(), "x") before the report options existed.
# DE-JUDGE-4 (#74): axis tick labels gained the attribute data-tick="" (page_text keeps the scale apart from
# claims). column_axis_hl, line, area and LEGACY_LINE_SVG were re-pinned after checking that removing exactly
# data-tick="" from the new output gives the old hash for every chart here; nothing else moved.
PLAIN = {
    "column": {"chart": "column", "categories": CATS, "values": [12.0, 15.5, 14.2, 19.8], "decimals": 1},
    "column_axis_hl": {"chart": "column", "categories": CATS, "values": [3, 5, 4, 6], "axis": True, "highlight": [3]},
    "stacked": {"chart": "stacked", "categories": CATS,
                "series": [{"name": "A", "values": [3, 4, 5, 6]}, {"name": "B", "values": [2, 2, 3, 3]}]},
    "combo": {"chart": "combo", "categories": CATS,
              "series": [{"name": "Rev", "values": [10, 12, 15, 18]},
                         {"name": "Margin", "type": "line", "unit": "%", "values": [8.0, 9.5, 11.0, 12.5]}]},
    "hbar": {"chart": "hbar", "categories": ["North", "South", "East"], "values": [8.2, -1.5, 4.0], "decimals": 1},
    "line": {"chart": "line", "categories": ["Jan", "Feb", "Mar", "Apr", "May"], "values": [91.0, 92.5, 90.1, 94.0, 95.2],
             "zero": False, "target": 94, "decimals": 1},
    "area": {"chart": "area", "categories": CATS,
             "series": [{"name": "A", "values": [1, 3, 2, 4]}, {"name": "B", "values": [2, 1, 3, 2]}]},
    "waterfall": {"chart": "waterfall", "categories": ["FY25", "Price", "Volume", "Mix", "Cost", "FY26"],
                  "values": [8.1, 1.2, 0.9, 0.7, -0.4, 10.5], "totals": [0, 5], "unit": "%", "decimals": 1},
    "waterfall_below_zero": {"chart": "waterfall", "categories": ["A", "B", "C", "D", "Gap"],
                             "values": [-4.1, -2.8, 1.6, 0.9, -4.4], "totals": [4], "decimals": 1},
}
BEFORE = {
    "column": "b9d963ae329e720aa332084ff6d2ac0ef75d1764343824eacde4d9e80ada285b",
    "column_axis_hl": "cfaa3590a9f026f87f12a6826134ba26cebd069ffab4053eb3fc47405d875b2a",
    "stacked": "d9d6ea0bf1106eb564513b182e20ab7cb073e59a2ffab4039eccc515a4c39e35",
    "combo": "83c0a1c04ff0bbbde6923ae1aff26803cc929695f08eb17e2a3fc953f0407c95",
    # hbar bars thicken with the plot height (cap 64px, 44px for two bars); the old hash had a fixed 30px cap
    "hbar": "8f914f4066dc61179b4cbc2740086b5d1f1ed57ad6012a444a3623fdd9d9e66c",
    # the legacy numeric target now also reaches the native JSON (frame and marks); its SVG is unchanged
    # (LEGACY_LINE_SVG below). Line and area native JSON now carry end_label in every pack (the PPTX writes the
    # end value Chrome draws). Axis tick labels carry data-tick; without it the markup is the one of before.
    # T10: the line's target mark also carries "target": 94, so PowerPoint draws it as a chart series (JSON only, the SVG pin holds).
    "line": "0386e503cfd357e1a6bba132331919ba0c55a1da245defd369b0fea2955cbf8c",
    "area": "58f45c5e46c60ba7ee64a8f55e322a2c480169628300e14635ce5ac083cca70b",
    "waterfall": "81c3f84d70b25ed107459fb016cebbcc66e20ada862877c5f495bfd7bb45b550",
    "waterfall_below_zero": "6367ed410938dea1332bcfc9e01310a3558309dbc8c12b11d62f17081c3170b4",
}
# sha256 of the <svg> part of PLAIN["line"] before the numeric target reached the native chart.
LEGACY_LINE_SVG = "d49f560a521c41118c6ca6e4951dcf5b1718abeb3967017c6639c9a5fb6295ea"


def test_charts_without_the_new_fields_render_byte_for_byte_as_before():
    for name, spec in PLAIN.items():
        doc = charts.render(spec, W, H, frozen(), "x")
        assert hashlib.sha256(doc.encode()).hexdigest() == BEFORE[name], name


def test_empty_or_unusable_annotations_change_nothing():
    base = PLAIN["column"]
    ref = charts.render(base, W, H, frozen(), "x")
    for extra in ({"notes": []}, {"notes": [{"at": "Q9", "text": ""}]}, {"cagr": None}, {"delta": None},
                  {"target": None}, {"highlight": None}, {"highlight": []}, {"value_labels": None}):
        assert charts.render(dict(base, **extra), W, H, frozen(), "x") == ref, extra


# ---------------------------------------------------------------- highlight

def test_highlight_by_name_index_or_list_paints_accent_and_greys_the_rest():
    st = report()
    grey = charts._grey(st)
    assert grey != st.c["neutral"]          # hw-report's neutral is a text grey, so bars get a lighter mix
    base = {"chart": "column", "categories": YEARS, "values": [2.3, 2.5, 2.7, 3.2, 3.0], "decimals": 1}
    for ref in ("FY2025", 3, -2, ["FY2025"], [3]):
        nat = native_of(charts.render(dict(base, highlight=ref), W, H, st))
        assert nat["highlight"] == [3], ref
        assert nat["series"][0]["point_colors"] == [grey, grey, grey, st.c["accent"], grey], ref
    two = native_of(charts.render(dict(base, highlight=[0, "FY2026"]), W, H, st))
    assert two["highlight"] == [0, 4]


def test_highlight_on_hbar_and_line():
    st = report()
    hb = native_of(charts.render({"chart": "hbar", "categories": ["East", "West", "North"], "values": [5, 3, 1],
                                  "highlight": "West"}, W, H, st))
    assert hb["highlight"] == [1] and hb["series"][0]["point_colors"][1] == st.c["accent"]
    doc = charts.render({"chart": "line", "categories": CATS, "values": [4, 6, 5, 7], "highlight": "Q2",
                         "decimals": 0}, W, H, st)
    assert native_of(doc)["highlight"] == [1]
    assert 'r="8" fill="%s"' % st.c["accent"] in doc       # bigger dot
    assert ">6</text>" in doc                               # and its value


# ---------------------------------------------------------------- annotations

def test_cagr_pill_is_computed_from_the_first_series_and_drawn_as_an_arrow():
    st = report()
    doc = charts.render({"chart": "column", "categories": YEARS, "values": [41.2, 48.9, 55.4, 63.0, 96.8],
                         "cagr": {"from": 0, "to": -1}}, W, H, st)
    nat = native_of(doc)
    pills = [m for m in nat["marks"] if m["t"] == "pill"]
    assert pills and pills[0]["lines"] == ["CAGR 24%"]       # (96.8 / 41.2) ** (1 / 4) - 1
    elbow = [m for m in nat["marks"] if m["t"] == "line" and m["arrow"]]
    assert elbow and len(elbow[0]["pts"]) == 4                # up, across, down
    assert "CAGR 24%" in doc and "<polygon" in doc
    assert charts._cagr_label(100, 105, 1) == "CAGR 5.0%"
    arc = native_of(charts.render({"chart": "column", "categories": YEARS, "values": [1, 2, 3, 4, 5],
                                   "cagr": {"from": 0, "to": 4, "label": "x2 in 4 years", "style": "arc"}}, W, H, st))
    line = [m for m in arc["marks"] if m["t"] == "line"][0]
    assert line["dash"] and line["arrow"] and len(line["pts"]) > 10
    assert [m["lines"] for m in arc["marks"] if m["t"] == "pill"] == [["x2 in 4 years"]]


def test_notes_draw_a_leader_and_a_rounded_label_on_every_kind():
    st = report()
    for kind in ("column", "hbar", "line", "stacked"):
        spec = {"chart": kind, "categories": CATS, "values": [4, 6, 5, 7],
                "notes": [{"at": "Q2", "text": "new store"}, {"at": 3, "text": "price rise"}]}
        if kind == "stacked":
            spec = dict(spec, series=[{"name": "A", "values": [4, 6, 5, 7]}, {"name": "B", "values": [1, 1, 2, 2]}])
        doc = charts.render(spec, W, H, st)
        marks = native_of(doc)["marks"]
        notes = [m for m in marks if m["t"] == "pill"]
        assert [n["lines"] for n in notes] == [["new store"], ["price rise"]], kind
        assert all(n["r"] == 6 for n in notes), kind
        assert sum(m["t"] == "line" for m in marks) == 2 and sum(m["t"] == "dot" for m in marks) == 2, kind
        assert "new store" in doc and "price rise" in doc


def test_target_draws_a_dashed_line_with_its_label():
    st = report()
    for kind in ("column", "line", "hbar"):
        nat = native_of(charts.render({"chart": kind, "categories": CATS, "values": [80, 90, 92, 97],
                                       "target": {"value": 95, "label": "Plan 95"}}, W, H, st))
        dashed = [m for m in nat["marks"] if m["t"] == "line" and m["dash"]]
        assert dashed and [m["lines"] for m in nat["marks"] if m["t"] == "pill"] == [["Plan 95"]], kind
    nat = native_of(charts.render({"chart": "column", "categories": CATS, "values": [1, 2, 3, 4], "unit": "%",
                                   "decimals": 0, "target": {"value": 5}}, W, H, st))
    assert nat["frame"]["y"][1] >= 5                                    # the axis reaches the target
    assert [m["lines"] for m in nat["marks"] if m["t"] == "pill"] == [["Target 5%"]]


def test_delta_brackets_the_difference_with_value_and_percent():
    assert charts._delta_label(17.4, 31.1, 1, "") == "+13.7 (+79%)"
    assert charts._delta_label(9.8, 14.2, 1, "%") == "+4.4pt"
    assert charts._delta_label(10, 8, 0, "") == "-2 (-20%)"
    st = report()
    nat = native_of(charts.render({"chart": "combo", "categories": CATS, "decimals": 1,
                                   "series": [{"name": "Revenue", "values": [17.4, 22.9, 25.4, 31.1]},
                                              {"name": "Margin", "type": "line", "unit": "%", "values": [9.8, 11.6, 12.9, 14.2]}],
                                   "delta": {"from": "Q1", "to": "Q4"}}, W, H, st))
    assert [m["lines"] for m in nat["marks"] if m["t"] == "pill"] == [["+13.7 (+79%)"]]
    assert any(m["t"] == "line" and m["dash"] for m in nat["marks"])     # guide at the from-level
    assert any(m["t"] == "line" and m["arrow"] for m in nat["marks"])    # the rise
    assert nat["line_band"] and nat["frame"]["y2"]


def test_annotations_stay_inside_the_chart_box():
    st = report()
    spec = {"chart": "column", "categories": YEARS, "values": [41.2, 48.9, 55.4, 63.0, 96.8], "highlight": -1,
            "cagr": {"from": 0, "to": -1}, "target": {"value": 90}, "notes": [{"at": -1, "text": "two new regions"}]}
    for w, h in ((800, 440), (560, 360)):
        nat = native_of(charts.render(spec, w, h, st))
        for m in nat["marks"]:
            if m["t"] == "pill":
                x, y, bw, bh = m["box"]
                assert x >= 0 and y >= 0 and x + bw <= w + 0.5 and y + bh <= h + 0.5, (w, m)
        pills = [m["box"] for m in nat["marks"] if m["t"] == "pill"]
        for i, a in enumerate(pills):           # no two labels on top of each other
            for b in pills[i + 1:]:
                assert not charts._overlaps((a[0], a[1], a[0] + a[2], a[1] + a[3]),
                                            (b[0], b[1], b[0] + b[2], b[1] + b[3]), 0), (a, b)


# ---------------------------------------------------------------- value_labels

def test_value_labels_all_last_highlight_and_false():
    st = report()
    base = {"chart": "column", "categories": YEARS, "values": [21.2, 21.95, 23.5, 24.25, 25.2], "decimals": 2,
            "highlight": 1}
    want = {"all": [True] * 5, "last": [False] * 4 + [True], "highlight": [False, True, False, False, False],
            False: [False] * 5}
    for vl, pts in want.items():
        doc = charts.render(dict(base, value_labels=vl), W, H, st)
        assert native_of(doc)["label_points"] == pts, vl
        assert ("25.20</text>" in doc) == pts[4] and ("21.20</text>" in doc) == pts[0], vl


# ---------------------------------------------------------------- hw-report polish

def test_report_polish_only_on_hw_report():
    spec = {"chart": "column", "categories": CATS, "values": [4, 6, 5, 7], "decimals": 0,
            "series": [{"name": "A", "values": [4, 6, 5, 7]}, {"name": "B", "values": [3, 4, 4, 5]}]}
    pol = charts.render(spec, W, H, report())
    assert "var(--f-num)" in pol and "<path d=" in pol and native_of(pol)["polish"]
    assert 'rx="1" fill=' in pol                                       # small square legend keys
    plain = charts.render(spec, W, H, resolve({"pack": "consult"}))
    assert "polish" not in native_of(plain) and "<path d=" not in plain and 'rx="1" fill=' not in plain


# ---------------------------------------------------------------- native PPTX

def _slide_with(doc, st):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 6350), Emu(1080 * 6350)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": native_of(doc)}, st)
    return slide


def test_native_chart_gets_point_colours_labels_and_native_marks_no_pictures():
    st = report()
    doc = charts.render({"chart": "column", "categories": YEARS, "values": [2.3, 2.5, 2.7, 3.2, 3.0], "decimals": 1,
                         "highlight": "FY2025", "value_labels": "highlight", "cagr": {"from": 0, "to": -1},
                         "target": {"value": 3.1, "label": "Plan"}, "notes": [{"at": 3, "text": "launch year"}]},
                        W, H, st)
    slide = _slide_with(doc, st)
    kinds = [s.shape_type for s in slide.shapes]
    assert MSO_SHAPE_TYPE.PICTURE not in kinds
    charts_ = [s for s in slide.shapes if s.has_chart]
    assert len(charts_) == 1
    ch = charts_[0].chart
    ser = ch.plots[0].series[0]
    fills = [str(ser.points[j].format.fill.fore_color.rgb) for j in range(5)]
    assert fills[3] == st.c["accent"].lstrip("#") and len(set(fills)) == 2
    xml = ch._chartSpace.xml
    assert "c:manualLayout" in xml and "<c:delete val=\"1\"/>" in xml    # pinned plot, hidden point labels
    texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame and s.text_frame.text]
    assert "CAGR 6.9%" in texts and "Plan" in texts and "launch year" in texts
    assert any(s.shape_type == MSO_SHAPE_TYPE.LINE or "tailEnd" in s._element.xml for s in slide.shapes)


def test_native_combo_keeps_both_axes_so_each_series_keeps_its_scale():
    st = report()
    doc = charts.render({"chart": "combo", "categories": CATS, "decimals": 1,
                         "series": [{"name": "Revenue", "values": [17.4, 22.9, 25.4, 31.1]},
                                    {"name": "Margin", "type": "line", "unit": "%", "values": [9.8, 11.6, 12.9, 14.2]}],
                         "delta": {"from": 0, "to": 3}}, W, H, st)
    slide = _slide_with(doc, st)
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    axes = ch._chartSpace.valAx_lst
    assert len(axes) == 2
    for ax in axes:
        assert ax.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}delete").get("val") in ("0", "false")
    lo, hi = native_of(doc)["frame"]["y2"]
    assert abs(axes[1].scaling.maximum - hi) < 1e-6 and abs(axes[1].scaling.minimum - lo) < 1e-6
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes]


# ---------------------------------------------------------------- legacy numeric target

def test_legacy_numeric_target_keeps_its_svg_and_gains_native_marks():
    st = frozen()
    doc = charts.render(PLAIN["line"], W, H, st, "x")
    assert hashlib.sha256(svg_of(doc).encode()).hexdigest() == LEGACY_LINE_SVG   # the browser picture is as before
    nat = native_of(doc)
    lo, hi = nat["frame"]["y"]
    assert lo <= 94 <= hi
    line = [m for m in nat["marks"] if m["t"] == "line"]
    assert len(line) == 1 and line[0]["dash"] and line[0]["color"] == st.c["warn"]
    (x0, y0), (x1, y1) = line[0]["pts"]
    top, ph = nat["frame"]["plot"][1] * H, nat["frame"]["plot"][3] * H
    assert y0 == y1 and abs(y0 - (top + ph * (1 - (94 - lo) / (hi - lo)))) < 0.2   # on the pinned axis
    label = [m for m in nat["marks"] if m["t"] == "pill"]
    assert [m["lines"] for m in label] == [["Target"]] and label[0]["fill"] is None and label[0]["color"] == st.c["warn"]


def test_legacy_numeric_target_reaches_powerpoint_with_its_axis():
    st = report()
    doc = charts.render({"chart": "line", "categories": ["26Q1", "26Q2", "26Q3", "26Q4"], "values": [46, 55, 61, 66],
                         "unit": "%", "target": 90, "target_label": "Goal 90%", "value_labels": "all"}, W, H, st)
    nat = native_of(doc)
    assert nat["frame"]["y"][1] == 100                      # PowerPoint alone would stop at 80
    slide = _slide_with(doc, st)
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    assert ch._chartSpace.valAx_lst[0].scaling.maximum == 100
    texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame and s.text_frame.text]
    assert "Goal 90%" in texts
    # the dashed target is a series in the chart (it moves with the axis), not a line shape over it
    assert 'prstDash val="dash"' in ch._chartSpace.xml and len(ch.plots[0].series) == 2
    assert not any(s.shape_type == MSO_SHAPE_TYPE.LINE for s in slide.shapes)
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes]


def test_numeric_target_on_bars_reads_as_target_value_and_label():
    st = report()
    nat = native_of(charts.render({"chart": "column", "categories": CATS, "values": [80, 90, 92, 97], "target": 95,
                                   "target_label": "Plan 95"}, W, H, st))
    assert [m["lines"] for m in nat["marks"] if m["t"] == "pill"] == [["Plan 95"]]
    assert nat["frame"]["y"][1] >= 95


# ---------------------------------------------------------------- waterfall annotations

BRIDGE = {"chart": "waterfall", "categories": ["FY25", "Price", "Volume", "Mix", "Cost", "FY26"],
          "values": [8.1, 1.2, 0.9, 0.7, -0.4, 10.5], "totals": [0, 5], "unit": "%", "decimals": 1}


def test_waterfall_highlight_notes_and_delta():
    st = report()
    doc = charts.render(dict(BRIDGE, highlight="Price", notes=[{"at": "Cost", "text": "wage rise"}],
                             delta={"from": 0, "to": -1}), W, H, st)
    nat = native_of(doc)
    pc = nat["series"][0]["point_colors"]
    grey = charts._grey(st)
    assert nat["highlight"] == [1] and pc[1] == st.c["accent"] and pc[2:5] == [grey] * 3
    assert pc[0] == pc[5] == nat["waterfall_colors"]["total"]          # totals keep their colour
    pills = [m["lines"] for m in nat["marks"] if m["t"] == "pill"]
    assert ["wage rise"] in pills and ["+2.4pt"] in pills              # 10.5 - 8.1 in points
    assert any(m["t"] == "line" and m["arrow"] for m in nat["marks"])
    for m in nat["marks"]:
        if m["t"] == "pill":
            x, y, bw, bh = m["box"]
            assert x >= 0 and y >= 0 and x + bw <= W + 0.5 and y + bh <= H + 0.5, m
    assert nat["frame"]["y"] == pytest.approx([0, 10.9])


def test_waterfall_y_min_lifts_small_steps_and_marks_the_break():
    st = report()
    flat = native_of(charts.render(dict(BRIDGE, notes=[{"at": 1, "text": "n"}]), W, H, st))
    for y_min, floor in ((6, 6), ("auto", 6), (9, 8.1 - 0.2 * 2.8)):  # the lowest total keeps a stub
        doc = charts.render(dict(BRIDGE, y_min=y_min), W, H, st)
        nat = native_of(doc)
        assert nat["frame"]["y"] == pytest.approx([floor, 10.9]), y_min             # pinned for PowerPoint, no annotation needed
        cuts = [m for m in nat["marks"] if m["t"] == "line" and m["color"] == st.c["paper"]]
        assert len(cuts) == 2, y_min                                 # one break mark per total bar
        base = (nat["frame"]["plot"][1] + nat["frame"]["plot"][3]) * H
        for x, y, w, h in ((float(a) for a in r) for r in re.findall(
                r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg_of(doc))):
            assert y + h <= base + 0.2                                # totals stand on the floor
    assert flat["frame"]["y"][0] == 0
    # a step 1.2 tall gets more than twice the height once the axis starts at the floor
    sh = lambda nat: nat["frame"]["plot"][3] / (nat["frame"]["y"][1] - nat["frame"]["y"][0])
    assert sh(native_of(charts.render(dict(BRIDGE, y_min=6), W, H, st))) > 2 * sh(flat)
    assert "frame" not in native_of(charts.render(dict(BRIDGE, y_min=0), W, H, st))   # nothing to pin
    slide = _slide_with(charts.render(dict(BRIDGE, y_min="auto"), W, H, st), st)
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    assert ch._chartSpace.valAx_lst[0].scaling.minimum == 6
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes]


# ---------------------------------------------------------------- hbar: highlight over sign

def test_hbar_highlight_wins_over_the_negative_colour():
    st = report()
    base = {"chart": "hbar", "categories": ["North", "South", "East", "West"], "values": [8.2, -4.1, 4.0, -1.5], "decimals": 1}
    plain = native_of(charts.render(base, W, H, st))["series"][0]["point_colors"]
    assert plain[1] == plain[3] == st.c["bad"]                       # no highlight: negatives as before
    pc = native_of(charts.render(dict(base, highlight="South"), W, H, st))["series"][0]["point_colors"]
    grey = charts._grey(st)
    assert pc == [grey, st.c["accent"], grey, grey]


# ---------------------------------------------------------------- line delta at the right edge

def test_line_delta_pill_stays_inside_the_chart():
    st = report()
    base = {"chart": "line", "categories": ["Jan", "Feb", "Mar", "Apr", "May", "Jun"], "values": [20, 22, 25, 24, 28, 33],
            "delta": {"from": 0, "to": -1}}
    for extra in ({"end_labels": False}, {}, {"value_labels": "all"}, {"value_labels": "highlight", "highlight": [0]}):
        for w in (W, 420):
            nat = native_of(charts.render(dict(base, **extra), w, H, st))
            pill = [m for m in nat["marks"] if m["t"] == "pill"]
            assert [m["lines"] for m in pill] == [["+13 (+65%)"]], extra
            x, y, bw, bh = pill[0]["box"]
            assert x >= 0 and y >= 0 and x + bw <= w + 0.5 and y + bh <= H + 0.5, (extra, w, pill[0]["box"])


# ---------------------------------------------------------------- target label and line vs value labels

def _geo(core, spec, st):
    spec = dict(spec, series=[{"name": "", "values": spec["values"]}])
    return core(spec, W, H, st, {"top": 0.0, "right": 0.0, "bottom": 0.0})


def test_target_line_and_label_keep_clear_of_value_labels():
    st = report()
    cases = [(charts._bars_core, {"chart": "column", "categories": ["E", "SW", "O", "N", "S"], "values": [61, 57, 45, 38, 34],
                                  "value_labels": "all", "target": {"value": 40, "label": "Goal 40 days"}}),
             (charts._bars_core, {"chart": "column", "categories": list("ABCDEFGH"), "decimals": 1,
                                  "values": [1210.5, 1180.2, 1302.7, 1250.1, 1190.4, 1275.3, 1240.9, 1301.6],
                                  "target": {"value": 1300, "label": "Plan 1,300"}}),
             (charts._hbar_core, {"chart": "hbar", "categories": ["A", "B", "C"], "values": [3.4, 3.6, 2.0], "decimals": 1,
                                  "target": {"value": 3.7, "label": "Goal"}})]
    for core, spec in cases:
        texts = _geo(core, spec, st)[2]["texts"]
        nat = native_of(charts.render(spec, W, H, st))
        for m in nat["marks"]:
            if m["t"] == "line":
                (x0, y0), (x1, y1) = m["pts"]
                seg = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
                assert not any(charts._overlaps(seg, t, 0) for t in texts), (spec["values"], seg)
            if m["t"] == "pill":
                x, y, bw, bh = m["box"]
                assert not any(charts._overlaps((x, y, x + bw, y + bh), t, 0) for t in texts), (spec["values"], m["box"])
    dashed = [m for m in native_of(charts.render(cases[0][1], W, H, st))["marks"] if m["t"] == "line"]
    assert len(dashed) >= 2                                   # the line stops short of the 38 and 34 labels


def test_hbar_with_negatives_keeps_its_bars_in_powerpoint():
    """The native plot starts after the category labels; the zero line stays on Chrome's pixel."""
    spec = {"chart": "hbar", "categories": ["North", "South", "East"], "values": [8.2, -1.5, 4.0], "decimals": 1}
    doc = charts.render(spec, W, H, frozen(), "x")
    nat = native_of(doc)
    px, _, pw, _ = nat["frame"]["plot"]
    lo, hi = nat["frame"]["y"]
    zero_native = (px + pw * (0 - lo) / (hi - lo)) * W
    zero_svg = float(re.findall(r'<line x1="([\d.]+)" x2="\1" y1="0"', svg_of(doc))[-1])
    assert abs(zero_native - zero_svg) < 0.6 and lo < -1.5
