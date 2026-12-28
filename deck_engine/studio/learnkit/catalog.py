"""Design catalog sidecar: one JSON object per page. Labels rank; they never forbid a choice.

File: <store>/catalog/catalog.jsonl and optional <pack>/catalog.jsonl. Schema
deck-engine.design-card/1. Stored original wording stays; pattern_confirmed may
change the hint. Unusable cards stay in the pack and rank last. Pick: rank by
topic and role, then sample among the top candidates with a seed (same seed
repeats, a new seed varies). A deck does not repeat one layout_fp.
"""
from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path

from .. import kb_label

SCHEMA = "deck-engine.design-card/1"
ROLES = ("cover", "agenda", "section", "kpi", "chart", "table", "matrix", "flow",
         "architecture", "timeline", "comparison", "case", "closing", "other")
ROLE_OF = {
    "cover": "cover", "agenda": "agenda", "section": "section", "closing": "closing",
    "chart": "chart", "table": "table", "matrix": "matrix", "process": "flow", "flow": "flow",
    "arch": "architecture", "architecture": "architecture", "timeline": "timeline",
    "kpi-dashboard": "kpi", "kpi": "kpi", "big-number": "kpi",
    "delta": "comparison", "cards": "other", "text": "other", "hub": "other",
    "stairs": "other", "photo-split": "other", "statement": "other",
}
# pagewise.shows is a list of visuals.FAMILIES (main first). str(["trend"]) is not a role.
SHOW_ROLE = {
    "trend": "chart", "compare": "chart", "share": "chart", "change": "chart",
    "target": "chart", "figures": "kpi", "detail": "table", "table": "table",
    "structure": "architecture", "relation": "matrix", "process": "flow",
    "decision": "flow", "schedule": "timeline", "versus": "comparison",
    "points": "other", "roles": "other", "cause": "other",
    "line": "chart", "column": "chart", "area": "chart", "hbar": "chart",
    "stacked": "chart", "donut": "chart", "grouped": "chart", "radar": "chart",
    "kpis": "kpi",
}
SLOT_ROLES = ("title", "kpi", "label", "body", "table", "chart", "image", "logo", "chrome")
TOP = 8
LATIN = re.compile(r"[a-z0-9]{2,}")
HAN = re.compile(r"[\u4e00-\u9fff]+")
NEAR = {
    "cover": {"cover"}, "agenda": {"agenda", "section"}, "section": {"section", "agenda"},
    "kpi": {"kpi", "chart"}, "chart": {"chart", "kpi", "table"}, "table": {"table", "chart", "matrix"},
    "matrix": {"matrix", "table", "comparison"}, "flow": {"flow", "timeline"},
    "architecture": {"architecture"}, "timeline": {"timeline", "flow"},
    "comparison": {"comparison", "matrix"}, "case": {"case", "other"},
    "closing": {"closing"}, "other": {"other", "case"},
}
NEAR_SCORE = 0.45
TILT = 0.35


def store_root(store: Path | None = None) -> Path:
    if store is not None:
        return Path(store)
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def pack_dir(store: Path | None = None) -> Path:
    return store_root(store) / "catalog"


def path(store: Path | None = None) -> Path:
    return pack_dir(store) / "catalog.jsonl"


def _words(text: str) -> set[str]:
    """Latin tokens and Han character bigrams, so 城市规划 matches 城市交通规划."""
    s = text or ""
    out = set(LATIN.findall(s.lower()))
    for run in HAN.findall(s):
        if len(run) == 1:
            continue
        if len(run) == 2:
            out.add(run)
        else:
            out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def is_usable(card: dict | None) -> bool:
    """Only a real boolean True counts. Missing usable stays allowed; 'false' and 0 do not."""
    if card is None:
        return False
    if "usable" not in card:
        return True
    return card.get("usable") is True


def role_ok(card: dict, role: str) -> bool:
    if not role:
        return True
    cr = card.get("role") or ""
    if cr == role:
        return True
    return cr in NEAR.get(role, ())


def role_of(word: str) -> str:
    a = kb_label.canon(word) or (word or "").strip().lower().replace("_", "-")
    return SHOW_ROLE.get(a) or ROLE_OF.get(a, a if a in ROLES else "other")


def role_of_page(page: dict | None) -> str:
    """Role from a real page: shows is a list (main family first), never str(list)."""
    page = page or {}
    shows = page.get("shows")
    if isinstance(shows, (list, tuple)):
        first = next((str(s).strip() for s in shows if str(s).strip()), "")
    else:
        first = str(shows or "").strip()
    if first.startswith("[") and first.endswith("]"):
        first = ""
    if first:
        r = role_of(first)
        if r != "other" or first.lower() in SHOW_ROLE:
            return r
    blocks = page.get("blocks") or []
    if blocks and isinstance(blocks[0], dict):
        form = str(blocks[0].get("type") or blocks[0].get("chart") or "")
        try:
            from ... import visuals
            form = visuals.form(blocks[0]) or form
        except Exception:
            pass
        return role_of(form)
    return "other"


