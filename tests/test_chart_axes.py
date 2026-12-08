"""Chart axes and point labels found in the studio scale run (round 1). All data is fictional.

- a line in a narrow band far above zero (on-time 93.1 to 95.9) starts its axis near the band, so the rise
  the title states is visible; zero true keeps zero; wide bands and area charts keep zero;
- a scatter axis in a narrow band (utilisation 72 to 94) starts near the band, and point labels keep
  clear of each other and of the dots; the PPTX label takes the same side;
- a chart's floor counts its own legend, labels and axis titles, so a scatter under a table keeps a plot
  it can be read at (the table shrinks or overflows instead); a plot still drawn as a strip fails
  governance (squeezed_chart), so the studio sends it back for repair.
"""
import html as _html
import io
import json
import re

from pptx import Presentation

from deck_engine import browser, charts, engine
from deck_engine import layouts as L
from deck_engine.style import resolve

W, H = 900, 460
QUARTERS = ["2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3"]
SITES = [{"label": "Lakeside", "x": 72.0, "y": 1.8}, {"label": "Valley", "x": 78.0, "y": 1.6},
         {"label": "Ridge", "x": 91.0, "y": 1.1}, {"label": "Summit", "x": 88.0, "y": 1.0},
         {"label": "Harbor", "x": 94.0, "y": 0.9}]


def st():
    return resolve({"pack": "consult", "seed": 3})


def native(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def axis(spec):
    """(bottom, top) of a line or area chart's value axis, as the SVG and the PPTX frame use it."""
    s = dict(spec, series=[{"name": "", "values": spec["values"]}])
    return tuple(charts._line_core(s, W, H, st(), None)[2]["frame"]["y"])


def test_a_line_in_a_narrow_band_starts_near_the_band():
    spec = {"chart": "line", "categories": QUARTERS, "values": [93.1, 93.8, 94.6, 95.9], "unit": "%", "decimals": 1}
    lo, hi = axis(spec)
    assert 90 <= lo < 93.1 and hi >= 95.9
    # the rise fills most of the plot instead of a sliver
    assert (95.9 - 93.1) / (hi - lo) > 0.5


def test_zero_true_wide_bands_and_area_charts_keep_zero():
    narrow = {"chart": "line", "categories": QUARTERS, "values": [93.1, 93.8, 94.6, 95.9]}
    assert axis(dict(narrow, zero=True))[0] == 0
    assert axis(dict(narrow, chart="area"))[0] == 0
    wide = {"chart": "line", "categories": ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], "values": [214, 188, 151, 122, 97, 81]}
    assert axis(wide)[0] == 0
    # zero false keeps its old meaning: the axis starts at the lowest value
    lo = axis(dict(narrow, zero=False))[0]
    assert 90 <= lo <= 93.1


def _label_boxes(doc):
    """Boxes of the point labels in the SVG (the text elements whose words are point labels)."""
    names = {p["label"] for p in SITES}
    boxes = {}
    for m in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*text-anchor="(\w+)"[^>]*>([^<]+)</text>', doc):
        x, y, anchor, s = float(m.group(1)), float(m.group(2)), m.group(3), _html.unescape(m.group(4))
        if s in names:
            boxes[s] = charts._lab_rect(x, y, s, st().t["small"] - 1, False, anchor)
    return boxes


def test_a_scatter_in_a_narrow_band_spreads_its_points_and_labels_do_not_collide():
    spec = {"chart": "scatter", "points": SITES, "x_label": "Utilisation, %", "y_label": "Spoilage, %",
            "quadrants": True, "highlight": [0, 1]}
    doc = charts.render(spec, W, 260, st())
    nat = native(doc)
    assert nat["x_ticks"][0] >= 60          # not 0: the five sites no longer sit in the right quarter
    assert nat["y_ticks"][0] == 0           # 0.9 to 1.8 is not a narrow band: spoilage keeps zero
    boxes = _label_boxes(doc)
    assert set(boxes) == {p["label"] for p in SITES}
    vals = list(boxes.values())
    for i in range(len(vals)):
        for j in range(i + 1, len(vals)):
            assert not charts._overlaps(vals[i], vals[j], pad=0), (list(boxes)[i], list(boxes)[j])
    assert all(p.get("pos") in ("r", "l", "t", "b") for p in nat["points"])
    # zero true still forces zero on both axes
    forced = native(charts.render(dict(spec, zero=True), W, 260, st()))
    assert forced["x_ticks"][0] == 0


