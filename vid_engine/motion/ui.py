"""Faithful Netie product UI plates used as the 'screen' inside 3D motion primitives.

Recreates the engine's live Netie cutaway (header mark, workspace, status pill, tagged rows)
plus a few extra plates (prompt bar, worker list, report) so explode/implode/carousel shots
show real product chrome rather than vendor UI. All copy is sample/dramatised; no emails,
URLs, keys or vendor names.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from . import geom

NETIE_ORANGE = (244, 162, 97)
NETIE_INK = (248, 250, 252)
NETIE_MUTED = (203, 213, 225)
NETIE_BG = (12, 18, 30)
NETIE_HDR = (17, 25, 42)
NETIE_CARD = (21, 30, 48)
NETIE_LINE = (46, 60, 90)
NETIE_OK = (52, 211, 153)
PALETTE = [(56, 189, 248), (251, 191, 36), (52, 211, 153), (244, 162, 97)]

DEFAULT_ROWS = (
    {"tag": "EXTRACT", "title": "Invoice fields pulled", "detail": "Date, amount, vendor, tax"},
    {"tag": "LEDGER", "title": "18 rows matched", "detail": "October desk ledger reconciled"},
    {"tag": "REPORT", "title": "Weekly pack queued", "detail": "Approved by the desk owner"},
)

WORKERS = (
    {"tag": "WORKER", "title": "Inbox worker", "detail": "Reading new files as they land"},
    {"tag": "WORKER", "title": "Ledger worker", "detail": "Matching amounts to the book"},
    {"tag": "WORKER", "title": "Report worker", "detail": "Drafting the weekly pack"},
)


def _fonts(ui_w: int):
    s = max(12, int(ui_w * 0.028))
    return (
        geom.load_font(int(s * 1.05), bold=True),
        geom.load_font(int(s * 1.10), bold=True),
        geom.load_font(int(s * 0.82), bold=False),
        geom.load_font(int(s * 0.70), bold=True),
    )


def _n_mark(dr: ImageDraw.ImageDraw, x: int, y: int, s: int = 36) -> None:
    dr.rounded_rectangle([(x, y), (x + s, y + s)], radius=max(4, s // 5), fill=NETIE_ORANGE)
    pad = max(3, s // 6)
    dr.line(
        [(x + pad, y + s - pad), (x + pad, y + pad), (x + s - pad, y + s - pad), (x + s - pad, y + pad)],
        fill=NETIE_BG, width=max(2, s // 9),
    )


def paint_netie_screen(kind: str = "ledger", w: int = 840, h: int = 540, t: float = 0.8,
                       workspace: str = "Back office", status: str = "Desk clear") -> Image.Image:
    """Paint one Netie UI plate. `kind` is ledger | workers | report | extract | prompt | review."""
    kind = (kind or "ledger").lower()
    if kind == "prompt":
        return paint_prompt_bar(w, max(72, int(h * 0.22)), t=t)
    im = Image.new("RGBA", (w, h), (*NETIE_BG, 255))
    dr = ImageDraw.Draw(im)
    f_hdr, f_ttl, f_dtl, f_tag = _fonts(w)

    dr.rectangle([(0, 0), (w, int(h * 0.122))], fill=(*NETIE_HDR, 255))
    mark_s = max(22, int(h * 0.072))
    _n_mark(dr, int(w * 0.026), int(h * 0.026), mark_s)
    nx = int(w * 0.026) + mark_s + 12
    dr.text((nx, int(h * 0.034)), "Netie", fill=NETIE_INK, font=f_hdr)
    ws = str(workspace or "Back office")
    wx = nx + int(w * 0.14)
    wy0, wy1 = int(h * 0.028), int(h * 0.092)
    if wy1 > wy0 + 2:
        dr.rounded_rectangle([(wx, wy0), (wx + int(w * 0.28), wy1)], radius=8, fill=(255, 252, 245, 255))
        dr.text((wx + 8, int(h * 0.038)), ws, fill=(0, 0, 0), font=f_tag)
    pill = (w - int(w * 0.28), int(h * 0.032), w - int(w * 0.026), int(h * 0.090))
    dr.rounded_rectangle(pill, radius=14, fill=(255, 252, 245, 255), outline=(*NETIE_OK, 190), width=2)
    dr.text((pill[0] + 10, pill[1] + 6), status, fill=(0, 0, 0), font=f_tag)

    if kind in ("report", "kpi"):
        _paint_report(dr, w, h, f_ttl, f_dtl, f_tag, t)
    elif kind in ("extract", "inbox"):
        _paint_extract(dr, w, h, f_ttl, f_dtl, f_tag, t)
    elif kind == "review":
        _paint_review(dr, w, h, f_ttl, f_dtl, f_tag, t)
    else:
        rows = WORKERS if kind == "workers" else DEFAULT_ROWS
        _paint_rows(dr, w, h, rows, f_ttl, f_dtl, f_tag, t)

    return im


def _paint_rows(dr, w, h, rows, f_ttl, f_dtl, f_tag, t: float) -> None:
    top = int(h * 0.16)
    gap = int(h * 0.022)
    rh = int((h - top - int(h * 0.04) - gap * 2) / 3)
    for idx, r_obj in enumerate(rows[:3]):
        appear = 0.06 + idx * 0.16
        alpha = min(1.0, max(0.0, (t - appear) / 0.18))
        if alpha <= 0.02:
            continue
        a_i = int(round(alpha * 255))
        y0 = top + idx * (rh + gap) + int(round((1.0 - alpha) * 10))
        col = PALETTE[idx % len(PALETTE)]
        tag_s = str(r_obj.get("tag") or "ITEM")
        dr.rounded_rectangle([(int(w * 0.026), y0), (w - int(w * 0.026), y0 + rh)],
                             radius=13, fill=(*NETIE_CARD, a_i), outline=(*NETIE_LINE, a_i), width=2)
        tw = int(len(tag_s) * (w * 0.012) + w * 0.028)
        dr.rounded_rectangle([(int(w * 0.046), y0 + int(rh * 0.12)),
                              (int(w * 0.046) + tw, y0 + int(rh * 0.34))],
                             radius=6, fill=(*col, int(0.22 * a_i)))
        dr.text((int(w * 0.056), y0 + int(rh * 0.15)), tag_s, fill=(*col, a_i), font=f_tag)
        dr.text((int(w * 0.046), y0 + int(rh * 0.40)), str(r_obj.get("title") or ""), fill=(*NETIE_INK, a_i), font=f_ttl)
        y1 = y0 + max(6, rh)
        chip_y = min(y0 + max(2, int(rh * 0.64)), y1 - 4)
        if y1 > chip_y + 2:
            dr.rounded_rectangle([(int(w * 0.046), chip_y), (w - int(w * 0.046), y1)],
                                 radius=4, fill=(255, 246, 232, a_i))
            dr.text((int(w * 0.056), chip_y), str(r_obj.get("detail") or ""), fill=(17, 24, 39, a_i), font=f_dtl)
        cx0 = w - int(w * 0.086)
        cy0 = y0 + int(rh * 0.36)
        dr.ellipse([(cx0, cy0), (cx0 + int(h * 0.058), cy0 + int(h * 0.058))],
                   fill=(16, 185, 129, int(0.22 * a_i)), outline=(*NETIE_OK, a_i), width=2)


def _paint_report(dr, w, h, f_ttl, f_dtl, f_tag, t: float) -> None:
    dr.text((int(w * 0.046), int(h * 0.18)), "Weekly desk pack", fill=NETIE_INK, font=f_ttl)
    dr.text((int(w * 0.046), int(h * 0.28)), "Hours returned to the same desk", fill=NETIE_INK, font=f_dtl)
    bars = (0.42, 0.61, 0.78, 0.93, 1.0)
    labels = ("Mon", "Tue", "Wed", "Thu", "Fri")
    base_y = int(h * 0.86)
    max_h = int(h * 0.42)
    bw = int(w * 0.10)
    gap = int(w * 0.04)
    x0 = int(w * 0.10)
    reveal = min(1.0, max(0.0, t / 0.9))
    for i, (b, lab) in enumerate(zip(bars, labels)):
        bh = int(max_h * b * reveal)
        x = x0 + i * (bw + gap)
        dr.rounded_rectangle([(x, base_y - bh), (x + bw, base_y)], radius=6, fill=(*NETIE_ORANGE, 230))
        dr.text((x, base_y + 8), lab, fill=NETIE_INK, font=f_tag)
    n = int(round(18 * reveal))
    cx0, cy0 = int(w * 0.58), int(h * 0.36)
    cx1, cy1 = w - int(w * 0.046), int(h * 0.64)
    if cy1 > cy0 + 4 and cx1 > cx0 + 4:
        dr.rounded_rectangle([(cx0, cy0), (cx1, cy1)], radius=8, fill=(255, 246, 232, 255))
        dr.text((int(w * 0.62), int(h * 0.40)), f"{n} files", fill=(17, 24, 39), font=f_ttl)
        dr.text((int(w * 0.62), int(h * 0.52)), "cleared this week", fill=(17, 24, 39), font=f_dtl)
    else:
        dr.text((int(w * 0.62), int(h * 0.40)), f"{n} files", fill=NETIE_INK, font=f_ttl)


def _paint_extract(dr, w, h, f_ttl, f_dtl, f_tag, t: float) -> None:
    fields = (
        ("Date", "12 Oct 2026"),
        ("Amount", "1,240.00"),
        ("Tax", "6%"),
        ("Desk", "Back office"),
    )
    dr.text((int(w * 0.046), int(h * 0.17)), "Extracted fields", fill=NETIE_INK, font=f_ttl)
    for i, (k, v) in enumerate(fields):
        appear = 0.10 + i * 0.12
        if t < appear:
            continue
        y = int(h * 0.30) + i * int(h * 0.15)
        rh = int(h * 0.12)
        dr.rounded_rectangle([(int(w * 0.046), y), (w - int(w * 0.046), y + rh)],
                             radius=10, fill=(*NETIE_CARD, 255), outline=(*NETIE_LINE, 255), width=1)
        ky0, ky1 = y + int(rh * 0.18), y + int(rh * 0.82)
        if ky1 > ky0 + 2:
            dr.rounded_rectangle([(int(w * 0.06), ky0), (int(w * 0.28), ky1)],
                                 radius=5, fill=(255, 252, 245, 255))
            dr.rounded_rectangle([(int(w * 0.32), ky0), (w - int(w * 0.06), ky1)],
                                 radius=5, fill=(255, 252, 245, 255))
        dr.text((int(w * 0.07), y + int(h * 0.03)), k, fill=(0, 0, 0), font=f_tag)
        dr.text((int(w * 0.34), y + int(h * 0.03)), v, fill=(0, 0, 0), font=f_dtl)


def _paint_review(dr, w, h, f_ttl, f_dtl, f_tag, t: float) -> None:
    dr.text((int(w * 0.046), int(h * 0.17)), "Job review", fill=NETIE_INK, font=f_ttl)
    notes = (
        ("Skill", "Field extract held"),
        ("Notes", "Amounts match the book"),
        ("State", "Ready to send"),
    )
    for i, (k, v) in enumerate(notes):
        y = int(h * 0.32) + i * int(h * 0.18)
        alpha = min(1.0, max(0.0, (t - 0.08 * i) / 0.2))
        a = int(alpha * 255)
        rh = int(h * 0.15)
        dr.rounded_rectangle([(int(w * 0.046), y), (w - int(w * 0.046), y + rh)],
                             radius=12, fill=(*NETIE_CARD, a), outline=(*NETIE_LINE, a), width=1)
        ky0, ky1 = y + int(rh * 0.18), y + int(rh * 0.82)
        if ky1 > ky0 + 2:
            dr.rounded_rectangle([(int(w * 0.06), ky0), (int(w * 0.26), ky1)],
                                 radius=5, fill=(255, 252, 245, a))
            dr.rounded_rectangle([(int(w * 0.30), ky0), (w - int(w * 0.06), ky1)],
                                 radius=5, fill=(255, 252, 245, a))
        dr.text((int(w * 0.07), y + int(h * 0.04)), k, fill=(0, 0, 0, a), font=f_tag)
        dr.text((int(w * 0.32), y + int(h * 0.04)), v, fill=(0, 0, 0, a), font=f_dtl)


def paint_prompt_bar(w: int = 720, h: int = 88, t: float = 1.0, text: str = "Run this ledger from my files") -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([1, 1, w - 2, h - 2], radius=h // 2, fill=(28, 22, 18, 235), outline=(244, 162, 97, 160), width=2)
    font = geom.load_font(max(14, int(h * 0.32)), bold=False)
    n = max(1, int(len(text) * min(1.0, t / 0.85)))
    shown = text[:n]
    dr.text((int(h * 0.42), int(h * 0.28)), shown, fill=NETIE_INK, font=font)
    if t < 0.92:
        cx = int(h * 0.42) + font.getlength(shown)
        dr.rectangle([(cx + 4, int(h * 0.28)), (cx + 8, int(h * 0.70))], fill=(*NETIE_ORANGE, 220))
    return im


def paint_device_bezel(screen: Image.Image, kind: str = "laptop") -> Image.Image:
    """Wrap a UI plate in a flat laptop or phone bezel (zero-swim cutaway look)."""
    sw, sh = screen.size
    if kind == "phone":
        pad, top, bot, r = 10, 28, 28, 28
    else:
        pad, top, bot, r = 12, 18, 22, 16
    w = sw + pad * 2
    h = sh + top + bot
    im = Image.new("RGBA", (w, h + (18 if kind != "phone" else 0)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=(30, 41, 59, 255), outline=(71, 85, 105, 255), width=2)
    im.paste(screen, (pad, top))
    if kind != "phone":
        chin_w = int(w * 1.08)
        chin = Image.new("RGBA", (chin_w, 16), (0, 0, 0, 0))
        ImageDraw.Draw(chin).rounded_rectangle([0, 0, chin_w - 1, 15], radius=8, fill=(51, 65, 85, 255))
        im.paste(chin, ((w - chin_w) // 2, h - 2), chin)
    return im


@lru_cache(maxsize=96)
def cached_screen(kind: str, w: int, h: int, seed: int = 7, t_key: int = 12) -> Image.Image:
    t = max(0.08, min(1.0, t_key / 12.0))
    return paint_netie_screen(kind, w, h, t=t, workspace="Back office", status="Desk clear")
