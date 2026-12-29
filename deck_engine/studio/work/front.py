"""The one-box front page: four looks from the form bank, bloom, or a screenshot made editable.

Local taste and remembered forms stay on this laptop. A screenshot is read only through Ascend.
"""
from __future__ import annotations

import csv
import json
import os
import re
import tempfile
from pathlib import Path

from .. import bloom, formbank, from_image, provider, redraw, taste as eye
from .brief import LOOKS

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


def _need(system: str, prompt: str) -> str:
    """The key kb_fill.ask must find: authored pages have layout, placed pages have text, notes have claim."""
    s, p = str(system or ""), str(prompt or "")
    if "Boxes:" in p or ('"text"' in s and '"tables"' in s):
        return "text"
    if '"claim"' in p[:900] or p.lstrip().startswith("Read the notes"):
        return "claim"
    return "layout"


def _flex(ask):
    """Desk askers take (system, prompt, need). Do not invent a 'page' key the model never returns."""
    def go(*a):
        try:
            return ask(*a)
        except TypeError:
            if len(a) > 2:
                return ask(*a[:2])
            return ask(*a, _need(a[0] if a else "", a[1] if len(a) > 1 else ""))
    return go


def _text(ask):
    def go(prompt):
        try:
            r = ask(prompt)
        except TypeError:
            try:
                r = ask("Copy figures from the notes into JSON. JSON only.", prompt, "claim")
            except RuntimeError:
                r = ask("Copy figures from the notes into JSON. JSON only.", prompt, None)
        if isinstance(r, dict) and not str(r.get("claim") or "").strip():
            r = {**r, "claim": redraw.claim_of(prompt)}
        return json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else (r or "")
    return go


def _cell(v):
    if v is None:
        return ""
    t = str(v).strip()
    if not t:
        return ""
    n = t.replace(",", "")
    try:
        x = float(n)
        return int(x) if x == int(x) else x
    except ValueError:
        return t


def _pipe_rows(text: str) -> list[dict]:
    rows = []
    for line in (text or "").splitlines():
        if " | " not in line and "\t" not in line:
            continue
        cells = [x.strip() for x in (line.split("|") if " | " in line else line.split("\t"))]
        if len(cells) >= 2:
            rows.append({f"c{i}": _cell(c) for i, c in enumerate(cells)})
    if len(rows) < 2:
        return []
    n = len(rows[0])
    keep = [r for r in rows if len(r) == n]
    return keep if len(keep) >= 2 else []


def _table_file(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    try:
        if ext in {".csv", ".tsv"}:
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f, delimiter="\t" if ext == ".tsv" else ","))
            return [{k: _cell(v) for k, v in r.items() if k is not None} for r in rows if any(str(x or "").strip() for x in r.values())]
        if ext in {".xlsx", ".xlsm"}:
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            ws = next(s for s in wb if s.sheet_state == "visible")
            raw = list(ws.iter_rows(values_only=True))
            wb.close()
            if len(raw) < 2:
                return []
            keys = [str(c or f"c{i}") for i, c in enumerate(raw[0])]
            return [dict(zip(keys, (_cell(v) for v in r))) for r in raw[1:] if any(x is not None and str(x).strip() for x in r)]
    except Exception:
        return []
    return []


def _series_rows(text: str) -> list[dict]:
    """Labeled figures in notes (6月 117.7, June 116.5) become one trend table."""
    pat = re.compile(
        r"(?:((?:19|20)\d{2}\s*年)?\s*)?(\d{1,2}\s*月|[Qq]\s*[1-4]|第\s*[1-4]\s*季|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\s*[：:=\s]\s*"
        r"([+-]?\d[\d,]*(?:\.\d+)?)",
        re.I,
    )
    pairs, seen = [], set()
    for m in pat.finditer(text or ""):
        label = ((m.group(1) or "") + (m.group(2) or "")).strip()
        if not label or label in seen:
            continue
        seen.add(label)
        pairs.append({"period": label, "value": _cell(m.group(3))})
    return pairs if len(pairs) >= 4 else []


