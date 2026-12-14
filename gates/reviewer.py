"""Reviewer agent in SHADOW mode, human verdicts, agreement and rule proposals.

- shadow: the model reviews a gate from the rule pre-check plus masked file excerpts and returns
  {verdict pass|fail|needs_info, findings [{check, severity, evidence}]}. The verdict is stored in
  STORE/gates/shadow.jsonl and never shown to authors (the CLI prints only that it was stored).
- human: the human verdict and comments go to STORE/gates/human.jsonl. The human decides.
- agreement: pairs each human verdict with the shadow verdict made for the same project and gate,
  reports n, agreement rate and Cohen's kappa, and says "not enough cases" below MIN_CASES. Per
  check it measures the precision of the model's fail flags against the human (the human's own
  failing checks when given, else a human verdict of fail / needs_info) and the per-check kappa. A
  model check is promoted from "shadow" to "advisory" only at >= 90% precision over >= 30 flagged
  cases. Model checks never block: only rule checks (evaluate.py) decide a gate.
- proposals: a normalized phrase that recurs in human comments PROPOSE_AT times or more becomes a
  draft check (confirmed false) in STORE/gates/proposals.json, for Jian Hong to accept or drop.

Company content goes only to an intranet model (docs/LANES.md security line): the shadow call runs
only when the configured provider is in GATES_MODEL_PROVIDERS (default: ascend).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import unicodedata
from collections import Counter, defaultdict
from datetime import date

from . import DRAFT_NOTE, HERE, append_jsonl, gates_dir, now_iso, read_jsonl
from . import catalog as C
from . import evaluate as E
from . import ontology as O

VERDICTS = ("pass", "fail", "needs_info")
HUMAN_VERDICTS = ("pass", "conditional", "fail", "needs_info")   # conditional (带条件通过) counts as pass
MIN_CASES = 30
ADVISORY_PRECISION = 0.9     # a model check becomes "advisory" at >= 90% precision over >= MIN_CASES flags
PROPOSE_AT = 3
EXCERPT_LINES, EXCERPT_CHARS, TOTAL_CHARS = 200, 6000, 30000
SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "findings": {"type": "array", "items": {
            "type": "object",
            "properties": {"check": {"type": "string"}, "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                           "evidence": {"type": "string"}},
            "required": ["check", "severity", "evidence"]}},
    },
    "required": ["verdict", "findings"],
}


class GateModelError(RuntimeError):
    """No model, or a model not cleared for company content. Safe to show."""


def allowed_providers() -> tuple[str, ...]:
    v = os.environ.get("GATES_MODEL_PROVIDERS") or "ascend"
    return tuple(x.strip().lower() for x in v.split(",") if x.strip())


def provider_name() -> str:
    from deck_engine.studio import provider
    return provider.destination()     # an overridden base URL is `custom`, whatever key names the provider


def model_ready() -> tuple[bool, str]:
    from deck_engine.studio import model
    if not model.available():
        return False, "no model key: the shadow reviewer needs the intranet model (ASCEND_API_KEY)"
    p = provider_name()
    if p not in allowed_providers():
        return False, (f"provider '{p}' is not cleared for company content; set ASCEND_API_KEY "
                       f"(or list it in GATES_MODEL_PROVIDERS if it is an intranet model)")
    return True, p


# ------------------------------------------------------------------ prompt pack

def prompt_pack(gate: dict) -> str:
    """The system prompt for one gate: the shared template plus this gate's checks."""
    tpl = (HERE / "reviewer.md").read_text(encoding="utf-8")
    checks = "\n".join(f"- {c['id']} ({c['kind']}): {c.get('label') or ''} [source: {c['source']}]" for c in gate["checks"])
    return tpl.format(gate=gate["id"], name_zh=gate["name_zh"], stage=gate["stage"], checks=checks)


def _excerpts(project: str, gate: dict) -> str:
    recs = C.records(project)
    parts, total = [], 0
    for a in gate["required_artifacts"]:
        usable, _ = C.for_artifact(recs, a)
        if not usable:
            parts.append(f"## {a}: not received")
            continue
        r = usable[0]
        lines = C.text_lines(r)
        if lines is None:
            parts.append(f"## {a}: {r.get('file')} (text could not be read)")
            continue
        body, n = [], 0
        for i, ln in enumerate(lines[:EXCERPT_LINES], 1):
            if not ln.strip():
                continue
            s = f"L{i}: {ln[:300]}"
            if n + len(s) > EXCERPT_CHARS or total + n + len(s) > TOTAL_CHARS:
                body.append("(cut here)")
                break
            body.append(s)
            n += len(s) + 1
        total += n
        parts.append(f"## {a}: {r.get('file')} [catalog {r.get('id')}]\n" + "\n".join(body))
    return "\n\n".join(parts)


