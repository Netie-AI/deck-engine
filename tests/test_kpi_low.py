"""The figure of a KPI is what the tile is for: however low the tile, it is larger than its own label."""
import re

import pytest

from deck_engine import blocks, style


ITEMS = [{"label": "累计加班工时", "value": "5153", "unit": "小时", "foot": "1 至 11 月合计"}, {"label": "加班占比", "value": "6", "unit": "%", "foot": "1 至 11 月合计"}]


def sizes(html):
    return [int(x) for x in re.findall(r'class="kpi-val" style="font-size:(\d+)px"', html)]


@pytest.mark.parametrize("h", [96, 110, 130, 150, 200, 300])
def test_a_figure_is_larger_than_its_label_at_every_height(h):
    st = style.resolve({"pack": "huawei-review"})
    html = blocks._kpis({"type": "kpis", "items": ITEMS, "style": "card"}, 1500, h, st, {"slide": 1})
    got = sizes(html)
    assert len(got) == 2 and min(got) >= st.t["small"] * 1.5, (h, got, st.t["small"])
    assert "kpi-side" in html if h <= 110 else h < 200 or "kpi-side" not in html      # beside its words in a low tile; a tall one keeps its order: label, figure, note


def test_the_title_of_every_framed_panel_stands_off_its_edge():
    """blocks.py keeps the room for it; the style sheet had forgotten one of the seven."""
    import inspect

    from deck_engine import html
    src = inspect.getsource(blocks)
    lifted = re.search(r"lift = 8 if head and ps in \(([^)]*)\)", src)[1].replace('"', "").split(", ")
    css = inspect.getsource(html)
    rule = re.search(r"\n([^\n{]*p-head-filled[^\n{]*)\{padding:0 20px;margin-top:8px\}", css)[1]
    assert len(lifted) >= 6 and [x for x in lifted if f".p-head-{x}" not in rule] == []
