"""Template first: pick a real KB page for what the slide has to say, then fill its own shapes.

The older path (kb_deck.py) wrote the slide first and then pasted it over a blanked JPG of whatever page came
closest, and the normal generator never opened the KB at all: every deck came out in one house style. Here:

    1. index    every editable KB page (kb_editable: native boxes, tables, charts) with its card (what, intent, use),
                its business moment and document types (dissect), and how often it was used before (the ledger)
                dissect also records how the page's parts relate, which fields it needs and from which document, and
                what really came before and after it in its own deck
    2. story    brief + materials -> one claim per slide, each with a moment, in the order real decks of that kind run;
                gather: the facts each slide needs with the document they are in, the gaps as questions, conflicts
    3. pick     per slide the best pages for that moment; one model call chooses for the whole deck, never the same page
                or the same background picture twice, and pages used by earlier decks go to the back of the queue
    4. fill     one model call per slide: every text slot, table cell, chart point and picture of that page, with its
                position, size and character budget. The old words are shown masked with digits as #, as a hint of the
                role only; a slot left with its old words is refused
    5. check    engine governance + figures traced to the materials + (when set) a look at the picture; the slide is
                filled again with the findings, or moves to its next page

    python -m deck_engine.studio.kb_fill index    --kb /kb                       (counts per moment, no model)
    python -m deck_engine.studio.kb_fill dissect  --kb /kb --state /state         (one model call per 20 pages, resumable)
    python -m deck_engine.studio.kb_fill build brief.json [...] --kb /kb --state /state -o out [--jobs 3]

Templates, their words and pictures stay in the KB folder; output is the user's (law 2). Studio family (law 3).
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import copy
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

from . import jsonfix, photos, provider, spend

MOMENTS = {
    "cover": "first page of a deck",
    "agenda": "contents page",
    "section": "chapter divider",
    "exec_summary": "the answer on one page: conclusion, key figures, asks",
    "business_insight": "what the market or the customer is telling us, so what",
    "market_trend": "trend or forecast with drivers",
    "kpi_dashboard": "several KPIs with status against target",
    "status_progress": "progress of work packages, traffic lights",
    "comparison": "options or products side by side",
    "spec_table": "specifications, bill of materials, parameters in a table",
    "architecture": "layered solution or software architecture",
    "topology_network": "network, cabling or cluster topology",
    "hardware_detail": "a device or cabinet with callouts",
    "process_flow": "steps of a process or a workflow",
    "roadmap_timeline": "phases, milestones, dates",
    "org_raci": "team, interfaces, responsibilities",
    "risk_issue": "risks or issues with owner and action",
    "root_cause": "cause chain, fishbone, five whys",
    "cost_commercial": "price, budget, margin, scope and revenue lines",
    "case_study": "customer case or scene photos with results",
    "capability_map": "matrix or map of capabilities, scenarios, services",
    "value_props": "three to six selling points or principles",
    "training_concept": "explains one concept to learners",
    "site_survey": "room, floor plan, power, cooling, weight, access",
    "action_plan": "who does what by when, decisions needed",
    "closing": "last page",
}
DOC_TYPES = ("dtrb", "proposal", "monthly_review", "training", "report", "incident", "site_survey", "product_intro", "probation", "other")
# When the exact moment has too few pages left, these say nearly the same thing.
NEAR = {
    "exec_summary": ("kpi_dashboard", "value_props", "business_insight"), "business_insight": ("market_trend", "value_props", "capability_map"),
    "market_trend": ("business_insight", "kpi_dashboard", "roadmap_timeline"), "kpi_dashboard": ("exec_summary", "status_progress", "comparison"),
    "status_progress": ("kpi_dashboard", "roadmap_timeline", "risk_issue"), "comparison": ("spec_table", "capability_map", "value_props"),
    "spec_table": ("comparison", "hardware_detail", "cost_commercial"), "architecture": ("capability_map", "topology_network", "process_flow"),
    "topology_network": ("architecture", "hardware_detail"), "hardware_detail": ("spec_table", "topology_network", "case_study"),
    "process_flow": ("roadmap_timeline", "architecture", "training_concept"), "roadmap_timeline": ("process_flow", "status_progress"),
    "org_raci": ("capability_map", "process_flow", "action_plan"), "risk_issue": ("comparison", "status_progress", "action_plan"),
    "root_cause": ("process_flow", "training_concept", "comparison"), "cost_commercial": ("spec_table", "comparison", "kpi_dashboard"),
    "case_study": ("hardware_detail", "value_props"), "capability_map": ("architecture", "value_props", "comparison"),
    "value_props": ("capability_map", "business_insight", "comparison"), "training_concept": ("process_flow", "architecture", "comparison"),
    "site_survey": ("topology_network", "hardware_detail", "spec_table"), "action_plan": ("roadmap_timeline", "status_progress", "process_flow"),
    "section": ("cover",), "closing": ("cover", "section"), "agenda": ("section",), "cover": (),
}
GENERIC = re.compile(r"^\W*(contents?|agenda|目\s*录|thank\s*you\.?|谢谢[!！]?|q\s*&\s*a|step|phase|no\.?|vs\.?|and|or|#+|[a-z])\W*$", re.I)
CJK = re.compile(r"[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def units(s: str) -> float:
    """Text width in character cells: a Chinese character is 1, a Latin one 0.55."""
    return sum(1.0 if CJK.match(c) else 0.55 for c in s if c != "\n")


class Masker:
    """What may be shown to a model of a template's old words: names on the mask list gone, digits as #."""

    def __init__(self, path: str | None):
        terms = []
        if path and Path(path).is_file():
            for ln in Path(path).read_text("utf-8", "replace").splitlines():
                t = re.split(r"[=\t|]", ln.strip())[0].strip()
                if len(t) >= 2 and not t.startswith("#"):
                    # a short name counts as a word of its own: "LTA" is in no "Delta", and still in 新加坡LTA项目
                    terms.append(rf"(?<![A-Za-z]){re.escape(t)}(?![A-Za-z])" if t.isascii() and len(t) <= 4 else re.escape(t))
        self.rx = re.compile("|".join(sorted(terms, key=len, reverse=True)), re.I) if terms else None

    def __call__(self, s: str) -> str:
        s = self.rx.sub("NAME", s) if self.rx else s
        s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "MAIL", s)
        return re.sub(r"\d", "#", s)


# ------------------------------------------------------------------ 1. index

def slots_of(slide: dict) -> dict:
    """Text, table, chart and picture slots of a canvas page, each with an id that names its box."""
    out = {"text": [], "table": [], "chart": [], "pic": []}
    for i, b in enumerate(slide.get("boxes") or []):
        area = float(b.get("w", 0)) * float(b.get("h", 0))
        if b.get("image"):
            out["pic"].append({"id": f"p{i}", "i": i, "area": round(area, 3), "src": b["image"].get("src", "")})
        elif b.get("chart"):
            out["chart"].append({"id": f"c{i}", "i": i, "area": round(area, 3)})
        elif b.get("table"):
            out["table"].append({"id": f"g{i}", "i": i, "area": round(area, 3)})
        elif str(b.get("text") or "").strip() and units(str(b["text"]).strip()) >= 0.5:
            t = str(b["text"])
            size = float(b.get("size") or 24)
            w, h = float(b.get("w", 0.1)) * 1920, float(b.get("h", 0.05)) * 1080
            lines = max(1, int(h / (size * 1.2) + 0.25))
            room = lines * max(1.0, w / size) * 0.92
            have = units(t)
            vertical = w < size * 1.9 and h > size * 2.5      # one character per line, top to bottom
            top = h / (size * 1.2) if vertical else max(have, min(room, have * 1.6 + 4))
            out["text"].append({"id": f"t{i}", "i": i, "role": b.get("role") or "text", "max": max(1, round(top)),
                                "have": round(have, 1), "vertical": vertical, "lines": len([x for x in t.split("\n") if x.strip()])})
    return out


LOG_PAGE = re.compile(r"\blogs?\b|terminal|console|code (block|screenshot)|document page|word document|pasted", re.I)


def index(kb: Path, state: Path | None = None, min_quality: int = 3, min_fidelity: float = 70.0, why: dict | None = None) -> list[dict]:
    """Every page that can be filled. `why` counts the pages each rule drops, so nothing is lost in silence."""
    why = why if why is not None else {}

    def drop(name):
        why[name] = why.get(name, 0) + 1
    cards = sqlite3.connect(f"file:{kb/'cards.sqlite'}?mode=ro&immutable=1", uri=True)
    edit = sqlite3.connect(f"file:{kb/'editable.sqlite'}?mode=ro&immutable=1", uri=True)
    cards.row_factory = sqlite3.Row
    page_cards = {r["id"].replace("local/", "", 1): r for r in cards.execute("SELECT * FROM cards WHERE level='page'")}
    assets = {r["id"]: r for r in cards.execute("SELECT * FROM cards WHERE level='asset'")}
    src = {}
    inv = kb / "inventory.csv"
    if inv.is_file():
        import csv
        for r in csv.DictReader(inv.open(encoding="utf-8")):
            src[r["item"]] = r["path"]
    labels = {}
    if state and (state / "templates.sqlite").is_file():
        d = sqlite3.connect(state / "templates.sqlite")
        try:
            labels = {r[0]: (r[1], json.loads(r[2] or "[]"), r[3], json.loads(r[4] or "[]"), r[5] or "") for r in d.execute("SELECT ref, moment, doc_types, when_to_use, needs, relation FROM templates")}
        except sqlite3.Error:
            labels = {}
        d.close()
    out = []
    for ref, fid, sp, item in edit.execute("SELECT ref, fidelity, spec, item FROM editable WHERE status='done'"):
        key = ref.replace("local/", "", 1)
        c = page_cards.get(key)
        if c is None:
            drop("no card (not labelled)"); continue
        spec = json.loads(sp)
        sz = spec["meta"].get("slide_size")
        if sz and not 1.7 < sz["w"] / sz["h"] < 1.86:
            drop("not 16:9"); continue
        if (c["quality"] or 0) < min_quality:
            drop(f"quality under {min_quality}"); continue
        if (fid or 0) < min_fidelity:
            drop(f"fidelity under {min_fidelity:g}"); continue
        if c["kind"] in ("screenshot",) or LOG_PAGE.search(f"{c['nature']} {c['what_en']}"):
            drop("screenshot or log page"); continue
        slide = spec["slides"][0]
        sl = slots_of(slide)
        big_words = 0
        for p in sl["pic"]:
            a = assets.get(Path(p["src"]).stem)
            p["what"] = (a["what_en"] if a else "") or ""
            p["kind"] = a["kind"] if a else ""
            # a picture nobody labelled may be a table or screenshot of the old deck: treated as words unless it is small
            p["words"] = bool(a and a["has_text"] and a["kind"] in ("screenshot", "table", "text", "chart", "diagram")) or (a is None and p["area"] > 0.05)
            if p["words"] and p["area"] > 0.06:
                big_words += 1
        if big_words > 1:
            drop("words baked into pictures"); continue
        n = len(sl["text"])
        if n > 64 or len(slide["boxes"]) > 330:
            drop("over 64 text slots"); continue
        if n < 1 or (n < 3 and c["kind"] != "cover" and not sl["table"]):
            drop("under 3 text slots"); continue
        if any(len(slide["boxes"][t["i"]]["table"]["rows"]) > 16 or max(len(r["cells"]) for r in slide["boxes"][t["i"]]["table"]["rows"]) > 10 for t in sl["table"]):
            drop("table over 16 rows or 10 columns"); continue
        moment, types, when, needs, relation = labels.get(key, (guess_moment(c), [], "", [], ""))
        big = max((p for p in sl["pic"] if p["area"] > 0.25), key=lambda p: p["area"], default=None)
        out.append({"ref": key, "item": item, "path": src.get(item, ""), "moment": moment, "doc_types": types, "when": when, "needs": needs, "relation": relation, "kind": c["kind"],
                    "what": c["what_en"] or "", "nature": c["nature"] or "", "intent": c["intent"] or "", "use_for": c["use_for"] or "",
                    "keywords": c["keywords"] or "", "quality": c["quality"], "fidelity": fid, "slide": slide, "slots": sl,
                    "bg": big["src"] if big else "", "skeleton": skeleton(slide)})
    return out


