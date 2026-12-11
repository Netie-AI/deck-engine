"""Battle test: natural-language asks through the real Deck Studio, scored against hard gates.

    python battletest/run.py [--studio http://127.0.0.1:8795] [--cases battletest/prompts/cases.jsonl] [--only ID,ID]

For each case: new project, upload its files, add a Huawei-KB look when the case names one, start with
the prompt, answer no questions, build, then read the deck summary and score it against gates.json.
Results go to battletest/results/<stamp>/ (git-ignored): one folder per case with the deck files the
studio made, plus report.json and report.md. report.md holds ids, gates and numbers only, never slide
text, so it can be pasted into a PR. Standard library only. Exit 0 only when every case passes.
A missing file, a studio error or a timeout is a FAIL with its reason, never a skip.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLACEHOLDER = re.compile(r"\{\{[^}]*\}\}")


class Studio:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body=None, raw: bytes | None = None, timeout: float = 120):
        data, head = None, {}
        if raw is not None:
            data, head = raw, {"Content-Type": "application/octet-stream"}
        elif body is not None:
            data, head = json.dumps(body).encode(), {"Content-Type": "application/json"}
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=head)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ct = r.headers.get("Content-Type", "")
                blob = r.read()
                return json.loads(blob) if "json" in ct else blob
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: {e.code} {e.read()[:300].decode('utf-8', 'replace')}")

    def wait(self, launched: dict, limit: float) -> dict:
        """launched is what the studio returns for a started job: {"job": id}."""
        t = time.time()
        while time.time() - t < limit:
            j = self.call("GET", f"/api/jobs/{launched['job']}")
            if j["status"] != "running":
                if j["status"] != "done" and j.get("error"):
                    raise RuntimeError(f"{j['kind']} job: {j['error']}")
                return j
            time.sleep(2)
        raise TimeoutError(f"job {launched['job']} ran over {int(limit)} s")


def score(summary: dict, case: dict, gates: dict, minutes: float, usage_note: str) -> dict:
    hard, soft = gates["hard"], gates["soft"]
    titles = " ".join(s.get("title") or "" for s in summary.get("slides") or [])
    n = len(summary.get("slides") or [])
    lo, hi = (case.get("expect") or {}).get("slides", [1, 80])
    res = {
        "fails": (summary.get("fails", 0), summary.get("fails", 0) <= hard["fails"]),
        "untraced": (len(summary.get("untraced") or []), len(summary.get("untraced") or []) <= hard["untraced"]),
        "leaks": (len(summary.get("leaks") or []), len(summary.get("leaks") or []) <= hard["leaks"]),
        "score": (summary.get("score"), (summary.get("score") or 0) >= hard["min_score"]),
        "placeholders_left": (len(PLACEHOLDER.findall(titles)), len(PLACEHOLDER.findall(titles)) <= hard["placeholders_left"]),
        "minutes": (round(minutes, 1), minutes <= hard["max_minutes"]),
        "slides_in_range": (n, lo <= n <= hi),
    }
    for word in (case.get("expect") or {}).get("mention") or []:
        res[f"mentions:{word}"] = (word in titles, word in titles)
    warns = summary.get("warns", 0)
    soft_res = {"warns": (warns, warns <= soft["warns_max"]), "provider": (usage_note, soft["company_provider"] in usage_note)}
    return {"hard": res, "soft": soft_res, "pass": all(ok for _, ok in res.values())}


def run_case(st: Studio, case: dict, gates: dict, out: Path) -> dict:
    t0 = time.time()
    rec = {"id": case["id"], "lang": case.get("lang")}
    try:
        missing = [f for f in case.get("files") or [] if not (HERE / f).is_file()]
        if missing:
            raise FileNotFoundError("MISSING " + ", ".join(missing))
        pid = st.call("POST", "/api/projects")["id"]
        for f in case.get("files") or []:
            p = HERE / f
            st.call("POST", f"/api/projects/{pid}/files?filename={urllib.parse.quote(p.name)}", raw=p.read_bytes(), timeout=300)
        if case.get("kb"):
            found = st.call("GET", "/api/kb/search?q=" + urllib.parse.quote(case["kb"]))["items"]
            if not found:
                raise LookupError(f"no Huawei-KB deck matches '{case['kb']}' (is the KB linked?)")
            best = max(found, key=lambda x: x.get("score") or 0)
            st.call("POST", f"/api/projects/{pid}/refs/kb?item={best['id']}")
        start = {"prompt": case["prompt"], "lang": case.get("lang"), "density": case.get("density")}
        st.wait(st.call("POST", f"/api/projects/{pid}/start", {k: v for k, v in start.items() if v}), 600)
        j = st.wait(st.call("POST", f"/api/projects/{pid}/build", {"answers": {}, "best_of": 2}), 900)
        did = (j.get("result") or {}).get("deck")
        if not did:
            raise RuntimeError("build finished without a deck")
        summary = st.call("GET", f"/api/decks/{did}")
        usage = json.dumps(summary.get("usage") or [], ensure_ascii=False)
        rec.update(score(summary, case, gates, (time.time() - t0) / 60, usage))
        rec["deck"] = did
        d = out / case["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), "utf-8")
        for name in summary.get("files") or []:
            blob = st.call("GET", f"/api/decks/{did}/file/{name}", timeout=300)
            (d / name).write_bytes(blob if isinstance(blob, bytes) else json.dumps(blob, ensure_ascii=False, indent=1).encode())
    except Exception as e:   # every failure is a FAIL with its reason
        rec.update({"pass": False, "error": f"{type(e).__name__}: {e}"[:400], "minutes": round((time.time() - t0) / 60, 1)})
    return rec


def report_md(recs: list[dict]) -> str:
    lines = ["| case | pass | fails | untraced | leaks | score | slides | min | problem |", "|---|---|---|---|---|---|---|---|---|"]
    for r in recs:
        h = r.get("hard") or {}
        bad = [k for k, (_, ok) in h.items() if not ok]
        cell = lambda k: str((h.get(k) or ("-",))[0])
        lines.append(f"| {r['id']} | {'PASS' if r['pass'] else 'FAIL'} | {cell('fails')} | {cell('untraced')} | {cell('leaks')} | "
                     f"{cell('score')} | {cell('slides_in_range')} | {cell('minutes') if h else r.get('minutes')} | "
                     f"{r.get('error') or ', '.join(bad)} |")
    ok = sum(1 for r in recs if r["pass"])
    lines.append(f"\n{ok} of {len(recs)} passed. Below n=300 cases no rate is claimed, only these results.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--studio", default="http://127.0.0.1:8795")
    ap.add_argument("--cases", default=str(HERE / "prompts" / "cases.jsonl"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    gates = json.loads((HERE / "gates.json").read_text("utf-8"))
    cases = [json.loads(ln) for ln in Path(a.cases).read_text("utf-8").splitlines() if ln.strip()]
    if a.only:
        keep = set(a.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    out = HERE / "results" / time.strftime("%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    st = Studio(a.studio)
    try:
        info = st.call("GET", "/api/info")
    except Exception as e:
        print(f"FAIL studio not reachable at {a.studio}: {e}")
        return 2
    print(f"studio up ({len(info.get('packs') or [])} packs); {len(cases)} cases -> {out}")
    recs = []
    for c in cases:
        r = run_case(st, c, gates, out)
        print(f"{'PASS' if r['pass'] else 'FAIL'} {c['id']} {r.get('error', '')}")
        recs.append(r)
    (out / "report.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), "utf-8")
    (out / "report.md").write_text(report_md(recs), "utf-8")
    print(report_md(recs))
    return 0 if recs and all(r["pass"] for r in recs) else 1


if __name__ == "__main__":
    sys.exit(main())
