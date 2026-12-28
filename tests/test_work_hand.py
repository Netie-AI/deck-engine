"""A finished deck changed by hand: typed words and figures, page order, one page laid out again, a knowledge base design, undo."""
import json

import pytest

from deck_engine.studio import kb_fill as K
from deck_engine.studio.work import desk, hand
from tests.test_work import PAPER, done, web  # noqa: F401


def slides(tmp, pid, rid):
    return json.loads((tmp / "same" / "projects" / pid / "runs" / rid / "spec.json").read_text("utf-8"))["slides"]


@pytest.fixture
def deck(web, tmp_path):  # noqa: F811
    """Three pages: a chart, a table, cards; figures that come back on another page."""
    spec = {"kind": "deck", "meta": {"title": "Cost review", "lang": "en"}, "style": {"pack": "huawei-red", "density": "dense"}, "slides": [
        {"layout": "cover", "title": "Cost review"},
        {"layout": "auto", "title": "Cost fell to 108.2 in Nov", "blocks": [{"type": "chart", "chart": "column", "title": "Unit cost", "categories": ["Sep", "Oct", "Nov"], "values": [117.7, 112.4, 108.2]},
                                                                      {"type": "bullets", "items": ["Night shift ended", "Parts are bought once a month"]}]},
        {"layout": "auto", "title": "Three sites did it", "blocks": [{"type": "table", "columns": [{"key": "a", "label": "Site"}, {"key": "b", "label": "Cost"}], "rows": [{"a": "North", "b": 108.2}, {"a": "South", "b": 99.5}, {"a": "East", "b": 101.3}]}]},
        {"layout": "auto", "title": "What is next", "blocks": [{"type": "cards", "items": [{"title": "Buy", "text": "One order a month for all sites"}, {"title": "Plan", "text": "Shifts are set two weeks ahead"}]}]}]}
    ch = web.post("/api/work/chats").json()
    m = desk.finished(tmp_path, ch["pid"], ch["cid"], spec, tmp_path, "show me")
    return web, tmp_path, ch["pid"], ch["cid"], m["run"]


def test_typed_figures_reach_the_page_and_the_old_ones_are_named(deck):
    c, tmp, pid, cid, rid = deck
    base = f"/api/work/projects/{pid}/runs/{rid}"
    f = c.get(f"{base}/fields/2").json()
    g = f["grids"][0]
    assert [r[0]["v"] for r in g["rows"]] == ["Sep", "Oct", "Nov"] and any(x["v"] == "Night shift ended" for x in f["lines"])
    out = done(c, c.post(f"{base}/edit", json={"chat": cid, "page": 2, "sets": [{"at": g["rows"][2][1]["at"], "v": "105,000.5"}, {"at": ["title"], "v": "Cost fell in Nov"}]}))
    s = slides(tmp, pid, out["run"])
    assert s[1]["blocks"][0]["values"] == [117.7, 112.4, 105000.5] and s[1]["title"] == "Cost fell in Nov"
    assert "108.2" in out["text"] and "第 3 页" in out["text"]          # the table on page 3 still has the old figure
    assert s[2] == slides(tmp, pid, rid)[2]
    back = c.post(f"/api/work/projects/{pid}/runs/{out['run']}/undo?chat={cid}").json()
    assert back["run"] == rid


def test_a_figure_stays_a_figure_and_only_what_is_there_can_be_typed(deck):
    c, tmp, pid, cid, rid = deck
    for sets in ([{"at": ["blocks", 0, "values", 1], "v": "a lot"}], [{"at": ["blocks", 0, "type"], "v": "table"}], [{"at": ["own", "layout"], "v": "x"}], [{"at": ["title"], "v": " "}], []):
        r = c.post(f"/api/work/projects/{pid}/runs/{rid}/edit", json={"page": 2, "sets": sets})
        assert c.get(f"/api/work/jobs/{r.json()['job']}").json()["state"] == "failed", sets


def test_a_row_is_added_and_taken_away_in_every_series(deck):
    c, tmp, pid, cid, rid = deck
    base = f"/api/work/projects/{pid}/runs"
    out = done(c, c.post(f"{base}/{rid}/edit", json={"page": 2, "rows": [{"at": ["blocks", 0, "categories"], "i": 0, "do": "drop"}]}))
    b = slides(tmp, pid, out["run"])[1]["blocks"][0]
    assert b["categories"] == ["Oct", "Nov"] and b["values"] == [112.4, 108.2]
    out = done(c, c.post(f"{base}/{rid}/edit", json={"page": 3, "rows": [{"at": ["blocks", 0, "rows"], "i": 2, "do": "add"}]}))
    assert len(slides(tmp, pid, out["run"])[2]["blocks"][0]["rows"]) == 4


