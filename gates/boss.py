"""Boss summary: where every project is stuck and what is missing.

Rules only by default. For each project in the intake catalog it evaluates every gate, finds the
gate the project is at (after the furthest gate a human passed; with no human verdicts, the first
gate whose rule pre-check is not all pass, marked as an estimate), counts pass / fail / unknown,
lists the missing artifacts and ages the oldest blocker from the results history.

Outputs: Markdown for WeLink, a deck spec (deck_engine.schema.validate) and a doc spec for a weekly
report, so they go straight into Deck / Doc creation. Every number in them comes from the
evaluation results. With wording=True and a cleared model, the model may rewrite titles only; a
rewrite that changes, adds or drops any number is thrown away (law 8 spirit).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime

from . import DRAFT_NOTE, gates_dir, read_jsonl
from . import catalog as C
from . import evaluate as E
from . import ontology as O
from . import reviewer as R

L = {
    "zh": {"title": "交付评审卡点周报", "project": "项目", "gate": "当前评审点", "basis": "依据", "pass": "通过", "fail": "不通过",
           "unknown": "未知", "missing": "缺失项", "blocker": "最久卡点", "days": "天", "template": "模板", "none": "无",
           "human": "人工结论", "rules": "规则预估", "draft": "草稿：评审点定义、顺序与检查项均未经 Jian Hong 确认；未知不算通过。",
           "periodic": "例行评审", "done": "全部通过", "ask_title": "需要支持", "owner": "项目经理 (待确认)",
           "confirm": "确认评审点定义与检查项 (目前全部为草稿)", "projects": "项目数", "checks": "检查项",
           "source": "来源：intake 目录 (STORE/intake/catalog.jsonl) 与 gates 规则预检，{d}。草稿规则，未确认。",
           "no_projects": "目录中还没有带项目编号的文件", "since": "自", "what": "缺什么", "confirm_item": "需人工确认", "blocker_days": "卡点天数"},
    "en": {"title": "Delivery review blockers", "project": "Project", "gate": "Gate", "basis": "Basis", "pass": "Pass", "fail": "Fail",
           "unknown": "Unknown", "missing": "Missing", "blocker": "Oldest blocker", "days": "days", "template": "Template", "none": "none",
           "human": "human verdict", "rules": "rules estimate", "draft": "DRAFT: gate definitions, order and checks are not confirmed by Jian Hong; unknown never counts as pass.",
           "periodic": "Periodic", "done": "all passed", "ask_title": "Support needed", "owner": "PM (to confirm)",
           "confirm": "Confirm the gate definitions and checks (all draft today)", "projects": "Projects", "checks": "checks",
           "source": "Source: intake catalog (STORE/intake/catalog.jsonl) and gates rule pre-check, {d}. Draft rules, unconfirmed.",
           "no_projects": "no file in the catalog has a project key yet", "since": "since", "what": "What is missing",
           "confirm_item": "a person confirms", "blocker_days": "Days blocked"},
}


def _since(project: str, gate: str, check: str, today: date) -> date:
    """Start of the current run of non-pass results for one check (from results.jsonl)."""
    since = today
    for h in reversed(E.history(project, gate)):
        st = (h.get("checks") or {}).get(check)
        if st is None:
            continue
        if st == E.PASS:
            break
        try:
            since = min(since, date.fromisoformat(h.get("today") or h["time"][:10]))
        except (ValueError, KeyError):
            continue
    return since


def project_row(project: str, onto: dict, today: date, record: bool) -> dict:
    res = {g["id"]: E.evaluate(project, g["id"], onto=onto, today=today, record=record) for g in onto["gates"]}
    seq = [g["id"] for g in onto["gates"] if g["flow"] == "sequence"]
    cleared, basis = -1, "rules"
    for i, gid in enumerate(seq):
        h = R.latest_human(project, gid)
        if h and h["verdict"] in ("pass", "conditional"):
            cleared, basis = i, "human"
    if basis == "human":
        at = seq[cleared + 1] if cleared + 1 < len(seq) else None
    else:
        at = next((gid for gid in seq if res[gid]["status"] != E.PASS), None)
    r = res[at] if at else None
    last = res[seq[-1]]          # all passed: show the last gate's counts
    row = {"project": project, "gate": at, "gate_zh": r["name_zh"] if r else None, "basis": basis,
           "status": r["status"] if r else E.PASS, "counts": (r or last)["counts"],
           "missing": r["missing"] if r else [], "files": len(C.records(project)), "blocker": None,
           "human": R.latest_human(project, at) if at else None,
           "periodic": {g["id"]: {"status": res[g["id"]]["status"], "counts": res[g["id"]]["counts"]}
                        for g in onto["gates"] if g["flow"] == "periodic"}}
    if r:
        worst = None
        for c in r["checks"]:
            if c["status"] == E.PASS:
                continue
            s = _since(project, at, c["id"], today)
            if worst is None or s < worst[0]:
                worst = (s, c)
        if worst:
            s, c = worst
            row["blocker"] = {"check": c["id"], "label": c["label"], "status": c["status"], "reason": c["reason"],
                              "since": s.isoformat(), "days": (today - s).days}
    return row


def summary(*, today: date | None = None, record: bool = True, onto: dict | None = None) -> dict:
    onto = onto or O.load()
    today = today or datetime.now().date()
    projs = sorted(set(C.projects()) | {h.get("project") for h in read_jsonl(gates_dir() / "human.jsonl") if h.get("project")})
    rows = [project_row(p, onto, today, record) for p in projs]
    rows.sort(key=lambda r: (-(r["blocker"] or {}).get("days", -1), r["project"]))
    tot = {k: sum(r["counts"][k] for r in rows) for k in ("pass", "fail", "unknown")}
    return {"today": today.isoformat(), "draft": O.is_draft(onto), "note": DRAFT_NOTE, "projects": len(rows),
            "stuck": sum(1 for r in rows if r["gate"]), "missing": sum(len(r["missing"]) for r in rows),
            "totals": tot, "rows": rows}


# ------------------------------------------------------------------ outputs

def _gate_txt(r: dict, t: dict) -> str:
    if not r["gate"]:
        return t["done"]
    return r["gate_zh"] if r["gate"] in (r["gate_zh"] or "") else f"{r['gate']} {r['gate_zh']}"


def _what(m: dict, t: dict) -> str:
    w = m["what"] + (f" ({m['zh']})" if m.get("zh") else "")
    return f"{t['confirm_item']}: {w}" if m["kind"] == "confirmation" else w


def _blocker_txt(r: dict, t: dict) -> str:
    b = r["blocker"]
    return f"{b['label']} ({b['days']} {t['days']})" if b else t["none"]


def markdown(s: dict, lang: str = "zh") -> str:
    t = L[lang]
    out = [f"# {t['title']} ({s['today']})", "", f"> {t['draft']}", ""]
    if not s["rows"]:
        return "\n".join(out + [t["no_projects"], ""])
    out += [f"{t['projects']}: {s['projects']}; {t['checks']}: {t['pass']} {s['totals']['pass']}, {t['fail']} {s['totals']['fail']}, "
            f"{t['unknown']} {s['totals']['unknown']}; {t['missing']}: {s['missing']}", "",
            f"| {t['project']} | {t['gate']} | {t['basis']} | {t['pass']} | {t['fail']} | {t['unknown']} | {t['missing']} | {t['blocker']} |",
            "|---|---|---|---|---|---|---|---|"]
    for r in s["rows"]:
        c = r["counts"]
        out.append(f"| {r['project']} | {_gate_txt(r, t)} | {t[r['basis']]} | {c['pass']} | {c['fail']} | {c['unknown']} | "
                   f"{len(r['missing'])} | {_blocker_txt(r, t)} |")
    out += ["", f"## {t['what']}", ""]
    for r in s["rows"]:
        if not r["missing"]:
            continue
        out.append(f"**{r['project']}** ({r['gate'] or t['done']})")
        for m in r["missing"]:
            out.append(f"- {_what(m, t)}" + (f"; {t['template']}: {m['template']}" if m.get("template") else ""))
        out.append("")
    per = [(r["project"], g, v) for r in s["rows"] for g, v in r["periodic"].items() if v["status"] != E.PASS]
    if per:
        out += [f"## {t['periodic']}", ""]
        out += [f"- {p} {g}: {t['fail']} {v['counts']['fail']}, {t['unknown']} {v['counts']['unknown']}" for p, g, v in per]
        out.append("")
    return "\n".join(out)


def _missing_rows(s: dict, t: dict, cap: int = 40, tmax: int = 60) -> list[dict]:
    rows = []
    for r in s["rows"]:
        for m in r["missing"]:
            rows.append({"p": r["project"], "g": r["gate"] or "", "w": _what(m, t),
                         "t": (m.get("template") or "")[:tmax]})
    return rows[:cap]


def deck_spec(s: dict, lang: str = "zh") -> dict:
    t = L[lang]
    src = t["source"].format(d=s["today"])
    tot = s["totals"]
    slides = [{"layout": "cover", "kicker": t["title"],
               "title": (f"{s['projects']} 个项目，{s['stuck']} 个停在评审点，缺 {s['missing']} 项材料" if lang == "zh"
                         else f"{s['projects']} projects, {s['stuck']} held at a gate, {s['missing']} items missing"),
               "subtitle": t["draft"],
               "meta": [{"value": s["today"], "label": "日期" if lang == "zh" else "Date"}]}]
    if not s["rows"]:
        slides.append({"layout": "statement", "title": t["no_projects"], "subtitle": t["draft"]})
        return _deck(slides, s, lang)
    table_rows = [{"p": r["project"], "g": r["gate"] or t["done"], "no": r["counts"]["fail"], "un": r["counts"]["unknown"],
                   "m": len(r["missing"]), "d": r["blocker"]["days"] if r["blocker"] else 0} for r in s["rows"][:12]]
    dash = {"layout": "dashboard", "kicker": "01",
            "title": (f"规则预检：{tot['fail']} 项不通过，{tot['unknown']} 项未知" if lang == "zh"
                      else f"Rule pre-check: {tot['fail']} checks fail, {tot['unknown']} unknown"),
            "subtitle": t["draft"], "source": src,
            "blocks": [{"type": "kpis", "items": [
                {"label": t["projects"], "value": str(s["projects"])},
                {"label": t["pass"], "value": str(tot["pass"])},
                {"label": t["fail"], "value": str(tot["fail"])},
                {"label": t["unknown"], "value": str(tot["unknown"])}]},
                {"type": "table", "columns": [
                    {"key": "p", "label": t["project"], "width": 1.4}, {"key": "g", "label": t["gate"], "width": 1.2},
                    {"key": "no", "label": t["fail"], "align": "right"}, {"key": "un", "label": t["unknown"], "align": "right"},
                    {"key": "m", "label": t["missing"], "align": "right"}, {"key": "d", "label": t["blocker_days"], "align": "right"}],
                 "rows": table_rows}]}
    if len(s["rows"]) >= 2:
        dash["blocks"].insert(1, {"type": "chart", "chart": "stacked", "title": t["checks"],
                                  "categories": [r["project"] for r in s["rows"][:12]],
                                  "series": [{"name": t[k], "values": [r["counts"][k] for r in s["rows"][:12]], "color": SERIES_COLOR[k]}
                                             for k in ("fail", "unknown", "pass")]})
    slides.append(dash)
    miss = _missing_rows(s, t)
    for i in range(0, len(miss), 10):
        part = miss[i:i + 10]
        slides.append({"layout": "table", "kicker": "02",
                       "title": (f"缺失材料：共 {s['missing']} 项" if lang == "zh" else f"Missing: {s['missing']} items in all"),
                       "subtitle": t["draft"], "source": src,
                       "blocks": [{"type": "table", "columns": [
                           {"key": "p", "label": t["project"], "width": 1.4}, {"key": "g", "label": t["gate"], "width": 1.2},
                           {"key": "w", "label": t["what"], "width": 2.2}, {"key": "t", "label": t["template"], "width": 2.2}],
                           "rows": part}]})
    blockers = [r for r in s["rows"] if r["blocker"]][:3]
    items = [{"title": f"{r['project']}: {r['blocker']['label']}", "text": r["blocker"]["reason"][:90], "owner": t["owner"],
              "date": f"{r['blocker']['days']} {t['days']}"} for r in blockers]
    items.append({"title": t["confirm"], "text": "ontology.json: confirmed = false", "owner": "Jian Hong", "date": s["today"]})
    slides.append({"layout": "closing", "kicker": t["ask_title"],
                   "title": (f"请补齐 {s['missing']} 项材料，并确认评审点定义" if lang == "zh"
                             else f"Close {s['missing']} missing items and confirm the gate definitions"),
                   "subtitle": t["draft"], "items": items})
    return _deck(slides, s, lang)


SERIES_COLOR = {"fail": "#C0392B", "unknown": "#D99A00", "pass": "#B8BEC6"}   # fail stands out; pass recedes


def _deck(slides: list, s: dict, lang: str) -> dict:
    return {"kind": "deck", "meta": {"title": L[lang]["title"], "date": s["today"], "lang": lang,
                                     "label": L[lang]["draft"]},
            "style": {"pack": "hw-report", "density": "dense"}, "slides": slides}


def doc_spec(s: dict, lang: str = "zh") -> dict:
    t = L[lang]
    body = [{"type": "callout", "label": "Note" if lang == "en" else "注意", "text": t["draft"]},
            {"type": "heading", "level": 1, "text": "本周结论" if lang == "zh" else "This week"}]
    if not s["rows"]:
        body.append({"type": "paragraph", "text": t["no_projects"]})
    else:
        tot = s["totals"]
        body.append({"type": "paragraph", "text": (
            f"{s['projects']} 个项目，{s['stuck']} 个停在评审点；规则预检 {t['pass']} {tot['pass']} 项、{t['fail']} {tot['fail']} 项、"
            f"{t['unknown']} {tot['unknown']} 项；缺失材料 {s['missing']} 项。" if lang == "zh" else
            f"{s['projects']} projects, {s['stuck']} held at a gate. Rule pre-check: {tot['pass']} pass, {tot['fail']} fail, "
            f"{tot['unknown']} unknown. {s['missing']} items missing.")})
        body.append({"type": "table", "caption": t["title"], "columns": [
            {"key": "p", "label": t["project"], "width": 1.2}, {"key": "g", "label": t["gate"], "width": 1.4},
            {"key": "ok", "label": t["pass"], "width": 0.6}, {"key": "no", "label": t["fail"], "width": 0.6},
            {"key": "un", "label": t["unknown"], "width": 0.6}, {"key": "k", "label": t["blocker"], "width": 1.8}],
            "rows": [{"p": r["project"], "g": _gate_txt(r, t), "ok": str(r["counts"]["pass"]), "no": str(r["counts"]["fail"]),
                      "un": str(r["counts"]["unknown"]), "k": _blocker_txt(r, t)} for r in s["rows"]]})
        miss = _missing_rows(s, t, cap=200, tmax=400)
        if miss:
            body.append({"type": "heading", "level": 1, "text": t["what"]})
            body.append({"type": "table", "caption": t["missing"], "columns": [
                {"key": "p", "label": t["project"], "width": 1.0}, {"key": "g", "label": t["gate"], "width": 0.8},
                {"key": "w", "label": t["what"], "width": 2.0}, {"key": "t", "label": t["template"], "width": 2.0}], "rows": miss})
    body.append({"type": "heading", "level": 1, "text": t["ask_title"]})
    body.append({"type": "bullets", "items": [t["confirm"]] + [
        f"{r['project']}: {r['blocker']['label']} ({r['blocker']['days']} {t['days']})" for r in s["rows"] if r["blocker"]][:6]})
    return {"kind": "doc", "meta": {"lang": lang, "title": t["title"], "subtitle": t["draft"], "date": s["today"],
                                    "source": t["source"].format(d=s["today"])},
            "style": {"pack": "memo"}, "body": body}


# ------------------------------------------------------------------ wording

NUM = re.compile(r"\d+(?:\.\d+)?")
WORDING_KEYS = ("title", "subtitle")


# A number written as a word is still a number; the draft and unknown notes are part of the meaning.
NUMWORD = re.compile(r"[\u96f6\u3007\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07\u4ebf]"
                     r"|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty"
                     r"|hundred|thousand|million|dozen|half|single|double|twice|none|no|all|every|several|few)\b", re.I)
MARKERS = (("draft", "\u8349\u7a3f"), ("unknown", "\u672a\u77e5"))


def _numbers(s: str) -> list[str]:
    return sorted(NUM.findall(s or ""))


def _same_figures(old: str, new: str) -> bool:
    """The same numbers in the same order, no number word the old line lacks, and every marker kept."""
    if NUM.findall(new) != NUM.findall(old):
        return False
    if Counter(w.lower() for w in NUMWORD.findall(new)) - Counter(w.lower() for w in NUMWORD.findall(old)):
        return False
    lo, ln = old.lower(), new.lower()
    return all(any(w in ln for w in grp) for grp in MARKERS if any(w in lo for w in grp))


def reword(spec: dict) -> tuple[dict, dict]:
    """Let a cleared model rewrite titles and subtitles. A line whose numbers change is kept as it was.
    Returns (spec, {"used": bool, "kept": n, "changed": n, "reason": str})."""
    ok, why = R.model_ready()
    if not ok:
        return spec, {"used": False, "reason": why, "changed": 0, "kept": 0}
    from deck_engine.studio import model
    slots = []
    for i, sl in enumerate(spec.get("slides") or []):
        for k in WORDING_KEYS:
            if isinstance(sl.get(k), str) and sl[k].strip():
                slots.append((i, k, sl[k]))
    if not slots:
        return spec, {"used": False, "reason": "nothing to reword", "changed": 0, "kept": 0}
    system = ("Rewrite each line so it reads like a clear delivery status headline. Keep the language of each line. "
              "Keep every number exactly as written; do not add or drop any number. Keep the word DRAFT / 草稿 where present. "
              'Answer with JSON only: {"lines": ["...", ...]} with the same count and order.')
    try:
        text, _ = model.ask(system, json.dumps({"lines": [x[2] for x in slots]}, ensure_ascii=False), model="write",
                            max_tokens=4000, schema={"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}},
                                                     "required": ["lines"]})
        lines = model.json_from(text).get("lines")
    except model.ModelError as e:
        return spec, {"used": False, "reason": f"model: {e}", "changed": 0, "kept": len(slots)}
    if not isinstance(lines, list) or len(lines) != len(slots):
        return spec, {"used": False, "reason": "model returned a different number of lines", "changed": 0, "kept": len(slots)}
    out = json.loads(json.dumps(spec))
    changed = kept = 0
    for (i, k, old), new in zip(slots, lines):
        if isinstance(new, str) and new.strip() and _same_figures(old, new):
            out["slides"][i][k] = new.strip()
            changed += 1
        else:
            kept += 1
    return out, {"used": True, "reason": why, "changed": changed, "kept": kept}


def validate_specs(deck: dict, doc: dict) -> list[str]:
    from deck_engine import schema
    return [f"deck {e}" for e in schema.validate(deck)] + [f"doc {e}" for e in schema.validate(doc)]
