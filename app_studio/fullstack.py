"""Full-stack builds in the studio: a model writes app.json, the studio does the rest.

Writers, in order (writer() says which, and the UI shows it; a fallback is never silent):
- cursor: a Cursor cloud agent (CURSOR_API_KEY), unchanged: the agent keeps the context between runs.
- model:  no Cursor key (or Cursor did not answer earlier), but the shared studio provider has one
          (deck_engine/studio/model.py: ASCEND_API_KEY for colleagues, OpenVault, DeepSeek, Qwen, a custom endpoint).
          The SAME prompt pack goes through model.ask; each call is stateless, so every repair round sends the
          pack, the last app.json and the repair lines (what a fresh Cursor agent gets).
- rules:  neither: floor.py.

write:  the prompt pack (pack.prompt: rules, spec reference, the kind's guide and template, the user's tables
        masked) goes to the Cursor agent that read the files in the understand step (a follow-up run, or a new
        agent with the whole pack when that one is gone), or to the model. The reply is {"spec", "notes", "gaps"}
        (read by jsonfix, so a fence, prose or a <think> block round it does no harm). The studio
        assembles the app (stack.assemble: app.db from every row, the fixed server and UI), governs it
        (stack.govern: spec, data, SQL accuracy, reconciles, API round trip, every screen in headless Chrome)
        and sends the repair lines back for DECK_STUDIO_REPAIRS rounds, keeping the best candidate.
revise: a change in words on the current app.json, with the same checks and repairs.
floor:  with no writer, or when the writer does not answer or returns no spec, floor.py writes the spec by rules
        (the reason is a stage line and a gap).

Each candidate is built in its own folder under the version (try-N/app, try-N/_check); the one kept becomes
app/ and _check/, the others are deleted.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from deck_engine.studio import lessons

from deck_engine.studio import build, jsonfix, model

from . import cursor, floor, pack, stack, template, ready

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


SYSTEM = ("You are the app designer inside App Studio. Follow the prompt pack in the user message exactly and reply with "
          "ONE JSON object and nothing else (no prose, no code fence): {\"spec\": {...app.json...}, \"notes\": \"one line\", "
          "\"gaps\": [...]}. Do not create or edit files.")
SCHEMA = {"type": "object", "required": ["spec"],
          "properties": {"spec": {"type": "object"}, "notes": {"type": "string"},
                         "gaps": {"type": "array", "items": {"type": "string"}}}}
MAX_TOKENS = 32000


def model_label() -> str:
    """'Ascend Model Plaza model (deepseek-v4.1-flash)', 'OpenVault model (reason)': which provider writes."""
    i = model.info()
    return f"{i['provider_label']} model ({i['llm_model'] or i['model'] or 'default'})"


def writer(o: dict | None = None) -> dict:
    """Who writes app.json: {"by": cursor|model|rules, "label", "why"}. why says what was passed over, if anything."""
    off = (o or {}).get("cursor_off") or ""
    if cursor.available() and not off:
        return {"by": "cursor", "label": "Cursor agent", "why": ""}
    why = f"Cursor did not answer earlier ({off})" if cursor.available() else ""
    if model.available():
        return {"by": "model", "label": model_label(), "why": why}
    return {"by": "rules", "label": "rules floor", "why": why or "no Cursor key and no model key"}


class Session:
    """One writer's conversation: Cursor follow-ups on its agent, or stateless model calls with the full context."""

    def __init__(self, w: dict, agent: str | None, progress=None):
        self.w, self.agent, self.progress, self.usage = w, agent, progress, []
        self.route = "fast"

    def ask(self, text: str, fresh: str | None = None) -> str:
        if self.w["by"] == "cursor":
            self.agent, reply = cursor.ask(text, self.agent, progress=self.progress, fresh=fresh)
            self.usage = [{"model": "cursor", "agent": self.agent}]
            return reply
        from deck_engine.studio import harness
        with harness.route(self.route):     # first answer and round 1 on the fast model, later rounds strong
            reply, u = model.ask(SYSTEM, fresh or text, max_tokens=MAX_TOKENS, schema=SCHEMA)
        self.usage.append(u)
        return reply


