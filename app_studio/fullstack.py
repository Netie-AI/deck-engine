"""Full-stack builds in the studio: Cursor writes app.json, the studio does the rest.

write:  the prompt pack (pack.prompt: rules, spec reference, the kind's guide and template, the user's tables
        masked) goes to the Cursor agent that read the files in the understand step (a follow-up run, or a new
        agent with the whole pack when that one is gone). Its reply is {"spec", "notes", "gaps"}. The studio
        assembles the app (stack.assemble: app.db from every row, the fixed server and UI), governs it
        (stack.govern: spec, data, SQL accuracy, reconciles, API round trip, every screen in headless Chrome)
        and sends the repair lines back for DECK_STUDIO_REPAIRS rounds, keeping the best candidate.
revise: a change in words on the current app.json, with the same checks and repairs.
floor:  without a key, or when Cursor does not answer or returns no spec, floor.py writes the spec by rules.

Each candidate is built in its own folder under the version (try-N/app, try-N/_check); the one kept becomes
app/ and _check/, the others are deleted.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from deck_engine.studio import build, model

from . import cursor, floor, pack, stack, template

REPAIR = """The studio built your app.json and checked it on the user's real data. Fix every problem below (fails
first; warnings too where the fix is clear) and reply with the WHOLE corrected spec in the same shape:
{"spec": {...}, "notes": "one line", "gaps": [...]} and nothing else (no prose, no code fence).

LINES"""

CHANGE = """## Change requested
INSTRUCTION

## The app.json as it is now
SPEC

Make the change in the spec and keep every rule of the pack (named SQL queries that read, figures bound with
{{query.column}}, checks that tie breakdowns to totals, no URLs or keys). Reply with the WHOLE changed spec:
{"spec": {...}, "notes": "one line on what changed", "gaps": [...]} and nothing else."""


def inputs(o: dict) -> tuple[list[dict], list[dict]]:
    """(docs, qa) the studio extracts from the user's documents: _docs sections and quiz cards in app.db."""
    files, private = o.get("files") or [], o.get("private") or []
    docs = template.docs(files, [], private) if files else []
    qa = template.qa(files, docs, o.get("kind") or "") if files else []
    return docs, qa


def brief(o: dict) -> str:
    return "\n\n".join(x.strip() for x in (o.get("prompt") or "", o.get("answers") or "") if x and x.strip())


def parse(reply: str) -> tuple[dict | None, str, list[str]]:
    """(spec, notes, gaps) from a reply; spec None when the reply has none."""
    try:
        j = model.json_from(reply)
    except model.ModelError:
        return None, "", []
    if not isinstance(j, dict):
        return None, "", []
    s = j.get("spec") if isinstance(j.get("spec"), dict) else (j if isinstance(j.get("screens"), list) else None)
    return s, str(j.get("notes") or "")[:300], [str(g)[:200] for g in j.get("gaps") or [] if str(g).strip()][:8]


def make(spec: dict, o: dict, where: Path, docs: list[dict], qa: list[dict], browser: bool = True) -> dict:
    """Assemble and govern one candidate in where/app (screenshots in where/_check). {spec, issues, report, dir}."""
    shutil.rmtree(where, ignore_errors=True)
    folder = where / "app"
    sources = [ds.get("label") or ds["name"] for ds in o["sets"]] + [n for n, _t in o.get("files") or []]
    data_issues, data_rep = stack.assemble(spec, o["sets"], folder, docs, qa, o.get("private") or [], sources=sources)
    issues, _res = stack.govern(folder, o["sets"], o.get("free") or "", data_issues,
                                shots=where / "_check" if browser else None, run_browser=browser)
    return {"spec": spec, "issues": issues, "report": stack.report(issues, data_rep), "dir": where}


def _fails(c: dict) -> int:
    return c["report"]["fails"]


def _keep(best: dict, out: Path) -> None:
    """The kept candidate becomes out/app and out/_check; every other try-N folder goes."""
    for name in ("app", "_check"):
        shutil.rmtree(out / name, ignore_errors=True)
        if (best["dir"] / name).is_dir():
            shutil.move(str(best["dir"] / name), str(out / name))
    for d in out.glob("try-*"):
        shutil.rmtree(d, ignore_errors=True)
    shot = sorted((out / "_check").glob("screen-1-*.png")) if (out / "_check").is_dir() else []
    if shot:
        shutil.copy2(shot[0], out / "shot.png")


def _floor(o: dict, out: Path, docs, qa, stage, why: str, agent=None, gaps=None) -> dict:
    stage("write", "running", f"{why}: the app is written by rules from your files")
    spec = floor.spec(o, o["sets"], docs, qa)
    stage("write", "done", f"{len(spec['tables'])} table(s), {len(spec['screens'])} screen(s), by rules")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return {"spec": spec, "issues": best["issues"], "report": best["report"], "by": "rules", "agent": agent,
            "gaps": (gaps or []) + ([why] if why.startswith("Cursor") else []), "notes": "", "rounds": 0, "usage": []}


