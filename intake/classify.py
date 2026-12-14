"""What kind of file is this? Rules first, then the model, then one short question.

Rules come from doc_types.json (in this package) plus STORE/intake/learned_rules.json, the cues people
taught it with `confirm`. Every score names the cue that earned it (`why`). Below INTAKE_ASK_BELOW
(default 0.6) the model is asked, with a JSON schema limited to the known types, when reach.check()
allows; when it still is not sure, or no model may be used, the status is `ask` with one short
Chinese question ("这是 X 项目的 DTRB 材料吗？").
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from deck_engine.studio import model

from . import mask, reach, store

TYPES_FILE = Path(__file__).with_name("doc_types.json")
TEXT_CAP = 20_000         # characters of text the keyword rules read
MODEL_TEXT = 4000         # characters of masked text the model sees
GENERIC = {"final", "draft", "copy", "new", "rev", "ver", "version", "updated", "最终版", "最终", "终版", "修订",
           "修订版", "副本", "初稿", "定稿", "新建", "the", "and", "for", "of"}


def ask_below() -> float:
    try:
        return float(os.environ.get("INTAKE_ASK_BELOW") or 0.6)
    except ValueError:
        return 0.6


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    for t in d["types"]:
        for f in ("filename", "headings", "sheets"):
            t["_" + f] = [re.compile(p, re.I) for p in t.get(f) or []]
        t["_keywords"] = [k.lower() for k in t.get("keywords") or []]
    return d


def types() -> dict:
    return _load(str(TYPES_FILE), TYPES_FILE.stat().st_mtime)


def type_keys() -> list[str]:
    return [t["key"] for t in types()["types"]]


def by_key(key: str) -> dict | None:
    return next((t for t in types()["types"] if t["key"] == key), None)


def artifact_keys() -> list[str]:
    return list(types()["artifacts"])


def artifact_of(value: str) -> str | None:
    """An artifact key from a key, a zh/en label or an alias (task sheets write names, not keys)."""
    v = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    if not v:
        return None
    arts = types()["artifacts"]
    if v in arts:
        return v
    for k, a in arts.items():
        names = [a["zh"], a["en"]] + list(a.get("aliases") or [])
        if any(v == n.lower() for n in names):
            return k
    for k, a in arts.items():           # contained: a CJK alias anywhere, a Latin one as a whole word only
        for n in a.get("aliases") or []:
            n = n.lower()
            if len(n) >= 2 and re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", v):
                return k
    return None


def type_for_artifact(artifact: str) -> str:
    t = by_key(artifact)
    if t:
        return t["key"]
    return next((t["key"] for t in types()["types"] if t["artifact"] == artifact), "other")


# ---------------------------------------------------------------- learned cues

def learned_file() -> Path:
    return store.home() / "learned_rules.json"


def learned() -> list[dict]:
    return (store.read_json(learned_file(), {}) or {}).get("rules") or []


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def tokens(name: str, drop: set[str] | None = None) -> list[str]:
    """Words of a file name that may name its kind: no numbers, dates, versions, generic words, or the
    project and uploader (`drop`)."""
    stem = Path(name).stem
    parts = re.split(r"[\s_\-.()\[\]（）【】,，+&]+", stem)
    out = []
    low_drop = {d.lower() for d in drop or set() if d}
    for p in parts:
        q = p.strip()
        if len(q) < 2 or re.fullmatch(r"[vV]?\d+[\d.]*|\d{4,8}|[vV]\d+|q[1-4]|w\d{1,2}|wk\d{1,2}", q, re.I):
            continue
        q = re.sub(r"\d{4,8}$|[vV]\d+$", "", q)        # a trailing date or version glued on
        if len(q) < 2 or q.lower() in GENERIC or q.lower() in low_drop:
            continue
        out.append(q)
    return out


def anchor(name: str, drop: set[str] | None = None) -> str | None:
    """The widest token (CJK counts double): the word most likely to say what the file is."""
    ts = tokens(name, drop)
    return max(ts, key=_width) if ts else None


def learn(rec: dict, doc_type: str, artifact: str, project: str | None, who: str | None,
          headings: list[str] | None = None) -> list[dict]:
    """Add the file-name anchor and the first heading of a confirmed file as cues for its type."""
    rules = learned()
    drop = {project or "", rec.get("project") or "", who or "", rec.get("uploader") or ""}
    added = []
    a = anchor(rec.get("file") or "", drop)
    if a:
        added.append({"cue": "filename", "pattern": a})
    heads = headings or []
    h = next((x for x in heads if 2 <= len(x) <= 60 and not re.fullmatch(r"[\d\W]+", x)), None)
    if h:
        h = re.sub(r"\s*[\d]{4}[-/.年]\d{1,2}.*$|\s*v\d+.*$", "", h).strip()
        if len(h) >= 2:
            added.append({"cue": "heading", "pattern": h})
    out = []
    for cue in added:
        for r in rules:
            if r["cue"] == cue["cue"] and r["pattern"].lower() == cue["pattern"].lower():
                r.update(doc_type=doc_type, artifact=artifact, when=store.now(), who=who)   # a correction overrides
                break
        else:
            r = {**cue, "doc_type": doc_type, "artifact": artifact, "from": rec.get("id"), "who": who,
                 "when": store.now()}
            rules.append(r)
        out.append(r)
    store.write_json(learned_file(), {"about": "cues learned from confirmations; delete a line to forget it",
                                      "rules": rules})
    return out


# ---------------------------------------------------------------- rules

def score(name: str, conv: dict) -> list[dict]:
    """[{key, artifact, score, why}] best first."""
    d = types()
    w = d["weights"]
    fname = Path(name).name
    heads = conv.get("headings") or []
    sheets = conv.get("sheets") or []
    text = (conv.get("markdown") or "")[:TEXT_CAP].lower()
    out = {t["key"]: {"key": t["key"], "artifact": t["artifact"], "score": 0.0, "why": []} for t in d["types"]}
    for t in d["types"]:
        s = out[t["key"]]
        if any(rx.search(fname) for rx in t["_filename"]):
            s["score"] += w["filename"]
            s["why"].append("file name")
        # heading patterns on every heading; the looser file-name patterns on the title (first heading) only
        if any(rx.search(h) for h in heads for rx in t["_headings"]) or \
                (heads and any(rx.search(heads[0]) for rx in t["_filename"])):
            s["score"] += w["heading"]
            s["why"].append("heading")
        if sheets and any(rx.search(sh) for sh in sheets for rx in t["_sheets"]):
            s["score"] += w["sheet"]
            s["why"].append("sheet name")
        hits = [k for k in t["_keywords"] if k in text]
        if hits:
            n = min(len(hits), w["keyword_cap"])
            s["score"] += w["keyword"] * n
            s["why"].append(f"{n} keyword(s)")
    for r in learned():
        s = out.get(r.get("doc_type"))
        if not s:
            continue
        pat = r["pattern"].lower()
        if r["cue"] == "filename" and pat in fname.lower():
            s["score"] += w["learned_filename"]
            s["why"].append(f"learned name cue '{r['pattern']}'")
        elif r["cue"] == "heading" and any(pat in h.lower() for h in heads):
            s["score"] += w["learned_heading"]
            s["why"].append(f"learned heading cue '{r['pattern']}'")
    return sorted(out.values(), key=lambda s: -s["score"])


def rules(name: str, conv: dict) -> dict:
    ranked = score(name, conv)
    best, second = ranked[0], ranked[1]
    damp = types()["weights"]["damp"]
    if best["score"] <= 0:
        return {"doc_type": "other", "artifact": "other", "confidence": 0.0, "method": "rules", "why": [],
                "ranked": ranked[:3], "guess": None}
    conf = min(0.99, best["score"] / (best["score"] + second["score"] + damp))
    learned_hit = any(x.startswith("learned") for x in best["why"])
    return {"doc_type": best["key"], "artifact": best["artifact"], "confidence": round(conf, 3),
            "method": "learned" if learned_hit else "rules", "why": best["why"], "ranked": ranked[:3],
            "guess": best["key"]}


# ---------------------------------------------------------------- model, then a question

SYSTEM = ("You file work documents of a delivery team. Pick the one document type that fits the file. "
          "Answer with the type key only from the list given, a confidence from 0 to 1 and a short reason. "
          "If none fits, use other.")


def ask_model(name: str, conv: dict, guess: dict) -> dict | None:
    """The model's pick, or None when it may not or cannot be asked. Sees masked text only."""
    ok, why = reach.check()
    if not ok:
        guess.setdefault("notes", []).append(f"model not asked: {why}")
        return None
    d = types()
    keys = [t["key"] for t in d["types"]]
    menu = "\n".join(f"- {t['key']}: {t['zh']} ({d['artifacts'][t['artifact']]['en']})" for t in d["types"])
    user = (f"Types:\n{menu}\n\nFile name: {mask.mask(Path(name).name)[0]}\nSheets: {', '.join(conv.get('sheets') or []) or '-'}\n"
            f"Headings: {' | '.join((conv.get('headings') or [])[:12]) or '-'}\n\nText (masked, first part):\n"
            f"{(conv.get('markdown') or '')[:MODEL_TEXT]}")
    schema = {"type": "object", "additionalProperties": False, "required": ["doc_type", "confidence"],
              "properties": {"doc_type": {"type": "string", "enum": keys},
                             "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                             "reason": {"type": "string"}}}
    try:
        text, _ = model.ask(SYSTEM, user, schema=schema, max_tokens=400, model="grain")
        ans = model.json_from(text)
    except model.ModelError as e:
        guess.setdefault("notes", []).append(f"model failed: {str(e)[:160]}")
        return None
    key = ans.get("doc_type")
    if key not in keys:
        guess.setdefault("notes", []).append("model answered a type that is not on the list; ignored")
        return None
    try:
        conf = max(0.0, min(0.95, float(ans.get("confidence"))))
    except (TypeError, ValueError):
        conf = 0.0
    return {"doc_type": key, "artifact": by_key(key)["artifact"], "confidence": round(conf, 3), "method": "model",
            "why": [str(ans.get("reason") or "")[:200]], "guess": key}


def question(doc_type: str | None, project: str | None) -> str:
    if not doc_type or doc_type == "other":
        return "这份文件是什么材料？例如 BOQ、工勘报告、交付计划、周报。"
    t = by_key(doc_type)
    where = f"{project} 项目的 " if project else ""
    return f"这是 {where}{t['zh']}吗？"


def decide(name: str, conv: dict, project: str | None = None) -> dict:
    """{doc_type, artifact, confidence, method, why, status, ask, notes}."""
    r = rules(name, conv)
    r["notes"] = []
    limit = ask_below()
    if r["confidence"] >= limit:
        return {**r, "status": "filed", "ask": None}
    m = ask_model(name, conv, r)
    if m and m["confidence"] >= limit:
        return {**m, "ranked": r["ranked"], "notes": r["notes"], "status": "filed", "ask": None}
    pick = m or r
    return {**pick, "ranked": r["ranked"], "notes": r["notes"], "status": "ask",
            "ask": question(pick.get("guess"), project)}
