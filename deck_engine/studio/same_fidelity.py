"""How close a rebuild is to the sample, and whether a variation is a finished slide.

Local scores are deterministic (pixels + same_see). A vision model, when present, names leftover
gaps for a repair round. Without one the visual *model* check is skipped; this score still runs.
"""
from __future__ import annotations

import io
import re
from typing import Callable

from PIL import Image

from . import same_see as S

TARGET = 85
ROUNDS = 3
MARK = re.compile(r"内部资料|内部公开|机密|秘密|confidential|proprietary|restricted|internal use", re.I)


def score(sample_png: bytes, render_png: bytes, sample: dict | None = None, render: dict | None = None) -> dict:
    """0 to 100. Identical pictures sit at 100. `parts` always named so a report can show them."""
    from .. import learn as L
    a = Image.open(io.BytesIO(sample_png)).convert("RGB")
    b = Image.open(io.BytesIO(render_png)).convert("RGB")
    if a.size != b.size:
        b = b.resize(a.size, Image.LANCZOS)
    look = L.compare(L.measure(a), L.measure(b))
    sample = sample if sample is not None else S.page(sample_png)
    render = render if render is not None else S.page(render_png, sample.get("size") and tuple(sample["size"]))
    geom = _geom(sample, render)
    pal = _palette(sample, render)
    total = round(0.55 * look["score"] + 0.30 * geom + 0.15 * pal, 1)
    layout = layout_faults(sample, render)
    return {
        "score": total,
        "parts": {"look": look["score"], "geometry": round(geom, 1), "palette": round(pal, 1), **look.get("parts", {})},
        "differences": list(look.get("differences") or []) + _geom_diff(sample, render) + layout,
        "layout": layout,
        "vision": "local",
    }


def quality(png: bytes | None = None, struct: dict | None = None, spec: dict | None = None) -> dict:
    """Reject blank, no-text, overlapping, overflowing, clipped-title and unreadable pages."""
    fails = []
    slide = None
    if spec:
        slides = spec.get("slides") if isinstance(spec, dict) else None
        slide = (slides or [spec])[0] if isinstance(spec, dict) else None
    boxes = list((slide or {}).get("boxes") or [])
    W = H = 1920
    if png:
        im = Image.open(io.BytesIO(png)).convert("RGB")
        W, H = im.size
        struct = struct if struct is not None else S.page(png)
        arr = __import__("numpy").asarray(im)
        std = float(arr.std())
        pal = struct.get("palette") or []
        content = [b for b in boxes if str(b.get("text") or "").strip() or b.get("chart") or b.get("table") or b.get("image")]
        texts = (struct or {}).get("texts") or []
        charts = (struct or {}).get("charts") or []
        if std < 8 and not content and not texts and not charts:
            fails.append("blank")
        elif std < 2.5:
            fails.append("blank")
        if pal and len(pal) >= 2 and _hex_dist(pal[0]["hex"], pal[-1]["hex"]) < 22 and std < 10 and "blank" not in fails:
            fails.append("unreadable")
        words = [t for t in texts if str(t.get("text") or "").strip()]
        box_words = [b for b in boxes if str(b.get("text") or "").strip()]
        if not words and not box_words and not charts and not (struct or {}).get("tables"):
            fails.append("no_text")
        for i, a in enumerate(words):
            ab = a.get("box") or [0, 0, 0, 0]
            for b in words[i + 1:]:
                bb = b.get("box") or [0, 0, 0, 0]
                if S._over(ab, bb) > 0.35:
                    fails.append("overlap")
                    break
            if "overlap" in fails:
                break
        if words:
            top = max(words, key=lambda t: float(t.get("size") or 0))
            tb = top.get("box") or [0, 0, 0, 0]
            if tb[2] > W * 0.99 or tb[0] < -2:
                fails.append("clipped")
    elif struct:
        pal = struct.get("palette") or []
        if len(pal) < 2:
            fails.append("blank")
        words = [t for t in (struct.get("texts") or []) if str(t.get("text") or "").strip()]
        if not words and not struct.get("charts") and not struct.get("tables"):
            fails.append("no_text")
    if boxes:
        for i, b in enumerate(boxes):
            x, y, w, h = float(b.get("x") or 0), float(b.get("y") or 0), float(b.get("w") or 0), float(b.get("h") or 0)
            if x < -0.02 or y < -0.02 or x + w > 1.04 or y + h > 1.04:
                fails.append("overflow")
                break
            if b.get("text") and (w * 1920) > 8 and (h * 1080) < 12:
                fails.append("unreadable")
                break
            if str(b.get("text") or "").strip() and (b.get("role") == "title" or i == 0) and x + w > 0.98:
                fails.append("clipped")
                break
        if "overflow" not in fails and "overlap" not in fails:
            for i, a in enumerate(boxes):
                if not any(k in a for k in ("text", "chart", "table", "shape", "image", "block")):
                    continue
                ab = (a.get("x") or 0, a.get("y") or 0, (a.get("x") or 0) + (a.get("w") or 0), (a.get("y") or 0) + (a.get("h") or 0))
                for b in boxes[i + 1:]:
                    if a is b:
                        continue
                    bb = (b.get("x") or 0, b.get("y") or 0, (b.get("x") or 0) + (b.get("w") or 0), (b.get("y") or 0) + (b.get("h") or 0))
                    if _frac_over(ab, bb) > 0.45 and _same_layer(a, b):
                        fails.append("overlap")
                        break
                if "overlap" in fails:
                    break
    elif png and struct:
        texts = struct.get("texts") or []
        if not texts and not struct.get("charts") and not struct.get("tables") and not struct.get("regions"):
            if "blank" not in fails:
                fails.append("blank")
    ok = not fails
    score = 0.0 if not ok else 80.0
    return {"score": score, "ok": ok, "fails": fails, "parts": {f: 0 for f in fails}}


