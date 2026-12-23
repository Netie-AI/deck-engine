"""Understand the use case before generating, and say what is still missing.

    python -m deck_engine.studio.needs classify --brief "..." [--files a.xlsx b.pdf]
    python -m deck_engine.studio.needs check --brief "..." --files a.xlsx b.pdf [--lang zh] [--anyway] [--answer risks="..."]

`usecases.json` holds, per kind of document (DTRB, weekly report, site survey, ...), the sections a reader expects, what
each must show, the pictures it needs, and who can supply them. `classify` reads the brief and the file names with rules
and asks a model only when the rules disagree. `check` compares what the user gave (brief, files, tables, answers) with
what the use case needs and returns what it has and what is missing, each missing item with one question in the user's
language and whether the engine can write it (a diagram from the text, a summary from the other sections, cited web
research) or only the user can (site photos, a risk list with owners, a signed form).

Never invent a fact to fill a gap. A gap the engine cannot fill is listed on ONE checklist slide (item, why it matters,
who usually supplies it, status); the deck keeps its other pages full, and the report says the deck is incomplete
(`needs_missing`, one warn). Studio family: this module may call the studio model.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
CJK = re.compile(r"[㐀-鿿]")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".gif", ".bmp", ".tif", ".tiff"}
MARK = {"zh": "待补充", "en": "TBD"}   # both are caught by the placeholder rule in critic.py
STRONG, WEAK = 3, 1
SURE = 0.6              # below this the rules are not sure and the model may decide
MIN_SENTENCE = 30       # a keyword counts as content only inside a sentence this long (a CJK character counts twice)
MIN_FRAGMENT = 12       # a sentence of nothing but fragments this short is a list of topic words
MIN_MATERIAL = 40       # the engine needs this much text before it can draw or summarise from it


class NeedsError(ValueError):
    pass


@lru_cache(maxsize=1)
def library() -> dict:
    return json.loads((HERE / "usecases.json").read_text("utf-8"))


def usecases() -> list[dict]:
    return library()["usecases"]


def get(uid: str | None) -> dict | None:
    return next((u for u in usecases() if u["id"] == uid), None)


def lang_of(text: str, default: str = "en") -> str:
    t = str(text or "")
    if not t.strip():
        return default
    return "zh" if len(CJK.findall(t)) > len(t) * 0.15 else "en"


# ---------------------------------------------------------------- inputs

def _norm_file(f) -> dict:
    """A path, a name or {name, text, kind} -> {name, text, image}."""
    if isinstance(f, (str, Path)):
        f = {"name": str(f)}
    name = str(f.get("name") or "")
    ext = Path(name).suffix.lower()
    return {"name": Path(name).name, "ext": ext, "text": str(f.get("text") or ""),
            "image": ext in IMAGE_EXT or f.get("kind") in ("picture", "image", "photo")}


def _norm_sets(sets) -> list[dict]:
    out = []
    for ds in sets or []:
        cols = [c.get("key", "") if isinstance(c, dict) else str(c) for c in ds.get("columns") or []]
        cols += [c.get("label", "") for c in ds.get("columns") or [] if isinstance(c, dict)]
        rows = ds.get("rows")
        out.append({"name": f"{ds.get('name', '')} {ds.get('label', '')}", "cols": [c for c in cols if c],
                    "n": len(rows) if rows is not None else int(ds.get("n") or 1)})
    return out


def _pattern(alias: str) -> re.Pattern:
    if re.fullmatch(r"[A-Za-z0-9 \-]+", alias):   # ASCII: not inside a longer word
        return re.compile(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.I)
    return re.compile(re.escape(alias), re.I)


@lru_cache(maxsize=None)
def _aliases(uid: str) -> tuple:
    u = get(uid)
    return (tuple((a, _pattern(a), STRONG) for a in u["names"]["strong"])
            + tuple((a, _pattern(a), WEAK) for a in u["names"]["weak"]))


# ---------------------------------------------------------------- classify

def scores(brief: str, files: list[dict] | None = None) -> dict[str, int]:
    text = "\n".join([str(brief or "")] + [f["name"] for f in files or []])
    return {u["id"]: sum(w for _a, p, w in _aliases(u["id"]) if p.search(text)) for u in usecases()}


def _confidence(sc: dict[str, int]) -> tuple[str | None, float]:
    ranked = sorted(sc.items(), key=lambda kv: -kv[1])
    top, second = ranked[0][1], ranked[1][1]
    if top == 0:
        return None, 0.0
    return ranked[0][0], round(min(1.0, top / STRONG) * (top - second) / top, 2)   # one weak word alone is never sure


MODEL_SYSTEM = ("You classify a request for a business document into one use case. Choose from the ids given, or 'none' when "
                "the request fits none. Reply with one JSON object only: {\"id\": \"...\", \"confidence\": 0.0 to 1.0, "
                "\"reason\": \"one short sentence\"}.")


def _ask_model(brief: str, files: list[dict], candidates: list[str]) -> dict | None:
    from . import jsonfix, model
    if not model.available():
        return None
    cases = "\n".join(f"- {u['id']}: {u['label']['en']} ({'; '.join(u['names']['strong'][:4])})"
                      for u in usecases() if not candidates or u["id"] in candidates or len(candidates) < 2)
    prompt = (f"## Use cases\n{cases}\n- none: fits none of them\n\n## Request\n{brief.strip()[:2000]}\n\n"
              f"## File names\n{', '.join(f['name'] for f in files)[:600] or '(none)'}")
    try:
        text, _usage = model.ask(MODEL_SYSTEM, prompt, max_tokens=300)
        out = jsonfix.json_from(text)
    except Exception:   # noqa: BLE001  (a failed classification is "unsure", never a failed deck)
        return None
    uid = out.get("id")
    if uid == "none":
        return {"id": None, "confidence": float(out.get("confidence") or 0.5), "reason": str(out.get("reason") or "")}
    if not get(uid):
        return None
    try:
        conf = max(0.0, min(1.0, float(out.get("confidence"))))
    except (TypeError, ValueError):
        conf = 0.6
    return {"id": uid, "confidence": conf, "reason": str(out.get("reason") or "")}


def classify(brief: str, files: list | None = None, *, use_model: bool = True) -> dict:
    """{id, label, confidence, source: rules|model|none, scores}. Rules first; the model only when the rules are unsure
    and saw some signal (a brief with no use-case word at all is a plain deck, not a question for a model)."""
    fl = [_norm_file(f) for f in files or []]
    sc = scores(brief, fl)
    uid, conf = _confidence(sc)
    out = {"id": uid, "confidence": conf, "source": "rules" if uid else "none", "scores": {k: v for k, v in sc.items() if v}}
    if uid and conf < SURE and use_model:
        top = [k for k, v in sorted(sc.items(), key=lambda kv: -kv[1]) if v][:3]
        got = _ask_model(brief, fl, top)
        if got:
            out.update(id=got["id"], confidence=got["confidence"], source="model", reason=got["reason"])
    out["sure"] = bool(out["id"]) and out["confidence"] >= SURE
    out["label"] = (get(out["id"]) or {}).get("label")
    return out


# ---------------------------------------------------------------- check

def _weight(s: str) -> int:
    return len(s) + len(CJK.findall(s))


def _says(pattern: re.Pattern, text: str) -> bool:
    """A keyword inside a sentence with something said around it, not a bare list of topic words."""
    for part in re.split(r"[\n。；;!?！？]+|(?<=[a-z0-9])\.\s", text):
        part = part.strip()
        if not pattern.search(part) or _weight(part) < MIN_SENTENCE:
            continue
        if all(_weight(x.strip()) <= MIN_FRAGMENT for x in re.split(r"[,，、:：/]+", part)):
            continue   # "scope, risks, schedule": topic words, not a statement
        return True
    return False


def _sec_text(sec: dict, lang: str, key: str) -> str:
    return sec[key].get(lang) or sec[key].get("en") or ""


def _answer_for(answers: dict, sid: str) -> str:
    return str((answers or {}).get(sid) or "").strip()


def _table_state(sec: dict, sets: list[dict]) -> tuple[str, list[str]]:
    """('have'|'partial'|'none', the column groups still missing) for a section that needs a table."""
    pats = [re.compile(c, re.I) for c in sec.get("cols") or []]
    if not pats:
        return "none", []
    best: tuple[int, list[int]] | None = None
    for ds in sets:
        if not ds["n"]:
            continue
        hay = ds["cols"] + [ds["name"]]
        hit = [i for i, p in enumerate(pats) if any(p.search(h) for h in hay)]
        if len(hit) == len(pats):
            return "have", []
        if hit and (best is None or len(hit) > len(best[1])):
            best = (len(hit), hit)
    if best and 0 in best[1]:   # the first group names the table: the table is there, parts of it are not
        return "partial", [i for i in range(len(pats)) if i not in best[1]]
    return "none", list(range(len(pats)))


PART_NAMES = {   # what a missing column group means to the user, by the words the pattern holds
    "owner": ("责任人", "owner"), "close": ("关闭日期", "close date"), "date": ("日期", "date"),
    "qty": ("数量", "quantity"), "result": ("结果", "result"), "contract": ("合同数量", "contract quantity"),
    "deliver": ("实际交付", "delivered quantity"),
}


def _who(sec: dict, lang: str) -> str:
    r = library()["roles"].get(sec.get("who") or "")
    return (r.get(lang) or r["en"]) if r else ""


def _part_label(pattern: str, lang: str) -> str:
    low = pattern.lower()
    for key, (zh, en) in PART_NAMES.items():
        if key in low or (key == "owner" and "负责" in low) or (key == "close" and "关闭" in low) \
                or (key == "date" and "日期" in low) or (key == "qty" and "数量" in low) \
                or (key == "result" and "结果" in low) or (key == "deliver" and "交付" in low):
            return zh if lang == "zh" else en
    return "其余列" if lang == "zh" else "the other columns"


def _content(uc: dict, brief: str) -> str:
    """The brief without the name of the document it asks for ("DTRB deck", "工勘报告"): asking for a risk list is not
    giving one, so the request's own words must not count as content."""
    for a, p, w in _aliases(uc["id"]):
        if w == STRONG:
            brief = p.sub(" ", brief)
    return brief


