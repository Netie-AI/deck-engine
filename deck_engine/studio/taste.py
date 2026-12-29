"""Taste: does a page use the whole sheet and speak loudly enough? Measured on the fitted page, not guessed from the spec.

critic.py asks whether a page is broken. A page can pass all of it and still be dull: 14px labels in boxes made for more
words, half a panel blank, nothing that is seen first. That is what happens when a form drawn for a packed page is filled
with a short text. Two things here:

    judge(slide_report)      what a person would say about the page, with a score, for ranking candidates and for repair lines
    settle(spec)             each slide set in the largest type that still fits (`text_scale` on the slide), measured by rendering

    python -m deck_engine.studio.taste deck.json [-o out]      settle, render and print the verdict per page

The sizes are for a 1920 page, where 20px is 10pt on a PowerPoint slide and 18px is 9pt.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

READ, LABEL = 20, 16                    # the size most of the words should have, and the least a label should have
SCALES = (1.45, 1.3, 1.15, 1.02)        # tried from the largest; 1.02 is hardly more than letting the tables grow
FREE = ("cover", "section", "agenda", "statement", "quote", "closing", "hero_image", "canvas")      # these bring their own type
VOICE = 9.5                             # measured 29 Dec 2026: 50 content pages people liked have 9.9 or more, the pages called slop 4 to 8.5
FREE_VOICE = 6.2                        # a free page may hold more air; the ones liked have 6.4 to 38, the ones refused 2.8 to 6.1
SAY = {
    "echo": "\"{echo}\" is said twice: say it once and give the box to a fact",
    "quiet": "words and charts fill only {voice}% of the page (good pages: 10 or more): a form made for more content. Enlarge, cut boxes, or use a page made for few words",
    "small": "most words are {body}px: set them at {read}px or more, there is room",
    "tiny": "{share}% of the characters are under {label}px",
    "flat": "nothing is seen first: the largest type is {top}px next to {body}px, make the point at least twice as large",
    "hole": "a blank area of {hole}% of the page: move content into it, enlarge what is there, or let a picture fill it",
    "sparse": "{sparse}: cut the box to its words or enlarge them",
}
COST = {"echo": 30, "quiet": 30, "small": 25, "tiny": 15, "flat": 15, "hole": 20, "sparse": 8}


def facts(slide: dict) -> dict:
    m = slide.get("metrics") or {}
    sizes = sorted((float(k), n) for k, n in (m.get("type") or {}).items())
    total = sum(n for _, n in sizes) or 1
    run, body = 0.0, 0.0
    for z, n in sizes:                  # the size of the middle character
        run += n
        if run * 2 >= total:
            body = z
            break
    seen = m.get("seen") or {}
    ink = 100 * sum(n * z * z for z, n in sizes) / (1920 * 1080)
    return {"voice": round(ink + 25 * float(seen.get("chart") or 0) + 25 * min(1, float(seen.get("art") or 0)), 1), "body": body, "top": sizes[-1][0] if sizes else 0.0, "tiny": sum(n for z, n in sizes if z < LABEL) / total, "chars": total if sizes else 0,
            "hole": float((m.get("empty_rect") or {}).get("share") or 0), "sparse": [x["msg"] for x in slide.get("issues") or [] if x["rule"] == "sparse"]}


def echo(page: dict | None) -> list[str]:
    """Words that stand on a free page twice, once as a heading and once under it. A figure may come back; a phrase may not."""
    said = [str(b["text"]).replace("==", "").strip() for b in (page or {}).get("boxes") or [] if b.get("text") and b.get("role") not in ("title", "art", "source")]
    return [t for i, t in enumerate(said) if len(t) > 1 and any(u.startswith(t.rstrip(" ·、，,")) for u in said[i + 1:i + 2]) and not t[:1].isdigit()]


def judge(slide: dict, page: dict | None = None) -> dict:
    """-> {score, faults: [{rule, say}], facts}. A page without words (a full picture) is not judged on its type."""
    f, out = facts(slide), []
    values = {"body": round(f["body"]), "top": round(f["top"]), "share": round(100 * f["tiny"]), "hole": round(100 * f["hole"]), "read": READ, "label": LABEL, "voice": f["voice"]}
    add = lambda rule, **k: out.append({"rule": rule, "say": SAY[rule].format(**{**values, **k})})
    if f["chars"]:
        if f["voice"] < (FREE_VOICE if slide.get("layout") == "canvas" else VOICE) and (slide.get("layout") == "canvas" or slide.get("layout") not in FREE):
            add("quiet")
        if f["body"] < READ:
            add("small")
        if f["tiny"] > .3:
            add("tiny")
        if f["top"] < 2 * f["body"]:
            add("flat")
    if echo(page):
        add("echo", echo=echo(page)[0][:20])
    if f["hole"] > .22:
        add("hole")
    for x in f["sparse"][:3]:
        add("sparse", sparse=x)
    return {"score": max(0, 100 - sum(COST[x["rule"]] for x in out)), "faults": out, "facts": f}


def broken(slide: dict) -> int:
    """What larger type may not cause: words cut, squeezed or over each other."""
    return sum(x["severity"] == "fail" or x["rule"] in ("shrunk", "overflow", "text_overlap", "min_font", "title_lines") for x in slide.get("issues") or [])


def louder(s: dict, k: float) -> dict:
    """The slide with larger type everywhere; a table takes the largest its rows allow."""
    return {**s, "text_scale": k, "blocks": [{**b, "grow": True} if isinstance(b, dict) and b.get("type") == "table" and not b.get("total") else b for b in s.get("blocks") or []]}


def better(a: dict, b: dict) -> bool:
    """Louder on the whole, and the one large thing did not shrink to make room for its labels."""
    x, y = judge(a), judge(b)
    return x["score"] >= y["score"] and x["facts"]["voice"] > y["facts"]["voice"] and x["facts"]["top"] >= .92 * y["facts"]["top"]


def settle(spec: dict, render=None, base_dir=None) -> tuple[dict, dict]:
    """Every content slide in the largest type that breaks nothing the slide did not break before. -> (spec, report of it)."""
    from ..engine import render as R
    render, spec = render or R, copy.deepcopy(spec)
    look = lambda s: render(s, formats=("png",), base_dir=base_dir)["report"]
    was = look(spec)
    open_ = [i for i, s in enumerate(spec["slides"]) if s.get("layout", "auto") not in FREE and not s.get("text_scale")]
    for k in SCALES:
        if not open_:
            break
        part = {**spec, "slides": [louder(spec["slides"][i], k) for i in open_]}
        rep = look(part)["slides"]
        for j, i in enumerate(list(open_)):
            if broken(rep[j]) <= broken(was["slides"][i]) and better(rep[j], was["slides"][i]):
                spec["slides"][i] = part["slides"][j]
                open_.remove(i)
    return spec, look(spec)


def choose(pages: list[dict], n: int = 4, render=None, base_dir=None) -> list[dict]:
    """Draw more than you show. pages: [{id, spec}] of one slide each, from the form bank, bloom and layers together. Each is set
    in the largest type that fits, broken ones go, and the best n are taken that do not look like one already taken.
    -> [{id, spec, score, faults}], best first; fewer than n when the rest is broken."""
    import io

    from PIL import Image

    from ..engine import render as R
    from . import look
    done = []
    for k, p in enumerate(pages):
        try:
            spec, rep = settle(p["spec"], render, base_dir)
            s = rep["slides"][0]
            if broken(s):
                continue
            png = (render or R)(spec, formats=("png",), base_dir=base_dir)["files"]["slides/01.png"]
        except (ValueError, KeyError):                         # one page that cannot be drawn does not take the others with it
            continue
        done.append({**p, "spec": spec, **judge(s, spec["slides"][0]), "k": k, "sig": look.slide_signature(Image.open(io.BytesIO(png)))})
    done.sort(key=lambda p: (-p["score"], p["k"]))             # the order they were drawn in decides between equals: that is the seed's
    out: list[dict] = []
    for far in (look.CLEAR, look.SAME, 0):
        for p in done:
            if len(out) < n and p not in out and all(look.slide_distance(p["sig"], q["sig"]) >= far for q in out):
                out.append(p)
    return [{k: v for k, v in p.items() if k not in ("sig", "k", "facts")} for p in out]


def main(argv=None) -> int:
    a = list(argv if argv is not None else sys.argv[1:])
    out = Path(a.pop(a.index("-o") + 1)) if "-o" in a else None
    a = [x for x in a if x != "-o"]
    if len(a) != 1:
        print(__doc__)
        return 2
    p = Path(a[0])
    from . import formbank
    spec, rep = settle(formbank.read(p), base_dir=p.parent)
    if out:
        from ..engine import render
        render(spec, formats=("pptx", "png"), out_dir=out, base_dir=p.parent)
        (out / "settled.json").write_text(json.dumps(spec, ensure_ascii=False), "utf-8")
    for s, x in zip(spec["slides"], rep["slides"]):
        j = judge(x, s)
        print(f"{x['i'] + 1:>3}  {j['score']:>3}  x{s.get('text_scale', 1)}  {x.get('title', '')[:40]}" + "".join(f"\n        {y['rule']}: {y['say']}" for y in j["faults"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