def skipped(why: str = "no vision model") -> dict:
    return {"score": None, "parts": {}, "differences": [], "vision": "skipped", "why": why, "notes": []}


def repair_notes(fid: dict, most: int = 10) -> list[str]:
    """Lines a vision model (or the writer) gets back: what still differs."""
    sc = fid.get("score")
    out = [f"similarity to the sample is {sc} of 100"] if sc is not None else []
    for d in (fid.get("notes") or fid.get("differences") or [])[:most]:
        out.append(str(d))
    return out


def failing_area(render_png: bytes, sample_png: bytes | None = None) -> bytes:
    """Crop the render to the box that differs from the sample. The whole page when nothing stands out."""
    im = Image.open(io.BytesIO(render_png)).convert("RGB")
    box = None
    if sample_png:
        other = Image.open(io.BytesIO(sample_png)).convert("RGB")
        if other.size != im.size:
            other = other.resize(im.size, Image.LANCZOS)
        a, b = im.load(), other.load()
        w, h = im.size
        xs, ys = [], []
        step = max(1, min(w, h) // 80)
        for y in range(0, h, step):
            for x in range(0, w, step):
                p, q = a[x, y], b[x, y]
                if abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) > 48:
                    xs.append(x)
                    ys.append(y)
        if xs:
            pad = max(12, min(w, h) // 20)
            box = (max(0, min(xs) - pad), max(0, min(ys) - pad), min(w, max(xs) + pad), min(h, max(ys) + pad))
            if (box[2] - box[0]) * (box[3] - box[1]) > w * h * 0.85:
                box = None
    crop = im.crop(box) if box else im
    out = io.BytesIO()
    crop.save(out, "PNG")
    return out.getvalue()


def faulty_pages(notes: list[str] | None) -> list[int]:
    """Page numbers named in repair notes. Empty means the whole deck."""
    found = []
    for n in notes or []:
        for m in re.finditer(r"page\s+(\d+)", str(n), re.I):
            i = int(m.group(1))
            if i not in found:
                found.append(i)
        if re.search(r"worst", str(n), re.I):
            m = re.search(r"(\d+)", str(n))
            if m and int(m.group(1)) not in found:
                found.append(int(m.group(1)))
    return found


def compare_pages(sample_pngs: list[bytes], render_pngs: list[bytes], see: Callable | None = None,
                  budget: int = 12) -> dict:
    """One number for a whole deck: mean of per-page scores, plus the worst page. Vision is optional and bounded."""
    n = min(len(sample_pngs), len(render_pngs))
    if n == 0:
        return skipped("no sample page picture to compare")
    pages = []
    left = budget if see is not None else 0
    for i in range(n):
        if see is not None and left > 0:
            pages.append(judge(sample_pngs[i], render_pngs[i], see))
            left -= 1
        else:
            pages.append(score(sample_pngs[i], render_pngs[i]))
    scores = [p["score"] for p in pages if p.get("score") is not None]
    if not scores:
        return skipped("no page could be scored")
    worst = min(range(len(scores)), key=lambda i: scores[i])
    extra = abs(len(sample_pngs) - len(render_pngs))
    mean = sum(scores) / len(scores)
    if extra:
        mean *= len(scores) / (len(scores) + extra)
    notes = []
    layout = []
    for i, p in enumerate(pages):
        for d in (p.get("notes") or p.get("differences") or [])[:4]:
            notes.append(f"page {i + 1}: {d}")
        faults = list(p.get("layout") or [])
        q = quality(render_pngs[i], struct=S.page(render_pngs[i]) if i < len(render_pngs) else None)
        own = quality(sample_pngs[i], struct=S.page(sample_pngs[i])).get("fails") or [] if q.get("fails") else []
        for f in q.get("fails") or []:
            if f not in faults and f not in own:            # the sample's own look is no fault of the page made from it
                faults.append(f)
        if faults:
            layout.append({"n": i + 1, "fails": faults})
            notes.extend(f"page {i + 1}: {f}" for f in faults if f"page {i + 1}: {f}" not in notes)
    vision = "model" if any(p.get("vision") == "model" for p in pages) else (
        "failed" if any(p.get("vision") == "failed" for p in pages) else
        ("skipped" if all(p.get("vision") in (None, "skipped") for p in pages) else "local"))
    fails = sum(1 for p in pages if p.get("vision") == "failed")
    return {"score": round(mean, 1), "pages": [{"n": i + 1, "score": p.get("score"), "parts": p.get("parts"),
                                                "vision": p.get("vision")} for i, p in enumerate(pages)],
            "worst": worst + 1, "n": n, "vision": vision, "vision_fails": fails, "notes": notes[:16],
            "layout": layout, "ok": not layout,
            "why": pages[0].get("why") if vision in ("skipped", "failed") else None}


def judge(sample_png: bytes, render_png: bytes, see: Callable | None) -> dict:
    """Local score always. A vision model names leftover gaps. Without one, `vision` is skipped."""
    fid = score(sample_png, render_png)
    if see is None:
        return {**fid, "vision": "skipped", "why": "no vision model", "notes": repair_notes(fid)}
    try:
        from . import jsonfix
        prompt = (
            "Two pictures of the same slide: the sample, then the rebuild. "
            "List only visible differences of layout, colour, type, charts or tables. "
            "JSON only: {\"gaps\": [\"one short line\"]}. Empty list when they match."
        )
        raw = see(prompt, [sample_png, render_png])
        gaps = jsonfix.json_from(raw).get("gaps") or []
        fid["notes"] = [str(g)[:200] for g in gaps if str(g).strip()][:12]
        fid["vision"] = "model"
        return fid
    except Exception as e:
        fid["vision"] = "failed"
        fid["why"] = f"vision model failed: {type(e).__name__}: {str(e)[:200]}"
        fid["notes"] = repair_notes(fid)
        return fid


def _proved_n(payload: dict) -> tuple:
    """Filled table cells and charts in a write payload. Higher is a better proved deck.

    Sentence-only rows count as one cell, not a filled table.
    """
    tables = charts = series = 0
    for p in (payload or {}).get("pages") or []:
        slots = p.get("slots") if isinstance(p.get("slots"), dict) else {}
        for v in slots.values():
            if isinstance(v, list):
                tables += sum(
                    1 for r in v if isinstance(r, dict) and not r.get("keep")
                    for c in (r.get("c") if isinstance(r.get("c"), list) else [])
                    if str(c or "").strip()
                )
            elif isinstance(v, dict):
                ch = v.get("chart") if isinstance(v.get("chart"), dict) else v
                if isinstance(ch, dict) and (ch.get("series") or ch.get("values")):
                    charts += 1
                    series += len(ch.get("series") or []) or (1 if ch.get("values") else 0)
    return (tables, charts, series)


def _keep_round(best, sc, proved, series_n, old_sc, old_p, old_series) -> bool:
    """Keep this round unless it lost chart series, emptied a proved deck, or is a worse look.

    A higher visual score wins among non-empty rounds. When the score does not improve, keep the
    new round only if it proved more (and never replace a higher score with a lower one).
    """
    if best is None:
        return True
    if old_series >= 2 and series_n < old_series:
        return False
    empty, had = proved[0] == 0 and proved[1] == 0, old_p[0] > 0 or old_p[1] > 0
    if empty and had:
        return False
    if sc is not None and old_sc >= 0:
        if sc > old_sc:
            return True
        if sc < old_sc:
            return False
        return proved > old_p
    return proved > old_p


def repair_loop(sample_pngs: list[bytes], write_and_render: Callable, see: Callable | None = None,
                rounds: int = ROUNDS, target: float = TARGET, budget: int = 12) -> dict:
    """Render, score every page, send gaps back, keep the better proved result.

    `write_and_render(notes) -> {pngs, payload}`. `payload` is whatever the caller needs to keep (pptx, report).
    """
    best, history, notes = None, [], []
    for rnd in range(1, max(1, rounds) + 1):
        row = {"round": rnd}
        try:
            got = write_and_render(notes)
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:160]}"
            history.append(row)
            notes = [f"The last rebuild failed ({row['error']}). Try again."]
            continue
        pngs = list(got.get("pngs") or [])
        fid = compare_pages(sample_pngs, pngs, see, budget)
        row["fidelity"] = {"score": fid.get("score"), "vision": fid.get("vision"), "n": fid.get("n"), "worst": fid.get("worst")}
        history.append(row)
        sc = fid.get("score")
        payload = got.get("payload") if isinstance(got.get("payload"), dict) else got
        proved = _proved_n(payload if isinstance(payload, dict) else {})
        old_p = _proved_n(best.get("payload") if best and isinstance(best.get("payload"), dict) else (best or {}))
        old_sc = (best["fidelity"].get("score") or -1) if best else -1
        series_n, old_series = proved[2], old_p[2]
        if _keep_round(best, sc, proved, series_n, old_sc, old_p, old_series):
            best = {**got, "fidelity": fid, "round": rnd}
        if sc is not None and sc >= target and proved >= old_p:
            break
        notes = repair_notes(fid)
        if fid.get("worst"):
            notes.append(f"page {fid['worst']} is the worst page: look at its picture and fix only its failing slots")
        if not notes:
            break
    if best is None:
        return {"ok": False, "history": history, "fidelity": skipped("no rebuild round produced a file")}
    return {"ok": True, "history": history, **best}


