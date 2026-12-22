"""What decides whether a picture is good enough to carry type, and whether a finished poster may leave.

`art()` scores a picture before any type goes on it. `finished()` judges the file the person gets: the words read back
from the page and again from the pixels (OCR), contrast measured on the pixels behind each line, the QR code decoded.
A check that could not run is reported as `skipped` with the reason. It never counts as passed.
"""
from __future__ import annotations

import difflib
import io
import re
import unicodedata

import numpy as np

from . import plan

LARGE = 2.2         # times the smallest type of the size: from here 3:1 contrast is enough (WCAG large text)


def _img(src):
    from PIL import Image
    im = src if isinstance(src, Image.Image) else Image.open(io.BytesIO(src) if isinstance(src, bytes) else src)
    return im.convert("RGB")


def _lum(a: np.ndarray) -> np.ndarray:
    x = a.astype(np.float32) / 255
    x = np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)
    return x[..., 0] * .2126 + x[..., 1] * .7152 + x[..., 2] * .0722


def contrast(rgb: tuple[int, int, int], lum: np.ndarray) -> float:
    """Contrast of one text colour against the worst twentieth of the pixels behind it."""
    t = float(_lum(np.array([[rgb]], dtype=np.uint8))[0, 0])
    c = np.where(lum > t, (lum + .05) / (t + .05), (t + .05) / (lum + .05))
    return round(float(np.percentile(c, 5)), 2)


# ---------------------------------------------------------------- reading

def read(png: bytes, side: int = 1800) -> tuple[list[tuple[list, str, float]] | None, str]:
    """[(box, text, confidence)] in the picture's own pixels, or (None, why) when there is no reader on this machine."""
    from intake import ocr
    eng, note = ocr.engine()
    if eng is None:
        return None, note
    im = _img(png)
    k = min(1.0, side / max(im.size))
    small = im.resize((round(im.width * k), round(im.height * k))) if k < 1 else im
    try:
        out = eng(np.asarray(small)[:, :, ::-1])
        rows = ocr._boxes(out[0] if isinstance(out, tuple) else out)
    except Exception as e:                      # a reader that breaks is a check that did not run
        return None, f"the reader failed ({type(e).__name__})"
    return [([[x / k, y / k] for x, y in b], t, c) for b, t, c in rows], ""


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(c for c in s if c.isalnum())


def _near(want: str, page: str) -> float:
    """How much of `want` is in `page`, in order, as one run of the page."""
    if not want:
        return 1.0
    if want in page:
        return 1.0
    m = difflib.SequenceMatcher(None, page, want, autojunk=False)
    best, n = 0.0, len(want)
    for blk in sorted(m.get_matching_blocks(), key=lambda b: -b.size)[:4]:
        a = max(0, blk.a - blk.b)
        best = max(best, sum(x.size for x in difflib.SequenceMatcher(None, page[a:a + n + 2], want, autojunk=False).get_matching_blocks()) / n)
    return round(best, 3)


# ---------------------------------------------------------------- a picture, before type

def quiet_map(im) -> np.ndarray:
    """32 x 32 cells of how busy the picture is, 0 calm to 1 busy."""
    g = np.asarray(im.convert("L").resize((256, 256)), dtype=np.float32) / 255
    e = np.abs(np.diff(g, axis=0, prepend=g[:1])) + np.abs(np.diff(g, axis=1, prepend=g[:, :1]))
    return np.clip(e.reshape(32, 8, 32, 8).mean((1, 3)) * 9, 0, 1)


def zone_of(layout: str, align: str = "bottom", wide: bool = False) -> tuple[float, float, float, float] | None:
    """Where the words sit on the picture (x0, y0, x1, y1), or None when they do not sit on it."""
    if layout != "cover":
        return None
    return (0, 0, .7 if wide else 1, .5) if align == "top" else (0, .5, .7 if wide else 1, 1)


