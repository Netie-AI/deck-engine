"""A good old page or picture becomes a better page: the idea of it kept, the drawing done again by the engine.

    python -m deck_engine.studio.kb_polish run    --kb /kb --state /state --mask terms.txt [--workers 6] [--limit N] [--min-quality 4]
    python -m deck_engine.studio.kb_polish status --state /state

Filling an old page as it stands gives an old page: baked art, small text, holes where the old deck had a photo. So every page
and every diagram, chart or table picture with a good card is shown to the model once. The model writes a native slide with the
same structure (what the parts are, how they relate, how many there are), made dense and clear with the engine's own blocks, in
neutral example content: no names, no figures of the original. The engine renders it, governance and a strict look decide, and
what passes is kept in templates.sqlite (table polished) with what the page is for, what it needs and from which paper.
kb_fill then fills it like any dense engine page. Nothing of it goes into git: it is made from company pages.

The page picture goes to the studio's vision model. For KB pages that is Ascend, or the Claude shim on this machine under the
owner's 15 Dec 2026 decision (kb_editable.image_runner holds the rule).
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import io
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from . import from_image, jsonfix, kb_editable, kb_fill as K, provider

KINDS = ("diagram", "chart", "kpi", "table", "device", "illustration", "text", "other")
COLS = ("ref", "status", "slide", "moment", "doc_types", "when_to_use", "relation", "needs", "pattern", "keywords", "look", "rounds", "source", "level", "quality", "note", "at")

PROMPT = """The picture is one page of an internal deck. Its idea is good, its drawing is dated. Write the page again as ONE native deck-engine slide that a
director would accept: the same idea and structure, a better drawing.

What the page is (from its library card): {card}

Read first: what are the parts, how many, how do they relate (sequence, layers, hierarchy, comparison, cause, whole and parts, trend, position), what does the reader look at first?
Then draw exactly that relation with the engine's blocks:
- layers or a system: the "arch" diagram with bands, groups and chips. Steps: a chain of cards with connect, or stairs. Comparison: a table with a verdict column, or two panels.
  Figures: kpis, charts with annotations. Cause: a table cause, evidence, action, or a tree. Rows of text: cards with icon, title, body and tags.
- the main drawing comes first and takes more than half of the page. Everything else serves it.
- a slide is not a form. "message" under the title, a row of key figures and a closing callout are extras: use at most {extras} of the three here. A row of key figures only if the
  picture itself is about figures.
- the library already has many pages drawn as: {common}. Draw this one another way. Hardly used so far, use one if it shows the relation honestly: {rare}.
- a page with little on it gets one thing such a page usually needs next to its main drawing (a short table, a chart, notes on the parts). No filler words.
- fill every column: a column whose one block is low (a process, a band of cards, a short table, 3 events) gets a second block under it, or the block goes across the page.
  A chart legend must match the colours you see: with highlight set, do not name the highlighted colour as a series. Panel titles short, at most 5 words. As many bands or steps as the title says.
- dense: at least {least} characters of text in total, at least 2 different block types, nothing under 14 px, no empty third of the page.

Content: neutral example content of the same field. Never copy a name of a customer, person, site, project or product code from the picture, and no figure from it:
write new, plausible, round example figures. Public technology words (CANN, NPU, Kubernetes, PUE, SLA) may stay. Language: {lang}.
Title: one claim with one figure marked ==like this==, at most 2 lines. source: "{illus}".
No photographs, no image blocks, no canvas layout, no exemplar key. Icons only from: {icons}

{pack}

Two finished slides in the house style, for the level of finish (do not copy their topic):
{examples}
{notes}
Also say what the page is for, so that others find it:
 moment (one of: {moments}), doc_types (1 to 3 of: {types}), when (one short sentence: use this page when ...), relation (one word group),
 pattern (the drawing in one line), keywords (6 to 10 English words),
 needs (3 to 7 fields a person must supply: name, type number|date|name|list|text|picture|table|series, from = one of: {sources}).