# ------------------------------------------------------------------ parts

def _geom(a: dict, b: dict) -> float:
    scores = [_set_iou(a.get("charts"), b.get("charts")),
              _set_iou(a.get("tables"), b.get("tables")),
              _set_iou(a.get("regions"), b.get("regions")),
              _text_place(a.get("texts") or [], b.get("texts") or [])]
    got = [s for s in scores if s is not None]
    return 100.0 * (sum(got) / len(got) if got else 0.7)


def _set_iou(a, b) -> float | None:
    a, b = a or [], b or []
    if not a and not b:
        return None
    if not a or not b:
        return 0.0
    used = set()
    hit = 0.0
    for x in a:
        best, j = 0.0, -1
        for i, y in enumerate(b):
            if i in used:
                continue
            v = S._over(x["box"], y["box"])
            if v > best:
                best, j = v, i
        if j >= 0:
            used.add(j)
            hit += best
    return hit / max(len(a), len(b))


def _text_place(a: list, b: list) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    used, hit = set(), 0.0
    for x in a:
        t = (x.get("text") or "").strip()[:40]
        best = 0.0
        for i, y in enumerate(b):
            if i in used:
                continue
            if t and t == (y.get("text") or "").strip()[:40]:
                best = max(best, 0.5 + 0.5 * S._over(x["box"], y["box"]))
                used.add(i)
                break
            best = max(best, S._over(x["box"], y["box"]) * 0.4)
        hit += best
    return hit / max(len(a), len(b))


