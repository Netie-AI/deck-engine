"""Understand, write, check and repair a document. The studio model through deck_engine/studio/model.py (any
provider: OpenVault, the Ascend Model Plaza with ASCEND_API_KEY, DeepSeek, Qwen, a custom endpoint); rules
without a key. Answers are read with studio/jsonfix.py, so a fence, prose or a <think> block round the JSON
does no harm; direct providers get json_object and the schema in the system text for every structured call.

understand: one structured call reads the request, every table and every file (masked), and the
            pictures; it says what document it will write and asks two to four questions.
write:      the engine's doc skill pack is the system prompt; the reply is a doc spec (kind "doc").
check:      the spec validates, every figure traces to a table or a file (studio/trace.py), and no
            personal identifier is printed; problems go back to the model for DECK_STUDIO_REPAIRS rounds.
"""
from __future__ import annotations

import json
import re

from deck_engine import schema, skills
from deck_engine.studio import build, jsonfix, model, notes, privacy, provider, trace
from deck_engine.studio import data as D

from . import compose, formats as F

SYSTEM_U = """You are the analyst inside a document studio. Before anything is written you read the user's request, their
tables and their files (reports, notes, minutes, screenshots), and decide what document to write and what to ask.
You never write the document here.

Rules
- "doc.format" is one of: FORMATS. Pick the closest to the request and the files.
- "doc.lang" is "zh" or "en": the language the user asked for, else the language of the request.
- "files": for every file, what it is and whether the document should use it. For a file whose pictures are
  shown, write in "read" every word and number on them, in reading order, exactly as printed (OCR), then one line
  on what the picture shows; leave "read" empty for files with no pictures.
- "data": for every table, what it is and whether to use it.
- "questions": two to four, only questions whose answer changes the document (who reads it, the period covered,
  length, what to stress, what to leave out). Never ask what the request or files already say. Each has two to
  four short options, the one you recommend first ("recommended": 0). Write them in the document's language.
- "suggest": up to four things missing from the files that this format needs (a due date for each plan item, the
  owner of each action, an assessment result), or none.
- "summary": two or three plain sentences to the user: what you understood and what the document will hold, from
  which files. Never invent a figure the files lack.
Reply with the JSON object only."""

SCHEMA_U = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "doc", "files", "data", "questions", "suggest"],
    "properties": {
        "summary": {"type": "string"},
        "doc": {"type": "object", "additionalProperties": False, "required": ["title", "format", "lang", "audience", "period"],
                "properties": {"title": {"type": "string"}, "format": {"type": "string", "enum": F.ORDER},
                               "lang": {"type": "string", "enum": ["zh", "en"]}, "audience": {"type": "string"},
                               "period": {"type": "string"}}},
        "files": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["file", "about", "use", "read"],
                                             "properties": {"file": {"type": "string"}, "about": {"type": "string"},
                                                            "use": {"type": "boolean"}, "read": {"type": "string"}}}},
        "data": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["dataset", "about", "use"],
                                            "properties": {"dataset": {"type": "string"}, "about": {"type": "string"},
                                                           "use": {"type": "boolean"}}}},
        "questions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "question", "options", "multi", "recommended"],
            "properties": {"id": {"type": "string"}, "question": {"type": "string"},
                           "options": {"type": "array", "items": {"type": "string"}},
                           "multi": {"type": "boolean"}, "recommended": {"type": "integer"}}}},
        "suggest": {"type": "array", "items": {"type": "string"}},
    },
}

RULES_W = """## Doc Studio rules (these win over anything above)
- Reply with ONE JSON object: a doc spec, "kind": "doc". No prose, no fence.
- Write every word in LANG ("zh": Simplified Chinese with Chinese punctuation; "en": plain English). meta.lang is "LANG".
- style.pack is "PACK". Do not type numbers into headings: the pack numbers them.
- Follow the format outline: each section is a level-1 heading in that order; topics inside are level 2. Leave a
  section out when the files have nothing for it, never fill it with generic text.
- Content comes only from the request, the answers, the tables and the files. Every figure (count, score, date,
  percentage, amount) must appear in a table or a file exactly as written there; the studio traces each one and
  refuses a document with an untraced figure. Prefer the user's own concrete words to summaries.
- Tables in the body: "columns" [{key, label}] with snake_case keys and rows of plain values. Put a caption on every
  table and chart, and name the files the facts came from in meta.source.
- Personal identifiers appear masked as [kind]; never print them. Names may appear where the files name people in
  their work role (attendees, owners).
- No placeholders (TODO, TBD, XXX, 待补). Add "studio_gaps": [short strings] at the top level for anything the format
  needs that the files do not give (it is shown to the user, not printed).
- meta: title, subtitle (one line), date, lang, source; for report-blue also year and short_title."""


