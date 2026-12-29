"""The step before the drawing: notes to the content of `bloom`, a picture of a dense page to the spec of `panorama`.

    python -m deck_engine.studio.redraw notes notes.txt table.csv -n 12 -o out/looks      one message, many pages
    python -m deck_engine.studio.redraw picture page.png -o out/page [--via claude|see]   a dense page, editable again

The model only reads: it copies words and figures into named fields. Code decides what may be drawn. Notes: a figure that
is not in them is taken out (`trace.check`), and a page whose facts are missing is not offered, its question is.
Picture: the answer must be a valid panorama, goes back with the faults, and every figure read off a picture is listed in
`read` for a person to check, because nothing here can prove it (law 8). `ask(prompt) -> text`: any model.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .. import panorama
from . import bloom, trace
from .model import json_from

NOTES = """Read the notes and fill in this JSON for ONE message, the most important change the notes prove. Copy figures exactly as written. "claim" is always required: a full sentence of what this is about. When the notes have no figures, write claim from the request sentence (the words after 一句话多种页面, or the first sentence). Leave out series, pairs and any other field the notes do not give; never invent figures.
Language of the words: the language of the notes.
{"claim": "a full sentence with the result, at most 26 characters, a comma in the middle", "human": "the same for a person in the street, at most 18 characters", "verse": "the point as a line of 6 to 12 characters in two halves with a comma", "seal": "one character for the outcome",
 "kicker": "what this is and the year", "metric": "name of the ONE measure", "unit": "% or its unit", "series": [["period", number]],
 "pair_names": ["before", "after"], "pairs": [{"name": "at most 6 characters", "a": number before, "b": number after, "unit": ""}],
 "drivers": [{"title": "at most 6 characters", "value": "a figure with its unit, at most 5 characters", "text": "why it matters, at most 28 characters"}],
 "points": [{"title": "at most 6 characters", "value": "a figure with its unit, at most 7 characters, or \"\"", "text": "at most 22 characters"}],
 "ask": "the decision wanted, at most 20 characters", "source": "where the figures come from", "who": "team", "date": "", "name": "at most 10 characters", "masthead": "a newspaper name of 4 characters"}
"series": 4 to 10 periods of the same measure, numbers only. "pairs": 2 to 4 measures at the same two moments. "drivers": 3 reasons the notes give. "points": 2 to 4 facts that support the claim, the strongest first; always give these, also when there are no figures. A plan is not a result: never say a planned step caused a past change.
JSON only.

