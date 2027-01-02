"""The one-box front page: four looks from the form bank, bloom, or a screenshot made editable.

Local taste and remembered forms stay on this laptop. A screenshot is read only through Ascend.
"""
from __future__ import annotations

import csv
import hashlib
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


def _said_figures(o) -> list[str]:
    """Figures that stand in the words and values. Keys, ids and fact tags are not figures."""
    skip = {"id", "k", "facts", "src", "uri", "key", "col", "ref", "front", "own", "type", "layout", "kind", "role"}
    out: list[str] = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k in skip:
                continue
            out.extend(_said_figures(v))
    elif isinstance(o, list):
        for v in o:
            out.extend(_said_figures(v))
    elif isinstance(o, bool) or o is None:
        return out
    elif isinstance(o, (int, float)):
        out.append(str(int(o)) if float(o).is_integer() else str(o))
    elif isinstance(o, str) and not o.startswith("data:"):
        out.extend(re.findall(r"\d+(?:\.\d+)?", o.replace(",", "")))
    return out


def got_from_pages(pages: list[dict], notes: str = "") -> dict[str, int]:
    """What the written pages can carry. Prose and a short request still count as points."""
    from ...visuals import family
    got = got_from(sets_from([{"text": notes}], notes), notes)
    sentences = [x.strip() for x in re.split(r"[。；;\n]", notes or "") if len(x.strip()) >= 8]
    got["points"] = max(got.get("points", 0), min(8, len(sentences)))
    if len(sentences) >= 3:
        got["detail"] = max(got.get("detail", 0), min(8, len(sentences)))
    figs = _said_figures(notes or "")
    for p in pages or []:
        pts = 0
        for b in p.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            fam = family(b)
            n = formbank.size_of(b) or (1 if b.get("type") == "text" else 0)
            if fam:
                got[fam] = max(got.get(fam, 0), max(n, 2))
            if b.get("type") in ("cards", "bullets", "text", "events"):
                pts += max(1, n or 1)
        if pts:
            got["points"] = max(got.get("points", 0), pts)
        figs.extend(_said_figures({k: p.get(k) for k in ("title", "subtitle", "message", "blocks", "boxes") if k in p}))
    if figs:
        got["figures"] = max(got.get("figures", 0), len(figs))
    if not any(got.get(k) for k in ("points", "figures", "detail", "compare", "trend")):
        got["points"] = 3
    return got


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


def _slice_look(c: dict, i: int) -> dict:
    """Each look of 几种页面 leads with a different figure set from the same notes."""
    out = dict(c)
    for key in ("points", "pairs", "drivers"):
        items = list(c.get(key) or [])
        if len(items) > 1:
            out[key] = items[i % len(items):] + items[:i % len(items)]
    series = list(c.get("series") or [])
    if len(series) > 4:
        k = i % max(1, len(series) - 3)
        out["series"] = series[k:k + 4] if len(series[k:k + 4]) >= 4 else series
    if out.get("points"):
        lead = out["points"][0]
        bit = " ".join(str(lead.get(k) or "") for k in ("title", "value", "text")).strip()
        if bit:
            zh = bool(re.search(r"[\u3400-\u9fff]", bit))
            if zh:
                out["claim"] = bit if len(bit) <= 26 else (bit[:26].rsplit("，", 1)[0] if "，" in bit[:26] else bit)
            else:
                words = bit.split()
                out["claim"] = bit if len(words) <= 8 else " ".join(words[:8])
    return out


def from_notes(notes: str, sets: dict | None, ask, n: int = 4, seed: int = 0, lang: str = "zh",
               taste: dict | None = None) -> dict:
    """一句话多种页面: notes -> bloom content -> four page styles, missing facts as questions."""
    c, dropped = redraw.content(notes, _text(ask), sets)
    got = bloom.pick(c, n, seed, lang=lang, taste=(taste or load_taste()).get("bloom"))
    picks = []
    for i, name in enumerate(got["pages"]):
        spec = bloom.deck(_slice_look(c, i), [name], seed)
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
    if not many and story(p, b):       # a report, minutes or a plan is a deck of pages; dress_written fills those pages from the form bank
        log("书面资料按页写成，再用版式库填")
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


WANT_PIC = re.compile(r"照片|配图|图片|photo|picture|image", re.I)
TOPIC_STOP = {"the", "and", "for", "with", "from", "this", "that", "一份", "工作", "汇报", "胶片", "客户", "提案", "封面", "方案",
              "照片", "配图", "图片", "虚构", "示例", "要有"}
_ZH_SKIP = re.compile(r"一份|工作|汇报|胶片|客户|提案|封面|方案|照片|配图|图片|虚构|示例|要有|给我|帮我|请做")


def wants_pictures(text: str) -> bool:
    return bool(WANT_PIC.search(text or ""))


def _zh_keywords(blob: str) -> list[str]:
    """Short Chinese topic words. A whole unspaced clause is not a search word."""
    keys = []
    for piece in re.split(r"[，,。；;：:\s]+", blob or ""):
        run = "".join(re.findall(r"[\u3400-\u9fff]+", piece))
        if not run:
            continue
        run = re.sub(r"^(给|请|帮我|给我|做一份|写一份|做|写)", "", run)
        for stop in sorted(TOPIC_STOP, key=len, reverse=True):
            if re.fullmatch(r"[\u3400-\u9fff]+", stop):
                run = run.replace(stop, "")
        run = _ZH_SKIP.sub("", run)
        run = re.sub(r"^(的|了|和|与|要|有)+|(的|了|和|与|要|有)+$", "", run)
        if len(run) < 2:
            continue
        # Split leftover glue so a search word is a subject, not a sliding cut of the clause.
        for part in re.split(r"[\s的了和与要有做给请把将为在页会]+", run):
            if len(part) < 2:
                continue
            if len(part) <= 4:
                keys.append(part)
            else:
                keys.append(part[:4])
                if part[-2:] != part[:2]:
                    keys.append(part[-2:])
    clean = [w for w in dict.fromkeys(keys) if not re.search(r"[做要把给请和]", w)]
    return clean[:6]


def topic_query(request: str, title: str = "") -> str:
    """Search words from the request and the deck title. Empty when nothing names a subject."""
    blob = f"{request or ''} {title or ''}"
    zh = _zh_keywords(blob)
    en = [w for w in re.findall(r"[A-Za-z]{3,}", blob) if w.lower() not in TOPIC_STOP]
    words = [w for w in [*zh, *en] if w.lower() not in TOPIC_STOP and w not in TOPIC_STOP]
    return " ".join(dict.fromkeys(words[:4]))[:40]


def photo_queries(request: str, title: str = "") -> list[str]:
    """Primary short query, then shorter fallbacks, including an English gloss when the subject has one."""
    blob = f"{request or ''} {title or ''}"
    primary = topic_query(request, title)
    out = [primary] if primary else []
    bits = primary.split()
    if len(bits) >= 2:
        out.append(" ".join(bits[:2]))
    out.extend(bits)
    # Last fallback: any remaining 2-character Chinese subject, or the English nouns.
    if not out:
        zh = _zh_keywords(blob)
        if zh:
            out.append(zh[0])
        en = [w for w in re.findall(r"[A-Za-z]{3,}", blob) if w.lower() not in TOPIC_STOP]
        if en:
            out.append(en[0])
    seen, clean = set(), []
    for q in out:
        q = " ".join(str(q).split())
        if q and q not in seen:
            seen.add(q)
            clean.append(q)
    return clean


def topic_hit(query: str, hit: dict) -> bool:
    """A hit stays when its title shares a query word. No subject is special-cased."""
    title = f"{hit.get('title') or ''} {hit.get('credit') or ''}".lower()
    q = (query or "").lower()
    bits = [w for w in re.findall(r"[\w\u3400-\u9fff]{2,}", q) if w not in TOPIC_STOP]
    if not bits or not title.strip():
        return False
    return any(w.lower() in title for w in bits)


def _photo_uri(path: Path) -> str:
    blob = path.read_bytes()
    mime = "image/png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    import base64
    return f"data:{mime};base64," + base64.b64encode(blob).decode()


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", str(text or "")))


def _image_lang_conflicts(meta_text: str, deck_lang: str) -> bool:
    """Block KB/stock images whose metadata/path language conflicts with an English deck."""
    if str(deck_lang or "").lower().startswith("en") and _has_cjk(meta_text):
        return True
    return False