# The write reply's outer shape, sent only to direct providers (they take json_object plus the schema as text;
# OpenVault keeps its free-form write). The doc skill pack in the system prompt carries the full spec.
SCHEMA_W = {"type": "object", "required": ["kind", "meta", "body"],
            "properties": {"kind": {"type": "string", "enum": ["doc"]}, "meta": {"type": "object"},
                           "body": {"type": "array", "items": {"type": "object"}},
                           "studio_gaps": {"type": "array", "items": {"type": "string"}}}}
NEEDS_A_MODEL = ("needs a model key: any works (colleagues use ASCEND_API_KEY, the Ascend Model Plaza at "
                 "models.ascend.huawei.com; or OPENVAULT_KEY, DEEPSEEK_API_KEY, DASHSCOPE_API_KEY)")


def who(role: dict | None = None) -> str:
    """Who answers, for the stage lines: 'the Ascend Model Plaza model (deepseek-v4.1-flash)' for a direct provider
    (one model for every job), else the provider and the role ('OpenVault (reason, high)')."""
    i = model.info()
    if i.get("llm_model"):
        return f"the {i['provider_label']} model ({i['llm_model']})"
    r = role or i["roles"]["write"]
    return f"{i['provider_label']} ({r['model']}, {r['effort']})"


def system_write(lang: str, pack: str) -> str:
    return skills.prompt("doc") + "\n\n" + RULES_W.replace("LANG", lang).replace("PACK", pack)


# ---------------------------------------------------------------- inputs

def grid_sets(sets: list[dict]) -> list[dict]:
    return [ds for ds in sets if ds.get("grid")]


def tidy_sets(sets: list[dict]) -> list[dict]:
    return [ds for ds in sets if not ds.get("grid") and ds.get("rows")]


def private_all(sets: list[dict], metas: list[dict]) -> list[dict]:
    out = notes.private_of(metas)
    seen = {(p["kind"], p["value"]) for p in out}
    for ds in sets:
        for p in ds.get("private") or []:
            if (p["kind"], p["value"]) not in seen:
                out.append(p)
                seen.add((p["kind"], p["value"]))
    return out


def tables_text(sets: list[dict], private: list[dict]) -> str:
    """Tidy tables as profile and CSV; form-like sheets as their masked lines."""
    parts = []
    tidy = tidy_sets(sets)
    if tidy:
        parts.append(D.for_prompt(tidy, cap_rows=200, cap_chars=40_000))
    for ds in grid_sets(sets):
        g = privacy.masked_grid(ds["grid"], (ds.get("private") or []) + private)
        parts.append(f"### Sheet `{ds['name']}` ({ds.get('label', '')}), a form-like sheet as lines\n"
                     + compose.grid_text({"grid": g})[:12_000])
    return "\n\n".join(parts)


def files_raw(root, metas: list[dict]) -> list[tuple[str, str]]:
    return [(m["name"], notes.text_of(root, m)) for m in metas]


def context(req: dict, sets: list[dict], root, metas: list[dict]) -> str:
    private = private_all(sets, metas)
    parts = [f"## Request\n{(req.get('prompt') or '').strip() or '(no words: read the files)'}"]
    pick = []
    if req.get("format"):
        pick.append(f"format: {req['format']} ({F.label(req['format'], 'en')})")
    if req.get("lang"):
        pick.append(f"language: {req['lang']}")
    if pick:
        parts.append("## Chosen by the user\n" + "\n".join(pick))
    t = tables_text(sets, private)
    if t:
        parts.append("## Tables\n" + t)
    if metas:
        parts.append("## FILES\n" + notes.for_prompt(root, metas, cap_chars=60_000))
    return "\n\n".join(parts)


# ---------------------------------------------------------------- understand

def understand(req: dict, sets: list[dict], root, metas: list[dict], role: dict, progress=None) -> tuple[dict, dict]:
    if not model.available():
        return fallback(req, sets, metas), {"model": None}
    blocks = [{"type": "text", "text": context(req, sets, root, metas)}] + notes.image_blocks(root, metas)
    sysu = SYSTEM_U.replace("FORMATS", ", ".join(f"{k} ({F.label(k, 'en')})" for k in F.ORDER))
    text, usage = model.ask(sysu, blocks, model=role["model"], effort=role["effort"], max_tokens=16000,
                            progress=progress, schema=SCHEMA_U)
    return normalise(jsonfix.json_from(text), req, sets, metas), usage


