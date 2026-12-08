"""Rule pre-check of one gate for one project: read the intake catalog, run every check, return
pass | fail | unknown per check with citations (catalog id, file, line) and a missing list (what,
which template). Unknown is never reported as pass: a gate passes only when every check passes.

Results can be appended to STORE/gates/results.jsonl (the history the boss summary reads to age
blockers)."""
from __future__ import annotations

import re
from datetime import date, datetime

from . import DRAFT_NOTE, append_jsonl, gates_dir, now_iso, read_jsonl
from . import catalog as C
from . import ontology as O

PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"

DATE_RX = (
    (re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?"), "ymd"),
    (re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)"), "dmy"),   # day first (SG / MY habit)
)


def parse_date(s: str) -> date | None:
    best = None
    for rx, order in DATE_RX:
        m = rx.search(s)
        if not m:
            continue
        a, b, c = (int(x) for x in m.groups())
        y, mo, d = (a, b, c) if order == "ymd" else (c, b, a)
        try:
            v = date(y, mo, d)
        except ValueError:
            continue
        if best is None or m.start() < best[0]:
            best = (m.start(), v)
    return best[1] if best else None


def parse_number(s: str) -> float | None:
    try:
        return float(s.replace(",", "").strip())
    except (ValueError, AttributeError):
        return None


def _missing(onto: dict, kind: str, artifact: str | None, what: str, check: str) -> dict:
    a = (onto.get("artifacts") or {}).get(artifact or "", {})
    return {"kind": kind, "artifact": artifact, "zh": a.get("zh"), "what": what,
            "template": a.get("template"), "check": check}


class Ctx:
    def __init__(self, onto: dict, project: str, recs: list[dict], today: date):
        self.onto, self.project, self.recs, self.today = onto, project, recs, today
        self._lines: dict[str, list[str] | None] = {}

    def newest(self, artifact: str) -> tuple[dict | None, list[dict]]:
        usable, asking = C.for_artifact(self.recs, artifact)
        return (usable[0] if usable else None), asking

    def lines(self, rec: dict) -> list[str] | None:
        k = rec.get("id")
        if k not in self._lines:
            self._lines[k] = C.text_lines(rec)
        return self._lines[k]


def _absent(ctx: Ctx, artifact: str, cid: str, asking: list[dict], status: str) -> dict:
    if asking:
        r = asking[0]
        return {"status": UNKNOWN, "reason": f"intake is not sure what '{r.get('file')}' is: {r.get('ask') or 'status ask'}",
                "citations": [C.cite(r)], "missing": []}
    return {"status": status, "reason": f"no {artifact} for this project in the intake catalog",
            "citations": [], "missing": [_missing(ctx.onto, "artifact", artifact, f"{artifact} not received", cid)]}


def check_artifact_present(c: dict, ctx: Ctx) -> dict:
    a = c["params"]["artifact"]
    rec, asking = ctx.newest(a)
    if rec:
        return {"status": PASS, "reason": f"{a} on file ({rec.get('status')})", "citations": [C.cite(rec)], "missing": []}
    return _absent(ctx, a, c["id"], asking, FAIL)


def check_artifact_fresh(c: dict, ctx: Ctx) -> dict:
    a, days = c["params"]["artifact"], c["params"]["days"]
    rec, asking = ctx.newest(a)
    if not rec:
        return _absent(ctx, a, c["id"], asking, UNKNOWN)
    d = C.received_date(rec)
    if d is None:
        return {"status": UNKNOWN, "reason": "catalog record has no readable received date", "citations": [C.cite(rec)], "missing": []}
    age = (ctx.today - d).days
    if age <= days:
        return {"status": PASS, "reason": f"received {d.isoformat()}, {age} days old (limit {days})", "citations": [C.cite(rec)], "missing": []}
    return {"status": FAIL, "reason": f"received {d.isoformat()}, {age} days old (limit {days})", "citations": [C.cite(rec)],
            "missing": [_missing(ctx.onto, "update", a, f"newer {a} (last one {age} days old, limit {days})", c["id"])]}


def check_field_present(c: dict, ctx: Ctx) -> dict:
    p = c["params"]
    rx = re.compile(p["pattern"], re.I)
    arts = O._artifacts_of(p["artifact"])
    unread, searched, asked = [], [], []
    for a in arts:
        rec, asking = ctx.newest(a)
        if not rec:
            asked += asking
            continue
        lines = ctx.lines(rec)
        if lines is None:
            unread.append(rec)
            continue
        searched.append(rec)
        for i, ln in enumerate(lines, 1):
            if rx.search(ln):
                return {"status": PASS, "reason": f"{p.get('label') or 'field'} found in {a}",
                        "citations": [C.cite(rec, i, ln)], "missing": []}
    label = p.get("label") or p["pattern"]
    if unread:
        return {"status": UNKNOWN, "reason": f"text of {', '.join(str(r.get('file')) for r in unread)} could not be read",
                "citations": [C.cite(r) for r in unread], "missing": []}
    if not searched:
        if asked:
            return _absent(ctx, arts[0], c["id"], asked, UNKNOWN)
        return {"status": UNKNOWN, "reason": f"no {' or '.join(arts)} on file to search",
                "citations": [], "missing": [_missing(ctx.onto, "artifact", arts[0], f"{arts[0]} not received", c["id"])]}
    return {"status": FAIL, "reason": f"'{label}' not found in {', '.join(str(r.get('file')) for r in searched)}",
            "citations": [C.cite(r) for r in searched],
            "missing": [_missing(ctx.onto, "field", searched[0].get("artifact"), label, c["id"])]}


def _first(ctx: Ctx, side: dict, need_date: bool = False):
    """(record, line no, line text, match) of the first line matching side['pattern'] in the newest
    record of side['artifact']; or (record or None, None, reason, None)."""
    a = side["artifact"]
    rec, asking = ctx.newest(a)
    if not rec:
        return None, None, (f"intake is not sure what '{asking[0].get('file')}' is" if asking else f"no {a} on file"), None
    lines = ctx.lines(rec)
    if lines is None:
        return rec, None, f"text of {rec.get('file')} could not be read", None
    rx = re.compile(side["pattern"], re.I)
    for i, ln in enumerate(lines, 1):
        m = rx.search(ln)
        if m and (not need_date or parse_date(ln[m.end():]) or parse_date(ln)):
            return rec, i, ln, m
    return rec, None, f"'{side.get('label') or side['pattern']}' not found in {rec.get('file')}", None


def check_numbers_match(c: dict, ctx: Ctx) -> dict:
    p = c["params"]
    vals, cites = [], []
    for side in (p["a"], p["b"]):
        rec, i, ln, m = _first(ctx, side)
        if m is None:
            miss = [] if rec else [_missing(ctx.onto, "artifact", side["artifact"], f"{side['artifact']} not received", c["id"])]
            return {"status": UNKNOWN, "reason": ln, "citations": [C.cite(rec)] if rec else [], "missing": miss}
        v = parse_number(m.group(1))
        if v is None:
            return {"status": UNKNOWN, "reason": f"'{m.group(1)}' is not a number", "citations": [C.cite(rec, i, ln)], "missing": []}
        vals.append(v)
        cites.append(C.cite(rec, i, ln))
    a, b = vals
    tol = float(p.get("tolerance", 0))
    ok = abs(a - b) <= tol * max(abs(a), abs(b)) + 1e-9
    what = p.get("label") or "totals"
    reason = f"{what}: {p['a']['artifact']} {a:g} vs {p['b']['artifact']} {b:g} (tolerance {tol:g})"
    if ok:
        return {"status": PASS, "reason": reason, "citations": cites, "missing": []}
    return {"status": FAIL, "reason": reason, "citations": cites,
            "missing": [_missing(ctx.onto, "field", p["b"]["artifact"], f"{what} to agree ({a:g} vs {b:g})", c["id"])]}


def check_dates_ordered(c: dict, ctx: Ctx) -> dict:
    found = []
    for s in c["params"]["steps"]:
        rec, i, ln, m = _first(ctx, s, need_date=True)
        if m is None:
            miss = [] if rec else [_missing(ctx.onto, "artifact", s["artifact"], f"{s['artifact']} not received", c["id"])]
            return {"status": UNKNOWN, "reason": f"{s.get('label')}: {ln} (with a date)", "citations": [C.cite(rec)] if rec else [],
                    "missing": miss}
        d = parse_date(ln[m.end():]) or parse_date(ln)
        found.append((s.get("label") or s["pattern"], d, C.cite(rec, i, ln)))
    cites = [f[2] for f in found]
    for (la, da, ca), (lb, db, cb) in zip(found, found[1:]):
        if db < da:
            return {"status": FAIL, "reason": f"{lb} {db.isoformat()} is before {la} {da.isoformat()}", "citations": [ca, cb],
                    "missing": [_missing(ctx.onto, "field", None, f"dates in order: {la} before {lb}", c["id"])]}
    return {"status": PASS, "reason": ", ".join(f"{l} {d.isoformat()}" for l, d, _ in found), "citations": cites, "missing": []}


def confirmations(project: str) -> dict[str, dict]:
    """Latest human confirmation per key for a project (STORE/gates/confirm.jsonl)."""
    out = {}
    for r in read_jsonl(gates_dir() / "confirm.jsonl"):
        if r.get("project") == project and isinstance(r.get("key"), str):
            out[r["key"].strip().lower()] = r
    return out


def confirm(project: str, key: str, ok: bool = True, by: str | None = None, note: str | None = None) -> dict:
    rec = {"time": now_iso(), "project": project, "key": key.strip(), "ok": bool(ok), "by": by, "note": note}
    append_jsonl(gates_dir() / "confirm.jsonl", rec)
    return rec


def check_human_confirmed(c: dict, ctx: Ctx) -> dict:
    key = c["params"]["key"]
    r = confirmations(ctx.project).get(key.strip().lower())
    cite = {"confirm": key, "time": (r or {}).get("time"), "by": (r or {}).get("by")}
    if r and r.get("ok"):
        return {"status": PASS, "reason": f"confirmed by {r.get('by') or 'a person'} at {r.get('time')}", "citations": [cite], "missing": []}
    if r:
        return {"status": FAIL, "reason": f"a person said no: {r.get('note') or key}", "citations": [cite],
                "missing": [_missing(ctx.onto, "confirmation", None, key, c["id"])]}
    return {"status": UNKNOWN, "reason": "nobody has confirmed this yet",
            "citations": [], "missing": [_missing(ctx.onto, "confirmation", None, key, c["id"])]}


RUN = {"artifact_present": check_artifact_present, "artifact_fresh": check_artifact_fresh,
       "field_present": check_field_present, "numbers_match": check_numbers_match,
       "dates_ordered": check_dates_ordered, "human_confirmed": check_human_confirmed}


def evaluate(project: str, gate_id: str, *, onto: dict | None = None, today: date | None = None,
             record: bool = False) -> dict:
    onto = onto or O.load()
    g = O.gate(onto, gate_id)
    ctx = Ctx(onto, project, C.records(project), today or datetime.now().date())
    checks, missing, seen = [], [], set()
    for c in g["checks"]:
        try:
            r = RUN[c["kind"]](c, ctx)
        except Exception as e:     # a broken rule is unknown, never pass
            r = {"status": UNKNOWN, "reason": f"check error ({type(e).__name__}: {e})", "citations": [], "missing": []}
        for m in r.pop("missing", []):
            k = (m["kind"], m.get("artifact"), m["what"]) if m["kind"] != "artifact" else ("artifact", m.get("artifact"))
            if k not in seen:
                seen.add(k)
                missing.append(m)
        checks.append({"id": c["id"], "kind": c["kind"], "label": c.get("label") or c["id"], **r,
                       "source": c["source"], "confirmed": c["confirmed"]})
    counts = {s: sum(1 for x in checks if x["status"] == s) for s in (PASS, FAIL, UNKNOWN)}
    status = PASS if counts[PASS] == len(checks) else FAIL if counts[FAIL] else UNKNOWN
    draft = O.is_draft(onto, g)
    res = {"project": project, "gate": g["id"], "name_zh": g["name_zh"], "stage": g["stage"], "time": now_iso(),
           "today": ctx.today.isoformat(), "status": status, "counts": counts, "checks": checks, "missing": missing,
           "files": len(ctx.recs), "draft": draft, "note": DRAFT_NOTE if draft else ""}
    if record:
        append_jsonl(gates_dir() / "results.jsonl",
                     {"time": res["time"], "today": res["today"], "project": project, "gate": g["id"], "status": status,
                      "counts": counts, "checks": {x["id"]: x["status"] for x in checks}, "draft": draft})
    return res


def history(project: str | None = None, gate_id: str | None = None) -> list[dict]:
    return [r for r in read_jsonl(gates_dir() / "results.jsonl")
            if (project is None or r.get("project") == project) and (gate_id is None or r.get("gate") == gate_id)]


def text_report(res: dict) -> str:
    """Plain text for the terminal: one line per check, then what is missing."""
    mark = {PASS: "PASS", FAIL: "FAIL", UNKNOWN: "UNKN"}
    out = []
    if res.get("draft"):
        out.append(res["note"])
    c = res["counts"]
    out.append(f"{res['project']} / {res['gate']} {res['name_zh']}: {res['status'].upper()}  "
               f"(pass {c['pass']}, fail {c['fail']}, unknown {c['unknown']}; {res['files']} files in catalog)")
    for x in res["checks"]:
        cites = "; ".join(f"{q.get('file') or q.get('confirm')}" + (f":{q['line']}" if q.get("line") else "")
                          + (f" [{q['catalog_id']}]" if q.get("catalog_id") else "") for q in x["citations"])
        out.append(f"  {mark[x['status']]}  {x['id']}: {x['label']}. {x['reason']}" + (f"  <{cites}>" if cites else ""))
        out.append(f"        source: {x['source']}{'' if x['confirmed'] else ' (draft)'}")
    if res["missing"]:
        out.append("Missing:")
        for m in res["missing"]:
            out.append(f"  - {m['what']}" + (f" ({m['zh']})" if m.get("zh") else "")
                       + (f"; template: {m['template']}" if m.get("template") else ""))
    return "\n".join(out)
