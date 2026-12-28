"""One table-row shape for decks and documents.

The model may return a list of lists, a list of {c, src, like} objects, or a nested
c that holds rows. Callers always receive [{"c": [...], ...}].
"""
from __future__ import annotations

from typing import Any


def rows_of(raw: Any) -> list[dict]:
    """Normalise every accepted row shape. Unknown values become []."""
    if raw is None or raw is False:
        return []
    if isinstance(raw, dict):
        if isinstance(raw.get("rows"), list):
            return rows_of(raw["rows"])
        c = raw.get("c")
        if isinstance(c, list) and c and all(isinstance(r, list) for r in c):
            like = raw.get("like")
            src = raw.get("src")
            out = []
            for i, row in enumerate(c):
                item = {k: v for k, v in raw.items() if k != "c"}
                item["c"] = list(row)
                item["like"] = like if isinstance(like, int) else i
                if src is not None:
                    item["src"] = src
                out.append(item)
            return out
        if "c" in raw or raw.get("keep") or raw.get("like") is not None:
            return [raw]
        return []
    if isinstance(raw, list):
        out: list[dict] = []
        for i, y in enumerate(raw):
            if isinstance(y, list):
                out.append({"c": list(y), "like": i})
            elif isinstance(y, dict):
                out.extend(rows_of(y))
            elif y is not None and str(y).strip():
                out.append({"c": [str(y)], "like": i})
        return out
    return []