def user_message(res: dict, project: str, gate: dict) -> str:
    pre = [{"check": x["id"], "status": x["status"], "reason": x["reason"],
            "where": [f"{q.get('file')}:{q.get('line')}" for q in x["citations"] if q.get("file")]} for x in res["checks"]]
    return ("# Rule pre-check\n" + json.dumps(pre, ensure_ascii=False, indent=1)
            + "\n\n# Files (masked)\n" + _excerpts(project, gate))


def _clean(reply: dict) -> dict:
    v = reply.get("verdict")
    if v not in VERDICTS:
        from deck_engine.studio.model import ModelError
        raise ModelError(f"verdict must be one of {VERDICTS}, got {v!r}")
    out = []
    for f in reply.get("findings") or []:
        if not isinstance(f, dict):
            continue
        sev = f.get("severity") if f.get("severity") in ("high", "medium", "low") else "medium"
        out.append({"check": str(f.get("check") or "other")[:80], "severity": sev, "evidence": str(f.get("evidence") or "")[:600]})
    return {"verdict": v, "findings": out}


def shadow(project: str, gate_id: str, *, today: date | None = None, onto: dict | None = None) -> dict:
    """Run the reviewer agent and store its verdict. Raises GateModelError when no cleared model."""
    ok, why = model_ready()
    if not ok:
        raise GateModelError(why)
    from deck_engine.studio import model
    onto = onto or O.load()
    g = O.gate(onto, gate_id)
    res = E.evaluate(project, g["id"], onto=onto, today=today)
    try:
        text, usage = model.ask(prompt_pack(g), user_message(res, project, g), model="review", schema=SCHEMA, max_tokens=4000)
        reply = _clean(model.json_from(text))
    except model.ModelError as e:
        raise GateModelError(f"reviewer model: {e}") from None
    rec = {"id": secrets.token_hex(6), "time": now_iso(), "project": project, "gate": g["id"], **reply,
           "precheck": res["counts"], "provider": why, "draft": res["draft"]}
    append_jsonl(gates_dir() / "shadow.jsonl", rec)
    return rec


# ------------------------------------------------------------------ human verdicts

def human(project: str, gate_id: str, verdict: str, comment: str = "", by: str | None = None,
          onto: dict | None = None, checks: list[str] | None = None) -> dict:
    """Store a human verdict. `checks`: the check ids the human found failing (optional); when given,
    per-check precision uses them, else the gate verdict stands for every check."""
    if verdict not in HUMAN_VERDICTS:
        raise ValueError(f"verdict must be one of {HUMAN_VERDICTS}")
    g = O.gate(onto or O.load(), gate_id)
    known = {c["id"] for c in g["checks"]}
    bad = [c for c in checks or [] if c not in known]
    if bad:
        raise ValueError(f"unknown checks for {g['id']}: {', '.join(bad)}")
    rec = {"id": secrets.token_hex(6), "time": now_iso(), "project": project, "gate": g["id"], "verdict": verdict,
           "comment": (comment or "").strip(), "by": by}
    if checks is not None:
        rec["checks"] = sorted(set(checks))
    append_jsonl(gates_dir() / "human.jsonl", rec)
    write_proposals()
    return rec


def latest_human(project: str, gate_id: str) -> dict | None:
    hs = [r for r in read_jsonl(gates_dir() / "human.jsonl") if r.get("project") == project and r.get("gate") == gate_id]
    return hs[-1] if hs else None


# ------------------------------------------------------------------ agreement

def _as3(v: str) -> str:
    return "pass" if v == "conditional" else v


def pairs() -> list[tuple[dict, dict]]:
    """(human, shadow) per case: each human verdict with the newest unused shadow verdict for the same
    project and gate made before it (or, if none, the first one after it)."""
    shadows = defaultdict(list)
    for s in read_jsonl(gates_dir() / "shadow.jsonl"):
        if s.get("verdict") in VERDICTS:
            shadows[(s.get("project"), s.get("gate"))].append(s)
    used, out = set(), []
    for h in read_jsonl(gates_dir() / "human.jsonl"):
        if h.get("verdict") not in HUMAN_VERDICTS:
            continue
        cand = [s for s in shadows.get((h.get("project"), h.get("gate")), []) if s["id"] not in used]
        if not cand:
            continue
        before = [s for s in cand if s.get("time", "") <= h.get("time", "")]
        s = before[-1] if before else cand[0]
        used.add(s["id"])
        out.append((h, s))
    return out


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if not n:
        return 0.0
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    if pe >= 1:
        return 1.0 if po == 1 else 0.0
    return (po - pe) / (1 - pe)


FLAG_SEVERITY = ("high", "medium")


def flagged(shadow_rec: dict) -> set[str]:
    """Checks the model flags as failing in one shadow verdict (high or medium findings)."""
    return {f["check"] for f in shadow_rec.get("findings") or [] if f.get("severity") in FLAG_SEVERITY and f.get("check") != "other"}


def human_fails(h: dict, check: str) -> bool:
    """Truth for one check: the human's own failing-check list when given, else the gate verdict."""
    if isinstance(h.get("checks"), list):
        return check in h["checks"]
    return _as3(h["verdict"]) in ("fail", "needs_info")


