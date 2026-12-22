"""Table columns never narrower than their widest unbreakable piece, and the clipped-cell measure.
No browser here; the Chrome measure is in tests/test_render.py. Fictional data."""
import re

from deck_engine import blocks, browser
from deck_engine.style import resolve
from deck_engine.util import text_width

ST = resolve({"pack": "consult", "variety": True})      # new decks plan their columns; the browser fit covers every deck
# a compose-style table: numeric columns carry width 1, the text column none, so it used to get 1/6 of 580px
COLS = [{"key": "wh", "label": "Warehouse"}, {"key": "load", "label": "Load (kg)", "format": "bar", "width": 1.6},
        {"key": "share", "label": "Share (%)", "format": "num", "decimals": 1, "width": 1},
        {"key": "cap", "label": "Capacity (kg)", "format": "num", "width": 1},
        {"key": "pct", "label": "Load (%)", "format": "num", "decimals": 1, "width": 1}, {"key": "region", "label": "Region"}]
ROWS = [{"wh": "WH-E", "load": 88000, "share": 29.9, "cap": 90000, "pct": 97.8, "region": "North"},
        {"wh": "WH-A", "load": 72000, "share": 24.5, "cap": 100000, "pct": 72.0, "region": "South"}]


def widths(html, w):
    return [float(x) / 100 * w for x in re.findall(r'<th style="width:([\d.]+)%', html)]


def test_header_word_gets_its_width():
    html = blocks._table({"columns": COLS, "rows": ROWS}, 580, 560, ST, {})
    ws = widths(html, 580)
    head = text_width("WAREHOUSE", max(14, ST.t["foot"]), True) + 9 * max(14, ST.t["foot"]) * 0.06
    assert ws[0] >= head + 14, (ws[0], head)
    assert abs(sum(ws) - 580) < 1


def test_bar_number_keeps_its_width_and_the_bar_gives_way():
    html = blocks._table({"columns": COLS, "rows": ROWS}, 580, 560, ST, {})
    vw = re.search(r'class="cbar-val" style="width:(\d+)px"', html)
    assert vw and int(vw.group(1)) >= 40
    assert re.search(r'class="cbar" style="width:calc\(100% - \d+px\)"', html)


def test_body_font_steps_down_before_anything_clips_and_never_under_14():
    cols = [{"key": k, "label": k.upper(), "format": "num"} for k in "abcdef"] + [{"key": "st", "label": "Status", "format": "status"}]
    rows = [dict({k: 98765432 for k in "abcdef"}, st="below hurdle")]
    html = blocks._table({"columns": cols, "rows": rows}, 760, 300, ST, {})
    px = int(re.search(r"font-size:calc\((\d+)px", html).group(1))
    assert 14 <= px < ST.t["body"]


def test_a_table_that_cannot_fit_keeps_its_weights_for_the_measure_to_fail():
    cols = [{"key": k, "label": "Column " + k, "format": "num"} for k in "abcdefghijkl"]
    rows = [{k: 123456789 for k in "abcdefghijkl"}]
    w, fs, out = blocks._floor_widths(cols, rows, [1] * 12, 600, 19, ST)
    assert w == [1] * 12 and fs == 19


def test_tables_that_already_fit_are_left_alone():
    cols = [{"key": "a", "label": "Site"}, {"key": "b", "label": "Load", "format": "num"}]
    rows = [{"a": "Ipoh", "b": 12}]
    assert blocks._floor_widths(cols, rows, [1, 1], 800, 19, ST)[:2] == ([1, 1], 19)


def test_chinese_text_breaks_per_character_so_it_does_not_widen_its_column():
    assert blocks._longest("物料编码不统一，安全库存层层加码", 19) < text_width("物料", 19) + 1


def test_measure_script_checks_table_cells():
    assert "clippedCells" in browser.MEASURE_JS and "cut off by the column" in browser.MEASURE_JS


def test_a_saved_deck_keeps_its_planned_widths_and_leaves_the_rest_to_the_browser():
    saved = resolve({"pack": "consult"})
    html = blocks._table({"columns": COLS, "rows": ROWS}, 580, 560, saved, {})
    total = sum(c.get("width", 1) for c in COLS)
    assert [round(x) for x in widths(html, 580)] == [round(580 * c.get("width", 1) / total) for c in COLS]
    assert "clipsCell" in browser.FIT_JS and "textRoom" in browser.FIT_JS
