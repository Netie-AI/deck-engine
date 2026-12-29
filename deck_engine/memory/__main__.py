"""Demo and map for the local memory.

    python -m deck_engine.memory demo [--store DIR]
    python -m deck_engine.memory map [--store DIR]
    python -m deck_engine.memory retrieve QUERY [--store DIR] [--project ID]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import open as open_memory


def demo(root: Path) -> int:
    m = open_memory(root)
    m.write("Alex Example wants titles that state the result", typ="preference", scope="user",
            importance=0.9, provenance={"by": "said", "where": "demo"})
    m.write("Northwind pump review closes on 15 Jan", typ="fact", scope="project", scope_id="demo-pump",
            subject="northwind pump review closes", importance=0.8, provenance={"by": "said", "where": "demo"})
    m.write("the first page lists actions, owners and dates", typ="preference", scope="user",
            importance=0.85, provenance={"by": "said", "where": "demo"})
    # a later line about the same subject versions the old one
    m.write("Northwind pump review closes on 20 Jan", typ="fact", scope="project", scope_id="demo-pump",
            subject="northwind pump review closes", importance=0.85, provenance={"by": "said", "where": "demo"})
    kept = m.extract("Remember that every workbook starts with one sheet of actions.", project="demo-pump")
    bad = m.extract("hello", ask=lambda *_a, **_k: "NOT JSON at all", project="demo-pump")
    hits = m.retrieve("when does the pump review close", scopes=[("user", ""), ("project", "demo-pump")], budget=200)
    prompt = m.prompt("pump review actions", project="demo-pump", agent="deck", budget=200)
    m.accept(agent="sheet", project="demo-pump", edited=True, note="actions sheet kept; tracking sheet added")
    cons = m.consolidate()
    mp = m.map_markdown()
    print("kept from extract:", json.dumps([{k: x.get(k) for k in ("id", "text", "op")} for x in kept], ensure_ascii=False))
    print("bad JSON fallback:", "rules" if bad == [] or isinstance(bad, list) else bad)
    print("retrieve:")
    for h in hits:
        print(f"  {h['score']:.3f} [{h['scope']}/{h['type']}] {h['text']}")
    print("prompt:\n" + (prompt or "(empty)"))
    print("consolidate:", cons)
    print("map written to", m.store.dir / "MAP.md")
    print(mp)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="deck_engine.memory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo")
    d.add_argument("--store", default="")
    mp = sub.add_parser("map")
    mp.add_argument("--store", default="")
    r = sub.add_parser("retrieve")
    r.add_argument("query")
    r.add_argument("--store", default="")
    r.add_argument("--project", default="")
    r.add_argument("--budget", type=int, default=400)
    a = ap.parse_args(argv)
    if a.cmd == "demo":
        root = Path(a.store) if a.store else Path(tempfile.mkdtemp(prefix="deck-memory-"))
        print("store", root)
        return demo(root)
    root = Path(a.store) if a.store else None
    m = open_memory(root)
    if a.cmd == "map":
        sys.stdout.write(m.map_markdown())
        return 0
    for h in m.retrieve(a.query, scopes=[("user", "")] + ([("project", a.project)] if a.project else []), budget=a.budget):
        print(f"{h['score']:.3f}\t{h['scope']}/{h['type']}\t{h['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