def per_check(ps: list[tuple[dict, dict]]) -> list[dict]:
    """Per check: how often the model flagged it, the precision of those flags against the human,
    kappa (flag vs human fail) over every paired case of that gate, and the promotion status."""
    ids = sorted({c for _, s in ps for c in flagged(s)} | {c for h, _ in ps for c in h.get("checks") or []})
    out = []
    for cid in ids:
        cases = [(h, s) for h, s in ps if cid.split(".")[0] == (h.get("gate") or "").lower()
                 or cid in flagged(s) or cid in (h.get("checks") or [])]
        model = [cid in flagged(s) for _, s in cases]
        truth = [human_fails(h, cid) for h, _ in cases]
        nflag = sum(model)
        tp = sum(1 for m, t in zip(model, truth) if m and t)
        enough = nflag >= MIN_CASES
        prec = round(tp / nflag, 3) if enough else None
        k = round(kappa([str(x) for x in truth], [str(x) for x in model]), 3) if len(cases) >= MIN_CASES else None
        status = "advisory" if enough and prec is not None and prec >= ADVISORY_PRECISION else "shadow"
        out.append({"check": cid, "cases": len(cases), "flagged": nflag, "precision": prec, "kappa": k, "status": status,
                    "can_block": False,
                    "message": (f"{tp} of {nflag} flags confirmed by the human" if enough
                                else f"not enough cases: {nflag} flags, need {MIN_CASES}")})
    return out


def agreement() -> dict:
    ps = pairs()
    hum = [_as3(h["verdict"]) for h, _ in ps]
    mod = [s["verdict"] for _, s in ps]
    n = len(ps)
    out = {"n": n, "min_cases": MIN_CASES, "enough": n >= MIN_CASES,
           "humans": len(read_jsonl(gates_dir() / "human.jsonl")), "shadows": len(read_jsonl(gates_dir() / "shadow.jsonl"))}
    out["checks"] = per_check(ps)
    out["rule"] = (f"a model check is advisory only at >= {ADVISORY_PRECISION:.0%} precision over >= {MIN_CASES} flags; "
                   "model checks never block, only rule checks decide a gate")
    if n < MIN_CASES:
        out.update(agreement=None, kappa=None, message=f"not enough cases: {n} paired, need {MIN_CASES} before any accuracy claim")
        return out
    agree = sum(x == y for x, y in zip(hum, mod))
    conf = {h: {m: sum(1 for x, y in zip(hum, mod) if x == h and y == m) for m in VERDICTS} for h in VERDICTS}
    out.update(agreement=round(agree / n, 3), kappa=round(kappa(hum, mod), 3), confusion=conf,
               message=f"{agree} of {n} cases agree; kappa {kappa(hum, mod):.2f} (human rows, model columns)")
    return out


# ------------------------------------------------------------------ proposals

SPLIT = re.compile(r"[\n。；;，,.!?！？、]+")
PUNCT = re.compile(r"[\s\"'`()\[\]{}<>:：（）【】《》\u201c\u201d\u2018\u2019\-_/\\|*#~]+")


def normalize(phrase: str) -> str:
    s = unicodedata.normalize("NFKC", phrase or "").lower()
    s = PUNCT.sub("", s)
    return re.sub(r"\d+", "#", s)


def phrases(comment: str) -> list[str]:
    out = []
    for part in SPLIT.split(comment or ""):
        n = normalize(part)
        if len(n) >= 3 and n not in out:
            out.append(n)
    return out


def proposals(min_count: int = PROPOSE_AT) -> list[dict]:
    seen: dict[str, dict] = {}
    for h in read_jsonl(gates_dir() / "human.jsonl"):
        raw = {normalize(p): p.strip() for p in SPLIT.split(h.get("comment") or "")}
        for n in phrases(h.get("comment") or ""):
            e = seen.setdefault(n, {"count": 0, "gates": Counter(), "projects": set(), "example": raw.get(n, n)})
            e["count"] += 1
            e["gates"][h.get("gate")] += 1
            e["projects"].add(h.get("project"))
    out = []
    for n, e in sorted(seen.items(), key=lambda kv: -kv[1]["count"]):
        if e["count"] < min_count:
            continue
        gate = e["gates"].most_common(1)[0][0]
        out.append({"id": f"proposed.{hashlib.sha256(n.encode()).hexdigest()[:8]}", "gate": gate, "kind": "human_confirmed",
                    "params": {"key": e["example"]}, "label": e["example"],
                    "source": f"human review comments: {e['count']} times, gates {dict(e['gates'])}, "
                              f"{len(e['projects'])} projects",
                    "confirmed": False, "count": e["count"], "normalized": n,
                    "note": "draft proposal: turn into a real rule (field_present etc.) or drop"})
    return out


def write_proposals() -> list[dict]:
    ps = proposals()
    (gates_dir() / "proposals.json").write_text(json.dumps({"note": DRAFT_NOTE, "proposals": ps}, ensure_ascii=False, indent=1),
                                                 encoding="utf-8")
    return ps
