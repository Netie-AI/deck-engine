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
        meta = {k: raw[k] for k in ("like", "src", "keep") if k in raw}
        if isinstance(c, list) and c and all(isinstance(r, list) for r in c):
            out = []
            for i, row in enumerate(c):
                item = dict(meta)
                item["c"] = list(row)
                item["like"] = meta["like"] if isinstance(meta.get("like"), int) else i
                out.append(item)
            return out
        if isinstance(c, list):
            return [{**raw}]
        keys = [k for k in raw if k not in ("like", "src", "keep")]
        if keys:
            return [{**meta, "c": [raw[k] for k in keys]}]
        if meta:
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
