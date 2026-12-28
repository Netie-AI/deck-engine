"""Panorama ("全景图"): the one-page dense architecture sheet of solution and delivery reviews.

Solid name blocks run down the left; beside each, a panel holds one of three things:

    cells   a matrix of figures: one column per area, one row per measure, every cell the same size
    lanes   layers that people feed: role cards on the left, an arrow into each lane, chips on a grid
    zones   groups side by side (ours, the customer's), each with columns of outlined chips

    {"type": "diagram", "diagram": "panorama", "bands": [
      {"label": "Activities\\n&\\nroles", "kind": "cells", "cols": [
          {"head": "Delivery", "hot": true, "cells": [{"value": "310", "unit": "", "text": "activities"}]}]},
      {"label": "Flow", "kind": "lanes", "caption": "One entry point", "roles": [{"title": "Engineer", "text": "==know-how=="}],
          "lanes": [{"head": "Skill (==rider==)", "sub": "what to do", "items": ["Plan", "Run"], "tone": "blue"}]},
      {"label": "Data", "kind": "zones", "zones": [{"side": "Own", "more": true, "cols": [
          {"head": "Contract", "items": ["CRM"]}, {"head": "Sales + finance", "items": [["ERP", "Bills"]]}]}]}]}

The arithmetic is the point. Every padding comes from one unit U and every gap is a whole number of units; peers share
one size; one type size per role over the whole page, the largest at which every text of that role fits its box and
never under 14px. A page too full for that is refused by `fit` (the height it still needs), never squeezed: the
render then overflows and governance fails it. Boxes and text only, so PowerPoint gets native shapes.
"""
from __future__ import annotations

from .arch import _box
from .util import mix, on_color, plain, rich, text_width

U = 8                     # px on the 1920 page; every gap and padding below is a multiple of it
GAP = 2 * U               # between bands, and between a name block and its panel
PAD = 2 * U               # inside a panel, all four sides
GUT = 1.5 * U             # between peers
MIN = 14
KINDS = ("cells", "lanes", "zones")
START = {"label": 34, "head": 24, "value": 38, "text": 20, "chip": 20, "sub": 17, "title": 22}


def _lines(t) -> list[str]:
    return [x for x in str(t or "").split("\n") if x.strip()]


def _wide(t, px, bold=True) -> float:
    return max((text_width(x, px, bold) for x in _lines(t)), default=0.0)


def _span(c) -> int:
    """A zone column whose name covers more than one chip column ("Sales + finance" over two systems)."""
    return max(1, max((len(t) if isinstance(t, list) else 1 for t in c.get("items") or []), default=1))


def _row(t) -> list:
    return t if isinstance(t, list) else [t]


def _fit(px, texts, bold=True) -> int:
    """The largest size up to px at which every (text, room) fits on its own lines."""
    for t, room in texts:
        w = _wide(t, 100, bold)
        if w:
            px = min(px, room / w * 100)
    return max(MIN, int(px))


def check(b, p) -> list[str]:
    bands = b.get("bands")
    if not isinstance(bands, list) or not 1 <= len(bands) <= 5:
        return [f"{p}.bands: a panorama has 1 to 5 bands"]
    errs = []
    for i, bd in enumerate(bands):
        q = f"{p}.bands[{i}]"
        if not isinstance(bd, dict) or bd.get("kind") not in KINDS:
            errs.append(f"{q}.kind: one of {KINDS}")
            continue
        if not str(bd.get("label") or "").strip():
            errs.append(f"{q}.label: each band needs a name")
        key, most = {"cells": ("cols", 10), "lanes": ("lanes", 5), "zones": ("zones", 3)}[bd["kind"]]
        got = bd.get(key)
        if not isinstance(got, list) or not 1 <= len(got) <= most or not all(isinstance(x, dict) for x in got):
            errs.append(f"{q}.{key}: 1 to {most} objects")
            continue
        if bd["kind"] == "cells":
            n = {len(c.get("cells") or []) for c in got}
            if len(n) != 1 or not 1 <= max(n) <= 4 or not all(isinstance(x, dict) for c in got for x in c.get("cells") or []):
                errs.append(f"{q}.cols: every column has the same 1 to 4 cells; an unknown figure is written as unknown, not left out")
        elif bd["kind"] == "zones" and not all(isinstance(z.get("cols"), list) and z["cols"] and all(isinstance(c, dict) for c in z["cols"]) for z in got):
            errs.append(f"{q}.zones: each zone needs cols [{{head, items}}]")
        elif bd["kind"] == "lanes" and not all(isinstance(x.get("items") or [], list) for x in got):
            errs.append(f"{q}.lanes: items is a list")
    return errs


