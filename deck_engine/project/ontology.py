"""Facts with provenance: file, place, quote. Cross-file links when two papers share a name, a figure or a date."""
from __future__ import annotations

import re

from .harness import ask_json

ACTION = re.compile(r"下一步|行动|要做|跟进|负责|截止|完成|提交|next step|action|todo|follow[- ]?up|owner|due|must|need to|will ", re.I)
GOAL = re.compile(r"目标|衡量|kpi|goal|target|measure|达到|完成率", re.I)
DATE = re.compile(
    r"20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}|20\d{2}年\d{1,2}月|\d{1,2}月\d{1,2}日|"
    r"\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}|"
    r"Q[1-4]|每(?:周|月)[一二三四五六日天]?|every (?:Monday|Tuesday|Wednesday|Thursday|Friday)|日前|之前",
    re.I)
NUM = re.compile(r"\d+(?:\.\d+)?%?")
OWNER = re.compile(r"([\u4e00-\u9fff]{2,4}示例|[A-Z][a-z]+ Example|负责[人]?[:： ]*[\u4e00-\u9fffA-Za-z]{2,12})")
FIND = re.compile(r"没有|不足|风险|问题|缺口|delay|risk|gap|missing|failed|late", re.I)

ENRICH = """You read numbered lines from one project's papers. Each line already has a file and a place.
Return facts that a later answer or a plan can cite. Every fact must copy a quote that stands in the named line, word for word.
JSON only: {"facts": [{"text": "", "kind": "info|action|goal|date|owner|finding", "unit": "U1", "quote": ""}],
 "links": [{"a": "F1", "b": "F2", "kind": "same|follow|owner", "why": ""}]}"""

SCHEMA = {
    "type": "object",
    "required": ["facts"],
    "properties": {
        "facts": {"type": "array", "items": {"type": "object", "required": ["text", "unit", "quote"],
                                            "properties": {"text": {"type": "string"}, "unit": {"type": "string"}, "quote": {"type": "string"}}}},
        "links": {"type": "array"},
    },
}


def kind_of(text: str) -> str:
    if ACTION.search(text):
        return "action"
    if GOAL.search(text):
        return "goal"
    if FIND.search(text):
        return "finding"
    if DATE.search(text):
        return "date"
    if OWNER.search(text):
        return "owner"
    return "info"


def units_from(files: list[dict]) -> list[dict]:
    """files: [{id, name, rows: [{loc, text}]}]"""
    out = []
    for f in files:
        for i, r in enumerate(f.get("rows") or [], 1):
            quote = re.sub(r"\s+", " ", str(r.get("text") or "")).strip()
            if len(quote) < 2:
                continue
            out.append({"id": f"U{len(out) + 1}", "file": f["id"], "name": f["name"], "loc": r.get("loc") or f"p {i}",
                        "para": i, "quote": quote[:500]})
    return out


def facts_from(units: list[dict]) -> list[dict]:
    out = []
    for u in units:
        text = u["quote"]
        if len(text) < 4 or text.startswith("#") or (u["loc"].endswith("row 1") and not NUM.search(text)):
            continue
        kind = kind_of(text)
        if "row " in str(u.get("loc") or "") and kind == "finding":
            bare = re.sub(r"\b[\w ]+:\s*", " ", text)
            if not FIND.search(bare):
                kind = "info"
        out.append({"id": f"F{len(out) + 1}", "kind": kind, "text": text[:400], "quote": text[:400],
                    "file": u["file"], "name": u["name"], "loc": u["loc"], "unit": u["id"]})
    return out


def _tokens(text: str) -> set[str]:
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", text)}
    grams = {text[i:i + 2] for i in range(len(text) - 1) if "\u4e00" <= text[i] <= "\u9fff"}
    nums = set(NUM.findall(text))
    return words | grams | nums