def _read(f: Path) -> list[dict]:
    if not f.is_file():
        return []
    out = []
    for line in f.read_text("utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("ref"):
            out.append(row)
    return out


def load(store: Path | None = None) -> list[dict]:
    out = _read(path(store))
    seen = {c["ref"] for c in out}
    try:
        from .pack import catalog_files
        extras = catalog_files(store)
    except Exception:
        extras = []
    for f in extras:
        if f.resolve() == path(store).resolve():
            continue
        for row in _read(f):
            if row["ref"] not in seen:
                out.append(row)
                seen.add(row["ref"])
    return out


def _write(store: Path | None, cards: list[dict]) -> None:
    d = pack_dir(store)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "catalog.jsonl.tmp"
    tmp.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cards), "utf-8")
    tmp.replace(path(store))


def save(store: Path | None, card: dict) -> dict:
    """Insert or replace by ref. Original wording on existing slots is kept unless pattern_confirmed."""
    card = normalize(card)
    cards = _read(path(store))
    by = {c["ref"]: i for i, c in enumerate(cards)}
    if card["ref"] in by:
        cards[by[card["ref"]]] = merge_kept(cards[by[card["ref"]]], card)
    else:
        cards.append(card)
    _write(store, cards)
    return card


def merge_kept(old: dict, new: dict) -> dict:
    """New labels/hints may change; original slot wording does not, unless confirmed."""
    by_id = {s.get("id"): s for s in old.get("slots") or [] if s.get("id")}
    slots = []
    for s in new.get("slots") or []:
        prev = by_id.get(s.get("id")) or {}
        slots.append(keep_original(prev, s))
    out = {**old, **new, "slots": slots}
    return normalize(out)


def keep_original(prev: dict, incoming: dict | None = None) -> dict:
    """Stored original stays. pattern_confirmed may change the hint, not erase the original."""
    incoming = incoming or {}
    out = {**prev, **incoming}
    confirmed = bool(incoming.get("pattern_confirmed") or prev.get("pattern_confirmed"))
    original = prev.get("original") or ""
    if not original:
        original = incoming.get("original") or ""
    out["original"] = original
    out["pattern_confirmed"] = confirmed
    out["hint"] = incoming.get("hint", prev.get("hint") or "")
    return out


def normalize(card: dict) -> dict:
    slots = []
    for i, s in enumerate(card.get("slots") or []):
        if not isinstance(s, dict):
            continue
        role = str(s.get("role") or "body")
        if role not in SLOT_ROLES:
            role = "body"
        slots.append({
            "id": str(s.get("id") or f"s{i}"),
            "role": role,
            "original": str(s.get("original") or ""),
            "hint": str(s.get("hint") or ""),
            "pattern_confirmed": bool(s.get("pattern_confirmed")),
        })
    q = card.get("quality") if isinstance(card.get("quality"), dict) else {}
    issues = [str(x) for x in (q.get("issues") or [])][:12]
    score = q.get("score")
    try:
        score = max(0, min(100, int(score)))
    except (TypeError, ValueError):
        score = 50
    usable = is_usable(card) and "not_a_slide" not in issues and "broken_image" not in issues
    role = card.get("role") if card.get("role") in ROLES else role_of(str(card.get("label") or card.get("role") or ""))
    return {
        "schema": SCHEMA,
        "ref": str(card.get("ref") or ""),
        "label": str(card.get("label") or role or "other")[:80],
        "role": role,
        "topic": str(card.get("topic") or "")[:200],
        "project_type": str(card.get("project_type") or "")[:80],
        "context": str(card.get("context") or "")[:400],
        "density": card.get("density") if card.get("density") in ("low", "medium", "high") else "medium",
        "slots": slots,
        "quality": {"score": score, "issues": issues},
        "usable": usable,
        "thumb": str(card.get("thumb") or ""),
        "source": str(card.get("source") or ""),
        "layout_fp": str(card.get("layout_fp") or card.get("ref") or ""),
    }


def from_page(page: dict, *, ref: str, source: str = "", topic: str = "", project_type: str = "") -> dict:
    """A catalog card from a KB page spec (slots with boxes) or a learn.py slide (elements)."""
    tpl = page
    if page.get("elements") and not page.get("slots"):
        tpl = _tpl_from_learn(page)
    lab = kb_label.label(tpl) if tpl.get("slots") else {"archetype": page.get("archetype") or "text", "confidence": "low", "why": "no slots"}
    slots = []
    for i, s in enumerate(tpl.get("slots") or []):
        text = str(s.get("text") or s.get("original") or "")
        slots.append({
            "id": str(s.get("id") or f"s{i}"),
            "role": s.get("role") if s.get("role") in SLOT_ROLES else "body",
            "original": text,
            "hint": str(s.get("hint") or s.get("instruction") or ""),
            "pattern_confirmed": bool(s.get("pattern_confirmed")),
        })
    issues = []
    if not tpl.get("slots") and not page.get("elements"):
        issues.append("not_a_slide")
    q = page.get("score") if isinstance(page.get("score"), dict) else {}
    score = q.get("total", page.get("quality") or 70)
    return normalize({
        "ref": ref,
        "label": lab.get("archetype") or "other",
        "role": role_of(lab.get("archetype") or ""),
        "topic": topic or str(page.get("purpose") or page.get("title") or ""),
        "project_type": project_type,
        "context": str(lab.get("why") or page.get("use_for") or ""),
        "density": "high" if len(slots) >= 8 else ("low" if len(slots) <= 3 else "medium"),
        "slots": slots,
        "quality": {"score": score, "issues": issues},
        "usable": "not_a_slide" not in issues,
        "source": source,
        "layout_fp": page.get("layout_fp") or ref,
    })