def _plan(spec, w) -> dict:
    """Widths and type sizes. No height here: sizes come from the widths, heights follow from the sizes."""
    bands = [b for b in spec["bands"] if isinstance(b, dict)]
    lw = round(0.095 * w / U) * U
    pw = w - lw - GAP
    inner = pw - 2 * PAD
    fits: dict[str, list] = {k: [] for k in START}
    geo = []
    for b in bands:
        fits["label"].append((b["label"], lw - 2 * PAD))
        if b["kind"] == "cells":
            n = len(b["cols"])
            cw = (inner - GUT * (n - 1)) / n
            for c in b["cols"]:
                fits["head"].append((c.get("head"), cw))
                for x in c.get("cells") or []:
                    fits["value"].append((f"{x.get('value', '')}{x.get('unit', '')}", cw - 2 * U))
                    fits["text"].append((x.get("text"), cw - 2 * U))
            geo.append({"cw": cw, "rows": len(b["cols"][0]["cells"])})
        elif b["kind"] == "lanes":
            roles = [r for r in b.get("roles") or [] if isinstance(r, dict)]
            rw = round(pw * 0.165 / U) * U if roles else 0
            arrow = 5 * U if roles else 0
            lane_w = pw - rw - arrow
            hw = round(pw * 0.185 / U) * U
            grid = max([len(x.get("items") or []) for x in b["lanes"]] + [1])
            room = lane_w - 2 * PAD - hw - GUT
            most = (room - GUT * (max(grid, 3) - 1)) / max(grid, 3) * 1.35      # a lane of two chips does not stretch them across
            for r in roles:
                fits["title"].append((r.get("title"), rw - 4 * U))
                fits["text"].append((r.get("text"), rw - 4 * U))
            for x in b["lanes"]:
                fits["head"].append((x.get("head"), hw))
                fits["sub"].append((x.get("sub"), hw))
                its = x.get("items") or []
                for t in its:
                    fits["chip"].append((t, min(most, (room - GUT * (len(its) - 1)) / len(its)) - 2 * U))
            geo.append({"rw": rw, "arrow": arrow, "lane_w": lane_w, "hw": hw, "room": room, "most": most, "roles": roles,
                        "lines": max([len(_lines(t)) for x in b["lanes"] for t in x.get("items") or []] + [1])})
        else:
            zs = b["zones"]
            side = 5 * U
            dots = 4 * U
            weight = [sum(_span(c) for c in z["cols"]) for z in zs]
            free = pw - GAP * (len(zs) - 1) - sum(2 * PAD + (side if z.get("side") else 0) + (dots if z.get("more") else 0) + GUT * (n - 1) for z, n in zip(zs, weight))
            cw = free / sum(weight)              # one chip width across all zones, so the page keeps one pitch
            for z in zs:
                for c in z["cols"]:
                    fits["head"].append((c.get("head"), cw * _span(c) + GUT * (_span(c) - 1)))
                    for t in c.get("items") or []:
                        fits["chip"] += [(x, cw - 2 * U) for x in _row(t)]
            geo.append({"cw": cw, "side": side, "dots": dots, "rows": max(len(c.get("items") or []) for z in zs for c in z["cols"])})
    px = {k: _fit(START[k], v, bold=k not in ("sub",)) for k, v in fits.items()}
    px["value"] = max(px["value"], px["text"] + 4)
    px["sub"] = min(px["sub"], px["head"])
    needs = []
    for b, g in zip(bands, geo):
        head = px["head"] * 1.35
        if b["kind"] == "cells":
            cell = px["value"] * 1.2 + px["text"] * 1.35 + 2 * U
            h = 2 * PAD + head + U + g["rows"] * cell + GUT * (g["rows"] - 1)
        elif b["kind"] == "lanes":
            lane = max(max(len(_lines(x.get("head"))) for x in b["lanes"]) * head + px["sub"] * 1.35, g["lines"] * px["chip"] * 1.3 + 1.5 * U) + 1.5 * U
            role = sum(len(_lines(r.get("title"))) * px["title"] * 1.3 + len(_lines(r.get("text"))) * px["text"] * 1.35 + 2 * U + GUT for r in g["roles"]) + 2 * PAD
            h = max(role, lane * len(b["lanes"]) + U * (len(b["lanes"]) - 1)) + (head if b.get("caption") else 0)
        else:
            chip = px["chip"] * 1.35 + 1.5 * U
            h = 2 * PAD + head + U + g["rows"] * chip + GUT * (g["rows"] - 1)
        needs.append(max(h, len(_lines(b["label"])) * px["label"] * 1.3 + 2 * U))
    return {"bands": bands, "geo": geo, "px": px, "lw": lw, "pw": pw, "needs": needs}