def skeleton(slide: dict) -> str:
    """A coarse grid of where the page's boxes stand: pages that share it look like one template."""
    g = [["0"] * 12 for _ in range(7)]
    for b in slide.get("boxes") or []:
        if b.get("image") and float(b.get("w", 0)) * float(b.get("h", 0)) > 0.6:
            continue
        k = "T" if b.get("table") else "C" if b.get("chart") else "I" if b.get("image") else "x"
        cx, cy = float(b.get("x", 0)) + float(b.get("w", 0)) / 2, float(b.get("y", 0)) + float(b.get("h", 0)) / 2
        g[min(6, max(0, int(cy * 7)))][min(11, max(0, int(cx * 12)))] = k
    return "".join("".join(r) for r in g)


def alike(a: str, b: str) -> float:
    used = [(x, y) for x, y in zip(a, b) if x != "0" or y != "0"]
    return sum(x == y for x, y in used) / len(used) if used else 1.0


RULES = [("cover", r"\bcover\b|title slide"), ("agenda", r"agenda|contents|table of contents"), ("section", r"section divider|chapter"),
         ("closing", r"closing|thank"), ("root_cause", r"root cause|fishbone|five whys"), ("risk_issue", r"\brisk|issue list"),
         ("org_raci", r"\braci|organi[sz]ation chart|org chart|responsibilit"), ("roadmap_timeline", r"timeline|roadmap|milestone|gantt|schedule"),
         ("site_survey", r"site survey|floor plan|equipment room|layout plan"), ("topology_network", r"topolog|network(ing)? (diagram|plan|architecture)|cabling"),
         ("architecture", r"architect|layered|stack"), ("process_flow", r"process|flow|workflow|procedure|steps"),
         ("cost_commercial", r"\bcost|price|budget|quotation|revenue"), ("comparison", r"compar|versus|before.?after"),
         ("spec_table", r"spec|parameter|configuration|bill of material|\btable\b"), ("hardware_detail", r"product|device|server|hardware|cabinet|switch"),
         ("kpi_dashboard", r"kpi|dashboard|scorecard|metric"), ("market_trend", r"trend|forecast|growth"), ("case_study", r"\bcase\b|customer story"),
         ("training_concept", r"concept|explain|lesson|principle|tutorial|theory"), ("value_props", r"benefit|value|highlight|advantage|feature"),
         ("capability_map", r"map|matrix|landscape|portfolio|scenario")]


def guess_moment(c) -> str:
    """Rules on the card's own words, for a KB that was not classified by a model yet."""
    t = f"{c['nature']} {c['intent']} {c['what_en']}".lower()
    if c["kind"] == "cover":
        return next((m for m, rx in RULES[1:4] if re.search(rx, t)), "cover")
    return next((m for m, rx in RULES[1:] if re.search(rx, t)), "value_props")


# ------------------------------------------------------------------ model calls

LOCK = threading.Lock()
USE = collections.Counter()
RAW: list[dict] = []


def take_raw() -> list[dict]:
    """Every raw model answer since the last take, including rejected ones."""
    with LOCK:
        out = list(RAW)
        RAW.clear()
        return out


# A write page: each slot is an array or an object, never a string that hides a list.
_SLOT_PAGE = {
    "type": "object",
    "required": ["slots"],
    "additionalProperties": True,
    "properties": {
        "slots": {
            "type": "object",
            "additionalProperties": {
                "oneOf": [{"type": "array"}, {"type": "object"}],
            },
        },
        "add": {"type": "array"},
        "notes": {"type": "string"},
    },
}


def _image_media(raw: bytes | bytearray) -> str:
    """The media type of picture bytes. Preview shots are JPEG; a wrong label makes the model refuse the picture."""
    b = bytes(raw[:16])
    if b.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if b.startswith(b"RIFF") and b[8:12] == b"WEBP":
        return "image/webp"
    if b.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return "image/jpeg"


def ask(system: str, prompt: str, max_tokens: int = 8000, need: str | None = None, images: list | None = None) -> dict:
    """One JSON answer. The schema for `need` names the keys; the prompt and the check use that same schema.
    A wrapper, a bare list or a code fence is accepted. An answer that is no use is asked for again, up to three times, and the second question names
    the missing key; then provider.NotUsable. When nobody answers (provider.NobodyAnswers: every key and model was tried) it stops at once: the
    same question again would only cost calls. images: PNG/JPEG bytes of the failing page, shown on a repair."""
    from . import ask_schema
    last = None
    last_miss: list[str] = []
    schema = _SLOT_PAGE if need == "slots" else None
    if ask_schema.schema_of(need):
        line = ask_schema.prompt_of(need)
        if line not in (prompt or ""):
            prompt = (prompt or "") + "\n" + line
    tries = 3
    empty_retried = False
    for n in range(tries):
        text = ""
        usage = {}
        try:
            if last and "truncated" in str(last):
                user = prompt + "\nYour last answer was truncated. Return the full JSON object, shorter if needed."
            elif last and n == 1 and last_miss:
                user = prompt + "\nYour last answer was missing: " + ", ".join(last_miss) + ". Return JSON with those keys."
            elif last:
                user = prompt + "\nYour last answer was not valid JSON: escape quotes inside strings, or use 「」."
            else:
                user = prompt
            if images:
                import base64
                parts = [{"type": "text", "text": user}]
                for raw in images:
                    if isinstance(raw, (bytes, bytearray)):
                        parts.append({"type": "image_url", "image_url": {"url": f"data:{_image_media(raw)};base64," + base64.b64encode(raw).decode("ascii")}})
                    elif isinstance(raw, str):
                        parts.append({"type": "image_url", "image_url": {"url": raw}})
                content = parts
            else:
                content = user
            text, u = provider.complete("deck_writer", [{"role": "system", "content": system}, {"role": "user", "content": content}], max_tokens=max_tokens, schema=schema)
            usage = u if isinstance(u, dict) else {}
            with LOCK:
                USE["calls"] += 1
                USE["in"] += int(usage.get("input_tokens") or 0)
                USE["out"] += int(usage.get("output_tokens") or 0)
            if not (text or "").strip():
                raise RuntimeError("the provider returned no text")
            stop = str(usage.get("stop_reason") or "")
            cut = ask_schema.truncated(text)
            if not cut and stop in ("max_tokens", "length"):
                try:
                    ask_schema.read(text)
                except Exception:
                    cut = True
            if cut:
                with LOCK:
                    RAW.append({"need": need or "", "raw": text, "ok": False, "error": "truncated", "stop_reason": stop})
                last = ValueError("truncated")
                last_miss = []
                continue
            got = ask_schema.unwrap(ask_schema.read(text), need)
            miss = ask_schema.missing(got, need) if ask_schema.schema_of(need) else (
                [] if isinstance(got, dict) and (need is None or need in got) else ([need] if need else ["object"])
            )
            rec = {"need": need or "", "raw": text, "ok": not miss, "missing": miss}
            with LOCK:
                RAW.append(rec)
            if not miss and isinstance(got, dict):
                return got
            last_miss = list(miss)
            last = ValueError("missing: " + ", ".join(miss) if miss else "not a JSON object")
        except Exception as e:      # a cut or broken answer: ask again, then say so
            if isinstance(e, provider.ProviderError) and not e.answered:
                if e.status in (400, 413, 422):         # this question is refused, whoever is asked; another one may pass
                    raise RuntimeError(f"the model refused the question: {e}") from None
                raise provider.NobodyAnswers.of(e) from None
            last = e
            err = str(e)
            empty = (not (text or "").strip()) or "returned no text" in err or "returned no answer" in err
            with LOCK:
                RAW.append({"need": need or "", "raw": text, "ok": False,
                            "error": "truncated" if "truncated" in err else ("empty" if empty else err)})
            if empty and not empty_retried:
                empty_retried = True
                time.sleep(2)
                continue
            time.sleep(2)
    raise provider.NotUsable(f"the model gave no usable JSON: {last}")


DISSECT = """You dissect slide templates so an assistant knows when to use each page, how it connects to the rest of a deck and what information it needs.
Moments: {moments}
Document types: {types}
Where a field can come from: {sources}
For each page give:
 moment (one of the list), also (0 to 2 other moments it could serve), doc_types (1 to 3),
 when (one short sentence: use this page when ...), relation (how its parts relate: sequence, hierarchy, comparison, cause, whole and parts, trend, position, list),
 needs (3 to 7 fields a person must supply to fill it: name in a few words, type number|date|name|list|text|picture|table|series, from = one source of the list).
Judge by what the page is built to say, not by its product. Old words are masked (names hidden, digits #). Pages:
{pages}
JSON only: {{"pages": {{"1": {{"moment": "", "also": [], "doc_types": [], "when": "", "relation": "", "needs": [{{"name": "", "type": "", "from": ""}}]}}}}}}"""

SOURCES = ("purchase order", "contract or SOW", "BOQ or quotation", "meeting minutes", "site survey sheet", "network plan", "test report", "monitoring or KPI data",
           "project plan", "org or contact list", "incident ticket", "product datasheet", "public web", "ask the person")
COLS = ("ref", "moment", "doc_types", "when_to_use", "also", "relation", "needs", "before", "after", "quality", "fidelity", "text_slots", "tables", "charts",
        "pictures", "source", "by", "at")


def dissect(kb: Path, state: Path, mask: Masker, log=print, workers: int = 3, size: int = 20) -> dict:
    """One record per page: moment, relation, fields with their source document, and the real neighbours in its own deck. Resumable."""
    state.mkdir(parents=True, exist_ok=True)
    d = sqlite3.connect(state / "templates.sqlite")
    d.execute(f"CREATE TABLE IF NOT EXISTS templates({', '.join(c + (' PRIMARY KEY' if c == 'ref' else '') for c in COLS)})")
    done = {r[0] for r in d.execute("SELECT ref FROM templates")}
    rows = [t for t in index(kb) if t["ref"] not in done]
    parts = [rows[i:i + size] for i in range(0, len(rows), size)]

    def one(part):
        pages = "\n".join(
            f"{k + 1}. [{t['kind']}] {t['what'][:150]} | nature: {t['nature'][:70]} | intent: {t['intent'][:120]} | deck: {mask(folder(t['path']))} | "
            f"{len(t['slots']['text'])} texts, {len(t['slots']['table'])} tables, {len(t['slots']['chart'])} charts | words: "
            + " / ".join(mask(str(t["slide"]["boxes"][x["i"]]["text"])).replace("\n", " ")[:18] for x in t["slots"]["text"][:10]) for k, t in enumerate(part))
        try:
            o = ask("You are a careful librarian of slide templates. JSON only.", DISSECT.format(moments="; ".join(f"{k} = {v}" for k, v in MOMENTS.items()),
                    types=", ".join(DOC_TYPES), sources=", ".join(SOURCES), pages=pages), 12000, "pages").get("pages") or {}
        except RuntimeError as e:
            log(f"a batch failed and stays to do: {e}")
            return []
        return [(t, o.get(str(k + 1)) or {}) for k, t in enumerate(part)]
    n = 0
    with spend.Pool(workers) as ex:
        for got in ex.map(one, parts):
            for t, r in got:
                if not r:
                    continue
                s = t["slots"]
                needs = [{"name": str(x.get("name", ""))[:60], "type": str(x.get("type", ""))[:12], "from": x.get("from") if x.get("from") in SOURCES else "ask the person"}
                         for x in r.get("needs") or [] if isinstance(x, dict)][:8]
                d.execute(f"INSERT OR REPLACE INTO templates VALUES({','.join('?' * len(COLS))})",
                          (t["ref"], r.get("moment") if r.get("moment") in MOMENTS else t["moment"], json.dumps([x for x in r.get("doc_types") or [] if x in DOC_TYPES]),
                           str(r.get("when") or "")[:200], json.dumps([x for x in r.get("also") or [] if x in MOMENTS]), str(r.get("relation") or "")[:40],
                           json.dumps(needs, ensure_ascii=False), None, None, t["quality"], t["fidelity"], len(s["text"]), len(s["table"]), len(s["chart"]),
                           len(s["pic"]), mask(folder(t["path"])), "model", time.strftime("%Y-%m-%dT%H:%M:%S")))
                n += 1
            d.commit()
            log(f"dissected {n}/{len(rows)}")
    neighbours(kb, d)
    return {"new": n, "total": d.execute("SELECT COUNT(*) FROM templates").fetchone()[0]}