def _strip_wrong_lang_images(spec: dict) -> dict:
    """Remove non-user KB/stock images whose metadata/path or Chinese KB asset conflicts with the deck language."""
    deck_lang = str((spec.get("meta") or {}).get("lang") or "").lower()
    if not deck_lang:
        titles = " ".join(str(s.get("title") or "") for s in spec.get("slides") or [] if isinstance(s, dict))
        deck_lang = "zh" if _has_cjk(titles) else "en"
    if not deck_lang.startswith("en"):
        return spec
    slides = []
    for s in spec.get("slides") or []:
        if not isinstance(s, dict):
            slides.append(s)
            continue
        sl = dict(s)
        # Check slide-level image
        img = sl.get("image")
        if isinstance(img, dict) and img.get("licence") != "own":
            meta = " ".join(str(img.get(k) or "") for k in ("alt", "title", "credit", "src"))
            if _image_lang_conflicts(meta, deck_lang):
                sl.pop("image", None)
        # Check canvas boxes
        if sl.get("boxes"):
            new_boxes = []
            for b in sl.get("boxes") or []:
                if isinstance(b, dict) and isinstance(b.get("image"), dict):
                    bimg = b["image"]
                    is_own = bimg.get("licence") == "own" or str(b.get("id") or "").startswith("own-")
                    if not is_own:
                        meta = " ".join(str(bimg.get(k) or "") for k in ("alt", "title", "credit", "src")) + " " + str(b.get("mark") or "")
                        if _image_lang_conflicts(meta, deck_lang):
                            continue
                new_boxes.append(b)
            sl["boxes"] = new_boxes
        # Check blocks
        if sl.get("blocks"):
            new_blocks = []
            for b in sl.get("blocks") or []:
                if isinstance(b, dict) and b.get("type") == "image" and b.get("licence") != "own":
                    meta = " ".join(str(b.get(k) or "") for k in ("caption", "alt", "title", "credit", "src"))
                    if _image_lang_conflicts(meta, deck_lang):
                        continue
                new_blocks.append(b)
            sl["blocks"] = new_blocks
        slides.append(sl)
    return {**spec, "slides": slides}


def find_topic_photo(d: Path, query: str, lang: str = "") -> dict | None:
    """One on-topic free photo, or None. Off-topic hits are dropped. A short fallback query is tried next."""
    queries = photo_queries(query) if query and (" " in query or len(query) > 8 or re.search(r"[\u3400-\u9fff]{5,}", query or "")) else ([query] if query else [])
    if query and query not in queries:
        queries = [query, *queries]
    hit = None
    used = query
    for q in queries:
        try:
            from .. import photos
            hits = photos.search(q, 6) or []
        except Exception:
            hits = []
        ranked = [h for h in hits if (topic_hit(q, h) or topic_hit(query, h)) and not _image_lang_conflicts(f"{h.get('title') or ''} {h.get('credit') or ''}", lang)]
        hit = ranked[0] if ranked else None
        if hit:
            used = q
            break
    if not hit:
        return None
    query = used
    dest = d / "pictures" / "topic.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from .. import photos
        photos.save(hit.get("full") or hit.get("thumb"), dest)
    except Exception:
        return None
    if not dest.is_file():
        return None
    return {"src": _photo_uri(dest), "licence": hit.get("licence") or "CC0", "credit": (hit.get("credit") or "")[:80],
            "title": hit.get("title") or query, "alt": hit.get("title") or query}


def _fit_cover_title(boxes: list[dict], title: str) -> None:
    """Shrink and wrap the cover title so a topic photo can sit on the right. The words stay whole."""
    said = re.sub(r"\s+", "", title or "")
    for b in boxes:
        if float(b.get("x") or 0) >= 0.56:
            continue
        if b.get("role") not in ("title", "text", "kicker") and not b.get("text"):
            # A left title panel is a shape, not text. Shrink it so it cannot cover the picture.
            if b.get("shape") and 0.2 < float(b.get("w") or 0) < 0.9:
                right = float(b.get("x") or 0) + float(b.get("w") or 0)
                if right > 0.56:
                    b["w"] = max(0.28, 0.56 - float(b.get("x") or 0))
            continue
        right = float(b.get("x") or 0) + float(b.get("w") or 0)
        if right > 0.54:
            b["w"] = max(0.28, 0.54 - float(b.get("x") or 0))
        if b.get("role") != "title":
            continue
        b["wrap"] = True
        words = str(b.get("text") or title or "")
        b["text"] = words
        size = float(b.get("size") or 56)
        room = float(b.get("w") or 0.5) * 1920
        # Keep the title readable: shrink until the whole phrase wraps in the left column.
        while size > 28 and said and (len(said) * size * 0.92) > room * 2.4:
            size -= 2
        b["size"] = size
        lines = max(1, int((len(said) * size * 0.92) / max(room, 1) + 0.99))
        need = min(0.42, max(float(b.get("h") or 0.12), lines * size * 1.25 / 1080))
        b["h"] = need


def place_photos(spec: dict, request: str, d: Path, has_own: bool = False) -> dict:
    """Put an on-topic photo on the cover and one content page when the request asks for pictures.
    User uploads always take priority, and KB/stock images whose language differs from the deck are blocked."""
    spec = _strip_wrong_lang_images(spec)
    deck_lang = str((spec.get("meta") or {}).get("lang") or "")
    if has_own:
        return {**spec, "meta": {**(spec.get("meta") or {}), "cover_photo": False}}
    if not wants_pictures(request) and not wants_pictures(str((spec.get("meta") or {}).get("title") or "")):
        title = str((spec.get("meta") or {}).get("title") or "")
        if topic_query(request, title) and (spec.get("meta") or {}).get("cover_photo"):
            spec = {**spec, "meta": {**(spec.get("meta") or {}), "cover_photo": False}}
        return spec
    query = topic_query(request, str((spec.get("meta") or {}).get("title") or ""))
    photo = find_topic_photo(d, query or request, lang=deck_lang)
    meta = {**(spec.get("meta") or {}), "cover_photo": False}
    slides = [dict(s) for s in spec.get("slides") or []]
    if photo and slides:
        cover = dict(slides[0])
        if cover.get("layout") != "canvas":
            cover["image"] = {**(cover.get("image") or {}), **photo, "hero": True}
        if cover.get("layout") == "canvas":
            cover.pop("image", None)
            boxes = [dict(b) for b in cover.get("boxes") or []]
            pic = next((b for b in boxes if b.get("role") in ("picture", "photo") or b.get("image")), None)
            if pic:
                kept = {k: v for k, v in (pic.get("image") or {}).items() if k not in ("art", "src", "uri")}
                pic["image"] = {**kept, "fit": "cover", **photo}
                if float(pic.get("w") or 1) > 0.5:
                    pic.update(x=0.58, y=0.16, w=0.36, h=0.68)
                _fit_cover_title(boxes, str(cover.get("title") or ""))
            else:
                _fit_cover_title(boxes, str(cover.get("title") or ""))
                boxes.append({"id": "topic-photo", "role": "picture", "x": 0.58, "y": 0.16, "w": 0.36, "h": 0.68,
                              "image": {"fit": "cover", **photo}})
            cover["boxes"] = boxes
        slides[0] = cover
        for s in slides[1:]:
            if s.get("layout") in ("cover", "agenda", "section", "closing"):
                continue
            blocks = list(s.get("blocks") or [])
            if any(b.get("type") == "image" for b in blocks):
                break
            trial = {**s, "blocks": [*blocks, {"type": "image", "src": photo["src"], "licence": photo["licence"],
                                               "caption": photo.get("title") or query, "kind": "photo"}]}
            fitted = fit_fill(trial, spec.get("style") or {})
            if _page_overflows(fitted, spec.get("style") or {}):
                break
            s.clear()
            s.update(fitted)
            break
        spec = {**spec, "meta": meta, "slides": slides, "photo_query": query, "photo_found": True}
    else:
        spec = {**spec, "meta": meta, "slides": slides, "photo_query": query, "photo_found": False}
    return spec


def _pic_uri(raw: bytes) -> str:
    import base64
    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def _free_box(boxes: list[dict]) -> dict:
    """A picture box that does not sit on an existing box. Falls back to the lower right."""
    taken = []
    for b in boxes:
        taken.append((float(b.get("x") or 0), float(b.get("y") or 0),
                      float(b.get("x") or 0) + float(b.get("w") or 0),
                      float(b.get("y") or 0) + float(b.get("h") or 0)))

    def hits(x, y, w, h):
        return any(x < right and x + w > left and y < bot and y + h > top for left, top, right, bot in taken)

    for x, y, w, h in ((0.62, 0.22, 0.32, 0.42), (0.62, 0.58, 0.32, 0.32),
                       (0.06, 0.58, 0.32, 0.32), (0.34, 0.58, 0.32, 0.32)):
        if not hits(x, y, w, h):
            return {"x": x, "y": y, "w": w, "h": h}
    return {"x": 0.62, "y": 0.58, "w": 0.30, "h": 0.28}


