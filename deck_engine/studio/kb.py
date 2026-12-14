"""Huawei-KB as a toolbox for the studio: find a template, reuse a picture, fill slots into an editable PPTX.

The KB is the 资料汇集 hub on the NAS (DropConvert dc_hub.py). Every slides or images upload there gets
page pictures and, per page, an empty template: a blank background (all words lifted off) and a slot
spec (role, box 0-1, char budget, size pt, colour, instruction, tone). This module is the studio's
client for it, over HTTP only (law 1 style): DECK_STUDIO_KB_URL (e.g. https://netie.<tailnet>:8766)
and DECK_STUDIO_KB_TOKEN (the hub token, sent as X-Hub-Token; never stored, logged or returned).

Tools a model or the rules floor can call, in the order the studio tries them:
  find_templates(intent)   rank KB templates by layout type, purpose and how many slots of each role
  template(id, n)          blank background JPEG + slot spec of one page
  find_assets(query)       pictures DropConvert pulled out of KB files: reuse before searching the web
  fill(...)                background picture + native text boxes = an editable slide (PPTX)

Rule: reuse > adapt > generate. A KB template whose slots fit the content is filled as is; one that
nearly fits is adapted (slots moved, dropped or merged); only then does the engine compose from packs.
A KB picture that matches is reused; only then photos.py searches CC0/Pexels. Nothing here invents a
figure: kpi slots take bound cells or stay empty and are dropped.
Purchased and colleague templates stay on the NAS and in the user's store, never in this repo (law 2).
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROLES = ("title", "header", "kpi", "label", "body")
TIMEOUT = 20


def _base() -> str:
    url = os.environ.get("DECK_STUDIO_KB_URL", "").rstrip("/")
    if not url:
        raise RuntimeError("DECK_STUDIO_KB_URL is not set")
    return url


def _get(path: str, params: dict | None = None) -> bytes:
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    req = urllib.request.Request(_base() + path + q)
    tok = os.environ.get("DECK_STUDIO_KB_TOKEN", "")
    if tok:
        req.add_header("X-Hub-Token", tok)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (URL is the user's own setting)
        return r.read()


def _json(path: str, params: dict | None = None):
    return json.loads(_get(path, params).decode("utf-8"))


# ------------------------------------------------------------------ ranking (pure, tested offline)
def need_of(content: dict) -> dict:
    """How many slots of each role the content needs. content = {title, headers[], kpis[], labels[], bodies[]}."""
    return {"title": 1 if content.get("title") else 0, "header": len(content.get("headers") or []),
            "kpi": len(content.get("kpis") or []), "label": len(content.get("labels") or []),
            "body": len(content.get("bodies") or [])}


def fit_score(counts: dict, need: dict) -> float:
    """1.0 when every needed slot exists and few are left empty; 0 when a needed role is missing entirely.
    Empty slots cost less than missing ones: an empty kpi slot is dropped, a missing one loses a figure."""
    if not any(need.values()):
        return 0.0
    miss = sum(max(0, need[r] - counts.get(r, 0)) for r in ROLES)
    spare = sum(max(0, counts.get(r, 0) - need[r]) for r in ROLES)
    total = sum(need.values())
    return round(max(0.0, 1 - miss / total - 0.15 * spare / max(1, total + spare)), 3)


def rank(cands: list[dict], intent: str, need: dict) -> list[dict]:
    """cands: [{id, n, archetype, purpose, use_for, style, counts}] -> sorted, each with score and why."""
    words = {w for w in re.split(r"[\s,/;]+", intent.lower()) if len(w) > 1}
    out = []
    for c in cands:
        text = " ".join(str(c.get(k, "")) for k in ("archetype", "purpose", "use_for")).lower()
        hit = sum(1 for w in words if w in text) / max(1, len(words))
        fit = fit_score(c.get("counts") or {}, need)
        out.append(dict(c, score=round(0.6 * fit + 0.4 * hit, 3), fit=fit, match=round(hit, 3)))
    return sorted(out, key=lambda c: -c["score"])


# ------------------------------------------------------------------ local store (works with no NAS)
def local_root(store: Path) -> Path:
    return Path(os.environ.get("DECK_STUDIO_KB_DIR") or (Path(store) / "kb"))


def local_catalog(store: Path) -> list[dict]:
    """<kb>/<collection>/<item>/pNNN.json + pNNN.blank.jpg, as the hub's <stem>.tpl folders are laid out.
    Copy a hub .tpl folder here (or let sync() do it) and it is a template on this laptop."""
    root, out = local_root(store), []
    if not root.is_dir():
        return out
    for f in sorted(root.glob("*/*/p*.json")):
        try:
            s = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        if not (f.with_name(f.stem + ".blank.jpg")).is_file():
            continue
        item = f.parent.name
        out.append({"ref": f"local/{f.parent.parent.name}/{item}/{f.stem}", "src": "local", "name": item,
                    "collection": f.parent.parent.name, "n": int(f.stem[1:] or 1),
                    "archetype": s.get("archetype", ""), "purpose": s.get("purpose", ""), "use_for": s.get("use_for", ""),
                    "style": s.get("style") or s.get("set"), "counts": s.get("counts", {}), "slots": len(s.get("slots") or [])})
    return out


SAFE = re.compile(r"^[\w.\-\u4e00-\u9fff ()]+$")


def local_files(store: Path, ref: str) -> tuple[Path, dict]:
    """ref local/<collection>/<item>/pNNN -> (blank picture, spec). Refuses anything outside the KB folder."""
    parts = ref.split("/")
    if len(parts) != 4 or parts[0] != "local" or not all(SAFE.match(p) and p not in (".", "..") for p in parts[1:]):
        raise ValueError("bad template ref")
    root = local_root(store).resolve()
    base = (root / parts[1] / parts[2] / parts[3]).resolve()
    if root not in base.parents:
        raise ValueError("bad template ref")
    spec = json.loads(base.with_suffix(".json").read_text("utf-8"))
    return base.with_name(base.name + ".blank.jpg"), spec


def candidates(store: Path, content: dict, intent: str = "", limit: int = 24, style: str | None = None) -> list[dict]:
    """Local templates plus the hub's (when DECK_STUDIO_KB_URL is set), ranked for this content."""
    cands = [c for c in local_catalog(store) if not style or c.get("style") == style]
    if os.environ.get("DECK_STUDIO_KB_URL"):
        try:
            for c in find_templates(intent, content, limit=limit, style=style):
                cands.append(dict(c, ref=f"hub/{c['id']}/{c['n']}", src="hub"))
        except Exception:
            pass   # the NAS is off or slow: local templates still rank
    return rank(cands, intent, need_of(content))[:limit]