SQUEEZED = {
    "kind": "deck", "meta": {"title": "Cold-chain review (example data, not real)", "lang": "en",
                             "source": "Example data, not real"},
    "style": {"pack": "consult", "seed": 3, "density": "dense"},
    "slides": [{
        "layout": "auto", "kicker": "03 Site differences",
        "title": "Valley and Lakeside lose ==1.6% and 1.8%== to spoilage against 0.9% at Harbor",
        "subtitle": "Five sites, 2026-Q3, sorted by spoilage",
        "message": "Spoilage is highest at the two sites without automation, and they are the two least utilised.",
        "source": "Example data, not real.",
        "blocks": [
            {"type": "table", "columns": [{"key": "site", "label": "Site"}, {"key": "cap", "label": "Capacity", "format": "num"},
                                          {"key": "util", "label": "Utilisation", "format": "heat", "unit": "%"},
                                          {"key": "spoil", "label": "Spoilage", "format": "heat", "decimals": 1, "unit": "%"},
                                          {"key": "team", "label": "Managed by"}],
             "total": {"site": "Network", "cap": 78000}, "takeaway": "Both manual sites are run by Team B",
             "rows": [{"site": p["label"], "cap": c, "util": p["x"], "spoil": p["y"], "team": t}
                      for p, c, t in zip(SITES, (12000, 15000, 18000, 9000, 24000), "BBACA")]},
            {"type": "chart", "chart": "scatter", "x_label": "Utilisation, %", "y_label": "Spoilage, %", "quadrants": True,
             "highlight": [0, 1], "title": "Spoilage against utilisation",
             "takeaway": "The busiest site spoils least; the quietest spoils most", "points": SITES},
            {"type": "callout", "label": "So what", "text": "Spoilage follows automation, not load."}]}]}


def test_a_chart_floor_counts_its_axis_titles_and_legend():
    st_ = resolve({"pack": "consult", "seed": 3})
    plain = {"type": "chart", "chart": "column", "title": "Orders", "categories": QUARTERS, "values": [1, 2, 3, 4]}
    scatter = {"type": "chart", "chart": "scatter", "title": "Spoilage against utilisation", "points": SITES,
               "x_label": "Utilisation, %", "y_label": "Spoilage, %"}
    assert L.floor_height(scatter, 1700, st_) >= L.floor_height(plain, 1700, st_) + 30
    # the plot inside the floor is at least PLOT_READ
    inner = L.floor_height(scatter, 1700, st_) - (L.floor_height(plain, 1700, st_) - L.PLOT_MIN)
    assert inner - charts.plot_overhead(scatter, 1600, st_) >= L.PLOT_READ - 12


def test_a_scatter_under_a_table_keeps_its_plot_and_the_pptx_keeps_label_sides():
    res = engine.render(json.loads(json.dumps(SQUEEZED)), formats=("html", "pptx"))
    issues = res["report"]["slides"][0]["issues"]
    assert not [x for x in issues if x["rule"] == "squeezed_chart"], issues
    # the native scatter's labels take the sides the SVG chose
    nat = native(res["files"]["deck.html"].decode("utf-8").split('data-x="chart"', 1)[1])
    sides = [p["pos"] for p in nat["points"]]
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    xml = "".join(sh.chart._chartSpace.xml for sh in prs.slides[0].shapes if sh.has_chart)
    assert re.findall(r'<c:dLblPos val="(\w+)"/>', xml) == sides


def test_a_plot_drawn_as_a_strip_fails_governance(monkeypatch):
    real = browser.measure

    def strip(page):
        out = real(page)
        for m in out:
            for p in m["metrics"].get("chart_plots") or []:
                p["h"] = 82          # what the studio's first cold-chain deck drew
        return out
    monkeypatch.setattr(browser, "measure", strip)
    monkeypatch.setattr(engine.BR, "measure", strip)
    res = engine.render(json.loads(json.dumps(SQUEEZED)), formats=("html",))
    sq = [x for x in res["report"]["slides"][0]["issues"] if x["rule"] == "squeezed_chart"]
    assert sq and sq[0]["severity"] == "fail"
    assert "scatter" in sq[0]["msg"] and "beside the table" in sq[0]["msg"]
