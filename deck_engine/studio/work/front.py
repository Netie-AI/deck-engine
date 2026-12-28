"""The one-box front page: four looks from the form bank, bloom, or a screenshot made editable.

Local taste and remembered forms stay on this laptop. A screenshot is read only through Ascend.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from .. import bloom, formbank, from_image, provider, redraw

TASTE = "taste.json"


def taste_path() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio") / TASTE


def load_taste() -> dict:
    p = taste_path()
    try:
        t = json.loads(p.read_text("utf-8"))
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def save_taste(t: dict) -> None:
    p = taste_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(t, ensure_ascii=False), "utf-8")
    tmp.replace(p)


def bank() -> list[dict]:
    """Local forms first, then the 549 built-in house forms."""
    return formbank.load(formbank.home(), formbank.HOUSE)


def _flex(ask):
    def go(*a):
        try:
            return ask(*a)
        except TypeError:
            return ask(*a[:2]) if len(a) > 2 else ask(*a, "page")
    return go


def _text(ask):
    def go(prompt):
        try:
            r = ask(prompt)
        except TypeError:
            r = ask("Copy figures from the notes into JSON. JSON only.", prompt, "content")
        return json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else (r or "")
    return go


def sets_from(facts: list, notes: str = "") -> dict[str, list[dict]]:
    rows = []
    for f in facts or []:
        t = str(f.get("text") or "")
        if " | " in t:
            cells = [x.strip() for x in t.split("|")]
            rows.append({f"c{i}": c for i, c in enumerate(cells)})
    return {"t": rows} if len(rows) >= 2 else {}


def got_from(sets: dict, notes: str = "") -> dict[str, int]:
    pts = len(re.findall(r"(?m)^(?:[-•*]|\d+[.)])\s", notes or ""))
    figs = len(re.findall(r"\d+(?:\.\d+)?", notes or ""))
    return formbank.have(sets or {}, points=pts, figures=figs)


def fill_forms(got: dict, facts: str, ask, n: int = 4, seed: int = 0, lang: str = "Simplified Chinese",
               brief: str = "", write=None, find=None, taste: dict | None = None) -> dict:
    """Four distinct house/local forms filled from the facts. Empty picks when none fit."""
    forms = formbank.pick(bank(), got, n, seed, taste=(taste or load_taste()).get("forms"))
    if not forms:
        return {"picks": [], "how": "formbank", "asks": []}
    write, ask, out = write or formbank.write, _flex(ask), []
    for f in forms:
        try:
            slide, _ = write(f, facts, ask, brief=brief, lang=lang, find=find)
        except Exception:
            continue
        if not (slide.get("boxes") or slide.get("blocks") or slide.get("title")):
            continue
        spec = {"meta": {"title": (brief or f.get("zh") or "页")[:40], "lang": "zh" if lang.endswith("Chinese") else "en"},
                "style": dict(f.get("style") or {"pack": "huawei-red"}), "slides": [slide]}
        out.append({"id": f["id"], "parent": f.get("parent") or "", "zh": f.get("zh") or "", "kind": "form", "spec": spec, "slide": slide})
    return {"picks": out, "how": "formbank", "asks": []}


def from_notes(notes: str, sets: dict | None, ask, n: int = 4, seed: int = 0, lang: str = "zh",
               taste: dict | None = None) -> dict:
    """一句话多种页面: notes -> bloom content -> four page styles, missing facts as questions."""
    c, dropped = redraw.content(notes, _text(ask), sets)
    got = bloom.pick(c, n, seed, lang=lang, taste=(taste or load_taste()).get("bloom"))
    picks = []
    for name in got["pages"]:
        spec = bloom.deck(c, [name], seed)
        picks.append({"id": name, "zh": bloom.PAGES[name]["zh"], "kind": "bloom", "spec": spec, "slide": spec["slides"][0]})
    return {"picks": picks, "asks": got["asks"], "dropped": dropped, "how": "bloom", "content": c}


def from_shot(img: Path, ask, log=lambda t: None, convert=None) -> dict:
    """截图变可编辑. Left name-block pages go through redraw.sheet; everything else through from_image. Ascend only."""
    if provider.destination() != "ascend":
        raise ValueError("截图只发到昇腾（公司内容不外发）。请在连接里选昇腾")
    img = Path(img)

    def text_ask(prompt):
        try:
            return ask(prompt, img)
        except TypeError:
            return ask(prompt)

    try:
        spec, rep = redraw.sheet(text_ask)
        pick = {"id": "sheet", "zh": spec["meta"].get("title") or "页", "kind": "sheet", "spec": spec, "slide": spec["slides"][0]}
        return {"picks": [pick], "read": rep.get("read") or [], "how": "sheet", "asks": []}
    except Exception as e:
        log(f"不是左右分栏页：{type(e).__name__}: {str(e)[:80]}")
    convert = convert or from_image.convert
    tmp = Path(tempfile.mkdtemp(prefix="front-shot-")) / "page"
    report = convert(img, tmp, ask=ask, log=log)
    spec = json.loads((tmp.with_suffix(".json")).read_text("utf-8")) if tmp.with_suffix(".json").is_file() else report.get("spec") or {}
    read = report.get("read") or report.get("figures") or []
    pick = {"id": "image", "zh": (spec.get("meta") or {}).get("title") or "页", "kind": "image", "spec": spec, "slide": (spec.get("slides") or [{}])[0]}
    return {"picks": [pick], "read": read if isinstance(read, list) else [], "how": "image", "asks": []}


def keep(pick: dict, changed: float = 0.0) -> None:
    """A person kept (0) or moved (closer to 1) this look. Local bank and taste only."""
    t = load_taste()
    kind, fid = pick.get("kind") or "", pick.get("id") or ""
    if kind == "form":
        if changed == 0 and pick.get("spec"):
            try:
                formbank.remember(pick["spec"])
            except Exception:
                pass
        formbank.liked(t.setdefault("forms", {}), fid, changed)
    elif kind == "bloom" and fid in bloom.PAGES:
        bloom.learn(t.setdefault("bloom", {}), fid, changed)
    save_taste(t)


def touch(g: dict, page: int, changed: float) -> None:
    picks = (g.get("front") or {}).get("picks") or []
    i = int(page) - 1 - int(g.get("first") or 0)
    if 0 <= i < len(picks):
        keep(picks[i], changed)


def packed(r: dict, title: str, lang: str, seed: int) -> dict:
    """Shape pagewise.write returns, so desk._deck can draw the four thumbs."""
    picks = r.get("picks") or []
    slides = [p["slide"] for p in picks if p.get("slide")]
    if not slides:
        return {**r, "spec": None}
    pack = ((picks[0].get("spec") or {}).get("style") or {}).get("pack") or "huawei-red"
    spec = {"meta": {"title": title[:80] or "页", "lang": "zh" if lang in ("zh", "Simplified Chinese") else "en"},
            "style": {"pack": pack, "seed": seed}, "slides": slides}
    pages = [{"title": (p.get("zh") or s.get("title") or "")[:80], "subtitle": "", "message": "", "takeaway": "",
              "blocks": s.get("blocks") or [], "k": 0, "front": {k: p.get(k) for k in ("id", "kind", "zh", "parent")}}
             for p, s in zip(picks, slides)]
    slim = [{k: p.get(k) for k in ("id", "kind", "zh", "parent")} for p in picks]
    return {"spec": spec, "pages": pages, "plan": {"title": title[:80]}, "boxes": {}, "first": 0,
            "front": {"picks": slim, "how": r.get("how")},
            "report": {"ok": True, "pages": len(slides), "picks": slim, "asks": r.get("asks") or [],
                       "read": r.get("read") or [], "how": r.get("how"), "dropped": r.get("dropped") or []}}


def try_deck(d: Path, p: dict, facts: list, want: str, ask, b: dict, seed: int, log=lambda t: None) -> dict | None:
    """Four thumbs when a form, a one-line bloom, or a screenshot fits; None falls back to pagewise."""
    notes = "\n".join([want, *(str(f.get("text") or "") for f in facts or [])])
    imgs = _images(d, p)
    names = [f.get("name") or "" for f in p.get("files") or []]
    only_pic = bool(imgs) and all(Path(n).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ""} for n in names)
    short = sum(len(str(f.get("text") or "")) for f in facts or []) < 80
    if imgs and (only_pic or short or re.search(r"截图|screenshot", want, re.I)):
        log("截图变可编辑")
        return packed(from_shot(imgs[0], from_image.see_runner(), log), b.get("title") or want[:40], b.get("lang") or "zh", seed)
    sets = sets_from(facts, notes)
    got = got_from(sets, notes)
    if sets and formbank.pick(bank(), got, 1, seed):
        log("用版式库填四页")
        lang = "Simplified Chinese" if (b.get("lang") or "zh").startswith("zh") else "English"
        find = _finder(d) if b.get("find") is not False else None
        try:
            r = fill_forms(got, notes, ask, 4, seed, lang, want, find=find)
        except Exception as e:
            log(f"版式库没用上：{type(e).__name__}: {str(e)[:80]}")
            r = {"picks": []}
        if r["picks"]:
            return packed(r, b.get("title") or want[:40], b.get("lang") or "zh", seed)
    if len(re.sub(r"\s+", "", notes)) >= 12:
        log("一句话多种页面")
        try:
            r = from_notes(notes, sets, ask, 4, seed, "zh" if (b.get("lang") or "zh").startswith("zh") else "en")
        except Exception as e:
            log(f"多种页面没用上：{type(e).__name__}: {str(e)[:80]}")
            return None
        if r["picks"]:
            return packed(r, b.get("title") or want[:40], b.get("lang") or "zh", seed)
    return None


def _images(d: Path, p: dict) -> list[Path]:
    out = []
    for f in p.get("files") or []:
        ext = Path(f.get("name") or "").suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            continue
        q = next((x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == ext), None)
        if q:
            out.append(q)
    return out


def _finder(d: Path):
    def find(what, ratio):
        try:
            from .. import photos
            hits = photos.search(what or "abstract", 1)
            if not hits:
                return None
            dest = d / "pictures" / "found.jpg"
            dest.parent.mkdir(parents=True, exist_ok=True)
            photos.save(hits[0].get("full") or hits[0].get("thumb"), dest)
            return {"src": photos.data_uri(dest), "licence": hits[0].get("licence") or "CC0", "credit": hits[0].get("credit") or ""}
        except Exception:
            return None
    return find
