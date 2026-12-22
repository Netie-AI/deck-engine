"""Make mine look like this one: read size, layout, colours and where the words sit from a finished poster.

Only the look is taken. Its words, its picture and its logo stay behind: the look is six values from closed lists and one
colour, so nothing of the sample can travel. Rules on pixels plus the local text reader; no model, nothing sent anywhere.
"""
from __future__ import annotations

import colorsys
import math
import re

import numpy as np

from . import check, plan

N = 24                                                       # cells a side
TIME = re.compile(r"^\W*\d{1,2}[:：.]\d{2}")
DIGITS = re.compile(r"^[+\-]?\d[\d,.]*\W?[^\d\W]{0,3}$")


def _hsv(rgb) -> tuple[float, float, float]:
    return colorsys.rgb_to_hsv(*(float(x) / 255 for x in rgb))


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(int(round(float(x))) for x in rgb)


def _main_colours(px: np.ndarray, top: int = 24) -> list[tuple[np.ndarray, float]]:
    """[(colour, share)] of the pixels, close shades counted together."""
    if not len(px):
        return []
    q = (px // 24).astype(np.int32)
    _, inv, cnt = np.unique(q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2], return_inverse=True, return_counts=True)
    order = np.argsort(-cnt)[:top]
    return [(np.median(px[inv == i], axis=0), cnt[i] / len(px)) for i in order]


def look(src) -> dict:
    """{look: {size, layout, palette, accent?, align}, layouts: best first, why: [codes], reader: bool}"""
    im = check._img(src)
    if min(im.size) < 160 or max(im.size) / min(im.size) > 6:
        raise plan.PlanError("this is not a poster: send the whole picture, at least 160 px on its short side")
    ratio = im.width / im.height
    size = min(plan.SIZES, key=lambda k: abs(math.log(plan.SIZES[k]["w"] / plan.SIZES[k]["h"] / ratio)))
    rows, _why = check.read_png(im)
    k = 640 / max(im.size)
    small = im.resize((max(N, round(im.width * k)), max(N, round(im.height * k))))
    a = np.asarray(small)
    H, W = a.shape[:2]
    text = np.zeros((H, W), bool)
    boxes = []
    for b, t, _c in rows or []:
        xs, ys = [p[0] * k for p in b], [p[1] * k for p in b]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        boxes.append((x0 / W, y0 / H, x1 / W, y1 / H, t.strip()))
        text[max(0, int(y0) - 3):int(y1) + 4, max(0, int(x0) - 3):int(x1) + 4] = True
    # a drawn page is a few exact colours over and over; a photo pixel is almost never one of them
    q = (a // 6).astype(np.int32)
    code = q[..., 0] * 4096 + q[..., 1] * 64 + q[..., 2]
    vals, cnt = np.unique(code[~text] if (~text).any() else code, return_counts=True)
    order = np.argsort(-cnt)
    drawn = np.isin(code, vals[order[:8]][cnt[order[:8]] > .012 * code.size])
    photo = np.zeros((N, N))
    known = np.zeros((N, N), bool)
    for i in range(N):
        for j in range(N):
            c = np.s_[i * H // N:(i + 1) * H // N, j * W // N:(j + 1) * W // N]
            free = ~text[c]
            if free.sum() >= 40:
                known[i, j] = True
                photo[i, j] = (~drawn[c])[free].mean()
    photo = photo > .5
    pad = np.pad(photo, 1)                                      # a lone busy cell is an icon or a QR code
    near = sum(np.roll(np.roll(pad, di, 0), dj, 1) for di in (-1, 0, 1) for dj in (-1, 0, 1))[1:-1, 1:-1]
    photo = np.where(known, photo & (near >= 4), near >= 5)
    share = float(photo.mean())
    e = max(2, round(min(H, W) * .012))
    touches = max(float((~drawn[x]).mean()) for x in (np.s_[:e, :], np.s_[-e:, :], np.s_[:, :e], np.s_[:, -e:])) > .3
    why = []

    hs = sorted(((y1 - y0) * H, t, (x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1, t in boxes)[::-1]
    mid = sum(h * y for h, _t, _x, y in hs) / max(1e-6, sum(h for h, *_ in hs)) if hs else .7
    align = "top" if mid < .42 else "bottom"
    times = sum(bool(TIME.match(t)) for *_x, t in boxes)
    centred = bool(hs) and float(np.average([abs(x - .5) for _h, _t, x, _y in hs], weights=[h for h, *_ in hs])) < .06
    cell = photo[np.minimum(np.arange(H) * N // H, N - 1)][:, np.minimum(np.arange(W) * N // W, N - 1)]
    flat = a[~text & ~cell]
    cols = _main_colours(flat if len(flat) > 400 else a.reshape(-1, 3))
    paper = next((c for c, n in cols[:3] if n > .2 and _hsv(c)[1] < .3), cols[0][0])      # a big colour block is not the paper
    # the strongest colour that covers something, off the photo and in the type
    everything = _main_colours(np.concatenate([flat, a[text]]) if share < .7 and (len(flat) or text.any()) else a.reshape(-1, 3), 60)
    vivid = sorted(((s ** .5) * _hsv(c)[1] * min(1, _hsv(c)[2] * 1.4), tuple(c)) for c, s in everything if s > .002 and _hsv(c)[1] > .38 and _hsv(c)[2] > .28)
    accent = vivid[-1][1] if vivid else None
    block = 0.0 if accent is None else float((np.abs(a.astype(np.int16) - np.array(accent)).max(-1) < 14).mean())
    first = re.sub(r"\s", "", hs[0][1]) if hs else ""

    if share > .66:
        order, code_ = ["cover", "split", "frame"], "full picture"
    elif share > .13:
        order, code_ = (["split", "frame", "cover"], "picture and block") if touches else (["frame", "split", "cover"], "framed picture")
    elif times >= 3:
        order, code_ = ["agenda", "notice", "type"], "schedule"
    elif first and DIGITS.match(first) and (len(hs) < 2 or hs[0][0] > 1.5 * hs[1][0]):
        order, code_ = ["figure", "type"], "one figure"
    elif centred and accent is not None:
        order, code_ = ["honour", "type"], "centred"
    elif len(hs) >= 5 and block < .12:
        order, code_ = ["notice", "type"], "formal"
    else:
        order, code_ = ["type", "notice"], "type only"
    why.append(code_)

    h, s, v = _hsv(paper)
    warm = accent is None or not .2 < _hsv(accent)[0] < .9
    if v < .35:
        palette = "night"
    elif s > .55 and (h < .05 or h > .93):
        palette = "festive"
    else:
        ah = _hsv(accent)[0] if accent is not None else None
        palette = "sand" if .05 < h < .17 and .03 < s < .3 and warm else "red" if ah is None or ah < .06 or ah > .9 else "sand" if ah < .2 else "green" if ah < .47 else "blue"
    out = {"size": size, "layout": order[0], "palette": palette, "align": align}
    if accent is not None and palette != "festive":
        out["accent"] = _hex(accent)
    return {"look": out, "layouts": order, "why": why, "reader": rows is not None}
