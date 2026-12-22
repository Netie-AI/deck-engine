"""Understand, build, check and revise an app. The Cursor Cloud Agents API (cursor.py) with CURSOR_API_KEY;
the template app without one. Full-stack builds (fullstack.py) also take the studio model (any key).

understand: the writer fullstack.writer() names reads: a Cursor agent, else the studio model (model.ask, same
            prompt, stateless), else rules. One agent run reads the request, the tables (profile and rows, masked) and the files (masked)
            and replies with what app it will build and two to four questions. The agent is kept: the build
            and later changes are follow-up runs on it, so it does not read everything again.
build:      a follow-up run writes the app as {"files": [{path, content}]}; the studio writes data.js itself
            (the model gets its shape and first rows, never the job of typing the data), checks the files
            (check.py) and sends problems back for DECK_STUDIO_REPAIRS rounds.
no key:     the template app (template.py) shows the same data.js: tables, sections, flashcards.
"""
from __future__ import annotations

import json
import re

from deck_engine.studio import build, jsonfix, model, notes

from doc_studio import work as doc_work
from doc_studio.compose import TITLE_RX, lines_of, title_line

from . import check, cursor, formats as F, fullstack, template

private_all = doc_work.private_all
files_raw = doc_work.files_raw
tidy_sets = doc_work.tidy_sets
grid_sets = doc_work.grid_sets
tables_text = doc_work.tables_text

UNDERSTAND = """You are the analyst inside an app studio. The user dropped in their files and said what small web app they want.
Read the request, the tables and the files below, then decide what app to build and what to ask. Do not build
anything yet and do not create or edit files in this run.

Reply with ONE JSON object and nothing else (no prose, no code fence):
{"summary": "two or three plain sentences to the user: what you understood and what the app will do, from which files",
 "app": {"title": "a short app title", "kind": "one of KINDS", "lang": "zh or en", "purpose": "one line: who uses it for what"},
 "files": [{"file": "file id or name", "about": "what it is", "use": true}],
 "data": [{"dataset": "table name", "about": "what it is", "use": true}],
 "questions": [{"id": "q1", "question": "...", "options": ["...", "..."], "multi": false, "recommended": 0}],
 "suggest": ["something missing from the files that the app needs"]}

Questions: two to four, only ones whose answer changes the app (who uses it, what the first screen answers, what
to filter by, what to leave out); never ask what the request or files already say; two to four short options
each, the one you recommend first. Write them in the app's language ("lang": the language the user asked for,
else the language of the request). Never invent a figure the files lack."""

BUILD = """Build the app now.

## What the app is for
PROMPT

## Kind: KIND
GUIDE

ANSWERS

## The data contract
The studio writes data.js next to index.html, from the user's files, after you finish; you never write it.
index.html must load it before your own scripts: <script src="data.js"></script>. It defines window.APP_DATA:
SHAPE
Here is APP_DATA as the app will get it (long arrays cut to their first items):
SAMPLE

## Rules (the studio checks every one and sends problems back)
- A static web app: index.html plus your own CSS and JS files. No build step, no package, no framework or font from
  a CDN, no external URL of any kind, no fetch, XMLHttpRequest, WebSocket or import(): it runs in a sandbox with no network.
- Never type a figure from the data into HTML or JS: compute every count, total and average from APP_DATA.
- Handle an empty table, docs or qa list without errors. Wrap every localStorage call in try/catch (the preview has none).
- <html lang="LANGTAG">, a <title>, the viewport meta; readable at 360px wide; light and dark via prefers-color-scheme;
  keyboard reachable controls with visible focus; no personal identifiers anywhere.
- Write every word of the interface in LANGNAME.
- Reply with ONE JSON object and nothing else (no prose, no code fence):
  {"files": [{"path": "index.html", "content": "..."}, {"path": "app.js", "content": "..."}, ...],
   "notes": "one line on what you built", "gaps": ["what the files lack that the app would need"]}
  Paths are plain relative names (folders allowed), at most 40 files, 2 MB in all, no data.js. Also save the same
  files under app/ in your workspace."""