def label_patterns(pats: list[dict], state: Path | None) -> list[dict]:
    if state and (state / "templates.sqlite").is_file():
        d = sqlite3.connect(state / "templates.sqlite")
        d.execute("CREATE TABLE IF NOT EXISTS patterns(ref TEXT PRIMARY KEY, moment TEXT, doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT)")
        lab = {r[0]: r for r in d.execute("SELECT * FROM patterns")}
        for t in pats:
            r = lab.get(t["ref"])
            if r:
                t.update(moment=r[1], doc_types=json.loads(r[2] or "[]"), when=r[3], relation=r[4], needs=json.loads(r[5] or "[]"))
        d.close()
    return pats


def dissect_patterns(state: Path, log=print, size: int = 22) -> int:
    """The same record for the engine's own dense pages (table patterns)."""
    pats = patterns()
    label_patterns([], state)
    d = sqlite3.connect(state / "templates.sqlite")
    done = {r[0] for r in d.execute("SELECT ref FROM patterns")}
    todo = [t for t in pats if t["ref"] not in done]
    for i in range(0, len(todo), size):
        part = todo[i:i + size]
        pages = "\n".join(f"{k + 1}. [{', '.join(t['kinds'][:10])}] {t['what'][:200]} | example title: {t['titles']} | intent: {t['intent'][:120]}" for k, t in enumerate(part))
        o = ask("You are a careful librarian of slide templates. JSON only.", DISSECT.format(moments="; ".join(f"{k} = {v}" for k, v in MOMENTS.items()), types=", ".join(DOC_TYPES),
                sources=", ".join(SOURCES), pages=pages), 12000, "pages")["pages"]
        for k, t in enumerate(part):
            r = o.get(str(k + 1)) or {}
            if r.get("moment") in MOMENTS:
                d.execute("INSERT OR REPLACE INTO patterns VALUES(?,?,?,?,?,?)", (t["ref"], r["moment"], json.dumps([x for x in r.get("doc_types") or [] if x in DOC_TYPES]),
                          str(r.get("when") or "")[:200], str(r.get("relation") or "")[:40], json.dumps(r.get("needs") or [], ensure_ascii=False)))
        d.commit()
        log(f"dense engine pages dissected {min(i + size, len(todo))}/{len(todo)}")
    return len(todo)


