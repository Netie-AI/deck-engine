"""Quality bar for the three engines: registry, compose, figure tracing, SQL result ids.

No browser. CI runs this next to tests/test_fast.py. PNG overflow goldens stay in test_render.py.
"""
from __future__ import annotations

import copy

from deck_engine.compose import compose
from deck_engine.critic import PLACEHOLDER, review as critic_review
from deck_engine.html import build as html_build
from deck_engine.schema import validate
from deck_engine.studio import templates, trace
from deck_engine.style import list_packs, load_pack

# Huawei / Chinese consulting, McKinsey-clean, minimal tech. Driven by pack JSON, not hard-coded slides.
STYLES = ("huawei-red", "consult", "cinematic-blue")
MONTHS = ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
AMOUNTS = [15, 18, 21, 24, 27, 30]
RID = "sql:orders-monthly"


def _evidence(pack: str) -> dict:
    rows = [{"month": m, "amount": a} for m, a in zip(MONTHS, AMOUNTS, strict=True)]
    return {
        "kind": "deck",
        "title": "Orders doubled from 15 to 30 in six months",
        "subtitle": "Example data, not real",
        "audience": "Ops review",
        "org": "Example Co",
        "date": "2026-12-02",
        "lang": "en",
        "pack": pack,
        "seed": 3,
        "source": f"{RID} (fictional)",
        "sections": [
            {
                "id": "p1",
                "result_id": RID,
                "title": "Orders rose from 15 to 30",
                "body": "January was 15. June was 30.",
                "charts": [{
                    "label": "Amount by month",
                    "type": "line",
                    "x": "month",
                    "series": ["amount"],
                    "rows": rows,
                }],
            },
            {
                "id": "p2",
                "result_id": RID,
                "title": "June closed at 30",
                "body": "The last month is 30, double the opening 15.",
                "rows": rows,
            },
        ],
        "asks": ["Approve the extra pick line - Ops - 12 Dec"],
    }


def _sets() -> dict[str, list[dict]]:
    return {"orders": [{"month": m, "amount": a} for m, a in zip(MONTHS, AMOUNTS, strict=True)]}


def _ghost_review(spec: dict) -> dict:
    """The /check path without Chrome: html.build then critic.review (api.py -> engine.render -> critic)."""
    _html, info = html_build(spec)
    info.pop("_style", None)
    measured = []
    for rec in info["slides"]:
        measured.append({
            "i": rec["i"],
            "issues": [],
            "metrics": {
                "min_font": 16,
                "min_prose": 16,
                "title_lines": 1,
                "coverage": 0.8,
                "empty_square_px": 0,
            },
        })
    return critic_review(info, measured, [], spec)


def _ungrounded(rep: dict) -> list[dict]:
    return [x for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("rule") == "ungrounded"]


def test_registry_lists_the_three_deck_styles_and_department_templates():
    names = {p["name"] for p in list_packs("deck")}
    assert set(STYLES) <= names
    for name in STYLES:
        pack = load_pack(name)
        assert pack["kind"] == "deck" and pack["name"] == name
        assert pack["colors"]["accent"].startswith("#")
    ids = templates.ids()
    assert ids and "finance-month-end" in ids
    assert all(templates.catalog()), "every template has a gallery row"


def test_compose_stamps_sql_result_ids_and_rejects_an_invented_figure():
    spec, notes = compose(_evidence("consult"))
    assert spec["meta"].get("require_result_id") is True
    assert notes == [] or isinstance(notes, list)
    assert validate(spec) == []
    missing = trace.missing_result_ids(spec)
    assert missing == [], missing
    untraced = trace.check(spec, _sets())
    assert untraced == [], untraced
    bad = copy.deepcopy(spec)
    for s in bad["slides"]:
        if s.get("layout") not in ("cover", "agenda", "closing"):
            s["title"] = "Orders reached 99 in June"
            break
    found = [u for u in trace.check(bad, _sets()) if "99" in str(u.get("figure"))]
    assert found, "an invented 99 must fail the figure guard"


def test_golden_deck_per_style_builds_html_without_placeholders():
    """Per-style stand-in for a PNG golden: compose, validate, HTML, no empty slots, figures tagged."""
    sets = _sets()
    for pack in STYLES:
        spec, _ = compose(_evidence(pack))
        assert spec["style"]["pack"] == pack
        assert validate(spec) == [], pack
        html, info = html_build(spec)
        assert "1920" in html and "1080" in html, pack
        text = " ".join(str(s.get("title") or "") for s in spec["slides"])
        assert PLACEHOLDER.search(text) is None, pack
        assert PLACEHOLDER.search(html) is None, pack
        assert "{{" not in html and "TODO" not in html, pack
        assert trace.missing_result_ids(spec) == [], pack
        assert trace.check(spec, sets) == [], pack
        assert len(info["slides"]) == len(spec["slides"])
        data_slides = [s for s in spec["slides"] if any(
            isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table")
            for b in s.get("blocks") or []
        )]
        assert data_slides and all(s.get("result_id") == RID for s in data_slides), pack


def test_check_fails_ungrounded_when_a_data_block_drops_result_id():
    """POST /check path: tagged spec is clean; stripping one block id is a fail."""
    spec, _ = compose(_evidence("consult"))
    good = _ghost_review(spec)
    assert _ungrounded(good) == []

    bad = copy.deepcopy(spec)
    stripped = False
    for s in bad["slides"]:
        for b in s.get("blocks") or []:
            if isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table") and b.get("result_id"):
                b.pop("result_id", None)
                stripped = True
                break
        if stripped:
            break
    assert stripped, "compose must stamp result_id on a data block"
    rep = _ghost_review(bad)
    hits = _ungrounded(rep)
    assert hits, "dropping result_id must fail ungrounded on critic.review / POST /check"
    assert rep["fails"] > 0 and rep["ok"] is False
    assert all(x.get("severity") == "fail" for x in hits)
