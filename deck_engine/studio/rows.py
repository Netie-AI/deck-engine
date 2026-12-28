"""One table-row shape for decks and documents.

The model may return a list of lists, a list of {c, src, like} objects, or a nested
c that holds rows. Callers always receive [{"c": [...], ...}].
"""
from __future__ import annotations

from typing import Any

META = ("like", "src", "keep", "type")


def rows_of(raw: Any, cols: list | None = None) -> list[dict]:
    """Normalise every accepted row shape. Unknown values become []. Keyed rows map by
    the column list, then by a, b, c... not by the order the keys arrived."""
    if raw is None or raw is False:
        return []
    if isinstance(raw, dict):
        if isinstance(raw.get("rows"), list):
            return rows_of(raw["rows"], cols)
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
        cells = _keyed_cells(raw, cols)
        if cells is not None:
            return [{**meta, "c": cells}]
        if meta:
            return [raw]
        return []
    if isinstance(raw, list):
        out: list[dict] = []
        for i, y in enumerate(raw):
            if isinstance(y, list):
                out.append({"c": list(y), "like": i})
            elif isinstance(y, dict):
                out.extend(rows_of(y, cols))
            elif y is not None and str(y).strip():
                out.append({"c": [str(y)], "like": i})
        return out
    return []


def _keyed_cells(raw: dict, cols: list | None) -> list | None:
    keys = [k for k in raw if k not in META and k not in ("rows", "c")]
    if not keys:
        return None
    letters = [k for k in keys if isinstance(k, str) and len(k) == 1 and k.isalpha()]
    names = [str(c) for c in (cols or [])]
    n = len(names) if names else (max((ord(k.lower()) - 97 for k in letters), default=-1) + 1)
    if n <= 0:
        return [raw[k] for k in keys]
    cells = []
    for i in range(n):
        letter = chr(97 + i)
        name = names[i] if i < len(names) else None
        if name is not None and name in raw:
            cells.append(raw[name])
        elif letter in raw:
            cells.append(raw[letter])
        elif letter.upper() in raw:
            cells.append(raw[letter.upper()])
        else:
            cells.append("")
    return cells
