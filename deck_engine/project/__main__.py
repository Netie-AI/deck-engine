"""CLI: python -m deck_engine.project demo -o out/project-demo"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import space, store


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.project")
    store_help = "user data dir (default DECK_STUDIO_STORE or ~/.deck-studio)"
    ap.add_argument("--store", default="", help=store_help)
    sub = ap.add_subparsers(dest="cmd", required=True)
    store_arg = {"default": argparse.SUPPRESS, "help": store_help}
    sub.add_parser("list").add_argument("--store", **store_arg)
    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("--about", default="")
    n.add_argument("--store", **store_arg)
    r = sub.add_parser("rename")
    r.add_argument("pid")
    r.add_argument("name")
    r.add_argument("--store", **store_arg)
    d = sub.add_parser("delete")
    d.add_argument("pid")
    d.add_argument("--store", **store_arg)
    a = sub.add_parser("add")
    a.add_argument("pid")
    a.add_argument("file")
    a.add_argument("--store", **store_arg)
    rm = sub.add_parser("drop")
    rm.add_argument("pid")
    rm.add_argument("fid")
    rm.add_argument("--store", **store_arg)
    ix = sub.add_parser("index")
    ix.add_argument("pid")
    ix.add_argument("--store", **store_arg)
    q = sub.add_parser("ask")
    q.add_argument("pid")
    q.add_argument("query")
    q.add_argument("--store", **store_arg)
    m = sub.add_parser("map")
    m.add_argument("pid")
    m.add_argument("-o", "--out", default="out/project-map")
    m.add_argument("--no-render", action="store_true")
    m.add_argument("--store", **store_arg)
    dm = sub.add_parser("demo")
    dm.add_argument("-o", "--out", default="out/project-demo")
    dm.add_argument("--no-render", action="store_true")
    dm.add_argument("--store", **store_arg)
    args = ap.parse_args(argv)
    given = getattr(args, "store", "") or ""
    root = Path(given) if given else store.default_store()
    try:
        if args.cmd == "list":
            print(json.dumps(space.list_projects(root), ensure_ascii=False, indent=2))
        elif args.cmd == "new":
            print(json.dumps(space.create(root, args.name, args.about), ensure_ascii=False, indent=2))
        elif args.cmd == "rename":
            print(json.dumps(space.rename(root, args.pid, args.name), ensure_ascii=False, indent=2))
        elif args.cmd == "delete":
            space.delete(root, args.pid)
            print("deleted")
        elif args.cmd == "add":
            p = Path(args.file)
            print(json.dumps(space.add_file(root, args.pid, p.name, p.read_bytes()), ensure_ascii=False, indent=2))
        elif args.cmd == "drop":
            print(json.dumps(space.drop_file(root, args.pid, args.fid), ensure_ascii=False, indent=2))
        elif args.cmd == "index":
            folder, _ = store.load(root, args.pid)
            onto = space.build(root, args.pid)
            print(json.dumps({"facts": len(onto["facts"]), "links": len(onto["links"]), "units": len(onto["units"])}, indent=2))
        elif args.cmd == "ask":
            folder, _ = store.load(root, args.pid)
            print(json.dumps(space.ask(folder, args.query), ensure_ascii=False, indent=2))
        elif args.cmd == "map":
            folder, rec = store.load(root, args.pid)
            print(json.dumps(space.make_map(folder, Path(args.out), rec.get("name") or "", render=not args.no_render), ensure_ascii=False, indent=2, default=str))
        elif args.cmd == "demo":
            demo_store = Path(given) if given else Path(args.out) / "store"
            print(json.dumps(space.demo(Path(args.out), store_dir=demo_store, render=not args.no_render), ensure_ascii=False, indent=2, default=str))
    except (store.SpaceError, FileNotFoundError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