def neighbours(kb: Path, d: sqlite3.Connection) -> None:
    """What really came before and after each page in its own deck: the moment of page n-1 and n+1 (a fact, no model)."""
    known = dict(d.execute("SELECT ref, moment FROM templates"))
    c = sqlite3.connect(f"file:{kb/'cards.sqlite'}?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    for r in c.execute("SELECT * FROM cards WHERE level='page'"):
        known.setdefault(r["id"].replace("local/", "", 1), guess_moment(r))
    for (ref,) in d.execute("SELECT ref FROM templates").fetchall():
        head, n = ref.rsplit("/p", 1)
        d.execute("UPDATE templates SET before=?, after=? WHERE ref=?",
                  (known.get(f"{head}/p{int(n) - 1:03d}"), known.get(f"{head}/p{int(n) + 1:03d}"), ref))
    d.commit()


def flow(state: Path | None, doc_type: str) -> str:
    """The order pages really run in for this kind of document: the most common next moment after each moment."""
    if not state or not (state / "templates.sqlite").is_file():
        return ""
    d = sqlite3.connect(state / "templates.sqlite")
    if not d.execute("SELECT 1 FROM sqlite_master WHERE name = 'templates'").fetchone():        # an exported pack holds the redrawn pages only
        d.close()
        return ""
    nxt = collections.defaultdict(collections.Counter)
    for m, a, types in d.execute("SELECT moment, after, doc_types FROM templates WHERE after IS NOT NULL"):
        if a != m and (not doc_type or doc_type in (types or "")):
            nxt[m][a] += 1
    return "; ".join(f"{m} then {' or '.join(x for x, _ in c.most_common(2))}" for m, c in sorted(nxt.items(), key=lambda x: -sum(x[1].values()))[:12])


def folder(path: str) -> str:
    """The upload's own name, without staff number and date: a hint for the document type only."""
    p = path.strip("/").split("/")
    s = p[-1] if p else ""
    return re.sub(r"\.\w+$", "", s)[:50]


STORY = """Plan a dense internal business deck. Brief:
{brief}

Materials (the only source of figures and facts):
{materials}

{flow}
Plan {n} slides. Slide 1 is the cover, the last one closes with decisions or next steps (moment action_plan or closing).
Give every slide the one claim it proves, written as a full sentence title with the figure that matters, and the moment it serves.
Use at least {k} different moments; do not use one moment more than twice. Moments: {moments}
language: {lang}.
JSON only: {{"title": "deck title, short", "subtitle": "", "slides": [{{"moment": "", "title": "the claim", "points": ["3 to 6 facts from the materials this slide must show, with figures"],
"shape": "what the page should look like: table, layers, flow, 4 cards, chart ...", "keywords": "6 to 10 English words to search a template library"}}]}}"""


PICK = """Choose the template page for each slide of a deck. A good match can hold the slide's points in its own structure: a page with 4 columns for 4 parts,
a table page for rows, a flow for steps. Prefer variety: neighbours must not look alike. Do not choose a page twice.
R pages are pages of the company library drawn again in good quality: first choice wherever one fits, at least half of the content slides.
E pages are dense pages of the engine with charts, tables, cards and figures (figures, comparisons, risks, plans, money). K pages are old library pages as they
stand: covers, dividers and agendas, else only when no R or E page has the structure.
{slides}
JSON only: {{"picks": {{"1": ["best id", "second", "third"]}}}} with ids exactly as listed for that slide."""


FILL = """Fill one real slide template with new content. The layout, colours and shapes stay; only words, cells, chart figures and pictures change.
Deck: {deck}
This slide ({no} of {of}, moment {moment}): {title}
Must show: {points}
Facts found for it, with their document: {facts}
Not known (never invent these; use the slot for another fact of the materials): {missing}
Materials (every figure and name must come from here; never invent one):
{materials}

The page: {what}. Slots (position in % of the page: x y w h; max = most characters, a Latin letter counts as half):
{slots}

Rules
- language {lang}; write like a senior delivery engineer, concrete, no filler, no slogans.
- Give every text slot new words that fit its place and role (a header over a body, a label by its box, a number where the old text was a number).
  Slots in one row or column are parallel: same kind of thing, similar length. The old text (names hidden, digits as #) only shows the role; do not keep it.
- Stay under max. Use most of a body slot's room: the page must be dense. Keep line breaks where the slot had several lines (one line per point).
- A slot you truly cannot use: null (it is removed). Never write {tbc}, placeholders, or the words of the brief to the author. Drop at most 15% of the slots.
- Every chart must be given with real figures of the materials: an empty chart area is a failed page.
- The title slot holds the claim, shortened to fit.
- tables: give every row and cell as text, same number of columns; you may use fewer rows. charts: same number of series, up to the same number of categories, plain numbers.
- pictures: "keep" when the picture still fits this slide; {{"find": "3 to 5 English words"}} for another picture; "remove". A picture marked WORDS shows old text: never keep it.
{notes}
JSON only: {{"text": {{"t3": "..."}}, "tables": {{"g5": [["cell", "cell"]]}}, "charts": {{"c7": {{"categories": [], "series": [{{"name": "", "values": []}}], "unit": ""}}}}, "pics": {{"p2": "keep"}}}}"""


LOOK = """This is one slide of a finished business deck, meant to say: {title}
Look at it as a strict reviewer. List only real defects a reader would see: words on top of words or pictures, cut or overflowing text, text too faint to read,
empty boxes or holes, leftover words of an older deck that do not belong, a picture that has nothing to do with the topic, a table with blank cells.
JSON only: {{"score": 1 to 5 (5 = could be shown to a customer), "defects": ["what and where, short"]}}"""


# ------------------------------------------------------------------ the engine's own dense pages, as templates

PATTERN_FILES = ("deck_engine/house.json", "deck_engine/exemplars.json", "examples/hw-vivid-showcase.json", "examples/hw-digital-transformation.json",
                 "examples/hw-five-level-review.json", "examples/hw-iron-triangle.json", "examples/hc-review-zh.json", "examples/hw-business-review.json",
                 "examples/dms-warehouse-dense.json", "examples/portfolio-matrix.json")
STRUCT = {"type", "layout", "icon", "chart", "tone", "style", "align", "format", "key", "id", "art", "src", "licence", "fit", "tint", "col", "ring", "pack",
          "value_labels", "diagram", "variant", "lang", "kind", "color", "fill", "span", "focus", "place", "morph", "unit", "legend"}


def patterns(root: Path | None = None) -> list[dict]:
    """The finished dense slides of the house library and the examples. The old generator showed the writer 3 of them as advice;
    here each one is a page to fill, the same as a KB page."""
    from .. import sources
    root = root or Path(__file__).resolve().parents[2]
    out = []
    for f in PATTERN_FILES:
        p = root / f
        if not p.is_file():
            continue
        spec = json.loads(p.read_text("utf-8"))
        spec = {k: v for k, v in spec.items() if k in ("kind", "meta", "style", "slides", "data")}
        if sources.wants(spec):
            try:
                spec, _ = sources.resolve(spec, base_dir=p.parent)
            except Exception:
                continue
        for i, sl in enumerate(spec["slides"]):
            sl = copy.deepcopy(sl)
            ex = sl.pop("exemplar", {}) or {}
            if sl.get("layout") in ("cover", "agenda", "section", "canvas") or not sl.get("blocks") and sl.get("layout") != "closing":
                continue
            for k in ("tab", "notes", "image", "kicker"):
                sl.pop(k, None)
            kinds = [b.get("type", "") + (":" + str(b.get("chart") or b.get("diagram") or b.get("style") or "") if b.get("type") in ("chart", "diagram", "cards", "kpis") else "")
                     for b in walk_blocks(sl)]
            words_ = [x for x in _strings(sl) if units(x) >= 4]
            out.append({"ref": f"engine/{Path(f).stem}/{i + 1:02d}", "item": "engine", "path": Path(f).stem, "native": sl, "kinds": kinds, "bg": "", "slide": {"boxes": []},
                        "what": (ex.get("pattern") or f"Dense page: {', '.join(kinds)}")[:220], "nature": "dense engine page", "intent": (ex.get("use_when") or "")[:200],
                        "use_for": "", "keywords": " ".join(kinds), "quality": 5, "fidelity": 100, "kind": "chart" if any("chart" in k for k in kinds) else "table" if "table" in kinds else "diagram",
                        "skeleton": hashlib.sha1("|".join(kinds + [str(sl.get("layout"))]).encode()).hexdigest() + "0" * 44, "slots": {"text": [{}] * len(words_), "table": [k for k in kinds if k == "table"],
                        "chart": [k for k in kinds if "chart" in k], "pic": []}, "titles": str(sl.get("title", ""))[:60], "doc_types": [], "when": "", "needs": [], "relation": "",
                        "moment": "closing" if sl.get("layout") == "closing" else "kpi_dashboard"})
    return out


def polished(state: Path | None) -> list[dict]:
    """KB pages and pictures drawn again as native slides (kb_polish): the first choice, they carry the company's own page ideas."""
    f = state / "templates.sqlite" if state else None
    if not f or not f.is_file():
        return []
    try:
        from .learnkit.pack import open_sqlite
        d = open_sqlite(f)
    except Exception:
        try:
            d = sqlite3.connect(Path(f).resolve().as_uri() + "?mode=ro", uri=True)
        except sqlite3.OperationalError:
            return []
    d.row_factory = sqlite3.Row
    try:
        rows = d.execute("SELECT * FROM polished WHERE status = 'done' ORDER BY ref").fetchall()
    except sqlite3.OperationalError:
        rows = []
    d.close()
    out = []
    for r in rows:
        sl = json.loads(r["slide"])
        kinds = [b.get("type", "") + (":" + str(b.get("chart") or b.get("diagram") or b.get("style") or "") if b.get("type") in ("chart", "diagram", "cards", "kpis") else "") for b in walk_blocks(sl)]
        out.append({"ref": "kb+/" + r["ref"], "item": r["ref"].rsplit("/", 1)[0], "path": "", "native": sl, "polished": True, "kinds": kinds, "bg": "", "slide": {"boxes": []}, "what": r["pattern"] or "",
                    "nature": "redrawn KB page", "intent": r["when_to_use"] or "", "use_for": "", "keywords": f"{r['keywords'] or ''} {' '.join(kinds)}", "quality": 5, "fidelity": 100,
                    "kind": "chart" if any("chart" in k for k in kinds) else "table" if "table" in kinds else "diagram",
                    "skeleton": hashlib.sha1("|".join(kinds + [str(sl.get("layout"))]).encode()).hexdigest() + "0" * 44,
                    "slots": {"text": [{}] * len([x for x in _strings(sl) if units(x) >= 4]), "table": [k for k in kinds if k == "table"], "chart": [k for k in kinds if "chart" in k], "pic": []},
                    "titles": str(sl.get("title", ""))[:60], "doc_types": json.loads(r["doc_types"] or "[]"), "when": r["when_to_use"] or "", "needs": json.loads(r["needs"] or "[]"),
                    "relation": r["relation"] or "", "moment": r["moment"]})
    return out


def lane(t: dict) -> int:
    """0 a KB page drawn again, 1 a dense engine page, 2 an old KB page as it stands."""
    return 0 if t.get("polished") else 1 if t.get("native") else 2


def walk_blocks(sl: dict):
    for b in sl.get("blocks") or []:
        if isinstance(b, dict):
            yield b
            yield from walk_blocks(b)
            for q in b.get("panels") or b.get("columns") or []:
                if isinstance(q, dict) and q.get("blocks"):
                    yield from walk_blocks(q)


ADAPT = """Rewrite one finished, dense slide for a new topic. The page design is the value: keep it, change every word and figure.
Deck: {deck}
This slide ({no} of {of}, moment {moment}): {title}
Must show: {points}
Facts found for it, with their document: {facts}
Not known (never invent these, leave them out): {missing}
Materials (every figure and name must come from here, or be a plain difference, share or growth of figures in one line):
{materials}

The finished slide as JSON (its topic, words and figures are examples only):
{page}

Rules
- language {lang}; concrete, like a senior delivery engineer. Title: the claim with its figure, at most 2 lines; mark the one key figure as ==figure==.
- keep the same layout, the same block types in the same order and the same keys. Cards may go up or down by one, table rows between 4 and 9, chart categories as the data needs.
- if a block cannot be filled honestly from the materials, turn it into another block type that is already on this page, never into filler. A chart needs at least 3 real values.
- keep texts as long as the originals: the page must stay dense. Do not write longer than the original by more than 10%.
- icons: keep them or use one of: {icons}
- source: name the document(s) used. {label}
{slots}
{notes}
JSON only: {{"slide": {{...the whole slide...}}}}"""


def _native_slots(t: dict) -> list[dict]:
    """When polished slots are a count dict, originals live on the native slide."""
    n = t.get("native") if isinstance(t.get("native"), dict) else {}
    out, seen = [], set()
    title = str(n.get("title") or t.get("titles") or t.get("title") or "").strip()
    if title:
        out.append({"id": "title", "role": "title", "original": title, "hint": "rewrite for this user"})
        seen.add(title)
    for i, s in enumerate(list(_strings(n))[:10]):
        s = str(s or "").strip()
        if s and s not in seen and len(s) > 8:
            out.append({"id": f"b{i}", "role": "body", "original": s, "hint": "rewrite for this user"})
            seen.add(s)
    return out


def slot_list(t: dict) -> list[dict]:
    """Catalog card slots when present; else native strings. Count-dict polished slots are not a list."""
    slots = t.get("slots")
    if isinstance(slots, list):
        return [s for s in slots if isinstance(s, dict)]
    extra = t.get("catalog_slots")
    if isinstance(extra, list) and extra:
        return [s for s in extra if isinstance(s, dict)]
    return _native_slots(t)


def slot_context(t: dict) -> str:
    """Originals and confirmed-pattern hints as context only. Not words to copy."""
    lines = []
    for s in slot_list(t):
        orig = str(s.get("original") or "").strip()
        if not orig and not s.get("hint"):
            continue
        lines.append(
            f"- slot {s.get('id')} ({s.get('role')}): original as context only: {orig[:80]}; "
            f"hint={s.get('hint') or ''}; pattern_confirmed={bool(s.get('pattern_confirmed'))}"
        )
    if not lines:
        return ""
    return "Slot originals (context only; rewrite unless keep_original):\n" + "\n".join(lines[:12])


def adapt(t: dict, got: dict) -> tuple[dict, list[str]]:
    """The engine page with new content, and what is still wrong: blocks lost, too thin, old words left.

    Slot originals are context. A copy of original wording on a new user's output is a fail,
    confirmed or not, unless keep_original. Page chrome (slide image and logo boxes) is kept.
    """
    new = got.get("slide")
    if not isinstance(new, dict) or not new.get("title"):
        raise RuntimeError("no slide in the answer")
    old = t["native"]
    issues = []
    for b in walk_blocks(new):
        if b.get("type") == "chart" and b.get("chart") in ("bar", "horizontal_bar"):      # the usual name for the engine's hbar
            b["chart"] = "hbar"
    new["layout"] = old.get("layout", new.get("layout"))
    chrome = old.get("image")
    for k in ("image", "notes", "exemplar", "tab"):
        new.pop(k, None)
    if isinstance(chrome, dict) and chrome:
        new["image"] = copy.deepcopy(chrome)  # page chrome / blank; stored native is not written
    try:
        from .learnkit.pack import restore_chrome
        new = restore_chrome(new, old)
    except Exception:
        pass
    must_go = [str(s.get("original") or "").strip() for s in slot_list(t)
               if isinstance(s, dict) and not s.get("keep_original")
               and len(str(s.get("original") or "").strip()) > 8]
    if must_go:
        news = "\n".join(_strings(new))
        left = [s for s in must_go if s and s in news]
        if left:
            issues.append("old words left: " + "; ".join(left[:3]))
    a, b = len(list(walk_blocks(old))), len(list(walk_blocks(new)))
    if b < a:
        issues.append(f"the page lost blocks ({b} of {a})")
    ua, ub = sum(units(x) for x in _strings(old)), sum(units(x) for x in _strings(new))
    if ub < 0.7 * ua:
        issues.append(f"too thin: {round(ub)} characters, the finished page has {round(ua)}; add facts to cards, tables and points")
    return new, issues


# ------------------------------------------------------------------ 3. pick

GATHER = """Before a deck is written, collect what each slide needs. Deck plan with the fields its best template pages ask for:
{plan}

Documents given (each has a name and a type):
{materials}

For every slide list the facts it needs that ARE in the documents (exact value, the document it is in), and the fields that are NOT there.
Never guess. A missing field becomes a question a busy colleague can answer in one line, with the document that normally holds it.
Ask only what changes the slide: a figure, a date, an owner, a decision or a name the reader will look for. At most 12 questions for the whole deck,
the most important first ("rank": 1). One question may cover several slides or several fields of one table ("send the rack list with power and weight").
A field the slide reads well without is left out of the list.
Two documents that disagree on one fact are a conflict: list both values.
JSON only: {{"facts": [{{"slide": 1, "field": "", "value": "", "doc": ""}}], "missing": [{{"rank": 1, "slide": 1, "field": "", "ask": "", "usually_in": ""}}], "conflicts": [{{"field": "", "a": "value (doc)", "b": "value (doc)"}}]}}"""


def gather(plan: list[dict], cands: list[list[dict]], materials: str) -> dict:
    """The ask-back step: facts with their source per slide, what is missing (as questions), and conflicts between documents."""
    lines = []
    for i, s in enumerate(plan):
        need = collections.OrderedDict()
        for t in cands[i][:3]:
            for f in t.get("needs") or []:
                need.setdefault(f["name"].lower(), f)
        lines.append(f"Slide {i + 1} ({s['moment']}): {s['title']}. Shows: {'; '.join(map(str, s.get('points') or []))}. Fields: "
                     + ", ".join(f"{f['name']} ({f['type']}, from {f['from']})" for f in list(need.values())[:9]))
    o = ask("You check documents for facts and name the gaps. JSON only.", GATHER.format(plan="\n".join(lines), materials=materials), 9000, "facts")
    flat = re.sub(r"[\s,]", "", materials).lower()
    facts, unproven = [], []
    for f in o.get("facts") or []:
        if not isinstance(f, dict) or not str(f.get("value") or "").strip():
            continue
        nums = NUMBER.findall(str(f["value"]))
        (facts if all(n.replace(",", "") in flat for n in nums) else unproven).append(f)      # a figure that is not in the documents is no fact
    return {"facts": facts, "missing": questions(o.get("missing") or []), "conflicts": o.get("conflicts") or [], "refused": unproven}


def questions(raw: list, most: int = 12) -> list[dict]:
    """The questions a colleague really gets: ranked, no two about the same field, never more than one page of them."""
    out, seen = [], set()
    rank_of = lambda m: m["rank"] if isinstance(m.get("rank"), (int, float)) else 99
    for m in sorted((m for m in raw if isinstance(m, dict) and str(m.get("ask") or "").strip()), key=rank_of):
        key = re.sub(r"[\W_]+", "", str(m.get("field") or m["ask"]).lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out[:most]


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", s.lower())} - {"the", "and", "for", "with", "page", "slide", "huawei", "use", "this", "that", "deck"}


class Ledger:
    """How often each page, background picture and skeleton was used, over all decks. Kept on disk and shared: two runs at the
    same time read each other's marks, and a page is marked when a slide starts on it, not when the slide is done."""

    def __init__(self, path: Path):
        self.path = path
        self.d = {"ref": {}, "bg": {}, "item": {}}
        self._read()

    def _read(self):
        if self.path.is_file():
            try:
                self.d = json.loads(self.path.read_text("utf-8"))
            except ValueError:      # another run is writing it: keep what we have
                pass

    def _add(self, t: dict, by: int):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with LOCK, open(self.path.with_suffix(".lock"), "w") as lk:
            try:
                import fcntl
                fcntl.flock(lk, fcntl.LOCK_EX)
            except ImportError:      # Windows: one run at a time
                pass
            self._read()
            for k, v in (("ref", t["ref"]), ("bg", t["bg"]), ("item", t["item"])):
                if v:
                    self.d[k][v] = max(0, self.d[k].get(v, 0) + by)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d, indent=0), "utf-8")
            tmp.replace(self.path)

    def take(self, t: dict):
        self._add(t, 1)

    def give_back(self, t: dict):
        self._add(t, -1)

    def full(self, t: dict) -> bool:
        """A redrawn page serves one deck, an engine page two: then others have their turn."""
        return bool(t.get("native")) and self.d["ref"].get(t["ref"], 0) >= (1 if t.get("polished") else 2)

    def cost(self, t: dict) -> float:
        return 0.9 * self.d["ref"].get(t["ref"], 0) + 0.35 * self.d["bg"].get(t["bg"], 0) + 0.03 * self.d["item"].get(t["item"], 0)


KB_FIRST = {"architecture", "topology_network", "hardware_detail", "process_flow", "training_concept", "case_study", "site_survey", "capability_map",
            "org_raci", "section", "agenda", "cover"}