def links_from(facts: list[dict]) -> list[dict]:
    out, seen = [], set()
    bags = [(f, _tokens(f["text"])) for f in facts]
    for i, (a, ta) in enumerate(bags):
        for b, tb in bags[i + 1:]:
            if a["file"] == b["file"]:
                continue
            share = ta & tb
            nums = {x for x in share if NUM.fullmatch(x)}
            if len(share) < 2 and not nums:
                continue
            key = (a["id"], b["id"])
            if key in seen:
                continue
            seen.add(key)
            why = "shared " + ", ".join(sorted(share)[:4])
            kind = "same" if nums or len(share) >= 3 else "follow"
            out.append({"a": a["id"], "b": b["id"], "kind": kind, "why": why[:120]})
            if len(out) >= 200:
                return out
    return out


def prove(units: list[dict], facts: list[dict]) -> list[dict]:
    by = {u["id"]: u for u in units}
    out = []
    for x in facts:
        u = by.get(str(x.get("unit") or ""))
        quote = str(x.get("quote") or "").strip()
        text = str(x.get("text") or "").strip()
        if not u or not text or not quote:
            continue
        if quote not in u["quote"] and u["quote"] not in quote:
            continue
        kind = x.get("kind") if x.get("kind") in ("info", "action", "goal", "date", "owner", "finding") else kind_of(text)
        out.append({"id": f"F{len(out) + 1}", "kind": kind, "text": text[:400], "quote": quote[:400],
                    "file": u["file"], "name": u["name"], "loc": u["loc"], "unit": u["id"]})
    return out


def build(files: list[dict], ask=None, was: dict | None = None) -> dict:
    """Units, facts and links of the papers. By rules; with `ask` a model reads the papers it has not read yet. was: the index before this one:
    what a model found in a paper that is still there is taken over, so no paper is sent a second time. `by_model`: the ids of the papers a model read."""
    units = units_from(files)
    ids = {f["id"] for f in files}
    done = [i for i in (was or {}).get("by_model") or [] if i in ids]
    place = {(u["file"], u["loc"]): u for u in units}
    facts = [{**f, "unit": place[f["file"], f["loc"]]["id"], "was": f["id"]} for f in (was or {}).get("facts") or [] if f["file"] in done and (f["file"], f["loc"]) in place]
    said = [x for x in (was or {}).get("links") or [] if x.get("by") == "model"]
    fresh = [u for u in units if u["file"] not in done][:400]
    if ask and fresh:
        shown = "\n".join(f"{u['id']} [{u['name']} | {u['loc']}] {u['quote']}" for u in fresh)
        got = ask_json(ask, ENRICH, shown, "facts", SCHEMA, dict)
        if "facts" in got:                      # {} when nobody gave a usable answer: these papers stay to be read
            facts += [{**f, "was": f"new F{n}"} for n, x in enumerate(got["facts"], 1) if isinstance(x, dict) for f in prove(fresh, [x])]
            said += [{**x, "a": f"new {x['a']}", "b": f"new {x['b']}"} for x in got.get("links") or [] if isinstance(x, dict) and x.get("a") and x.get("b") and x["a"] != x["b"]]
            done += list(dict.fromkeys(u["file"] for u in fresh))
    if ask:                                     # nothing to read in a picture or an empty file
        done += [f["id"] for f in files if f["id"] not in done and not any(u["file"] == f["id"] for u in units)]
    have = {f["file"] for f in facts}
    order = {f["id"]: n for n, f in enumerate(files)}
    facts = sorted([*facts, *({**f, "was": ""} for f in facts_from(units) if f["file"] not in have)], key=lambda f: order[f["file"]])
    new = {}
    for n, f in enumerate(facts, 1):
        f["id"] = f"F{n}"
        if w := f.pop("was"):
            new[w] = f["id"]
    links = [{"a": new[x["a"]], "b": new[x["b"]], "kind": str(x.get("kind") or "same")[:20], "why": str(x.get("why") or "")[:120], "by": "model"} for x in said if x["a"] in new and x["b"] in new]
    there = {frozenset((x["a"], x["b"])) for x in links}
    links += [x for x in links_from(facts) if frozenset((x["a"], x["b"])) not in there]
    return {"units": units, "facts": facts, "links": links[:200], "by_model": done, "files": [{"id": f["id"], "name": f["name"]} for f in files]}

