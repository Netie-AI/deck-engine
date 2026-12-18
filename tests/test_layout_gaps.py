"""Layout gaps found while writing the hw-report example decks: bad status pills, the matrix y-axis
label, exhibits squeezed by fitted blocks, figures on the closing slide, the section watermark.
Example data only (fictional figures)."""
import re

import pytest

from deck_engine import blocks as B
from deck_engine import diagrams
from deck_engine import html as H
from deck_engine import layouts as L
from deck_engine.style import resolve
from deck_engine.util import contrast, hex_rgb

SRC = "示例数据，非真实（虚构）"

STATUS_TABLE = {"type": "table", "title": "里程碑状态", "columns": [
    {"key": "m", "label": "里程碑", "width": 2},
    {"key": "s", "label": "状态", "format": "status", "tones": {"领先": "good", "达标": "neutral", "滞后": "warn", "落后": "bad"}}],
    "rows": [{"m": "示例里程碑A", "s": "领先"}, {"m": "示例里程碑B", "s": "达标"},
             {"m": "示例里程碑C", "s": "滞后"}, {"m": "示例里程碑D", "s": "落后"}]}

MATRIX = {"type": "diagram", "diagram": "matrix", "x_label": "影响", "y_label": "可能性", "highlight": 1, "cells": [
    {"title": "高可能 · 低影响", "text": "示例风险2项"}, {"title": "高可能 · 高影响", "text": "示例风险1项"},
    {"title": "低可能 · 低影响", "text": "示例风险3项"}, {"title": "低可能 · 高影响", "text": "示例风险2项"}]}

PROCESS = {"type": "diagram", "diagram": "process", "title": "五步流程", "steps": [
    {"label": f"第{i + 1}步", "items": ["示例事项一", "示例事项二", "示例事项三", "示例事项四"]} for i in range(5)]}

LONG_TABLE = {"type": "table", "title": "季度里程碑", "columns": [
    {"key": "q", "label": "季度"}, {"key": "m", "label": "里程碑", "width": 3}, {"key": "o", "label": "责任部门"}],
    "rows": [{"q": f"Q{i % 4 + 1}", "m": f"示例里程碑{i + 1}，按计划推进", "o": "示例部门"} for i in range(8)]}

CHART = {"type": "chart", "chart": "column", "title": "季度订单", "note": "亿元",
         "categories": ["Q1", "Q2", "Q3", "Q4"], "values": [12.0, 15.0, 17.0, 21.0]}

BULLETS = {"type": "bullets", "title": "变化来源", "items": [
    {"title": f"示例驱动{i + 1}", "text": "示例说明，一行，数字均为虚构。"} for i in range(3)]}

CARDS = {"type": "cards", "cols": 3, "items": [
    {"icon": "target", "title": f"示例动作{i + 1}", "text": "示例正文一句。", "points": ["示例要点一", "示例要点二"]} for i in range(3)]}

SPEC = {"kind": "deck", "meta": {"title": "布局缺口（示例数据，非真实）", "lang": "zh"},
        "style": {"pack": "hw-report", "seed": 3, "density": "dense", "card": "outline", "margin_scale": 1.0},   # pinned: the floor is tested, not the seeded look
        "slides": [
            {"layout": "section", "number": "02", "kicker": "SECTION 02 · 示例", "variant": {"section": "watermark"},
             "title": "第二部分：示例章节", "subtitle": "示例副标题，数据均为虚构"},
            {"layout": "table", "title": "4个里程碑中1个落后：示例里程碑D滞后两周", "source": SRC,
             "blocks": [STATUS_TABLE, {"type": "callout", "label": "下一步", "text": "示例：落后项每周复盘一次。"}]},
            {"layout": "panels", "title": "4类风险中1类高可能高影响：示例风险需要优先处理", "source": SRC,
             "blocks": [dict(STATUS_TABLE, col=0, col_weight=1.2), dict(MATRIX, col=1, title="风险矩阵")]},
            {"layout": "stack", "title": "五步流程覆盖8个里程碑：示例流程按季度推进", "source": SRC,
             "blocks": [PROCESS, LONG_TABLE]},
            {"layout": "panels", "title": "季度订单从12亿元升到21亿元：三个示例动作带来增长", "source": SRC,
             "blocks": [dict(CHART, col=0), dict(BULLETS, col=0), dict(CARDS, col=0), dict(LONG_TABLE, col=1)]},
            {"layout": "closing", "kicker": "需要决策", "title": "请批准示例预算1.2亿元，三项动作按季度落地",
             "subtitle": "示例：需要在示例会议上决策", "source": SRC,
             "kpis": [{"value": "1.2", "unit": "亿元", "label": "示例预算合计"}, {"value": "3.6", "unit": "亿元", "label": "示例目标价值"},
                      {"value": "3", "unit": "项", "label": "需要决策的动作"}],
             "points": ["示例：两项为管理动作，无新增预算", "示例：每季度复盘一次"],
             "items": [{"title": "示例动作一：批准预算1.2亿元", "text": "示例说明", "owner": "示例部门", "date": "2027年1月"},
                       {"title": "示例动作二：建立资源池", "text": "示例说明", "owner": "示例部门", "date": "2027年3月"},
                       {"title": "示例动作三：纳入季度考核", "text": "示例说明", "owner": "示例部门", "date": "2027年3月"}]},
        ]}


