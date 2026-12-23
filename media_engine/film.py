"""Clips: exact type over a generated clip, and a poster that moves (no model, no cost).

Video models cannot spell either. Titles and captions are set by the browser on a see-through layer and laid over the
clip by ffmpeg, then a frame is read back. Without ffmpeg on the machine the clean clip and a subtitle file are
delivered, and the result says the words are not burnt in.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
from pathlib import Path

from deck_engine import browser
from deck_engine.util import esc

from . import check, plan, poster, render


class FilmError(Exception):
    pass


def ffmpeg() -> str | None:
    p = os.environ.get("MEDIA_FFMPEG") or shutil.which("ffmpeg")
    if p:
        return p
    from . import getff
    if p := getff.path():
        return str(p)
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _run(args: list[str], **kw) -> bytes:
    r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900, **kw)
    if r.returncode:
        raise FilmError("ffmpeg failed: " + r.stderr.decode("utf-8", "replace").strip().splitlines()[-1][:200])
    return r.stdout


def probe(path: Path) -> dict:
    """{seconds, w, h, sound} read from the file's own boxes: no tool needed."""
    data = path.read_bytes()
    out = {"seconds": 0.0, "w": 0, "h": 0, "sound": False}

    def walk(a: int, b: int):
        while a + 8 <= b:
            n, kind = struct.unpack(">I4s", data[a:a + 8])
            head = 8
            if n == 1:
                n, head = struct.unpack(">Q", data[a + 8:a + 16])[0], 16
            n = n or b - a
            if n < head:
                return
            s = a + head
            if kind in (b"moov", b"trak", b"mdia"):
                walk(s, min(b, a + n))
            elif kind == b"mvhd":
                v = data[s]
                scale, dur = struct.unpack(">IQ", data[s + 20:s + 32]) if v == 1 else struct.unpack(">II", data[s + 12:s + 20])
                out["seconds"] = round(dur / max(1, scale), 2)
            elif kind == b"tkhd":
                w, h = struct.unpack(">II", data[a + n - 8:a + n])
                if w and h:
                    out["w"], out["h"] = w >> 16, h >> 16
            elif kind == b"hdlr" and data[s + 8:s + 12] == b"soun":
                out["sound"] = True
            a += n
    walk(0, len(data))
    return out