def _palette(a: dict, b: dict) -> float:
    pa = [p["hex"] for p in (a.get("palette") or [])[:5]]
    pb = [p["hex"] for p in (b.get("palette") or [])[:5]]
    if not pa and not pb:
        return 100.0
    if not pa or not pb:
        return 40.0
    d = []
    for x in pa:
        d.append(min(_hex_dist(x, y) for y in pb))
    mean = sum(d) / len(d)
    return max(0.0, 100.0 * math_exp(-mean / 45))


def math_exp(x: float) -> float:
    import math
    return math.exp(x)


def _hex_dist(a: str, b: str) -> float:
    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    try:
        x, y = rgb(a), rgb(b)
    except ValueError:
        return 80.0
    return ((x[0] - y[0]) ** 2 + (x[1] - y[1]) ** 2 + (x[2] - y[2]) ** 2) ** 0.5


def _printed_over(texts: list[dict]) -> bool:
    from . import same_see as S
    box = lambda t: t.get("box") or [0, 0, 0, 0]      # noqa: E731
    return any(S._over(box(a), box(b)) > 0.35 for k, a in enumerate(texts) for b in texts[k + 1:])


def layout_faults(sample: dict, render: dict) -> list[str]:
    """Empty title region, a sample region that lost its words, or overlapping text on the rebuild."""
    out = []
    st = [t for t in (sample.get("texts") or []) if str(t.get("text") or "").strip()]
    rt = [t for t in (render.get("texts") or []) if str(t.get("text") or "").strip()]
    size = sample.get("size") or render.get("size") or [1920, 1080]
    W, H = float(size[0] or 1920), float(size[1] or 1080)
    sw = float((sample.get("size") or [W, H])[0] or W)
    sh = float((sample.get("size") or [W, H])[1] or H)
    rw = float((render.get("size") or [W, H])[0] or W)
    rh = float((render.get("size") or [W, H])[1] or H)
    titles = [t for t in st if float(t.get("size") or 0) >= 18 and (t.get("box") or [0, 0, 0, 0])[1] < 0.32 * sh]
    if not titles and st:
        titles = sorted(st, key=lambda t: -float(t.get("size") or 0))[:1]
    else:
        titles = sorted(titles, key=lambda t: -float(t.get("size") or 0))[:1]
    if titles:
        band = [t for t in rt if float(t.get("size") or 0) >= 18 and (t.get("box") or [0, 0, 0, 0])[1] < 0.32 * rh]
        if not band and not _title_on_page(titles[0], rt, sw, sh, rw, rh):
            out.append("missing_title")
            out.append("empty_region")
    for r in (sample.get("regions") or [])[:12]:
        rb = r.get("box") or [0, 0, 0, 0]
        if (rb[2] - rb[0]) * (rb[3] - rb[1]) < 0.04 * W * H:
            continue
        had = any(_frac_over(tb.get("box") or [0, 0, 0, 0], rb) > 0.2 for tb in st)
        now = any(_frac_over(tb.get("box") or [0, 0, 0, 0], rb) > 0.2 for tb in rt)
        if had and not now:
            out.append("empty_region")
            break
    if _printed_over(rt) and not _printed_over(st):         # a reading that finds the same in the sample itself says nothing about the new page
        out.append("overlap")
    return list(dict.fromkeys(out + style_faults(sample, render)))


