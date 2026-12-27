"""python -m doc_studio.catalog render FILE -o DIR
   python -m doc_studio.catalog check FILE
   python -m doc_studio.catalog demo -o out/catalog
   python -m doc_studio.catalog looks

Structured company and product data in, a print catalog PDF out. compose maps tables
and notes into the schema (the Doc Studio no-key path).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import EXAMPLES, LOOKS, SIZES, validate
from .check import check
from .plan import LOOK_PAGE, plan
from .render import CatalogError, render
from .html import build as build_html
from .source import example_from, from_sources


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _file(path: str) -> tuple[str, str]:
    p = Path(path)
    ext = p.suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        import base64
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".webp": "image/webp", ".gif": "image/gif"}[ext]
        return p.name, "data:" + mime + ";base64," + base64.b64encode(p.read_bytes()).decode()
    return p.name, p.read_text(encoding="utf-8")


def _summary(rep: dict) -> str:
    lines = [f"ok={rep['ok']} score={rep.get('score')} fails={rep.get('fails')} warns={rep.get('warns')} "
             f"pages={rep.get('pages')} look={rep.get('look')}"]
    for x in rep.get("issues") or []:
        lines.append(f"  [{x['severity']}] {x['rule']}: {x['msg']}")
    return "\n".join(lines)


def _demo(out: Path, strict: bool) -> int:
    out.mkdir(parents=True, exist_ok=True)
    code = 0
    for p in sorted(EXAMPLES.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        dest = out / p.stem
        res = render(data, out_dir=dest, strict=False)
        print(f"{p.stem}: {_summary(res['report']).splitlines()[0]} -> {dest / 'contact.png'}")
        for line in _summary(res["report"]).splitlines()[1:]:
            print(line)
        if not res["report"]["ok"]:
            code = 1
            if strict:
                return code
    return code


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="doc_studio.catalog", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("file")
    r.add_argument("-o", "--out", default="out/catalog")
    r.add_argument("--strict", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("file")
    d = sub.add_parser("demo")
    d.add_argument("-o", "--out", default="out/catalog")
    d.add_argument("--strict", action="store_true")
    k = sub.add_parser("compose")
    k.add_argument("--data", action="append", default=[], help="JSON table {columns, rows} or a catalog-shaped file")
    k.add_argument("--prompt", default="Product catalog")
    k.add_argument("--example", action="store_true",
                   help="mark the catalog as fictional example data")
    k.add_argument("-o", "--out", default="out/catalog")
    k.add_argument("files", nargs="*", help="notes files")
    sub.add_parser("looks")
    a = ap.parse_args(argv)
    if a.cmd == "looks":
        print("looks:", ", ".join(LOOKS))
        print("sizes:", ", ".join(SIZES), "x", "portrait|landscape")
        for look, size in LOOK_PAGE.items():
            print(f"  {look}: default {size[0]} {size[1]}")
        return 0
    if a.cmd == "demo":
        return _demo(Path(a.out), a.strict)
    if a.cmd == "compose":
        sets, notes = [], []
        for path in a.data:
            obj = _load(path)
            if obj.get("kind") == "catalog":
                res = render(obj, out_dir=a.out)
                print(_summary(res["report"]))
                return 0 if res["report"]["ok"] else 1
            sets.append(obj if obj.get("rows") is not None else obj)
        for path in a.files:
            notes.append(_file(path))
        try:
            data = from_sources(a.prompt, notes, sets,
                                example=example_from(a.prompt, notes, "", a.example))
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        res = render(data, out_dir=a.out)
        print(_summary(res["report"]))
        print("wrote", a.out)
        return 0 if res["report"]["ok"] else 1
    data = _load(a.file)
    if a.cmd == "check":
        errs = validate(data)
        if errs:
            print("\n".join(errs))
            return 2
        planned = plan(data)
        html = build_html(data, planned)
        rep = check(data, html=html, planned=planned)
        print(_summary(rep))
        return 0 if rep["ok"] else 1
    try:
        res = render(data, out_dir=a.out, strict=a.strict)
    except CatalogError as e:
        print("\n".join(e.errors), file=sys.stderr)
        return 2
    print(_summary(res["report"]))
    print("wrote", a.out)
    return 0 if res["report"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