def _material(brief: str, files: list[dict], answers: dict) -> int:
    return _weight(brief) + sum(_weight(f["text"]) for f in files) + sum(_weight(str(v)) for v in (answers or {}).values())


def _how(uc: dict, key: str | None, lang: str, kb: list[str]) -> str:
    h = library()["hows"][key or "user"][lang]
    near = [m for m in kb if any(a.lower() in m.lower() for a in uc["kb_archetypes"])]
    return h + (f" ({'layout from the knowledge base: ' if lang == 'en' else '版式取自知识库：'}{near[0]})" if key in ("diagram", "chart") and near else "")


def _check_section(sec: dict, uc: dict, brief: str, files: list[dict], sets: list[dict], answers: dict, lang: str,
                   writer: bool, kb: list[str]) -> tuple[str, dict | None]:
    """('have'|'derived'|'missing', the missing item)"""
    if sec["detect"] == "__never__":
        return "derived", None
    sid = sec["id"]
    if _answer_for(answers, sid):
        return "have", {"via": "answer"}
    pat = re.compile(sec["detect"], re.I)
    table_need = bool(sec.get("cols"))
    parts: list[str] = []
    if table_need:
        state, gone = _table_state(sec, sets)
        if state == "have":
            return "have", {"via": "table"}
        if state == "partial":
            parts = [_part_label(sec["cols"][i], lang) for i in gone]
    fname = [f for f in files if f["name"] and (pat.search(f["name"]) or (sec.get("files") and re.search(sec["files"], f["name"], re.I)))]
    ftext = [f for f in files if f["text"] and pat.search(f["text"])]
    long = sec.get("long")
    if long:   # a section that needs real material: a file holding enough text, or a long brief
        if any(_weight(f["text"]) >= long for f in files) or (_weight(brief) >= long and _says(pat, brief)):
            return "have", {"via": "text"}
    elif not parts:
        if fname or ftext:
            return "have", {"via": "file"}
        if not table_need and _says(pat, brief):
            return "have", {"via": "brief"}
    # missing
    ev = sec.get("evidence") or []
    gen = sec.get("gen")
    can = bool(gen) and writer and (_material(brief, files, answers) >= MIN_MATERIAL or gen == "web")
    if gen == "summary":
        can = can and _material(brief, files, answers) >= MIN_MATERIAL
    what = _sec_text(sec, lang, "show")
    if parts:
        what = (f"缺少：{'、'.join(parts)}。" if lang == "zh" else f"still lacking: {', '.join(parts)}. ") + what
    ask = _sec_text(sec, lang, "ask")
    if parts:
        ask = (f"{_sec_text(sec, lang, 'title')}里缺少{'、'.join(parts)}，能补上吗？" if lang == "zh"
               else f"The {_sec_text(sec, lang, 'title').lower()} lacks {', '.join(parts)}. Can you add them?")
    item = {"kind": "section", "section": sid, "title": _sec_text(sec, lang, "title"), "what": what,
            "why": _sec_text(sec, lang, "why"), "ask": ask, "can_generate": can, "evidence": ev,
            "how": _how(uc, gen if can else None, lang, kb) if can else _how(uc, "user", lang, kb)}
    if parts:
        item["partial"] = True
        item["parts"] = parts
    item["who"] = _who(sec, lang)
    return "missing", item


