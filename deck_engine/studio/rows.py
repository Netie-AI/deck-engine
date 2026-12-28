"""One table-row shape for decks and documents.

The model may return a list of lists, a list of {c, src, like} objects, or a nested
c that holds rows. Callers always receive [{"c": [...], ...}].
"""
from __future__ import annotations

from typing import Any

META = ("like", "src", "keep", "type")


def rows_of(raw: Any, cols: list | None = None) -> list[dict]:
    """Normalise every accepted row shape. Unknown values become []. Keyed rows reorder
    by the column list or by a, b, c when the keys match those; otherwise arrival order.
    A value is never blanked because a header name was missing. A string c is one cell."""
    if raw is None or raw is False:
        return []
    if isinstance(raw, dict):
        if isinstance(raw.get("rows"), list):
            return rows_of(raw["rows"], cols)
        inner = _unwrap(raw)
        if inner is not None:
            return rows_of(inner, cols)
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
        if isinstance(c, str) and not [k for k in raw if k not in META and k not in ("rows", "c")]:
            return [{**meta, "c": [c]}]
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


def _unwrap(raw: dict):
    """A single wrapper key whose value holds rows or c, e.g. {table: {rows: ...}}."""
    extra = [k for k in raw if k not in META and k not in ("rows", "c")]
    if raw.get("c") is not None or raw.get("rows") is not None or len(extra) != 1:
        return None
    inner = raw[extra[0]]
    if isinstance(inner, list):
        return inner
    if isinstance(inner, dict) and (inner.get("rows") is not None or inner.get("c") is not None
                                    or isinstance(inner.get("table"), dict)):
        return {**{k: raw[k] for k in ("like", "src", "keep") if k in raw}, **inner}
    return None


def _keyed_cells(raw: dict, cols: list | None) -> list | None:
    keys = [k for k in raw if k not in META and k not in ("rows",)]
    if isinstance(raw.get("c"), list):
        keys = [k for k in keys if k != "c"]
    if not keys:
        return None
    names = [str(c) for c in (cols or [])]
    if names and all(n in raw for n in names):
        return [raw[n] for n in names]
    letters = [k for k in keys if isinstance(k, str) and len(k) == 1 and k.isalpha()]
    if letters and len(letters) == len(keys):
        n = max(ord(k.lower()) - 97 for k in letters) + 1
        cells = []
        for i in range(n):
            letter = chr(97 + i)
            if letter in raw:
                cells.append(raw[letter])
            elif letter.upper() in raw:
                cells.append(raw[letter.upper()])
            else:
                return [raw[k] for k in keys]
        return cells
    return [raw[k] for k in keys]
