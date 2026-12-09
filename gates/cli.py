"""python -m gates <command>. Exit codes: 0 ok (check: gate passes), 1 gate not passed or refused,
2 bad input."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import DRAFT_NOTE
from . import boss as B
from . import evaluate as E
from . import ontology as O
from . import overlap as OV
from . import reviewer as R


def _today(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


def _write(path: str, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_check(a) -> int:
    res = E.evaluate(a.project, a.gate, today=_today(a.today), record=not a.no_record)
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else E.text_report(res))
    return 0 if res["status"] == E.PASS else 1


def cmd_validate(a) -> int:
    onto = O.load(Path(a.file) if a.file else None)
    n = sum(len(g["checks"]) for g in onto["gates"])
    print(f"ontology ok: {len(onto['gates'])} gates, {n} checks" + (f". {DRAFT_NOTE}" if O.is_draft(onto) else ""))
    return 0


def cmd_overlap(a) -> int:
    r = OV.run(Path(a.folder), Path(a.out))
    print(f"{r['files']} files, {r['terms']} terms, {len(r['glossary'])} glossary rows -> {r['xlsx']} and {r['md']}")
    return 0


def cmd_shadow(a) -> int:
    try:
        rec = R.shadow(a.project, a.gate, today=_today(a.today))
    except R.GateModelError as e:
        print(f"shadow skipped: {e}", file=sys.stderr)
        return 1
    # The verdict is never shown to authors: only that it was stored.
    print(f"shadow verdict {rec['id']} stored for {rec['project']} / {rec['gate']} (hidden; see 'agreement')")
    return 0


def cmd_human(a) -> int:
    checks = [c.strip() for c in a.checks.split(",") if c.strip()] if a.checks is not None else None
    rec = R.human(a.project, a.gate, a.verdict, a.comment or "", by=a.by, checks=checks)
    print(f"human verdict {rec['id']} stored: {rec['project']} / {rec['gate']} = {rec['verdict']}")
    ps = R.proposals()
    if ps:
        print(f"{len(ps)} draft rule proposals from recurring comments (gates proposals)")
    return 0


def cmd_agreement(a) -> int:
    r = R.agreement()
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    print(f"paired cases: {r['n']} (human verdicts {r['humans']}, shadow verdicts {r['shadows']})")
    print(r["message"])
    if r.get("agreement") is not None:
        print(f"agreement {r['agreement']:.1%}, Cohen's kappa {r['kappa']:.2f}")
    print(r["rule"])
    for c in r["checks"]:
        p = "n/a" if c["precision"] is None else f"{c['precision']:.0%}"
        print(f"  {c['check']}: {c['status']} (flags {c['flagged']}, precision {p}; never blocks). {c['message']}")
    ps = R.proposals()
    if ps:
        print(f"{len(ps)} draft rule proposals (gates proposals)")
    return 0


def cmd_proposals(a) -> int:
    ps = R.write_proposals()
    if not ps:
        print(f"no comment phrase recurs {R.PROPOSE_AT} times yet")
    for p in ps:
        print(f"{p['id']} [{p['gate']}] {p['label']}  ({p['source']}; draft)")
    return 0


def cmd_confirm(a) -> int:
    rec = E.confirm(a.project, a.key, ok=not a.no, by=a.by, note=a.note)
    print(f"{'confirmed' if rec['ok'] else 'refused'}: {rec['project']} / {rec['key']}")
    return 0


def cmd_boss(a) -> int:
    s = B.summary(today=_today(a.today), record=not a.no_record)
    deck, doc = B.deck_spec(s, a.lang), B.doc_spec(s, a.lang)
    note = None
    if a.wording:
        deck, note = B.reword(deck)
    errs = B.validate_specs(deck, doc)
    if errs:
        print("spec errors:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 1
    md = B.markdown(s, a.lang)
    if a.deck:
        _write(a.deck, deck)
    if a.doc:
        _write(a.doc, doc)
    if a.md:
        _write(a.md, md)
    if a.json:
        _write(a.json, s)
    print(md)
    if note:
        print(f"[wording] {'model used' if note['used'] else 'rules only'}: {note['reason']}; "
              f"{note['changed']} lines reworded, {note['kept']} kept", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gates", description="Delivery review gates (DRAFT ontology).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="rule pre-check of one gate for one project")
    p.add_argument("--project", required=True)
    p.add_argument("--gate", required=True)
    p.add_argument("--today", help="YYYY-MM-DD (default: today)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-record", action="store_true", help="do not append to STORE/gates/results.jsonl")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("validate", help="validate gates/ontology.json")
    p.add_argument("--file")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("overlap", help="glossary and artifact x gate reuse from a folder of checklists")
    p.add_argument("folder")
    p.add_argument("-o", "--out", required=True)
    p.set_defaults(fn=cmd_overlap)

    p = sub.add_parser("shadow", help="reviewer agent in shadow mode (verdict stored, not shown)")
    p.add_argument("--project", required=True)
    p.add_argument("--gate", required=True)
    p.add_argument("--today")
    p.set_defaults(fn=cmd_shadow)

    p = sub.add_parser("human", help="record the human verdict and comments")
    p.add_argument("--project", required=True)
    p.add_argument("--gate", required=True)
    p.add_argument("--verdict", required=True, choices=R.HUMAN_VERDICTS)
    p.add_argument("--comment", default="")
    p.add_argument("--checks", help="comma list of check ids the human found failing (optional)")
    p.add_argument("--by")
    p.set_defaults(fn=cmd_human)

    p = sub.add_parser("agreement", help="shadow vs human: n, agreement, kappa, per-check status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_agreement)

    p = sub.add_parser("proposals", help="draft checks from recurring human comments")
    p.set_defaults(fn=cmd_proposals)

    p = sub.add_parser("confirm", help="a person confirms (or refuses) a human_confirmed item")
    p.add_argument("--project", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--no", action="store_true", help="record a refusal")
    p.add_argument("--by")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_confirm)

    p = sub.add_parser("boss", help="summary across projects: Markdown, deck spec, doc spec")
    p.add_argument("--deck")
    p.add_argument("--doc")
    p.add_argument("--md")
    p.add_argument("--json")
    p.add_argument("--lang", choices=("zh", "en"), default="zh")
    p.add_argument("--today")
    p.add_argument("--wording", action="store_true", help="let a cleared model reword titles (numbers kept)")
    p.add_argument("--no-record", action="store_true")
    p.set_defaults(fn=cmd_boss)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except O.OntologyError as e:
        print("\n".join(["ontology errors:"] + [f"  {x}" for x in e.errors]), file=sys.stderr)
        return 2
    except (KeyError, ValueError) as e:
        print(f"error: {e.args[0] if e.args else e}", file=sys.stderr)
        return 2
