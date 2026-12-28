"""Pictures become facts; chart values are marked estimated; no vision is a skip."""
from __future__ import annotations

from deck_engine.studio import from_image, provider, see_facts


def test_no_vision_returns_empty(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: None)
    assert see_facts.available() is False
    assert see_facts.read(b"x", "shot.png") == []


def test_chart_values_are_estimated(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: {"name": "ascend"})

    def fake_see_at(tgt, prompt, images, **k):
        return ('{"facts": [{"text": "Q1 12, Q2 18", "kind": "chart", "estimated": true},'
                ' {"text": "A photo of a rack", "kind": "picture", "estimated": false}]}', {"model": "qwen3.8-27b"})

    monkeypatch.setattr(provider, "see_at", fake_see_at)
    monkeypatch.setattr(see_facts, "_uri", lambda b: "data:image/jpeg;base64,xx")
    rows = see_facts.read(b"fake", "chart.png")
    assert rows[0]["estimated"] is True and from_image.ESTIMATED in rows[0]["text"]
    assert rows[1]["kind"] == "picture" and rows[1]["estimated"] is False
