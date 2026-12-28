"""The catalogue of visuals and the page writer: nothing is lost in a swap, no figure without its source, no half empty page."""
import copy

import pytest

from deck_engine import schema, visuals as V
from deck_engine.studio import crunch, deck_like, pagewise as P

BARS = {"type": "chart", "chart": "hbar", "title": "人天", "unit": "人天", "categories": ["甲", "乙", "丙", "丁"], "values": [40, 25.5, 20, 9]}
STEPS = {"type": "diagram", "diagram": "process", "title": "流程", "steps": [{"label": "提交", "items": ["填单"]}, {"label": "评审", "items": ["两天内"]}, {"label": "执行", "items": ["按窗口"]}]}
CARDS = {"type": "cards", "title": "要点", "items": [{"title": "一", "text": "甲说清楚"}, {"title": "二", "text": "乙说清楚", "points": ["细节"]}, {"title": "三", "text": "丙说清楚"}]}


def words(b):
    return {str(v) for _, v in P.leaves(b)}


@pytest.mark.parametrize("b", [BARS, STEPS, CARDS], ids=["numbers", "steps", "points"])
def test_every_offered_form_draws_and_keeps_every_word(b):
    forms = V.forms(V.matter(b), 9)
    assert len(forms) >= 6
    want = {w for w in words(b)}
    for f, _auto in forms:
        n = V.swap(b, f)
        assert V.form(n) == f
        assert not schema.validate({"kind": "deck", "slides": [{"layout": "stack", "title": "x", "blocks": [n]}]}), f
        got = " ".join(words(n)).replace(",", "")
        assert all(w.replace(",", "") in got for w in want), (f, want, got)


def test_a_form_that_loses_something_is_refused():
    with pytest.raises(ValueError):
        V.swap(STEPS, "donut")


def test_parts_that_are_not_said_to_be_a_whole_are_offered_as_a_ring_never_chosen():
    assert dict(V.forms(V.matter(BARS)))["donut"] is False
    assert dict(V.forms(V.matter({**BARS, "unit": "%", "values": [40, 30, 20, 10]})))["donut"] is True


def test_close_values_stand_as_dots_on_a_short_axis():
    m = V.matter({**BARS, "unit": "%", "values": [96.1, 97.4, 98.0, 99.3]})
    got = V.forms(m)
    assert got[0] == ("lollipop", True) and dict(got)["hbar"] is False
    pg = P.once([{**BARS, "unit": "%", "values": [96.1, 97.4, 98.0, 99.3]}], {})
    assert pg[0]["chart"] == "lollipop"


def test_the_same_form_does_not_come_back_page_after_page():
    pages = [[(copy.deepcopy(CARDS), 2.2)] for _ in range(6)]
    assert V.vary(pages)
    forms = [V.form(p[0][0]) for p in pages]
    assert all(a != b for a, b in zip(forms, forms[1:])) and len(set(forms)) >= 3


# ---- the writer

def test_an_unproved_figure_takes_its_item_out_and_nothing_else():
    lines = {"L1": "实际 40 人天"}
    pr = deck_like.Proof([{"id": "H1", "text": "实际 40 人天", "when": "", "src": ["L1"]}], lines, "zh")
    pg = {"title": "用了 40 人天", "blocks": [{"type": "cards", "src": ["H1"], "items": [{"title": "实际", "text": "40 人天"}, {"title": "猜的", "text": "77 人天，99 人"}, {"title": "说明", "text": "口径一致"}]}]}
    P.prove(pg, pr, "p", True)
    assert [x["title"] for x in pg["blocks"][0]["items"]] == ["实际", "说明"]