def art(src, spec: dict, want_px: tuple[int, int] | None = None, ocr_on: bool = True) -> dict:
    """{score, issues, tone, scrim, align, letters, ...} for one picture. The words are not on it yet."""
    im = _img(src)
    z = plan.SIZES[spec["size"]]
    a = np.asarray(im)
    g = np.asarray(im.convert("L"), dtype=np.float32)
    lap = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])
    sharp = float(np.percentile(lap, 98))
    clip = float(((g < 3) | (g > 252)).mean())
    spread = float(np.percentile(g, 97) - np.percentile(g, 3))
    q = quiet_map(im)
    issues, score = [], 100.0

    def bad(rule, msg, cost, severity="warn"):
        nonlocal score
        issues.append({"rule": rule, "severity": severity, "msg": msg})
        score -= cost

    need = want_px or (z["w"], z["h"])
    grow = max(need[0] / im.width, need[1] / im.height)
    if grow > 2.6:
        bad("small", f"the picture is {im.width} x {im.height}; at this size it is stretched {grow:.1f} times", 25)
    if sharp < 6 and spread > 12:
        bad("soft", "the picture has no sharp edge anywhere", 20)
    if clip > .35:
        bad("clipped", f"{clip:.0%} of the picture is pure black or white", 15)
    if spread < 12:
        bad("flat", "the picture is almost one single tone: nothing was drawn", 60, "fail")
    letters, note = [], ""
    if ocr_on:
        rows, note = read_png(im)
        if rows is not None:
            letters = [t for _b, t, c in rows if c >= .6 and len(norm(t)) >= 2]
            if letters:
                bad("letters", "the picture carries letters of its own: " + ", ".join(letters[:4]), 50 if len(letters) < 3 else 70, "fail")
    wide = z["w"] / z["h"] > 1.3
    align, zone = spec.get("align") or "bottom", None
    if spec["layout"] == "cover":
        n = 16
        busy = {"bottom": float(q[n:, : 22 if wide else 32].mean()), "top": float(q[:n, : 22 if wide else 32].mean())}
        if busy[align] - min(busy.values()) > .12:
            align = min(busy, key=busy.get)
        zone = zone_of("cover", align, wide)
        if busy[align] > .45:
            bad("busy", "the picture is busy where the words go", 12)
    x0, y0, x1, y1 = zone or (0, 0, 1, 1)
    part = a[int(y0 * im.height):max(1, int(y1 * im.height)), int(x0 * im.width):max(1, int(x1 * im.width))][::4, ::4]
    lum = _lum(part)
    tone = "light" if float(np.median(lum)) > .55 and float(np.percentile(lum, 10)) > .28 else "dark"
    # the weakest veil under which the type colour reads at 4.5:1 on the worst pixels
    scrim = .0
    text = (20, 22, 26) if tone == "light" else (255, 255, 255)
    veil = np.array([255, 255, 255] if tone == "light" else [8, 10, 14], dtype=np.float32)
    for scrim in (x / 20 for x in range(2, 19)):
        if contrast(text, _lum((part * (1 - scrim) + veil * scrim).astype(np.uint8))) >= 5.2:
            break
    return {"score": max(0, round(score)), "issues": issues, "tone": tone, "scrim": round(scrim, 2), "align": align, "letters": letters,
            "letters_checked": ocr_on and not note, "note": note, "w": im.width, "h": im.height, "sharp": round(sharp, 1), "focus": focus(q)}


def read_png(im) -> tuple[list | None, str]:
    b = io.BytesIO()
    im.save(b, "PNG")
    return read(b.getvalue())


def focus(q: np.ndarray) -> str:
    """Where the picture has something in it: kept in view when the frame crops it."""
    w = (q / max(1e-6, float(q.max()))) ** 8 + 1e-6      # the few strongest cells, not the texture
    ys, xs = np.mgrid[0:32, 0:32]
    x, y = float((w * xs).sum() / w.sum()) / 31, float((w * ys).sum() / w.sum()) / 31
    return f"{round(100 * min(.8, max(.2, x)))}% {round(100 * min(.8, max(.2, y)))}%"


# ---------------------------------------------------------------- the finished poster

MEASURE_JS = r"""
() => {
  const p = document.querySelector('.poster'), b = p.getBoundingClientRect(), out = [];
  for (const el of p.querySelectorAll('.t')) {
    const cs = getComputedStyle(el), r = document.createRange(); r.selectNodeContents(el);
    const rects = [...r.getClientRects()].filter(x => x.width > 1 && x.height > 1);
    const m = cs.color.match(/[\d.]+/g).map(Number);
    const box = el.getBoundingClientRect();
    // the lines as they were broken, for the editable file
    const lines = []; let top = null;
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) for (let i = 0; i < n.data.length; i++) {
      r.setStart(n, i); r.setEnd(n, i + 1);
      const c = r.getBoundingClientRect();
      if (c.width || c.height) { const mid = (c.top + c.bottom) / 2; if (top === null || mid - top > c.height * .6) { lines.push(''); top = mid; } }
      if (!lines.length) lines.push('');
      lines[lines.length - 1] += n.data[i];
    }
    r.selectNodeContents(el);
    out.push({lines: lines.map(x => x.trim()), f: el.dataset.f, text: el.innerText, px: parseFloat(cs.fontSize), weight: +cs.fontWeight, rgb: m.slice(0, 3), align: cs.textAlign, serif: /serif/i.test(cs.fontFamily.split(',')[0]),
      line: parseFloat(cs.lineHeight) / parseFloat(cs.fontSize), box: [box.left - b.left, box.top - b.top, box.right - b.left, box.bottom - b.top],
      rects: rects.map(x => [x.left - b.left, x.top - b.top, x.right - b.left, x.bottom - b.top])});
  }
  const q = p.querySelector('.qr'), qb = q && q.getBoundingClientRect();
  return {w: b.width, h: b.height, k: +p.dataset.k || 1, fits: p.dataset.fits !== '0', texts: out, qr: q ? {link: q.dataset.link, box: [qb.left - b.left, qb.top - b.top, qb.right - b.left, qb.bottom - b.top]} : null};
}
"""