def _check_pictures(uc: dict, files: list[dict], lang: str) -> tuple[list[dict], list[dict]]:
    """(drawn by the engine, missing from the user). Photos and signed forms always come from the user."""
    drawn = [{"id": p["id"], "title": p["title"][lang], "how": library()["hows"]["diagram"][lang]}
             for p in uc["pictures"] if p["source"] == "engine"]
    wanted = [p for p in uc["pictures"] if p["source"] == "user"]
    images = [f for f in files if f["image"]]
    pool = images + ([f for f in files if f["ext"] == ".pdf"] if any(p["how"] == "signed" for p in wanted) else [])
    left, missing = list(pool), []
    unmatched: list[dict] = []
    for p in wanted:   # a file named for the picture counts first
        pat = re.compile(p["name"], re.I)
        hit = next((f for f in left if pat.search(f["name"])), None)
        if hit:
            left.remove(hit)
        else:
            unmatched.append(p)
    for p in unmatched:   # then any other picture fills a gap in order (the user can say which is which later)
        if left:
            left.pop(0)
        else:
            missing.append({"kind": "picture", "section": p["id"], "title": p["title"][lang],
                            "what": p["title"][lang], "why": (p.get("why") or {}).get(lang, ""), "ask": p["ask"][lang], "can_generate": False,
                            "who": _who(p, lang),
                            "evidence": ["photos"], "how": library()["hows"][p["how"]][lang]})
    return drawn, missing


