"""Battle test: many kinds of app from the same hard tables, written by a weak model, governed and repaired.

    python -m app_studio.battle --data examples/inputs/hc-hard-zh -o out/battle [--cases tracker,crm] [--no-browser]

Each case is a one-sentence request and a kind (insights, tracker, crm, research, handbook, quiz). The writer is
whatever the studio is set to (on the shim: Haiku writes and makes the first repair, Sonnet the later ones). For
every case the table records the first answer (score, fails), the final one, repair rounds, seconds, tokens and
the rules that failed first; out/battle/battle.json keeps everything and lessons.py keeps the first-answer fails
for the next prompt. Nothing here decides structure for the model: this measures the harness.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

CASES = [
    {"id": "insights", "kind": "insights", "prompt": "做一个资源管控看板：按系统部看呼唤人月的月度趋势，实际对比预测，"
     "再按年对比额度，标出超额度的系统部，能按BU和资源来源筛选。"},
    {"id": "release", "kind": "tracker", "prompt": "做一个释放计划跟踪工具：列出释放计划已过还在结算的人、没填释放计划的人、"
     "3个月内到期的人，RDM 可以改跟进状态和备注，完成后自动记日期。"},
    {"id": "supplier", "kind": "crm", "prompt": "做一个分包供应商管理：每个分包公司有多少人、什么框架类型、哪些是长期支撑、"
     "有哪些坑没人，能记录和供应商的沟通和下次跟进日期。"},
    {"id": "visa", "kind": "tracker", "prompt": "做一个工签到期提醒：60天内到期和已经过期但还没释放的人，按需求人分给负责人跟进，"
     "能标记已续签或已撤离。"},
    {"id": "settle", "kind": "insights", "prompt": "做一个结算分析：按系统部和BU看每月结算人月和成本（工资加奖金），"
     "只看呼唤，不看自有，找出成本最高的项目。"},
]


def run(data: list[str], out: Path, only: list[str] | None = None, browser: bool = True, log=print) -> list[dict]:
    from deck_engine.studio import model

    from . import fullstack
    from .__main__ import load_dir
    sets, files = load_dir(data)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for case in CASES:
        if only and case["id"] not in only:
            continue
        o = {"prompt": case["prompt"], "kind": case["kind"], "lang": "zh", "answers": "", "sets": sets, "files": files,
             "private": [], "free": case["prompt"], "title": case["id"]}
        first = {}

        def stage(step, status, line="", **_k):
            if "repair round 1" in str(line) and not first:
                first["seen"] = True
            log(f"  [{case['id']}] {step} {status} {line}")
        t0 = time.time()
        try:
            res = fullstack.write(o, None, out / case["id"], stage=stage)
        except Exception as e:     # noqa: BLE001  (a battle records every failure)
            results.append({"id": case["id"], "kind": case["kind"], "error": f"{type(e).__name__}: {e}"[:300]})
            continue
        secs = round(time.time() - t0)
        first_issues = json.loads((out / case["id"] / "first.json").read_text("utf-8")) if (out / case["id"] / "first.json").exists() else None
        usage = res.get("usage") or []
        r = {"id": case["id"], "kind": case["kind"], "writer": res.get("writer"), "by": res.get("by"),
             "final_score": res["report"]["score"], "final_fails": res["report"]["fails"], "final_warns": res["report"]["warns"],
             "rounds": res.get("rounds"), "secs": secs,
             "models": [u.get("model") for u in usage], "tokens_in": sum(u.get("input_tokens", 0) for u in usage),
             "tokens_out": sum(u.get("output_tokens", 0) for u in usage),
             "first": first_issues,
             "fails": [f"{i.get('rule')}: {str(i.get('msg'))[:140]}" for i in res["issues"] if i.get("severity") == "fail"][:8],
             "screens": len((res.get("spec") or {}).get("screens") or []), "queries": len((res.get("spec") or {}).get("queries") or {})}
        results.append(r)
        log(f"[{case['id']}] {r['final_score']} ({r['final_fails']} fails) after {r['rounds']} round(s), {secs}s, models {r['models']}")
        (out / "battle.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")
    (out / "battle.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")
    (out / "battle.md").write_text(table(results, model.info()), "utf-8")
    return results


def table(results: list[dict], info: dict) -> str:
    lines = [f"Writer: {info.get('provider_label')} ({info.get('llm_model') or info.get('model')})", "",
             "| Case | Kind | First | Final | Rounds | Seconds | Tokens in/out | Models |", "|---|---|---|---|---|---|---|---|"]
    for r in results:
        if r.get("error"):
            lines.append(f"| {r['id']} | {r['kind']} | error | {r['error'][:60]} | | | | |")
            continue
        f = r.get("first") or {}
        lines.append(f"| {r['id']} | {r['kind']} | {f.get('score', '?')} ({f.get('fails', '?')} fails) | {r['final_score']} "
                     f"({r['final_fails']} fails) | {r['rounds']} | {r['secs']} | {r['tokens_in']}/{r['tokens_out']} | "
                     f"{', '.join(dict.fromkeys(m for m in r['models'] if m))} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app_studio.battle")
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    res = run(a.data, Path(a.out), [c for c in a.cases.split(",") if c] or None, not a.no_browser)
    from deck_engine.studio import model
    print(table(res, model.info()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
