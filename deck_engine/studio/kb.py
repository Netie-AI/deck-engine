"""Huawei-KB as a toolbox for the studio: find a template, reuse a picture, fill slots into an editable PPTX.

The KB is the 资料汇集 hub on the NAS (DropConvert dc_hub.py). Every slides or images upload there gets
page pictures and, per page, an empty template: a blank background (all words lifted off) and a slot
spec (role, box 0-1, char budget, size pt, colour, instruction, tone). This module is the studio's
client for it, over HTTP only (law 1 style): DECK_STUDIO_KB_URL (e.g. https://netie.<tailnet>:8766)
and DECK_STUDIO_KB_TOKEN (the hub token, sent as X-Hub-Token; never stored, logged or returned).

Tools a model or the rules floor can call, in the order the studio tries them:
  search(q, kind)          one search over hub templates and pictures, local templates and the built-in icons
  find_templates(intent)   rank KB templates by layout type, purpose and how many slots of each role
  template(id, n)          blank background JPEG + slot spec of one page
  find_assets(query)       pictures DropConvert pulled out of KB files: reuse before searching the web
  fill(...)                background picture + native text boxes = an editable slide (PPTX)

Rule: reuse > adapt > generate. A KB template whose slots fit the content is filled as is; one that
nearly fits is adapted (slots moved, dropped or merged); only then does the engine compose from packs.
A KB picture that matches is reused; only then photos.py searches CC0/Pexels. Nothing here invents a
figure: kpi slots take bound cells or stay empty and are dropped.
Purchased and colleague templates stay on the NAS and in the user's store, never in this repo (law 2).

Sync (python -m deck_engine.studio.kb sync): pulls every template the token may read into <store>/kb/hub/,
only what changed since the last run. A personal token from the hub's access.json only opens its own
collections; on the tailnet the hub knows the person without a token.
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
            "body": len(content.get("bodies") or []), "chart": len(content.get("charts") or [])}


def fit_score(counts: dict, need: dict) -> float:
    """1.0 when every needed slot exists and few are left empty; 0 when a needed role is missing entirely.
    Empty slots cost less than missing ones: an empty kpi slot is dropped, a missing one loses a figure."""
    if not any(need.get(r, 0) for r in ROLES):
        return 0.0
    miss = sum(max(0, need.get(r, 0) - counts.get(r, 0)) for r in ROLES)
    spare = sum(max(0, counts.get(r, 0) - need.get(r, 0)) for r in ROLES)
    total = sum(need.get(r, 0) for r in ROLES)
    return round(max(0.0, 1 - miss / total - 0.15 * spare / max(1, total + spare)), 3)


def room_score(c: dict, need: dict) -> float:
    """1.0 when the template has free ground for the chart the content brings (or no chart is needed)."""
    if not need.get("chart"):
        return 1.0
    free = [r for r in c.get("free") or [] if (r["box"][2] - r["box"][0]) >= 0.22 and (r["box"][3] - r["box"][1]) >= 0.2]
    return 1.0 if free else 0.35


def rank(cands: list[dict], intent: str, need: dict) -> list[dict]:
    """cands: [{id, n, archetype, purpose, use_for, labels, style, counts, quality, free}] -> sorted, each with
    score and its parts. Slot fit 45%, words 25%, measured page quality 20%, room for the chart 10%."""
    words = {w for w in re.split(r"[\s,/;]+", intent.lower()) if len(w) > 1}
    out = []
    for c in cands:
        lab = c.get("labels") or {}
        text = " ".join(str(c.get(k, "")) for k in ("archetype", "purpose", "use_for", "name")).lower()
        text += " " + " ".join(str(lab.get(k, "")) for k in ("kind", "accent", "mood")).lower()
        hit = sum(1 for w in words if w in text) / max(1, len(words))
        fit = fit_score(c.get("counts") or {}, need)
        q = float(c.get("quality") or 70) / 100
        room = room_score(c, need)
        sc = 0.45 * fit + 0.25 * hit + 0.2 * q + 0.1 * room
        out.append(dict(c, score=round(sc, 3), fit=fit, match=round(hit, 3), quality=round(q * 100), room=room))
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
                    "style": s.get("style") or s.get("set"), "counts": s.get("counts", {}), "slots": len(s.get("slots") or []),
                    "labels": {k: v for k, v in (s.get("labels") or {}).items() if k != "palette"},
                    "quality": (s.get("score") or {}).get("total"), "free": s.get("free") or [],
                    "origin": s.get("origin") or {}})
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


DENSE_PACKS = ("hw-report", "huawei-red", "huawei-review", "huawei-dense", "consult", "cn-dashboard", "research")


def prefer_style(pack: str | None) -> str:
    """The template set that matches a deck's own look: packed work-report pages or photo-led pitch pages."""
    return "dense" if (pack or "hw-report") in DENSE_PACKS else "light"


