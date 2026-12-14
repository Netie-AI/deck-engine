"""Vision reviewer: skip without a key; mock the HTTP path."""
from __future__ import annotations

import json
import os
from unittest.mock import patch

from deck_engine.review import client, combine, loop, rubric as R


class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_skip_without_key(monkeypatch):
    monkeypatch.delenv("REVIEW_API_KEY", raising=False)
    assert client.configured() is False
    out = client.review_png(b"png", 0, "cover")
    assert out["skipped"] is True
    md = combine.report_md({"ok": True, "score": 70, "fails": 0, "warns": 0, "slides": []},
                           {"skipped": True, "reason": "REVIEW_API_KEY unset"})
    assert "skipped" in md


def test_mock_reviewer_json(monkeypatch):
    monkeypatch.setenv("REVIEW_API_KEY", "test-key")
    monkeypatch.setenv("REVIEW_MODEL", "mock-vision")
    monkeypatch.setenv("REVIEW_BASE_URL", "http://review.test/v1")
    inner = {
        "legibility": 8, "overlap": 6, "emptiness": 5, "hierarchy": 9, "alignment": 8,
        "issues": [{"code": "empty", "msg": "column unused", "bbox": [10, 20, 30, 40]}],
    }
    payload = {"choices": [{"message": {"content": json.dumps(inner)}}]}

    def opener(req, timeout=60):
        assert b"test-key" not in req.data
        assert "Bearer test-key" in req.headers["Authorization"]
        return _Resp(payload)

    row = client.review_png(b"\x89PNG", 2, "A_four_column", opener=opener)
    assert row.get("skipped") is not True
    assert row["mean"] == 7.2
    assert row["issues"][0]["bbox"] == [10, 20, 30, 40]


def test_loop_repairs_weak_slides(monkeypatch):
    monkeypatch.setenv("REVIEW_API_KEY", "k")
    calls = {"n": 0}

    def opener(req, timeout=60):
        calls["n"] += 1
        score = 8 if calls["n"] > 1 else 4
        inner = {a: score for a in R.AXES}
        inner["issues"] = [{"code": "weak", "msg": "fix me", "bbox": [0, 0, 10, 10]}]
        return _Resp({"choices": [{"message": {"content": json.dumps(inner)}}]})

    renders = {"n": 0}

    def render_fn(spec):
        renders["n"] += 1
        return {
            "report": {"ok": True, "score": 70, "fails": 0, "warns": 0,
                       "slides": [{"i": 0, "layout": "cover", "score": 70, "issues": []}]},
            "files": {"slides/01.png": b"png"},
        }

    res, md = loop.run({"style": {"seed": 2}, "slides": [{}]}, render_fn, max_rounds=2, opener=opener)
    assert renders["n"] == 2
    assert "vision mean 8" in md
    assert res["report"]["ok"] is True


def test_loop_skips_without_key(monkeypatch):
    monkeypatch.delenv("REVIEW_API_KEY", raising=False)
    def render_fn(spec):
        return {"report": {"ok": True, "score": 1, "fails": 0, "warns": 0, "slides": []}, "files": {}}
    res, md = loop.run({}, render_fn)
    assert "REVIEW_API_KEY unset" in md
    assert res["report"]["ok"] is True