def place_own_pictures(spec: dict, pictures: list[tuple[str, bytes, str]]) -> dict:
    """Put uploaded pictures first (cover included), then match remaining uploads to content slides."""
    if not pictures:
        return spec
    slides = [dict(s) for s in spec.get("slides") or []]
    blob = json.dumps(spec, ensure_ascii=False)
    used_pages: set[int] = set()
    style = spec.get("style") or {}
    cover_done = False
    for name, raw, about in pictures:
        uri = _pic_uri(raw)
        if uri in blob:
            continue
        # User upload takes priority on the cover first
        if not cover_done and slides and slides[0].get("layout") in ("cover", "canvas", "hero_image"):
            cover = dict(slides[0])
            photo_obj = {"src": uri, "licence": "own", "alt": (about or name)[:80], "title": (about or name)[:80]}
            if cover.get("layout") == "canvas" or cover.get("boxes"):
                cover.pop("image", None)
                boxes = [dict(b) for b in cover.get("boxes") or []]
                pic = next((b for b in boxes if b.get("role") in ("picture", "photo") or b.get("image")), None)
                if pic:
                    pic["id"] = f"own-{Path(name).stem}"
                    pic["image"] = {"fit": "cover", **photo_obj}
                    if float(pic.get("w") or 1) > 0.5:
                        pic.update(x=0.58, y=0.16, w=0.36, h=0.68)
                    _fit_cover_title(boxes, str(cover.get("title") or ""))
                else:
                    _fit_cover_title(boxes, str(cover.get("title") or ""))
                    boxes.append({"id": f"own-{Path(name).stem}", "role": "picture", "x": 0.58, "y": 0.16, "w": 0.36, "h": 0.68,
                                  "image": {"fit": "cover", **photo_obj}})
                cover["boxes"] = boxes
            else:
                cover["image"] = {**photo_obj, "hero": True}
            slides[0] = cover
            used_pages.add(0)
            cover_done = True
            blob = json.dumps({"slides": slides}, ensure_ascii=False)
            continue
        blob_about = f"{about or ''} {Path(name).stem}"
        keys = [w for w in re.findall(r"[A-Za-z]{3,}", blob_about) if w.lower() not in TOPIC_STOP]
        zh = "".join(re.findall(r"[\u3400-\u9fff]+", blob_about))
        keys += [zh[i:i + 2] for i in range(len(zh) - 1)]
        keys = [k for k in dict.fromkeys(keys) if k not in TOPIC_STOP]
        ranked = []
        for i, s in enumerate(slides):
            if s.get("layout") in ("cover", "agenda", "section", "closing"):
                continue
            text = json.dumps(s, ensure_ascii=False)
            n = sum(1 for k in keys if k.lower() in text.lower())
            ranked.append((n, 0 if i in used_pages else 1, i, s))
        ranked.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
        placed = False
        for score, free, idx, best in ranked:
            if score < 1:
                break
            if best.get("layout") == "canvas" or best.get("boxes"):
                boxes = [dict(b) for b in best.get("boxes") or []]
                spot = _free_box(boxes)
                boxes.append({"id": f"own-{Path(name).stem}", "role": "picture", **spot,
                              "image": {"src": uri, "fit": "cover", "alt": about or name}})
                trial = {**best, "boxes": boxes}
            else:
                blocks = list(best.get("blocks") or [])
                blocks.append({"type": "image", "src": uri, "licence": "own", "caption": (about or name)[:40], "kind": "photo"})
                trial = {**best, "blocks": blocks}
            fitted = fit_fill(trial, style)
            if _page_overflows(fitted, style):
                fitted = shrink_slide(fitted)
            if _page_overflows(fitted, style):
                continue
            used_pages.add(idx)
            slides[idx] = fitted
            blob = json.dumps({"slides": slides}, ensure_ascii=False)
            placed = True
            break
        if not placed:
            continue
    return {**spec, "slides": slides}


def strip_marks(o):
    if isinstance(o, dict):
        return {k: strip_marks(v) for k, v in o.items()}
    if isinstance(o, list):
        return [strip_marks(v) for v in o]
    if isinstance(o, str):
        if o.startswith("data:") or ";base64," in o[:48]:
            return o
        return o.replace("==", "").replace("**", "")
    return o


def _usable_slide(slide: dict) -> bool:
    return bool(slide) and bool(slide.get("title") or slide.get("boxes") or slide.get("blocks"))


def _slide_blob(slide: dict) -> str:
    return json.dumps(slide, ensure_ascii=False)


def _content_blob(slide: dict) -> str:
    return json.dumps({k: slide.get(k) for k in ("blocks", "boxes", "items", "message", "subtitle") if k in slide}, ensure_ascii=False)