def normalise(out: dict, req: dict, sets: list[dict], metas: list[dict]) -> dict:
    d = out.get("doc") or {}
    fmt = req.get("format") or (d.get("format") if d.get("format") in F.FORMATS else F.guess(req.get("prompt") or ""))
    lang = req.get("lang") or (d.get("lang") if d.get("lang") in F.LANGS else build.lang_of(req.get("prompt") or ""))
    ids = {m["id"] for m in metas}
    by_name = {m["name"]: m["id"] for m in metas}
    files = []
    for f in out.get("files") or []:
        fid = f.get("file") if f.get("file") in ids else by_name.get(f.get("file"))
        if fid:
            files.append({"file": fid, "about": str(f.get("about") or "")[:300], "use": bool(f.get("use", True)),
                          "read": str(f.get("read") or "")[:40_000]})
    names = {ds["name"] for ds in sets}
    qs = []
    for i, q in enumerate(out.get("questions") or []):
        opts = [str(o)[:120] for o in q.get("options") or [] if str(o).strip()][:4]
        if len(opts) < 2 or not str(q.get("question") or "").strip():
            continue
        rec = q.get("recommended") if isinstance(q.get("recommended"), int) and 0 <= q["recommended"] < len(opts) else 0
        qs.append({"id": f"q{len(qs) + 1}", "question": str(q["question"])[:200], "options": opts,
                   "multi": bool(q.get("multi")), "recommended": rec})
    return {"summary": str(out.get("summary") or "")[:1500],
            "doc": {"title": str(d.get("title") or "")[:120], "format": fmt, "lang": lang,
                    "audience": str(d.get("audience") or "")[:200], "period": str(d.get("period") or "")[:80]},
            "files": files, "data": [x for x in out.get("data") or [] if x.get("dataset") in names][:16],
            "questions": qs[:4], "suggest": [str(s)[:300] for s in out.get("suggest") or []][:4]}


QUESTIONS = {
    "learning": [
        (("Who reads it?", "谁会看？"), (["Supervisor and mentor", "HR or the training team", "Just me"], ["主管和导师", "HR 或培训组", "自己存档"]), False, 0),
        (("How long?", "篇幅？"), (["Short (2-3 pages)", "Standard (4-6 pages)", "Full (7-10 pages)"], ["精简（2-3 页）", "标准（4-6 页）", "完整（7-10 页）"]), False, 1),
        (("What should it stress?", "重点写什么？"), (["What I learned", "Use at work", "Assessment results", "Next steps"], ["学到的内容", "工作中的应用", "考核结果", "下一步计划"]), True, 0),
    ],
    "weekly": [
        (("Who reads it?", "谁会看？"), (["My supervisor", "Supervisor and mentor", "My team"], ["主管", "主管和导师", "团队"]), False, 0),
        (("How much detail?", "写多详细？"), (["Brief: one page", "Detailed: two pages"], ["精简：一页", "详细：两页"]), False, 0),
        (("Show each item's status?", "每项写明进展状态？"), (["Yes, a status per item", "No, plain list"], ["是，每项标注状态", "否，简单列出"]), False, 0),
    ],
    "minutes": [
        (("Who receives the minutes?", "纪要发给谁？"), (["The attendees", "Management", "The whole team"], ["参会人", "管理层", "全体成员"]), False, 0),
        (("How much detail?", "记录详细程度？"), (["Decisions and actions only", "Full discussion record"], ["只记决定和行动", "完整记录讨论"]), False, 1),
        (("End with a one-paragraph summary?", "结尾加一段话总结？"), (["Yes", "No"], ["是", "否"]), False, 0),
    ],
    "probation": [
        (("Which outcome do you ask for?", "申请的结果？"), (["Confirm as planned", "Confirm with a development plan"], ["按期转正", "转正并附发展计划"]), False, 0),
        (("Who reads it?", "谁会看？"), (["Line manager, mentor and HR", "Line manager only"], ["主管、导师和 HR", "仅主管"]), False, 0),
        (("How long?", "篇幅？"), (["Short (3 pages)", "Full (5-6 pages)"], ["精简（3 页）", "完整（5-6 页）"]), False, 0),
    ],
    "report": [
        (("Who reads it?", "谁会看？"), (["The person who decides", "People who work by it", "The customer"], ["做决定的人", "照着做的人", "客户"]), False, 0),
        (("How long?", "篇幅？"), (["Short (1-2 pages)", "Standard (3-5 pages)"], ["精简（1-2 页）", "标准（3-5 页）"]), False, 0),
    ],
    "catalog": [
        (("Which look?", "哪种版式？"),
         (["Family: series pages with a comparison table", "Spread: one product per landscape page",
           "Lineup: a grid of cards", "Brochure: one portrait page per product"],
          ["系列对照（竖版）", "一页一款（横版）", "产品一览（网格）", "手册：一页一款（竖版）"]), False, 0),
        (("Who is it for?", "给谁看？"),
         (["Customers and distributors", "Internal review"], ["客户与渠道", "内部评审"]), False, 0),
    ],
}


