"""Excel + one sentence -> guess -> ask -> confirm -> app, Excel, PPT, Word: the App Engine run, on the harness.

    python -m app_studio.pipeline guess  --data FOLDER --prompt "我想做一个人力资源管控的app"
        prints what the engine understood (confirm text), the questions with options, and saves the plan
    python -m app_studio.pipeline build  --data FOLDER --prompt "..." --answers answers.json -o OUT
        [--template user.xlsx --edits "标题改成..., 加一列执行率"] [--kb]   (only on a confirmed plan)

Every step runs through deck_engine.studio.harness: saved as it finishes (a stopped run resumes), retried
on transient errors, scored and repaired until it reaches its target, routed to a model by job (fast for
picks, strong for repairs), and verified at the end (Excel recalculated against python's sums, every file
opens, the app's governance score). A model is optional at every step; without one the rules decide.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from deck_engine.studio import harness

from . import exports, intent, plan_app


def load(data: list[str]) -> tuple[list[dict], list]:
    from .__main__ import load_dir
    return load_dir(data)


def title_of(prompt: str, plan: dict) -> str:
    """A title, not the request: 「做一个人力资源管控的app」 -> 人力资源管控分析."""
    import re
    m = re.search(r"做(?:一个|个)?(.{2,14}?)的?(?:app|APP|应用|看板|仪表盘|系统|dashboard)", prompt or "")
    if m:
        return m.group(1).strip() + "分析"
    pr, tg = plan.get("primary") or {}, plan.get("target") or {}
    return f"{pr.get('label', '数据')}" + (f"对照{tg['label']}" if tg else "") + "分析"


def guess(data: list[str], prompt: str, ask=None) -> dict:
    sets, _files = load(data)
    plan = intent.guess(prompt, sets)
    notes = []
    if ask:
        plan, notes = intent.refine(plan, prompt, ask)
    return {"confirm": intent.confirm_text(plan), "questions": intent.questions(plan), "plan": plan, "model_notes": notes}


def build(data: list[str], prompt: str, answers: dict, out: Path, template: str | None = None, edits: str = "",
          use_kb: bool = False, log=print) -> dict:
    if answers is None:
        raise ValueError("nothing is built before the user confirms: pass --answers (an empty {} accepts the guess)")
    sets, files = load(data)
    out.mkdir(parents=True, exist_ok=True)
    run = harness.Run("app", {"data": [str(Path(d).resolve()) for d in data], "prompt": prompt, "answers": answers,
                              "template": template, "edits": edits}, root=out / ".runs", log=log)
    ask = harness.asker("fast")
    plan = run.step("plan", lambda: intent.apply(intent.guess(prompt, sets), answers))
    title = title_of(prompt, plan)
    res: dict = {"plan": plan, "files": {}}

    # the dashboard app: rules-built spec, governed; the score must be 100
    def app_once():
        spec = plan_app.build(plan, sets, title)
        (out / "app.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
        from .__main__ import _build
        rep = _build(spec, sets, files, out / "app", browser=False)
        return {"score": rep["score"], "fails": rep["fails"], "issues": [i.get("msg", str(i)) for i in rep["issues"] if i.get("severity") == "fail"][:10]}
    app = run.step("dashboard", app_once, check=lambda r: (r["score"], r["issues"]), target=100, rounds=0)
    res["files"]["dashboard"] = str(out / "app")
    res["app_score"] = app["score"]

    if "excel" in plan["outputs"] or template:
        def xl():
            if template:
                return {"template": exports.fill_template(Path(template), plan, sets, out / "from-template.xlsx", edits, ask)}
            return exports.to_xlsx(plan, sets, out / "dashboard.xlsx", title)

        def xl_check(r):
            if "template" in r:
                t = r["template"]
                return (100 if t["tables"] else 0), (["no header row in the template matched the data"] if t["unmatched"] else [])
            v = exports.verify_xlsx(Path(r["path"]), r["expected"], r["total_row"], out / ".recalc")
            r["verify"] = v
            if v["ok"] is None:
                return 90, [v["why"]]
            return (100 if v["ok"] else 0), [f"{k}: file {g} vs rows {e}" for k, (e, g) in (v.get("mismatch") or {}).items()]
        xr = run.step("excel", xl, check=xl_check, target=100, rounds=0)
        res["files"]["excel"] = (xr.get("template") or {}).get("path") or xr.get("path")
        res["excel"] = xr.get("verify") or xr.get("template")

    def render(spec: dict, name: str):
        f = out / f"{name}.json"
        f.write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
        subprocess.run([sys.executable, "-m", "deck_engine", "render", str(f), "-o", str(out / name)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=900)
        rep = out / name / "report.json"
        r = json.loads(rep.read_text("utf-8")) if rep.exists() else {"score": 0, "fails": 99}
        return {"score": r.get("score", 0), "fails": r.get("fails", 0), "folder": str(out / name)}
    if "ppt" in plan["outputs"]:
        def deck():
            spec = exports.deck_spec(plan, sets, title)
            if use_kb:
                from deck_engine.studio import kb_deck
                spec = kb_deck.build(spec, harness.store(), out / "ppt-kb", ask=ask, log=log)["spec"]
            return render(spec, "ppt")
        d = run.step("ppt", deck, check=lambda r: (100 if r["fails"] == 0 else max(0, 100 - 10 * r["fails"]), []), target=100, rounds=0)
        res["files"]["ppt"] = d["folder"]
    if "word" in plan["outputs"]:
        w = run.step("word", lambda: render(exports.doc_spec(plan, sets, title), "word"),
                     check=lambda r: (100 if r["fails"] == 0 else max(0, 100 - 10 * r["fails"]), []), target=100, rounds=0)
        res["files"]["word"] = w["folder"]

    def verify():
        c = exports.compute(plan, sets)
        bad = []
        for k, f in res["files"].items():
            if not Path(f).exists():
                bad.append(f"{k}: {f} missing")
        if res.get("excel") and res["excel"].get("ok") is False:
            bad.append("excel totals do not match the rows")
        return {"total": c["total"], "problems": bad}
    v = run.step("verify", verify, check=lambda r: (100 if not r["problems"] else 0, r["problems"]), target=100, rounds=0)
    res["verify"] = v
    res["verdict"] = run.verdict()
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), "utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app_studio.pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("guess", "build"):
        s = sub.add_parser(n)
        s.add_argument("--data", nargs="+", required=True)
        s.add_argument("--prompt", default="")
        s.add_argument("--no-model", action="store_true")
        if n == "build":
            s.add_argument("--answers", required=True, help="answers JSON file ({} accepts the guess)")
            s.add_argument("-o", "--out", required=True)
            s.add_argument("--template")
            s.add_argument("--edits", default="")
            s.add_argument("--kb", action="store_true", help="the PPT on KB templates (kb_deck)")
    a = ap.parse_args(argv)
    if a.cmd == "guess":
        r = guess(a.data, a.prompt, None if a.no_model else harness.asker("fast"))
        print(r["confirm"])
        print(json.dumps(r["questions"], ensure_ascii=False, indent=1))
        return 0
    answers = json.loads(Path(a.answers).read_text("utf-8"))
    r = build(a.data, a.prompt, answers, Path(a.out), a.template, a.edits, a.kb)
    print(json.dumps({"verdict": r["verdict"], "files": r["files"], "app_score": r["app_score"]}, ensure_ascii=False, indent=1))
    return 0 if r["verdict"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
