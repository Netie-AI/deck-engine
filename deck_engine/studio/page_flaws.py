"""Flaws a reader sees at once on a finished PPTX page and that no rule about words finds, read from the file itself, so no picture and no model is needed.

mark    signs of a text format (**, ==, {{ }}) printed as words
faint   words that can hardly be told from the fill of their own box or cell
stacked letters drawn on each other, because of the spacing the file itself asks for
hollow  a column of a table that is empty in half of its rows or more

What a sample already does (its own colours, its own spacing) is its look: pass its flaws as `own`. An empty column is not: a sample leaves one to be filled in."""
from __future__ import annotations

import io
import re

from ..util import contrast
from . import learn as L
from .deck_like import A, _all

MARK = re.compile(r"\*\*|==|\{\{|\}\}|^#{1,4} |^```")
FAINT = 2.0                                                 # under this ratio dark words sit on a dark fill; a pale grey on white is about 2.3


def _words(body) -> list[tuple[object, str]]:
    return [(p, t) for p in body.findall(A + "p") if (t := "".join(r.text or "" for r in p.iter(A + "t"))).strip()]


def _stacked(p, body) -> str:
    """Letters closer than their own width, or lines closer than their own height."""
    for r in p.iter(A + "rPr"):
        z, gap = int(r.get("sz") or 1800), int(r.get("spc") or 0)
        if gap < -.2 * z:
            return f"letters pulled together by {-gap / 100:g} pt"
        pts = p.find(f"{A}pPr/{A}lnSpc/{A}spcPts")
        many = len(body.findall(A + "p")) > 1 or p.find(A + "br") is not None
        if pts is not None and many and int(pts.get("val")) < .8 * z:
            return f"lines {int(pts.get('val')) / 100:g} pt apart for letters of {z / 100:g} pt"
    pct = p.find(f"{A}pPr/{A}lnSpc/{A}spcPct")
    return "lines closer than their own height" if pct is not None and int(pct.get("val")) < 65000 and len(body.findall(A + "p")) > 1 else ""


