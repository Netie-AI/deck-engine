"""Blocks fill the box they are given: table rows share the spare height, hbar bars thicken with the
plot height. Measured in Chrome on a one-block page (example data, fictional)."""
from deck_engine import browser as BR
from deck_engine import html as H

TABLE = {"type": "table", "title": "工单", "columns": [{"key": "a", "label": "队列", "width": 2}, {"key": "b", "label": "数量", "format": "num"}],
         "rows": [{"a": f"示例队列{i}", "b": 10 + i} for i in range(5)]}
HBAR = {"type": "chart", "chart": "hbar", "title": "渠道", "categories": ["甲", "乙", "丙", "丁"], "values": [40, 30, 20, 10]}
TWO = {**HBAR, "categories": ["甲", "乙"], "values": [40, 30]}
TWO_ROWS = {**TABLE, "rows": TABLE["rows"][:2]}


def _deck(block):
    return {"kind": "deck", "meta": {"title": "示例", "lang": "zh", "label": "示例数据，非真实数据"}, "style": {"pack": "cn-dashboard", "density": "dense"},
            "slides": [{"layout": "auto", "title": "示例标题", "source": "示例数据", "blocks": [block]}]}


def _measure(block, js):
    doc, _ = H.build(_deck(block))
    with BR.session() as page:
        BR.load(page, doc)
        BR.fit(page)
        return page.evaluate(js)


TABLE_JS = """() => { const t = document.querySelector('#s0 table.tbl'); const b = t.closest('.blk').getBoundingClientRect();
  const r = t.getBoundingClientRect(); const row = t.querySelector('tbody tr').getBoundingClientRect().height;
  return {fill: r.height / Math.max(b.height, 1), box: b.height, row}; }"""
BAR_JS = """() => { const s = document.querySelector('#s0 .blk svg'); const rs = [...s.querySelectorAll('rect,path')].filter(e => e.getAttribute('fill') && !/^none/.test(e.getAttribute('fill')));
  const hs = rs.map(e => e.getBBox().height).filter(h => h > 4 && h < 200); const box = s.getBoundingClientRect().height;
  return {bar: Math.max(...hs), box}; }"""


def test_table_rows_fill_a_tall_box():
    m = _measure(TABLE, TABLE_JS)
    assert m["box"] > 400 and m["fill"] >= 0.75, m


def test_two_row_table_rows_stay_capped():
    m = _measure(TWO_ROWS, TABLE_JS)
    assert m["row"] <= 58 * 2.2 + 2, m


def test_hbar_bars_scale_with_plot_height():
    m = _measure(HBAR, BAR_JS)
    assert m["box"] > 400 and m["bar"] >= 50, m


def test_two_bars_do_not_become_slabs():
    m = _measure(TWO, BAR_JS)
    assert m["bar"] <= 46, m
