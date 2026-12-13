"""Headless Chromium + Three.js (SwiftShader WebGL) clip renderer for explode/implode/carousel/panel."""
from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path

from PIL import Image

from . import ui as ui_mod

HERE = Path(__file__).resolve().parent / "webgl"
THREE_CACHE = Path.home() / ".cache" / "vid-engine" / "three" / "three.min.js"
WEBGL_MODES = {"screen_explode": "explode", "implode": "implode",
               "carousel_3d": "carousel", "panel_3d": "panel"}


def _three_js() -> Path:
    dest = HERE / "three.min.js"
    if dest.is_file() and dest.stat().st_size > 10_000:
        return dest
    if THREE_CACHE.is_file():
        shutil.copy2(THREE_CACHE, dest)
        return dest
    raise FileNotFoundError("three.min.js missing (expected in ~/.cache/vid-engine/three)")


def _tex_data_urls(n: int = 8, seed: int = 7) -> list[str]:
    kinds = ("ledger", "extract", "workers", "report", "review", "extract")
    out = []
    for i in range(n):
        im = ui_mod.cached_screen(kinds[i % len(kinds)], 640, 400, seed + i)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=86)
        out.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    return out


def webgl_available() -> bool:
    try:
        _three_js()
        from playwright.sync_api import sync_playwright  # noqa: F401
        return Path("/usr/bin/google-chrome-stable").is_file() or shutil.which("google-chrome") is not None
    except Exception:
        return False


def render_webgl_clip(mode: str, dur: float, width: int, height: int, fps: int,
                      out_mp4: Path, seed: int = 7, params: dict | None = None) -> Path:
    """Render a 3D primitive clip via Three.js in headless Chrome. Raises on failure."""
    from playwright.sync_api import sync_playwright

    params = dict(params or {})
    gl_mode = WEBGL_MODES.get(mode, mode)
    _three_js()
    html = (HERE / "stage.html").resolve()
    n = int(params.get("n") or (28 if gl_mode == "explode" else 16 if gl_mode == "implode" else 4 if gl_mode == "carousel" else 1))
    tex = _tex_data_urls(max(6, min(8, n)), seed=seed)
    prompt = str(params.get("prompt") or "Run this ledger from my files")
    bar = ui_mod.paint_prompt_bar(720, 88, t=1.0, text=prompt)
    buf = io.BytesIO()
    bar.convert("RGB").save(buf, format="JPEG", quality=90)
    prompt_tex = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    chrome = "/usr/bin/google-chrome-stable" if Path("/usr/bin/google-chrome-stable").is_file() else shutil.which("google-chrome")
    n_frames = max(1, int(round(dur * fps)))
    tmp = Path("/tmp") / f"ve_gl_{out_mp4.stem}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = Path("/tmp") / f"ve_glclip_{out_mp4.stem}.mp4"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=chrome,
            args=[
                "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist",
                "--allow-file-access-from-files", "--disable-gpu-sandbox",
            ],
        )
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html.as_uri(), wait_until="load")
        page.evaluate(
            """async ([opts]) => { await window.__init(opts); }""",
            [{
                "mode": gl_mode, "n": n, "seed": int(seed), "width": int(width), "height": int(height),
                "dur": float(dur), "textures": tex,
                "burst_s": float(params.get("burst_s") or 0.22),
                "rush_s": float(params.get("rush_s") or 0.20),
                "prompt_tex": prompt_tex,
            }],
        )
        for i in range(n_frames):
            t = i / float(fps)
            page.evaluate("""([t, dur]) => window.__seek(t, dur)""", [t, float(dur)])
            page.locator("canvas").screenshot(path=str(tmp / f"f{i:05d}.jpg"), type="jpeg", quality=88)
        browser.close()

    import subprocess
    nice = ["nice", "-n", "15"] if shutil.which("nice") else []
    subprocess.run([
        *nice, "ffmpeg", "-y", "-v", "error", "-threads", "2",
        "-framerate", str(fps), "-i", str(tmp / "f%05d.jpg"),
        "-vf", f"scale={width}:{height}:flags=bilinear",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
    ], check=False)
    shutil.rmtree(tmp, ignore_errors=True)
    if not tmp_mp4.is_file() or tmp_mp4.stat().st_size < 800:
        raise RuntimeError(f"webgl clip failed: {mode}")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tmp_mp4, out_mp4)
    tmp_mp4.unlink(missing_ok=True)
    return out_mp4


def render_webgl_frame(mode: str, t: float, dur: float, width: int, height: int,
                       seed: int = 7, **params) -> Image.Image:
    """Single-frame helper for tests (spins a short-lived Chrome). Slow; tests should cache."""
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="glframe_"))
    mp4 = tmp / "one.mp4"
    # Render 3 frames around t so ffmpeg has a GOP, then pick the middle.
    fps = 8
    render_webgl_clip(mode, max(0.4, dur), width, height, fps, mp4, seed=seed, params=params)
    idx = min(int(round(t * fps)), max(0, int(round(max(0.4, dur) * fps)) - 1))
    from subprocess import run
    jpg = tmp / "f.jpg"
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{idx / fps:.3f}", "-i", str(mp4),
         "-frames:v", "1", str(jpg)], check=False)
    im = Image.open(jpg).convert("RGBA") if jpg.is_file() else Image.new("RGBA", (width, height), (7, 9, 15, 255))
    shutil.rmtree(tmp, ignore_errors=True)
    return im
