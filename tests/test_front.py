"""The one-box front page: four form thumbs, one line many pages, a screenshot made editable."""
import json

import pytest

from deck_engine.studio import formbank as FB, provider, redraw
from deck_engine.studio.work import brief as B, front
from tests.test_formbank import placed
from tests.test_redraw import GOOD, NOTES, SETS, SHEET

PAGE = {
    "layout": "split", "title": "试验页", "blocks": [{"type": "text", "text": "ok"}],
    "text": {"t0": "试验页"}, "tables": {}, "charts": {},
}


def must_have(payload):
    """Same contract as kb_fill.ask: need is a key the JSON must contain."""
    def ask(system, prompt, need):
        if not isinstance(payload, dict):
            raise RuntimeError("not a JSON object")
        if need is not None and need not in payload:
            raise RuntimeError(f"no '{need}' in the answer")
        return payload
    return ask


def test_text_asks_for_claim_not_content():
    seen = []
    inner = must_have(GOOD)

    def ask(system, prompt, need):
        seen.append(need)
        return inner(system, prompt, need)

    raw = front._text(ask)(redraw.NOTES + NOTES)
    assert seen == ["claim"]
    assert json.loads(raw)["claim"] == GOOD["claim"]


def test_flex_asks_for_layout_not_page():
    seen = []
    inner = must_have(PAGE)

    def ask(system, prompt, need):
        seen.append(need)
        return inner(system, prompt, need)

    got = front._flex(ask)("You fill in one finished page.", "Form:\n{\"layout\": \"split\"}")
    assert seen == ["layout"] and got["layout"] == "split"


def test_flex_asks_for_text_on_placed_pages():
    seen = []
    inner = must_have(PAGE)

    def ask(system, prompt, need):
        seen.append(need)
        return inner(system, prompt, need)

    got = front._flex(ask)(FB.PLACED, "Boxes:\nt0 [0 0 40 10] 8 字字")
    assert seen == ["text"] and "text" in got