def _line(rep: dict) -> str:
    rows = ", ".join(f"{t['table']} {t['rows']}/{t['of']}" for t in (rep.get("data") or {}).get("tables", []) if t.get("of") is not None)
    base = "every check passed" if not rep["fails"] else f"{rep['fails']} problem(s): marked draft"
    return f"{base}; {rep['warns']} warning(s)" + (f"; rows {rows}" if rows else "")


def _repair(best: dict, o: dict, out: Path, docs, qa, agent: str, stage, progress, fresh_base: str) -> tuple[dict, int, str]:
    rounds = 0
    while _fails(best) and rounds < build.REPAIRS:
        rounds += 1
        lines = stack.repair_lines(best["issues"], 40)
        stage("check", "running", f"repair round {rounds}: {_fails(best)} problem(s) sent back to Cursor")
        text = REPAIR.replace("LINES", "\n".join(f"- {x}" for x in lines))
        fresh = fresh_base + "\n\n## Your last app.json\n" + json.dumps(best["spec"], ensure_ascii=False) + "\n\n" + text
        try:
            agent, reply = cursor.ask(text, agent, progress=progress, fresh=fresh)
        except cursor.CursorError as e:
            stage("check", "running", f"repair stopped: {e}")
            break
        spec, _n, _g = parse(reply)
        if not spec:
            continue
        cand = make(spec, o, out / f"try-{rounds}", docs, qa)
        if _fails(cand) <= _fails(best):
            best = cand
    return best, rounds, agent


def write(o: dict, agent: str | None, out: Path, stage=None, progress=None) -> dict:
    """Build the app into out/ (app/, _check/, shot.png). Returns {spec, issues, report, by, agent, gaps, notes,
    rounds, usage}."""
    stage = stage or (lambda *a, **k: None)
    docs, qa = inputs(o)
    if not cursor.available() or o.get("cursor_off"):
        why = "no Cursor key" if not cursor.available() else f"Cursor did not answer earlier ({o['cursor_off']})"
        return _floor(o, out, docs, qa, stage, why, agent)
    stage("write", "running", "Cursor is designing the app (a cloud agent; this takes a few minutes)")
    text = pack.prompt(o["kind"], o["sets"], o.get("files") or [], brief(o), o.get("lang"))
    try:
        agent, reply = cursor.ask(text, agent, progress=progress, fresh=text)
    except cursor.CursorError as e:
        return _floor(o, out, docs, qa, stage, f"Cursor did not answer ({e})")
    spec, notes, gaps = parse(reply)
    if not spec:
        return _floor(o, out, docs, qa, stage, "Cursor returned no app.json", agent)
    stage("write", "done", f"{len(spec.get('screens') or [])} screen(s), {len(spec.get('queries') or {})} queries from Cursor")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    best, rounds, agent = _repair(best, o, out, docs, qa, agent, stage, progress, text)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return {"spec": best["spec"], "issues": best["issues"], "report": best["report"], "by": "cursor", "agent": agent,
            "gaps": gaps, "notes": notes, "rounds": rounds, "usage": [{"model": "cursor", "agent": agent}]}


def revise(o: dict, agent: str | None, current: dict, instruction: str, out: Path, stage=None, progress=None) -> dict:
    stage = stage or (lambda *a, **k: None)
    if not cursor.available():
        raise build.BuildError("changes in words need a Cursor key (CURSOR_API_KEY)")
    docs, qa = inputs(o)
    stage("write", "running", "Cursor is making the change")
    text = CHANGE.replace("INSTRUCTION", instruction.strip()).replace("SPEC", json.dumps(current, ensure_ascii=False))
    base = pack.prompt(o["kind"], o["sets"], o.get("files") or [], brief(o), o.get("lang"))
    try:
        agent, reply = cursor.ask(text, agent, progress=progress, fresh=base + "\n\n" + text)
    except cursor.CursorError as e:
        raise build.BuildError(str(e)) from None
    spec, notes, gaps = parse(reply)
    if not spec:
        raise build.BuildError("Cursor did not return the changed app.json")
    stage("write", "done", notes or "changed")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    best, rounds, agent = _repair(best, o, out, docs, qa, agent, stage, progress, base)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return {"spec": best["spec"], "issues": best["issues"], "report": best["report"], "by": "cursor", "agent": agent,
            "gaps": gaps, "notes": notes, "rounds": rounds, "usage": [{"model": "cursor", "agent": agent}]}
