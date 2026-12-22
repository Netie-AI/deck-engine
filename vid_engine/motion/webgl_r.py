"""Headless Chromium + Three.js (SwiftShader WebGL) clip renderer for explode/implode/carousel/panel."""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from . import ui as ui_mod
from .. import tools

HERE = Path(__file__).resolve().parent / "webgl"
THREE_CACHE = Path.home() / ".cache" / "vid-engine" / "three" / "three.min.js"
WEBGL_MODES = {
    "screen_explode": "explode",
    "implode": "implode",
    "carousel_3d": "carousel",
    "panel_3d": "panel",
}


def _ffmpeg_env() -> dict:
    env = os.environ.copy()
    ld = env.get("LD_LIBRARY_PATH") or ""
    if "tmux-root" in ld or "exec-daemon" in ld:
        env.pop("LD_LIBRARY_PATH", None)
    return env


def _three_js() -> Path:
    dest = HERE / "three.min.js"
    if dest.is_file() and dest.stat().st_size > 10_000:
        return dest
    if THREE_CACHE.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(THREE_CACHE, dest)
        return dest
    raise FileNotFoundError("three.min.js missing (expected in ~/.cache/vid-engine/three)")


def _tex_files(n: int, seed: int, dest: Path) -> list[str]:
    kinds = ("ledger", "workers", "report", "kpi", "review", "extract", "inbox", "workers", "report", "ledger")
    sizes = ((720, 450), (520, 720), (880, 500), (640, 400), (480, 640), (800, 520), (560, 420), (900, 540))
    spaces = ("Back office", "Back office", "Back office", "Weekly pack", "Back office", "Back office", "Back office")
    statuses = ("Desk clear", "Desk clear", "Desk clear", "Desk clear", "Desk clear", "Desk clear", "Desk clear")
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    n_tex = max(16, min(24, n))
    for i in range(n_tex):
        kind = kinds[i % len(kinds)]
        sw, sh = sizes[i % len(sizes)]
        im = ui_mod.paint_netie_screen(
            kind, sw, sh,
            t=0.22 + (i % 6) * 0.14,
            workspace=spaces[i % len(spaces)],
            status=statuses[(i + seed) % len(statuses)],
        )
        p = dest / f"t{i:02d}.jpg"
        im.convert("RGB").save(p, format="JPEG", quality=88)
        out.append(p.as_uri())
    return out


def webgl_available() -> bool:
    try:
        _three_js()
        from playwright.sync_api import sync_playwright  # noqa: F401
        return Path("/usr/bin/google-chrome-stable").is_file() or shutil.which("google-chrome") is not None
    except Exception:
        return False


