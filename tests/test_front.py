"""The one-box front page: four form thumbs, one line many pages, a screenshot made editable."""
import json
from pathlib import Path

import pytest

from deck_engine.studio import formbank as FB, provider
from deck_engine.studio.work import front
from tests.test_formbank import placed
from tests.test_redraw import GOOD, NOTES, SETS, SHEET


def test_formbank_four_thumbnails(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    got = {"trend": 6, "compare": 6, "figures": 5, "points": 4, "detail": 8}
    seen = []

    def write(f, facts, ask, **k):
        seen.append(f["id"])
        return {"layout": "canvas", "title": f["zh"], "boxes": []}, []

    r = front.fill_forms(got, "month | 8\nnext | 9", lambda *a, **k: {}, write=write, seed=3)
    assert r["how"] == "formbank" and len(r["picks"]) == 4
    assert len({p["id"] for p in r["picks"]}) == 4 == len(set(seen))
    packed = front.packed(r, "试验", "zh", 3)
    assert packed["spec"] and len(packed["spec"]["slides"]) == 4
    assert len(packed["report"]["picks"]) == 4


def test_formbank_falls_back_when_nothing_fits():
    r = front.fill_forms({"points": 1}, "x", lambda *a, **k: {})
    assert r["picks"] == [] and r["how"] == "formbank"


def test_one_line_many_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(front, "taste_path", lambda: tmp_path / "taste.json")
    r = front.from_notes(NOTES, SETS, lambda p: json.dumps(GOOD, ensure_ascii=False), n=4, seed=1)
    assert r["how"] == "bloom" and 1 <= len(r["picks"]) <= 4
    assert len({p["id"] for p in r["picks"]}) == len(r["picks"])
    assert r["asks"] and all("ask" in a for a in r["asks"])
    packed = front.packed(r, "试验", "zh", 1)
    assert packed["report"]["asks"] and packed["spec"]["slides"]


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