def check(usecase, brief: str = "", files: list | None = None, sets: list | None = None, kb_matches: list | None = None,
          *, answers: dict | None = None, lang: str | None = None, writer: bool = True) -> dict:
    """What the use case needs against what the user gave.

    usecase: an id, or the dict classify() returns. files: paths, names or {name, text}. sets: studio datasets.
    kb_matches: archetype names the knowledge base found. answers: {section id: the user's reply}. writer False means no
    model will write the deck, so nothing can be drawn or summarised for the user (every gap needs the user).
    -> {usecase, label, lang, have, missing, optional_missing, drawn, ready, blocking, questions}
    ready is True when the engine can write every gap itself; a gap only the user can fill blocks it."""
    uid = usecase.get("id") if isinstance(usecase, dict) else usecase
    uc = get(uid)
    if not uc:
        return {"usecase": None, "label": None, "lang": lang or lang_of(brief), "have": [], "missing": [], "optional_missing": [],
                "drawn": [], "ready": True, "blocking": 0, "questions": [], "note": "no use case: nothing to check"}
    lang = lang or lang_of(brief, "en")
    brief = _content(uc, brief)
    fl = [_norm_file(f) for f in files or []]
    st = _norm_sets(sets)
    kb = [m if isinstance(m, str) else " ".join(str(m.get(k, "")) for k in ("archetype", "purpose", "name")) for m in kb_matches or []]
    ans = answers or {}
    have, missing, optional = [], [], []
    for sec in uc["sections"]:
        state, item = _check_section(sec, uc, brief, fl, st, ans, lang, writer, kb)
        if state == "missing":
            missing.append(item)
        else:
            have.append({"section": sec["id"], "title": _sec_text(sec, lang, "title"),
                         "via": (item or {}).get("via", "derived")})
    for sec in uc.get("optional") or []:
        state, item = _check_section(sec, uc, brief, fl, st, ans, lang, writer, kb)
        if state == "missing":
            optional.append({**item, "optional": True})
    drawn, pics = _check_pictures(uc, fl, lang)
    for p in pics:
        if _answer_for(ans, p["section"]):
            continue
        missing.append(p)
    blocking = sum(1 for m in missing if not m["can_generate"])
    return {"usecase": uc["id"], "label": uc["label"][lang], "lang": lang, "medium": uc["medium"], "have": have,
            "missing": missing, "optional_missing": optional, "drawn": drawn, "ready": blocking == 0, "blocking": blocking,
            "audience": uc["audience"], "packs": uc["packs"], "density": uc["density"], "kb_archetypes": uc["kb_archetypes"],
            "questions": [m["ask"] for m in missing if m["ask"]]}


