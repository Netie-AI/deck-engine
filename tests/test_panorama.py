"""The dense architecture sheet: one spacing unit, equal peers, nothing outside its box, a page too full is refused."""
import copy
import json
import re
from pathlib import Path

from deck_engine import panorama as P
from deck_engine import schema
from deck_engine.style import resolve

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "examples" / "panorama-library-zh.json").read_text("utf-8"))
B = SPEC["slides"][0]["blocks"][0]
CELLS = next(b for b in B["bands"] if b["kind"] == "cells")
ST = resolve({"pack": "huawei-red"})
BOX = re.compile(r'data-x="(\w+)"[^>]*?left:([\d.-]+)px;top:([\d.-]+)px;width:([\d.-]+)px;height:([\d.-]+)px')


def boxes(spec, w=1740, h=880):
    return [(k, *map(float, v)) for k, *v in BOX.findall(P.render(spec, w, h, ST))]


def test_the_example_is_a_valid_spec():
    assert schema.validate(SPEC) == []


def test_everything_stays_inside_the_page():
    got = boxes(B)
    assert len(got) > 60
    for _, x, y, w, h in got:
        assert x >= 0 and y >= -0.1 and x + w <= 1740.5 and y + h <= 880.5 and w > 0 and h > 0


def test_peer_cells_are_the_same_size_with_the_same_gap():
    only = {"bands": [CELLS]}
    cells = [b for b in boxes(only, 1740, 300) if b[0] == "box" and 200 < b[3] < 330 and b[1] > 180]
    top = min(c[2] for c in cells)
    row = sorted(c for c in cells if abs(c[2] - top) < 1)
    assert len(row) == 5 and max(c[3] for c in row) - min(c[3] for c in row) < 0.2
    gaps = [b[1] - a[1] - a[3] for a, b in zip(row, row[1:])]
    assert all(abs(g - P.GUT) < 0.2 for g in gaps)


def test_a_page_too_full_says_how_much_is_missing_instead_of_squeezing():
    assert P.fit(B, 1740, 880) == 0
    assert P.fit(B, 1740, 300) > 100
    many = copy.deepcopy(B)
    next(b for b in many["bands"] if b["kind"] == "cells")["cols"][0]["head"] = "一个特别特别特别特别特别特别特别特别长的名字"
    assert P._plan(many, 1740)["px"]["head"] >= P.MIN


def test_uneven_columns_are_refused_not_drawn_with_a_hole():
    bad = copy.deepcopy(B)
    next(b for b in bad["bands"] if b["kind"] == "cells")["cols"][1]["cells"].pop()
    assert any("same 1 to 4 cells" in e for e in P.check(bad, "b"))
    assert P.check({"bands": [{"kind": "nope", "label": "x"}]}, "b") and P.check({}, "b")
