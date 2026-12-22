"""python -m media_engine poster "words" [-o out] [--size a4] [--layout split] [--picture file.jpg] | motion | tools

The command line makes posters with no server and no model: rules, the engine's own drawing or your picture, all checks."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import check, film, plan, render, tools


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="media_engine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("poster", "motion"):
        p = sub.add_parser(name)
        p.add_argument("brief", help="the words, or a text file")
        p.add_argument("-o", "--out", default=f"out/{name}")
        p.add_argument("--size", choices=list(plan.SIZES))
        p.add_argument("--layout", choices=list(plan.LAYOUTS))
        p.add_argument("--palette", choices=list(plan.PALETTES))
        p.add_argument("--picture", type=Path)
        p.add_argument("--logo", type=Path)
        p.add_argument("--seconds", type=float, default=6)
    sub.add_parser("tools")
    a = ap.parse_args(argv)
    if a.cmd == "tools":
        print(json.dumps(tools.LIST, ensure_ascii=False, indent=1))
        return 0
    f = Path(a.brief) if len(a.brief) < 200 else None
    brief = f.read_text("utf-8") if f and f.suffix in (".txt", ".md") and f.is_file() else a.brief
    try:
        spec = plan.by_rules(brief, {k: getattr(a, k) for k in ("size", "layout", "palette")})
    except plan.PlanError as e:
        print(e, file=sys.stderr)
        return 2
    look = check.art(a.picture, spec) if a.picture else {}
    if look:
        spec["align"] = look["align"]
    out = Path(a.out)
    r = render.make(spec, out, a.picture, a.logo, look)
    (out / "spec.json").write_text(json.dumps(r["spec"], ensure_ascii=False, indent=1), "utf-8")
    rep = r["report"]
    if a.cmd == "motion":
        rep = film.motion(r["spec"], a.picture, a.logo, r["look"], out / "motion.mp4", a.seconds)
    for c in rep["checks"]:
        print(f"{c['severity']:8}{c['rule']:10} {c['msg']}")
    print(f"score {rep['score']}  {'ok' if rep['ok'] else 'NOT ok'}  {out}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