def title_matches(title: str, slide: dict) -> bool:
    """The filled page must still be about the page title. Figures and content words both count."""
    title = str(title or "").strip()
    if not title:
        return True
    blob = _content_blob(slide) + " " + str(slide.get("title") or "")
    figs = re.findall(r"\d+(?:\.\d+)?", title)
    if figs and not any(f in blob for f in figs):
        return False
    grams = [title[i:i + 2] for i in range(len(title) - 1) if re.match(r"[\u3400-\u9fff]{2}", title[i:i + 2])]
    words = re.findall(r"[A-Za-z]{3,}", title)
    keys = grams or words
    if not keys:
        return True
    hit = sum(1 for k in keys if k.lower() in blob.lower())
    return hit >= max(1, (len(keys) + 1) // 2)


def same_matter(original: dict, filled: dict) -> bool:
    """A fill that talks about another subject is refused, even when the title was copied over."""
    old = _content_blob(original)
    new = _content_blob(filled)
    keys = [w for w in re.findall(r"[\u3400-\u9fff]{2}|[A-Za-z]{3,}|\d+(?:\.\d+)?", old) if w not in TOPIC_STOP]
    keys = list(dict.fromkeys(keys))[:24]
    if not keys:
        return True
    hit = sum(1 for k in keys if k.lower() in new.lower())
    return hit >= max(1, (len(keys) + 2) // 3)


def page_notes(page: dict, notes: str) -> str:
    """Notes for one page: its own words, plus paper lines that share those words."""
    own = " ".join([str(page.get("title") or ""), str(page.get("message") or ""), _content_blob(page)])
    keys = [w for w in re.findall(r"[\u3400-\u9fff]{2}|\d+(?:\.\d+)?", own)]
    extra = []
    for ln in (notes or "").splitlines():
        if sum(1 for k in keys if k in ln) >= 2:
            extra.append(ln)
    return (own + "\n" + "\n".join(extra[:16])).strip()


_OVERFLOW_CACHE: dict[str, bool] = {}


def _page_overflows(slide: dict, style: dict | None = None) -> bool:
    """True when the rendered page overflows, clips or leaves the sheet."""
    from deck_engine import engine
    page = dict(slide)
    page.setdefault("layout", "auto")
    key = hashlib.sha256(json.dumps({"s": page, "st": style or {}}, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    if key in _OVERFLOW_CACHE:
        return _OVERFLOW_CACHE[key]
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "zh"},
            "style": dict(style or {"pack": "hw-report"}),
            "slides": [{"layout": "cover", "title": "t"}, page]}
    try:
        rep = engine.preview(spec, shots=[])["report"]
        bad = bool(_overflow_pages(rep) - {0})
        if not bad:
            bad = any(x.get("severity") == "fail" and x.get("rule") == "out_of_bounds"
                      for s in (rep.get("slides") or [])[1:] for x in s.get("issues") or [])
    except Exception:
        # A preview that did not run is not a measured overflow. The caller still governs the deck.
        bad = False
    _OVERFLOW_CACHE[key] = bad
    return bad


def fit_fill(slide: dict, style: dict | None = None) -> dict:
    """Shorten or drop extra rows and items until the rendered page fits. Pictures stay."""
    s = dict(slide)
    for _ in range(4):
        if not _page_overflows(s, style):
            return s
        s = shrink_slide(s)
    return s


_FIG = re.compile(r"\d+(?:\.\d+)?")
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*年")


def figures_hold(slide: dict, notes: str) -> bool:
    """Every figure on a filled page must stand in the notes. A year is not a metric."""
    blob = (notes or "").replace(",", "")
    allowed = set(_FIG.findall(blob))
    years = set(_YEAR.findall(notes or ""))
    metric_years = {y for y in years if re.search(rf"(?<!\d){re.escape(y)}(?!\s*年)(?!\d)", notes or "")}

    def ok(v, year_ok: bool = False) -> bool:
        if isinstance(v, list):
            return all(ok(x, year_ok) for x in v)
        if isinstance(v, bool) or v is None:
            return True
        if isinstance(v, (int, float)):
            s = str(int(v)) if float(v).is_integer() else str(v)
        elif isinstance(v, str):
            m = _FIG.search(v.replace(",", ""))
            if not m:
                return True
            s = m.group(0)
        else:
            return True
        if s not in allowed and s not in blob:
            return False
        if s in years and s not in metric_years and not year_ok:
            return False
        return True

    def blocks_of(o):
        if isinstance(o, dict):
            if o.get("type") in ("table", "chart", "kpis", "cards"):
                yield o
            for v in o.values():
                yield from blocks_of(v)
        elif isinstance(o, list):
            for v in o:
                yield from blocks_of(v)

    for b in blocks_of(slide):
        if b.get("type") == "table":
            cols = b.get("columns") or []
            num_fmt = {"num", "pct", "delta", "bar", "heat", "spark", "sparkline"}
            year_cols = set()
            text_cols = set()
            for i, c in enumerate(cols):
                label = str((c.get("label") if isinstance(c, dict) else c) or "")
                fmt = (c.get("format") if isinstance(c, dict) else "") or ""
                key = c.get("key") if isinstance(c, dict) else i
                year_ok = bool(re.search(r"年|year", label, re.I))
                if year_ok:
                    year_cols.update({i, key})
                if i == 0 and fmt not in num_fmt:
                    text_cols.update({i, key})
            for row in b.get("rows") or []:
                if isinstance(row, dict):
                    for k, v in row.items():
                        if k in ("src", "uri") or k in text_cols:
                            continue
                        if not ok(v, year_ok=k in year_cols):
                            return False
                elif isinstance(row, list):
                    for i, v in enumerate(row):
                        if i in text_cols:
                            continue
                        if not ok(v, year_ok=i in year_cols):
                            return False
        if b.get("type") == "chart":
            if not ok(b.get("values") or []):
                return False
            for ser in b.get("series") or []:
                if isinstance(ser, dict) and not ok(ser.get("values") or []):
                    return False
        if b.get("type") in ("kpis", "cards"):
            stack = list(b.get("items") or []) + list(b.get("rows") or [])
            while stack:
                it = stack.pop()
                if isinstance(it, dict):
                    if it.get("value") not in (None, "") and not ok(it.get("value")):
                        return False
                    stack.extend(it.get("items") or [])
                elif isinstance(it, list):
                    stack.extend(it)
    return True


def page_fits(slide: dict, original: dict | None = None, style: dict | None = None, render: bool = False) -> bool:
    """A rewritten page must keep real content. A thin, empty or overflowing fill is refused."""
    if not _usable_slide(slide) or not (slide.get("boxes") or slide.get("blocks")):
        return False
    blob = _slide_blob(slide)
    cjk = len(re.findall(r"[\u3400-\u9fff]", blob))
    if original:
        old = len(re.findall(r"[\u3400-\u9fff]", _slide_blob(original)))
        if old >= 40 and cjk < max(24, int(old * 0.35)):
            return False
    elif cjk < 12 and not re.search(r"\d", blob):
        return False
    if render and _page_overflows(slide, style):
        return False
    for b in slide.get("blocks") or []:
        if b.get("type") != "cards":
            continue
        items = [x for x in b.get("items") or [] if isinstance(x, dict)]
        if not items:
            continue
        filled = [x for x in items if str(x.get("title") or x.get("text") or x.get("value") or x.get("label") or "").strip()]
        if len(filled) < max(1, (len(items) + 1) // 2):
            return False
    return True


def _form_taste() -> dict:
    """Keep/edit/delete counts tilt the draw. A kept form rises; a replaced one falls. No form locks the bank."""
    taste = dict(load_taste().get("forms") or {})
    try:
        from ..learnkit.feedback import weights
        store = Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
        for ref, w in weights(store).items():
            kept, moved = taste.get(ref, (0, 0))
            if w >= 0:
                taste[ref] = (kept + 1 + w, moved)
            else:
                taste[ref] = (kept, moved + 1 - w)
    except Exception:
        pass
    return taste


def _layout_of(form: dict | None) -> str:
    return str(((form or {}).get("slide") or {}).get("layout") or "auto")


def dress_written(pages: list[dict], notes: str, ask, seed: int, lang: str, find=None, log=lambda t: None, style: dict | None = None) -> tuple[list[dict], dict]:
    """Put written-plan pages on formbank layouts. A rejected form is not used: try the next, else keep the original."""
    from ..deck_like import together
    got = got_from_pages(pages, notes)
    taste = _form_taste()
    forms = formbank.pick(bank(), got, max(8, len(pages) * 3), seed, taste=taste)
    if not forms:
        # Prose can still fill a cards or points form when the first pass saw only figures.
        loose = {**got, "points": max(got.get("points", 0), 4), "figures": max(got.get("figures", 0), 2)}
        forms = formbank.pick(bank(), loose, max(8, len(pages) * 3), seed, taste=taste)
        got = loose
    if not forms:
        log("版式库没有合适的页，保持按页写成的样子")
        return pages, {"how": "pagewise", "forms": [], "fills": [], "fallbacks": []}
    lays = {_layout_of(f) for f in forms}
    extra = [f for f in bank() if formbank.fits(f, got) and _layout_of(f) not in lays]
    extra.sort(key=lambda f: hashlib.sha256(f"{seed}:{f['id']}".encode()).hexdigest())
    forms = [*forms, *extra[:6]]
    write_ask = _flex(ask)
    no_calls = [False]
    dense = (style or {}).get("density") == "dense"
    tongue = "Simplified Chinese" if lang == "zh" else "English"

    def reject_why(p, slide):
        if slide:
            from ...schema import validate
            if validate({"kind": "deck", "meta": {"title": "t"}, "slides": [slide]}):
                return "schema"
            for b in slide.get("blocks") or []:
                sparks = {c.get("key") for c in b.get("columns") or [] if c.get("format") in ("spark", "sparkline")}
                for r in b.get("rows") or []:
                    if isinstance(r, dict) and any(k in r and not isinstance(r.get(k), list) for k in sparks):
                        return "schema"
        if not (slide and _usable_slide(slide) and (slide.get("boxes") or slide.get("blocks"))):
            return "empty"
        if not title_matches(str(p.get("title") or ""), slide):
            return "title"
        if not same_matter(p, slide):
            return "matter"
        paper = " ".join([str(p.get("title") or ""), str(p.get("message") or ""), notes or ""])
        if not figures_hold(slide, paper):
            return "figures"
        if not page_fits(slide, p):
            return "thin"
        return ""

    def accept(p, slide, f):
        why = reject_why(p, slide)
        if why:
            return None, why
        fitted = fit_fill(slide, style)
        if dense and not page_fits(fitted, p, style, render=True) and slide.get("blocks") and not _held_form(slide):
            # The filled template is valid; give its blocks another layout before spending another model call.
            layouts = ("columns", "grid", "stack", "split", "auto")
            bases = [slide] + ([fitted] if fitted != slide else [])
            found = next((trial for base in bases for layout in layouts if layout != slide.get("layout")
                          for trial in [{**base, "layout": layout}] if page_fits(trial, p, style, render=True)), None)
            if found is not None:
                fitted = found
        if not page_fits(fitted, p, style, render=True):
            return None, "overflow"
        own = {"kicker": p.get("chapter") or "", **{k: v for k, v in fitted.items() if k not in ("title", "subtitle", "message", "blocks", "source")}}
        q = {**p, "title": p.get("title") or fitted.get("title"), "subtitle": fitted.get("subtitle") or p.get("subtitle") or "",
             "message": p.get("message") or fitted.get("message") or "", "blocks": fitted.get("blocks") or p.get("blocks") or [],
             "own": own, "front": {"id": f["id"], "kind": "form"}}
        if not q["blocks"]:
            q["blocks"] = p.get("blocks") or [{"type": "text", "text": q["title"] or "按资料推进"}]
        return q, ""

    def try_form(p, f, i, rounds=1):
        try:
            slide, _bad = formbank.write(f, page_notes(p, notes), write_ask, brief=str(p.get("title") or ""), lang=tongue, find=find, got=got, seed=seed + i, rounds=rounds)
        except Exception as e:
            if type(e).__name__ == "BudgetExceeded":
                no_calls[0] = True
            log(f"版式库这一页没有填上：{f['id']} {type(e).__name__}")
            return None, "write"
        if slide and p.get("title") and not title_matches(str(p.get("title") or ""), slide):
            slide = {**slide, "title": p.get("title")}
        q, why = accept(p, slide, f)
        return q, why

    def page_forms(p):
        got_p = got_from_pages([p], page_notes(p, notes))
        picked = formbank.pick(bank(), got_p, max(8, 6), seed, taste=taste)
        if not picked:
            loose = {**got_p, "points": max(got_p.get("points", 0), 4), "figures": max(got_p.get("figures", 0), 2)}
            picked = formbank.pick(bank(), loose, 8, seed, taste=taste)
        lays = {_layout_of(f) for f in picked}
        extra = [f for f in bank() if formbank.fits(f, got_p) and _layout_of(f) not in lays]
        extra.sort(key=lambda f: hashlib.sha256(f"{seed}:{f['id']}".encode()).hexdigest())
        return [*picked, *extra[:6]] or forms

    def fill(job, phase="all"):
        i, p, prev_lay, first, panels_n = job
        mine = page_forms(p)
        rest = [f for f in mine if not first or f["id"] != first["id"]]
        rest.sort(key=lambda f: (_layout_of(f) == prev_lay, _layout_of(f) == "panels", hashlib.sha256(f"{seed}:{i}:{f['id']}".encode()).hexdigest()))
        order = ([first] if first else []) + rest
        tried = 0
        for f in order:
            if _layout_of(f) == "panels" and panels_n >= 2 and (not first or f["id"] != first["id"]):
                continue
            if dense and no_calls[0]:
                break
            tried += 1
            if phase == "retry" and tried == 1:
                continue
            q, why = try_form(p, f, i, rounds=0 if phase == "first" else 1)
            if q:
                return i, q, f
            log(f"版式库这一页不合，换下一页：{f['id']} {why or 'reject'}")
            if phase == "first" or tried >= 8:
                break
        return i, dict(p), None

    # First pass in parallel with one unused form each; retries stay on the same page.
    used_ids: set[str] = set()
    assigned = []
    prev = ""
    panels_n = 0
    for i, p in enumerate(pages):
        mine = page_forms(p)
        pick = next((f for f in mine if f["id"] not in used_ids and _layout_of(f) != prev
                     and not (_layout_of(f) == "panels" and panels_n >= 2)), None)
        if pick is None:
            pick = next((f for f in mine if f["id"] not in used_ids and not (_layout_of(f) == "panels" and panels_n >= 2)), None)
        if pick is None:
            pick = next((f for f in mine if f["id"] not in used_ids), None)
        if pick:
            used_ids.add(pick["id"])
            prev = _layout_of(pick)
            panels_n += prev == "panels"
        assigned.append((i, p, prev if pick else "", pick, panels_n - (1 if pick and prev == "panels" else 0)))

    if dense and len(assigned) > 1:
        # Give every dense page one attempt before an early page spends the remaining calls on retries.
        filled = together(lambda job: fill(job, "first"), assigned)
        failed = {i for i, _, f in filled if not f}
        retry = [job for job in assigned if job[0] in failed]
        if retry:
            second = {r[0]: r for r in together(lambda job: fill(job, "retry"), retry)}
            filled = [second.get(r[0], r) for r in filled]
    else:
        filled = together(fill, assigned)
    by_i = {i: (q, f) for i, q, f in filled}
    used_ids = set()
    out, fills, fallbacks = [], [], []
    panels_kept = 0
    for i, p, prev, _pick, _pn in assigned:
        q, form = by_i.get(i, (None, None))
        if form and form["id"] in used_ids:
            q, form = None, None
            tried = 0
            for f in page_forms(p):
                if f["id"] in used_ids:
                    continue
                if _layout_of(f) == "panels" and panels_kept >= 2:
                    continue
                got_q, why = try_form(p, f, i)
                tried += 1
                if got_q:
                    q, form = got_q, f
                    break
                log(f"版式库这一页不合，换下一页：{f['id']} {why or 'reject'}")
                if tried >= 6:
                    break
        if form and _layout_of(form) == "panels":
            panels_kept += 1
        if q and form and (q.get("front") or {}).get("kind") == "form":
            used_ids.add(form["id"])
            out.append(q)
            fills.append(form["id"])
        else:
            kept = q if isinstance(q, dict) else dict(p)
            kept.pop("front", None)
            if (kept.get("own") or {}).get("layout") and not kept.get("blocks"):
                kept = dict(p)
            out.append(kept)
            fallbacks.append(i)
    return out, {"how": "formbank" if fills else "pagewise", "forms": fills, "fills": fills, "fallbacks": fallbacks}


def _overflow_pages(report: dict) -> set[int]:
    bad = set()
    for s in report.get("slides") or []:
        if any(x.get("severity") == "fail" and x.get("rule") in ("overflow", "off_slide", "out_of_bounds", "min_font", "overlap") for x in s.get("issues") or []):
            bad.add(int(s.get("i") or 0))
    return bad


def _clip_clause(text: str, n: int) -> str:
    t = str(text or "")
    if len(t) <= n:
        return t
    zh = bool(re.search(r"[㐀-鿿]", t))
    marks = [t.rfind(m, 0, n) for m in (("。", "，", " ") if zh else (" ", ",", ";", ":"))]
    cut = max(marks)
    if cut < 8:
        cut = n
        if not zh:
            sp = t.rfind(" ", 0, n)
            cut = sp if sp >= 8 else n
    out = t[:cut].rstrip("，,;； ")
    end = "。" if zh else "."
    return out + (end if out and not out.endswith(("。", ".", "!", "？", "?")) else "")


def _shrink_boxes(slide: dict) -> dict:
    """Canvas pages shrink type and picture boxes. Words stay; a picture is made smaller, not dropped first."""
    s = dict(slide)
    boxes = [dict(b) for b in s.get("boxes") or []]
    pics = [b for b in boxes if b.get("role") in ("picture", "photo") or b.get("image")]
    for b in boxes:
        if b.get("text") and len(str(b.get("text") or "")) > 40 and b.get("role") != "title":
            b["text"] = _clip_clause(str(b["text"]), 40)
        size = b.get("size")
        if isinstance(size, (int, float)) and size > 16 and b.get("role") != "title":
            b["size"] = max(14, float(size) - 2)
    if pics:
        pic = pics[-1]
        pic["w"] = max(0.16, float(pic.get("w") or 0.3) * 0.85)
        pic["h"] = max(0.14, float(pic.get("h") or 0.3) * 0.85)
        if float(pic.get("x") or 0) + float(pic["w"]) > 0.98:
            pic["x"] = max(0.02, 0.98 - float(pic["w"]))
        if float(pic.get("y") or 0) + float(pic["h"]) > 0.96:
            pic["y"] = max(0.04, 0.96 - float(pic["h"]))
    s["boxes"] = boxes
    return s


def shrink_slide(slide: dict) -> dict:
    """Make one overflowing page smaller: fewer rows, fewer items, then shorter lines. Pictures shrink with the page."""
    s = dict(slide)
    if s.get("boxes") and not s.get("blocks"):
        return _shrink_boxes(s)
    if s.get("boxes"):
        s = _shrink_boxes(s)
    blocks = [dict(b) for b in s.get("blocks") or []]
    pics = [b for b in blocks if b.get("type") == "image"]
    body = [dict(b) for b in blocks if b.get("type") != "image"]
    if len(body) > 2:
        s["blocks"] = [*body[:-1], *pics]
        return s
    for b in body:
        if b.get("type") == "table":
            rows = list(b.get("rows") or [])
            cols = list(b.get("columns") or [])
            if len(rows) > 2:
                b["rows"] = rows[: max(2, len(rows) - 1)]
                rows = list(b["rows"])
            elif len(cols) > 2:
                keep = cols[:-1]
                keys = [c.get("key") for c in keep]
                b["columns"] = keep
                b["rows"] = [{k: r.get(k) for k in keys} if isinstance(r, dict) else (r[:-1] if isinstance(r, list) else r) for r in rows]
                rows = list(b["rows"])
            clipped = []
            for r in rows:
                if isinstance(r, dict):
                    clipped.append({k: (_clip_clause(str(v), 18) if isinstance(v, str) and len(v) > 18 else v) for k, v in r.items()})
                elif isinstance(r, list):
                    clipped.append([_clip_clause(str(v), 18) if isinstance(v, str) and len(v) > 18 else v for v in r])
                else:
                    clipped.append(r)
            b["rows"] = clipped
        if b.get("type") in ("bullets", "events"):
            items = list(b.get("items") or [])
            if len(items) > 3:
                b["items"] = items[:3]
            else:
                clipped = []
                for it in items:
                    if isinstance(it, dict):
                        clipped.append({**it, "text": _clip_clause(str(it.get("text") or ""), 48)})
                    else:
                        clipped.append(_clip_clause(str(it), 48))
                b["items"] = clipped
        if b.get("type") == "text" and len(str(b.get("text") or "")) > 80:
            b["text"] = _clip_clause(str(b["text"]), 80)
        if b.get("type") == "cards":
            def clip_card(it):
                it = dict(it)
                t = str(it.get("text") or "")
                if len(t) > 55:
                    it["text"] = _clip_clause(t, 55)
                return it
            if b.get("rows"):
                rows = []
                for row in list(b.get("rows") or [])[:2]:
                    if isinstance(row, dict):
                        rows.append({**row, "items": [clip_card(it) for it in (row.get("items") or [])[:4]]})
                    elif isinstance(row, list):
                        rows.append([clip_card(it) if isinstance(it, dict) else it for it in row[:4]])
                    else:
                        rows.append(row)
                b["rows"] = rows
            else:
                b["items"] = [clip_card(it) for it in (b.get("items") or [])[:4]]
        if b.get("type") == "kpis":
            b["items"] = list(b.get("items") or [])[:4]
    pics = [dict(b) for b in pics]
    for b in pics:
        if isinstance(b.get("h"), (int, float)) and b["h"] > 1.2:
            b["h"] = max(1.2, float(b["h"]) * 0.85)
        elif b.get("type") == "image":
            b["weight"] = max(0.6, float(b.get("weight") or 1) * 0.8)
    s["blocks"] = [*body, *pics]
    if s.get("message") and len(str(s.get("message") or "")) > 72:
        s["message"] = _clip_clause(str(s["message"]), 72)
    return s


_SKIP_LAY = ("cover", "agenda", "section", "closing", "statement", "quote")


def _orig_for(slide: dict, i: int, originals: list[dict] | None, slides: list[dict] | None = None) -> dict | None:
    """Match a filled page to its original by title, then by content-page order. Agenda and section slides do not shift the count."""
    if not originals:
        return None
    if slides and len(originals) == len(slides) and 0 <= i < len(originals):
        return originals[i]
    title = str(slide.get("title") or "")
    by_title = next((p for p in originals if str(p.get("title") or "") == title), None)
    if by_title:
        return by_title
    if slides:
        order = [j for j, s in enumerate(slides) if s.get("layout") not in _SKIP_LAY]
        if i in order:
            j = order.index(i)
            if 0 <= j < len(originals):
                return originals[j]
        return None
    return originals[i] if 0 <= i < len(originals) else None


def drawn_layout(slide: dict) -> str:
    """The layout the engine will draw. `auto` is resolved; canvas and named layouts stay."""
    lay = str(slide.get("layout") or "auto")
    if lay in ("canvas",) or slide.get("boxes"):
        return "canvas" if lay == "canvas" or slide.get("boxes") else lay
    if lay != "auto":
        return lay
    try:
        from deck_engine.layouts import choose
        return choose(slide)
    except Exception:
        return "auto"


_SPREAD = ("stack", "dashboard", "table", "split", "columns", "grid")


def _held_form(slide: dict) -> bool:
    """A canvas, template or boxed page keeps its form. Spread must not rewrite it."""
    return bool(slide.get("boxes") or slide.get("layout") == "canvas"
                or (slide.get("own") or {}).get("boxes")
                or str(slide.get("ref") or "").startswith("kb+/")
                or (slide.get("front") or {}).get("kind") in ("kb", "template"))


def spread_layouts(spec: dict, seed: int = 0) -> dict:
    """Adjacent content pages take different drawn layout families. Fit still wins: a layout that overflows is skipped."""
    slides = [dict(s) for s in spec.get("slides") or []]
    prev = None
    style = spec.get("style") or {}
    for i, s in enumerate(slides):
        if s.get("layout") in _SKIP_LAY or not (s.get("blocks") or s.get("boxes")):
            continue
        if _held_form(s):
            prev = drawn_layout(s)
            continue
        lay = drawn_layout(s)
        if prev is not None and lay == prev:
            order = list(_SPREAD[seed % len(_SPREAD):] + _SPREAD[:seed % len(_SPREAD)])
            for cand in order:
                if cand == prev:
                    continue
                trial = {**s, "layout": cand}
                if drawn_layout(trial) == prev:
                    continue
                if not _page_overflows(trial, style):
                    slides[i] = trial
                    lay = drawn_layout(trial)
                    break
        prev = lay
    panels = [i for i, s in enumerate(slides)
              if drawn_layout(s) == "panels" and s.get("layout") not in _SKIP_LAY and not _held_form(s)]
    if len(panels) > 2:
        order = list(_SPREAD[seed % len(_SPREAD):] + _SPREAD[:seed % len(_SPREAD)])
        for i in panels[2:]:
            s = slides[i]
            for cand in order:
                trial = {**s, "layout": cand}
                if drawn_layout(trial) == "panels":
                    continue
                if not _page_overflows(trial, style):
                    slides[i] = trial
                    break
    return {**spec, "slides": slides}


def table_as_cards(block: dict) -> dict:
    """Keep a table's facts as cards when the table cannot fit the page."""
    cols = block.get("columns") or []
    keys = [c.get("key") if isinstance(c, dict) else str(i) for i, c in enumerate(cols)]
    items = []
    for row in block.get("rows") or []:
        if isinstance(row, dict):
            title = str(row.get(keys[0]) or next(iter(row.values()), "") or "")[:28]
            text = " ".join(str(row.get(k) or "") for k in keys[1:] if row.get(k) not in (None, ""))
        elif isinstance(row, list):
            title = str(row[0] if row else "")[:28]
            text = " ".join(str(x) for x in row[1:] if x not in (None, ""))
        else:
            title, text = str(row)[:28], ""
        items.append({"title": title or "事项", "text": text or title})
    return {"type": "cards", "items": items[:4] or [{"title": "事项", "text": "按资料推进"}]}


def _split_dense_slide(slide: dict, lang: str) -> list[dict]:
    """Split an overflowing dense slide into two structured pages without dropping blocks or dumping raw notes."""
    blocks = list(slide.get("blocks") or [])
    suffix = "（续）" if str(lang or "").startswith("zh") else " (cont.)"
    title = str(slide.get("title") or "").strip()
    cont_title = f"{title}{suffix}" if title and not title.endswith(suffix) else (title or suffix.strip())
    if len(blocks) >= 2:
        mid = max(1, len(blocks) // 2)
        first = {**slide, "blocks": blocks[:mid]}
        second = {k: v for k, v in slide.items() if k not in ("ref", "boxes")}
        second["title"] = cont_title
        second["blocks"] = blocks[mid:]
        if second.get("layout") == "canvas":
            second["layout"] = "auto"
        return [first, second]
    if len(blocks) == 1 and isinstance(blocks[0], dict):
        b = blocks[0]
        if b.get("type") == "table" and len(b.get("rows") or []) >= 2:
            rows = list(b.get("rows") or [])
            mid = max(1, len(rows) // 2)
            first = {**slide, "blocks": [{**b, "rows": rows[:mid]}]}
            second = {k: v for k, v in slide.items() if k not in ("ref", "boxes")}
            second["title"] = cont_title
            second["blocks"] = [{**b, "rows": rows[mid:]}]
            if second.get("layout") == "canvas":
                second["layout"] = "auto"
            return [first, second]
        if b.get("type") in ("cards", "bullets", "kpis", "events") and len(b.get("items") or []) >= 2:
            items = list(b.get("items") or [])
            mid = max(1, len(items) // 2)
            first = {**slide, "blocks": [{**b, "items": items[:mid]}]}
            second = {k: v for k, v in slide.items() if k not in ("ref", "boxes")}
            second["title"] = cont_title
            second["blocks"] = [{**b, "items": items[mid:]}]
            if second.get("layout") == "canvas":
                second["layout"] = "auto"
            return [first, second]
    return [slide]



def _drop_repeated_titles(b):
    """Drop a lifted card title that is a cut-off copy of the sentence under it."""
    from deck_engine.critic import _truncated_repeat
    if not isinstance(b, dict) or not isinstance(b.get("items"), list):
        return b
    return {**b, "items": [
        {k: v for k, v in it.items() if k != "title"}
        if isinstance(it, dict) and _truncated_repeat(it.get("title") or "", it.get("text") or "") else it
        for it in b["items"]
    ]}


def _shorten_repeated_card_titles(slide: dict) -> dict:
    return {**slide, "blocks": [_drop_repeated_titles(b) for b in slide.get("blocks") or []]}


def drop_truncated_card_titles(spec: dict) -> dict:
    """A card title that is only a cut-off copy of the text under it is removed. The sentence stays."""
    fix_block = _drop_repeated_titles

    slides = []
    for s in spec.get("slides") or []:
        s = dict(s)
        if s.get("blocks"):
            s["blocks"] = [fix_block(b) for b in s["blocks"]]
        if s.get("boxes"):
            boxes = []
            for box in s["boxes"]:
                if isinstance(box, dict) and isinstance(box.get("block"), dict):
                    box = {**box, "block": fix_block(box["block"])}
                boxes.append(box)
            s["boxes"] = boxes
        slides.append(s)
    return {**spec, "slides": slides}


def slide_fails(slide: dict, style: dict | None = None) -> bool:
    """Checks on this slide alone. A cover in front of it can hide a KPI overflow that the full deck still fails."""
    from deck_engine import engine
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "zh"}, "style": dict(style or {}), "slides": [slide]}
    try:
        rep = engine.preview(spec, shots=[])["report"]
    except Exception:
        return False
    return any(x.get("severity") == "fail" for sl in rep.get("slides") or [] for x in sl.get("issues") or [])


def fit_kpi_tiles(spec: dict) -> dict:
    """KPI tiles that overflow their card move to a layout that gives the tile room. Icons and figures stay."""
    style = spec.get("style") or {}
    slides = []
    for s in spec.get("slides") or []:
        s = dict(s)
        has_kpi = any(isinstance(b, dict) and b.get("type") == "kpis" for b in s.get("blocks") or [])
        if has_kpi and s.get("layout") not in ("cover", "agenda", "section", "closing", "canvas") and slide_fails(s, style):
            for cand in ("columns", "grid", "stack", "panels", "auto"):
                trial = {**s, "layout": cand}
                if cand != s.get("layout") and not slide_fails(trial, style):
                    s = trial
                    break
        slides.append(s)
    return {**spec, "slides": slides}



def _repeats_passage(line: str, existing: str) -> bool:
    """A source sentence repeats the page when its wording is already there. Shared figures alone are not a repeat."""
    a = re.sub(r"[\W_]+", "", line or "")
    b = re.sub(r"[\W_]+", "", existing or "")
    if len(a) < 12:
        return False
    if a in b:
        return True
    grams = {a[i:i+8] for i in range(len(a) - 7)}
    return bool(grams) and sum(g in b for g in grams) / len(grams) >= 0.95


def _compact_dense_text(slide: dict, notes: str, lang: str, style: dict, used: set[str], previous: str | None = None) -> dict | None:
    """Bring a thin page to the floor with one prose block when separate lifted cards overflow."""
    from .. import dense_mode

    def norm(text: str) -> str:
        return re.sub(r"[\W_]+", "", text)

    base = _shorten_repeated_card_titles(slide)
    existing = norm(json.dumps(base, ensure_ascii=False))
    keys = dense_mode._page_keys(base)
    bits = dense_mode._plain_notes(notes)
    ranked = sorted(bits, key=lambda ln: (norm(ln) in used, -sum(1 for k in keys if k in ln)))
    extra: list[str] = []
    chosen: list[str] = []
    zh = str(lang or "").startswith("zh")
    sep = "。" if zh else ". "
    cand = None
    for raw in ranked:
        ln = re.sub(r"^(?:[-*•]\s+|\d+[.、]\s+)", "", raw).strip()
        n = norm(ln)
        if not n or n in existing or ln in extra or _repeats_passage(ln, existing):
            continue
        extra.append(ln)
        chosen.append(norm(raw))
        body = sep.join(extra) + ("。" if zh else ".")
        trial = {**base, "blocks": [*(base.get("blocks") or []), {"type": "text", "text": body}]}
        if not dense_mode.below_floor(trial, lang):
            cand = trial
            break
    if cand is None:
        return None
    current = cand.get("layout") or "auto"
    layouts = [current]
    if not _held_form(cand):
        layouts += [x for x in ("columns", "grid", "stack", "split", "auto") if x != current]
        # Prefer a layout different from the preceding page when the current one repeats it.
        if previous and current == previous:
            layouts = layouts[1:] + layouts[:1]
    for layout in layouts:
        trial = {**cand, "layout": layout}
        if not _page_overflows(trial, style):
            used.update(chosen)
            return trial
    # Do not drop table rows: identical rows can be real source data.
    return None



_CALC = re.compile(r"\s*（系统按 .+? 算出）\s*|\s*\(worked out: .+?\)\s*")
_INTERNAL = re.compile(r"（[^）]*(?:待核实|待确认|需确认)[^）]*）|\([^)]*(?:to be confirmed|unconfirmed|TBC)[^)]*\)", re.I)
_REVIEW = re.compile(r"发布前确认|待确认事项|need checking|should be confirmed|before .* goes out", re.I)
_FACT = re.compile(r"\d+(?:[.,]\d+)?")


def _walk_text(o, fn):
    if isinstance(o, dict):
        return {k: (v if k in ("src", "image") or (isinstance(v, str) and v.startswith("data:")) else _walk_text(v, fn)) for k, v in o.items()}
    if isinstance(o, list):
        return [_walk_text(v, fn) for v in o]
    if isinstance(o, str):
        return fn(o)
    return o


def clean_slide_notes(spec: dict, lang: str = "zh") -> dict:
    """Keep calculation notes and internal review notes off the slides. English text uses English stops."""
    english = not str(lang or "").startswith("zh")

    def one(t: str) -> str:
        t = _CALC.sub(" ", t)
        t = _INTERNAL.sub("", t)
        if english:
            t = t.replace("。", ".")
        return re.sub(r"\s{2,}", " ", t).strip()

    slides = []
    for i, s in enumerate(spec.get("slides") or []):
        s = _walk_text(s, one)
        if i and _REVIEW.search(" ".join(str(s.get(k) or "") for k in ("title", "kicker", "subtitle"))):
            continue
        slides.append(s)
    return {**spec, "slides": slides}


def restore_title_subjects(spec: dict) -> dict:
    """An English title that starts with a verb lost its subject. Put the subject back from the page."""
    slides = []
    for s in spec.get("slides") or []:
        title = str(s.get("title") or "").strip()
        if title and title[0].islower():
            blob = json.dumps({k: s.get(k) for k in ("subtitle", "message", "blocks")}, ensure_ascii=False)
            head = " ".join(title.split()[:2])
            m = re.search(r"((?:The\s+)?[A-Z][\w-]*(?:\s+[A-Z0-9][\w-]*){0,3})\s+" + re.escape(head), blob)
            if not m:
                verb = title.split()[0]
                m = re.search(r"((?:The\s+)?[A-Z][\w-]*(?:\s+[A-Z0-9][\w-]*){0,3})\s+" + re.escape(verb) + r"\b", blob)
            if m:
                s = {**s, "title": f"{m.group(1)} {title}"}
        slides.append(s)
    return {**spec, "slides": slides}


def missing_facts(source: str, spec: dict) -> list[str]:
    """Numbers, prices and dates in the request or papers that the deck does not show."""
    blob = json.dumps(spec.get("slides") or [], ensure_ascii=False).replace(",", "")
    out = []
    for n in dict.fromkeys(_FACT.findall(source or "")):
        key = n.replace(",", "")
        if key and key not in blob and n not in out:
            out.append(n)
    return out


def keep_source_facts(spec: dict, source: str, lang: str = "zh") -> dict:
    """Put missing source figures back on the last content page, as the source sentence that holds them."""
    missing = missing_facts(source, spec)
    if not missing:
        return spec
    slides = [dict(s) for s in spec.get("slides") or []]
    lines = []
    for ln in re.split(r"[\n。；;]", source or ""):
        if any(n in ln for n in missing) and ln.strip() and ln.strip() not in lines:
            lines.append(ln.strip())
    if not lines or not slides:
        return spec
    idx = len(slides) - 1
    while idx > 0 and slides[idx].get("layout") in ("cover", "agenda", "section", "closing"):
        idx -= 1
    zh = str(lang).startswith("zh")
    sep = "；" if zh else "; "
    # Keep each missing figure once, and do not paste Markdown table syntax onto a slide.
    kept, chosen = set(), []
    remaining = list(missing)
    for ln in lines:
        clean = re.sub(r"^\s*(?:[-*•]\s+|\d+[.、]\s+)", "", ln).strip()
        if "|" in clean:
            clean = " · ".join(c.strip() for c in clean.strip("|").split("|") if c.strip())
        pieces = [clean]
        if len(clean) > 160:
            pieces = [x.strip() for x in re.split(r"(?<=，)|(?<=,)(?!\d)", clean) if x.strip()]
        for piece in pieces:
            found = [n for n in remaining if n.replace(",", "") in piece.replace(",", "")]
            if found and piece not in kept:
                chosen.append(piece)
                kept.add(piece)
                remaining = [n for n in remaining if n not in found]
    if not chosen:
        return spec
    target = slides[idx]
    text = sep.join(chosen)
    trial = {**target, "blocks": [*(target.get("blocks") or []), {"type": "text", "text": text}]}
    style = spec.get("style") or {}
    limit = 240 if zh else 480
    if (len(text) <= limit and not _held_form(target)
            and target.get("layout") not in ("cover", "agenda", "section", "closing")
            and not _page_overflows(trial, style)):
        slides[idx] = trial
        return {**spec, "slides": slides}

    groups: list[list[str]] = [[]]
    for piece in chosen:
        while len(piece) > limit:
            cut = piece.rfind(" ", 0, limit)
            if cut <= limit // 2:
                cut = max(piece.rfind("，", 0, limit), piece.rfind(",", 0, limit)) + 1
                cut = cut if cut > limit // 2 else limit
                while cut > 1 and cut < len(piece) and piece[cut - 1] in "0123456789.," and piece[cut] in "0123456789.,":
                    cut -= 1
            if groups[-1]:
                groups.append([])
            groups[-1].append(piece[:cut])
            groups.append([])
            piece = piece[cut:].lstrip()
        if groups[-1] and (len(groups[-1]) >= 4 or len(sep.join([*groups[-1], piece])) > limit):
            groups.append([])
        if piece:
            groups[-1].append(piece)

    title = str(target.get("title") or "").strip()
    suffix = "（续）" if zh else " (cont.)"
    cont = title if title and title.endswith(suffix) else (title + suffix if title else ("补充数据" if zh else "Further figures"))
    added = []
    for group in groups:
        if not group:
            continue
        page = _add_visuals({"layout": "stack", "title": cont, "restored_facts": True, "blocks": [{"type": "cards", "cols": 1, "items": [{"text": x} for x in group]}]})
        if len(group) > 1 and _page_overflows(page, style):
            added.extend(_add_visuals({**page, "blocks": [{"type": "cards", "cols": 1, "items": [{"text": x}]}]}) for x in group)
        else:
            added.append(page)
    slides[idx + 1:idx + 1] = added
    return {**spec, "slides": slides}


def _add_visuals(slide: dict) -> dict:
    """Add icons to a text-only page while keeping its words."""
    import copy
    from deck_engine import iconpick
    out = copy.deepcopy(slide)
    blocks = []
    for b in out.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") == "text" and b.get("text"):
            b = {"type": "cards", "cols": 1, "items": [{"text": str(b["text"])}]}
        elif isinstance(b, dict) and b.get("type") == "bullets" and isinstance(b.get("items"), list):
            b = {**b, "cards": True}
        blocks.append(b)
    if blocks and not any(isinstance(b, dict) and b.get("type") in ("cards", "bullets") for b in blocks):
        b = blocks[0]
        if isinstance(b, dict) and b.get("type") == "callout" and b.get("text"):
            blocks[0] = {"type": "cards", "cols": 1, "items": [{"text": str(b["text"])}]}
    out["blocks"] = blocks
    out = iconpick.apply({"kind": "deck", "slides": [out]})[0]["slides"][0]
    for b in out.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") in ("cards", "bullets"):
            for it in b.get("items") or []:
                if isinstance(it, dict) and not it.get("icon"):
                    it["icon"] = "info"
                    it.pop("num", None) if not b.get("numbered") else None
    return out


def _small_refit_pages(slide: dict, lang: str) -> list[dict]:
    """Divide an overflowing saved page into small pages without dropping any text or table rows."""
    import copy
    zh = str(lang or "").startswith("zh")
    limit = 180 if zh else 420
    blocks = []
    for b in copy.deepcopy(slide.get("blocks") or []):
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text" or (t == "cards" and len(b.get("items") or []) == 1 and isinstance(b["items"][0], dict) and not b["items"][0].get("title")):
            value = str(b.get("text") if t == "text" else b["items"][0].get("text") or "")
            chunk = ""
            for sentence in re.findall(r".+?(?:[。！？；;!?]|\.(?!\d)|$)(?:\s+)?", value, flags=re.S):
                while len(sentence) > limit:
                    if chunk:
                        blocks.append({"type": "text", "text": chunk.rstrip()})
                        chunk = ""
                    candidates = [sentence.rfind(c, 0, limit) for c in ("，", ",", "；", ";", " ")]
                    cut = max(candidates) + 1
                    cut = cut if cut > limit // 2 else limit
                    while cut > 1 and sentence[cut - 1] in "0123456789.," and sentence[cut] in "0123456789.,":
                        cut -= 1
                    blocks.append({"type": "text", "text": sentence[:cut].rstrip()})
                    sentence = sentence[cut:].lstrip()
                if chunk and len(chunk) + len(sentence) > limit:
                    blocks.append({"type": "text", "text": chunk.rstrip()})
                    chunk = ""
                chunk += sentence
            if chunk:
                blocks.append({"type": "text", "text": chunk})
        elif t in ("cards", "bullets", "kpis", "events") and isinstance(b.get("items"), list):
            for i in range(0, len(b["items"]), 4):
                blocks.append({**{k: v for k, v in b.items() if k not in ("col", "col_weight")}, "items": b["items"][i:i + 4]})
        elif t == "table" and isinstance(b.get("rows"), list) and len(b["rows"]) > 6:
            for i in range(0, len(b["rows"]), 6):
                blocks.append({**b, "rows": b["rows"][i:i + 6]})
        else:
            blocks.append({k: v for k, v in b.items() if k not in ("col", "col_weight")})

    groups: list[list[dict]] = []
    def size(b):
        def walk(o):
            if isinstance(o, dict):
                return sum(walk(v) for k, v in o.items() if k in ("text", "title", "items", "rows", "label", "value") or re.fullmatch(r"c\d+", k))
            if isinstance(o, list):
                return sum(walk(v) for v in o)
            return len(str(o)) if o is not None else 0
        return walk(b)
    for b in blocks:
        if groups and len(groups[-1]) < 3 and sum(size(x) for x in groups[-1]) + size(b) <= limit:
            groups[-1].append(b)
        else:
            groups.append([b])

    title = str(slide.get("title") or "").strip()
    suffix = "（续）" if zh else " (cont.)"
    out = []
    for i, group in enumerate(groups):
        page = {**slide, "layout": "stack", "blocks": group}
        if i:
            page = {k: v for k, v in page.items() if k not in ("ref", "boxes", "subtitle", "message")}
            page["title"] = title if title.endswith(suffix) else title + suffix
        from deck_engine import critic
        if critic._spec_visuals(page)["total"] == 0:
            page = _add_visuals(page)
        page.pop("text_scale", None)
        out.append(page)
    return out


def fit_dense(spec: dict, notes: str = "", lang: str = "zh") -> dict:
    """Keep structured blocks on dense slides and split overflowing pages instead of dumping raw notes."""
    from .. import dense_mode
    # Never paste raw notes onto slides. Thin pages are lifted from prose lines only.
    style = spec.get("style") or {}
    out_slides: list[dict] = []
    for s in [dict(x) for x in spec.get("slides") or []]:
        if s.get("layout") in dense_mode.NOT_CONTENT:
            out_slides.append(s)
            continue
        if _page_overflows(s, style):
            shrunk = shrink_slide(s)
            if not _page_overflows(shrunk, style):
                out_slides.append(shrunk)
                continue
            parts = _split_dense_slide(s, lang)
            if len(parts) > 1:
                for part in parts:
                    out_slides.append(shrink_slide(part) if _page_overflows(part, style) else part)
                continue
            # Single indivisible overflowing block: fall back to cards only for a table that cannot split
            if any(isinstance(b, dict) and b.get("type") == "table" for b in shrunk.get("blocks") or []):
                as_cards = {**shrunk, "blocks": [table_as_cards(b) if isinstance(b, dict) and b.get("type") == "table" else b for b in shrunk.get("blocks") or []]}
                out_slides.append(as_cards if not _page_overflows(as_cards, style) else shrunk)
                continue
            out_slides.append(shrunk)
            continue
        out_slides.append(s)
    clean_notes = "\n".join(ln for ln in (notes or "").splitlines() if "|" not in ln)
    lifted_slides = []
    used: set[str] = set()
    for i, s in enumerate(out_slides):
        if i == 0 and s.get("layout") == "canvas" and s.get("boxes") and not s.get("blocks"):
            # The opening canvas is the cover; do not add body content or consume source notes there.
            lifted_slides.append(s)
            continue
        if s.get("layout") not in dense_mode.NOT_CONTENT and dense_mode.below_floor(s, lang):
            lifted = _shorten_repeated_card_titles(dense_mode.lift_page(s, clean_notes, lang))
            if not _page_overflows(lifted, style):
                s = lifted
            else:
                previous = lifted_slides[-1].get("layout") if lifted_slides else None
                compact = _compact_dense_text(s, clean_notes, lang, style, used, previous)
                if compact is not None:
                    s = compact
                elif dense_mode.below_floor(s, lang):
                    parts = _split_dense_slide(s, lang)
                    if len(parts) > 1:
                        filled = []
                        for part in parts:
                            if dense_mode.below_floor(part, lang):
                                got = _compact_dense_text(part, clean_notes, lang, style, used, previous)
                                part = got if got is not None else part
                            filled.append(part)
                        lifted_slides.extend(filled)
                        continue
        lifted_slides.append(s)
    return settle_spec({**spec, "slides": lifted_slides})


def settle_spec(spec: dict, originals: list[dict] | None = None) -> dict:
    """Measure fit after a fill. Shrink, split off extra blocks, then put the original page back."""
    from deck_engine import engine

    def preview(cur):
        try:
            return engine.preview(cur, shots=[])["report"]
        except Exception:
            return None

    rep = preview(spec)
    if not rep:
        return spec
    bad = _overflow_pages(rep)
    slides = [dict(s) for s in spec.get("slides") or []]
    for _ in range(4):
        if not bad:
            return {**spec, "slides": slides}
        for i in bad:
            if 0 <= i < len(slides) and slides[i].get("layout") not in ("cover", "agenda", "section", "closing"):
                slides[i] = shrink_slide(slides[i])
        spec = {**spec, "slides": slides}
        rep = preview(spec)
        if not rep:
            return spec
        bad = _overflow_pages(rep)
    if not bad:
        return spec
    if originals:
        slides = [dict(s) for s in spec.get("slides") or []]
        for i in bad:
            if not (0 <= i < len(slides)):
                continue
            old = _orig_for(slides[i], i, originals, slides)
            if not old:
                continue
            # A filled template or canvas page keeps its own form. Restore only the same page's later copy.
            if _held_form(slides[i]) or slides[i].get("boxes"):
                pics = [b for b in slides[i].get("blocks") or [] if b.get("type") == "image"]
                blocks = list(old.get("blocks") or slides[i].get("blocks") or [])
                slides[i] = {**slides[i], "blocks": [*blocks, *[p for p in pics if p not in blocks]] if blocks else slides[i].get("blocks"),
                             "boxes": old.get("boxes") or slides[i].get("boxes"),
                             "layout": slides[i].get("layout") or old.get("layout") or "auto",
                             "message": old.get("message") or slides[i].get("message")}
                continue
            pics = [b for b in slides[i].get("blocks") or [] if b.get("type") == "image"]
            blocks = list(old.get("blocks") or slides[i].get("blocks") or [])
            slides[i] = {**slides[i], "blocks": [*blocks, *pics],
                         "message": old.get("message") or slides[i].get("message"),
                         "layout": old.get("layout") or (old.get("own") or {}).get("layout") or slides[i].get("layout") or "auto"}
            if old.get("own"):
                slides[i]["own"] = old["own"]
            if old.get("boxes"):
                slides[i]["boxes"] = old["boxes"]
        spec = {**spec, "slides": slides}
        rep = preview(spec)
        bad = _overflow_pages(rep) if rep else set()
    slides = [dict(s) for s in spec.get("slides") or []]
    for _ in range(3):
        if not bad:
            break
        for i in bad:
            if 0 <= i < len(slides) and slides[i].get("layout") not in ("cover", "agenda", "section", "closing"):
                slides[i] = shrink_slide(slides[i])
        spec = {**spec, "slides": slides}
        rep = preview(spec)
        if not rep:
            return spec
        bad = _overflow_pages(rep)
    return {**spec, "slides": slides}
