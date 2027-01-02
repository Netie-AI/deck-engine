"""CLI:     python -m deck_engine.studio.learnkit <cmd>

    catalog                 list cards in the private store
    pick --topic T --role R --seed N
    ingest FILE [--mode reference|same]
    export [-o pack.zip|folder]
    import pack.zip|folder
    install [PATH]          find a local KB pack, shared install or release zip
    knowledge               print glossary + criteria prompt
    term WORD [--web]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import catalog, ingest, knowledge, pack, portable
from .catalog import store_root


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.learnkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("catalog")
    p = sub.add_parser("pick")
    p.add_argument("--topic", default="")
    p.add_argument("--role", default="")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--pages", type=int, default=1)
    ing = sub.add_parser("ingest")
    ing.add_argument("file")
    ing.add_argument("--mode", choices=("reference", "same"), default="reference")
    ing.add_argument("--topic", default="")
    ex = sub.add_parser("export")
    ex.add_argument("-o", "--out", required=True)
    im = sub.add_parser("import")
    im.add_argument("src")
    ins = sub.add_parser("install")
    ins.add_argument("src", nargs="?", default="")
    sub.add_parser("knowledge")
    t = sub.add_parser("term")
    t.add_argument("word")
    t.add_argument("--web", action="store_true")
    a = ap.parse_args(argv)
    store = store_root()

    if a.cmd == "catalog":
        cards = catalog.load(store)
        print(json.dumps({"n": len(cards), "usable": sum(1 for c in cards if c.get("usable")),
                          "roles": sorted({c.get("role") for c in cards})}, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "pick":
        wants = [{"topic": a.topic, "role": a.role}] * max(1, a.pages)
        got = catalog.pick_pages(catalog.load(store), wants, a.seed)
        print(json.dumps([c["ref"] if c else None for c in got], ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "ingest":
        blob = Path(a.file).read_bytes()
        print(json.dumps(ingest.ingest(store, Path(a.file).name, blob, mode=a.mode, topic=a.topic),
                         ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "export":
        dest = Path(a.out)
        if dest.suffix.lower() == ".zip" or str(dest).endswith(".zip"):
            portable.export_zip(store, dest)
        else:
            portable.export_dir(store, dest)
        print(dest)
        return 0
    if a.cmd == "import":
        src = Path(a.src)
        if src.is_file():
            print(json.dumps(portable.import_zip(store, src.read_bytes())))
        else:
            print(json.dumps(portable.import_dir(store, src)))
        return 0
    if a.cmd == "install":
        src = Path(a.src) if a.src else None
        print(json.dumps(pack.install_local(store, src), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "knowledge":
        print(knowledge.prompt_text(store) or "(empty)")
        return 0
    if a.cmd == "term":
        print(json.dumps(knowledge.lookup(store, a.word, web=a.web), ensure_ascii=False, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