def write_frame_strip(jpgs: list[Path], out_jpg: Path, thumb_w: int = 240) -> Path:
    """Horizontal 12-frame (or fewer) contact strip from JPEG stills."""
    if not jpgs:
        raise RuntimeError("no frames for strip")
    tiles = []
    for p in jpgs:
        im = Image.open(p).convert("RGB")
        h = max(1, int(im.height * (thumb_w / max(1, im.width))))
        tiles.append(im.resize((thumb_w, h), Image.BILINEAR))
    th = max(t.height for t in tiles)
    strip = Image.new("RGB", (thumb_w * len(tiles), th), (7, 9, 15))
    x = 0
    for t in tiles:
        strip.paste(t, (x, (th - t.height) // 2))
        x += thumb_w
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_jpg, quality=90)
    return out_jpg


def render_webgl_clip(mode: str, dur: float, width: int, height: int, fps: int,
                      out_mp4: Path, seed: int = 7, params: dict | None = None) -> Path:
    """Render a 3D primitive clip via Three.js in headless Chrome. Raises on failure."""
    from playwright.sync_api import sync_playwright

    params = dict(params or {})
    gl_mode = str(params.get("gl_mode") or WEBGL_MODES.get(mode, mode))
    if params.get("implode_at") not in (None, "", 0, 0.0) and gl_mode == "explode":
        gl_mode = "explode_implode"
    _three_js()
    html = (HERE / "stage.html").resolve()
    if gl_mode in ("explode", "explode_implode"):
        n = int(params.get("n") or 48)
    elif gl_mode == "implode":
        n = int(params.get("n") or 40)
    elif gl_mode == "carousel":
        n = int(params.get("n") or 4)
    else:
        n = int(params.get("n") or 1)
    n = max(1, min(60, n))
    mb = int(params.get("mb_samples") or (10 if gl_mode in ("explode", "explode_implode", "implode") else 1))
    mb = max(1, min(16, mb))
    chrome = "/usr/bin/google-chrome-stable" if Path("/usr/bin/google-chrome-stable").is_file() else shutil.which("google-chrome")
    n_frames = max(1, int(round(dur * fps)))
    tmp = tools.tmp(f"ve_gl_{out_mp4.stem}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    tex = _tex_files(max(12, n), seed=seed, dest=tmp / "tex")
    prompt = str(params.get("prompt") or "Run this ledger from my files")
    bar = ui_mod.paint_prompt_bar(960, 112, t=1.0, text=prompt)
    p_bar = tmp / "pill.jpg"
    bar.convert("RGB").save(p_bar, format="JPEG", quality=92)
    tmp_mp4 = tools.tmp(f"ve_glclip_{out_mp4.stem}.mp4")
    implode_at = params.get("implode_at")
    implode_at = float(implode_at) if implode_at not in (None, "") else (dur * 0.48 if gl_mode == "explode_implode" else 0.0)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=chrome,
            args=[
                "--use-angle=swiftshader", "--use-gl=swiftshader",
                "--enable-webgl", "--ignore-gpu-blocklist",
                "--allow-file-access-from-files", "--disable-gpu-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html.as_uri(), wait_until="load")
        page.evaluate("() => document.fonts && document.fonts.ready")
        page.evaluate(
            """async ([opts]) => { await window.__init(opts); }""",
            [{
                "mode": gl_mode, "n": n, "seed": int(seed),
                "width": int(width), "height": int(height),
                "dur": float(dur), "fps": int(fps),
                "textures": tex,
                "burst_s": float(params.get("burst_s") or 0.38),
                "rush_s": float(params.get("rush_s") or 0.28),
                "implode_at": float(implode_at),
                "mb_samples": mb,
                "prompt_tex": p_bar.as_uri(),
            }],
        )
        grab = """([t, dur]) => {
          window.__seek(t, dur);
          const c = document.getElementById('c');
          return c.toDataURL('image/jpeg', 0.90);
        }"""
        def _write_frame(t: float, dest: Path) -> None:
            data = page.evaluate(grab, [t, float(dur)])
            dest.write_bytes(base64.b64decode(data.split(",", 1)[1]))
            im = Image.open(dest)
            mean = float(sum(im.convert("L").resize((32, 18)).getdata()) / 576.0)
            if mean > 242 or mean < 10:
                data = page.evaluate(grab, [t, float(dur)])
                dest.write_bytes(base64.b64decode(data.split(",", 1)[1]))
                im = Image.open(dest)
                mean = float(sum(im.convert("L").resize((32, 18)).getdata()) / 576.0)
            if mean < 10:
                data = page.evaluate(grab, [max(0.05, t), float(dur)])
                dest.write_bytes(base64.b64decode(data.split(",", 1)[1]))

        for wt in (0.0, 0.45, 1.10, 0.0, 0.0):
            page.evaluate("""([t, dur]) => window.__seek(t, dur)""", [wt, float(dur)])
        for i in range(n_frames):
            _write_frame(i / float(fps), tmp / f"f{i:05d}.jpg")
        browser.close()

    nice = ["nice", "-n", "15"] if shutil.which("nice") else []
    r = subprocess.run([
        *nice, tools.ff(), "-y", "-v", "error", "-threads", "2",
        "-framerate", str(fps), "-i", str(tmp / "f%05d.jpg"),
        "-vf", f"scale={width}:{height}:flags=bilinear",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
    ], check=False, env=_ffmpeg_env(), capture_output=True, text=True)
    frames = sorted(tmp.glob("f*.jpg"))
    if not tmp_mp4.is_file() or tmp_mp4.stat().st_size < 800:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError(f"webgl clip failed: {mode} {(r.stderr or '')[:300]}")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tmp_mp4, out_mp4)
    strip_n = min(12, len(frames))
    if strip_n >= 4:
        step = max(1, len(frames) // strip_n)
        picks = [frames[min(len(frames) - 1, i * step)] for i in range(strip_n)]
        write_frame_strip(picks, out_mp4.with_name(out_mp4.stem + "_strip.jpg"))
    shutil.rmtree(tmp, ignore_errors=True)
    tmp_mp4.unlink(missing_ok=True)
    return out_mp4


def render_webgl_frame(mode: str, t: float, dur: float, width: int, height: int,
                       seed: int = 7, **params) -> Image.Image:
    """Single-frame helper for tests (spins a short-lived Chrome). Slow; tests should cache."""
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="glframe_"))
    mp4 = tmp / "one.mp4"
    fps = 8
    render_webgl_clip(mode, max(0.4, dur), width, height, fps, mp4, seed=seed, params=params)
    idx = min(int(round(t * fps)), max(0, int(round(max(0.4, dur) * fps)) - 1))
    jpg = tmp / "f.jpg"
    subprocess.run([tools.ff(), "-y", "-v", "error", "-ss", f"{idx / fps:.3f}", "-i", str(mp4),
                    "-frames:v", "1", str(jpg)], check=False, env=_ffmpeg_env())
    im = Image.open(jpg).convert("RGBA") if jpg.is_file() else Image.new("RGBA", (width, height), (7, 9, 15, 255))
    shutil.rmtree(tmp, ignore_errors=True)
    return im