def fallback(req: dict, sets: list[dict], metas: list[dict]) -> dict:
    """No key: the format and language by rules, what was found per section, the fixed questions."""
    text = " ".join([req.get("prompt") or ""] + [m["name"] for m in metas] + [ds.get("label", "") for ds in sets])
    fmt = req.get("format") or F.guess(text)
    lang = req.get("lang") or build.lang_of(req.get("prompt") or "" or text)
    zh = lang == "zh"
    qs = []
    if not req.get("format"):
        order = [fmt] + [k for k in F.ORDER if k != fmt]
        qs.append({"id": "q1", "question": "要写哪种文档？" if zh else "Which document is it?",
                   "options": [F.label(k, lang) for k in order], "multi": False, "recommended": 0})
    for (q_en, q_zh), (o_en, o_zh), multi, rec in QUESTIONS[fmt]:
        qs.append({"id": f"q{len(qs) + 1}", "question": q_zh if zh else q_en, "options": o_zh if zh else o_en,
                   "multi": multi, "recommended": rec})
    n_files, n_tabs = len(metas), len(tidy_sets(sets)) + len(grid_sets(sets))
    found = []
    if n_files:
        found.append(f"{n_files} 份文件" if zh else f"{n_files} file(s)")
    if n_tabs:
        found.append(f"{n_tabs} 张表" if zh else f"{n_tabs} table(s)")
    what = ("、".join(found) if zh else " and ".join(found)) or ("你的请求" if zh else "your request")
    if zh:
        summary = (f"将根据{what}整理一份{F.label(fmt, 'zh')}。未设置模型密钥：按规则把文件内容归入各章节，保留原文措辞，"
                   "不翻译、不改写、不补数字；设置任一模型密钥后由模型撰写（同事用 ASCEND_API_KEY，即 Ascend Model Plaza "
                   "models.ascend.huawei.com；也可用 OPENVAULT_KEY、DEEPSEEK_API_KEY 或 DASHSCOPE_API_KEY）。")
    else:
        summary = (f"I will lay out a {F.label(fmt, 'en').lower()} from {what}. No model key is set, so the files are "
                   "sorted into the sections by rules in their own words: nothing is translated, rewritten or added. "
                   "Any model key gives a written document: colleagues use ASCEND_API_KEY (the Ascend Model Plaza, "
                   "models.ascend.huawei.com); OPENVAULT_KEY, DEEPSEEK_API_KEY or DASHSCOPE_API_KEY work too.")
    return {"summary": summary,
            "doc": {"title": "", "format": fmt, "lang": lang, "audience": "", "period": ""},
            "files": [{"file": m["id"], "about": f"{m['kind']}, {m.get('chars', 0):,} " + ("字符" if zh else "characters"),
                       "use": True, "read": ""} for m in metas],
            "data": [{"dataset": ds["name"], "about": ds.get("label", ""), "use": True} for ds in sets],
            "questions": qs, "suggest": []}


def answers_text(und: dict | None, answers: dict | None) -> str:
    if not answers:
        return ""
    lines = []
    for q in (und or {}).get("questions") or []:
        a = answers.get(q["id"])
        if a in (None, "", []):
            continue
        lines.append(f"- {q['question']} -> {', '.join(a) if isinstance(a, list) else a}")
    if str(answers.get("_note") or "").strip():
        lines.append(f"- Anything else: {str(answers['_note']).strip()[:2000]}")
    return "## The user's answers (follow them)\n" + "\n".join(lines) if lines else ""


