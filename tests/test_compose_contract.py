"""DE-JUDGE-6: the page /compose lays out shows only figures a number judge can trace to the evidence.

Every bug of the "Create judge number" topic (#27, #41, #60, #74, #81, #100) was the engine putting a
number on its own fallback page that the rows do not say: row counts in a title, a value rounded to 0,
axis ticks, section numbers, TOC and caption numbers. This contract renders fictional evidence through
/compose and reads page_text: every figure in `text` must trace to the evidence by the acceptance rules
of the DMS Create judge (dms_core.create_generator._unsupported): the value at the precision shown, a
number in the evidence text, a share of a column within one point, or a difference of two cells in a
column. page_number, markers and ticks are the engine's own numbering and are not judged.
Needs Chrome (CI runs it in the page text step). All data is fictional.
"""
import re

import pytest

from deck_engine import docs, engine
from deck_engine.compose import compose
from deck_engine.docs import pdf_page_text

NUM = re.compile(r"(?<![A-Za-z0-9_.])-?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(%)?")

months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
regions = [{"region": "North", "sales": 120.5, "cost": 80.25}, {"region": "South", "sales": 80.25, "cost": 60.0}, {"region": "East", "sales": 60.125, "cost": 30.5}, {"region": "West", "sales": 41.0, "cost": 22.75}]
trend = [{"month": m, "orders": o} for m, o in zip(months, [15, 18, 21, 24, 27, 30])]
mix = [{"channel": "Web", "share_pct": 55.5}, {"channel": "Store", "share_pct": 30.25}, {"channel": "Phone", "share_pct": 14.25}]
bridge = [{"step": "Start", "amount": 100.0}, {"step": "Price", "amount": 12.5}, {"step": "Volume", "amount": -7.25}, {"step": "End", "amount": 105.25}]
stores = [{"store": f"Store {chr(65 + i % 26)}{chr(65 + i // 26)}", "sales": 1000 + i * 37.125} for i in range(30)]
CORPUS = {
 "en-deck": {"kind": "deck", "title": "Quarterly review (fictional data)", "source": "Fictional example data", "sections": [
    {"title": "Headline", "body": "Revenue held. Margin improved.", "rows": [{"revenue": 1234567, "margin_pct": 12.5, "orders": 845}]},
    {"title": "North leads on sales", "body": "North sells the most. West the least.", "charts": [{"label": "Sales by region", "type": "bar", "x": "region", "series": ["sales"], "rows": regions}]},
    {"title": "Orders doubled", "body": "Orders rose every month.", "charts": [{"label": "Orders", "type": "line", "x": "month", "series": ["orders"], "rows": trend}]},
    {"title": "Web is half the mix", "body": "Web leads.", "charts": [{"label": "Channel mix", "type": "pie", "x": "channel", "series": ["share_pct"], "rows": mix}]},
    {"title": "Price beat volume", "body": "Price added more.", "charts": [{"label": "Bridge", "type": "waterfall", "x": "step", "series": ["amount"], "rows": bridge}]},
    {"title": "Sales and cost by region", "body": "Cost tracks sales.", "charts": [{"label": "Sales and cost", "type": "combo", "x": "region", "series": ["sales", "cost"], "rows": regions}]},
    {"title": "All stores", "body": "Thirty stores.", "rows": stores},
    {"title": "Next", "body": "Fund the north. Review in March."}]},
 "zh-deck": {"kind": "deck", "lang": "zh", "title": "月度经营（示例数据）", "source": "示例数据", "sections": [
    {"title": "核心指标", "body": "收入稳定。", "rows": [{"revenue_wan": 9999.5, "growth_pct": 12.5, "orders": 845}]},
    {"title": "区域销售", "body": "北区领先。", "charts": [{"label": "区域销售", "type": "bar", "x": "region", "series": ["sales"], "rows": regions}]},
    {"title": "订单趋势", "body": "逐月上升。", "charts": [{"label": "订单", "type": "line", "x": "month", "series": ["orders"], "rows": trend}]},
    {"title": "门店", "body": "三十家门店。", "rows": stores},
    {"title": "下一步", "body": "复盘末位门店；调整排班。"}]},
 "en-doc": {"kind": "doc", "title": "Memo (fictional data)", "sections": [
    {"title": "Headline", "body": "Revenue held.", "rows": [{"revenue": 1234567, "margin_pct": 12.5}]},
    {"title": "By region", "body": "North leads.", "rows": regions, "charts": [{"label": "Sales", "type": "bar", "x": "region", "series": ["sales"], "rows": regions}]},
    {"title": "Stores", "body": "Thirty stores.", "rows": stores}], "asks": ["Ops - review the bottom ten"]},
 "zh-doc": {"kind": "doc", "lang": "zh", "title": "年度报告（示例数据）", "sections": [
    {"title": "收入", "body": "增长。", "rows": regions, "charts": [{"label": "区域销售", "type": "line", "x": "month", "series": ["orders"], "rows": trend}]},
    {"title": "成本", "body": "下降。", "rows": [{"item": "人工", "cost": 30.5}, {"item": "物料", "cost": 22.25}]},
    {"title": "门店", "body": "三十家。", "rows": stores}], "asks": ["复盘"]},
}


