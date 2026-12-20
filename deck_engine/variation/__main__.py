"""CLI: python -m deck_engine.variation skill|compose|check|render|showcase"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .catalogue import showcase_plan, skill_pack
from .director import compose, govern
from .diversity_critic import review as critic_review
from .flag import FLAG, disabled_payload, enabled
from .html_render import render_html
from .pptx_render import render_pptx
from .provenance import check as provenance_check


def _load(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _dump(obj, path=None):
    text = json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    if path:
        Path(path).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def _need_flag():
    if not enabled():
        print(json.dumps(disabled_payload()), file=sys.stderr)
        return 2
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.variation",
                                 description="16-layout variation engine (flag %s, default off)." % FLAG)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("skill", help="print the skill pack JSON")

    c = sub.add_parser("compose")
    c.add_argument("bundle")
    c.add_argument("--brief")
    c.add_argument("--audience")
    c.add_argument("--theme")
    c.add_argument("--seed", type=int, default=0)
    c.add_argument("--no-model", action="store_true")
    c.add_argument("-o", "--out")

    k = sub.add_parser("check")
    k.add_argument("plan")
    k.add_argument("--repair", action="store_true")
    k.add_argument("-o", "--out")

    r = sub.add_parser("render")
    r.add_argument("plan")
    r.add_argument("-o", "--out", default="variation")
    r.add_argument("-f", "--format", default="pptx", choices=("pptx", "html", "zip"))
    r.add_argument("--theme")

    s = sub.add_parser("showcase")
    s.add_argument("-o", "--out", default="variation-showcase")
    s.add_argument("-f", "--format", default="pptx", choices=("pptx", "html", "zip"))

    a = ap.parse_args(argv)
    off = _need_flag()
    if off:
        return off

    if a.cmd == "skill":
        _dump(skill_pack())
        return 0

    if a.cmd == "compose":
        plan = compose(_load(a.bundle), brief=a.brief, audience=a.audience,
                       theme=a.theme, seed=a.seed, use_model=False)
        _dump({"plan": plan, "provider": plan.get("provider"), "critic": plan.get("critic")}, a.out)
        return 0 if (plan.get("critic") or {}).get("ok", True) else 1

    if a.cmd == "check":
        plan = _load(a.plan)
        if "slides" not in plan and "plan" in plan:
            plan = plan["plan"]
        critic = critic_review(plan, repair=a.repair)
        prov = provenance_check(critic.get("plan") or plan, plan.get("evidence"))
        body = {"ok": critic["ok"] and prov["ok"], "critic": critic, "provenance": prov}
        _dump(body, a.out)
        return 0 if body["ok"] else 1

    if a.cmd == "render":
        plan = _load(a.plan)
        if "slides" not in plan and "plan" in plan:
            plan = plan["plan"]
        if a.theme:
            plan = dict(plan)
            plan["theme"] = a.theme
        return _write(plan, a.out, a.format)

    if a.cmd == "showcase":
        return _write(showcase_plan(), a.out, a.format)

    return 2


def _write(plan, out, fmt) -> int:
    g = govern(plan, plan.get("evidence"), repair=False)
    if not g["ok"]:
        _dump({"ok": False, "error": "governance", "critic": g["critic"], "provenance": g["provenance"]})
        return 1
    plan = g["plan"]
    stem = Path(out)
    stem.parent.mkdir(parents=True, exist_ok=True)
    if fmt in ("pptx", "zip"):
        pptx = render_pptx(plan)
        path = stem.with_suffix(".pptx") if stem.suffix != ".pptx" else stem
        if fmt == "zip":
            path = stem.with_suffix(".zip") if stem.suffix != ".zip" else stem
            import zipfile
            html = render_html(plan)
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("deck.pptx", pptx)
                z.writestr("deck.html", html)
        else:
            path.write_bytes(pptx)
        print(path)
    if fmt in ("html",):
        html = render_html(plan)
        path = stem.with_suffix(".html") if stem.suffix != ".html" else stem
        path.write_text(html, encoding="utf-8")
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