def settle(und: dict | None, answers: dict | None, req: dict) -> dict:
    """Format and language from the request, the understanding and the answers (a format label answers q1)."""
    d = (und or {}).get("doc") or {}
    fmt = req.get("format") or d.get("format") or "learning"
    labels = {F.label(k, l).lower(): k for k in F.ORDER for l in F.LANGS}
    for a in (answers or {}).values():
        for v in (a if isinstance(a, list) else [a]):
            if str(v or "").strip().lower() in labels and not req.get("format"):
                fmt = labels[str(v).strip().lower()]
    lang = req.get("lang") or d.get("lang") or "en"
    return {"format": fmt, "lang": lang, "pack": req.get("pack") or F.FORMATS[fmt]["pack"], "title": d.get("title") or ""}


# ---------------------------------------------------------------- write, check, repair

def write_context(o: dict) -> str:
    parts = [f"## What the document is for\n{(o.get('prompt') or '').strip() or '(not stated: read the files)'}",
             f"## Format: {F.label(o['format'], 'en')}\n{F.outline_text(o['format'], o['lang'])}"]
    if o.get("title"):
        parts.append(f"## Working title\n{o['title']}")
    if o.get("answers"):
        parts.append(o["answers"])
    if o.get("tables"):
        parts.append("## Tables\n" + o["tables"])
    if o.get("files_text"):
        parts.append("## The user's files (masked)\n" + o["files_text"])
    from deck_engine.memory import prompt_for
    from deck_engine.studio.work.memory import papers_ok
    remembered = prompt_for(str(o.get("prompt") or ""), agent="doc", budget=600,
                            root=o.get("store") or None, project=str(o.get("project") or ""),
                            papers_ok=papers_ok())
    if remembered:
        parts.append("## Remembered\n" + remembered)
    return "\n\n".join(parts)


def prepare(spec: dict, o: dict) -> dict:
    """The model's spec made safe and consistent: kind, pack, language; no pictures from paths or URLs."""
    if not isinstance(spec, dict):
        raise build.BuildError("the model did not return a document")
    spec["kind"] = "doc"
    spec.setdefault("meta", {})
    spec["meta"]["lang"] = o["lang"]
    spec["style"] = {"pack": o["pack"]}
    body = [b for b in spec.get("body") or [] if isinstance(b, dict)]
    spec["body"] = [b for b in body if not (b.get("type") == "image" and b.get("src"))]
    return compose.fit_pack(spec)


STRUCT = {"level", "ratio", "width", "number", "decimals", "totals", "recommended"}