def test_two_figures_are_tiles_a_total_leaves_its_parts_and_nothing_is_said_twice():
    two = P.once([{"type": "chart", "chart": "column", "title": "t", "unit": "周", "categories": ["A", "B"], "values": [14, 10], "facts": ["H1"]}], {})
    assert two[0]["type"] == "kpis" and two[0]["facts"] == ["H1"]
    tot = P.once([{"type": "chart", "chart": "hbar", "title": "报价", "unit": "万元", "categories": ["合计", "制冷", "配电", "消防"], "values": [92, 52, 22, 18]}], {})[0]
    assert tot["categories"] == ["制冷", "配电", "消防"] and "92" in tot["title"]
    out = P.once([{"type": "kpis", "items": [{"label": "回款", "value": "384", "unit": "万"}]}, {"type": "cards", "items": [{"title": "回款", "value": "384", "text": "还没到账", "points": ["还没到账"]}, {"title": "人手", "text": "差一人"}]}], {})
    assert [b["type"] for b in out] == ["cards"] and "points" not in out[0]["items"][0]


def test_pages_with_little_to_say_share_one():
    had = {f"H{i}": {"id": f"H{i}", "type": "info", "text": "短"} for i in range(1, 13)}
    todo = [{"title": f"第{i}件", "facts": [f"H{2 * i - 1}", f"H{2 * i}"], "shows": ["points"]} for i in range(1, 7)]
    got = P.gather(todo, had)
    assert len(got) == 3 and sorted(h for p in got for h in p["facts"]) == sorted(had)
    assert P.gather(todo[:3], had) == todo[:3]


def test_half_a_page_is_noticed():
    assert P.thin([{"type": "kpis", "items": [{"label": "a", "value": "6"}]}])
    assert P.thin([STEPS])
    assert not P.thin([{"type": "table", "columns": [{"key": "a", "label": "事项"}, {"key": "b", "label": "说明"}], "rows": [{"a": "第一件要做的事情", "b": "这里写清楚谁在什么时候完成以及怎么验收"}] * 8}, CARDS])


# ---- figures worked out by code

@pytest.mark.parametrize("expr,known,want", [("24*38600", {"24", "38600"}, 926400), ("(1+13/100)*200", {"13", "200"}, 226), ("24*999", {"24"}, None), ("__import__('os')", {"1"}, None), ("5**9", {"5", "9"}, None), ("4/0", {"4", "0"}, None)])
def test_only_plain_sums_of_known_figures(expr, known, want):
    got = deck_like.worked(expr, known)
    assert got == want if want is None else round(got, 6) == want


def test_a_sum_names_how_it_was_made_and_a_made_up_figure_is_dropped():
    facts = [{"id": "H1", "type": "info", "text": "24 台，单价 38,600 元，预算 100 万元，2027 年 3 月 1 日到场，质保 3 年", "when": "", "src": ["L1"]}]
    ask = lambda s, p, n: {"items": [{"text": "设备总价 {x} 元", "expr": "24*38600", "decimals": 0, "src": ["H1"]}, {"text": "折后 {x} 元", "expr": "24*30000", "src": ["H1"]}, {"text": "比 77 便宜 {x}", "expr": "24*3", "src": ["H1"]}]}       # noqa: E731
    got = deck_like.derive(facts, "比价", ask)
    assert [g["type"] for g in got] == ["sum"] and "926,400" in got[0]["text"] and "24*38600" in got[0]["text"]
    assert deck_like.Proof(facts + got, {"L1": facts[0]["text"]}, "zh").ok("总价 926,400 元", ["H2"], "x")


def test_a_small_table_of_figures_is_data_a_small_table_of_words_is_not(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("站,一月,二月\n" + "\n".join(f"站{i},{i}.5,{i + 1}" for i in range(8)), "utf-8")
    b.write_text("事项,负责人,说明\n" + "\n".join(f"事{i},张三,待定" for i in range(8)), "utf-8")
    assert crunch.data(a) and not crunch.data(b)


def test_schedule_and_roles_do_not_invent_gantt_or_raci():
    assert "gantt" not in V.told(["schedule"])
    assert "marks" not in V.told(["roles"]) and "marks" not in V.told(["detail"])


def test_proof_keeps_compact_figures_dates_and_simple_diffs():
    facts = [{"id": "H1", "text": "Passenger volume 184,000 versus 160,000 on 14 October 2026",
              "when": "", "src": [], "type": "info"}]
    pr = deck_like.Proof(facts, {}, "en")
    assert pr.ok("184k", ["H1"], "t")
    assert pr.ok("24,000", ["H1"], "t")
    assert pr.ok("14 October 2026", ["H1"], "t")