NOTES
"""

PICTURE = """The picture is one dense page: solid name blocks down the left, a panel beside each. Copy it into this JSON. Copy every word and figure exactly, in its language; add nothing, leave nothing out, never merge two names.
{"title": "", "footer": "small print at the bottom, without the page number", "bands": [ from top to bottom, each {"label": "the name block, \\n where the line breaks", "kind": "cells" | "lanes" | "zones", ...} ]}
- cells: a grid of figures. "cols": [{"head": "name above the column", "hot": true only when that column is in the accent colour, "cells": [{"value": "316", "unit": "", "text": "words under it"}]}]. Every column has the same number of cells.
- lanes: layers. "caption": a line above them or "". "roles": the cards on the left [{"title": "", "text": ""}]. "lanes": [{"head": "", "sub": "the smaller line", "items": ["one string for each chip"], "tone": "blue" | "grey" | "plain"}]. A logo is written as its words.
- zones: groups side by side. "zones": [{"side": "the word at its left edge", "more": true when it ends in dots, "cols": [{"head": "", "items": [row 1, row 2]}]}]. A row is a string, "" when that place is empty, or a list when one head stands over several chips: [["A", "B"], ["C", "D"]].
Put ==marks== round words set in the accent colour inside a line of another colour. A chip of more than 7 Chinese characters gets one \\n in the middle.
JSON only."""


def _show(rows: list[dict]) -> str:
    return " | ".join(rows[0]) + "\n" + "\n".join(" | ".join(str(v) for v in r.values()) for r in rows) if rows else ""


def claim_of(notes: str) -> str:
    """The request sentence bloom can draw when the model left claim out. Strips 一句话多种页面:."""
    t = str(notes or "")
    if "JSON only." in t:
        t = t.split("JSON only.", 1)[-1]
    t = re.sub(r"^\s*NOTES\s*", "", t).strip()
    lines = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.startswith(("[", "{"))]
    head = re.compile(r"^(?:一句话多种页面|多种页面|四种?(?:版式|样子|风格)|one[\s-]?line.{0,12}many[\s-]?pages|four (?:looks|styles|pages))\s*[:：]\s*(.+)", re.I)
    for ln in lines:
        m = head.match(ln)
        if m and m.group(1).strip():
            return m.group(1).strip()[:80]
    for ln in lines:
        s = re.sub(r"^笔记[:：]\s*", "", ln).strip()
        if len(re.sub(r"\s+", "", s)) >= 8:
            return s[:80]
    return (lines[0] if lines else "")[:80]


def content(notes: str, ask, sets: dict | None = None) -> tuple[dict, list[str]]:
    """Notes (and tables) -> (the content bloom draws from, what was taken out because the notes do not hold it)."""
    told = notes + "".join(f"\n\n[{k}]\n{_show(v)}" for k, v in (sets or {}).items())
    got = json_from(ask(NOTES + told)) or {}
    if not str(got.get("claim") or "").strip():
        got["claim"] = claim_of(told)
    return prove(got, sets or {}, notes)


def prove(got: dict, sets: dict, notes: str) -> tuple[dict, list[str]]:
    c, out = dict(got), []

    def held(v) -> bool:
        return not trace.check({"slides": [{"t": v}]}, sets, notes)
    s = [x for x in c.get("series") or [] if isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[1], (int, float))]
    bad = [x for x in s if not held(f"{x[1]:g}")]
    if bad:                                      # a line with a hole in it says something else: all or nothing
        out.append(f"series: {bad[0][1]:g} is not in the notes")
    c["series"] = [] if bad else [[str(k), v] for k, v in s]
    c["pairs"] = [p for p in c.get("pairs") or [] if isinstance(p, dict) and all(isinstance(p.get(k), (int, float)) for k in "ab")]
    for p in [p for p in c["pairs"] if not (held(f"{p['a']:g}") and held(f"{p['b']:g}"))]:
        out.append(f"pairs: {p.get('name')} is not in the notes")
        c["pairs"].remove(p)
    c["drivers"] = [d for d in c.get("drivers") or [] if isinstance(d, dict) and d.get("title") and (d.get("value") or d.get("text"))]
    for d in [d for d in c["drivers"] if re.search(r"\d", f"{d.get('value', '')}{d.get('text', '')}") and not held(f"{d.get('value', '')} {d.get('text', '')}")]:
        out.append(f"drivers: {d['title']}, {d.get('value') or d.get('text')} is not in the notes")
        c["drivers"].remove(d)
    for d in c["drivers"]:
        d.setdefault("text", "")
    c["points"] = [{"title": str(p["title"]), "value": str(p.get("value") or ""), "text": str(p.get("text") or "")} for p in c.get("points") or [] if isinstance(p, dict) and p.get("title")]
    for p in [p for p in c["points"] if not held(f"{p['title']} {p['value']} {p['text']}")]:
        out.append(f"points: {p['title']}, {p['value']} is not in the notes")
        c["points"].remove(p)
    for k in ("claim", "human", "ask"):
        if c.get(k) and not held(str(c[k])):
            out.append(f"{k}: a figure is not in the notes: {c[k]}")
            c.pop(k)
    if not c.get("claim"):
        raise ValueError("no claim the notes prove: " + "; ".join(out))
    return {k: v for k, v in c.items() if v not in (None, "", [])}, out


def figures(bands: list[dict]) -> list[str]:
    """Every figure on the page with its place, for a person to check against the picture."""
    out = []
    for b in bands:
        for c in b.get("cols") or [] if b.get("kind") == "cells" else []:
            out += [f"{c.get('head')}: {x.get('value')}{x.get('unit', '')} {x.get('text', '')}".strip() for x in c.get("cells") or []]
    return out


def sheet(ask, rounds: int = 2, pack: str = "huawei-red") -> tuple[dict, dict]:
    """A picture (already bound into `ask`) -> (deck spec, {read: figures to check, faults})."""
    said, faults, got = PICTURE, ["nothing read"], {}
    for _ in range(rounds + 1):
        got = json_from(ask(said)) or {}
        faults = panorama.check({"bands": got.get("bands")}, "page") or ([] if str(got.get("title") or "").strip() else ["title: missing"])
        if not faults:
            break
        said = PICTURE + "\n\nYour answer:\n" + json.dumps(got, ensure_ascii=False) + "\n\nWrong, look at the picture again and change only this:\n- " + "\n- ".join(faults[:12])
    if faults:
        raise ValueError("this picture did not read as a panorama: " + "; ".join(faults[:4]))
    meta = {"title": re.sub("==", "", got["title"]), "lang": "zh" if re.search(r"[\u4e00-\u9fff]", got["title"]) else "en", **({"label": got["footer"]} if got.get("footer") else {})}
    spec = {"meta": meta, "style": {"pack": pack}, "slides": [{"layout": "panels", "title": got["title"], "blocks": [{"type": "diagram", "diagram": "panorama", "bands": got["bands"]}]}]}
    return spec, {"read": figures(got["bands"]), "faults": []}


def main(argv=None) -> int:
    from .. import engine
    from . import data, from_image, model
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.redraw")
    ap.add_argument("cmd", choices=("notes", "picture"))
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("-n", type=int, default=12)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--occasion", choices=bloom.OCCASIONS)
    ap.add_argument("--via", choices=("claude", "see"))
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("-o", "--out", type=Path, default=Path("out/redraw"))
    a = ap.parse_args(argv)
    if a.cmd == "picture":
        img = a.files[0].resolve()
        run = from_image.runner(a.via, a.model)
        spec, rep = sheet(lambda p: run(f"Read the picture {img}.\n\n{p}" if run.reads_files else p, img))
    else:
        sets, notes = {}, []
        for f in a.files:
            if f.suffix.lower() in (".csv", ".tsv", ".xlsx", ".xls", ".json"):
                for d in data.parse(f.name, f.read_bytes(), set(sets)):
                    sets[d["name"]] = d["rows"]
            else:
                notes.append(f.read_text("utf-8-sig"))
        c, gone = content("\n\n".join(notes), lambda p: model.ask("You copy facts into JSON.", p), sets)
        got = bloom.pick(c, a.n, a.seed, a.occasion)
        spec, rep = bloom.deck(c, got["pages"], a.seed), {"content": c, "taken_out": gone, "asks": got["asks"]}
    res = engine.render(spec, formats=("html", "png", "pptx"), out_dir=a.out)["report"]
    (a.out / "read.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    print(f"fails={res['fails']} -> {a.out}")
    return 1 if res["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