# ------------------------------------------------------------------ hub calls
_SPECS: dict = {}


def find_templates(intent: str, content: dict, limit: int = 5, style: str | None = None, max_pages: int = 400) -> list[dict]:
    """Rank templated pages on the hub for this content. Specs are read in parallel and kept in memory
    (a page's template never changes), so the second call is instant."""
    from concurrent.futures import ThreadPoolExecutor
    items = [i for i in _json("/api/library") if i.get("tpl")]
    pages = [(i, n) for i in items for n in range(1, int(i["tpl"]) + 1)][:max_pages]

    def spec(p):
        key = (p[0]["id"], p[1])
        if key not in _SPECS:
            try:
                _SPECS[key] = _json("/api/tplspec", {"id": key[0], "n": key[1]})
            except Exception:
                _SPECS[key] = None
        return p, _SPECS[key]
    cands = []
    with ThreadPoolExecutor(8) as ex:
        for (item, n), s in ex.map(spec, pages):
            if not s or (style and s.get("style") != style):
                continue
            cands.append({"id": item["id"], "n": n, "name": item.get("name"), "collection": item.get("collection"),
                          "archetype": s.get("archetype", ""), "purpose": s.get("purpose", "") or item.get("name", ""),
                          "use_for": s.get("use_for", ""), "style": s.get("style"), "counts": s.get("counts", {})})
    return rank(cands, intent, need_of(content))[:limit]