JSON only: {{"slide": {{...}}, "moment": "", "doc_types": [], "when": "", "relation": "", "pattern": "", "keywords": "", "needs": [{{"name": "", "type": "", "from": ""}}]}}"""


def db(state: Path) -> sqlite3.Connection:
    state.mkdir(parents=True, exist_ok=True)
    d = sqlite3.connect(state / "templates.sqlite", timeout=60)
    d.execute(f"CREATE TABLE IF NOT EXISTS polished({', '.join(c + (' TEXT PRIMARY KEY' if c == 'ref' else ' REAL' if c in ('look', 'rounds', 'quality') else ' TEXT') for c in COLS)})")
    return d


def sources(kb: Path, min_quality: int = 4) -> list[dict]:
    """Good pages, and good pictures inside pages, that carry a structure worth drawing again; kinds take turns, so an early stop is still varied."""
    c = sqlite3.connect(f"file:{kb / 'cards.sqlite'}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT * FROM cards WHERE quality >= ?", (min_quality,))]
    c.close()
    by = collections.defaultdict(list)
    for r in sorted(rows, key=lambda r: (r["level"] != "page", -(r["quality"] or 0), r["id"])):
        if r["kind"] in KINDS and not (r["level"] == "asset" and r["kind"] not in ("diagram", "chart", "table", "kpi")):
            r["ref"] = r["id"].split("/", 1)[1] if r["id"].startswith("local/") else r["id"]
            by[r["kind"]].append(r)
    out, k = [], 0
    while any(by.values()):
        kind = KINDS[k % len(KINDS)]
        k += 1
        take = 3 if kind == "diagram" else 1
        out += by[kind][:take]
        del by[kind][:take]
    return out


def examples(kind: str, n: int = 2) -> str:
    want = {"table": "table", "chart": "chart", "kpi": "kpis", "diagram": "diagram"}.get(kind, "cards")
    pats = sorted(K.patterns(), key=lambda t: (not any(want in x for x in t["kinds"]), t["ref"]))
    pick = pats[:12]
    pick = sorted(pick, key=lambda t: len(json.dumps(t["native"])))[len(pick) // 2:][:n]
    return "\n".join(json.dumps(t["native"], ensure_ascii=False) for t in pick)


def clean(o: dict) -> dict:
    s = o.get("slide")
    if isinstance(s, dict) and isinstance(s.get("slides"), list) and s["slides"]:
        s = s["slides"][0]
    if not isinstance(s, dict) or not s.get("title") or not s.get("blocks"):
        raise ValueError("the answer has no slide with a title and blocks")
    if s.get("layout") == "canvas":
        raise ValueError("canvas is not allowed here: use the engine's layouts")
    for k in ("exemplar", "notes", "image", "tab", "kicker"):
        s.pop(k, None)
    return s


def drawing(b: dict) -> str:
    v = b.get("diagram") or b.get("chart") if b.get("type") in ("diagram", "chart") else b.get("style") if b.get("type") == "cards" and b.get("connect") is None else "chain" if b.get("connect") else ""
    return f"{b.get('type')}{':' + str(v) if v else ''}"


def frame(slide: dict) -> list[str]:
    """The parts that made every page look the same: a message strip, a row of figures on top, a callout bar at the end."""
    b = [x for x in slide.get("blocks") or [] if isinstance(x, dict)]
    out = ["message"] if slide.get("message") else []
    out += ["kpis row"] if b and any(x.get("type") == "kpis" for x in b[:2]) and len(b) > 1 else []
    out += ["closing callout"] if b and b[-1].get("type") == "callout" else []
    return out


def signature(slide: dict) -> str:
    """The drawing of a page without its extras: what must not repeat too often."""
    b = [drawing(x) for x in slide.get("blocks") or [] if isinstance(x, dict) and x.get("type") not in ("callout", "spacer")]
    return "|".join(b[1:] if len(b) > 1 and b[0].startswith("kpis") else b)


class Drawn:
    """What the library already holds, kept while a run goes on, so its pages do not converge on one composition."""
    ALL = [f"diagram:{x}" for x in ("cycle", "pyramid", "funnel", "process", "matrix", "house", "layers", "arch", "delta", "stairs", "hub", "treemap")] + \
          [f"chart:{x}" for x in ("waterfall", "radar", "bubble", "pareto", "tornado", "combo", "dumbbell", "gantt", "scatter", "donut", "hbar", "area", "stacked", "line", "column")] + \
          ["timeline", "events", "big_number", "cards:chain", "cards:band", "cards:float", "table", "layout:exhibits", "layout:dashboard", "layout:framework", "layout:chart_drivers", "layout:diagram_side", "layout:columns"]

    def __init__(self):
        self.sig, self.kind, self.n = collections.Counter(), collections.Counter(), 0

    def add(self, slide: dict):
        with K.LOCK:
            self.n += 1
            self.sig[signature(slide)] += 1
            self.kind.update({drawing(b) for b in K.walk_blocks(slide)} | {f"layout:{slide.get('layout')}"})

    def common(self) -> str:
        with K.LOCK:
            return "; ".join(k.replace("|", " + ") for k, v in self.sig.most_common(8) if v > 1) or "a row of figures, a table and a callout"

    def rare(self, seed: str) -> str:
        with K.LOCK:
            rest = sorted(self.ALL, key=lambda k: (self.kind[k], K.hashlib.sha1((seed + k).encode()).hexdigest()))
        return ", ".join(rest[:14])


def problems(slide: dict, mask: K.Masker, least: int, drawn: Drawn | None = None, extras: int = 2) -> list[str]:
    from .. import schema
    out = [f"schema: {e}" for e in schema.validate({"kind": "deck", "meta": {"title": "x"}, "style": {"pack": "hw-report"}, "slides": [slide]})[:8]]
    text = [x for x in K._strings(slide)]
    names = sorted({m.group(0) for x in text for m in (mask.rx.finditer(x) if mask.rx else ())})
    if names:
        out.append(f"names that must not appear: {', '.join(names[:6])}")
    n = sum(K.units(x) for x in text)
    if n < 0.85 * least:
        out.append(f"too thin: {round(n)} characters, at least {least}")
    if len({b.get("type") for b in K.walk_blocks(slide)} - {"text", None}) < 2:
        out.append("only one kind of block: add a second that supports the first (key figures, a short table, a chart, cards)")
    f = frame(slide)
    if len(f) > extras:
        out.append(f"the same frame as every other page ({', '.join(f)}): leave out {len(f) - extras} of them and give the space to the main drawing")
    if drawn and drawn.sig[signature(slide)] >= 3:
        out.append(f"the library has this composition {drawn.sig[signature(slide)]} times already ({signature(slide).replace('|', ' + ')}): lead with another drawing, for example {drawn.rare(str(slide.get('title')))[:120]}")
    if any(b.get("type") == "image" for b in K.walk_blocks(slide)):
        out.append("image blocks are not allowed")
    return out


def polish(r: dict, kb: Path, state: Path, mask: K.Masker, rounds: int = 3, pass_look: float = 4, drawn: Drawn | None = None) -> dict:
    """One page. Returns the row to keep: done when it rendered clean and the look step gave it `pass_look` or more."""
    from .. import icons
    img = kb / r["file"]
    pic = from_image.data_uri(img, 1600)
    zh = any("\u4e00" <= ch <= "\u9fff" for ch in f"{r.get('what') or ''}{r.get('use_for') or ''}") and int(K.hashlib.sha1(r["ref"].encode()).hexdigest(), 16) % 2 == 0
    drawn = drawn or Drawn()
    extras = (1, 1, 2, 0, 1)[int(K.hashlib.sha1(r["ref"].encode()).hexdigest(), 16) % 5] + (r["kind"] == "kpi")
    least = 520 if r["kind"] in ("diagram", "device", "illustration") else 420
    notes, best, last = "", None, ""
    for n in range(1, rounds + 1):
        try:
            text, _ = provider.see(PROMPT.format(card="; ".join(str(r.get(k)) for k in ("what_en", "nature", "intent", "use_for", "improve") if r.get(k))[:900], least=least, extras=("none", "one", "two", "three")[min(3, extras)], common=drawn.common(), rare=drawn.rare(r["ref"]),
                                                 lang="Chinese (keep public technology words)" if zh else "English", illus="示例数据" if zh else "illustrative data",
                                                 icons=", ".join(sorted(icons.NAMES)[:140]), pack=from_image.skill_text(False), examples=examples(r["kind"]), notes=notes,
                                                 moments="; ".join(f"{k} = {v}" for k, v in K.MOMENTS.items()), types=", ".join(K.DOC_TYPES), sources=", ".join(K.SOURCES)), [pic], max_tokens=14000)
            o = jsonfix.json_from(text)
            if not isinstance(o, dict) or "slide" not in o:
                raise ValueError("no 'slide' in the answer: one JSON object, quotes inside strings escaped")
            slide = clean(o)
            bad = problems(slide, mask, least, drawn, extras)
            if any(b.startswith("schema") for b in bad):
                raise ValueError("; ".join(bad))
            shot = K.render_one(slide, kb, "zh" if zh else "en", K.LOOKS[int(K.hashlib.sha1(r["ref"].encode()).hexdigest(), 16) % len(K.LOOKS)])
        except Exception as e:      # noqa: BLE001  (a broken answer is one round)
            last = f"{type(e).__name__}: {str(e)[:400]}"
            notes = f"\nThe last answer could not be used: {last}\n"
            continue
        eye = K.look_at(shot["png"], str(slide["title"]))
        look = eye["score"] or 0
        hard = len(bad) + len(shot["fails"])
        if best is None or (hard, -look) < best[0]:
            best = ((hard, -look), slide, o, shot["png"], look, n, bad + shot["fails"] + eye["defects"])
        if not hard and look >= pass_look:
            break
        notes = ("\nYour last slide:\n" + json.dumps(slide, ensure_ascii=False) + "\nIt had these problems, fix every one and keep what was right:\n- "
                 + "\n- ".join((bad + shot["fails"] + eye["defects"])[:12]) + "\n")
    base = {"ref": r["ref"], "source": r.get("kb_set") or "", "level": r["level"], "quality": r["quality"], "at": time.strftime("%Y-%m-%d %H:%M"), "rounds": rounds}
    if best is None:
        return {**base, "status": "error", "note": last}
    (hard, neg), slide, o, png, look, n, left = best
    ok = hard == 0 and look >= pass_look
    if ok:
        drawn.add(slide)
    from PIL import Image
    f = state / "polished" / (r["ref"].replace("/", "_") + ".jpg")
    f.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(png)).convert("RGB").resize((1280, 720)).save(f, quality=82)
    return {**base, "status": "done" if ok else "weak", "slide": json.dumps(slide, ensure_ascii=False), "rounds": n, "look": look,
            "moment": o.get("moment") if o.get("moment") in K.MOMENTS else "value_props", "doc_types": json.dumps([x for x in o.get("doc_types") or [] if x in K.DOC_TYPES]),
            "when_to_use": str(o.get("when") or "")[:200], "relation": str(o.get("relation") or "")[:40], "pattern": str(o.get("pattern") or "")[:220],
            "keywords": str(o.get("keywords") if isinstance(o.get("keywords"), str) else " ".join(map(str, o.get("keywords") or [])))[:200],
            "needs": json.dumps([x for x in o.get("needs") or [] if isinstance(x, dict) and x.get("name") and x.get("from")], ensure_ascii=False), "note": "; ".join(left)[:400]}


def run(kb: Path, state: Path, mask: K.Masker, workers: int = 6, limit: int = 0, min_quality: int = 4, rounds: int = 3, budget: float = 0, shard: str = "", log=print) -> dict:
    kb_editable.image_runner("see", "")      # refuses any destination that may not read company pages
    d = db(state)
    drawn = Drawn()
    for ref, sl in d.execute("SELECT ref, slide FROM polished WHERE status = 'done' ORDER BY at, ref").fetchall():
        sl = json.loads(sl)
        if len(frame(sl)) > 2 or drawn.sig[signature(sl)] >= 3:      # made before the rules on sameness: drawn again
            d.execute("DELETE FROM polished WHERE ref = ?", (ref,))
        else:
            drawn.add(sl)
    d.commit()
    have = {r[0] for r in d.execute("SELECT ref FROM polished WHERE status IN ('done', 'weak')")}
    rows = sources(kb, min_quality)
    if shard:      # two runs on two model lanes: 0/2 and 1/2
        i, m = map(int, shard.split("/"))
        rows = [r for k, r in enumerate(rows) if k % m == i]
    rows = [r for r in rows if r["ref"] not in have and (kb / r["file"]).is_file()][:limit or None]
    log(f"{len(rows)} pages and pictures to draw again, {len(have)} already looked at")
    t0, n = time.time(), collections.Counter()

    def one(r):
        if budget and time.time() - t0 > budget:
            return None
        try:
            return polish(r, kb, state, mask, rounds, drawn=drawn)
        except Exception as e:      # noqa: BLE001  (one page never stops the run)
            return {"ref": r["ref"], "status": "error", "note": f"{type(e).__name__}: {str(e)[:300]}"}
    with cf.ThreadPoolExecutor(max(1, workers)) as ex:
        for f in cf.as_completed([ex.submit(one, r) for r in rows]):
            row = f.result()
            if row is None:
                n["later"] += 1
                continue
            with d:
                d.execute(f"INSERT OR REPLACE INTO polished VALUES({','.join('?' * len(COLS))})", [row.get(c) for c in COLS])
            n[row["status"]] += 1
            log(f"{sum(n.values())}/{len(rows)} {row['ref'][-24:]}: {row['status']} {row.get('moment') or ''} look {row.get('look')} round {row.get('rounds')} {(row.get('note') or '')[:110] if row['status'] != 'done' else ''}")
    d.close()
    return {"todo": len(rows), **n, "seconds": round(time.time() - t0)}


def export(state: Path, out: Path, mask: K.Masker) -> dict:
    """The redrawn pages for another server: slides, labels and pictures, no table of old pages, no file names. A page that still
    holds a term of the mask list stays behind."""
    import shutil
    (out / "polished").mkdir(parents=True, exist_ok=True)
    (out / "templates.sqlite").unlink(missing_ok=True)
    a, b = db(state), db(out)
    n = collections.Counter()
    for row in a.execute(f"SELECT {', '.join(COLS)} FROM polished WHERE status = 'done'").fetchall():
        d = dict(zip(COLS, row))
        if mask.rx and mask.rx.search(" ".join(str(d.get(k) or "") for k in ("slide", "when_to_use", "needs", "pattern", "keywords", "relation"))):
            n["left out"] += 1
            continue
        old, ref = d["ref"], "seed/" + K.hashlib.sha1(d["ref"].encode()).hexdigest()[:14] + "/p001"
        d.update(ref=ref, source="seed", note="")
        b.execute(f"INSERT OR REPLACE INTO polished VALUES({','.join('?' * len(COLS))})", [d[c] for c in COLS])
        pic = state / "polished" / (old.replace("/", "_") + ".jpg")
        if pic.is_file():
            shutil.copy(pic, out / "polished" / (ref.replace("/", "_") + ".jpg"))
        n["pages"] += 1
    b.execute("CREATE TABLE IF NOT EXISTS patterns(ref TEXT PRIMARY KEY, moment TEXT, doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT)")
    try:
        b.executemany("INSERT OR REPLACE INTO patterns VALUES(?,?,?,?,?,?)", a.execute("SELECT * FROM patterns").fetchall())
    except sqlite3.OperationalError:
        pass
    b.commit(), a.close(), b.close()
    return dict(n)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb_polish", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["run", "status", "export"])
    ap.add_argument("--kb", default=os.environ.get("KB_BUNDLE", "/kb"))
    ap.add_argument("--state", required=True)
    ap.add_argument("--mask", default=os.environ.get("KB_MASK_TERMS"))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-quality", type=int, default=4)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--budget", type=float, default=0)
    ap.add_argument("-o", "--out", default="seed")
    ap.add_argument("--shard", default="", help="i/n: this run takes every n-th page, starting at i")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(dict(db(Path(a.state)).execute("SELECT status, count(*) FROM polished GROUP BY 1").fetchall())))
        return 0
    if a.cmd == "export":
        print(json.dumps(export(Path(a.state), Path(a.out), K.Masker(a.mask))))
        return 0
    print(json.dumps(run(Path(a.kb), Path(a.state), K.Masker(a.mask), a.workers, a.limit, a.min_quality, a.rounds, a.budget, a.shard, lambda *x: print(time.strftime("%H:%M:%S"), *x, flush=True))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
