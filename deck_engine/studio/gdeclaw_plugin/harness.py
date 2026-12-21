"""Same pass bar as the studio repair loop. No engine import, no network.

A deck passes only when every gate holds: governance fails is 0, untraced
figures is 0, leaks is 0, score is at least 80, the supplied text has no
leftover '{{', and minutes is omitted or under 10.
"""
from __future__ import annotations

SCORE_MIN = 80
MINUTES_MAX = 10

_KEYS = ("pass", "fails", "untraced", "leaks", "score", "placeholders", "minutes", "reasons")


def _inner(report: dict) -> dict:
    inner = report.get("report")
    return inner if isinstance(inner, dict) else {}


def _field(report: dict, key: str):
    """Top-level value when it is present, otherwise the nested studio report."""
    if key in report and report[key] is not None:
        return report[key]
    return _inner(report).get(key)


def _whole(report: dict, key: str) -> int:
    raw = _field(report, key)
    if isinstance(raw, bool) or raw is None:
        return 0
    return int(raw)


def _points(report: dict) -> float:
    raw = _field(report, "score")
    if isinstance(raw, bool) or raw is None:
        return 0.0
    return float(raw)


def _listed(report: dict, key: str, *, nested: bool) -> int:
    raw = report.get(key)
    if not raw and nested:
        raw = _inner(report).get(key)
    if isinstance(raw, (list, tuple)):
        return len(raw)
    return 0


def grade(report: dict | None, *, minutes: float | None = None, text: str = "") -> dict:
    """Judge one studio report. None is a fail (`no studio report`)."""
    placeholders = text.count("{{") if isinstance(text, str) else 0
    reasons: list[str] = []
    if report is None:
        fails = untraced = leaks = 0
        score = 0.0
        reasons.append("no studio report")
    else:
        fails = _whole(report, "fails")
        untraced = _listed(report, "untraced", nested=True)
        leaks = _listed(report, "leaks", nested=False)
        score = _points(report)
        if fails != 0:
            reasons.append("governance fails")
        if untraced != 0:
            reasons.append("untraced figures")
        if leaks != 0:
            reasons.append("leaks")
        if score < SCORE_MIN:
            reasons.append("score below 80")
    if placeholders != 0:
        reasons.append("placeholders left")
    if minutes is not None and not minutes < MINUTES_MAX:
        reasons.append("minutes not under 10")
    out = {
        "pass": not reasons,
        "fails": fails,
        "untraced": untraced,
        "leaks": leaks,
        "score": score,
        "placeholders": placeholders,
        "minutes": minutes,
        "reasons": reasons,
    }
    return {k: out[k] for k in _KEYS}


def skills_only_request() -> dict:
    """A fixed measurable ask. No uploaded originals and no customer files."""
    return {
        "mode": "skills-only",
        "brief": (
            "Lay out a 3-slide deck from the numbers in this message, "
            "using only the fictional figures below."
        ),
        "numbers": [
            {"name": "fictional closed items", "value": 128},
            {"name": "fictional on-time share", "value": 86},
        ],
        "gates": {
            "fails": 0,
            "untraced": 0,
            "leaks": 0,
            "score_min": SCORE_MIN,
            "placeholders": 0,
            "minutes_max": MINUTES_MAX,
        },
    }