def test_pages_move_copy_and_go(deck):
    c, tmp, pid, cid, rid = deck
    go = lambda **x: [s["title"] for s in slides(tmp, pid, done(c, c.post(f"/api/work/projects/{pid}/runs/{rid}/page", json=x))["run"])]      # noqa: E731
    a, b, d = "Cost fell to 108.2 in Nov", "Three sites did it", "What is next"
    assert go(page=4, do="move", to=2) == ["Cost review", d, a, b]
    assert go(page=2, do="move", to=4) == ["Cost review", b, d, a]
    assert go(page=2, do="copy") == ["Cost review", a, a, b, d]
    assert go(page=3, do="drop") == ["Cost review", a, d]
    r = c.post(f"/api/work/projects/{pid}/runs/{rid}/page", json={"page": 1, "do": "drop"})
    assert c.get(f"/api/work/jobs/{r.json()['job']}").json()["state"] == "failed"


def test_one_page_is_laid_out_again_and_no_other(deck):
    c, tmp, pid, cid, rid = deck
    was = slides(tmp, pid, rid)
    out = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid}/page", json={"page": 2, "do": "layout"}))
    now = slides(tmp, pid, out["run"])
    assert now[1] != was[1] and now[1]["title"] == was[1]["title"] and now[2:] == was[2:] and now[0] == was[0]
    text = json.dumps(now[1])
    assert all(x in text for x in ("117.7", "112.4", "108.2", "Night shift ended"))


def fake(answers):
    def ask(system, prompt, _n=0, need=None):
        assert need == "slide"
        page = json.loads(prompt.split("examples only):\n", 1)[1].split("\n\nRules", 1)[0])
        return {"slide": answers(page)}
    return ask


def filled(page, extra=""):
    """The design with other words of the same length and no figure of its own."""
    def new(o, k=None):
        if isinstance(o, dict):
            return {a: new(b, a) if a not in K.STRUCT else b for a, b in o.items()}
        if isinstance(o, list):
            return [new(x, k) for x in o]
        if isinstance(o, str):
            return ("Night shift ended " * 20)[:max(3, int(K.units(o) * 1.6))].strip()
        return o if isinstance(o, bool) or k in ("decimals", "col_weight", "weight", "highlight", "cols") else 108.2
    out = new(page)
    out["title"] = "Cost fell to 108.2 in Nov" + extra
    return out


def test_a_page_goes_on_a_design_of_the_shelf_and_back(deck, monkeypatch):
    c, tmp, pid, cid, rid = deck
    one = {"layout": "stack", "title": "Old words of the design here", "message": "The old message of this page", "blocks": [
        {"type": "kpis", "items": [{"label": "First old label", "value": "71", "unit": "%"}, {"label": "Second old label", "value": "72", "unit": "%"}, {"label": "Third old label", "value": "73", "unit": "%"}]},
        {"type": "table", "columns": [{"key": "a", "label": "Old column"}, {"key": "b", "label": "Old figure"}], "rows": [{"a": f"Old row number {i}", "b": 70 + i} for i in range(5)]}]}
    t = lambda ref, kb: {**K.patterns()[0], "ref": ref, "native": one, "polished": kb, "moment": "kpi_dashboard"}      # noqa: E731
    monkeypatch.setattr(hand, "designs", lambda _s: [t("kb+/a", True), t("engine/b", False)])
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", fake(filled))
    out = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid}/design", json={"chat": cid, "pages": [2]}))
    was, now = slides(tmp, pid, rid), slides(tmp, pid, out["run"])
    assert "1 页来自你的资料库" in out["text"] and now[2:] == was[2:]
    assert now[1]["layout"] == "stack" and [b["type"] for b in now[1]["blocks"]] == ["kpis", "table"]
    parts = c.get(f"/api/work/projects/{pid}/runs/{out['run']}/parts").json()
    assert len(next(p for p in parts["pages"] if p["page"] == 2)["parts"]) == 2         # its visuals can be clicked like any other
    f = c.get(f"/api/work/projects/{pid}/runs/{out['run']}/fields/2").json()
    assert len(f["grids"]) == 1
    again = done(c, c.post(f"/api/work/projects/{pid}/runs/{out['run']}/page", json={"page": 2, "do": "layout"}))
    assert "Unit cost" in json.dumps(slides(tmp, pid, again["run"])[1])                 # its own blocks are back


