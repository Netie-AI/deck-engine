"""python -m intake add|watch|confirm|report|forget|import|catalog  (docs/INTAKE.md)."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import org, pipeline, report, store, to_text


def _show(rec: dict) -> str:
    if rec.get("error"):
        return f"{rec['file']}: not filed ({rec['error']})"
    head = f"{rec['file']} [{rec['id']}] {rec['artifact']} ({rec['doc_type']}, {rec['confidence']:.2f}, {rec.get('method')})"
    tail = []
    if rec.get("duplicate"):
        tail.append("already filed")
    if rec.get("project"):
        tail.append(f"project {rec['project']}")
    if rec.get("task"):
        tail.append(f"task {rec['task']}")
    o = rec.get("ocr") or {}
    if o.get("tier"):
        tail.append(f"OCR tier {o['tier']}" + (f", low confidence pages {o['low_conf_pages']}" if o.get("low_conf_pages") else ""))
    if o.get("unchecked"):
        tail.append(f"{len(o['unchecked'])} OCR numbers to check")
    if rec.get("masked"):
        tail.append("masked " + ", ".join(f"{k} {v}" for k, v in rec["masked"].items()))
    line = head + (": " + "; ".join(tail) if tail else "")
    if rec.get("status") == "ask":
        line += f"\n  ? {rec['ask']}  (python -m intake confirm {rec['id']} --artifact KEY)"
    for n in rec.get("notes") or []:
        line += f"\n  note: {n}"
    return line


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m intake", description="File any work document into the catalog.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="file one or more files")
    a.add_argument("files", nargs="+")
    a.add_argument("--uploader")
    a.add_argument("--project")
    w = sub.add_parser("watch", help="poll a drop folder")
    w.add_argument("folder")
    w.add_argument("--uploader")
    w.add_argument("--interval", type=float, default=5.0)
    w.add_argument("--once", action="store_true", help="file what is there now and stop")
    c = sub.add_parser("confirm", help="answer a question or correct a record")
    c.add_argument("id")
    c.add_argument("--artifact")
    c.add_argument("--type", dest="doc_type")
    c.add_argument("--project")
    c.add_argument("--task")
    c.add_argument("--who")
    c.add_argument("--numbers-ok", action="store_true", help="the OCR numbers were checked against the original")
    r = sub.add_parser("report", help="weekly boss lines, team digest or my data")
    r.add_argument("--week", action="store_true", help="the boss report for this week (the default)")
    r.add_argument("--team", action="store_true", help="the team digest for WeLink")
    r.add_argument("--mine", metavar="UPLOADER", help="what one person gave")
    r.add_argument("--day", help="a date in the week to report (YYYY-MM-DD)")
    r.add_argument("--lang", choices=("zh", "en"), default="zh")
    r.add_argument("--json", action="store_true")
    f = sub.add_parser("forget", help="delete every record one uploader gave")
    f.add_argument("--uploader", required=True)
    i = sub.add_parser("import", help="read an org or task xlsx into org.json / tasks.json")
    i.add_argument("xlsx")
    sub.add_parser("catalog", help="list the catalog")
    args = ap.parse_args(argv)

    if args.cmd == "add":
        bad = 0
        for fn in args.files:
            try:
                print(_show(pipeline.add(Path(fn), uploader=args.uploader, project=args.project)))
            except (pipeline.IntakeError, to_text.IntakeReadError) as e:
                print(f"{fn}: not filed ({e})", file=sys.stderr)
                bad += 1
        return 1 if bad else 0
    if args.cmd == "watch":
        print(f"watching {args.folder} (Ctrl+C to stop)" if not args.once else f"filing {args.folder}")
        try:
            pipeline.watch(args.folder, uploader=args.uploader, interval=args.interval, once=args.once,
                           on_record=lambda rec: print(_show(rec), flush=True))
        except KeyboardInterrupt:
            pass
        except pipeline.IntakeError as e:
            print(str(e), file=sys.stderr)
            return 1
        return 0
    if args.cmd == "confirm":
        try:
            rec = pipeline.confirm(args.id, artifact=args.artifact, doc_type=args.doc_type, project=args.project,
                                   who=args.who, numbers_ok=args.numbers_ok, task=args.task)
        except KeyError:
            print(f"no record {args.id}", file=sys.stderr)
            return 1
        except pipeline.IntakeError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(_show(rec))
        for lr in rec.get("learned") or []:
            print(f"  learned: {lr['cue']} '{lr['pattern']}' means {lr['doc_type']}")
        return 0
    if args.cmd == "report":
        day = date.fromisoformat(args.day) if args.day else None
        if args.mine:
            print(json.dumps(report.mine(args.mine, args.lang), ensure_ascii=False, indent=1) if args.json
                  else report.mine_text(args.mine, args.lang))
        elif args.team:
            print(report.team(day, args.lang))
        else:
            print(json.dumps(report.numbers(day), ensure_ascii=False, indent=1) if args.json else report.boss(day, args.lang))
        return 0
    if args.cmd == "forget":
        print(f"deleted {pipeline.forget(args.uploader)} records of {args.uploader}")
        return 0
    if args.cmd == "import":
        n = org.import_xlsx(Path(args.xlsx))
        print(f"read {n['uploaders']} people, {n['tasks']} tasks, {n['projects']} projects into {store.home()}")
        return 0
    if args.cmd == "catalog":
        for rec in store.catalog().values():
            print(_show(rec))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