# ---------------------------------------------------------------- generate anyway

def placeholder_text(item: dict, lang: str) -> str:
    return f"{MARK[lang]}: {item['what']}"


def placeholders(result: dict) -> list[dict]:
    """The gaps only the user can fill, as marked placeholders. Never content."""
    lang = result.get("lang") or "en"
    return [{"section": m["section"], "title": m["title"], "text": placeholder_text(m, lang)}
            for m in result.get("missing") or [] if not m["can_generate"]]


CHECKLIST = {"zh": {"title": "生成前还缺的信息", "kicker": "待提供",
                    "message": "以下信息补齐后，相关页面才能据实写出",
                    "cols": ("缺少的信息", "为什么重要", "通常由谁提供", "状态"), "none": "未提供", "part": "部分提供"},
             "en": {"title": "Information still needed", "kicker": "Open items",
                    "message": "The related pages can be written from facts once these are supplied",
                    "cols": ("What is missing", "Why it matters", "Who usually provides it", "Status"), "none": "Not provided",
                    "part": "Partly provided"}}


def needs_missing(result: dict) -> list[dict]:
    """The gaps only the user can fill, as report rows: {section, item, why, who, status}. Facts come from the use case."""
    lang = result.get("lang") or "en"
    c = CHECKLIST[lang]
    out = []
    for m in result.get("missing") or []:
        if m["can_generate"]:
            continue
        item = m["title"] + (f" ({'、'.join(m['parts'])})" if m.get("parts") else "")
        out.append({"section": m["section"], "item": item, "why": m.get("why") or "",
                    "who": m.get("who") or "", "status": c["part"] if m.get("partial") else c["none"]})
    return out


def checklist_slide(rows: list[dict], lang: str) -> dict:
    """One dense native table. It carries no placeholder marker: it is the page that says what is missing."""
    c = CHECKLIST[lang]
    keys = ("item", "why", "who", "status")
    return {"layout": "auto", "kicker": c["kicker"], "title": c["title"], "message": c["message"],
            "blocks": [{"type": "table", "style": "lines",
                        "columns": [{"key": k, "label": lb} for k, lb in zip(keys, c["cols"])],
                        "rows": [{k: r[k] for k in keys} for r in rows]}]}


def ensure_checklist(spec: dict, result: dict) -> tuple[dict, list[str]]:
    """Add ONE checklist slide for the gaps only the user can fill (before the closing slide). Returns (spec, section ids
    listed). Idempotent. Never a page per gap: the other slides keep the evidence that exists."""
    rows = needs_missing(result)
    if not rows:
        return spec, []
    lang = result.get("lang") or "en"
    slides = list(spec.get("slides") or [])
    if any(s.get("title") == CHECKLIST[lang]["title"] for s in slides):
        return spec, []
    at = len(slides) - 1 if slides and slides[-1].get("layout") == "closing" else len(slides)
    out = dict(spec)
    out["slides"] = slides[:at] + [checklist_slide(rows, lang)] + slides[at:]
    return out, [r["section"] for r in rows]