ERRORS = (cursor.CursorError, model.ModelError)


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
        j = jsonfix.json_from(reply)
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
    stage("write", "done", f"{len(spec['tables'])} table(s), {len(spec['screens'])} screen(s), by rules ({why})")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return {"spec": spec, "issues": best["issues"], "report": best["report"], "by": "rules", "agent": agent,
            "gaps": (gaps or []) + ([] if why.startswith("no ") else [why]), "notes": "", "rounds": 0, "usage": [],
            "writer": "rules floor"}


def _line(rep: dict) -> str:
    rows = ", ".join(f"{t['table']} {t['rows']}/{t['of']}" for t in (rep.get("data") or {}).get("tables", []) if t.get("of") is not None)
    base = "every check passed" if not rep["fails"] else f"{rep['fails']} problem(s): marked draft"
    return f"{base}; {rep['warns']} warning(s)" + (f"; rows {rows}" if rows else "")


TARGET = int(__import__("os").environ.get("DECK_STUDIO_APP_TARGET", "90"))


def _below(c: dict) -> bool:
    """Repair until no fail AND the score reaches the target: warnings are problems too (a partition that does
    not add up, a grain left blank). The harness rule: score until good, not until it merely passes."""
    return _fails(c) > 0 or c["report"]["score"] < TARGET


def _repair(best: dict, o: dict, out: Path, docs, qa, ses: Session, stage, fresh_base: str) -> tuple[dict, int]:
    rounds = 0
    while _below(best) and rounds < build.REPAIRS:
        rounds += 1
        lines = stack.repair_lines(best["issues"], 40)
        ses.route = "strong" if rounds >= 2 else "fast"   # escalate when the fast model's own repair did not do it
        stage("check", "running", f"repair round {rounds}: {_fails(best)} problem(s) sent back to the {ses.w['label']}")
        text = REPAIR.replace("LINES", "\n".join(f"- {x}" for x in lines))
        fresh = fresh_base + "\n\n## Your last app.json\n" + json.dumps(best["spec"], ensure_ascii=False) + "\n\n" + text
        try:
            reply = ses.ask(text, fresh=fresh)
        except ERRORS as e:
            stage("check", "running", f"repair stopped: {e}")
            break
        spec, _n, _g = parse(reply)
        if not spec:
            continue
        cand = make(spec, o, out / f"try-{rounds}", docs, qa)
        if (_fails(cand), -cand["report"]["score"]) <= (_fails(best), -best["report"]["score"]):
            best = cand
    return best, rounds


def _start_line(w: dict, doing: str) -> str:
    if w["by"] == "cursor":
        return f"Cursor is {doing} (a cloud agent; this takes a few minutes)"
    return f"the {w['label']} is {doing}" + (f"; {w['why']}" if w["why"] else "")


def _result(best: dict, w: dict, ses: Session, gaps, notes, rounds) -> dict:
    return {"spec": best["spec"], "issues": best["issues"], "report": best["report"], "by": w["by"], "agent": ses.agent,
            "gaps": gaps, "notes": notes, "rounds": rounds, "usage": ses.usage, "writer": w["label"]}