def srt(captions: list[dict]) -> str:
    def t(x):
        ms = round(x * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "\n".join(f"{i}\n{t(c['from'])} --> {t(c['to'])}\n{c['text']}\n" for i, c in enumerate(captions, 1))


OVER = """<!doctype html><html><head><meta charset="utf-8"><style>*{box-sizing:border-box;margin:0}html,body{background:transparent}
.poster{position:relative;width:%(w)dpx;height:%(h)dpx;font-family:%(font)s;word-break:keep-all;overflow-wrap:anywhere}
.cap{position:absolute;left:6%%;right:6%%;bottom:6%%;text-align:center}.cap span{display:inline;background:rgba(10,12,16,.8);color:#fff;font-size:%(cap)dpx;line-height:1.62;font-weight:600;padding:.16em .5em;-webkit-box-decoration-break:clone;box-decoration-break:clone}
.ttl{position:absolute;left:0;bottom:%(low)s;max-width:88%%;background:%(accent)s;color:%(on)s;padding:%(p)dpx %(p2)dpx}.ttl h1{font-size:%(title)dpx;line-height:1.16;font-weight:800;text-wrap:balance}.ttl div{font-size:%(sub)dpx;line-height:1.4;margin-top:.3em;font-weight:500}
</style></head><body><div class="poster">%(body)s</div></body></html>"""


def layers(words: dict, seconds: float) -> list[dict]:
    """What is on screen when: [{from, to, title, subtitle} | {from, to, text}], clean and inside the clip."""
    out = []
    if words.get("title"):
        a, b = .4, min(seconds - .2, max(2.4, min(4.5, seconds * .7)))
        out.append({"from": a, "to": round(b, 2), "title": str(words["title"])[:40], "subtitle": str(words.get("subtitle") or "")[:60]})
    caps = [c for c in words.get("captions") or [] if str(c.get("text") or "").strip()]
    n = len(caps)
    for i, c in enumerate(caps):
        a = float(c["from"]) if c.get("from") not in (None, "") else seconds * i / n
        b = float(c["to"]) if c.get("to") not in (None, "") else seconds * (i + 1) / n
        a, b = max(0.0, a), min(seconds, b)
        if b - a < .8:
            raise FilmError(f"caption {i + 1} is on screen for {b - a:.1f} s; nobody can read it in under 0.8 s")
        out.append({"from": round(a, 2), "to": round(b, 2), "text": str(c["text"]).strip()[:80]})
    return out


def type_over(clip: Path, words: dict, out: Path, palette: str = "red", ocr_on: bool = True) -> dict:
    """Titles and captions on a clip. {file, burnt, checks}."""
    p = probe(clip)
    w, h, secs = p["w"] or 1280, p["h"] or 720, p["seconds"]
    ls = layers(words, secs)
    caps = [x for x in ls if "text" in x]
    if caps:
        out.with_suffix(".srt").write_text(srt(caps), encoding="utf-8")
    if not ls:
        shutil.copyfile(clip, out)
        return {"file": out.name, "burnt": True, "checks": []}
    exe = ffmpeg()
    if not exe:
        shutil.copyfile(clip, out)
        return {"file": out.name, "burnt": False, "checks": [{"rule": "type", "severity": "warn", "msg": "ffmpeg is not on this computer, so the words are in the subtitle "
                "file and not on the picture. Install ffmpeg or set MEDIA_FFMPEG, then press Set the words again"}]}
    u = min(w, h) / 100
    c = plan.PALETTES[palette]
    tmp = out.parent / "type"
    tmp.mkdir(parents=True, exist_ok=True)
    files, checks = [], []
    with browser.session() as pg:
        pg.set_viewport_size({"width": w, "height": h})
        for i, x in enumerate(ls):
            if "text" in x:
                body = f'<div class="cap"><span class="t" data-f="captions">{esc(x["text"])}</span></div>'
            else:
                sub = f'<div class="t" data-f="subtitle">{esc(x["subtitle"])}</div>' if x["subtitle"] else ""
                body = f'<div class="ttl"><h1 class="t" data-f="title">{esc(x["title"])}</h1>{sub}</div>'
            browser.load(pg, OVER % {"w": w, "h": h, "font": poster.SANS, "cap": round(u * 5.2), "low": "24%" if caps else "12%", "accent": c[3], "on": c[4],
                                     "p": round(u * 3), "p2": round(u * 6), "title": round(u * 8.6), "sub": round(u * 4.2), "body": body})
            m = pg.evaluate(check.MEASURE_JS)
            off = [t["f"] for t in m["texts"] for r in t["rects"] if r[0] < 0 or r[1] < 0 or r[2] > w or r[3] > h]
            if off:
                raise FilmError("the words do not fit on the clip: shorten them")
            f = tmp / f"{i}.png"
            pg.screenshot(path=str(f), omit_background=True)
            files.append(f)
    args, graph, last = [exe, "-y", "-loglevel", "error", "-i", str(clip)], [], "[0:v]"
    for i, (f, x) in enumerate(zip(files, ls), 1):
        d = x["to"] - x["from"]
        args += ["-loop", "1", "-t", f"{d:.2f}", "-i", str(f)]
        fade = min(.25, d / 4)
        graph.append(f"[{i}:v]format=rgba,fade=t=in:st=0:d={fade}:alpha=1,fade=t=out:st={d - fade:.2f}:d={fade}:alpha=1,setpts=PTS-STARTPTS+{x['from']}/TB[t{i}]")
        graph.append(f"{last}[t{i}]overlay=eof_action=pass:enable='between(t,{x['from']},{x['to']})'[v{i}]")
        last = f"[v{i}]"
    _run(args + ["-filter_complex", ";".join(graph), "-map", last, "-map", "0:a?", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "copy",
                 "-movflags", "+faststart", str(out)])
    # read one frame of every layer back from the finished file
    for x in ls:
        want = x.get("text") or x["title"]
        rows, note = check.read(frame(out, (x["from"] + x["to"]) / 2)) if ocr_on else (None, "switched off")
        if rows is None:
            checks.append({"rule": "read_back", "severity": "skipped", "msg": f"'{want}' was not read back: {note}"})
            continue
        s = check._near(check.norm(want), check.norm("".join(t for _b, t, _c in rows)))
        checks.append({"rule": "read_back", "severity": "pass" if s >= .8 else "warn" if s >= .5 else "fail", "msg": f"'{want}' read back from the finished clip: {s:.0%}"})
    q = probe(out)
    same = abs(q["seconds"] - secs) < .35 and q["sound"] == p["sound"]
    checks.append({"rule": "clip", "severity": "pass" if same else "fail", "msg": f"{q['seconds']} s, {q['w']} x {q['h']}, {'with' if q['sound'] else 'no'} sound" + ("" if same else f"; the clip was {secs} s")})
    shutil.rmtree(tmp, ignore_errors=True)
    return {"file": out.name, "burnt": True, "checks": checks}


def frame(clip: Path, at: float) -> bytes:
    exe = ffmpeg()
    if not exe:
        raise FilmError("ffmpeg is not on this computer")
    return _run([exe, "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(clip), "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"])


def judge(clip: Path, asked: float, ocr_on: bool = True, size: str = "") -> list[dict]:
    """A generated clip before type: the length that was paid for, not black, not frozen, no letters of its own."""
    import numpy as np
    p, out = probe(clip), []
    out.append({"rule": "length", "severity": "pass" if abs(p["seconds"] - asked) <= .6 else "fail", "msg": f"{p['seconds']} s for {asked:g} s asked"})
    if size:
        want, got = int(size.split("p")[0]), min(p["w"], p["h"])
        out.append({"rule": "sharpness", "severity": "pass" if got >= want * .9 else "warn", "msg": f"{p['w']} x {p['h']} for {size} asked"})
    if not ffmpeg():
        return out + [{"rule": "frames", "severity": "skipped", "msg": "the frames were not looked at: no ffmpeg on this computer"}]
    fr = [frame(clip, p["seconds"] * x) for x in (.08, .5, .9)]
    g = [np.asarray(check._img(f).convert("L").resize((160, 90)), dtype=np.float32) for f in fr]
    dark = sum(float(x.std()) < 4 for x in g)
    moved = max(float(np.abs(g[0] - g[1]).mean()), float(np.abs(g[1] - g[2]).mean()))
    out.append({"rule": "picture", "severity": "fail" if dark else "pass", "msg": "a frame is blank" if dark else "no blank frame"})
    out.append({"rule": "motion", "severity": "warn" if moved < .6 else "pass", "msg": "almost nothing moves" if moved < .6 else "it moves"})
    if ocr_on:
        rows, note = check.read(fr[1])
        letters = [t for _b, t, c in rows or [] if c >= .7 and len(check.norm(t)) >= 2]
        out.append({"rule": "letters", "severity": "skipped", "msg": note} if rows is None else
                   {"rule": "letters", "severity": "warn" if letters else "pass", "msg": ("the clip has letters of its own: " + ", ".join(letters[:4])) if letters else "no letters of its own"})
    return out


SEEK = r"""
(T) => {
  const p = document.querySelector('.poster'), u = parseFloat(getComputedStyle(p).getPropertyValue('--u'));
  const img = p.querySelector('.art > *'), art = p.querySelector('.art'); if (art) art.style.overflow = 'hidden';
  const els = [...p.querySelectorAll('.kicker,.title,.rule,.subtitle,.num,.lab,.lines li,.fact,.row,.cta,.sign,.ft > .t,.logo,.qr')].filter((e, i, a) => !a.some(o => o !== e && o.contains(e)));
  const ease = x => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  const gap = Math.min(.14, T * .3 / Math.max(1, els.length));
  window.seek = (t) => {
    if (img) img.style.transform = `scale(${1 + .07 * t / T})`;
    els.forEach((e, i) => { const x = ease((t - .15 - i * gap) / .55); e.style.opacity = x; e.style.transform = x < 1 ? `translateY(${(1 - x) * u * 2.4}px)` : 'none'; });
  };
  return .15 + els.length * gap + .55;
}
"""


def motion(spec: dict, art: Path | None, logo: Path | None, look: dict, out: Path, seconds: float = 6, fps: int = 25, on=None, ocr_on: bool = True) -> dict:
    """The poster as a clip: the picture drifts closer, the words come in one after another and then stand still."""
    exe = ffmpeg()
    if not exe:
        raise FilmError("a moving poster needs ffmpeg on this computer (or set MEDIA_FFMPEG)")
    z = plan.SIZES[spec["size"]]
    w, h = z["w"] - z["w"] % 2, z["h"] - z["h"] % 2
    n = round(seconds * fps)
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([exe, "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-", "-vf", "scale=out_color_matrix=bt709", "-c:v", "libx264",
                            "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with browser.session() as pg:
            pg.set_viewport_size({"width": z["w"], "height": z["h"]})
            browser.load(pg, poster.html(spec, render.data_uri(art) if art else None, render.data_uri(logo) if logo else None, look))
            pg.evaluate(f"({poster.FIT_JS.strip()})(document)")
            settled = pg.evaluate(f"({SEEK.strip()})({seconds})")
            still = None
            for i in range(n):
                t = i / fps
                pg.evaluate("t => window.seek(t)", t)
                enc.stdin.write(pg.screenshot(type="jpeg", quality=92, clip={"x": 0, "y": 0, "width": w, "height": h}))
                if on and i % 10 == 0:
                    on(f"frame {i} of {n}")
            m = pg.evaluate(check.MEASURE_JS)
            tag = pg.add_style_tag(content=render.BARE)
            still = pg.screenshot()
            tag.evaluate("e => e.remove()")
        enc.stdin.close()
        err = enc.stderr.read()
        if enc.wait(120):
            raise FilmError("ffmpeg failed: " + err.decode("utf-8", "replace")[-200:])
    finally:
        if enc.poll() is None:
            enc.kill()
    rep = check.finished(spec, m, frame(out, seconds - .2), still, ocr_on=ocr_on)
    p = probe(out)
    hold = seconds - settled
    rep["checks"] += [{"rule": "clip", "severity": "pass" if abs(p["seconds"] - seconds) < .2 else "fail", "msg": f"{p['seconds']} s, {p['w']} x {p['h']}"},
                      {"rule": "hold", "severity": "pass" if hold >= seconds * .4 else "warn", "msg": f"every word stands still for {hold:.1f} s"}]
    rep["fails"] = sum(c["severity"] == "fail" for c in rep["checks"])
    rep["ok"] = rep["fails"] == 0
    return rep