SHAPE = """{ "title": str, "kind": "dashboard|tracker|knowledge|quiz", "lang": "zh|en", "summary": str, "id": str, "sources": [str],
  "tables": [{ "name": str, "label": str, "columns": [{"key": str, "label": str, "type": "number|text|date", "unit": str}],
               "rows": [{ <column key>: number|string|null }], "truncated": bool }],
  "docs": [{ "name": str, "sections": [{"title": str, "level": 1|2|3, "text": str, "items": [str]}] }],
  "qa": [{"q": str, "a": str}] }"""


# ---------------------------------------------------------------- inputs

def context(req: dict, sets: list[dict], root, metas: list[dict], cap: int = 50_000) -> str:
    private = private_all(sets, metas)
    parts = [f"## Request\n{(req.get('prompt') or '').strip() or '(no words: read the files)'}"]
    if req.get("kind"):
        parts.append(f"## Chosen by the user\nkind: {req['kind']} ({F.label(req['kind'], 'en')})")
    if req.get("lang"):
        parts.append(f"language: {req['lang']}")
    t = tables_text(sets, private)
    if t:
        parts.append("## Tables\n" + t[:cap // 2])
    if metas:
        parts.append("## FILES\n" + notes.for_prompt(root, metas, cap_chars=cap // 2))
    return "\n\n".join(parts)


def sample(data: dict, rows: int = 6, sections: int = 4) -> str:
    d = json.loads(json.dumps(data, ensure_ascii=False))
    for t in d.get("tables") or []:
        n = len(t["rows"])
        t["rows"] = t["rows"][:rows] + ([f"... {n - rows} more rows"] if n > rows else [])
    for doc in d.get("docs") or []:
        n = len(doc["sections"])
        doc["sections"] = doc["sections"][:sections] + ([f"... {n - sections} more sections"] if n > sections else [])
        for s in doc["sections"]:
            if isinstance(s, dict):
                s["text"] = s["text"][:300]
    n = len(d.get("qa") or [])
    d["qa"] = (d.get("qa") or [])[:3] + ([f"... {n - 3} more cards"] if n > 3 else [])
    return json.dumps(d, ensure_ascii=False, indent=1)[:24_000]


# ---------------------------------------------------------------- understand

QUESTIONS = {
    "insights": [
        (("Who uses it?", "谁会用？"), (["Just me", "My team", "Management"], ["自己", "团队", "管理层"]), False, 1),
        (("What should the first screen answer?", "首屏回答什么问题？"),
         (["Totals and the trend", "Top and bottom items", "Status by group"], ["合计与趋势", "排名前后的项目", "按分组看状态"]), False, 0),
    ],
    "tracker": [
        (("Who updates it?", "谁来更新？"), (["Just me", "A small team"], ["自己", "小团队"]), False, 0),
        (("What comes first in the list?", "列表先显示什么？"), (["Open items", "Due soonest", "Newest"], ["未完成事项", "最快到期", "最新添加"]), False, 0),
    ],
    "crm": [
        (("Who uses it every day?", "谁每天用？"), (["The sales reps", "Just me", "Account managers"], ["销售", "自己", "客户经理"]), False, 0),
        (("What does the manager look at first?", "经理先看什么？"),
         (["Pipeline against quota", "Deals that are stuck", "Activity per rep"], ["对比指标的商机", "停滞的商机", "每人的跟进"]), False, 0),
    ],
    "research": [
        (("What should the first screen answer?", "首屏回答什么？"), (["Which option is best", "What each source says", "What changed"], ["哪个方案最好", "各来源怎么说", "有什么变化"]), False, 0),
        (("Who reads it?", "谁会看？"), (["Management", "The team", "Just me"], ["管理层", "团队", "自己"]), False, 0),
    ],
    "handbook": [
        (("Who reads it?", "谁会看？"), (["New staff", "The team", "Just me"], ["新员工", "团队", "自己"]), False, 0),
        (("How is it used?", "主要怎么用？"), (["Look things up", "Read in order"], ["随时查找", "按顺序学习"]), False, 0),
    ],
    "quiz": [
        (("Cards per round?", "每轮几张卡？"), (["10", "20", "All"], ["10", "20", "全部"]), False, 0),
        (("What is on the back?", "背面显示什么？"), (["A short answer", "The whole section"], ["简短答案", "整节内容"]), False, 0),
    ],
}


def has_qa(files: list[tuple[str, str]]) -> bool:
    return any(template.Q_RX.match(ln) for _n, t in files for ln in (t or "").splitlines()[:4000])


def fallback(req: dict, sets: list[dict], metas: list[dict], files: list[tuple[str, str]], note: str = "") -> dict:
    text = " ".join([req.get("prompt") or ""] + [m["name"] for m in metas] + [ds.get("label", "") for ds in sets])
    kind = F.norm(req.get("kind")) or F.guess(text, bool(tidy_sets(sets)), has_qa(files))
    lang = req.get("lang") or build.lang_of(req.get("prompt") or "" or text)
    zh = lang == "zh"
    qs = []
    if not req.get("kind"):
        order = [kind] + [k for k in F.ORDER if k != kind]
        qs.append({"id": "q1", "question": "做哪种应用？" if zh else "Which kind of app?",
                   "options": [F.label(k, lang) for k in order], "multi": False, "recommended": 0})
    for (q_en, q_zh), (o_en, o_zh), multi, rec in QUESTIONS[kind]:
        qs.append({"id": f"q{len(qs) + 1}", "question": q_zh if zh else q_en, "options": o_zh if zh else o_en,
                   "multi": multi, "recommended": rec})
    n_files, n_tabs = len(metas), len(sets)
    found = [x for x in ((f"{n_files} 份文件" if zh else f"{n_files} file(s)") if n_files else "",
                         (f"{n_tabs} 张表" if zh else f"{n_tabs} table(s)") if n_tabs else "") if x]
    what = ("、".join(found) if zh else " and ".join(found)) or ("你的请求" if zh else "your request")
    w = fullstack.writer()
    if w["by"] != "rules":
        summary = (f"将根据{what}做一个{F.label(kind, 'zh')}。问题按规则给出；应用由 {w['label']} 编写，全部数字来自你的数据并经过核对。" if zh
                   else f"I will make a {F.label(kind, 'en').lower()} from {what}. The questions come from rules; the app is "
                        f"written by the {w['label']}, every figure from your rows and checked.")
    elif zh:
        summary = (f"将根据{what}做一个{F.label(kind, 'zh')}。未设置模型密钥：按规则生成，每张表一个页面，带合计、趋势和分组，"
                   "全部数字来自你的数据并经过核对；设置任一模型密钥后由模型设计专属应用（同事用 ASCEND_API_KEY，"
                   "即 Ascend Model Plaza models.ascend.huawei.com；也可用 CURSOR_API_KEY）。")
    else:
        summary = (f"I will make a {F.label(kind, 'en').lower()} from {what}. No model key is set, so the app is built by "
                   "rules: a screen per table with totals, a trend and a breakdown, every figure from your rows and checked. "
                   "Any model key gives an app designed by a model: colleagues use ASCEND_API_KEY (the Ascend Model Plaza, "
                   "models.ascend.huawei.com); CURSOR_API_KEY works too.")
    if note:
        summary = note + " " + summary
    return {"summary": summary, "app": {"title": "", "kind": kind, "lang": lang, "purpose": ""},
            "files": [{"file": m["id"], "about": f"{m['kind']}, {m.get('chars', 0):,} " + ("字符" if zh else "characters"), "use": True}
                      for m in metas],
            "data": [{"dataset": ds["name"], "about": ds.get("label", ""), "use": True} for ds in sets],
            "questions": qs, "suggest": [], "by": None}


def normalise(out: dict, req: dict, sets: list[dict], metas: list[dict], files) -> dict:
    a = out.get("app") or {}
    kind = F.norm(req.get("kind")) or (F.norm(a.get("kind")) if F.norm(a.get("kind")) in F.KINDS else F.guess(req.get("prompt") or "", bool(tidy_sets(sets)), has_qa(files)))
    lang = req.get("lang") or (a.get("lang") if a.get("lang") in ("zh", "en") else build.lang_of(req.get("prompt") or ""))
    ids = {m["id"] for m in metas}
    by_name = {m["name"]: m["id"] for m in metas}
    fl = []
    for f in out.get("files") or []:
        fid = f.get("file") if f.get("file") in ids else by_name.get(f.get("file"))
        if fid:
            fl.append({"file": fid, "about": str(f.get("about") or "")[:300], "use": f.get("use") is not False})
    names = {ds["name"] for ds in sets}
    qs = []
    for q in out.get("questions") or []:
        opts = [str(o)[:120] for o in q.get("options") or [] if str(o).strip()][:4]
        if len(opts) < 2 or not str(q.get("question") or "").strip():
            continue
        rec = q.get("recommended") if isinstance(q.get("recommended"), int) and 0 <= q["recommended"] < len(opts) else 0
        qs.append({"id": f"q{len(qs) + 1}", "question": str(q["question"])[:200], "options": opts,
                   "multi": bool(q.get("multi")), "recommended": rec})
    return {"summary": str(out.get("summary") or "")[:1500],
            "app": {"title": str(a.get("title") or "")[:120], "kind": kind, "lang": lang, "purpose": str(a.get("purpose") or "")[:300]},
            "files": fl, "data": [{"dataset": x["dataset"], "about": str(x.get("about") or "")[:300], "use": x.get("use") is not False}
                                  for x in out.get("data") or [] if isinstance(x, dict) and x.get("dataset") in names][:16],
            "questions": qs[:4], "suggest": [str(s)[:300] for s in out.get("suggest") or []][:4]}


UNDERSTAND_SCHEMA = {"type": "object", "required": ["summary", "app", "questions"],
                     "properties": {"summary": {"type": "string"}, "app": {"type": "object"}, "files": {"type": "array"},
                                    "data": {"type": "array"}, "questions": {"type": "array"}, "suggest": {"type": "array"}}}


def understand(req: dict, sets: list[dict], root, metas: list[dict], progress=None) -> tuple[dict, str | None]:
    """(understanding, agent id). The writer reads: a Cursor agent (kept for the build), else the studio model,
    else rules. When the writer cannot answer, the rules decide and the reason is said at the top of the summary."""
    files = files_raw(root, metas)
    w = fullstack.writer()
    if w["by"] == "rules":
        return fallback(req, sets, metas, files), None
    sysu = UNDERSTAND.replace("KINDS", ", ".join(f"{k} ({F.label(k, 'en')})" for k in F.ORDER))
    ctx = context(req, sets, root, metas)
    text = sysu + "\n\n" + ctx
    if w["by"] == "model":
        try:
            reply, _u = model.ask(sysu, ctx, max_tokens=16000, schema=UNDERSTAND_SCHEMA)
            und = normalise(jsonfix.json_from(reply), req, sets, metas, files)
        except model.ModelError as e:
            und = fallback(req, sets, metas, files, note=f"The {w['label']} did not answer ({e}).")
            und["model_error"] = str(e)
            return und, None
        und["by"], und["writer"] = "model", w["label"]
        return und, None
    try:
        agent, reply = cursor.ask(text, progress=progress)
        und = normalise(jsonfix.json_from(reply), req, sets, metas, files)
        und["by"], und["writer"] = "cursor", w["label"]
        return und, agent
    except (cursor.CursorError, model.ModelError) as e:
        und = fallback(req, sets, metas, files, note=f"Cursor did not answer ({e}).")
        und["cursor_error"] = str(e)
        return und, None


def answers_text(und: dict | None, answers: dict | None) -> str:
    return doc_work.answers_text(und, answers)


def settle(und: dict | None, answers: dict | None, req: dict) -> dict:
    a = (und or {}).get("app") or {}
    kind = F.norm(req.get("kind")) or F.norm(a.get("kind")) or "insights"
    labels = {F.label(k, l).lower(): k for k in F.ORDER for l in ("zh", "en")}
    for v in (answers or {}).values():
        for x in (v if isinstance(v, list) else [v]):
            if str(x or "").strip().lower() in labels and not req.get("kind"):
                kind = labels[str(x).strip().lower()]
    return {"kind": kind, "lang": req.get("lang") or a.get("lang") or "en", "title": a.get("title") or "",
            "purpose": a.get("purpose") or ""}


def title_of(kind: str, lang: str, prompt: str, files: list[tuple[str, str]], given: str = "", sets: list[dict] | None = None) -> str:
    """The app's title: one the user wrote (《...》 or "title: ..."), the model's, the main table's name with the
    kind (a dashboard or tracker is about its table), a file's own title, else the kind's name."""
    m = TITLE_RX.search(prompt or "")
    if m:
        return (m.group(1) or m.group(2)).strip()[:60]
    if given:
        return given[:60]
    tidy = tidy_sets(sets or [])
    if tidy and (kind in ("insights", "tracker", "crm", "dashboard") or not files):
        from .floor import main_set, table_label
        stem = re.sub(r"[_\-]+", " ", re.sub(r"\.txt$", "", table_label(main_set(tidy, kind), sets), flags=re.I)).strip()
        if stem:
            return (f"{stem}{F.label(kind, 'zh')}" if lang == "zh" else f"{stem[:1].upper()}{stem[1:]} {F.label(kind, 'en').lower()}")[:60]
    for name, text in files[:3]:
        t = title_line(lines_of(name, text))
        if t:
            return t[:60]
    return F.label(kind, lang)


def summary_of(o: dict) -> str:
    zh = o["lang"] == "zh"
    n_f, n_t = len(o["files"]), len(tidy_sets(o["sets"]))
    if o.get("purpose"):
        return o["purpose"]
    bits = [x for x in ((f"{n_t} 张表" if zh else f"{n_t} table(s)") if n_t else "",
                        (f"{n_f} 份文件" if zh else f"{n_f} file(s)") if n_f else "") if x]
    if not bits:
        return ""
    return ("根据 " + " 和 ".join(bits) + "整理。") if zh else ("Built from " + " and ".join(bits) + ".")


def data_of(o: dict, pid: str) -> dict:
    return template.app_data(title=o["title"], kind=o["kind"], lang=o["lang"], summary=summary_of(o), pid=pid,
                             files=o["files"], sets=o["sets"], private=o["private"])


# ---------------------------------------------------------------- build, check, repair

def parse_files(reply: str) -> tuple[dict[str, bytes], str, list[str]]:
    """{path: bytes}, notes, gaps from the agent's reply. Unsafe paths and file types are dropped."""
    try:
        j = jsonfix.json_from(reply)
    except model.ModelError:
        return {}, "", []
    files: dict[str, bytes] = {}
    for f in j.get("files") or []:
        if not isinstance(f, dict) or not isinstance(f.get("content"), str):
            continue
        p = check.safe_path(f.get("path"))
        if p and p != "data.js":
            files[p] = f["content"].encode("utf-8")
    return files, str(j.get("notes") or "")[:300], [str(g)[:200] for g in j.get("gaps") or []][:8]


def from_artifacts(agent: str) -> dict[str, bytes]:
    """The files the agent saved in its workspace, when the reply did not carry them."""
    out: dict[str, bytes] = {}
    try:
        items = cursor.artifacts(agent)
    except cursor.CursorError:
        return out
    for it in items[:check.MAX_FILES * 2]:
        p = check.safe_path(it.get("path"))
        if not p or p == "data.js" or p in out or int(it.get("sizeBytes") or 0) > check.MAX_BYTES:
            continue
        try:
            out[p] = cursor.download(agent, it["path"])
        except (cursor.CursorError, KeyError):
            continue
        if len(out) >= check.MAX_FILES:
            break
    return out if "index.html" in out else {}


def inspect(files: dict[str, bytes], o: dict, site_dir=None, shot=None) -> list[dict]:
    rows = {ds["name"]: ds["rows"] for ds in tidy_sets(o["sets"])}
    issues = check.static(files, private=o["private"], rows=rows, free_text=o["free"])
    if site_dir is not None:
        issues += check.run(site_dir, shot)
    return issues


def build_prompt(o: dict, data: dict) -> str:
    zh = o["lang"] == "zh"
    return (BUILD.replace("PROMPT", (o.get("prompt") or "").strip() or "(not stated: read the files)")
            .replace("KIND", f"{o['kind']} ({F.label(o['kind'], 'en')})").replace("GUIDE", F.KINDS[o["kind"]]["guide"])
            .replace("ANSWERS", o.get("answers") or "").replace("SHAPE", SHAPE).replace("SAMPLE", sample(data))
            .replace("LANGTAG", "zh-CN" if zh else "en").replace("LANGNAME", "Simplified Chinese" if zh else "plain English"))


def repair_prompt(issues: list[dict]) -> str:
    lines = [f"- {x['msg']}" for x in issues if x["severity"] == "fail"][:30]
    return ("The studio checked your files and found these problems:\n" + "\n".join(lines)
            + "\n\nFix them. Reply with the whole corrected set of files in the same JSON shape, and nothing else.")


def write(o: dict, pid: str, agent: str | None, stage=None, progress=None, materialise=None) -> dict:
    """The app's files. Returns {files, data, by, agent, gaps, notes, rounds, issues}. `materialise(files)` writes
    the files to a folder and returns (site dir, screenshot path) so the checks can run the app."""
    stage = stage or (lambda *a, **k: None)
    data = data_of(o, pid)
    if not cursor.available() or o.get("cursor_off"):
        why = "no Cursor key" if not cursor.available() else "Cursor did not answer earlier"
        stage("write", "running", f"{why}: the template app, filled from your files")
        files = template.site(data)
        stage("write", "done", f"{len(data['tables'])} table(s), {sum(len(d['sections']) for d in data['docs'])} section(s), "
                               f"{len(data['qa'])} card(s)")
        gaps = [f"Cursor: {o['cursor_off']}"] if o.get("cursor_off") else []
        return check_only({"files": files, "data": data, "by": "template", "agent": agent, "gaps": gaps, "notes": "", "rounds": 0,
                           "usage": []}, o, stage, materialise)
    stage("write", "running", "Cursor is writing the app (a cloud agent; this takes a few minutes)")
    text = build_prompt(o, data)
    fresh = context(o["req"], o["sets"], o["root"], o["metas"]) + "\n\n" + text
    try:
        agent, reply = cursor.ask(text, agent, progress=progress, fresh=fresh)
    except cursor.CursorError as e:
        raise build.BuildError(str(e)) from None
    files, notes_, gaps = parse_files(reply)
    if "index.html" not in files:
        files = from_artifacts(agent) or files
    if "index.html" not in files:
        stage("write", "done", "Cursor returned no app: the template app instead")
        return check_only({"files": template.site(data), "data": data, "by": "template", "agent": agent, "rounds": 0, "usage": [],
                           "gaps": ["Cursor returned no index.html; this is the template app filled from your files"], "notes": ""},
                          o, stage, materialise)
    files["data.js"] = template.data_js(data)
    stage("write", "done", f"{len(files)} file(s) from Cursor")
    return _repair({"files": files, "data": data, "by": "cursor", "agent": agent, "gaps": gaps, "notes": notes_, "rounds": 0,
                    "usage": [{"model": "cursor", "agent": agent}]}, o, stage, progress, materialise)


def _repair(res: dict, o: dict, stage, progress, materialise) -> dict:
    stage("check", "running")
    site, shot = materialise(res["files"]) if materialise else (None, None)
    issues = inspect(res["files"], o, site, shot)
    rounds = 0
    while any(x["severity"] == "fail" for x in issues) and rounds < build.REPAIRS:
        rounds += 1
        stage("check", "running", f"repair round {rounds}: {sum(1 for x in issues if x['severity'] == 'fail')} problem(s)")
        try:
            _agent, reply = cursor.ask(repair_prompt(issues), res["agent"], progress=progress)
        except cursor.CursorError as e:
            stage("check", "running", f"repair stopped: {e}")
            break
        files, _n, _g = parse_files(reply)
        if not files:
            continue
        cand = {**res["files"], **files, "data.js": template.data_js(res["data"])}
        site_c, shot_c = materialise(cand) if materialise else (None, None)
        ci = inspect(cand, o, site_c, shot_c)
        if sum(x["severity"] == "fail" for x in ci) <= sum(x["severity"] == "fail" for x in issues):
            res["files"], issues = cand, ci
    res["rounds"], res["issues"] = rounds, issues
    fails = sum(1 for x in issues if x["severity"] == "fail")
    stage("check", "done", "no network, no identifier, every figure traced, runs clean" if not fails else f"{fails} problem(s): marked draft")
    return res


def check_only(res: dict, o: dict, stage=None, materialise=None) -> dict:
    stage = stage or (lambda *a, **k: None)
    stage("check", "running")
    site, shot = materialise(res["files"]) if materialise else (None, None)
    res["issues"] = inspect(res["files"], o, site, shot)
    fails = sum(1 for x in res["issues"] if x["severity"] == "fail")
    stage("check", "done", "no network, no identifier, every figure traced, runs clean" if not fails else f"{fails} problem(s): marked draft")
    return res


def revise(o: dict, pid: str, agent: str | None, files: dict[str, bytes], instruction: str, stage=None, progress=None,
           materialise=None) -> dict:
    stage = stage or (lambda *a, **k: None)
    if not cursor.available():
        raise build.BuildError("changes in words need a Cursor key (CURSOR_API_KEY)")
    data = data_of(o, pid)
    stage("write", "running", "Cursor is making the change")
    text = (f"## Change requested\n{instruction.strip()}\n\nKeep every rule from before (data.js contract, no network, no typed "
            "figures, localStorage in try/catch). Reply with the whole set of files in the same JSON shape, and nothing else.")
    fresh = (build_prompt(o, data) + "\n\n## The app as it is now\n" + check.as_json(files) + "\n\n" + text)
    try:
        agent, reply = cursor.ask(text, agent, progress=progress, fresh=fresh)
    except cursor.CursorError as e:
        raise build.BuildError(str(e)) from None
    new, notes_, gaps = parse_files(reply)
    if not new:
        raise build.BuildError("Cursor did not return the changed files")
    merged = {**{k: v for k, v in files.items() if k != "data.js"}, **new, "data.js": template.data_js(data)}
    stage("write", "done", f"{len(new)} file(s) changed")
    return _repair({"files": merged, "data": data, "by": "cursor", "agent": agent, "gaps": gaps, "notes": notes_, "rounds": 0,
                    "usage": [{"model": "cursor", "agent": agent}]}, o, stage, progress, materialise)


def rekind(o: dict, pid: str, files: dict[str, bytes], kind: str) -> dict[str, bytes]:
    """The same app with another kind (the template's first screen follows it): data.js rewritten."""
    o = {**o, "kind": kind}
    data = data_of(o, pid)
    if files.get("app.js") == (template.TEMPLATE / "app.js").read_bytes():
        out = template.site(data)
    else:
        out = {**files, "data.js": template.data_js(data)}
    return out