def test_what_was_typed_survives_another_layout(deck):
    c, tmp, pid, cid, rid = deck
    base = f"/api/work/projects/{pid}/runs"
    a = done(c, c.post(f"{base}/{rid}/page", json={"page": 2, "do": "layout"}))["run"]
    f = c.get(f"{base}/{a}/fields/2").json()
    b = done(c, c.post(f"{base}/{a}/edit", json={"page": 2, "sets": [{"at": f["grids"][0]["rows"][0][1]["at"], "v": "120.4"}]}))["run"]
    for _ in range(2):
        b = done(c, c.post(f"{base}/{b}/page", json={"page": 2, "do": "layout"}))["run"]
        text = json.dumps(slides(tmp, pid, b)[1])
        assert "120.4" in text and "117.7" not in text


def test_a_made_up_figure_never_gets_on_the_page(deck, monkeypatch):
    c, tmp, pid, cid, rid = deck
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", fake(lambda p: filled(p, " and 987.65 in Dec")))
    r = c.post(f"/api/work/projects/{pid}/runs/{rid}/design", json={"pages": [2]})
    j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
    assert j["state"] == "failed" and "保持原样" in j["error"]


def test_a_page_that_cannot_be_drawn_costs_a_try_and_not_the_job(deck, monkeypatch):
    c, tmp, pid, cid, rid = deck
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", fake(lambda p: {**filled(p), "blocks": [{"type": "kpis", "items": [{"label": "a", "value": 1.0, "decimals": 0.5}]}]}))
    r = c.post(f"/api/work/projects/{pid}/runs/{rid}/design", json={"pages": [2]})
    j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
    assert j["state"] == "failed" and "保持原样" in j["error"]


def test_every_studio_has_designs_without_a_knowledge_base(tmp_path):
    got = hand.designs(tmp_path)
    assert len(got) > 60 and not any(t["moment"] in hand.FIXED for t in got)


def test_a_tile_does_not_show_a_figure_nobody_gave():
    page = lambda v: {"blocks": [{"type": "kpis", "items": [{"label": "Cost detail", "value": v}, {"label": "Cost", "value": "108.2"}]}]}      # noqa: E731
    ok = K.Figures("Cost fell to 108.2\nThree sites, 4 open points")
    assert hand._filler(page("0"), ok) == ["0 (Cost detail)"] and not hand._filler(page("4"), ok) and not hand._filler(page("TBC"), ok)