def _vars(st) -> dict:
    return dict(kv.split(":", 1) for kv in H.soft_vars(st).strip(";").split(";"))


# ---------------------------------------------------------------- 1. bad status pills

def test_bad_pill_is_the_packs_bad_colour_and_reads_apart_from_neutral():
    st = resolve({"pack": "hw-report"})
    v = _vars(st)
    bad, soft, ink = st.c["bad"], v["--bad-soft"], v["--bad-ink"]
    # a tint of the pack's own bad colour, not the neutral pill's grey
    assert soft == H.tone_soft(bad, st) and soft.upper() != st.c["card"].upper()
    gap = sum(abs(a - b) for a, b in zip(hex_rgb(soft), hex_rgb(st.c["card"])))
    assert gap >= 60, f"bad pill {soft} too close to neutral {st.c['card']}"
    # text in the bad hue (darkened only as far as it must) that reads at 4.5:1
    assert contrast(ink, soft) >= 4.5
    assert sum(abs(a - b) for a, b in zip(hex_rgb(ink), hex_rgb(bad))) < 60
    doc, _ = H.build({**SPEC, "slides": [SPEC["slides"][1]]})
    assert 'class="pill pill-bad">落后<' in doc and 'class="pill pill-neutral">达标<' in doc
    assert ".pill-bad{background:var(--bad-soft);color:var(--bad-ink)}" in doc


@pytest.mark.parametrize("pack", ["hw-report", "huawei-red", "consult", "research", "editorial", "cn-dashboard",
                                  "dark-ops", "cinematic-blue"])
def test_good_and_bad_pill_text_reads_on_every_pack(pack):
    st = resolve({"pack": pack})
    v = _vars(st)
    for t in ("good", "bad"):
        assert contrast(v[f"--{t}-ink"], v[f"--{t}-soft"]) >= 4.5, (pack, t)


# ---------------------------------------------------------------- 2. matrix y-axis label

def test_matrix_y_label_is_turned_and_sits_in_its_gutter():
    st = resolve({"pack": "hw-report"})
    w, h = 640, 700
    out = diagrams.render(MATRIX, w, h, st)
    axes = re.findall(r'<div data-x="text" class="dg-axis" style="([^"]+)">([^<]*)<', out)
    assert [t for _, t in axes] == ["影响 &#8594;", "可能性 &#8594;"]
    css = dict(p.split(":", 1) for p in axes[1][0].split(";") if p)
    left, top, bw, bh = (float(css[k].rstrip("px")) for k in ("left", "top", "width", "height"))
    assert css["transform"] == "rotate(-90deg)"
    # turned about its centre: it spans bh across and bw down
    cx, cy = left + bw / 2, top + bh / 2
    x0, x1 = cx - bh / 2, cx + bh / 2
    y0, y1 = cy - bw / 2, cy + bw / 2
    first_cell = float(re.search(r'left:(\d+)px', out.split('class=""')[1]).group(1))
    assert 0 <= x0 and x1 <= first_cell, (x0, x1, first_cell)     # inside the diagram, left of the cells
    assert 0 <= y0 and y1 <= h, (y0, y1)
    assert bw > 400, "the box runs the height of the cells, so the label has room"


# ---------------------------------------------------------------- 3. exhibits keep a floor

def _place(slide, st):
    s = dict(slide, _i=0, blocks=[dict(b) for b in slide["blocks"]])
    return L.place(s, st)[2]


def test_a_chart_keeps_its_floor_beside_fitted_blocks():
    st = resolve(SPEC["style"])
    placed = _place(SPEC["slides"][4], st)
    chart = next(p for p in placed if p[4]["type"] == "chart")
    assert chart[3] >= 280 and chart[3] >= L.floor_height(CHART, chart[2], st) - 1
    for x, y, w, h, b in placed:   # the notes and cards still get a usable box
        assert h >= 150, (b["type"], h)
    # in a plain stack too: a chart, then notes and text that would like all the height
    stack = {"layout": "stack", "title": "x", "blocks": [CHART, BULLETS, {"type": "text", "title": "背景",
             "text": ["示例段落，足够长，需要好几行才能放下，数字均为虚构。" * 3] * 3}]}
    c = next(p for p in _place(stack, st) if p[4]["type"] == "chart")
    assert c[3] >= 280


def test_a_process_keeps_the_height_its_steps_need_over_a_table():
    st = resolve(SPEC["style"])
    placed = _place(SPEC["slides"][3], st)
    proc = next(p for p in placed if p[4]["type"] == "diagram")
    table = next(p for p in placed if p[4]["type"] == "table")
    assert proc[3] >= L.floor_height(PROCESS, proc[2], st) - 1
    assert table[3] >= 44 + 8 * 34, "the table keeps rows it can set at the small size"