def need(spec, w) -> float:
    p = _plan(spec, w)
    return sum(p["needs"]) + GAP * (len(p["bands"]) - 1)


def fit(spec, w, h) -> float:
    """Height still missing at this size: 0 when the page holds."""
    return max(0.0, need(spec, w) - h)


def _text(x, y, w, h, px, color, inner, bold=True, bg=None, lh=1.3):
    return _box(x, y, w, h, f"display:flex;align-items:center;justify-content:center;text-align:center;font-size:{px}px;line-height:{lh};"
                f"font-weight:{700 if bold else 400};color:{color};white-space:nowrap", f"<div>{inner}</div>", text=True, bg=bg)


def render(spec, w, h, st) -> str:
    p = _plan(spec, w)
    px, lw, pw, bands = p["px"], p["lw"], p["pw"], p["bands"]
    acc, ink, muted = st.c["accent"], st.c["ink"], st.c["muted"]
    panel, edge = st.c.get("card", "#F5F5F6"), st.c.get("card_line", "#E2E2E6")
    face, chip_line = st.c["paper"], mix(ink, st.c["paper"], 0.35)
    blue, grey = mix("#2F6AAE", st.c["paper"], 0.72), mix(muted, st.c["paper"], 0.78)
    spare = h - need(spec, w)
    grow = max(0.0, spare) / max(1, sum(p["needs"]))      # spare height is shared out, a short page never squeezes
    out, y, px0 = [], 0.0, lw + GAP
    hot = lambda v: acc if v else ink                                              # noqa: E731
    for b, g, nh in zip(bands, p["geo"], p["needs"]):
        bh = nh * (1 + grow)
        out.append(_box(0, y, lw, bh, f"background:{acc}"))
        out.append(_text(PAD / 2, y + U, lw - PAD, bh - 2 * U, px["label"], on_color(acc), rich(b["label"]), bg=acc))
        head = px["head"] * 1.35
        if b["kind"] == "cells":
            out.append(_box(px0, y, pw, bh, f"background:{panel};border:1px solid {edge}"))
            ch = (bh - 2 * PAD - head - U - GUT * (g["rows"] - 1)) / g["rows"]
            for i, c in enumerate(b["cols"]):
                x = px0 + PAD + i * (g["cw"] + GUT)
                out.append(_text(x, y + PAD, g["cw"], head, px["head"], hot(c.get("hot")), rich(c.get("head"))))
                for r, it in enumerate(c["cells"]):
                    cy = y + PAD + head + U + r * (ch + GUT)
                    out.append(_box(x, cy, g["cw"], ch, f"background:{face};border:1px solid {edge}"))
                    vh, th = px["value"] * 1.2, px["text"] * 1.35 if it.get("text") else 0
                    top = cy + (ch - vh - th) / 2
                    out.append(_text(x + U, top, g["cw"] - 2 * U, vh, px["value"], hot(it.get("hot", c.get("hot"))), rich(f"{it.get('value', '')}{it.get('unit', '')}"), lh=1.15))
                    if th:
                        out.append(_text(x + U, top + vh, g["cw"] - 2 * U, th, px["text"], ink, rich(it["text"]), bold=False))
        elif b["kind"] == "lanes":
            cap = head if b.get("caption") else 0
            lx = px0 + g["rw"] + g["arrow"]
            if cap:
                out.append(_text(lx + PAD + g["hw"] + GUT, y, g["room"], cap, px["head"], acc, rich(b["caption"])))
            n = len(b["lanes"])
            lh = (bh - cap - U * (n - 1)) / n
            if g["roles"]:
                m = len(g["roles"])
                out.append(_box(px0, y, g["rw"], bh, f"background:{panel};border:1px solid {edge}"))
                want = [len(_lines(r.get("title"))) * px["title"] * 1.3 + len(_lines(r.get("text"))) * px["text"] * 1.35 + 2 * U for r in g["roles"]]
                more = (bh - 2 * PAD - GUT * (m - 1) - sum(want)) / m
                ry = y + PAD
                for r, rh in zip(g["roles"], want):
                    rh += more
                    out.append(_box(px0 + PAD, ry, g["rw"] - 2 * PAD, rh, f"background:{face};border:2px solid {chip_line};border-radius:{2 * U}px"))
                    a = len(_lines(r.get("title"))) * px["title"] * 1.3
                    t = len(_lines(r.get("text"))) * px["text"] * 1.35
                    top = ry + (rh - a - t) / 2
                    out.append(_text(px0 + PAD + U, top, g["rw"] - 2 * PAD - 2 * U, a, px["title"], ink, rich(r.get("title"))))
                    if t:
                        out.append(_text(px0 + PAD + U, top + a, g["rw"] - 2 * PAD - 2 * U, t, px["text"], ink, rich(r.get("text")), bold=False, lh=1.35))
                    ry += rh + GUT
            for i, ln in enumerate(b["lanes"]):
                ly = y + cap + i * (lh + U)
                if g["roles"]:           # a native pentagon pointing into the lane it feeds
                    ah = min(5 * U, lh - 2 * U)
                    aw, tip = g["arrow"] - 1.5 * U, 1.5 * U
                    pts = f"0 0,calc(100% - {tip}px) 0,100% 50%,calc(100% - {tip}px) 100%,0 100%"
                    out.append(f'<div data-x="box" data-shape="pentagon" data-tip="{tip}" style="position:absolute;left:{px0 + g["rw"] + 0.75 * U:.1f}px;'
                               f'top:{ly + (lh - ah) / 2:.1f}px;width:{aw:.1f}px;height:{ah:.1f}px;background:{mix(muted, face, 0.6)};clip-path:polygon({pts})"></div>')
                out.append(_box(lx, ly, g["lane_w"], lh, f"background:{panel};border:1px solid {edge}"))
                s = px["sub"] * 1.35 if ln.get("sub") else 0
                hh = max(1, len(_lines(ln.get("head")))) * head
                top = ly + (lh - hh - s) / 2
                out.append(_text(lx + PAD, top, g["hw"], hh, px["head"], ink, rich(ln.get("head"))))
                if s:
                    out.append(_text(lx + PAD, top + hh, g["hw"], s, px["sub"], muted, rich(ln["sub"]), bold=False))
                its = ln.get("items") or []
                if its:
                    fill = {"blue": blue, "accent": acc, "plain": face}.get(ln.get("tone"), grey)
                    cw = min(g["most"], (g["room"] - GUT * (len(its) - 1)) / len(its))
                    gut = GUT if cw < g["most"] else (g["room"] - cw * len(its)) / (len(its) + 1)
                    cx = lx + PAD + g["hw"] + GUT + (0 if cw < g["most"] else gut)
                    chh = min(g["lines"] * px["chip"] * 1.3 + 2 * U, lh - 1.5 * U)
                    for t in its:
                        out.append(_text(cx, ly + (lh - chh) / 2, cw, chh, px["chip"], on_color(fill) if ln.get("tone") == "accent" else ink, rich(t), bold=False, bg=fill)
                                   .replace("position:absolute;", f"position:absolute;background:{fill};", 1))
                        cx += cw + gut
        else:
            zx = px0
            chh = (bh - 2 * PAD - head - U - GUT * (g["rows"] - 1)) / g["rows"]
            chh_in = min(chh, px["chip"] * 1.35 + 3 * U)
            for z in b["zones"]:
                s = g["side"] if z.get("side") else 0
                n = sum(_span(c) for c in z["cols"])
                zw = 2 * PAD + s + (g["dots"] if z.get("more") else 0) + n * g["cw"] + GUT * (n - 1)
                out.append(_box(zx, y, zw, bh, f"background:{panel};border:1px solid {edge}"))
                if s:
                    name = plain(z["side"])
                    up = "<br>".join(name) if len(name) <= 5 and not name.isascii() else rich(name)
                    out.append(_text(zx + PAD - U, y + PAD, s, bh - 2 * PAD, px["head"], acc, up))
                x = zx + PAD + s
                for c in z["cols"]:
                    k = _span(c)
                    out.append(_text(x, y + PAD, k * g["cw"] + GUT * (k - 1), head, px["head"], ink, rich(c.get("head"))))
                    for r, row in enumerate(c.get("items") or []):
                        cy = y + PAD + head + U + r * (chh + GUT) + (chh - chh_in) / 2
                        for i, t in enumerate(_row(row)):
                            if t:
                                out.append(_text(x + i * (g["cw"] + GUT), cy, g["cw"], chh_in, px["chip"], ink, rich(t), bold=False, bg=face)
                                           .replace("position:absolute;", f"position:absolute;background:{face};border:2px solid {chip_line};border-radius:{U}px;box-sizing:border-box;", 1))
                    x += k * (g["cw"] + GUT)
                if z.get("more"):
                    out.append(_text(x - GUT, y + PAD, g["dots"] + GUT, bh - 2 * PAD, px["head"], ink, "..."))
                zx += zw + GAP
        y += bh + GAP
    return f'<div class="diagram dg-panorama" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