def test_house_rejects_filler_mix_donut_list_dollar_and_lost_steps():
    ok = K.Figures("Approve the gearbox by 21 October 2026\nPassengers 184000")
    filler = {"blocks": [{"type": "chart", "chart": "column", "categories": ["Vessels Returned", "On time"],
                          "series": [{"name": "x", "values": [0, 91]}]}]}
    assert any("0 (" in x for x in hand._filler(filler, ok))
    mix = {"blocks": [{"type": "chart", "chart": "column", "categories": ["Returned", "On-time %"],
                       "series": [{"name": "Vessels Returned", "values": [0]}, {"name": "On time %", "values": [91]}]}]}
    assert hand._mix(mix)
    donut = {"blocks": [{"type": "chart", "chart": "donut", "categories": ["On time", "Overtime", "Fuel"],
                         "values": [91, 22, 9]}]}
    assert any("donut" in x for x in hand._mix(donut))
    lists = {"blocks": [{"type": "table", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": "[24, 26, 23]"}]}]}
    assert hand._lists(lists)
    money = {"blocks": [{"type": "kpis", "items": [{"label": "Rev", "value": "$2.76M"}]}]}
    assert hand._money(money, "Ticket revenue 2.76 million")
    old = {"title": "Next steps", "takeaway": "Approve the gearbox by 21 October 2026",
           "blocks": [{"type": "cards", "items": [{"title": "A", "text": "Open a second ticket gate: by 15 November 2026"}]}]}
    lost = {"title": "Fleet", "blocks": [{"type": "kpis", "items": [{"label": "On time", "value": "91"}]}]}
    assert hand._keep(old, lost)
    same_fig = {"title": "Fleet", "takeaway": "",
                "blocks": [{"type": "kpis", "items": [{"label": "When", "value": "21"}]}]}
    assert any("date" in x for x in hand._keep(old, same_fig))
    kept_dates = {"title": "Next", "takeaway": "Approve the gearbox by 21 October",
                  "blocks": [{"type": "cards", "items": [{"title": "A", "text": "Open a second ticket gate by 15 November 2026"}]}]}
    assert not hand._keep(old, kept_dates)
    words_only = {"blocks": [{"type": "chart", "chart": "column", "categories": ["Vessels Returned", "Trips"],
                              "series": [{"name": "count", "values": [12, 9]}]}]}
    assert not hand._mix(words_only)


def test_house_page_keeps_original_takeaway_when_adapt_omits_it():
    p = {"title": "Next", "takeaway": "Approve the gearbox by 21 October 2026",
         "blocks": [{"type": "cards", "items": [{"title": "Gate", "text": "Open a second ticket gate: by 15 November 2026"}]}]}
    new = {"title": "Next", "takeaway": "", "blocks": p["blocks"]}
    q = {**p, **{k: str(new.get(k) or p.get(k) or "") for k in ("title", "subtitle", "message", "takeaway")}}
    assert "Approve" in q["takeaway"]
    onto = open(hand.__file__, encoding="utf-8").read().split("def _onto", 1)[1].split("def kb_first", 1)[0]
    assert "or p.get(k) or \"\"" in onto and '"takeaway": ""' not in onto


def test_two_values_with_only_a_comma_between_them_are_read():
    assert K.Figures._nums("Score 7 of 9: 4.39,18.6") == [7.0, 9.0, 4.39, 18.6]
    assert K.Figures._nums("12,576 and 182,195,201") == [12576.0, 182195201.0, 182.0, 195.0, 201.0]


def test_a_titled_strip_keeps_figures_off_their_labels_and_their_decimals(tmp_path):
    from deck_engine import engine
    from deck_engine.util import fmt_num
    assert [fmt_num(v) for v in (113.4, 113.3712, 12576, 1250.5, 37.0)] == ["113.4", "113", "12,576", "1,250", "37"]
    page = {"layout": "panels", "title": "Two sites carry most of the work", "blocks": [
        {"type": "kpis", "title": "Both sites", "items": [{"label": f"Site {k}", "value": "12,576", "unit": "jobs", "foot": "share 30%"} for k in range(4)]},
        {"type": "chart", "chart": "column", "categories": ["A", "B"], "series": [{"name": "Cost", "values": [113.4, 112.7]}], "col": 0},
        {"type": "bullets", "items": ["Cost follows volume"], "col": 1}]}
    rep = engine.render({"kind": "deck", "title": "T", "lang": "en", "style": {"pack": "huawei-red"}, "slides": [page]}, ("html",), tmp_path)["report"]
    assert "text_overlap" not in str(rep), rep


def test_a_stack_of_one_series_shows_each_figure_once(tmp_path):
    from deck_engine import engine
    page = {"title": "Overtime rose", "blocks": [{"type": "chart", "chart": "stacked", "categories": ["Jun", "Nov"], "series": [{"name": "Hours", "values": [411, 605]}]}]}
    html = engine.render({"kind": "deck", "title": "T", "lang": "en", "style": {"pack": "huawei-red"}, "slides": [page]}, ("html",), tmp_path)["files"]["deck.html"]
    html = html.decode("utf-8") if isinstance(html, bytes) else html
    assert html.count(">411<") == 1 and html.count(">605<") == 1


def test_the_writer_is_told_that_the_table_counts_when_a_note_says_otherwise():
    from deck_engine.studio import pagewise
    assert "The table counts" in pagewise.PLAN and "the figures count" in pagewise.WRITE


def test_cards_with_a_hole_where_the_others_have_a_chart_go_back():
    page = lambda n: {"blocks": [{"type": "cards", "items": [{"title": str(i), **({"chart": {"chart": "column"}} if i < n else {})} for i in range(4)]}]}      # noqa: E731
    assert [bool(hand._uneven(page(n))) for n in range(5)] == [False, False, True, True, False]


def test_two_bars_that_only_fill_a_slot_go_back():
    page = lambda n: {"blocks": [{"type": "chart", "chart": "hbar", "categories": list("abcd")[:n], "values": [3, 2, 1, 4][:n]}]}      # noqa: E731
    assert hand._tiny(page(2), {"blocks": []}) and not hand._tiny(page(3), {"blocks": []}) and not hand._tiny(page(2), page(2))