def prompt_text(result: dict | None, answers: dict | None = None) -> str:
    """The deck call's brief on structure: what the use case needs, what the user said about gaps, what not to invent."""
    if not result or not result.get("usecase"):
        return ""
    uc = get(result["usecase"])
    lang = result.get("lang") or "en"
    secs = [f"- {_sec_text(s, lang, 'title')}: {_sec_text(s, lang, 'show')}" for s in uc["sections"]]
    out = [f"## Use case: {result['label']}",
           f"Audience: {uc['audience']}. A reader of this kind of document expects these sections, in this order:", *secs]
    gaps = [m for m in result.get("missing") or [] if not m["can_generate"]]
    if gaps:
        out.append("The user has not given these, so do NOT write them, do not invent facts for them and do not write 待补充 or TBD "
                   "pages; the studio adds one checklist slide listing them: " + "; ".join(m["title"] for m in gaps) + ".")
    write = [m for m in result.get("missing") or [] if m["can_generate"]]
    if write:
        out.append("You may write these from the brief and files alone (no new facts): "
                   + "; ".join(f"{m['title']} ({m['how']})" for m in write) + ".")
    given = [f"- {k}: {v}" for k, v in (answers or {}).items() if str(v).strip()]
    if given:
        out += ["What the user told us for those sections (their own words, use as given):", *given]
    return "\n".join(out)


# ---------------------------------------------------------------- CLI

def _read_file(path: str) -> tuple[dict, list[dict]]:
    """A file on disk -> ({name, text}, datasets). Reads what it can with no model; names always count."""
    from . import data as D
    p = Path(path)
    f: dict = {"name": p.name, "text": ""}
    sets: list[dict] = []
    if not p.is_file():
        return f, sets
    ext, blob = p.suffix.lower(), p.read_bytes()
    try:
        if ext in (".xlsx", ".xlsm", ".csv", ".tsv", ".json"):
            sets = D.parse(p.name, blob, set())
        elif ext in (".txt", ".md", ".markdown", ".vtt", ".srt"):
            f["text"] = blob.decode("utf-8-sig", errors="replace")[:200000]
        elif ext == ".docx":
            from . import notes
            f["text"] = notes._docx(blob)[:200000]
        elif ext == ".pptx":
            from . import notes
            f["text"] = notes._pptx(blob)[:200000]
        elif ext == ".pdf":
            from .. import pdfread
            with pdfread.open_pdf(blob) as pdf:
                f["text"] = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))[:200000]
    except Exception:   # noqa: BLE001  (an unreadable file still counts by its name)
        pass
    return f, sets


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.needs", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("classify", "check"):
        sp = sub.add_parser(name)
        sp.add_argument("--brief", default="")
        sp.add_argument("--files", nargs="*", default=[])
        sp.add_argument("--no-model", action="store_true", help="rules only")
        sp.add_argument("--json", action="store_true")
    ck = sub.choices["check"]
    ck.add_argument("--use-case", help="skip classification: one of " + ", ".join(u["id"] for u in usecases()))
    ck.add_argument("--lang", choices=["zh", "en"])
    ck.add_argument("--answer", action="append", default=[], metavar="SECTION=TEXT", help="the user's reply for a section")
    ck.add_argument("--anyway", action="store_true", help="show the placeholders a 'generate anyway' deck would carry")
    a = ap.parse_args(argv)
    files, sets = [], []
    for path in a.files:
        f, s = _read_file(path)
        files.append(f)
        sets += s
    cl = classify(a.brief, files, use_model=not a.no_model)
    if a.cmd == "classify":
        print(json.dumps(cl, ensure_ascii=False, indent=1) if a.json else f"{cl['id'] or 'no use case'} ({cl['source']}, {cl['confidence']})")
        return 0
    uid = a.use_case or (cl["id"] if cl["sure"] else None) or cl["id"]
    answers = dict(x.split("=", 1) for x in a.answer if "=" in x)
    res = check(uid, a.brief, files, sets, answers=answers, lang=a.lang)
    res["classified"] = cl
    if a.anyway:
        res["placeholders"] = placeholders(res)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res["ready"] else 2
    print(f"{res['label'] or 'no use case'} (confidence {cl['confidence']}, {cl['source']})")
    for h in res["have"]:
        print(f"  have     {h['title']} [{h['via']}]")
    for m in res["missing"]:
        print(f"  MISSING  {m['title']}: {m['ask']}  ->  {'engine can: ' if m['can_generate'] else 'only you: '}{m['how']}")
    for m in res["optional_missing"]:
        print(f"  optional {m['title']}")
    print("ready" if res["ready"] else f"not ready: {res['blocking']} gap(s) only you can fill")
    return 0 if res["ready"] else 2


if __name__ == "__main__":
    sys.exit(main())
