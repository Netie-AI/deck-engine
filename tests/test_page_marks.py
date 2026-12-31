"""Leftover ** / == printed as words, and a block with no items, are fails. Not a score."""
from __future__ import annotations

from deck_engine.critic import leftover_mark
from deck_engine.studio import page_flaws
from tests.test_engine_plan import _ghost_review
from tests.test_page_flaws import deck


def _spec(title: str, blocks: list | None = None) -> dict:
    return {
        "kind": "deck",
        "meta": {"title": title, "lang": "zh"},
        "style": {"pack": "hw-report", "density": "standard"},
        "slides": [{
            "layout": "auto",
            "kicker": "1",
            "title": title,
            "source": "示例数据，非真实",
            "blocks": blocks or [{
                "type": "cards",
                "items": [{"title": "一件事", "body": "有内容"}],
            }],
        }],
    }


def test_leftover_stars_on_a_slide_are_a_fail():
    """A model that left ** in the title used to pass: plain() stripped them before the check."""
    assert leftover_mark("加班 **偏高，要借人") == "**"
    assert leftover_mark("加班 **偏高**，要借人") == ""
    assert leftover_mark("达到 ==69.5%==") == ""
    assert leftover_mark("达到 ==69.5") == "=="
    rep = _ghost_review(_spec("加班 **偏高，要借人"))
    assert any(x["rule"] == "mark" and x["severity"] == "fail" for s in rep["slides"] for x in s["issues"])
    clean = _ghost_review(_spec("加班集中在交付一部，占 69.5%"))
    assert not any(x["rule"] == "mark" for s in clean["slides"] for x in s["issues"])


def test_an_empty_cards_block_is_a_fail():
    rep = _ghost_review(_spec("加班集中在交付一部", [{"type": "cards", "title": "原因", "items": []}]))
    assert any(x["rule"] == "empty_block" and x["severity"] == "fail" for s in rep["slides"] for x in s["issues"])
    ok = _ghost_review(_spec("加班集中在交付一部", [{"type": "cards", "items": [{"title": "交付一部", "body": "696 小时"}]}]))
    assert not any(x["rule"] == "empty_block" for s in ok["slides"] for x in s["issues"])


def test_stars_printed_on_a_pptx_page_are_still_a_flaw():
    assert [f["kind"] for f in page_flaws.flaws(deck(lambda b, t: setattr(t.cell(1, 0), "text", "**种树**")))] == ["mark"]