def rank(slide: dict, pool: list[dict], ledger: Ledger, doc_type: str, prev: list[dict]) -> list[dict]:
    m = slide.get("moment")
    want = words(f"{slide.get('keywords', '')} {slide.get('shape', '')} {slide.get('title', '')}")
    near = NEAR.get(m, ())
    out = []
    n_points = len(slide.get("points") or [])
    for t in pool:
        fixed = ("cover", "agenda", "section", "closing")
        if m in fixed or t["moment"] in fixed:
            if t["moment"] != m and not (m != "cover" and m in fixed and t["moment"] in near):
                continue
        s = 1.0 if t["moment"] == m else 0.55 - 0.08 * near.index(t["moment"]) if t["moment"] in near else 0.0
        have = words(f"{t['what']} {t['nature']} {t['intent']} {t['use_for']} {t['keywords']} {t['when']}")
        s += 0.9 * len(want & have) / max(4, len(want))
        s += 0.12 * (t["quality"] - 3) + (t["fidelity"] - 80) / 100
        if doc_type and doc_type in t["doc_types"]:
            s += 0.35           # a DTRb deck reaches for DTRb pages first
        n = len(t["slots"]["text"])
        if m not in fixed:
            s -= 0.25 if n < max(5, n_points) else 0
            s += 0.12 if 10 <= n <= 45 else 0
            s += 0.35 * min(1.0, sum(x["have"] for x in t["slots"]["text"]) / 320) if not t.get("native") else 0.3      # a page that carried little text cannot be dense
        s -= ledger.cost(t)
        if ledger.full(t):
            continue            # a dense engine page already in two decks: others first
        if m == "cover":
            big = max((float(t["slide"]["boxes"][x["i"]].get("size") or 0) for x in t["slots"]["text"]), default=0)
            s += 0.4 if big >= 48 else -0.6 if big < 34 else 0   # a cover whose biggest words are small reads as an inside page
        if t["path"] and re.search(r"ai-?luodi|deck-engine|每月|sample-review", t["path"], re.I):
            s -= 0.5            # made by this engine before: feeding on our own pages is how decks grew alike
        s -= sum(0.35 for p in prev if alike(p["skeleton"], t["skeleton"]) > 0.7)
        out.append((s, t))
    out.sort(key=lambda x: -x[0])
    return [t for _, t in out]


def describe(t: dict) -> str:
    s = t["slots"]
    if t.get("native"):
        return f"{t['moment']}, dense page [{', '.join(t['kinds'][:9])}]: {t['when'] or t['what'][:120]}"
    return (f"{t['moment']}, {t['kind']}: {t['what'][:130]}; {len(s['text'])} texts" + (f", {len(s['table'])} tables" if s["table"] else "")
            + (f", {len(s['chart'])} charts" if s["chart"] else "") + (f", {len([p for p in s['pic'] if p['area'] > .03])} pictures" if s["pic"] else ""))


# ------------------------------------------------------------------ 4. fill

def slot_lines(t: dict, mask: Masker) -> str:
    out = []
    boxes = t["slide"]["boxes"]

    def pos(b):
        return " ".join(str(round(100 * float(b.get(k, 0)))) for k in "xywh")
    for s in t["slots"]["text"]:
        b = boxes[s["i"]]
        old = mask(str(b["text"])).replace("\n", " / ")[:60]
        out.append(f"{s['id']} {'TITLE' if s['role'] == 'title' else 'text'} [{pos(b)}] max {s['max']}" + (" vertical" if s["vertical"] else "")
                   + (f" {s['lines']} lines" if s["lines"] > 1 else "") + f" {round(float(b.get('size') or 24))}px" + (" bold" if b.get("bold") else "") + f' was "{old}"')
    for s in t["slots"]["table"]:
        g = boxes[s["i"]]["table"]
        rows = [[mask(str(c.get("t", "")))[:16] for c in r["cells"]] for r in g["rows"]]
        out.append(f"{s['id']} TABLE [{pos(boxes[s['i']])}] {len(rows)} rows, was {json.dumps(rows, ensure_ascii=False)[:900]}")
    for s in t["slots"]["chart"]:
        c = boxes[s["i"]]["chart"]
        ser = c.get("series") or [{"name": c.get("title", ""), "values": c.get("values") or []}]
        out.append(f"{s['id']} CHART {c.get('chart')} [{pos(boxes[s['i']])}] {len(c.get('categories') or [])} categories, series {[mask(str(x.get('name', ''))) for x in ser]}")
    for s in t["slots"]["pic"]:
        if 0.02 < s["area"] < 0.62:
            out.append(f"{s['id']} PICTURE [{pos(boxes[s['i']])}] {'WORDS ' if s['words'] else ''}{s['what'][:80]}")
    return "\n".join(out)


def set_text(b: dict, new: str) -> None:
    lines = [x for x in str(new).replace("\r", "").split("\n")]
    if b.get("paras"):
        old = b["paras"]
        keep = [p for p in old if str(p.get("t", "")).strip()] or old
        b["paras"] = [dict(keep[min(k, len(keep) - 1)], t=ln.lstrip("•-· ").strip()) for k, ln in enumerate(lines) if ln.strip()]
    b["text"] = "\n".join(lines)
    b["fit_min"] = 0.72


def apply(t: dict, got: dict, find_pic, mask: Masker) -> tuple[dict, list[str]]:
    """The template with the new content, and what is still wrong with it (old words left, too long, wrong table shape)."""
    slide = copy.deepcopy(t["slide"])
    boxes = slide["boxes"]
    issues, kill = [], set()
    text = got.get("text") or {}
    missing = 0
    for s in t["slots"]["text"]:
        b = boxes[s["i"]]
        old = str(b["text"]).strip()
        if s["id"] in text and text[s["id"]] is None:
            kill.add(s["i"])
            continue
        new = text.get(s["id"])
        if not isinstance(new, (str, int, float)) or not str(new).strip():
            if GENERIC.match(mask(old)):
                continue
            missing += 1
            issues.append(f"{s['id']} was not given: write it or set it to null")
            kill.add(s["i"])
            continue
        new = str(new).strip()
        if new == old and units(old) >= 3 and not GENERIC.match(mask(old)):
            issues.append(f"{s['id']} still holds the old words")
        if units(new) > s["max"] * 1.12 + 1:
            issues.append(f"{s['id']} is {round(units(new))} wide, max {s['max']}")
        if s["role"] == "title":
            slide["title"] = new.replace("\n", " ")
        set_text(b, new)
    if len(kill) > max(2, 0.3 * len(t["slots"]["text"])):
        issues.append(f"{len(kill)} of {len(t['slots']['text'])} text slots are empty: the page has holes")
    now_ = sum(units(str(boxes[s["i"]].get("text") or "")) for s in t["slots"]["text"] if s["i"] not in kill)
    was = sum(s["have"] for s in t["slots"]["text"])
    if was > 60 and now_ < 0.72 * was:
        thin = [s["id"] for s in t["slots"]["text"] if s["i"] not in kill and units(str(boxes[s["i"]].get("text") or "")) < 0.6 * s["have"]]
        issues.append(f"too thin: {round(now_)} characters where the page had {round(was)}; write more in {', '.join(thin[:12])}")
    for s in t["slots"]["table"]:
        g = boxes[s["i"]]["table"]
        rows = (got.get("tables") or {}).get(s["id"])
        if not isinstance(rows, list) or not rows:
            issues.append(f"table {s['id']} was not given")
            continue
        spans = any(c.get("span") for r in g["rows"] for c in r["cells"])
        out = []
        for k, r in enumerate(rows):
            base = copy.deepcopy(g["rows"][k] if k < len(g["rows"]) else g["rows"][-1])
            r = r if isinstance(r, list) else [r]
            if len(r) != len(base["cells"]):
                issues.append(f"table {s['id']} row {k + 1} has {len(r)} cells, the template has {len(base['cells'])}")
            for j, c in enumerate(base["cells"]):
                c["t"] = str(r[j]) if j < len(r) and r[j] is not None else ""
            out.append(base)
        if spans and len(out) != len(g["rows"]):
            issues.append(f"table {s['id']} has merged cells: give exactly {len(g['rows'])} rows")
            out = (out + [dict(x, cells=[dict(c, t="") for c in x["cells"]]) for x in copy.deepcopy(g["rows"][len(out):])])[:len(g["rows"])]
        g["rows"] = out[:18]
    for s in t["slots"]["chart"]:
        c = boxes[s["i"]]["chart"]
        n = (got.get("charts") or {}).get(s["id"]) or {}
        cats, ser = n.get("categories"), n.get("series")
        if not cats or not ser or any(len(x.get("values") or []) != len(cats) for x in ser if isinstance(x, dict)):
            issues.append(f"chart {s['id']} needs categories and series with one number per category")
            kill.add(s["i"]) if not cats else None
            continue
        c["categories"] = [str(x) for x in cats]
        if c.get("series"):
            tmpl = c["series"]
            c["series"] = [dict({k: v for k, v in tmpl[min(k2, len(tmpl) - 1)].items() if k not in ("points", "labels")}, name=str(x.get("name", "")), values=x["values"]) for k2, x in enumerate(ser)]
        else:
            c["values"] = ser[0]["values"]
        if n.get("unit"):
            c["unit"] = str(n["unit"])[:12]
        for k in ("title", "notes", "annotations", "highlight", "totals", "cagr"):
            c.pop(k, None)
    for s in t["slots"]["pic"]:
        if not 0.02 < s["area"] < 0.62:
            continue
        v = (got.get("pics") or {}).get(s["id"], "remove" if s["words"] else "keep")
        if v == "keep" and s["words"]:
            v = {"find": s["what"]}
        if v == "remove":
            kill.add(s["i"])
        elif isinstance(v, dict) and v.get("find"):
            b = boxes[s["i"]]
            p = find_pic(str(v["find"]), float(b["w"]) * 16 / max(0.01, float(b["h"]) * 9))
            if p:
                b["image"] = {"src": p["src"], "licence": p.get("licence", "own"), "fit": "cover", **({"credit": p["credit"]} if p.get("credit") else {})}
            elif s["words"]:
                kill.add(s["i"])
    slide["boxes"] = [b for i, b in enumerate(boxes) if i not in kill]
    slide["original"] = True
    return slide, issues


SCALE = {"万": 1e4, "亿": 1e8, "k": 1e3, "K": 1e3, "M": 1e6, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}
FIG = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s?(万|亿|k|K|M|million|bn|billion)(?![A-Za-z]))?")


class Figures:
    """Which figures a slide may show: every number of the materials, and what a reader would work out from one line or one
    table column of them (difference, growth, share, sum, mean). Anything else was made up."""

    def __init__(self, *texts: str):
        self.p: set[float] = set()
        col: list[list[float]] = []
        for t in texts:
            for line in t.splitlines():
                cells = [c for c in line.split("|")] if "|" in line else None
                if cells:
                    row = [self._nums(c) for c in cells]
                    if len(col) != len(row):
                        self._columns(col)
                        col = [[] for _ in row]
                    for k, r in enumerate(row):
                        col[k] += r[:1]
                else:
                    self._columns(col)
                    col = []
                n = self._nums(line)
                self.p.update(n)
                if 2 <= len(n) <= 14:
                    self._pairs(n)
            self._columns(col)
            col = []

    @staticmethod
    def _nums(t: str) -> list[float]:
        out = []
        for m in re.finditer(r"\d+(?:\.\d+)?(?:,\d+(?:\.\d+)?)*", t):
            parts = m[0].split(",")
            one = len(parts) > 1 and all(len(x) == 3 and "." not in x for x in parts[1:-1]) and re.fullmatch(r"\d{3}(\.\d+)?", parts[-1]) and len(parts[0]) <= 3
            if one:
                out.append(float("".join(parts)))
            if not one or len(parts) != 2:      # 4.39,18.6 is two values; 182,195,201 may be a list of values too
                out += [float(x) for x in parts]
        return out

    def _pairs(self, n):
        self.p.add(sum(n))
        self.p.add(sum(n) / len(n))
        for i, a in enumerate(n):
            for b in n[i + 1:]:
                self.p.update((abs(a - b), a + b))
                for x, y in ((a, b), (b, a)):
                    if y:
                        self.p.update((abs(x / y - 1) * 100, x / y * 100, x / y))

    def _columns(self, col):
        for c in col:
            if 2 <= len(c) <= 40:
                self.p.update((sum(c), sum(c) / len(c), max(c) - min(c)))
                if sum(c):
                    self.p.update(x / sum(c) * 100 for x in c)

    def ok(self, shown: str, scale: str = "") -> bool:
        v = float(shown.replace(",", ""))
        d = len(shown.split(".")[1]) if "." in shown else 0
        if d == 0 and (v <= 12 or 2015 <= v <= 2035):
            return True
        tol = 0.5 * 10 ** -d + 1e-9
        k = SCALE.get(scale, 1)
        return any(abs(q - v) <= tol or (k != 1 and abs(q - v * k) <= tol * k) for q in self.p)


