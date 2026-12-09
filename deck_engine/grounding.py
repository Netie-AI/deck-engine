"""Grounding checks the engine itself runs (critic.py). Kept out of studio/ so the engine imports no
studio code (law 3); studio/trace.py re-exports these names."""
from __future__ import annotations


DATA_TYPES = frozenset({"chart", "kpis", "table"})


def missing_result_ids(spec: dict) -> list[dict]:
    """Data slides that show figures but name no SQL result id.

    DMS runs the SQL and tags the compact evidence with ``result_id``. The engine never sees
    raw rows from a warehouse; it only checks that every chart, KPI strip and table still
    carries that id after compose or a model turn. A miss is a fail (``ungrounded``).
    """
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        if not isinstance(s, dict):
            continue
        blocks = [b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") in DATA_TYPES]
        if not blocks and not s.get("result_id"):
            continue
        if not str(s.get("result_id") or "").strip():
            if blocks:
                out.append({"slide": i, "path": "result_id", "rule": "ungrounded",
                            "figure": "", "text": "data slide has no SQL result id"})
            continue
        for j, b in enumerate(blocks):
            if not str(b.get("result_id") or "").strip():
                out.append({"slide": i, "path": f"blocks[{j}].result_id", "rule": "ungrounded",
                            "figure": "", "text": f"{b.get('type')} has no SQL result id"})
    return out