def _rows_of(obj) -> list[dict]:
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
        return [r for r in obj["rows"] if isinstance(r, dict)]
    return []


def sets_from(facts: list, notes: str = "", d: Path | None = None, p: dict | None = None) -> dict[str, list[dict]]:
    """Tables for the form bank: pipes, CSV/xlsx on the project, structured fact rows, labeled series."""
    out: dict[str, list[dict]] = {}
    blobs = [notes or ""]
    for i, f in enumerate(facts or []):
        if not isinstance(f, dict):
            blobs.append(str(f))
            continue
        blobs.append(str(f.get("text") or ""))
        for key in ("rows", "table", "cells", "data"):
            rows = _rows_of(f.get(key))
            if len(rows) >= 2:
                out[str(f.get("id") or key) + str(i)] = rows
                break
    n = 0
    for blob in blobs:
        rows = _pipe_rows(blob)
        if len(rows) >= 2:
            out[f"t{n}"] = rows
            n += 1
        series = _series_rows(blob)
        if series:
            out[f"s{n}"] = series
            n += 1
    if d is not None and p:
        folder = Path(d) / "files"
        for f in p.get("files") or []:
            fid, name = str(f.get("id") or ""), str(f.get("name") or "")
            if not fid:
                continue
            ext = Path(name).suffix.lower()
            path = next((q for q in folder.glob(f"{fid}.*") if q.suffix.lower() == ext or q.suffix.lower() in {".csv", ".tsv", ".xlsx", ".xlsm"}), None)
            rows = _table_file(path) if path is not None else []
            if len(rows) < 2:
                txt = folder / f"{fid}.txt"
                rows = _pipe_rows(txt.read_text("utf-8")) if txt.is_file() else []
            if len(rows) >= 2:
                out[Path(name).stem or fid] = rows
    return {k: v for k, v in out.items() if len(v) >= 2}


def got_from(sets: dict, notes: str = "") -> dict[str, int]:
    pts = len(re.findall(r"(?m)^(?:[-•*]|\d+[.)])\s", notes or ""))
    figs = len(re.findall(r"\d+(?:\.\d+)?", notes or ""))
    return formbank.have(sets or {}, points=pts, figures=figs)


def fill_forms(got: dict, facts: str, ask, n: int = 4, seed: int = 0, lang: str = "Simplified Chinese",
               brief: str = "", write=None, find=None, taste: dict | None = None, prefer: tuple = ()) -> dict:
    """Four distinct house/local forms filled from the facts. Empty picks when none fit."""
    forms = formbank.pick(bank(), got, n, seed, taste=(taste or load_taste()).get("forms"), prefer=prefer)
    if not forms:
        return {"picks": [], "how": "formbank", "asks": []}
    write, ask, out = write or formbank.write, _flex(ask), []
    for f in forms:
        try:
            slide, _ = write(f, facts, ask, brief=brief, lang=lang, find=find, got=got, seed=seed)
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
    lead = next((p for p in picks if p.get("kind") == "form"), picks[0])          # a form needs its own pack, a free page brings its own colours
    pack = ((lead.get("spec") or {}).get("style") or {}).get("pack") or "huawei-red"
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


def best_of(picks: list[dict], n: int, log=lambda t: None) -> list[dict]:
    """More pages are drawn than shown: each in the largest type that fits, the broken and the dull ones go (studio/taste.py)."""
    log(f"画了 {len(picks)} 页，挑最好的 {n} 页")
    good = eye.choose([p for p in picks if p.get("spec")], n)
    if not good:
        log("没有一页通过审美检查，先给原样的几页")
        return picks[:n]
    return [{**p, "slide": p["spec"]["slides"][0]} for p in good]


WRITTEN = {".md", ".txt", ".doc", ".docx", ".pdf", ".ppt", ".pptx", ".html", ".htm", ".eml", ".rtf"}      # papers with sentences; tables and pictures have their own way