def _strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in ("image", "size", "color", "fill", "x", "y", "w", "h", "exemplar", "look", "decimals", "seed", "highlight", "col_weight", "width", "weight", "shape", "font", "delta", "cagr", "notes",
                         "paras", "cols", "borders", "fit_min", "line", "line_w", "radius", "opacity"):      # paras repeats the text with its line spacing
                yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
        yield str(o)


def untraced(slide: dict, ok: Figures) -> list[str]:
    """Figures on the slide that neither stand in the materials nor follow from one line of them."""
    bad = []
    for t in _strings(slide):
        t = re.sub(r"\d{4}\s*[-/.年]\s*\d{1,2}(\s*[-/.月]\s*\d{1,2}日?)?|\d{1,2}\s*月\s*\d{1,2}\s*日|\d{1,2}-\d{1,2}(?!\d)|\d{1,2}:\d{2}|\d+\s?[xX×]\s?\d+", " ", t)      # dates, times, 7x24
        for m in FIG.finditer(t):
            if not ok.ok(m[1], m[2] or ""):
                bad.append(m[0].strip())
    return sorted(set(bad))


# ------------------------------------------------------------------ pictures

NOT_COVER = {"flag", "flags", "logo", "emblem", "coat", "icon", "badge", "clipart", "cartoon", "portrait"}      # "eagle" once found a country's flag


class Pictures:
    """The KB's own photos and drawings first (by their labels), then free photos from the web (CC0, public domain, Pexels)."""

    def __init__(self, kb: Path, out: Path):
        self.kb, self.out, self.used = kb, out, collections.Counter()
        self.rows = []
        if not (kb / "cards.sqlite").is_file():         # a laptop with the redrawn pages only: no KB pictures
            return
        c = sqlite3.connect(f"file:{kb/'cards.sqlite'}?mode=ro&immutable=1", uri=True)
        self.rows = [(r[0], r[1], words(f"{r[2]} {r[3]}"), r[4], r[5]) for r in c.execute(
            "SELECT id, file, what_en, keywords, quality, kind FROM cards WHERE level='asset' AND quality>=3 AND COALESCE(has_text,0)=0 "
            "AND kind IN ('photo','illustration','device','building','people','map','cover')")]

    def find(self, query: str, ratio: float = 1.6, own: bool = False) -> dict | None:
        q = words(query)
        best = sorted(((len(q & w) / max(1, len(q)) + 0.05 * ql - 0.4 * self.used[i], i, f) for i, f, w, ql, kind in self.rows
                       if q & w and not (own and (kind not in ("photo", "cover", "building") or w & NOT_COVER))), reverse=True)
        if best and best[0][0] >= 0.62:
            with LOCK:
                self.used[best[0][1]] += 1
            return {"src": best[0][2], "licence": "own", "from": "kb"}
        return None if own else self.web(query)

    def web(self, query: str, veil: str | None = None) -> dict | None:
        hits = []
        for q in (query, " ".join(query.split()[:2]), query.split()[-1] if query.split() else query):
            try:
                hits = photos.search(q, 6)
            except Exception:
                hits = []
            if hits:
                break
        for h in sorted(hits, key=lambda h: self.used[h["id"]]):
            f = self.out / "_web" / f"{h['id']}{'-' + veil if veil else ''}.jpg"
            try:
                if not f.is_file():
                    photos.save(h["full"], f, 1920)
                    if veil:
                        veiled(f, veil)
                with LOCK:
                    self.used[h["id"]] += 1
                return {"src": photos.data_uri(f), "licence": h.get("licence") or "CC0", "credit": h.get("credit", "")[:80], "from": "web", "page": h.get("page"), "title": h.get("title")}
            except Exception:
                continue
        return None


