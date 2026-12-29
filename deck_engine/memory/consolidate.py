"""Merge near-duplicates, expire stale session lines, write the memory map."""
from __future__ import annotations

from .map import write_map
from .retrieve import tokens
from .store import Store
from .types import flat, now

SESSION_DAYS = 14
JACCARD = 0.85


def _jaccard(a: str, b: str) -> float:
    x, y = set(tokens(a)), set(tokens(b))
    if not x or not y:
        return 1.0 if flat(a) == flat(b) else 0.0
    return len(x & y) / len(x | y)


def consolidate(store: Store) -> dict:
    t = now()
    merged = expired = 0
    live = store.live()
    # expire old session memories
    for r in live:
        if r["scope"] == "session" and t - float(r["updated"]) > SESSION_DAYS * 86400:
            store.forget(r["id"])
            expired += 1
    live = store.live()
    gone = set()
    for i, a in enumerate(live):
        if a["id"] in gone:
            continue
        for b in live[i + 1:]:
            if b["id"] in gone:
                continue
            if a["scope"] != b["scope"] or a["scope_id"] != b["scope_id"]:
                continue
            if a.get("folded") or b.get("folded"):
                continue
            if _jaccard(a["text"], b["text"]) < JACCARD:
                continue
            # keep the newer, forget the older
            older, newer = (a, b) if a["updated"] <= b["updated"] else (b, a)
            store.forget(older["id"])
            gone.add(older["id"])
            merged += 1
            if older["id"] == a["id"]:
                break
    path = write_map(store)
    return {"merged": merged, "expired": expired, "map": str(path), "live": len(store.live())}