def flaws(blob: bytes, own: set | None = None) -> list[dict]:
    """[{"page", "kind", "words", "why", "key"}]. own: the keys of the flaws of the sample."""
    from pptx import Presentation
    out: list[dict] = []
    ctx: dict = {"themes": {}}

    def add(page: int, kind: str, words: str, why: str, key) -> None:
        if (kind, key) not in (own or ()):
            out.append({"page": page, "kind": kind, "words": words.strip()[:40], "why": why, "key": (kind, key)})

    def read(page: int, body, fill: str | None, ink: str | None) -> None:
        for p, t in _words(body):
            if m := MARK.search(t):
                add(page, "mark", t, f"\"{m[0].strip()}\" is printed as words", m[0].strip())
            if why := _stacked(p, body):
                add(page, "stacked", t, why, why)
            for r in p.findall(A + "r") if fill else []:
                pr = r.find(A + "rPr")
                if not (r.findtext(A + "t") or "").strip() or pr is not None and pr.find(A + "highlight") is not None:
                    continue
                own_ink = pr.find(A + "solidFill") if pr is not None else None
                c = L.resolve(L._clr_of(own_ink), ctx) if own_ink is not None else ink
                if c and contrast(c, fill) < FAINT:
                    add(page, "faint", t, f"words in {c} on {fill} cannot be read", (c, fill))
                    break

    prs = Presentation(io.BytesIO(blob))
    sw = float(prs.slide_width or 12192000)
    sh_h = float(prs.slide_height or 6858000)
    for n, sl in enumerate(prs.slides, 1):
        L._slide_ctx(ctx, sl)
        tboxes: list[tuple[float, float, float, float, str, bool]] = []
        for sh, _ in _all(sl.shapes):
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = [[c for c in r.cells] for r in sh.table.rows]
                for r in rows:
                    for c in r:
                        if not c.is_spanned:
                            pr = c._tc.find(A + "tcPr")
                            f = pr.find(A + "solidFill") if pr is not None else None
                            read(n, c._tc.find(A + "txBody"), L.resolve(L._clr_of(f), ctx) if f is not None else None, None)
                for k, col in enumerate(sh.table.columns):
                    cw = float(col.width or 0) / sw
                    if 0 < cw < 0.05 and any(r[k].text.strip() for r in rows if k < len(r)):
                        add(n, "narrow_col", rows[0][k].text if k < len(rows[0]) else f"col {k}",
                            f"table column {k + 1} width {cw:.3f} is below 0.05 floor", ("table_col", k))
                for k, top in enumerate(rows[0] if len(rows) > 2 else []):
                    body = [r[k] for r in rows[1:] if not r[k].is_spanned]
                    bare = sum(not c.text.strip() for c in body)
                    if len(body) > 1 and bare * 2 >= len(body):
                        add(n, "hollow", top.text, f"the column \"{top.text.strip()[:20]}\" is empty in {bare} of {len(body)} rows", k)
            elif getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                pr = sh._element.find(L.P_ + "spPr")
                f = pr.find(A + "solidFill") if pr is not None else None
                clear = pr is not None and any(pr.find(A + k) is not None for k in ("noFill", "gradFill", "blipFill", "pattFill"))
                fill = L.resolve(L._clr_of(f), ctx) if f is not None else None if clear else L.resolve(L._style_ref(sh, "fillRef"), ctx)
                see_through = f is not None and any(int(q.get("val", 0)) < 60000 for q in f.iter(A + "alpha"))
                read(n, sh.text_frame._txBody, None if see_through else fill, L.resolve(L._style_ref(sh, "fontRef"), ctx))
                txt = (sh.text_frame.text or "").strip()
                if txt and sh.width and sh.height:
                    w_frac = float(sh.width) / sw
                    h_frac = float(sh.height) / sh_h
                    if w_frac < 0.055 and len(txt) >= 6 and h_frac <= 0.6:
                        add(n, "narrow_col", txt, f"text box width {w_frac:.3f} is below 0.055 floor", round(w_frac, 3))
                    if (w_frac * h_frac) < 0.65:
                        tboxes.append((float(sh.left or 0) / sw, float(sh.top or 0) / sh_h, w_frac, h_frac, txt, sh.shape_type == 1))
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                from ..critic import _unit_family
                fams: set[str] = set()
                try:
                    for ser in sh.chart.series:
                        if fam := _unit_family(ser.name):
                            fams.add(fam)
                    for pl in sh.chart.plots:
                        for cat in getattr(pl, "categories", ()) or ():
                            if fam := _unit_family(str(cat)):
                                fams.add(fam)
                except Exception:
                    fams = set()
                if "percent" in fams and "currency" in fams:
                    add(n, "mixed_units", "chart", "chart axis mixes percent and currency units", "percent+currency")
        for idx, (ax, ay, aw, ah, ta, a_shape) in enumerate(tboxes):
            for bx, by, bw, bh, tb, b_shape in tboxes[idx + 1:]:
                iw = min(ax + aw, bx + bw) - max(ax, bx)
                ih = min(ay + ah, by + bh) - max(ay, by)
                if iw > 0 and ih > 0:
                    area_a, area_b = aw * ah, bw * bh
                    share = (iw * ih) / max(1e-9, min(area_a, area_b))
                    encloses = ((ax <= bx + 0.005 and ay <= by + 0.005 and ax + aw >= bx + bw - 0.005 and ay + ah >= by + bh - 0.005)
                                or (bx <= ax + 0.005 and by <= ay + 0.005 and bx + bw >= ax + aw - 0.005 and by + bh >= ay + ah - 0.005))
                    outer_is_shape = a_shape if (aw * ah) >= (bw * bh) else b_shape
                    # A filled auto-shape is a card or lane. Text fully inside it is not text printed on text.
                    container = encloses and outer_is_shape
                    if share > 0.08 and not container:
                        add(n, "overlap", f"{ta[:16]} / {tb[:16]}", f"text boxes overlap by {share:.0%}", (round(ax, 2), round(ay, 2), round(bx, 2), round(by, 2)))
        # A card title that is a cut-off copy of the body under it is printed twice.
        for i, (ax, ay, aw, ah, ta, _a_shape) in enumerate(tboxes):
            a = " ".join(ta.split())
            if len(a) < 8 or a[-1] in "。.!！?？;；:：":
                continue
            for j, (bx, by, bw, bh, tb, _b_shape) in enumerate(tboxes):
                if i == j:
                    continue
                b = " ".join(tb.split())
                if len(b) < len(a) + 4 or not b.startswith(a):
                    continue
                same_col = min(ax + aw, bx + bw) - max(ax, bx) > 0.5 * min(aw, bw)
                stacked = by >= ay + ah - 0.02 or ay >= by + bh - 0.02 or (ay <= by <= ay + ah)
                if same_col and stacked:
                    add(n, "repeated_card_text", a[:24], "card title is a truncated copy of the text under it", (round(ax, 2), round(ay, 2)))
                    break
    return out


def own_of(sample: bytes) -> set:
    return {f["key"] for f in flaws(sample) if f["kind"] != "hollow"}
