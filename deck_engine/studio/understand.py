"""One glance before any slide: what the user wants, what the data is, what to ask.

The understanding call reads the request, every dataset (form-like sheets as a cell grid with
personal values masked), the reference slides as pictures, and returns: a short summary, the deck
settings it would choose, a cell-anchored mapping that turns form-like sheets into tidy tables
(extract.py reads the numbers, the model only names labels), data to add, and two to five
questions with options. The user answers them all at once; the answers go into the deck call.

Without a model key the same result comes from rules: the automatic extractor and a fixed set of
questions, so the flow is the same with or without Claude.
"""
from __future__ import annotations

import json
import re

from . import data as D
from . import extract, formats, jsonfix, model, notes, privacy, refs

SYSTEM = """You are the analyst inside a deck studio. Before any slide is written you read the user's request, their data
and any reference slides, and you decide what deck to make and what to ask. You never write slides here.

Rules
- Understand first: who the deck is for, what it must make them do or know, which data proves it.
- Form-like sheets (marked FORM) are layouts such as payslips, invoices or report pages. Map them to tidy tables in
  "extract": one row per sheet when several sheets share a layout (add a column with source "sheet" to name the row,
  e.g. the month), one table per form otherwise. Each column reads a number (or text) next to a label cell: copy the
  label exactly as it appears in the grid into "anchor", say where the value is ("right" on the same row or "below" in
  the same column) and which one ("nth": 1 for the first number after the label, 2 for the second). Never type a
  value: the studio reads every value from the cell. Leave out personal identifiers (they appear as [kind]).
  Use snake_case keys, a plain label, and a unit when the sheet shows one or it is obvious (RM, %, kg).
- Tidy tables need no extract. For every dataset say in "data" what it is and whether the deck should use it.
- "questions": two to five, only questions whose answer changes the deck (purpose and audience, the decision asked,
  which comparison matters, length, speaker notes, what to leave out). Never ask what the request or data already
  says. Each has two to four short options, the one you recommend first ("recommended": 0). Write them in the
  language of the request.
- "suggest": up to four concrete additions or fixes to the data that would make the deck stronger (a missing month,
  a target to compare against, a breakdown), or none.
- "reference": when reference slides are given, describe what to mirror: the slide types in order, chart kinds,
  density (words and zones per page), title style, and colours as #RRGGBB (main accent first, then background).
  Map each reference slide to the closest engine layout in "slide_types" (cover, agenda, section, statement,
  dashboard, chart_drivers, exhibits, table, framework, diagram_side, columns, split, panels, closing, quote).
  Never copy logos, wordmarks or company names. Leave it empty when there are no references.
- FILES are the user's documents and pictures (weekly reports, notes, minutes, summaries, screenshots, photos of
  whiteboards or certificates). Read them all and connect them: the same project, person or week across files is
  one thing. For every file say in "files" what it is and whether the deck should use it. For a file whose pictures
  are shown, write in "read" every word and number on them, in reading order, exactly as printed (OCR), then one line
  on what the picture shows; leave "read" empty for files with no pictures. Never invent a figure the files lack.
- "photo": a short English search phrase for a cover photo that fits the deck (e.g. "parachute in clouds",
  "city skyline at dusk", "factory floor"), or "" when a photo would not help (a dense review, a data report).
- "summary": two or three plain sentences to the user: what you understood, what the deck will show and from which
  data and files. Mention any table you mapped from a form-like sheet.
- "deck.format" is one of: FORMATS. Pick the closest to the request.
Reply with the JSON object only."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "deck", "data", "files", "extract", "reference", "suggest", "questions", "photo"],
    "properties": {
        "summary": {"type": "string"},
        "deck": {"type": "object", "additionalProperties": False,
                 "required": ["title", "format", "audience", "lang", "slides"],
                 "properties": {"title": {"type": "string"}, "format": {"type": "string", "enum": formats.ORDER},
                                "audience": {"type": "string"}, "lang": {"type": "string", "enum": ["en", "zh"]},
                                "slides": {"type": "integer"}}},
        "data": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                            "required": ["dataset", "about", "use"],
                                            "properties": {"dataset": {"type": "string"}, "about": {"type": "string"},
                                                           "use": {"type": "boolean"}}}},
        "files": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                             "required": ["file", "about", "use", "read"],
                                             "properties": {"file": {"type": "string"}, "about": {"type": "string"},
                                                            "use": {"type": "boolean"}, "read": {"type": "string"}}}},
        "photo": {"type": "string"},
        "extract": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "label", "about", "sheets", "columns"],
            "properties": {
                "name": {"type": "string"}, "label": {"type": "string"}, "about": {"type": "string"},
                "sheets": {"type": "array", "items": {"type": "string"}},
                "columns": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["key", "label", "source", "anchor", "direction", "nth", "kind", "unit"],
                    "properties": {"key": {"type": "string"}, "label": {"type": "string"},
                                   "source": {"type": "string", "enum": ["anchor", "sheet"]},
                                   "anchor": {"type": "string"}, "direction": {"type": "string", "enum": ["right", "below"]},
                                   "nth": {"type": "integer"}, "kind": {"type": "string", "enum": ["number", "text"]},
                                   "unit": {"type": "string"}}}}}}},
        "reference": {"type": "object", "additionalProperties": False,
                      "required": ["summary", "palette", "patterns", "slide_types"],
                      "properties": {"summary": {"type": "string"}, "palette": {"type": "array", "items": {"type": "string"}},
                                     "patterns": {"type": "array", "items": {"type": "string"}},
                                     "slide_types": {"type": "array", "items": {"type": "string"}}}},
        "suggest": {"type": "array", "items": {"type": "string"}},
        "questions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "question", "options", "multi", "recommended"],
            "properties": {"id": {"type": "string"}, "question": {"type": "string"},
                           "options": {"type": "array", "items": {"type": "string"}},
                           "multi": {"type": "boolean"}, "recommended": {"type": "integer"}}}},
    },
}

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
LAYOUTS = {"cover", "agenda", "section", "statement", "dashboard", "chart_drivers", "exhibits", "table", "framework",
           "diagram_side", "columns", "split", "panels", "closing", "quote", "auto", "grid", "stack", "spotlight"}


def system() -> str:
    return SYSTEM.replace("FORMATS", ", ".join(f"{k} ({formats.FORMATS[k]['label']})" for k in formats.ORDER))


def _grid_text(ds: dict, cap: int = 500) -> str:
    g = privacy.masked_grid(ds["grid"], ds.get("private") or [])
    cells = [f"{extract.a1(r, c)}={v}" for r, row in enumerate(g) for c, v in enumerate(row) if v not in (None, "")]
    more = f" ... ({len(cells) - cap} more cells)" if len(cells) > cap else ""
    return "; ".join(cells[:cap]) + more


def context(req: dict, sets: list[dict], ref_metas: list[dict], note_root=None, note_metas: list[dict] | None = None) -> str:
    fmt = formats.get(req.get("format"))
    parts = [f"## Request\n{(req.get('prompt') or '').strip() or '(no words: infer the purpose from the data)'}"]
    if fmt:
        parts.append(f"The user picked the format: {fmt['label']} ({fmt['about']})")
    if req.get("pack"):
        parts.append(f"The user picked the look: {req['pack']}.")
    tidy = [ds for ds in sets if not ds.get("grid") and not ds.get("extracted")]
    forms = [ds for ds in sets if ds.get("grid")]
    if tidy:
        parts.append("## Tidy tables\n" + D.for_prompt(tidy, cap_rows=30, cap_chars=20_000))
    for ds in forms:
        found = extract.pairs(ds["grid"])
        parts.append(f"## FORM `{ds['name']}` ({ds['label']}), sheet {ds.get('sheet') or '-'}\nCells: {_grid_text(ds)}\n"
                     f"Labelled numbers found automatically: "
                     + "; ".join(f"{lab} = {x} at {addr}" for lab, x, _, addr in found[:60]))
    if any(ds.get("private") for ds in sets):
        kinds = sorted({p["kind"] for ds in sets for p in ds.get("private") or []})
        parts.append(f"## Personal data found and masked\n{', '.join(kinds)}. The deck must not print identifiers.")
    note_metas = note_metas or []
    if note_metas:
        pics = [f"`{m['name']}` (id {m['id']}, {m['images']} picture(s))" for m in note_metas if m.get("images")]
        parts.append(f"## FILES ({len(note_metas)})\n" + notes.for_prompt(note_root, note_metas, cap_chars=50_000)
                     + (f"\n\nPictures follow for: {', '.join(pics)}." if pics else ""))
    if not sets and not note_metas:
        parts.append("## Data\nNone uploaded: the deck may use only figures the request gives.")
    if ref_metas:
        parts.append(f"## Reference slides\n{len(ref_metas)} reference file(s); their slides follow as pictures.")
    return "\n\n".join(parts)


_PICTURE_ASK = (
    "This is one slide or one photo. Read the words you can see. If it is a diagram, list the title, "
    "the steps or phases, the time axis, each duration, and the footer notes. Say that it is one picture, "
    "not separate icons. Do not invent a number. Do not tell anyone to remove the background."
)


def _picture_uris(blocks: list[dict]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    label = ""
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            label = str(block.get("text") or "")[:160]
        elif block.get("type") == "image":
            src = block.get("source") or {}
            data = src.get("data") or ""
            if data:
                media = src.get("media_type") or "image/jpeg"
                out.append((label, f"data:{media};base64,{data}"))
    return out[:4]


def read_pictures(blocks: list[dict]) -> str:
    """Ask the vision model what each picture is. A failure stays on the page as text, not a crash."""
    lines = []
    for i, (label, uri) in enumerate(_picture_uris(blocks), 1):
        try:
            text, _usage = model.see(_PICTURE_ASK, [uri], max_tokens=1200)
            lines.append(f"Picture {i} ({label}): {text.strip()[:2000]}")
        except model.ModelError as e:
            lines.append(f"Picture {i} ({label}): not read ({e}). Keep this picture on the slide.")
    return "\n".join(lines)


def run(req: dict, sets: list[dict], ref_root, ref_metas: list[dict], role: dict, progress=None,
        note_root=None, note_metas: list[dict] | None = None) -> tuple[dict, dict]:
    """(result, usage). Uses rules when there is no model key."""
    note_metas = note_metas or []
    if not model.available():
        return fallback(req, sets, ref_metas, note_metas), {"model": None}
    blocks = [{"type": "text", "text": context(req, sets, ref_metas, note_root, note_metas)}]
    if note_metas:
        blocks += notes.image_blocks(note_root, note_metas)
    if ref_metas:
        blocks += refs.model_blocks(ref_root, ref_metas)
    reading = read_pictures(blocks)
    if reading and isinstance(blocks[0], dict):
        blocks[0]["text"] += "\n\n## Pictures, read by the vision model\n" + reading
    text, usage = model.ask(system(), blocks, model=role["model"], effort=role["effort"], max_tokens=16000,
                            progress=progress, schema=SCHEMA)
    return normalise(jsonfix.json_from(text), req, sets, note_metas), usage


def normalise(out: dict, req: dict, sets: list[dict], note_metas: list[dict] | None = None) -> dict:
    names = {ds["name"] for ds in sets}
    ids = {m["id"] for m in note_metas or []}
    files = [{"file": f["file"], "about": str(f.get("about") or "")[:300], "use": bool(f.get("use", True)),
              "read": str(f.get("read") or "")[:40_000]}
             for f in out.get("files") or [] if isinstance(f, dict) and f.get("file") in ids]
    deck = out.get("deck") or {}
    fmt = deck.get("format") if deck.get("format") in formats.FORMATS else (req.get("format") or "review")
    qs = []
    for i, q in enumerate(out.get("questions") or []):
        opts = [str(o).strip()[:120] for o in q.get("options") or [] if str(o).strip()][:4]
        if not str(q.get("question") or "").strip() or len(opts) < 2:
            continue
        rec = q.get("recommended") if isinstance(q.get("recommended"), int) and 0 <= q["recommended"] < len(opts) else 0
        qs.append({"id": f"q{len(qs) + 1}", "question": str(q["question"]).strip()[:240], "options": opts,
                   "multi": bool(q.get("multi")), "recommended": rec})
    ref = out.get("reference") or {}
    ref = {"summary": str(ref.get("summary") or "")[:1200],
           "palette": [c for c in ref.get("palette") or [] if isinstance(c, str) and HEX.match(c)][:6],
           "patterns": [str(p)[:200] for p in ref.get("patterns") or []][:10],
           "slide_types": [t for t in ref.get("slide_types") or [] if t in LAYOUTS][:30]}
    return {
        "summary": str(out.get("summary") or "").strip()[:1500],
        "deck": {"title": str(deck.get("title") or "")[:160], "format": fmt, "audience": str(deck.get("audience") or "")[:160],
                 "lang": deck.get("lang") if deck.get("lang") in ("en", "zh") else _lang(req, sets),
                 "slides": max(3, min(40, int(deck.get("slides") or 10)))},
        "data": [{"dataset": d["dataset"], "about": str(d.get("about") or "")[:300], "use": bool(d.get("use", True))}
                 for d in out.get("data") or [] if isinstance(d, dict) and d.get("dataset") in names],
        "files": files,
        "photo": re.sub(r"[^\w\s-]", "", str(out.get("photo") or ""))[:60].strip(),
        "extract": [m for m in out.get("extract") or [] if isinstance(m, dict) and m.get("sheets")][:6],
        "reference": ref if (ref["summary"] or ref["slide_types"]) else None,
        "suggest": [str(s).strip()[:240] for s in out.get("suggest") or [] if str(s).strip()][:4],
        "questions": qs[:5],
    }


def _lang(req: dict, sets: list[dict]) -> str:
    from .build import lang_of
    return lang_of(req.get("prompt") or "")


# ---------------------------------------------------------------- no model

def fallback(req: dict, sets: list[dict], ref_metas: list[dict], note_metas: list[dict] | None = None) -> dict:
    note_metas = note_metas or []
    zh = _lang(req, sets) == "zh"
    fmt = req.get("format") or _guess_format(req.get("prompt") or "")
    forms = [ds for ds in sets if ds.get("grid")]
    tidy = [ds for ds in sets if not ds.get("grid") and not ds.get("extracted")]
    made = [ds for ds in sets if ds.get("extracted")]
    bits = []
    if tidy:
        bits.append(f"{len(tidy)} table(s) ({', '.join(ds['label'] for ds in tidy[:3])})")
    if forms:
        bits.append(f"{len(forms)} form-like sheet(s), read label by label into {len(made) or 'no'} table(s)")
    if note_metas:
        bits.append(f"{len(note_metas)} file(s) of notes and documents")
    summary = ("I will build a " + formats.FORMATS[fmt]["label"].lower() + " deck"
               + (" from " + " and ".join(bits) if bits else " from the figures in your request") + ". "
               + "No provider is set, so the slides lay out the data as it is; set OPENVAULT_KEY for a written storyline"
               + (" and to read the reference slides" if ref_metas else "")
               + (" and the words on your pictures" if any(m.get("images") for m in note_metas) else "") + ".")
    if zh:
        summary = f"将用{'、'.join(bits) or '请求中的数字'}制作一份{formats.FORMATS[fmt]['label']}。未设置模型密钥：按数据原样排版；设置 OPENVAULT_KEY 可由模型撰写故事线。"
    qs = [
        {"id": "q1", "question": "这份演示的用途是？" if zh else "What is this deck for?",
         "options": [formats.FORMATS[k]["label"] for k in ([fmt] + [k for k in formats.ORDER if k != fmt])][:4],
         "multi": False, "recommended": 0},
        {"id": "q2", "question": "谁会看？" if zh else "Who will see it?",
         "options": ["管理层", "客户", "团队", "自己"] if zh else ["Management", "A client or partner", "My team", "Just me"],
         "multi": False, "recommended": 0},
        {"id": "q3", "question": "篇幅？" if zh else "How long?",
         "options": ["短（5-7页）", "标准（8-12页）", "完整（13-20页）"] if zh else ["Short (5-7 slides)", "Standard (8-12)", "Full (13-20)"],
         "multi": False, "recommended": 1},
        {"id": "q4", "question": "需要演讲备注吗？" if zh else "Speaker notes?",
         "options": ["需要，每页一段讲稿", "不需要"] if zh else ["Yes, a short script per slide", "No"],
         "multi": False, "recommended": 1 if fmt not in ("progress", "defense") else 0},
    ]
    suggest = []
    for ds in sets:
        if ds.get("extracted") and len(ds["rows"]) < 3:
            suggest.append(f"{ds['label']}: {len(ds['rows'])} period(s) only; add more to show a trend.")
    return {"summary": summary, "deck": {"title": "", "format": fmt, "audience": "", "lang": "zh" if zh else "en", "slides": 10},
            "data": [{"dataset": ds["name"], "about": ds.get("about", ""), "use": not ds.get("grid")} for ds in sets],
            "files": [{"file": m["id"], "about": f"{m['kind']}, {m.get('chars', 0):,} characters", "use": True, "read": ""}
                      for m in note_metas],
            "photo": PHOTO_GUESS.get(fmt, ""),
            "extract": [], "reference": None, "suggest": suggest[:4], "questions": qs}


PHOTO_GUESS = {"pitch": "city skyline at dusk", "minimal": "mountain landscape", "defense": "parachute in clouds"}


def _guess_format(text: str) -> str:
    t = text.lower()
    rules = [("defense", r"probation|defen[cs]e|appraisal|performance review|转正|答辩|述职|绩效"),
             ("pitch", r"pitch|investor|fundrais|startup|融资|路演"), ("proposal", r"proposal|propose|quotation|tender|建议书|方案书|报价"),
             ("progress", r"internship|intern\b|training|progress|probation|实习|培训|进展"),
             ("report", r"report|analysis|research|研究|分析报告"), ("minimal", r"keynote|talk|speech|演讲")]
    return next((k for k, rx in rules if re.search(rx, t)), "review")


# ---------------------------------------------------------------- applying the result

def apply(result: dict, sets: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """(new tidy datasets from the model's mapping, names of automatic ones they replace, notes).
    A mapping that finds under half its cells is dropped and the automatic reading stays."""
    taken = {ds["name"] for ds in sets}
    made, notes = [], []
    for m in result.get("extract") or []:
        try:
            ds = extract.build(m, sets, taken, "model")
        except D.DataInputError as e:
            notes.append(str(e))
            continue
        if extract.coverage(ds) < 0.5:
            notes.append(f"{ds['label']}: most labels were not found, kept the automatic reading instead")
            taken.discard(ds["name"])
            continue
        carry_private(ds, sets)
        made.append(ds)
    covered = {n for ds in made for n in ds["extracted"]["from"]}
    drop = [ds["name"] for ds in sets
            if (ds.get("extracted") or {}).get("method") == "auto" and set(ds["extracted"]["from"]) & covered]
    return made, drop, notes


def carry_private(ds: dict, sets: list[dict]) -> None:
    """An extracted table keeps the personal values of the sheets it was read from, when it holds them."""
    by = {x["name"]: x for x in sets}
    src = [p for n in (ds.get("extracted") or {}).get("from", []) for p in (by.get(n) or {}).get("private") or []]
    vals = {str(v) for r in ds["rows"] for v in r.values() if v not in (None, "")}
    have = privacy.scan_rows(ds["rows"])
    seen = {(p["kind"], p["value"]) for p in have}
    ds["private"] = have + [p for p in src if p["value"] in vals and (p["kind"], p["value"]) not in seen]


def mark_raw(sets: list[dict]) -> list[dict]:
    """Form-like sheets that a tidy table was read from become role "raw" (kept, not bound). Returns the changed ones."""
    covered = {n for ds in sets for n in (ds.get("extracted") or {}).get("from", [])}
    changed = []
    for ds in sets:
        if not ds.get("grid"):
            continue
        want = "raw" if ds["name"] in covered else "data"
        if ds.get("role", "data") != want:
            ds["role"] = want
            changed.append(ds)
    return changed


def answers_text(result: dict | None, answers: dict | None) -> str:
    """The questions and the user's answers, for the deck call."""
    if not answers:
        return ""
    result = result or {}
    lines = []
    for q in result.get("questions") or []:
        a = answers.get(q["id"])
        if a in (None, "", []):
            continue
        a = ", ".join(a) if isinstance(a, list) else str(a)
        lines.append(f"- {q['question']} -> {a}")
    if str(answers.get("_note") or "").strip():
        lines.append(f"- Anything else: {str(answers['_note']).strip()[:2000]}")
    return "## The user's answers (follow them)\n" + "\n".join(lines) if lines else ""


def settle(result: dict | None, answers: dict | None, req: dict) -> dict:
    """Deck options from the understanding and the answers: format, slides, notes, audience, lang."""
    r = (result or {}).get("deck") or {}
    out = {"format": req.get("format") or r.get("format") or "review", "slides": r.get("slides"), "notes": False,
           "audience": r.get("audience") or "", "lang": r.get("lang") or "", "title": r.get("title") or ""}
    labels = {formats.FORMATS[k]["label"].lower(): k for k in formats.ORDER}
    for a in (answers or {}).values():
        vals = a if isinstance(a, list) else [a]
        for v in vals:
            s = str(v or "").strip().lower()
            if s in labels:
                out["format"] = labels[s]
            m = re.search(r"(\d+)\s*-\s*(\d+)", s)
            if m and ("slide" in s or "页" in s or "(" in s):
                out["slides"] = round((int(m.group(1)) + int(m.group(2))) / 2)
            if re.search(r"script|speaker|notes|讲稿|备注", s) and not re.match(r"^(no|不)", s):
                out["notes"] = True
    return out