def _tpl_from_learn(slide: dict) -> dict:
    """learn.read_pptx elements (px boxes) -> kb_label slots (fraction x0,y0,x1,y1)."""
    slots = []
    for i, e in enumerate(slide.get("elements") or []):
        box = e.get("box")
        if not box or len(box) != 4:
            continue
        x, y, w, h = (float(v) for v in box)
        kind = str(e.get("kind") or e.get("type") or "text")
        role = "title" if i == 0 and kind == "text" else ("table" if kind == "table" else ("chart" if kind == "chart" else ("image" if kind in ("picture", "image") else "body")))
        slots.append({
            "id": f"s{i}", "role": role,
            "box": [x / 1920, y / 1080, (x + w) / 1920, (y + h) / 1080],
            "text": str(e.get("text") or ""), "size_pt": e.get("size") or 0,
        })
    return {"slots": slots, "n": slide.get("n") or 1, "counts": {}, "art": [], "labels": {}}


def score(card: dict, topic: str = "", role: str = "", weight: float = 0.0) -> float:
    """Topic and role only. Feedback is not mixed in: it would lock the gate onto a few refs."""
    s = float((card.get("quality") or {}).get("score") or 50) / 100
    if role:
        s += 3.0 if card.get("role") == role else (0.8 if role_ok(card, role) else 0.0)
    hay = _words(" ".join(str(card.get(k) or "") for k in ("topic", "context", "label", "project_type", "source")))
    s += sum(1.0 for w in _words(topic) if w in hay)
    return s


def _fitting(cards: list[dict], topic: str, role: str, used: set, weights: dict | None) -> list[dict]:
    taken = set(used or ())
    pool = [c for c in cards
            if is_usable(c)
            and c.get("ref") not in taken
            and (c.get("layout_fp") or c.get("ref")) not in taken]
    if role:
        exact = [c for c in pool if (c.get("role") or "") == role]
        pool = exact or [c for c in pool if role_ok(c, role)]
    if not pool:
        return []
    scored = [(score(c, topic, role), c) for c in pool]
    best = max(s for s, _ in scored)
    near = [c for s, c in scored if s >= best - NEAR_SCORE]
    return near or [c for _, c in scored]


def pick(cards: list[dict], *, topic: str = "", role: str = "", seed: int = 0,
         used: set | None = None, k: int = TOP, weights: dict | None = None) -> dict | None:
    """Fit-gated: usable, same role when any exist, score near the best.

    Seeded sample among every equal fit. Local change-rate is a small tilt, never a lock,
    and never pulls a wrong-role card through the gate.
    """
    near = _fitting(cards, topic, role, set(used or ()), weights)
    if not near:
        return None
    rng = random.Random(int(seed) & 0xFFFFFFFF)
    wmap = weights or {}
    ww = [1.0 + TILT * max(-1.0, min(1.0, float(wmap.get(c.get("ref") or "", 0.0)))) for c in near]
    return rng.choices(near, weights=ww, k=1)[0]


def pick_n(cards: list[dict], *, topic: str = "", role: str = "", seed: int = 0,
           used: set | None = None, n: int = 3, weights: dict | None = None) -> list[dict]:
    """Up to n from the original fit gate. Never re-score leftovers; never usable=false."""
    taken = set(used or ())
    pool = [c for c in _fitting(cards, topic, role, taken, weights) if is_usable(c)]
    out = []
    for i in range(max(1, int(n))):
        left = [c for c in pool
                if c.get("ref") not in taken
                and (c.get("layout_fp") or c.get("ref")) not in taken]
        if not left:
            break
        rng = random.Random((int(seed) + i * 17) & 0xFFFFFFFF)
        wmap = weights or {}
        ww = [1.0 + TILT * max(-1.0, min(1.0, float(wmap.get(c.get("ref") or "", 0.0)))) for c in left]
        got = rng.choices(left, weights=ww, k=1)[0]
        out.append(got)
        taken.add(got["ref"])
        taken.add(got.get("layout_fp") or got["ref"])
    return out


def pick_pages(cards: list[dict], wants: list[dict], seed: int = 0) -> list[dict | None]:
    """One card per page. A layout is not reused in the same deck. Labels never drop a candidate."""
    used: set[str] = set()
    out = []
    for i, w in enumerate(wants):
        got = pick(cards, topic=w.get("topic") or "", role=w.get("role") or "",
                   seed=int(seed) + i * 17, used=used)
        if got:
            used.add(got["ref"])
            if got.get("layout_fp"):
                used.add(got["layout_fp"])
        out.append(got)
    return out