def write(o: dict, agent: str | None, out: Path, stage=None, progress=None) -> dict:
    """Build the app into out/ (app/, _check/, shot.png). Returns {spec, issues, report, by, agent, gaps, notes,
    rounds, usage, writer}."""
    stage = stage or (lambda *a, **k: None)
    docs, qa = inputs(o)
    w = writer(o)
    if w["by"] == "rules":
        rid = None if o["sets"] or o.get("files") else ready.match(brief(o))
        if rid:                      # nothing but words that ask for a known app: the ready one, not an empty page
            spec, rows = ready.build(rid, o.get("lang") or "en")
            sets = ready.sets(rows)
            stage("write", "done", f"the ready-made app: {spec['app']['title']}")
            best = make(spec, {**o, "sets": sets, "free": f"amounts in {spec['app'].get('currency') or ''}"}, out / "try-0", docs, qa)
            _keep(best, out)
            stage("check", "done", _line(best["report"]))
            return {"spec": spec, "issues": best["issues"], "report": best["report"], "by": "rules", "agent": agent, "gaps": [], "notes": "", "rounds": 0, "usage": [], "writer": "ready-made"}
        return _floor(o, out, docs, qa, stage, w["why"], agent)
    who = "Cursor" if w["by"] == "cursor" else f"The {w['label']}"
    stage("write", "running", _start_line(w, "designing the app" if w["by"] == "cursor" else "writing app.json"))
    text = pack.prompt(o["kind"], o["sets"], o.get("files") or [], brief(o), o.get("lang"))
    learned = lessons.preamble("app")
    if learned:   # after the pack, so the pack's own opening stays first
        text = f"{text}\n\n{learned}"
    from deck_engine.memory import prompt_for
    from deck_engine.studio.work.memory import papers_ok
    remembered = prompt_for(brief(o), agent="app", budget=500,
                            root=o.get("store") or None, project=str(o.get("project") or ""),
                            papers_ok=papers_ok())
    if remembered:
        text = f"{text}\n\n{remembered}"
    ses = Session(w, agent, progress)
    try:
        reply = ses.ask(text, fresh=text)
    except ERRORS as e:
        return _floor(o, out, docs, qa, stage, f"{who} did not answer ({e})", agent)
    spec, notes, gaps = parse(reply)
    if not spec:
        return _floor(o, out, docs, qa, stage, f"{who} returned no app.json", ses.agent)
    if w["why"]:
        gaps = [w["why"]] + gaps
    stage("write", "done", f"{len(spec.get('screens') or [])} screen(s), {len(spec.get('queries') or {})} queries from the {w['label']}")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    lessons.record("app", best["issues"])   # what the first answer got wrong, for the next run's prompt
    out.mkdir(parents=True, exist_ok=True)
    (out / "first.json").write_text(json.dumps({**best["report"], "fails_first": [
        f"{i.get('rule')}: {str(i.get('msg'))[:160]}" for i in best["issues"] if i.get("severity") == "fail"][:12]},
        ensure_ascii=False, indent=1, default=str), "utf-8")
    best, rounds = _repair(best, o, out, docs, qa, ses, stage, text)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return _result(best, w, ses, gaps, notes, rounds)


def revise(o: dict, agent: str | None, current: dict, instruction: str, out: Path, stage=None, progress=None) -> dict:
    stage = stage or (lambda *a, **k: None)
    w = writer()
    if w["by"] == "rules":
        raise build.BuildError(NEEDS_A_MODEL)
    docs, qa = inputs(o)
    stage("write", "running", _start_line(w, "making the change"))
    text = CHANGE.replace("INSTRUCTION", instruction.strip()).replace("SPEC", json.dumps(current, ensure_ascii=False))
    base = pack.prompt(o["kind"], o["sets"], o.get("files") or [], brief(o), o.get("lang"))
    ses = Session(w, agent, progress)
    try:
        reply = ses.ask(text, fresh=base + "\n\n" + text)
    except ERRORS as e:
        raise build.BuildError(str(e)) from None
    spec, notes, gaps = parse(reply)
    if not spec:
        raise build.BuildError(f"the {w['label']} did not return the changed app.json")
    stage("write", "done", notes or "changed")
    stage("check", "running", "loading every row, running every query and screen")
    best = make(spec, o, out / "try-0", docs, qa)
    best, rounds = _repair(best, o, out, docs, qa, ses, stage, base)
    _keep(best, out)
    stage("check", "done", _line(best["report"]))
    return _result(best, w, ses, gaps, notes, rounds)


NEEDS_A_MODEL = ("changes in words need a model: CURSOR_API_KEY, or any model key in ~/.deck-studio/.env "
                 "(colleagues use ASCEND_API_KEY, the Ascend Model Plaza at models.ascend.huawei.com)")