def _pool(ev):
    vals, texts = [], []

    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            vals.append(float(o))
        elif isinstance(o, str):
            texts.append(o)
        else:
            for v in (o.values() if isinstance(o, dict) else o):
                walk(v)
    walk(ev)
    for t in texts:
        vals.extend(float(m.group(1).replace(",", "")) for m in NUM.finditer(t))
    derived = []
    for sec in ev.get("sections", []):
        for rows in [sec.get("rows") or []] + [c.get("rows") or [] for c in sec.get("charts") or []]:
            cols = {}
            for r in rows:
                for k, v in r.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        cols.setdefault(k, []).append(float(v))
            for vs in cols.values():
                total = sum(vs)
                shares = [100 * v / total for v in vs] if total else []
                derived.append((shares, [a - b for a in vs for b in vs]))
    return vals, derived


def _traced(token, pct, vals, derived):
    x = float(token.replace(",", ""))
    dec = len(token.split(".")[1]) if "." in token else 0
    if any(round(abs(v), dec) == round(x, dec) or (pct and round(abs(v) * 100, dec) == round(x, dec)) for v in vals):
        return True
    for shares, diffs in derived:
        if pct and any(abs(s - x) <= 1.0 for s in shares):
            return True
        if any(round(abs(d), dec) == round(x, dec) for d in diffs):
            return True
    return False


def _untraced(ev):
    spec, _ = compose(ev)
    vals, derived = _pool(ev)
    rendered = docs.render(spec, formats=("pdf",)) if spec["kind"] == "doc" else engine.render(spec, formats=("html",))
    rep = rendered["report"]
    bad = [(p.get("slide") or p.get("page"), m.group(0), line)
           for p in rep["page_text"] for line in p["text"] for m in NUM.finditer(line)
           if not _traced(m.group(1), bool(m.group(2)), vals, derived)]
    return rep["fails"], bad


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_the_composed_page_shows_only_figures_the_evidence_says(name):
    fails, bad = _untraced(CORPUS[name])
    assert fails == 0
    assert bad == [], bad


def test_the_contract_catches_an_invented_figure():
    """The guard must be able to fail: a figure the evidence does not say, put on the page, is caught."""
    ev = {**CORPUS["en-deck"], "sections": [dict(CORPUS["en-deck"]["sections"][1], body="North sells 987.5 a day.")]
          + CORPUS["en-deck"]["sections"][2:]}
    vals, derived = _pool(CORPUS["en-deck"])            # judge against the evidence without the invention
    spec, _ = compose(ev)
    rep = engine.render(spec, formats=("html",))["report"]
    shown = [m for p in rep["page_text"] for line in p["text"] for m in NUM.finditer(line)]
    assert any(m.group(0) == "987.5" and not _traced("987.5", False, vals, derived) for m in shown)


def test_doc_chart_ticks_are_taken_as_one_run_only():
    import pymupdf as fitz
    d = fitz.open()
    p = d.new_page()
    for k, line in enumerate(["Body", "0", "10", "20", "30", "Jan", "Feb", "Table", "10", "1"]):
        p.insert_text((72, 72 + 18 * k), line)
    page = pdf_page_text(d.tobytes(), "{n}", tick_runs=[["0", "10", "20", "30"], ["5"]])[0]
    assert page["ticks"] == ["0", "10", "20", "30"]
    assert page["text"] == ["Body", "Jan", "Feb", "Table", "10"]   # the table's 10 stays: it is not a run