def template(item_id: str, n: int, out: Path) -> tuple[Path, dict]:
    out.mkdir(parents=True, exist_ok=True)
    pic = out / f"kb-{item_id}-p{n:03d}.blank.jpg"
    pic.write_bytes(_get("/api/tpl", {"id": item_id, "n": n, "k": "blank"}))
    return pic, _json("/api/tplspec", {"id": item_id, "n": n})


def find_assets(query: str, limit: int = 12) -> list[dict]:
    """Pictures extracted from KB files whose item title, name or collection matches the query."""
    hits = []
    for item in _json("/api/library", {"q": query}):
        if not item.get("assets"):
            continue
        for f in _json("/api/assets", {"id": item["id"]})[:limit]:
            hits.append({"item": item["id"], "file": f, "from": item.get("name"), "collection": item.get("collection")})
            if len(hits) >= limit:
                return hits
    return hits


# ------------------------------------------------------------------ fill: the editable slide
def assign(spec: dict, content: dict) -> dict:
    """Slot id -> text, by role in reading order. kpis only from content['kpis'] (bound cells); leftovers empty."""
    pools = {"title": [content.get("title")] if content.get("title") else [], "header": list(content.get("headers") or []),
             "kpi": list(content.get("kpis") or []), "label": list(content.get("labels") or []),
             "body": list(content.get("bodies") or [])}
    out = {}
    for s in spec["slots"]:
        pool = pools.get(s["role"], [])
        out[s["id"]] = pool.pop(0) if pool else ""
    return out


def fill(background: Path, spec: dict, texts: dict, dest: Path, width_in: float = 13.333, font: str = "Microsoft YaHei",
         keep_empty: bool = False, notes: bool = True) -> Path:
    """One editable PPTX slide: the blank art as a picture, every slot a native text box at its measured
    size and colour. Empty slots are dropped unless keep_empty. Notes hold the instructions and tone."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.util import Emu, Inches, Pt
    w, h = spec["size"]
    p = Presentation()
    p.slide_width = Inches(width_in)
    p.slide_height = Emu(int(Inches(width_in) * h / w))
    sl = p.slides.add_slide(p.slide_layouts[6])
    SW, SH = p.slide_width, p.slide_height
    sl.shapes.add_picture(str(background), 0, 0, SW, SH).name = "background (art)"
    for s in spec["slots"]:
        text = texts.get(s["id"], "")
        if not text and not keep_empty:
            continue
        a, b, c, d = s["box"]
        tb = sl.shapes.add_textbox(int(SW * a), int(SH * b), int(SW * (c - a)), int(SH * (d - b)))
        tb.name = f"{s['id']} {s['role']}"
        tf = tb.text_frame
        tf.word_wrap = s["role"] == "body"
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        r = tf.paragraphs[0].add_run()
        r.text = text
        r.font.size = Pt(max(6.0, float(s["size_pt"]) * 0.95))
        r.font.name = font
        r.font.bold = s["role"] in ("title", "header", "kpi")
        r.font.color.rgb = RGBColor.from_string(s["color"].lstrip("#"))
    if notes:
        lines = [f"Template {spec.get('id', '')} {spec.get('archetype', '')}".strip(), f"Tone: {spec.get('tone', '')}"]
        lines += [f"{s['id']} {s['role']}: {s['instruction']}" for s in spec["slots"]]
        sl.notes_slide.notes_text_frame.text = "\n".join(lines)
    dest.parent.mkdir(parents=True, exist_ok=True)
    p.save(dest)
    return dest


def cjk_len(s: str) -> float:
    return sum(1 if ord(c) > 0x2E80 else 0.5 for c in (s or "").strip())


def budget_report(spec: dict, texts: dict, slack: float = 0.2) -> list[dict]:
    """Slots whose text runs more than `slack` over the char budget: repair lines for the model."""
    out = []
    for s in spec["slots"]:
        n, cap = cjk_len(texts.get(s["id"], "")), max(1.0, s["chars"]) * (1 + slack)
        if n > cap:
            out.append({"slot": s["id"], "role": s["role"], "chars": n, "budget": s["chars"],
                        "repair": f"{s['id']} ({s['role']}) has {n:g} chars, budget {s['chars']:g}: shorten it."})
    return out
