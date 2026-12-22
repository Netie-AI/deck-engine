"""Layered architecture diagram ("arch"): the solution and delivery decks' signature page.

Bands (application / platform / service ...) run top to bottom, each with a bold label on the
left and a dashed or tinted frame. Inside a band, groups sit side by side: a see-through tinted
box with a title and coloured chips. Groups and chips can carry numbered step markers (red
circles) that a legend or the step list beside the diagram explains. An optional side rail
spans every band (storage, operations, security). Every box and label is a native shape and
text box in PPTX; the see-through fills keep their alpha.

    {"type": "diagram", "diagram": "arch",
     "bands": [{"label": "Platform", "style": "dashed|tint|plain", "groups": [
         {"title": "API gateway", "chips": ["Auth", {"text": "Routing", "n": 3, "tone": "accent"}],
          "tone": "accent2", "n": 2, "w": 2, "note": "one line under the chips"}]}],
     "side": {"title": "Storage", "items": ["Image registry", "Model store"], "tone": "accent2"},
     "legend": [{"n": 1, "text": "Request path"}, {"text": "Ops path", "tone": "accent2", "dash": true}]}

Measured on 905 slides of real decks: see-through zones mostly at 7% (faint wash), 20-30%
(tinted group) and 50-60% (strong chip) alpha; hairlines 0.75pt; dashed band frames.
"""
from __future__ import annotations

import math

from .util import esc, hex_rgb, on_color, rich, text_width

TONES = ("accent", "accent2", "good", "bad", "warn", "neutral", "ink", "blue", "green", "teal", "purple", "orange")
# Zone colours of engineering pages (light-blue zones, green or blue chips), measured on real
# solution decks; each passes 4.5:1 with white text. Pack colours stay for accent and status.
ZONE = {"blue": "#2F6AAE", "green": "#2A7A4E", "teal": "#1D7A7E", "purple": "#5E50A8", "orange": "#B45A12"}


def _tone(t, st, default="blue"):
    t = t if t in TONES else default
    return ZONE.get(t) or st.c.get(t) or st.c["accent"]


def _rgba(hx, a):
    r, g, b = hex_rgb(hx)
    return f"rgba({r},{g},{b},{a:.3f})"


def _box(x, y, w, h, style, inner="", text=False, bg=None):
    mark = "text" if text else "box"
    b = f' data-bg="{bg}"' if bg else ""
    return (f'<div data-x="{mark}"{b} style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;width:{w:.1f}px;'
            f'height:{h:.1f}px;{style}">{inner}</div>')


def _chip(c):
    return {"text": c} if isinstance(c, str) else dict(c)