def test_floor_height_counts_the_panel_chrome():
    st = resolve({"pack": "hw-report", "seed": 3})
    bare = dict(CHART, title=None, note=None, panel=False)
    assert L.floor_height(bare, 800, st) == L.PLOT_MIN
    assert L.floor_height(CHART, 800, st) >= 278            # a titled chart in a card: 280px or so
    # a chart's takeaway line comes on top of its plot (taken out of it, the bars went flat)
    took = dict(CHART, takeaway="示例：一句结论")
    assert L.floor_height(took, 800, st) == pytest.approx(L.floor_height(CHART, 800, st) + B.take_height(took, 800, st), abs=30)
    assert L.floor_height(BULLETS, 800, st) == 0             # notes fit by shrinking


# ---------------------------------------------------------------- 4. closing slide carries figures

def test_closing_slide_takes_kpis_and_points_on_the_left():
    doc, _ = H.build({**SPEC, "slides": [SPEC["slides"][5]]})
    left = doc.split('class="cl-left"')[1].split('class="cl-act"')[0]
    assert left.count('class="cl-kpi"') == 3 and left.count('class="cl-kpi-v') == 3
    assert "1.2" in left and "示例预算合计" in left and 'class="cl-kpi-v on"' in left
    assert 'class="cl-list cl-points"' in left and "每季度复盘一次" in left
    assert doc.count('class="cl-act"') == 3                  # the action rows are still on the right
    # the simple closing (no action rows) takes them too
    simple = {**SPEC, "style": {"pack": "consult"}, "slides": [
        {"layout": "closing", "title": "谢谢", "items": ["示例一", "示例二"], "kpis": [{"value": "42", "label": "示例"}]}]}
    doc2, _ = H.build(simple)
    assert doc2.count('class="cl-kpi"') == 1 and "cl-list" in doc2


def test_closing_figures_shrink_to_their_columns_and_a_figure_wider_than_its_box_fails():
    """Three money figures on the ask page used to run into each other (they never wrap) with no fail."""
    from deck_engine import engine
    ask = {"layout": "closing", "title": "Decision by 15 December (example data)",
           "kpis": [{"value": "138,000", "unit": "RM", "label": "Phase 1"}, {"value": "147,000", "unit": "RM", "label": "One-off"},
                    {"value": "9,900", "unit": "RM", "label": "Monthly"}],
           "items": [{"title": "Approve Phase 1", "owner": "Management", "date": "15 Dec"}]}
    deck = {"kind": "deck", "meta": {"title": "Ask (fictional)"}, "style": {"pack": "consult"}, "slides": [ask]}
    doc, _ = H.build(deck)
    px = [int(x) for x in re.findall(r'class="cl-kpi-v[^"]*" style="font-size:calc\((\d+)px', doc)]
    assert len(px) == 3 and len(set(px)) == 1 and px[0] < resolve({"pack": "consult"}).t["kpi"]
    rep = engine.render(deck, formats=("html",))["report"]
    assert [x for s in rep["slides"] for x in s["issues"] if x["rule"] == "overflow"] == []
    huge = dict(ask, kpis=[{"value": "1,234,567,890,123,456,789,012,345,678", "unit": "RM"}] * 4)
    rep = engine.render({**deck, "slides": [huge]}, formats=("html",))["report"]
    assert any(x["rule"] == "overflow" and "wider than its box" in x["msg"] for s in rep["slides"] for x in s["issues"])


# ---------------------------------------------------------------- 5. section watermark number

def test_section_watermark_number_is_inside_the_slide_and_faint_by_its_colour():
    doc, _ = H.build({**SPEC, "slides": [SPEC["slides"][0]]})
    css = re.search(r"\.sc-wmnum\{([^}]*)\}", doc).group(1)
    assert "bottom:-" not in css and "opacity" not in css
    m = re.search(r"bottom:(\d+)(?:px)?;height:(\d+)px", css)
    assert m and int(m.group(1)) + int(m.group(2)) <= 1080   # the box's top is on the slide too
    assert re.search(r'class="sc-wmnum" style="color:rgba\(26,26,28,\.07\)">02<', doc)


# ---------------------------------------------------------------- all five in Chrome

def test_gap_slides_render_without_governance_failures():
    from deck_engine import engine
    rep = engine.render(SPEC, formats=("html",))["report"]
    fails = [(s["i"] + 1, x["rule"], x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
    assert fails == [], fails
    rules = {s["i"]: {x["rule"] for x in s["issues"]} for s in rep["slides"]}
    assert "out_of_bounds" not in rules[0]                   # the watermark number stays on the slide
    assert not {"out_of_bounds", "overflow"} & rules[2]      # the matrix labels read
    shrunk = [x for s in rep["slides"] if s["i"] in (3, 4) for x in s["issues"] if x["rule"] == "shrunk"]
    assert shrunk == [], shrunk                              # the process steps and the notes under the chart fit
    assert not {"out_of_bounds", "overflow"} & rules[5]      # figures and points on the closing slide fit