def finished(spec: dict, m: dict, png: bytes, bare: bytes, ocr_on: bool = True) -> dict:
    """`m` from MEASURE_JS, `png` the poster, `bare` the same page with the words made invisible."""
    z = plan.SIZES[spec["size"]]
    checks: list[dict] = []

    def say(rule, severity, msg, **kw):
        checks.append({"rule": rule, "severity": severity, "msg": msg, **kw})

    # 1. the words on the page are the words asked for
    got = {t["f"]: re.sub(r"\s+", " ", t["text"]).strip() for t in m["texts"]}
    wrong = [f"{f}: '{w}' is '{got.get(f, 'missing')}'" for f, w in plan.words(spec) if norm(got.get(f, "")) != norm(w)]
    say("words", "fail" if wrong else "pass", "; ".join(wrong[:4]) if wrong else f"all {len(plan.words(spec))} pieces of text are on the page, letter for letter")
    # 2. nothing hangs out, nothing sits on anything else
    edge = z["min"] * .4
    out = [t["f"] for t in m["texts"] for r in t["rects"] if r[0] < edge or r[1] < edge or r[2] > m["w"] - edge or r[3] > m["h"] - edge * .6]
    say("inside", "fail" if out else "pass", ("runs off the page: " + ", ".join(sorted(set(out)))) if out else "everything is inside the page")
    hits = []
    flat = [(t["f"], r, t["px"]) for t in m["texts"] for r in t["rects"]]
    for i, (fa, a, pa) in enumerate(flat):
        for fb, b, pb in flat[i + 1:]:
            if fa == fb:
                continue
            ox, oy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            # a line box is taller than its letters: only a real overlap of the letters counts
            if ox > 2 and oy > .28 * min(pa, pb) + .12 * max(pa, pb):
                hits.append(f"{fa} on {fb}")
    if m["qr"]:
        q = m["qr"]["box"]
        hits += [f"{f} on the QR code" for f, r, _p in flat if min(r[2], q[2]) - max(r[0], q[0]) > 2 and min(r[3], q[3]) - max(r[1], q[1]) > 2]
    say("overlap", "fail" if hits else "pass", ("overlap: " + ", ".join(sorted(set(hits))[:4])) if hits else "no text sits on other text")
    if not m.get("fits", True):
        say("room", "fail", "the words do not fit this layout at a size people can read: shorten them, or take a larger size")
    # 3. big enough to read
    small = [f"{t['f']} {t['px']:.0f} px" for t in m["texts"] if t["px"] < z["min"] - .6]
    say("size", "fail" if small else "pass", f"too small to read ({', '.join(small[:4])}; {z['min']} px is the least): shorten the text" if small
        else f"smallest type {min(t['px'] for t in m['texts']):.0f} px, limit {z['min']}")
    # 4. contrast on the real pixels
    im = np.asarray(_img(bare))
    k = im.shape[1] / m["w"]
    low, worst = [], 99.0
    for t in m["texts"]:
        need = 3.0 if t["px"] >= LARGE * z["min"] else 4.5
        for r in t["rects"]:
            part = im[max(0, int(r[1] * k)):int(r[3] * k) + 1, max(0, int(r[0] * k)):int(r[2] * k) + 1]
            if part.size:
                c = contrast(tuple(int(x) for x in t["rgb"]), _lum(part))
                worst = min(worst, c)
                if c < need:
                    low.append((t["f"], c, need))
    say("contrast", "fail" if low else "pass", ("hard to read on the picture: " + ", ".join(f"{f} {c}:1 (needs {n})" for f, c, n in low[:4])) if low
        else f"lowest contrast {worst}:1, measured on the pixels behind each line", low=sorted({f for f, _c, _n in low}))
    # 5. read the finished file back
    rows, note = read(png) if ocr_on else (None, "switched off")
    if rows is None:
        say("read_back", "skipped", "the finished picture was not read back: " + note)
    else:
        page = norm("".join(t for _b, t, _c in rows))
        want = [(f, w) for f, w in plan.words(spec) if len(norm(w)) >= 2]
        miss = [(f, w, _near(norm(w), page)) for f, w in want]
        if any(s < .9 for _f, _w, s in miss) or any(norm(n) not in page for _f, w in want for n in plan.NUM.findall(plan._norm(w))):
            page += "\n" + norm("".join(t for _b, t, _c in read(png, 640)[0] or []))       # very large type is read better small
            miss = [(f, w, max(s, _near(norm(w), page))) for f, w, s in miss]
        title = next(s for f, _w, s in miss if f == "title") if any(f == "title" for f, _w in want) else 1
        lost = [f"{f} ({s:.0%})" for f, _w, s in miss if s < .6]
        nums = [f"{f}: {n}" for f, w in want for n in plan.NUM.findall(plan._norm(w)) if norm(n) not in page]
        sev = "fail" if title < .5 else "warn" if lost or nums else "pass"
        say("read_back", sev, (f"the reader could not find: {', '.join((lost + nums)[:4])}. Look at it yourself" if lost or nums else f"read back from the finished file: {len(want)} of {len(want)} found, title {title:.0%}"))
        known = norm("".join(w for _f, w in plan.words(spec)) + "图片由AI生成PicturemadewithAI")
        q = m["qr"]["box"] if m["qr"] else None
        stray = [t for b, t, c in rows if c >= .75 and len(norm(t)) >= 3 and _near(norm(t), known) < .5
                 and not (q and q[0] - 8 <= sum(x for x, _y in b) / 4 / k <= q[2] + 8 and q[1] - 8 <= sum(y for _x, y in b) / 4 / k <= q[3] + 8)]
        say("stray", "fail" if stray else "pass", ("letters that nobody asked for: " + ", ".join(stray[:4])) if stray else "no letters on it that nobody asked for")
    # 6. the QR code
    if m["qr"]:
        try:
            import cv2
        except ImportError:
            say("qr", "skipped", "the QR code was computed, not drawn, but nothing on this computer could scan it: try it with a phone")
        else:
            x0, y0, x1, y1 = (int(v * k) for v in m["qr"]["box"])
            code = np.asarray(_img(png))[y0:y1, x0:x1, ::-1].copy()
            text, _p, _s = cv2.QRCodeDetector().detectAndDecode(cv2.resize(code, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
            say("qr", "pass" if text == m["qr"]["link"] else "fail", f"the QR code opens {text}" if text == m["qr"]["link"] else "the QR code does not scan")
    fails = sum(c["severity"] == "fail" for c in checks)
    warns = sum(c["severity"] == "warn" for c in checks)
    skipped = sum(c["severity"] == "skipped" for c in checks)
    return {"score": max(0, 100 - 30 * fails - 8 * warns), "fails": fails, "warns": warns, "skipped": skipped, "ok": fails == 0, "checks": checks, "k": m["k"]}


SEE = """You check a picture that will sit behind a poster. Reply with one JSON object:
{"match": 0-10, "real": 0-10, "problems": ["..."], "letters": true|false, "people_ok": true|false}
match: does it show this scene: SCENE. real: does it look like a real photograph or a clean illustration, with believable hands, faces, objects and light.
letters: is there any writing, sign text, logo or letter-like marks. people_ok: hands, faces and bodies are normal (true when there are no people).
problems: at most 4, short and concrete."""


def look(uri: str, scene: str) -> dict | None:
    """A vision model's opinion of one picture, or None when there is no vision model. An opinion ranks; it never passes a picture alone."""
    from deck_engine.studio import jsonfix, model
    try:
        text, _u = model.see(SEE.replace("SCENE", scene[:400]), [uri], max_tokens=1200)
        j = jsonfix.json_from(text)
        n = lambda k: max(0.0, min(10.0, float(j.get(k) or 0)))
        return {"match": n("match"), "real": n("real"), "letters": bool(j.get("letters")), "people_ok": j.get("people_ok") is not False,
                "problems": [str(x)[:120] for x in j.get("problems") or []][:4]}
    except Exception:
        return None
