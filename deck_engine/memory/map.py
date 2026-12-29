"""MEMORY MAP: markdown of what is remembered, by scope and type, with provenance."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .store import Store
from .types import SCOPES, TYPES


def markdown(store: Store) -> str:
    rows = store.live()
    lines = ["# Memory map", "",
             "Local memory on this computer. Folded lines point at formbank, taste, lessons, same-mode or media; they do not copy those stores.",
             ""]
    by = defaultdict(list)
    for r in rows:
        by[(r["scope"], r["scope_id"] or "-", r["type"])].append(r)
    if not rows:
        lines.append("Nothing is remembered yet.")
        return "\n".join(lines) + "\n"
    for scope in SCOPES:
        ids = sorted({sid for (sc, sid, _) in by if sc == scope})
        if not ids:
            continue
        lines.append(f"## Scope: {scope}")
        lines.append("")
        for sid in ids:
            if scope != "user":
                lines.append(f"### {sid}")
                lines.append("")
            for typ in TYPES:
                group = by.get((scope, sid, typ) if scope != "user" else (scope, "-", typ)) or by.get((scope, sid, typ))
                if not group:
                    continue
                lines.append(f"#### {typ}")
                lines.append("")
                for r in sorted(group, key=lambda x: -x["updated"]):
                    prov = r.get("provenance") or {}
                    src = prov.get("where") or prov.get("source") or prov.get("by") or ""
                    until = "open" if not r.get("valid_until") else "ended"
                    fold = f", folded {r['folded']}" if r.get("folded") else ""
                    lines.append(f"- `{r['id']}` v{r['version']} ({until}, importance {r['importance']:.2f}{fold}): {r['text']}")
                    if src:
                        lines.append(f"  - from {src}")
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_map(store: Store) -> Path:
    p = store.dir / "MAP.md"
    p.write_text(markdown(store), "utf-8")
    return p


def as_json(store: Store) -> dict:
    rows = store.live()
    tree: dict = {s: {} for s in SCOPES}
    for r in rows:
        bucket = tree[r["scope"]].setdefault(r["scope_id"] or "_", {})
        bucket.setdefault(r["type"], []).append({
            "id": r["id"], "text": r["text"], "subject": r["subject"], "importance": r["importance"],
            "version": r["version"], "valid_from": r["valid_from"], "valid_until": r["valid_until"],
            "provenance": r["provenance"], "folded": r["folded"], "hits": r["hits"],
        })
    return {"live": len(rows), "scopes": tree, "markdown": markdown(store)}