def untraced(spec: dict, sets: list[dict], free_text: str) -> list[dict]:
    """Figures in the body and meta that trace to no table cell and no file: [{block, figure, text}]."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in STRUCT}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    meta = {k: v for k, v in (spec.get("meta") or {}).items() if k in ("title", "subtitle", "short_title", "to")}
    pseudo = {"slides": [strip(b) for b in spec.get("body") or []] + [meta]}
    rows = {ds["name"]: ds["rows"] for ds in tidy_sets(sets)}
    out = trace.check(pseudo, rows, free_text)
    n = len(spec.get("body") or [])
    return [{"block": u["slide"] if u["slide"] < n else -1, "figure": u["figure"], "text": u["text"][:160]} for u in out]


def leaks(spec: dict, private: list[dict]) -> list[dict]:
    """Identifiers (ID, staff, account numbers, emails, phones) printed in the document: always a fail."""
    blob = json.dumps({"meta": spec.get("meta"), "body": spec.get("body")}, ensure_ascii=False)
    return [{"kind": p["kind"], "masked": p["masked"]} for p in private
            if p["kind"] in privacy.IDS and len(p["value"]) >= 4 and p["value"] in blob]


def problems(spec: dict, o: dict) -> dict:
    return {"errors": schema.validate(spec), "untraced": untraced(spec, o["sets"], o["free"]),
            "leaks": leaks(spec, o["private"]),
            "placeholder": bool(re.search(r"\b(TODO|TBD|XXX)\b|待补|lorem ipsum", json.dumps(spec, ensure_ascii=False), re.I))}


def repair_lines(res: dict) -> list[str]:
    lines = [f"Schema: {e}" for e in res["errors"][:20]]
    lines += [f"Untraced figure {u['figure']} in body[{u['block']}] ('{u['text'][:80]}'): use the exact figure from a table or file, or drop it"
              for u in res["untraced"][:20]]
    lines += [f"A {x['kind']} ({x['masked']}) is printed: remove it" for x in res["leaks"]]
    if res["placeholder"]:
        lines.append("Placeholder text left in: remove TODO, TBD, XXX, 待补")
    return lines


def needs_repair(res: dict) -> bool:
    return bool(res["errors"] or res["untraced"] or res["leaks"] or res["placeholder"])


def _ask(o: dict, user: str, stage=None, progress=None) -> tuple[dict, dict]:
    role = o["roles"]["write"]
    text, usage = model.ask(system_write(o["lang"], o["pack"]), user, model=role["model"], effort=role["effort"],
                            max_tokens=32000, progress=progress, schema=SCHEMA_W if provider.is_direct() else None)
    return jsonfix.json_from(text), usage


def write(o: dict, stage=None, progress=None) -> dict:
    """The document: model write plus repair rounds, or the rules composer. Returns
    {spec, gaps, usage, rounds, untraced, leaks, notes}."""
    stage = stage or (lambda *a, **k: None)
    if o.get("format") == "catalog":
        from doc_studio.catalog.source import write as catalog_write
        return catalog_write(o, stage=stage, progress=progress)
    if not model.available():
        stage("write", "running", "no model key: laying out your files by rules")
        spec = compose.compose(o["format"], o["lang"], o.get("prompt") or "", o["files"], o["sets"], o["private"],
                               o["pack"])
        stage("write", "done", f"{sum(1 for b in spec['body'] if b.get('type') == 'heading' and b.get('level') == 1)} section(s) from your files")
        return _finish(spec, o, [], 0, stage, gaps=[])
    stage("write", "running", f"{who(o['roles']['write'])} is writing")
    raw, usage = _ask(o, write_context(o), progress=progress)
    gaps = [str(g)[:200] for g in raw.pop("studio_gaps", []) or []][:8]
    spec = prepare(raw, o)
    stage("write", "done", f"{len(spec['body'])} blocks")
    return _repair(spec, o, [usage], stage, progress, gaps)


def revise(o: dict, spec: dict, instruction: str, stage=None, progress=None) -> dict:
    stage = stage or (lambda *a, **k: None)
    if spec.get("kind") == "catalog" or o.get("format") == "catalog":
        from doc_studio.catalog.source import revise as catalog_revise
        return catalog_revise(o, spec, instruction, stage=stage, progress=progress)
    if not model.available():
        raise build.BuildError("changes in words " + NEEDS_A_MODEL)
    stage("write", "running", f"{who(o['roles']['write'])} is making the change")
    user = (write_context(o) + "\n\n## The current document spec\n" + json.dumps(spec, ensure_ascii=False)
            + f"\n\n## Change requested\n{instruction.strip()}\n\nReply with the whole revised spec.")
    raw, usage = _ask(o, user, progress=progress)
    gaps = [str(g)[:200] for g in raw.pop("studio_gaps", []) or []][:8]
    new = prepare(raw, o)
    stage("write", "done", f"{len(new['body'])} blocks")
    return _repair(new, o, [usage], stage, progress, gaps)


def _repair(spec: dict, o: dict, usage: list, stage, progress, gaps) -> dict:
    stage("check", "running")
    res = problems(spec, o)
    rounds = 0
    while needs_repair(res) and rounds < build.REPAIRS:
        rounds += 1
        stage("check", "running", f"repair round {rounds}: {len(repair_lines(res))} problem(s)")
        user = ("## The document spec\n" + json.dumps(spec, ensure_ascii=False) + "\n\n## Fix these problems the checker found\n"
                + "\n".join(f"- {x}" for x in repair_lines(res)[:40]) + "\n\n" + write_context(o)
                + "\n\nReply with the whole corrected spec.")
        try:
            raw, u = _ask(o, user, progress=progress)
        except model.ModelError as e:
            stage("check", "running", f"repair stopped: {e}")
            break
        usage.append(u)
        raw.pop("studio_gaps", None)
        cand = prepare(raw, o)
        cres = problems(cand, o)
        if len(repair_lines(cres)) <= len(repair_lines(res)):
            spec, res = cand, cres
    return _finish(spec, o, usage, rounds, stage, gaps, res)


def _finish(spec, o, usage, rounds, stage, gaps, res=None) -> dict:
    res = res or problems(spec, o)
    if res["errors"]:
        raise build.BuildError("the document does not validate: " + "; ".join(res["errors"][:4]))
    stage("check", "done", "every figure traced, no identifier printed" if not needs_repair(res)
          else f"{len(res['untraced'])} untraced figure(s), {len(res['leaks'])} identifier(s): marked draft")
    return {"spec": spec, "gaps": gaps, "usage": usage, "rounds": rounds, "untraced": res["untraced"], "leaks": res["leaks"],
            "placeholder": res["placeholder"]}