def candidates(store: Path, content: dict, intent: str = "", limit: int = 24, style: str | None = None,
               prefer: str | None = None) -> list[dict]:
    """Local templates plus the hub's (when DECK_STUDIO_KB_URL is set), ranked for this content.
    prefer: the deck's own set (dense|light) gets a 0.08 lift, so a pitch photo page does not top a work report."""
    cands = [c for c in local_catalog(store) if not style or c.get("style") == style]
    if os.environ.get("DECK_STUDIO_KB_URL"):
        try:
            for c in find_templates(intent, content, limit=limit, style=style):
                cands.append(dict(c, ref=f"hub/{c['id']}/{c['n']}", src="hub"))
        except Exception:
            pass   # the NAS is off or slow: local templates still rank
    out = rank(cands, intent, need_of(content))
    if prefer:
        out = sorted((dict(c, score=round(c["score"] + (0.08 if c.get("style") == prefer else 0), 3)) for c in out),
                     key=lambda c: -c["score"])
    return out[:limit]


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
                          "use_for": s.get("use_for", ""), "style": s.get("style"), "counts": s.get("counts", {}),
                          "labels": {k: v for k, v in (s.get("labels") or {}).items() if k != "palette"},
                          "quality": (s.get("score") or {}).get("total"), "free": s.get("free") or [],
                          "origin": s.get("origin") or {"owner": item.get("owner"), "item": item["id"]}})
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


# ------------------------------------------------------------------ one search, and sync to this laptop
def search(store: Path, q: str = "", kind: str | None = None, style: str | None = None, limit: int = 30) -> list[dict]:
    """Templates and pictures from the hub (when reachable), local templates, and the built-in line icons,
    in one ranked list. Each row says where it lives (src hub|local|icon) and how to fetch it."""
    from .. import icons
    words = [w for w in re.split(r"[\s,;/]+", (q or "").lower()) if w]
    out: list[dict] = []
    if os.environ.get("DECK_STUDIO_KB_URL") and kind != "icon":
        try:
            params = {k: v for k, v in {"q": q, "kind": kind, "style": style, "limit": limit}.items() if v}
            for r in _json("/api/search", params):
                ref = f"hub/{r['id']}/{r['n']}" if r["kind"] == "template" else f"hub-pic/{r['id']}/{r['f']}"
                out.append(dict(r, ref=ref, src="hub"))
        except Exception:
            pass
    if kind in (None, "", "template"):
        for c in local_catalog(store):
            if style and c.get("style") != style:
                continue
            text = " ".join(str(c.get(k, "")) for k in ("archetype", "purpose", "use_for", "name")).lower()
            text += " " + " ".join(str(v) for v in (c.get("labels") or {}).values()).lower()
            hit = sum(1 for w in words if w in text) / len(words) if words else 0.0
            if words and not hit:
                continue
            out.append(dict(c, kind="template", match=round(hit, 3),
                            rank=round(hit + (c.get("quality") or 60) / 400, 3)))
    if kind in (None, "", "icon"):
        for n in icons.NAMES:
            hit = sum(1 for w in words if w in n.lower()) / len(words) if words else 0.0
            if words and not hit:
                continue
            out.append({"kind": "icon", "ref": f"icon/{n}", "src": "icon", "name": n, "match": round(hit, 3),
                        "rank": round(hit + 0.1, 3)})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: -float(r.get("rank") or r.get("match") or 0)):
        if r["ref"] not in seen:
            seen.add(r["ref"])
            uniq.append(r)
    return uniq[:limit]


def sync(store: Path, full: bool = False, log=print) -> dict:
    """Pull the templates this token may read from the hub into <kb>/hub/<item>/pNNN.{json,blank.jpg,...}.
    Only pages changed since the last sync (full=True: everything). Returns counts."""
    root = local_root(store) / "hub"
    root.mkdir(parents=True, exist_ok=True)
    state_f = root / ".sync.json"
    state = json.loads(state_f.read_text("utf-8")) if state_f.exists() and not full else {}
    man = _json("/api/sync", {"since": state.get("since", 0)})
    got = 0
    for r in man.get("templates", []):
        if not SAFE.match(str(r["id"])):
            continue
        d = root / str(r["id"])
        d.mkdir(exist_ok=True)
        stem = f"p{int(r['n']):03d}"
        spec = _json("/api/tplspec", {"id": r["id"], "n": r["n"]})
        spec["origin"] = r.get("origin") or spec.get("origin")
        spec["synced_from"] = _base()
        for k in ("blank", "slots", "guide"):
            (d / f"{stem}.{k}.jpg").write_bytes(_get("/api/tpl", {"id": r["id"], "n": r["n"], "k": k}))
        (d / f"{stem}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
        got += 1
        if got % 25 == 0:
            log(f"  {got} pages")
    state_f.write_text(json.dumps({"since": man.get("now", 0), "from": _base()}), "utf-8")
    return {"pages": got, "total_local": len(local_catalog(store)), "folder": str(root)}


if __name__ == "__main__":
    import sys
    store = Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
    cmd = sys.argv[1:2] or ["help"]
    if cmd == ["sync"]:
        print(json.dumps(sync(store, full="--full" in sys.argv), ensure_ascii=False))
    elif cmd == ["search"]:
        for r in search(store, " ".join(a for a in sys.argv[2:] if not a.startswith("--")))[:20]:
            print(f"{r['src']:6} {r['kind']:9} {r.get('quality') or '':>4} {r['ref']}  {r.get('archetype') or r.get('name') or ''}")
    elif cmd == ["whoami"]:
        print(json.dumps(_json("/api/whoami"), ensure_ascii=False))
    else:
        print("python -m deck_engine.studio.kb sync [--full] | search WORDS | whoami\n"
              "env: DECK_STUDIO_KB_URL (https://kb.netie.ai or the tailnet hub), DECK_STUDIO_KB_TOKEN (personal token)")