def story(p: dict, b: dict) -> bool:
    """Does the request need a deck? Written papers do, and so does a number of pages. A table, or one line, is one message."""
    own = [f for f in p.get("files") or [] if f.get("role") != "sample" and f.get("name") != "你写的话.txt"]
    from . import brief as B
    return (B.page_count(b.get("pages")) or 0) > 1 or any(Path(f.get("name") or "").suffix.lower() in WRITTEN for f in own)


def try_deck(d: Path, p: dict, facts: list, want: str, ask, b: dict, seed: int, log=lambda t: None) -> dict | None:
    """Four thumbs when a form, a one-line bloom, or a screenshot fits; None falls back to pagewise."""
    said = str(b.get("said") or "")
    many = bool(b.get("looks") or LOOKS.search(want or "") or LOOKS.search(said) or LOOKS.search(str(b.get("request") or "")))
    body = said if many and said else want
    notes = "\n".join(x for x in (body, *(str(f.get("text") or "") for f in facts or [])) if x)
    imgs = _images(d, p)
    names = [f.get("name") or "" for f in p.get("files") or []]
    only_pic = bool(imgs) and all(Path(n).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ""} for n in names)
    short = sum(len(str(f.get("text") or "")) for f in facts or []) < 80
    if imgs and (only_pic or short or re.search(r"截图|screenshot", want, re.I)):
        log("截图变可编辑")
        return packed(from_shot(imgs[0], from_image.see_runner(), log), b.get("title") or want[:40], b.get("lang") or "zh", seed)
    if not many and story(p, b):       # a report, minutes or a plan was put in: that is a deck of pages, not one page four ways
        return None
    sets = sets_from(facts, notes, d, p)
    got = got_from(sets, notes)
    if not many and sets and formbank.pick(bank(), got, 1, seed):
        log("用版式库填四页")
        lang = "Simplified Chinese" if (b.get("lang") or "zh").startswith("zh") else "English"
        find = _finder(d) if b.get("find") is not False else None
        try:
            r = fill_forms(got, notes, ask, 4, seed, lang, want, find=find, prefer=_own_samples(d, p))
        except Exception as e:
            log(f"版式库没用上：{type(e).__name__}: {str(e)[:80]}")
            r = {"picks": []}
        if r["picks"]:
            try:                        # a short text looks better on a page made for few words than on a form made for many
                more = from_notes(notes, sets, ask, 6, seed, "zh" if (b.get("lang") or "zh").startswith("zh") else "en")
                r = {**r, "picks": [*r["picks"], *more["picks"]], "asks": more["asks"], "dropped": more["dropped"]}
            except Exception as e:
                log(f"没有加上多种页面：{type(e).__name__}: {str(e)[:80]}")
            r["picks"] = best_of(r["picks"], 4, log)
            return packed(r, b.get("title") or want[:40], b.get("lang") or "zh", seed)
    if many:
        log("一句话多种页面")
        try:
            r = from_notes(notes, sets, ask, 8, seed, "zh" if (b.get("lang") or "zh").startswith("zh") else "en")
        except Exception as e:
            log(f"多种页面没用上：{type(e).__name__}: {str(e)[:80]}")
            return None
        if r["picks"]:
            r["picks"] = best_of(r["picks"], 4, log)
            return packed(r, b.get("title") or want[:40], b.get("lang") or "zh", seed)
    return None


def _own_samples(d: Path, p: dict) -> tuple[str, ...]:
    """How the parents of the forms learned from this project's own decks begin (formbank.learn names them by their bytes)."""
    import hashlib
    return tuple(hashlib.sha1(q.read_bytes()).hexdigest()[:8] for f in p.get("files") or [] if Path(f.get("name") or "").suffix.lower() == ".pptx"
                 for q in (d / "files").glob(f"{f.get('id')}.pptx"))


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