def _chart_colours(ch: dict) -> list[str]:
    if ch.get("colours"):
        return [str(c) for c in ch["colours"]]
    return [str(s.get("color") or "") for s in (ch.get("series") or []) if isinstance(s, dict)]


def _luma(h: str) -> float:
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _as_hex(h: str) -> str:
    h = (h or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", h):
        return h
    if re.fullmatch(r"[0-9A-Fa-f]{6}", h):
        return "#" + h
    return ""


def _fill_apart(a: str, b: str) -> bool:
    """True when the rebuild fill is missing or not the sample header's colour."""
    a, b = (a or "").strip(), (b or "").strip()
    if not a:
        return False
    if not b:
        return True
    if a.lower() == b.lower():
        return False
    ha, hb = _as_hex(a), _as_hex(b)
    if ha and hb:
        if _hex_dist(ha, hb) > 40:
            return True
        return (_luma(ha) < 128) != (_luma(hb) < 128)
    return True


def _series_count(ch: dict) -> int:
    n = ch.get("n")
    if isinstance(n, int) and not isinstance(n, bool) and n > 0:
        return n
    cols = _chart_colours(ch)
    if cols:
        return len(cols)
    ser = ch.get("series")
    return len(ser) if isinstance(ser, list) else 0


def style_faults(sample: dict, render: dict) -> list[str]:
    """Fail when two series share a colour, a header lost its fill, a footer/mark was dropped, or table type shrank more than 15%."""
    out = []
    had = [t for t in (sample.get("footers") or []) if str(t).strip()]
    now = {str(t).strip() for t in (render.get("footers") or []) if str(t).strip()}
    if had and (not now or any(MARK.search(t) and t not in now for t in had)):
        out.append("footer")
    for ch in render.get("charts") or []:
        cols = [c.lower() for c in _chart_colours(ch) if c]
        if len(cols) >= 2 and len(set(cols)) < len(cols):
            out.append("shared_series_colour")
            break
    for a, b in zip(sample.get("charts") or [], render.get("charts") or []):
        if _series_count(a) >= 2 and _series_count(b) < 2:
            out.append("series_collapse")
            break
    for a, b in zip(sample.get("tables") or [], render.get("tables") or []):
        had = [x for x in (a.get("header_fill") or []) if x]
        now = [x for x in (b.get("header_fill") or []) if x]
        if had and (not now or any(_fill_apart(h, n) for h, n in zip(had, now + [""] * len(had)))):
            out.append("header_fill")
            break
    for a, b in zip(sample.get("tables") or [], render.get("tables") or []):
        ss = [float(x) for x in (a.get("sizes") or []) if x]
        rs = [float(x) for x in (b.get("sizes") or []) if x]
        if ss and rs and min(rs) < min(ss) * 0.85:
            out.append("table_type")
            break
    return out


def look_of(blob: bytes) -> dict:
    """Native chart colours, header fills, table sizes and footer marks from a PPTX."""
    from pptx import Presentation
    from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL
    prs = Presentation(io.BytesIO(blob))
    charts, tables, footers = [], [], []
    a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    c_ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"

    def series_hex(s) -> str:
        sp = s._element.find(c_ns + "spPr")
        if sp is None:
            return ""
        rgb = sp.find(f".//{a_ns}srgbClr")
        return ("#" + rgb.get("val").upper()) if rgb is not None and rgb.get("val") else ""

    def cell_fill(c) -> str:
        try:
            f = c.fill
            if f.type is None:
                return ""
            if f.type != MSO_FILL.SOLID:
                return "filled"
            cf = f.fore_color
            if cf.type == MSO_COLOR_TYPE.RGB:
                return "#" + str(cf.rgb).upper()
            if cf.type == MSO_COLOR_TYPE.SCHEME:
                return "scheme:" + str(cf.theme_color)
            return "filled"
        except Exception:
            return ""

    def cell_size(c) -> float:
        try:
            for p in c.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.size:
                        return float(r.font.size.pt)
        except Exception:
            return 0.0
        return 0.0

    for sl in prs.slides:
        H = float(prs.slide_height)
        for sh in sl.shapes:
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                t = (sh.text_frame.text or "").strip()
                if t and (MARK.search(t) or sh.top + sh.height > H * 0.88):
                    footers.append(t[:80])
            if getattr(sh, "has_chart", False) and sh.has_chart:
                try:
                    cols = [series_hex(s) for s in sh.chart.plots[0].series]
                except Exception:
                    cols = []
                if cols:
                    charts.append({"colours": cols, "n": len(cols)})
            if getattr(sh, "has_table", False) and sh.has_table:
                t = sh.table
                fills = [cell_fill(c) for c in t.rows[0].cells]
                sizes = [sz for r in t.rows for c in r.cells if (sz := cell_size(c))]
                tables.append({"header_fill": fills, "sizes": sizes})
    return {"charts": charts, "tables": tables, "footers": footers}


def _geom_diff(a: dict, b: dict) -> list[str]:
    out = []
    if len(a.get("charts") or []) != len(b.get("charts") or []):
        out.append(f"charts {len(a.get('charts') or [])} vs {len(b.get('charts') or [])}")
    if len(a.get("tables") or []) != len(b.get("tables") or []):
        out.append(f"tables {len(a.get('tables') or [])} vs {len(b.get('tables') or [])}")
    return out


def _fold_title(s: str) -> str:
    """Letters and digits only, so case and punctuation do not hide a title that is on the page."""
    return " ".join(re.findall(r"[a-z0-9\u3400-\u9fff]+", (s or "").lower()))


def _title_on_page(t: dict, rt: list, sw: float, sh: float, rw: float, rh: float) -> bool:
    """True when the rebuild still has this title: the words, or a box on the same share of the page.

    New content will not keep the sample's words. Prefer a title-sized box in the top band;
    this is the fallback when OCR splits a heading into small boxes.
    """
    want = _fold_title(str(t.get("text") or ""))
    blob = _fold_title(" ".join(str(r.get("text") or "") for r in rt))
    if want and want in blob:
        return True
    parts = [p for p in want.split() if len(p) > 2]
    if parts and all(p in blob for p in parts):
        return True
    sb = _norm_box(t.get("box") or [0, 0, 0, 0], sw, sh)
    for r in rt:
        if _frac_over(sb, _norm_box(r.get("box") or [0, 0, 0, 0], rw, rh)) > 0.12:
            return True
    return False


def _norm_box(box, w: float, h: float) -> list[float]:
    w, h = max(w, 1e-6), max(h, 1e-6)
    return [box[0] / w, box[1] / h, box[2] / w, box[3] / h]


def _frac_over(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    area = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    return w * h / area if w > 0 and h > 0 else 0.0


def _same_layer(a: dict, b: dict) -> bool:
    """Two content boxes on the same layer: two texts, or two charts. A shape under text is not overlap."""
    keys = ("text", "chart", "table", "image")
    ak = next((k for k in keys if a.get(k)), None)
    bk = next((k for k in keys if b.get(k)), None)
    return bool(ak and ak == bk)