def veiled(f: Path, side: str) -> None:
    """Bake a white fade into a photo so a cover's dark words stay readable: strong on the text side, none on the other."""
    from PIL import Image
    im = Image.open(f).convert("RGB")
    w, h = im.size
    if w / h > 16 / 9:
        nw = int(h * 16 / 9)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w * 9 / 16)
        im = im.crop((0, (h - nh) // 3, w, (h - nh) // 3 + nh))
    w, h = im.size
    ramp = Image.new("L", (256, 1))
    ramp.putdata([int(235 * max(0.0, min(1.0, (0.72 - x / 255) / 0.42))) for x in range(256)])
    if side == "top":
        ramp = Image.new("L", (1, 256))
        ramp.putdata([int(225 * max(0.0, min(1.0, (0.62 - y / 255) / 0.4))) for y in range(256)])
    Image.composite(Image.new("RGB", im.size, "white"), im, ramp.resize(im.size, Image.BILINEAR)).save(f, "JPEG", quality=88)


# ------------------------------------------------------------------ 5. render, look, build

# Red Huawei work-report looks. Each deck gets one, so ten decks do not share one page frame.
LOOKS = [{"pack": "hw-vivid", "density": "dense", "seed": 7, "palette": "vivid"}, {"pack": "hw-report", "density": "dense", "seed": 3},
         {"pack": "huawei-red", "density": "dense", "seed": 5}, {"pack": "hw-report", "density": "dense", "seed": 19, "card": "outline"},
         {"pack": "hw-vivid", "density": "dense", "seed": 23}, {"pack": "huawei-red", "density": "dense", "seed": 31}]
LOOKS = [dict(x, variety=True) for x in LOOKS]


N_RENDERS = max(1, int(os.environ.get("KB_FILL_RENDERS") or max(2, (os.cpu_count() or 4) // 3)))      # one Chrome uses several cores
RENDERS = threading.BoundedSemaphore(N_RENDERS)
POOL = None


def _render(spec: dict, kb: str) -> dict:
    from .. import engine
    r = engine.render(spec, formats=("png",), base_dir=Path(kb))
    return {"report": r["report"], "png": r["files"]["slides/01.png"]}


def rendered(spec: dict, kb: Path) -> dict:
    """Each render in a process of its own pool: building a page is Python work, and threads would share one core."""
    global POOL
    if N_RENDERS == 1:
        return _render(spec, str(kb))
    with LOCK:
        if POOL is None:
            import multiprocessing as mp
            POOL = cf.ProcessPoolExecutor(N_RENDERS, mp_context=mp.get_context("spawn"))
        pool = POOL
    try:
        return pool.submit(_render, spec, str(kb)).result()
    except cf.process.BrokenProcessPool:      # one render took its process down: a new pool, and the page is tried again by the caller
        with LOCK:
            if POOL is pool:
                POOL = None
        raise TimeoutError("the render process stopped: timeout")


def render_one(slide: dict, kb: Path, lang: str, style: dict | None = None) -> dict:
    spec = {"kind": "deck", "meta": {"title": slide.get("title") or "deck", "lang": lang}, "style": style or {"pack": "hw-report", "density": "dense"}, "slides": [slide]}
    for again in (True, False):      # a busy machine is no reason to drop a good page: one more go after a timeout
        try:
            with RENDERS:
                r = rendered(spec, kb)
            break
        except Exception as e:
            if not again or "timeout" not in str(e).lower():
                raise
            time.sleep(5)
    rep = r["report"]
    sl = (rep.get("slides") or [{}])[0]
    # a KB page keeps its own colours; the contrast rule reads the page colour, not the art behind the words, so the look step judges it
    skip = ("contrast",) if slide.get("layout") == "canvas" else ()
    fails = [i for i in (sl.get("issues") or []) if i.get("severity") == "fail" and i.get("rule") not in skip]
    return {"png": r["png"], "fails": [f"{i.get('rule')}: {str(i.get('msg'))[:160]}" for i in fails]}


LOOK_COVER = """This is the cover of a business deck called: {title}
The big photo is a chosen metaphor (an eagle, a lighthouse, a bridge): do not judge whether it fits the topic, and a cover needs no content beyond title, subtitle and one line of details.
List only real defects a reader would see: a title that is hard to read, words over a busy part of the photo, cut or overflowing words, a blurred or badly cropped photo, empty boxes.
JSON only: {{"score": 1 to 5 (5 = could be shown to a customer), "defects": ["what and where, short"]}}"""


def look_at(png: bytes, title: str, ask_for: str = "") -> dict:
    import base64
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    im.thumbnail((1400, 800))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=82)
    try:
        text, u = provider.see((ask_for or LOOK).format(title=title), ["data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()], max_tokens=1200)
        with LOCK:
            USE["looks"] += 1
            USE["in"] += int(u.get("input_tokens") or 0)
            USE["out"] += int(u.get("output_tokens") or 0)
        o = jsonfix.json_from(text)
        return {"score": float(o.get("score") or 0), "defects": [str(x)[:160] for x in o.get("defects") or []]}
    except Exception as e:
        return {"score": None, "defects": [], "error": f"{type(e).__name__}: {str(e)[:120]}"}


def foreign(slide, lang: str) -> list[str]:
    """Chinese words on a slide of an English deck: fixed words of the template that no slot offers (an agenda headed in Chinese)."""
    if lang == "zh":
        return []
    out: list[str] = []

    def walk(o, k=""):
        if isinstance(o, dict):
            for a, v in o.items():
                walk(v, a)
        elif isinstance(o, list):
            for v in o:
                walk(v, k)
        elif isinstance(o, str) and k not in ("src", "font", "ref", "id", "alt") and re.search(r"[\u3400-\u9fff]", o):
            out.append(o.strip()[:24])
    walk(slide)
    return out


def make_slide(no: int, of: int, plan: dict, order: list[dict], brief: dict, materials: str, ok: Figures, pics: Pictures, mask: Masker, kb: Path,
               ledger: Ledger, taken: set, see: bool, log, tries: Path | None = None) -> dict:
    """Up to 3 pages, up to 3 fills each; the best result is kept (fewest fails, then the look score)."""
    best = None
    tried, held = [], []
    for t in order:
        with LOCK:
            if t["ref"] in taken or ledger.full(t):
                continue
            taken.add(t["ref"])
        if len(tried) >= (3 if best and (best[1]["look"] is None or best[1]["look"] >= 3) and not best[1]["hard"] else 5):      # a poor page is not settled for after three
            taken.discard(t["ref"])
            break
        tried.append(t["ref"])
        held.append(t)
        ledger.take(t)
        notes = ""
        for rnd in range(3):
            try:
                common = {"deck": brief["title"], "no": no, "of": of, "moment": plan.get("moment"), "title": plan.get("title"), "points": "; ".join(map(str, plan.get("points") or [])),
                          "facts": "; ".join(plan.get("facts") or []) or "see the materials", "missing": ", ".join(plan.get("missing") or []) or "nothing", "materials": materials,
                          "lang": "Chinese (keep product names)" if brief.get("lang") == "zh" else "English", "notes": notes}
                if t.get("native"):
                    from .. import icons
                    got = ask("You adapt finished slides exactly. JSON only.", ADAPT.format(page=json.dumps(t["native"], ensure_ascii=False), icons=", ".join(sorted(icons.NAMES)[:140]),
                              label=("End it with: 示例数据" if brief.get("lang") == "zh" else "End it with: illustrative data") if brief.get("illustrative") else "",
                              slots=slot_context(t), **common), 12000, "slide")
                    slide, issues = adapt(t, got)
                else:
                  got = ask("You fill slide templates exactly. JSON only.", FILL.format(tbc="待确认" if brief.get("lang") == "zh" else "TBC",
                            what=describe(t) + (f"; its parts relate as {t['relation']}" if t.get("relation") else ""),
                            slots=slot_lines(t, mask) + (("\n" + slot_context(t)) if slot_context(t) else ""), **common), 9000, "text")
                  slide, issues = apply(t, got, pics.find, mask)
            except Exception as e:
                log(f"  slide {no}: fill failed on {t['ref']}: {str(e)[:120]}")
                break
            if plan.get("moment") == "cover" and brief.get("cover"):
                cover_picture(slide, brief["cover"], pics)
            bad = untraced(slide, ok)
            if bad:
                issues.append(f"figures not in the materials: {', '.join(bad[:8])}")
            if other := foreign(slide, brief.get("lang", "en")):
                issues.append(f"wrong language, write it in English: {'; '.join(other[:4])}")
            try:
                r = render_one(slide, kb, brief.get("lang", "en"), brief["style"])
            except Exception as e:
                why = [str(x)[:200] for x in getattr(e, "errors", None) or []]
                log(f"  slide {no}: {t['ref']} did not render: {'; '.join(why)[:200] or str(e)[:160]}")
                if not why:
                    break
                notes = "The last version is not a valid slide, fix every one of these and keep the rest:\n- " + "\n- ".join(why[:10])      # a wrong field is repaired, not a reason to drop the page
                continue
            eye = look_at(r["png"], str(plan.get("title"))) if see else {"score": None, "defects": []}
            hard = len(r["fails"]) + min(3, len(bad)) + sum(any(w in i for w in ("old words", "not given", "holes", "needs categories", "lost blocks", "too thin", "wrong language")) for i in issues)
            res = {"no": no, "ref": t["ref"], "moment": t["moment"], "wanted": plan.get("moment"), "slide": slide, "png": r["png"], "fails": r["fails"],
                   "issues": issues, "look": eye["score"], "defects": eye["defects"], "round": rnd + 1, "hard": hard, "t": t}
            if tries:       # every attempt stays on disk with its findings, so a bad deck can be read back
                from PIL import Image
                tries.mkdir(parents=True, exist_ok=True)
                f = tries / f"s{no:02d}-page{len(tried)}-round{rnd + 1}"
                Image.open(io.BytesIO(r["png"])).convert("RGB").resize((960, 540)).save(f.with_suffix(".jpg"), quality=80)
                f.with_suffix(".json").write_text(json.dumps({"ref": t["ref"], "issues": issues, "fails": r["fails"], "look": eye}, ensure_ascii=False, indent=1), "utf-8")
            key = (hard + 0.6 * max(0, 4 - (eye["score"] if eye["score"] is not None else 4)))
            if best is None or key < best[0]:
                best = (key, res)
            if key <= (0 if rnd == 0 else 0.6):       # clean and good on the first go, or clean and fair after a repair
                break
            todo = issues + r["fails"] + eye["defects"]
            notes = "The last version had these problems, fix every one:\n- " + "\n- ".join(todo[:14])
        if best and best[0] <= 0.7 and (best[1]["look"] is None or best[1]["look"] >= 3):
            break
    for ref in tried:
        if not best or ref != best[1]["ref"]:
            taken.discard(ref)
    for t in held:
        if not best or t["ref"] != best[1]["ref"]:
            ledger.give_back(t)
    if best:
        b = best[1]
        log(f"  slide {no}: {b['moment']} {b['ref'][-19:]} round {b['round']}, fails {len(b['fails'])}, look {b['look']}, tried {len(tried)}")
        return b
    log(f"  slide {no}: no page worked")
    return {"no": no, "ref": None, "slide": None, "hard": 99}


COVER = """Write the words of a deck's cover. JSON only.
Deck: {title}. Brief: {brief}
What its documents say (figures and names only from here): {materials}
title: what the deck is about, at most {n} characters, no figure needed, no document code. subtitle: the one line a director should remember, at most {m} characters, may hold one
figure of the documents. meta: who presents to whom and the date, at most 40 characters, only if the documents or the brief say so. Language {lang}.{illus}
{{"title": "", "subtitle": "", "meta": ""}}"""
RED, INK, GREY = "#C7000B", "#1D1D1F", "#5F6368"
# Six ways to put a big picture and a title on one page. The words always stand on a plain area: colour, white, or a dark fade baked into the photo.
COVERS = {
    "slab": {"photo": (.42, 0, .58, 1), "plain": [(0, 0, .42, 1, RED)], "text": (.045, .32, .335), "ink": ("#FFFFFF", "#FFE3E3"), "size": 64},
    "night": {"photo": (0, 0, 1, 1), "fade": "left", "plain": [(.06, .30, .006, .34, RED)], "text": (.085, .29, .50), "ink": ("#FFFFFF", "#E6E6EA"), "size": 74},
    "band": {"photo": (0, 0, 1, .60), "plain": [(0, .60, 1, .012, RED)], "text": (.06, .665, .86), "ink": (INK, GREY), "size": 62},
    "card": {"photo": (0, 0, 1, 1), "plain": [(.06, .27, .52, .48, "#FFFFFF"), (.06, .27, .52, .014, RED)], "text": (.09, .335, .46), "ink": (INK, GREY), "size": 64},
    "split": {"photo": (.50, 0, .50, 1), "plain": [(0, 0, .50, 1, "#FFFFFF"), (0, .94, .50, .06, RED), (.06, .285, .07, .010, RED)], "text": (.06, .33, .40), "ink": (INK, GREY), "size": 68},
    "foot": {"photo": (0, 0, 1, 1), "plain": [(0, .64, 1, .36, "#17171B"), (0, .64, .30, .012, RED)], "text": (.06, .695, .86), "ink": ("#FFFFFF", "#D5D5DA"), "size": 62},
}


def cropped(src: str, ratio: float, fade: str = "") -> str:
    """The photo cut to its place (nothing is stretched), with a dark fade on the text side when the words stand on it."""
    import base64
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1])) if src.startswith("data:") else src).convert("RGB")
    w, h = im.size
    if w / h > ratio:
        nw = round(h * ratio)
        x = round((w - nw) * .5)
        im = im.crop((x, 0, x + nw, h))
    else:
        nh = round(w / ratio)
        y = round((h - nh) * .38)
        im = im.crop((0, y, w, y + nh))
    if im.width > 1920:
        im = im.resize((1920, round(1920 / ratio)), Image.LANCZOS)
    if fade:
        ramp = Image.new("L", (256, 1))
        ramp.putdata([round(238 * max(0.0, min(1.0, (.86 - x / 255) / .36))) for x in range(256)])
        im = Image.composite(Image.new("RGB", im.size, "#0E1118"), im, ramp.resize(im.size, Image.BILINEAR))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def cover_slide(kind: str, words_: dict, pic: dict) -> dict:
    c = COVERS[kind]
    x, y, w, h = c["photo"]
    img = {"src": cropped(pic["src"], w * 16 / (h * 9), c.get("fade", "")), "licence": pic.get("licence") or "own", "fit": "cover"}
    if pic.get("credit"):
        img["credit"] = pic["credit"]
    tx, ty, tw = c["text"]
    title, sub, meta = (str(words_.get(k) or "").strip() for k in ("title", "subtitle", "meta"))
    px = w_title = c["size"]
    most = 3 if tw < .45 else 1 if ty > .6 and units(title) * 50 < tw * 1920 else 2
    for px in range(w_title, 39, -2):        # the largest size at which the title keeps to its lines and leaves no single word behind
        full = units(title) * px * 1.05 / (tw * 1920)
        lines = max(1, math.ceil(full))
        if lines <= most and (lines == 1 or full - (lines - 1) > .22):
            break
    th = lines * px * 1.22 / 1080 + .012
    sh = max(1, math.ceil(units(sub) * 28 * 1.05 / (tw * 1920))) * 28 * 1.4 / 1080 + .008
    boxes = [{"x": x, "y": y, "w": w, "h": h, "image": img}]
    boxes += [{"x": a, "y": b, "w": d, "h": e, "shape": {"kind": "rect", "fill": f}} for a, b, d, e, f in c["plain"]]
    boxes.append({"x": tx, "y": ty, "w": tw, "h": th, "text": title, "size": px, "bold": True, "color": c["ink"][0], "role": "title", "wrap": True})
    if sub:
        boxes.append({"x": tx, "y": ty + th + .022, "w": tw, "h": sh, "text": sub, "size": 28, "color": c["ink"][1], "wrap": True})
    if meta:
        boxes.append({"x": tx, "y": min(.945, ty + th + (sh + .045 if sub else .03)), "w": tw, "h": .036, "text": meta, "size": 20, "color": c["ink"][1]})
    if c.get("fade"):
        for b in boxes:
            if "text" in b:
                b["ground"] = "#0E1118"      # the fade baked into the photo
    return {"layout": "canvas", "title": title, "boxes": boxes}


def make_cover(plan: dict, brief: dict, materials: str, ok: Figures, pics: Pictures, kb: Path, ledger: Ledger, see: bool, log, tries: Path | None) -> dict | None:
    """A cover from the brief's picture (the company library first, then free photos). None when there is no picture: then a library cover is filled."""
    want = brief.get("cover") or {}
    pic = pics.find(want["kb"], own=True) if want.get("kb") else None
    pic = pic or (pics.web(want["web"]) if want.get("web") else None)
    if not pic:
        return None
    if not str(pic["src"]).startswith("data:"):
        pic = dict(pic, src=str(kb / pic["src"]))
    zh = brief.get("lang") == "zh"
    got = ask("You write short, plain cover lines.", COVER.format(title=re.sub("==", "", str(plan.get("title"))), brief=brief["prompt"][:600], materials=materials[:5000], n=22 if zh else 46, m=36 if zh else 80,
              lang="Chinese (keep product names)" if zh else "English", illus=(" End meta with 示例数据." if zh else " End meta with: illustrative data.") if brief.get("illustrative") else ""), 1200, "title")
    best = None
    for kind in sorted(COVERS, key=lambda k: (ledger.d["ref"].get(f"cover/{k}", 0), hashlib.sha1((brief["id"] + k).encode()).hexdigest()))[:3]:
        t = {"ref": f"cover/{kind}", "bg": "", "item": "", "moment": "cover"}
        ledger.take(t)
        slide = cover_slide(kind, got, pic)
        try:
            shot = render_one(slide, kb, brief.get("lang", "en"), brief["style"])
        except Exception as e:
            log(f"  cover {kind} did not render: {str(e)[:120]}")
            ledger.give_back(t)
            continue
        eye = look_at(shot["png"], str(got["title"]), LOOK_COVER) if see else {"score": None, "defects": []}
        bad = untraced({"t": [b.get("text", "") for b in slide["boxes"]]}, ok)
        hard = len(shot["fails"]) + len(bad)
        if tries:
            tries.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            Image.open(io.BytesIO(shot["png"])).convert("RGB").resize((960, 540)).save(tries / f"s01-cover-{kind}.jpg", quality=80)
            (tries / f"s01-cover-{kind}.json").write_text(json.dumps({"ref": t["ref"], "fails": shot["fails"], "look": eye}, ensure_ascii=False, indent=1), "utf-8")
        key = hard + .6 * max(0, 4 - (eye["score"] if eye["score"] is not None else 4))
        res = {"no": 1, "ref": t["ref"], "moment": "cover", "wanted": "cover", "slide": slide, "png": shot["png"], "fails": shot["fails"], "issues": bad, "look": eye["score"], "defects": eye["defects"],
               "round": 1, "hard": hard, "t": t}
        if best and best[0] <= key:
            ledger.give_back(t)
        else:
            if best:
                ledger.give_back(best[1]["t"])
            best = (key, res)
        if key <= 0:
            break
    if best:
        log(f"  slide 1: cover {best[1]['ref']} picture from {pic.get('from')}, fails {best[1]['hard']}, look {best[1]['look']}")
        return best[1]
    return None


def cover_picture(slide: dict, cover: dict, pics: Pictures) -> None:
    """The big picture of the cover: the brief can ask for one from the KB or the web."""
    big = max((b for b in slide["boxes"] if b.get("image")), key=lambda b: float(b["w"]) * float(b["h"]), default=None)
    if cover.get("web"):
        p = pics.web(cover["web"], cover.get("veil", "left"))
        if not p:
            return
        img = {"src": p["src"], "licence": p["licence"], "credit": p["credit"], "fit": "cover"}
        if big is not None and float(big["w"]) * float(big["h"]) > 0.3:
            big["image"] = img
        else:
            slide["image"] = img


def build(brief: dict, kb: Path, state: Path, out: Path, pages: list[dict], ledger: Ledger, pics: Pictures, mask: Masker, see: bool = True, workers: int = 4, log=print) -> dict:
    from .. import engine
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    name = brief["id"]

    def say(*a):
        log(f"[{name}]", *a)
    docs = brief["materials"]
    materials = docs if isinstance(docs, str) else "\n\n".join(f"### {x['name']} (type: {x.get('type', 'document')})\n" + (x["text"] if isinstance(x["text"], str) else "\n".join(x["text"])) for x in docs)
    if brief.get("web"):
        from . import web_research as W
        try:
            f = W.research(brief["web"], brief.get("lang", "en"), 14)
            lines = [f"- {x['claim']}" + (f" [{x['value']} {x['unit']}]" if x["value"] is not None else "") + f" (as of {x['as_of']}; {x['source_title']}, {x['source_url']})" for x in f["facts"]]
            lines += [f"Table {t['name']} ({t['source_url']}): {json.dumps([t['columns']] + t['rows'], ensure_ascii=False)}" for t in f["tables"]]
            materials += "\n\nWeb facts, each with its page:\n" + "\n".join(lines)
            say(f"web: {len(f['facts'])} facts, {len(f['tables'])} tables")
        except Exception as e:
            say(f"web research failed, built on the given materials only: {str(e)[:140]}")
    (out / "materials.md").write_text(materials, "utf-8")
    n = int(brief.get("slides") or 10)
    fl = flow(state, brief.get("doc_type", ""))
    kept = out / "story.json"       # a run that was stopped carries on: story, facts and finished slides are on disk
    story = json.loads(kept.read_text("utf-8")) if kept.is_file() else ask("You plan business decks. JSON only.", STORY.format(brief=brief["prompt"], materials=materials, n=n, k=min(n - 1, 8),
                                                                    flow=("In real decks of this kind the pages run like this (follow it where it fits): " + fl) if fl else "",
                                                                    moments="; ".join(f"{k} = {v}" for k, v in MOMENTS.items()), lang="Chinese" if brief.get("lang") == "zh" else "English"), 9000, "slides")
    plan = [s for s in story.get("slides") or [] if isinstance(s, dict)]
    for s in plan:
        if s.get("moment") not in MOMENTS:
            s["moment"] = "value_props"
    plan[0]["moment"] = "cover"
    brief = dict(brief, title=story.get("title") or brief["id"], style=brief.get("style") or LOOKS[int(hashlib.sha1(name.encode()).hexdigest(), 16) % len(LOOKS)])
    say(f"story: {len(plan)} slides, moments {[s['moment'] for s in plan]}")
    (out / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), "utf-8")
    cands, prev = [], []
    cover_ref = (brief.get("cover") or {}).get("ref")
    for s in plan:
        r = rank(s, pages, ledger, brief.get("doc_type", ""), prev)
        if s["moment"] == "cover" and cover_ref:
            r = [t for t in pages if t["ref"].endswith(cover_ref) and t["moment"] == "cover"] + r
        cands.append([t for k in (0, 2, 1) for t in [x for x in r if lane(x) == k][:12]])
        prev = (prev + r[:1])[-3:]
    def both(c):        # the picker sees redrawn KB pages, engine pages and old KB pages side by side
        by = [[t for t in c if lane(t) == k][:n] + [None] * 6 for k, n in ((0, 6), (1, 4), (2, 3))]
        return [t for x in zip(*by) for t in x if t]
    ids = [{f"{'REK'[lane(t)]}{i + 1}{chr(97 + k)}": t for k, t in enumerate(both(c))} for i, c in enumerate(cands)]
    listing = "\n".join(f"Slide {i + 1} ({s['moment']}): {s['title']} | wants: {s.get('shape', '')}\n" + "\n".join(f"   {k}: {describe(t)}" for k, t in ids[i].items()) for i, s in enumerate(plan))
    try:
        picks = ask("You match slides to template pages. JSON only.", PICK.format(slides=listing), 4000, "picks").get("picks") or {}
    except Exception as e:
        say(f"pick call failed, ranking used: {e}")
        picks = {}
    order = []
    say(f"candidates per slide: {[len(c) for c in cands]}")
    for i, c in enumerate(cands):
        first = [ids[i][x] for x in picks.get(str(i + 1)) or [] if x in ids[i]]
        if i == 0 and cover_ref and c and c[0]["ref"].endswith(cover_ref) and c[0]["moment"] == "cover":
            first = [c[0]]
        if plan[i]["moment"] in KB_FIRST and first and lane(first[0]) == 1:
            k = [t for t in c if lane(t) == 0] or [t for t in c if lane(t) == 2]
            first = k[:1] + [t for t in first if t not in k[:1]]          # the company's own page for what it draws best
        order.append(first + sorted((t for t in c if t not in first), key=lane))
    ok = Figures(materials, brief["prompt"])
    try:
        kept = out / "needs.json"
        found = json.loads(kept.read_text("utf-8")) if kept.is_file() else gather(plan, order, materials)
    except Exception as e:
        say(f"the gather step failed, slides are written from the materials alone: {e}")
        found = {"facts": [], "missing": [], "conflicts": [], "refused": []}
    found["missing"] = questions(found.get("missing") or [])
    (out / "needs.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), "utf-8")
    say(f"gather: {len(found['facts'])} facts with a source, {len(found['missing'])} questions, {len(found['conflicts'])} conflicts, {len(found['refused'])} refused")
    for i, s in enumerate(plan):
        s["facts"] = [f"{f.get('field')}: {f.get('value')} [{f.get('doc')}]" for f in found["facts"] if f.get("slide") == i + 1]
        s["missing"] = [str(m.get("field")) for m in found["missing"] if m.get("slide") == i + 1]
    taken: set = set()

    def one(i, s):
        f = out / "_slides" / f"{i + 1:02d}.json"
        if f.is_file():
            return json.loads(f.read_text("utf-8"))
        res = make_cover(s, brief, materials, ok, pics, kb, ledger, see, say, out / "_tries") if i == 0 else None
        res = res or make_slide(i + 1, len(plan), s, order[i], brief, materials, ok, pics, mask, kb, ledger, taken, see, say, out / "_tries")
        if res.get("slide"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({k: v for k, v in res.items() if k not in ("png", "t")}, ensure_ascii=False), "utf-8")
        return res
    for f in (out / "_slides").glob("*.json"):
        taken.add(json.loads(f.read_text("utf-8")).get("ref"))
    with spend.Pool(workers) as ex:
        futs = [ex.submit(one, i, s) for i, s in enumerate(plan)]
        res = [f.result() for f in futs]
    good = [r for r in res if r.get("slide")]
    spec = {"kind": "deck", "meta": {"title": brief["title"], "lang": brief.get("lang", "en")}, "style": brief["style"], "slides": [r["slide"] for r in good]}
    (out / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), "utf-8")
    with RENDERS:
        r = engine.render(spec, formats=("png", "pptx", "pdf"), base_dir=kb, out_dir=out)
    for k, v in (r.get("files") or {}).items():
        f = out / k
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(v, (bytes, bytearray)):
            f.write_bytes(v)
    contact(out)
    rep = {"id": name, "title": brief["title"], "slides": len(good), "planned": len(plan), "fails": int(r["report"].get("fails") or 0), "score": r["report"].get("score"),
           "issues": [f"slide {i + 1} {x.get('rule')}: {str(x.get('msg'))[:140]}" for i, sl in enumerate(r["report"].get("slides") or []) for x in sl.get("issues") or [] if x.get("severity") == "fail"], "facts": len(found["facts"]), "questions": found["missing"], "conflicts": found["conflicts"],
           "seconds": round(time.time() - t0), "picks": [{k: v for k, v in x.items() if k not in ("slide", "png", "t")} for x in res]}
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")
    say(f"DONE {len(good)}/{len(plan)} slides, fails {rep['fails']}, {rep['seconds']}s {'; '.join(rep['issues'][:4])}")
    return rep


def contact(out: Path, cols: int = 4, w: int = 640) -> None:
    from PIL import Image
    fs = sorted((out / "slides").glob("*.png"))
    if not fs:
        return
    h = w * 9 // 16
    im = Image.new("RGB", (cols * (w + 8) + 8, ((len(fs) + cols - 1) // cols) * (h + 8) + 8), "#3A3D46")
    for i, f in enumerate(fs):
        im.paste(Image.open(f).convert("RGB").resize((w, h)), (8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 8)))
    im.save(out / "contact.jpg", quality=86)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb_fill")
    ap.add_argument("cmd", choices=("index", "dissect", "build"))
    ap.add_argument("briefs", nargs="*")
    ap.add_argument("--kb", required=True)
    ap.add_argument("--state", default=None)
    ap.add_argument("--mask", default=os.environ.get("KB_MASK_TERMS"))
    ap.add_argument("-o", "--out", default="out/kb-fill")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-look", action="store_true")
    a = ap.parse_args(argv)
    kb, state = Path(a.kb), Path(a.state) if a.state else None

    def log(*x):
        print(time.strftime("%H:%M:%S"), *x, flush=True)
    if a.cmd == "dissect":
        print(json.dumps(dissect(kb, state or kb, Masker(a.mask), log, a.workers)))
        dissect_patterns(state or kb, log)
        return 0
    why: dict = {}
    pages = index(kb, state, why=why)
    eng = label_patterns(patterns(), state)
    pages += eng
    redrawn = polished(state)
    pages += redrawn
    log(f"{len(redrawn)} KB pages drawn again")
    log(f"{len(eng)} dense engine pages")
    by = collections.Counter(t["moment"] for t in pages)
    log(f"{len(pages)} pages can be filled; dropped {json.dumps(why)}")
    log(json.dumps(dict(by.most_common())))
    if a.cmd == "index":
        return 0
    out = Path(a.out)
    ledger, pics, mask = Ledger((state or out) / "usage.json"), Pictures(kb, out), Masker(a.mask)
    briefs = []
    for f in a.briefs:
        o = json.loads(Path(f).read_text("utf-8"))
        briefs += o["briefs"] if isinstance(o, dict) and "briefs" in o else [o]
    done = []

    def one(b):
        rep = out / b["id"] / "report.json"
        if rep.is_file():        # a finished deck is not made again (run again to carry on after a stop)
            return json.loads(rep.read_text("utf-8"))
        try:
            return build(b, kb, state or out, out / b["id"], pages, ledger, pics, mask, not a.no_look, a.workers, log)
        except Exception as e:
            log(f"[{b['id']}] FAILED {type(e).__name__}: {str(e)[:300]}")
            return {"id": b["id"], "error": f"{type(e).__name__}: {e}"}
    with spend.Pool(a.jobs) as ex:
        done = list(ex.map(one, briefs))
    refs = [p["ref"] for d in done for p in d.get("picks") or [] if p.get("ref")]
    summary = {"decks": done, "slides": len(refs), "different_pages": len(set(refs)), "model": dict(USE)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), "utf-8")
    log(f"ALL DONE {len(done)} decks, {len(refs)} slides on {len(set(refs))} different template pages; {dict(USE)}")
    return 1 if any(d.get("error") for d in done) else 0


if __name__ == "__main__":
    sys.exit(main())