def test_formbank_four_thumbnails(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    got = {"trend": 6, "compare": 6, "figures": 5, "points": 4, "detail": 8}
    seen = []

    def write(f, facts, ask, **k):
        seen.append(f["id"])
        ask("sys", "Form:\n{\"layout\": \"split\"}", "layout")
        return {"layout": "canvas", "title": f["zh"], "boxes": []}, []

    r = front.fill_forms(got, "month | 8\nnext | 9", must_have(PAGE), write=write, seed=3)
    assert r["how"] == "formbank" and len(r["picks"]) == 4
    assert len({p["id"] for p in r["picks"]}) == 4 == len(set(seen))
    packed = front.packed(r, "试验", "zh", 3)
    assert packed["spec"] and len(packed["spec"]["slides"]) == 4
    assert len(packed["report"]["picks"]) == 4


def test_formbank_falls_back_when_nothing_fits():
    r = front.fill_forms({"points": 1}, "x", must_have(PAGE))
    assert r["picks"] == [] and r["how"] == "formbank"


def test_one_line_many_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    r = front.from_notes(NOTES, SETS, must_have(GOOD), n=4, seed=1)
    assert r["how"] == "bloom" and 1 <= len(r["picks"]) <= 4
    assert len({p["id"] for p in r["picks"]}) == len(r["picks"])
    assert r["asks"] and all("ask" in a for a in r["asks"])
    packed = front.packed(r, "试验", "zh", 1)
    assert packed["report"]["asks"] and packed["spec"]["slides"]


WORDS = {
    "claim": "青禾社区图书馆让每户都有一张借书卡",
    "human": "每户一张卡，午后都能来",
    "verse": "一馆连全村",
    "kicker": "社区介绍",
    "name": "青禾社区图书馆",
    "who": "青禾社区",
    "drivers": [
        {"title": "借书卡", "text": "每户都能办"},
        {"title": "开放", "text": "每天午后对孩子开门"},
        {"title": "故事会", "text": "周末有人讲故事"},
    ],
}


def test_qualitative_one_line_many_pages_survives_planner_rewrite(tmp_path, monkeypatch):
    """A one-sentence 一句话多种页面 request with no numbers still yields four looks, even if the planner rewrites it."""
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    raw = "一句话多种页面：做一个介绍虚构的青禾社区图书馆，让每户都有一张借书卡，午后对孩子开放。"
    rewritten = "做一张海报介绍青禾社区图书馆，欢迎每户办卡。"

    def planner(system, prompt, need):
        if need == "make":
            return {"make": "poster", "title": "青禾图书馆", "about": "社区", "request": rewritten,
                    "kind": "", "way": "new", "sample": "", "project": "", "why": "", "lang": "zh", "questions": []}
        return must_have(WORDS)(system, prompt, need)

    b = B.understand(raw, [], [], tmp_path, ask=planner)
    assert b["make"] == "deck" and b.get("looks") and b["make"] != "poster"
    assert B.LOOKS.search(b["request"] or "") or B.LOOKS.search(raw)
    r = front.try_deck(tmp_path, {"files": []}, [], rewritten, must_have(WORDS),
                       {"title": "介绍", "lang": "zh", "said": raw, "looks": True, "request": rewritten}, 2)
    assert r and r["report"]["how"] == "bloom"
    assert len(r["spec"]["slides"]) == 4 == len(r["report"]["picks"])
    assert len({p["id"] for p in r["report"]["picks"]}) == 4


def test_written_papers_become_a_deck_and_not_one_page_four_ways(tmp_path):
    """29 Dec 2026: "make me a ppt" with a weekly report came back as four versions of one page."""
    def ask(*_a):
        raise AssertionError("no model is asked for four looks here")
    facts = [{"id": "H1", "text": NOTES}]
    for files, brief in (([{"name": "周报.md"}], {}), ([{"name": "plan.pdf"}, {"name": "a.csv"}], {}), ([{"name": "a.csv"}], {"pages": 6})):
        assert front.try_deck(tmp_path, {"files": files}, facts, "帮我弄个ppt", ask, {"lang": "zh", **brief}, 1) is None
    assert not front.story({"files": [{"name": "你写的话.txt"}, {"name": "a.csv"}, {"name": "s.pptx", "role": "sample"}]}, {})


def test_notes_without_claim_still_make_four_looks(tmp_path, monkeypatch):
    """A model that returns only source still yields four looks: claim is taken from the request sentence."""
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    raw = "一句话多种页面：做一个介绍虚构的青禾社区图书馆，让每户都有一张借书卡。"
    notes = raw + "\n笔记：一句话多种页面探索，无数据"

    def ask(system, prompt, need):
        if need is not None and need not in {"source"}:
            raise RuntimeError(f"the model gave no usable JSON: no '{need}' in the answer")
        return {"source": "笔记：一句话多种页面探索，无数据"}

    r = front.from_notes(notes, None, ask, n=4, seed=2)
    assert r["how"] == "bloom" and len(r["picks"]) == 4
    assert len({p["id"] for p in r["picks"]}) == 4
    assert "图书馆" in (r["content"].get("claim") or "")


def test_a_normal_deck_request_with_papers_does_not_take_bloom(tmp_path, monkeypatch):
    """A clumsy 'make a ppt' line plus a report is pagewise, not four bloom thumbs."""
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    facts = [{"text": "12 月共提了 48 单变更，其中 6 单没有回退方案。提交变更要写清楚影响范围。"}]
    r = front.try_deck(tmp_path, {"files": []}, facts, "帮我弄个ppt", must_have(GOOD),
                       {"title": "汇报", "lang": "zh", "said": "帮我弄个ppt"}, 1)
    assert r is None


def test_one_line_many_pages_request_is_a_deck_and_returns_picks(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    b = B.rules("一句话多种页面：做一个介绍", [], [], tmp_path)
    assert b["make"] == "deck" and b["sure"]
    r = front.try_deck(tmp_path, {"files": []}, [{"text": NOTES, "rows": SETS["m"]}],
                       "一句话多种页面：" + NOTES, must_have(GOOD), {"title": "介绍", "lang": "zh"}, 1)
    assert r and r["report"]["how"] == "bloom"
    assert 1 <= len(r["report"]["picks"]) <= 4


def test_sets_from_csv_and_structured_facts_reach_the_house_bank(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "t1.csv").write_text(
        "month,site,cost\n6月,North,117.7\n6月,South,90.1\n7月,North,116.5\n7月,South,88.0\n"
        "8月,North,113.8\n8月,South,86.2\n9月,North,111.1\n9月,South,84.0\n",
        encoding="utf-8",
    )
    p = {"files": [{"id": "t1", "name": "sites.csv", "kind": "table"}]}
    facts = [{"id": "H1", "text": "North and south costs fell every month from June to September.",
              "rows": [{"month": "6月", "n": 117.7}, {"month": "7月", "n": 116.5},
                       {"month": "8月", "n": 113.8}, {"month": "9月", "n": 111.1}]}]
    sets = front.sets_from(facts, facts[0]["text"], tmp_path, p)
    assert sets and any(len(v) >= 4 for v in sets.values())
    assert " | " not in facts[0]["text"]
    got = front.got_from(sets, facts[0]["text"])
    assert FB.pick(front.bank(), got, 4, 3)
    seen = []

    def write(f, facts_s, ask, **k):
        seen.append(f["id"])
        return {"layout": "canvas", "title": f["zh"], "boxes": [{"text": "x"}]}, []

    monkeypatch.setattr(FB, "write", write)
    r = front.try_deck(tmp_path, p, facts, "做一份月报", must_have(PAGE), {"title": "月报", "lang": "zh"}, 3)
    assert r and r["report"]["how"] == "formbank" and len(r["spec"]["slides"]) == 4
    assert len(set(seen)) == 4


def test_screenshot_becomes_editable_and_lists_figures(tmp_path, monkeypatch):
    monkeypatch.setattr(provider, "destination", lambda: "ascend")
    page = {"title": "五个分馆", "footer": "内部资料", "bands": SHEET["blocks"][0]["bands"]}
    r = front.from_shot(tmp_path / "p.png", lambda p, *a: json.dumps(page, ensure_ascii=False))
    assert r["how"] == "sheet" and r["read"] and "总馆" in r["read"][0]
    assert r["picks"][0]["kind"] == "sheet" and r["picks"][0]["spec"]["meta"]["label"] == "内部资料"


def test_screenshot_refuses_a_non_ascend_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(provider, "destination", lambda: "deepseek")
    with pytest.raises(ValueError, match="昇腾"):
        front.from_shot(tmp_path / "p.png", lambda p, *a: "{}")


def test_keep_remembers_locally(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    monkeypatch.setattr(FB, "home", lambda: tmp_path / "forms.json")
    monkeypatch.setattr(FB, "gate", lambda forms, bank, **k: bank.extend(forms) or __import__("collections").Counter())
    spec = {"meta": {"title": "t"}, "style": {"pack": "hw-report"}, "slides": [placed()]}
    front.keep({"id": "form-a", "kind": "form", "spec": spec}, 0)
    t = json.loads((tmp_path / "taste.json").read_text("utf-8"))
    assert t["forms"]["form-a"][0] > 0
    assert "某客户" in (tmp_path / "forms.json").read_text("utf-8")
    front.keep({"id": "form-a", "kind": "form"}, 1)
    t2 = json.loads((tmp_path / "taste.json").read_text("utf-8"))
    assert t2["forms"]["form-a"][1] > t["forms"]["form-a"][1]


def test_house_bank_is_on_the_front_page():
    assert len(FB.load(FB.HOUSE)) >= 500
    assert front.bank()
