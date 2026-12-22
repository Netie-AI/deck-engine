"""Two seeds of one pack must differ in page shape (title, takeaway, callout, ground, cards), not only in colour.
Judged by the structural look distance. Fictional data."""
import json

import pytest

from deck_engine import engine
from deck_engine.studio import look

SLIDE = {"layout": "auto", "kicker": "Revenue", "title": "East leads revenue at 15.1m, west is the gap",
         "message": "East and north carry the plan; west needs a decision this quarter",
         "source": "Fictional example data, not real",
         "blocks": [{"type": "kpis", "items": [{"label": "Revenue", "value": "44.5", "unit": "m"},
                                               {"label": "Margin", "value": "41.8", "unit": "%"},
                                               {"label": "Orders", "value": "12.4", "unit": "k"}]},
                    {"type": "chart", "chart": "column", "title": "Revenue by region", "categories": ["N", "S", "E", "W"],
                     "series": [{"name": "Revenue", "values": [12.4, 9.8, 15.1, 7.2]}]},
                    {"type": "bullets", "title": "Reading", "items": ["East leads", "West shrinks", "South grows"]},
                    {"type": "callout", "text": "Decision: fund the west pilot"}]}
SPEC = {"kind": "deck", "meta": {"title": "Seed variety (fictional)", "lang": "en"}, "style": {},
        "slides": [{"layout": "cover", "title": "Seed variety (fictional)"},
                   SLIDE, {**SLIDE, "title": "South grows 8 percent, north holds"},
                   {"layout": "statement", "kicker": "Why", "title": "One decision moves the plan",
                    "big": {"value": "7.2", "unit": "m", "label": "West revenue"}},
                   {**SLIDE, "title": "West needs a pilot before spring"},
                   {"layout": "closing", "title": "Decision: fund the pilot"}]}
SEEDS = (1, 2, 3, 4, 5, 6)


def sigs(pack, tmp_path_factory):
    root = tmp_path_factory.mktemp(pack)
    out = {}
    for sd in SEEDS:
        spec = json.loads(json.dumps(SPEC))
        spec["style"] = {"pack": pack, "seed": sd, "variety": True}
        engine.render(spec, formats=("png",), out_dir=root / str(sd))
        out[sd] = look.deck_signature(root / str(sd))
    return out


@pytest.mark.parametrize("pack", ["consult", "hw-report"])
def test_seeds_of_one_pack_have_different_page_shapes(pack, tmp_path_factory):
    s = sigs(pack, tmp_path_factory)
    m = look.matrix({str(k): v for k, v in s.items()})
    d = list(m["d"].values())
    # no two seeds are near copies, and the pairs are on the whole clearly different (the old pages had pairs at 0.04 to 0.08
    # and a mean of 0.18 to 0.22; the page shape choices lift both)
    assert min(d) >= 0.15, m["d"]
    assert sum(d) / len(d) >= 0.26, m["d"]
    assert max(d) >= look.CLEAR, m["d"]


def test_a_spec_that_asks_for_no_variety_keeps_the_page_it_always_got():
    """Packs learned new title treatments on 18 Dec 2026; a deck saved before that must not change when it is made again."""
    from deck_engine import style
    old = {"rule", "bar"}
    assert {style.resolve({"pack": "huawei-red", "seed": n}).title_style for n in range(20)} == old
    assert {style.resolve({"pack": "huawei-red", "seed": n, "variety": True}).title_style for n in range(20)} - old
