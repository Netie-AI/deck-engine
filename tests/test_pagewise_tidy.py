"""A block with a broken shape costs itself, never the deck (23 Dec: KeyError 'chart' ended a real run on main)."""
import copy

import pytest

from deck_engine.studio import pagewise

ONE = {"type": "chart", "title": "Cost", "categories": ["Jun", "Jul", "Aug"], "series": [{"name": "a", "values": [3, 2, 1]}], "src": ["H1"]}
GOOD = [
    {**ONE, "chart": "line"},
    {"type": "chart", "chart": "waterfall", "categories": ["a", "b", "c"], "values": [1, 2, 3]},
    {"type": "table", "columns": [{"label": "a", "key": "a", "format": "num"}, {"label": "b", "key": "b"}], "rows": [{"a": 1, "b": "x"}]},
    {"type": "cards", "items": [{"title": "a", "points": ["x"]}, {"title": "b", "value": "12345", "unit": "t"}]},
    {"type": "kpis", "items": [{"label": "a", "value": 12}]},
    {"type": "diagram", "diagram": "swimlane", "lanes": [{"label": "a"}], "steps": []},
    {"type": "diagram", "diagram": "matrix", "items": [{"title": "a"}, {"title": "b"}]},
    {"type": "bullets", "items": ["a", "b"]},
    {"type": "image", "pic": "P1"},
]


def test_a_chart_without_its_name_is_drawn_from_its_numbers():
    b = pagewise.tidy(ONE, {})
    assert b["chart"] == "column" and b["values"] == [3, 2, 1]
    two = {**ONE, "chart": "no such chart", "series": ONE["series"] + [{"name": "b", "values": [1, 2, 3]}]}
    assert pagewise.tidy(two, {})["chart"] == "grouped"
    assert pagewise.drawable({k: v for k, v in b.items() if k != "facts"})


@pytest.mark.parametrize("bad", [None, 7, "x", [], {}, [None], ["x", 3], [[1], {}], {"a": None}], ids=repr)
def test_no_shape_of_a_block_ends_the_deck(bad):
    for good in GOOD:
        for k in list(good):
            if k == "type":
                continue
            for b in ({**copy.deepcopy(good), k: bad}, {a: v for a, v in good.items() if a != k}):
                got = pagewise.tidy(b, {})
                assert got is None or isinstance(got, dict)


def test_every_look_sets_its_page_frame_and_a_project_keeps_it():
    pg = {"title": "Cost fell", "subtitle": "", "message": "It works", "takeaway": "", "notes": "", "chapter": "", "k": 1,
          "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}, {"label": "b", "value": "2"}]}]}
    style = lambda seed, st=None: pagewise.build_spec([copy.deepcopy(pg)], {"title": "t"}, "en", st, seed, "s")["style"]      # noqa: E731
    assert {style(k)["pack"] for k in range(8)} == {"huawei-red"}            # a new deck is Huawei red, whatever the seed
    frames = {(s["pack"], s["msg_style"], s["bg_tone"]) for s in (style(1, {"pack": p}) for p in pagewise.LOOKS)}
    assert len(frames) == len(pagewise.LOOKS) == 4 and len({f[1:] for f in frames}) == 4
    a, b = style(1, {"pack": "hw-report"}), style(6, {"pack": "hw-report"})
    assert all(a[k] == b[k] for k in ("pack", "msg_style", "bg_tone"))
    consult = style(1, {"pack": "consult"})
    assert consult["pack"] == "consult" and consult.get("msg_style") not in ("rail", "bar")
    assert pagewise.pack_of("please use consult") == "consult"
    assert pagewise.pack_of("consulting-light") == "consulting-light"
    assert pagewise.pack_of("swiss grid") == "swiss-grid"
    assert pagewise.pack_of("cinematic-blue look") == "cinematic-blue"
    assert pagewise.pack_of("a ferry operations review") is None
    names = pagewise.pack_cycle()
    assert "huawei-red" in names and "consult" in names and names[0] in pagewise.LOOKS


def test_a_long_table_under_key_figures_gets_its_own_column():
    chart = lambda t: {"type": "chart", "chart": "column", "title": t, "categories": ["Jun", "Nov"], "values": [411, 605]}      # noqa: E731
    table = lambda n: {"type": "table", "columns": [{"key": "m", "label": "Month"}], "rows": [{"m": str(i)} for i in range(n)]}      # noqa: E731
    tiles = {"type": "kpis", "items": [{"label": "Added", "value": "194"}]}
    for k in range(6):
        cols = [b["col"] for b in pagewise.arrange([chart("a"), chart("b"), table(6), tiles], k)[1] if b["type"] != "kpis"]
        assert sorted(cols) == [0, 1, 2], (k, cols)
    assert {b.get("col") for b in pagewise.arrange([chart("a"), chart("b"), table(3), tiles], 0)[1] if b["type"] != "kpis"} == {0, 1}
