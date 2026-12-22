"""python -m doc_studio.workbook guess|build|rerun|check|prompt|demo

  guess  FILES -p "..."                      what it understood and what it asks back
  build  FILES -p "..." -o OUT [-a id=value] workbook, dashboard, spec, report (defaults where nothing is answered)
  rerun  SPEC FILES -o OUT                   the same book on new files
  check  SPEC DB                             does the spec hold on this database
  prompt FILES -p "..."                      what a model would read (names of people, codes and free text are not in it)
  demo   [ID ...] -o OUT [--zip PACK.zip]     every example, compared with the figures it gave before; --zip packs them for a demo
  --dms URL --space ID --table T             rows of a DMS table instead of, or next to, files
  --rules                                    no model"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import onto, plan, resolve, store


def _demo(a) -> int:
    from . import demo
    for x in a.files:
        demo.example(x)
    done = demo.build(a.out, a.files)
    if a.approve:
        demo.approve(done)
        done = demo.build(a.out, a.files)
    for k, r in done.items():
        n = r["recalc"]
        print(f"{'ok ' if r['ok'] and r['same'] else 'OFF'} {k}: {len(r['sheets'])} pages, {r['formulas']} formulas, {r['proved']} equal to their SQL, " + (f"{n['same']} recalculated the same" if n.get("recalculated") else n.get("why", "")))
        for m in r["moved"][:8]:
            print(f"      {m}")
    if a.zip:
        print(demo.pack(done, a.zip))
    return 0 if all(r["ok"] and r["same"] for r in done.values()) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="doc_studio.workbook", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["guess", "build", "rerun", "check", "prompt", "demo"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("-p", "--prompt", default="")
    ap.add_argument("-o", "--out", default="out/workbook")
    ap.add_argument("-a", "--answer", action="append", default=[], help="id=value")
    ap.add_argument("--lang", choices=["zh", "en"], default="")
    ap.add_argument("--name", default="")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--dms")
    ap.add_argument("--space")
    ap.add_argument("--table", action="append", default=[])
    ap.add_argument("--zip")
    ap.add_argument("--approve", action="store_true", help="demo: write expected.json anew, after looking at the books")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    say = lambda t: print(t, file=sys.stderr)
    try:
        sets = None
        if a.table:
            from deck_engine import sources
            if a.dms:
                os.environ["DECK_ENGINE_DMS_URL"] = a.dms
            sets, _origin = sources.load({f"t{i}": {"from": "dms", "table": t, "space_id": a.space} for i, t in enumerate(a.table)})
            sets = {t: sets[f"t{i}"] for i, t in enumerate(a.table)}
        ask = None if a.rules else "auto"
        if a.do == "demo":
            return _demo(a)
        if a.do == "check":
            e = plan._errs(json.load(open(a.files[0], encoding="utf-8")), a.files[1])
            print("\n".join(e) or "holds")
            return 1 if e else 0
        if a.do == "rerun":
            r = plan.rerun(json.load(open(a.files[0], encoding="utf-8")), a.files[1:], a.out, sets=sets, name=a.name)
        else:
            if not a.files and not sets:
                ap.error("no files")
            seen = plan.look(a.files, a.prompt, ask=None if a.do == "prompt" else ask, lang=a.lang, sets=sets, log=say)
            if a.do == "prompt":
                print(onto.text(seen["ontology"]))
                return 0
            if a.do == "guess":
                print(json.dumps({k: seen[k] for k in ("understanding", "questions", "model", "problems")}, ensure_ascii=False, indent=1))
                return 0
            r = plan.build(seen, a.out, dict(x.split("=", 1) for x in a.answer), ask=ask, name=a.name, log=say)
        print(json.dumps({k: r.get(k) for k in ("ok", "by", "why_rules", "left_out", "xlsx", "html", "spec", "formulas", "proved", "charts", "sheets")} | {"checks": [f"{c['name']}: {'ok' if c['ok'] else 'OFF'}" for c in r["checks"]], "recalculated": r["recalc"].get("recalculated"), "recalc_note": r["recalc"].get("why")}, ensure_ascii=False, indent=1))
        return 0 if r["ok"] else 1
    except (resolve.BookError, store.StoreError, KeyError) as e:
        print("; ".join(getattr(e, "errors", None) or [str(e)]), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