def _pack(chips, px, width, gap):
    """Chips in a tidy grid: equal widths, as many columns as the widest chip allows."""
    if not chips:
        return []
    widest = min(width, max(text_width(c["text"], px, True) + 26 + (px * 1.6 + 12 if c.get("n") is not None else 0) for c in chips))
    cols = max(1, min(len(chips), int((width + gap) // (widest + gap))))
    rows_n = math.ceil(len(chips) / cols)
    cols = math.ceil(len(chips) / rows_n)                 # balance: 5 chips in 2 rows go 3 + 2
    cw = (width - gap * (cols - 1)) / cols if cols > 1 else widest
    cw = min(cw, max(widest, width * 0.5)) if cols == 1 else cw
    return [[(c, cw) for c in chips[i:i + cols]] for i in range(0, len(chips), cols)]


# Spacing levels: the roomy default, then two tighter ones the render falls back to when the column is
# short (chip padding, gap between chip rows, band padding, title gap, gap between bands, group top
# padding, chip font step down; the chip font never goes under 14px).
TIGHT = ({"cp": 12, "rg": 8, "bp": 28, "tg": 12, "gap": 12.0, "top": 8, "dpx": 0},
         {"cp": 8, "rg": 6, "bp": 20, "tg": 8, "gap": 10.0, "top": 6, "dpx": 0},
         {"cp": 5, "rg": 4, "bp": 14, "tg": 6, "gap": 8.0, "top": 4, "dpx": 1})


def need(spec, w, st) -> float:
    """Height the diagram wants at width w (used by the block's min height)."""
    return _plan(spec, w, 10_000, st)["need"]


def _plan(spec, w, h, st, q=0):
    T = TIGHT[q]
    bands = [b for b in spec.get("bands", []) if isinstance(b, dict)]
    side = spec.get("side") if isinstance(spec.get("side"), dict) else None
    legend = [x for x in spec.get("legend", []) if isinstance(x, dict)]
    lab_px = st.t["h3"] + 2
    gt_px = st.t["body"] - 1
    chip_px = max(14, st.t["small"] - 1 - T["dpx"])
    labels = [str(b.get("label", "")) for b in bands]
    lw = 0.0
    if any(labels):
        # a short label stays on one line; a long one wraps at about four characters a line
        lw = min(max(text_width(l, lab_px, True) for l in labels) + 30, max(150.0, w * 0.13))
        # a word cannot wrap: the column holds the longest one ("Management" ran 23px out of its box)
        lw = max(lw, min(w * 0.2, max(text_width(word, lab_px, True) for l in labels for word in (l.split() or [""]) if word.isascii() or len(l) < 5) + 34)) \
            if any(word.isascii() or len(l) < 5 for l in labels for word in l.split()) else lw
    sw = w * 0.15 if side else 0.0
    gap = T["gap"]
    leg_h = (chip_px + 18) if legend else 0.0
    inner_w = w - lw - (sw + gap if side else 0)
    plans, need_h = [], 0.0
    for b in bands:
        groups = [g for g in b.get("groups", []) if isinstance(g, dict)]
        if not groups:
            plans.append({"groups": [], "h": 60.0})
            need_h += 60 + gap
            continue
        weights = [float(g.get("w") or max(1.0, math.sqrt(len(g.get("chips") or [])))) for g in groups]
        avail = inner_w - 28 - gap * (len(groups) - 1)
        gws = [avail * wt / sum(weights) for wt in weights]
        want = [text_width(str(g.get("title") or ""), gt_px, True) + 26 for g in groups]
        short = sum(max(0.0, n - gw) for n, gw in zip(want, gws))
        spare = sum(max(0.0, gw - n) for n, gw in zip(want, gws))
        if short and spare > 0:        # a long title takes width from the groups that have some to give
            give = min(1.0, short / spare)
            gain = min(1.0, spare / short)
            gws = [gw + (n - gw) * gain if n > gw else gw - (gw - n) * give for n, gw in zip(want, gws)]
        tallest = 0.0
        gp = []
        for g, gw in zip(groups, gws):
            chips = [_chip(c) for c in g.get("chips") or []]
            rows = _pack(chips, chip_px, gw - 24, 8)
            chip_h = chip_px * 1.35 + T["cp"]
            hh = (gt_px * 1.35 + T["tg"] if g.get("title") else 6) + len(rows) * (chip_h + T["rg"]) + 10
            if g.get("note"):
                hh += chip_px * 1.4 + 4
            tallest = max(tallest, hh)
            gp.append({"g": g, "w": gw, "rows": rows, "chip_h": chip_h})
        bh = tallest + T["bp"]
        plans.append({"groups": gp, "h": bh})
        need_h += bh + gap
    need_h = need_h - gap + (leg_h + 8 if legend else 0)
    return {"bands": bands, "plans": plans, "side": side, "legend": legend, "lw": lw, "sw": sw, "gap": gap,
            "lab_px": lab_px, "gt_px": gt_px, "chip_px": chip_px, "leg_h": leg_h, "need": need_h, "T": T}


def _deep(hx):
    """The tone darkened for text on its own light tint (keeps 4.5:1 on a 14-16% wash)."""
    r, g, b = hex_rgb(hx)
    return "#{:02X}{:02X}{:02X}".format(int(r * .62), int(g * .62), int(b * .62))


def _badge(x, y, d, n, col):
    """Step number inside a solid chip: a white disc with the number in the chip colour."""
    return _box(x, y, d, d, f"border-radius:50%;background:#FFFFFF;color:{col};display:flex;align-items:center;justify-content:center;"
                f"font-weight:800;font-size:{max(14, round(d * 0.66))}px;line-height:1;font-family:var(--f-num)",
                esc(n), text=True, bg="#FFFFFF")


def _marker(x, y, n, st, d=30):
    """A numbered step marker: a solid accent circle with a white ring and a white number."""
    col = st.c["accent"]
    return _box(x - d / 2, y - d / 2, d, d,
                f"border-radius:50%;background:{col};color:{on_color(col)};display:flex;align-items:center;justify-content:center;"
                f"border:2px solid #FFFFFF;font-weight:700;font-size:{max(14, round(d * 0.55))}px;line-height:1;font-family:var(--f-num)",
                esc(n), text=True, bg=col)


def render(spec, w, h, st) -> str:
    p = _plan(spec, w, h, st)
    for q in (1, 2):                      # a short column tightens the spacing before anything overflows
        if p["need"] <= h:
            break
        p = _plan(spec, w, h, st, q)
    T = p["T"]
    bands, plans, gap = p["bands"], p["plans"], p["gap"]
    out = []
    body_h = h - (p["leg_h"] + 8 if p["legend"] else 0)
    total = sum(pl["h"] for pl in plans) + gap * max(len(plans) - 1, 0)
    k = max(1.0, body_h / total) if total else 1.0          # spare height goes to the bands, never squeezes them
    acc, acc2, ink = st.c["accent"], st.c.get("accent2") or st.c["accent"], st.c["ink"]
    left_w = w - (p["sw"] + gap if p["side"] else 0)
    y = 0.0
    markers = []
    band_ys = []
    has_n = any(isinstance(c, dict) and c.get("n") is not None
                for b in bands for g in b.get("groups", []) if isinstance(g, dict) for c in g.get("chips") or [])
    for b, pl in zip(bands, plans):
        bh = pl["h"] * k
        style = b.get("style", "dashed")
        tone = _tone(b.get("tone"), st, "accent")
        if style == "dashed":
            frame = f"border:2px dashed {_rgba(tone, .55)};background:{_rgba(tone, .03)};border-radius:2px"
        elif style == "tint":
            frame = f"background:{_rgba(tone, .07)};border:1px solid {_rgba(tone, .18)};border-radius:6px"
        else:
            frame = f"border:1px solid {st.c['line']};border-radius:6px"
        out.append(_box(0, y, left_w, bh, frame))
        band_ys.append((y, bh))
        if p["lw"]:
            out.append(_box(14, y + 10, p["lw"] - 20, bh - 20,
                            f"display:flex;align-items:center;font-weight:800;color:{tone};font-size:{p['lab_px']}px;line-height:1.2",
                            rich(b.get("label", "")), text=True))
        x = p["lw"] + 14
        for gi, g in enumerate(pl["groups"]):
            gd, gw = g["g"], g["w"]
            gt = _tone(gd.get("tone"), st, "blue")
            gy, gh = y + T["bp"] / 2, bh - T["bp"]
            out.append(_box(x, gy, gw, gh, f"background:{_rgba(gt, .14)};border-radius:6px;border:1px solid {_rgba(gt, .22)}"))
            cy = gy + T["top"]
            if gd.get("title"):
                fit = min(1.0, (gw - 18) / max(1.0, text_width(str(gd["title"]), p["gt_px"], True)))
                t_px = max(14, int(p["gt_px"] * fit))          # still too long: a smaller title, never a cut one
                out.append(_box(x + 8, cy, gw - 16, p["gt_px"] * 1.35 + 4,
                                f"text-align:center;font-weight:700;color:{ink};font-size:{t_px}px;line-height:{p['gt_px'] * 1.3 / t_px:.2f};white-space:nowrap;overflow:hidden",
                                rich(gd["title"]), text=True))
                cy += p["gt_px"] * 1.35 + T["tg"] - 2
            rows_h = len(g["rows"]) * (g["chip_h"] + T["rg"]) - T["rg"]
            note_h = (p["chip_px"] * 1.4 + 4) if gd.get("note") else 0
            # chips sit in the middle of the room left under the title
            room = gy + gh - T["top"] - note_h - cy
            cy += max(0.0, (room - rows_h) / 2)
            for row in g["rows"]:
                rw = sum(cw for _, cw in row) + 8 * (len(row) - 1)
                cx = x + (gw - rw) / 2
                for c, cw in row:
                    ct = _tone(c.get("tone") or gd.get("chip_tone"), st, "green")
                    numbered = c.get("n") is not None
                    if numbered:
                        ct = _tone(c.get("tone"), st, "accent")
                    # when some chips carry step numbers, those are the point: they go solid accent and
                    # the rest go light, so the colour itself says "new" or "this phase"
                    soft = c.get("soft", gd.get("soft", has_n and not numbered))
                    bgc = _rgba(ct, .14) if soft else ct
                    fg = _deep(ct) if soft else on_color(ct)
                    d = max(22.0, g["chip_h"] - 8)
                    pad = f"padding:0 8px 0 {d + 12:.0f}px;" if numbered else "padding:0 8px;"
                    out.append(_box(cx, cy, cw, g["chip_h"],
                                    f"background:{bgc};color:{fg};border-radius:4px;display:flex;align-items:center;justify-content:center;"
                                    f"font-size:{p['chip_px']}px;font-weight:{600 if soft else 700};line-height:1.2;text-align:center;{pad}"
                                    + (f"border:1px solid {_rgba(ct, .35)};" if soft else ""),
                                    rich(c["text"]), text=True, bg=None if soft else bgc))
                    if numbered:
                        out.append(_badge(cx + 4, cy + (g["chip_h"] - d) / 2, d, c["n"], ct))
                    cx += cw + 8
                cy += g["chip_h"] + T["rg"]
            if gd.get("note"):
                out.append(_box(x + 8, gy + gh - 6 - note_h, gw - 16, note_h,
                                f"text-align:center;color:{st.c['muted']};font-size:{max(14, p['chip_px'] - 1)}px;line-height:1.35",
                                rich(gd["note"]), text=True))
            if gd.get("n") is not None:
                markers.append((x + 19, gy + 19, gd["n"], 28))
            x += gw + gap
        y += bh + gap
    if p["side"]:
        sd = p["side"]
        tone = _tone(sd.get("tone"), st, "blue")
        sx, sh = left_w + gap, y - gap
        out.append(_box(sx, 0, p["sw"], sh, f"background:{_rgba(tone, .08)};border:1px solid {_rgba(tone, .25)};border-radius:6px"))
        ty = 12.0
        if sd.get("title"):
            out.append(_box(sx + 8, ty, p["sw"] - 16, p["gt_px"] * 1.4,
                            f"text-align:center;font-weight:700;color:{tone};font-size:{p['gt_px']}px;line-height:1.3", rich(sd["title"]), text=True))
            ty += p["gt_px"] * 1.4 + 10
        items = [_chip(c) for c in sd.get("items", [])]
        if items:
            n_px = p["chip_px"] - 1
            if len(items) == len(band_ys):
                # one item per band: each sits level with its band, so the rail reads across
                slots = [(by + 6, bh - 12) for by, bh in band_ys]
                slots[0] = (max(slots[0][0], ty), slots[0][1] - max(0.0, ty - slots[0][0]))
            else:
                ih = (sh - ty - 12 - 8 * (len(items) - 1)) / len(items)
                slots = [(ty + i * (ih + 8), ih) for i in range(len(items))]
            deep = _deep(tone)
            for it, (iy, ih) in zip(items, slots):
                note = it.get("note")
                inner = f'<div style="font-weight:700;font-size:{p["gt_px"]}px;line-height:1.25;color:{deep}">{rich(it["text"])}</div>'
                if note:
                    inner += f'<div style="margin-top:4px;font-size:{n_px}px;line-height:1.35;color:{ink}">{rich(note)}</div>'
                out.append(_box(sx + 10, iy, p["sw"] - 20, ih,
                                f"background:{_rgba(tone, .16)};border-left:4px solid {tone};border-radius:3px;display:flex;flex-direction:column;"
                                f"justify-content:center;text-align:center;padding:4px 8px",
                                inner, text=True))
                if it.get("n") is not None:
                    markers.append((sx + 24, iy + 14, it["n"], 24))
    if p["legend"]:
        lx, ly = 0.0, h - p["leg_h"]
        for it in p["legend"]:
            t = str(it.get("text", ""))
            if it.get("n") is not None:
                markers.append((lx + 15, ly + p["leg_h"] / 2, it["n"], 26))
                lx += 34
            else:
                tone = _tone(it.get("tone"), st, "accent")
                out.append(_box(lx, ly + p["leg_h"] / 2 - 1.5, 34, 3,
                                f"border-top:3px {'dashed' if it.get('dash') else 'solid'} {tone}"))
                lx += 44
            tw = text_width(t, max(14, p["chip_px"] - 1)) + 8
            out.append(_box(lx, ly, tw, p["leg_h"], f"display:flex;align-items:center;color:{st.c['muted']};font-size:{max(14, p['chip_px'] - 1)}px;white-space:nowrap",
                            rich(t), text=True))
            lx += tw + 26
    out += [_marker(mx, my, n, st, d) for mx, my, n, d in markers]       # on top of everything
    return f'<div class="diagram dg-arch" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
