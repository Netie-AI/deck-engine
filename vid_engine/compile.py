"""Compile `film.json` into a deterministic HyperFrames HTML composition (`index.html` + `compositions/*.html`).

Also builds a self-contained single-page `preview.html` (`window.__vidSeek(seconds)`) used by the Web UI
timeline scrubber and the zero-Node Playwright fallback renderer. No external network requests anywhere.
"""
from __future__ import annotations

import hashlib
import html as H
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import lipsync, pacing, presets, spec as spec_mod, style as style_mod
from . import tools

# Minimal deterministic GSAP-compatible paused timeline shim used when local gsap.min.js is unavailable.
GSAP_SHIM_JS = """(function(){
  if (window.gsap) return;
  function easeFn(name) {
    var n = String(name || 'power3.out');
    if (n === 'none' || n === 'linear') return function(p){ return p; };
    if (n === 'power2.out') return function(p){ return 1 - Math.pow(1 - p, 2); };
    if (n === 'power4.out') return function(p){ return 1 - Math.pow(1 - p, 4); };
    if (n === 'expo.out') return function(p){ return p >= 1 ? 1 : 1 - Math.pow(2, -10 * p); };
    if (n === 'power4.inOut') return function(p){ return p < 0.5 ? 8*p*p*p*p : 1 - Math.pow(-2*p + 2, 4)/2; };
    if (n === 'expo.inOut') return function(p){
      if (p <= 0) return 0; if (p >= 1) return 1;
      return p < 0.5 ? Math.pow(2, 20*p - 10)/2 : (2 - Math.pow(2, -20*p + 10))/2;
    };
    return function(p){ return 1 - Math.pow(1 - p, 3); };
  }
  function lerpNum(a, b, p) { return a + (b - a) * p; }
  function interpStr(a, b, p) {
    var sa = String(a), sb = String(b);
    var ra = /-?\\d+(?:\\.\\d+)?/g, ma = sa.match(ra) || [], mb = sb.match(ra) || [];
    if (!ma.length || ma.length !== mb.length) return p < 0.5 ? sa : sb;
    var idx = 0;
    return sb.replace(ra, function(){
      var v = lerpNum(parseFloat(ma[idx]), parseFloat(mb[idx]), p);
      idx++;
      return (Math.round(v * 1000) / 1000).toString();
    });
  }
  function applyVars(el, v) {
    if (!el) return;
    var tx = v.x || 0, ty = v.y || 0;
    var sx = v.scale !== undefined ? v.scale : (v.scaleX !== undefined ? v.scaleX : 1);
    var sy = v.scale !== undefined ? v.scale : (v.scaleY !== undefined ? v.scaleY : 1);
    var rot = v.rotation || 0;
    var tf = [];
    if (tx || ty) tf.push('translate3d(' + tx + 'px,' + ty + 'px,0)');
    if (sx !== 1 || sy !== 1) tf.push('scale(' + sx + ',' + sy + ')');
    if (rot) tf.push('rotate(' + rot + 'deg)');
    el.style.transform = tf.length ? tf.join(' ') : 'none';
    if (v.opacity !== undefined) el.style.opacity = String(v.opacity);
    if (v.filter !== undefined) el.style.filter = String(v.filter);
    if (v.clipPath !== undefined) el.style.clipPath = String(v.clipPath);
    if (v.borderRadius !== undefined) el.style.borderRadius = typeof v.borderRadius === 'number' ? v.borderRadius + 'px' : String(v.borderRadius);
  }
  function Timeline() { this._tweens = []; this._time = 0; }
  Timeline.prototype._els = function(sel, scope) {
    var root = scope || document;
    if (typeof sel === 'string') return Array.prototype.slice.call(root.querySelectorAll(sel));
    return sel ? [sel] : [];
  };
  Timeline.prototype.fromTo = function(sel, fromV, toV, pos) {
    var dur = Math.max(0.001, Number(toV.duration !== undefined ? toV.duration : 0.4));
    var st = Number(pos !== undefined ? pos : 0);
    this._tweens.push({ sel: sel, from: fromV, to: toV, start: st, dur: dur, ease: easeFn(toV.ease) });
    return this;
  };
  Timeline.prototype.set = function(sel, vars, pos) {
    return this.fromTo(sel, vars, Object.assign({}, vars, { duration: 0.001 }), pos || 0);
  };
  Timeline.prototype.duration = function() {
    var m = 0;
    for (var i = 0; i < this._tweens.length; i++) m = Math.max(m, this._tweens[i].start + this._tweens[i].dur);
    return m;
  };
  Timeline.prototype.seek = function(t, scope) {
    this._time = t;
    for (var i = 0; i < this._tweens.length; i++) {
      var tw = this._tweens[i];
      var els = this._els(tw.sel, scope);
      if (!els.length) continue;
      var rawP = t <= tw.start ? 0 : (t >= tw.start + tw.dur ? 1 : (t - tw.start) / tw.dur);
      var p = tw.ease(rawP);
      var cur = {};
      var keys = Object.keys(tw.from).concat(Object.keys(tw.to));
      for (var k = 0; k < keys.length; k++) {
        var key = keys[k];
        if (key === 'duration' || key === 'ease') continue;
        var a = tw.from[key], b = tw.to[key];
        if (a === undefined) a = b;
        if (b === undefined) b = a;
        cur[key] = (typeof a === 'number' && typeof b === 'number') ? lerpNum(a, b, p) : interpStr(a, b, p);
      }
      for (var e = 0; e < els.length; e++) applyVars(els[e], cur);
    }
    return this;
  };
  Timeline.prototype.time = function(t) { if (t === undefined) return this._time; this.seek(t); return this; };
  Timeline.prototype.progress = function(p) {
    var d = this.duration() || 1;
    if (p === undefined) return this._time / d;
    this.seek(p * d); return this;
  };
  Timeline.prototype.pause = function() { return this; };
  window.gsap = { timeline: function(){ return new Timeline(); } };
})();
"""


def _esc(s: object) -> str:
    return H.escape(str(s or ""), quote=True)


def _find_gsap_js() -> Path | None:
    cache = Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))
    c = cache / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js"
    return c if c.is_file() else None


def _find_bezel_screen_quad(rgb: np.ndarray) -> np.ndarray | None:
    """Detect the 4 corners `[tl, tr, br, bl]` of a bright rectangular device screen enclosed inside a dark bezel."""
    h, w, _ = rgb.shape
    luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    left_pts, right_pts = [], []
    for y in range(int(h * 0.05), int(h * 0.85), 3):
        row = luma[y]
        dark = row < 75.0
        bright = row > 140.0
        lx = None
        for x in range(int(w * 0.04) + 8, int(w * 0.48)):
            if bright[x] and dark[x - 7:x].sum() >= 4 and bright[x:min(w, x + 90)].mean() > 0.72:
                lx = x
                break
        if lx is None:
            continue
        rx = None
        for x in range(lx + 180, min(w - 10, lx + int(w * 0.58))):
            if dark[x] and dark[x:min(w, x + 8)].sum() >= 4 and bright[max(0, x - 60):x].mean() > 0.68:
                rx = x - 1
                break
        if rx is not None:
            left_pts.append((float(lx), float(y)))
            right_pts.append((float(rx), float(y)))

    if len(left_pts) < 20:
        return None
    lp, rp = np.asarray(left_pts), np.asarray(right_pts)
    ml, cl = np.polyfit(lp[:, 1], lp[:, 0], 1)
    mr, cr = np.polyfit(rp[:, 1], rp[:, 0], 1)

    x_mid_lo = int(np.median(lp[:, 0]) + 30)
    x_mid_hi = int(np.median(rp[:, 0]) - 30)
    top_pts, bot_pts = [], []
    for x in range(x_mid_lo, max(x_mid_lo + 10, x_mid_hi), 5):
        col = luma[:, x]
        dark = col < 75.0
        bright = col > 140.0
        ty = None
        for y in range(12, int(h * 0.45)):
            if bright[y] and dark[y - 8:y].sum() >= 4 and bright[y:min(h, y + 70)].mean() > 0.72:
                ty = y
                break
        by = None
        for y in range(int(h * 0.78), int(h * 0.25), -1):
            if bright[y] and dark[y + 1:min(h, y + 9)].sum() >= 4 and bright[max(0, y - 60):y].mean() > 0.68:
                by = y
                break
        if ty is not None:
            top_pts.append((float(x), float(ty)))
        if by is not None:
            bot_pts.append((float(x), float(by)))

    mt, ct = np.polyfit([p[0] for p in top_pts], [p[1] for p in top_pts], 1) if len(top_pts) >= 8 else (0.0, float(np.percentile(lp[:, 1], 2)))
    mb, cb_l = np.polyfit([p[0] for p in bot_pts], [p[1] for p in bot_pts], 1) if len(bot_pts) >= 8 else (0.0, float(np.percentile(lp[:, 1], 98)))

    def intersect(mv, cv, mh, ch):
        denom = 1.0 - mv * mh
        y = (mh * cv + ch) / (denom if abs(denom) > 1e-6 else 1.0)
        return [mv * y + cv, y]

    quad = np.array([
        intersect(ml, cl - 2, mt, ct - 2),
        intersect(mr, cr + 2, mt, ct - 2),
        intersect(mr, cr + 2, mb, cb_l + 2),
        intersect(ml, cl - 2, mb, cb_l + 2),
    ], dtype=np.float32)
    area_w = float(quad[1, 0] - quad[0, 0])
    area_h = float(quad[3, 1] - quad[0, 1])
    if area_w < w * 0.16 or area_h < h * 0.18:
        return None
    return quad


def _homography_coeffs(src_quad: np.ndarray, dst_quad: np.ndarray) -> tuple[float, ...]:
    a_mat, b_vec = [], []
    for (u, v), (x, y) in zip(src_quad, dst_quad):
        a_mat.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        a_mat.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        b_vec.extend([u, v])
    coeffs = np.linalg.solve(np.asarray(a_mat, dtype=np.float64), np.asarray(b_vec, dtype=np.float64))
    return tuple(float(c) for c in coeffs)


def _render_netie_screen_ui(di: dict, t_sec: float, ui_w: int = 840, ui_h: int = 540) -> Image.Image:
    """Render one frame of the live Netie product UI (with Netie emblem in the app header & staggered rows)."""
    im = Image.new("RGBA", (ui_w, ui_h), (12, 18, 30, 255))
    dr = ImageDraw.Draw(im)
    font_bold_p = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    font_reg_p = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
    try:
        f_hdr = ImageFont.truetype(font_bold_p, 25)
        f_ttl = ImageFont.truetype(font_bold_p, 26)
        f_dtl = ImageFont.truetype(font_reg_p, 19)
        f_tag = ImageFont.truetype(font_bold_p, 15)
    except Exception:
        f_hdr = f_ttl = f_dtl = f_tag = ImageFont.load_default()

    app_brand = str(di.get("app_brand") or "Netie")
    workspace = str(di.get("workspace") or "Order Desk")
    status_txt = str(di.get("status") or "Sorted at closing")

    # App header bar + Netie geometric 'N' mark
    dr.rectangle([(0, 0), (ui_w, 66)], fill=(17, 25, 42, 255))
    dr.rounded_rectangle([(22, 14), (58, 50)], radius=8, fill=(244, 162, 97, 255))
    dr.line([(31, 42), (31, 22), (49, 42), (49, 22)], fill=(12, 18, 30, 255), width=4)
    dr.text((72, 19), f"{app_brand}   {workspace}", fill=(248, 250, 252, 255), font=f_hdr)
    dr.rounded_rectangle([(ui_w - 208, 18), (ui_w - 22, 48)], radius=14, fill=(16, 185, 129, 52), outline=(52, 211, 153, 190), width=2)
    dr.text((ui_w - 192, 24), status_txt, fill=(52, 211, 153, 255), font=f_tag)

    palette = [(56, 189, 248), (251, 191, 36), (52, 211, 153)]
    for idx, r_obj in enumerate((di.get("rows") or [])[:3]):
        appear_t = 0.10 + idx * 0.24
        alpha = min(1.0, max(0.0, (t_sec - appear_t) / 0.20))
        if alpha <= 0.02:
            continue
        a_i = int(round(alpha * 255))
        y_slide = int(round((1.0 - alpha) * 10))
        y0 = 86 + idx * 142 + y_slide
        col = palette[idx % len(palette)]
        tag_s = str(r_obj.get("tag") or "ITEM")
        dr.rounded_rectangle([(22, y0), (ui_w - 22, y0 + 124)], radius=13, fill=(21, 30, 48, a_i), outline=(46, 60, 90, a_i), width=2)
        dr.rounded_rectangle([(40, y0 + 16), (40 + len(tag_s) * 10 + 22, y0 + 42)], radius=6, fill=(*col, int(0.20 * a_i)))
        dr.text((50, y0 + 21), tag_s, fill=(*col, a_i), font=f_tag)
        dr.text((40, y0 + 48), str(r_obj.get("title") or ""), fill=(248, 250, 252, a_i), font=f_ttl)
        dr.text((40, y0 + 84), str(r_obj.get("detail") or ""), fill=(203, 213, 225, a_i), font=f_dtl)
        dr.ellipse([(ui_w - 72, y0 + 45), (ui_w - 40, y0 + 77)], fill=(16, 185, 129, int(0.22 * a_i)), outline=(52, 211, 153, a_i), width=2)

    return im.filter(ImageFilter.GaussianBlur(radius=0.45))


def _phase_corr_shift(prev_gray: np.ndarray, cur_gray: np.ndarray) -> tuple[float, float]:
    """Sub-pixel 2D FFT phase correlation `(dx, dy)` between two float32 grayscale patches."""
    h, w = prev_gray.shape
    if h < 16 or w < 16:
        return 0.0, 0.0
    win_y = np.hanning(h).astype(np.float32)
    win_x = np.hanning(w).astype(np.float32)
    win = np.outer(win_y, win_x)
    a = (prev_gray - float(prev_gray.mean())) * win
    b = (cur_gray - float(cur_gray.mean())) * win
    if float(np.std(a)) < 1e-3 or float(np.std(b)) < 1e-3:
        return 0.0, 0.0
    fa = np.fft.fft2(a)
    fb = np.fft.fft2(b)
    cross = fa * np.conj(fb)
    denom = np.abs(cross)
    cross = np.where(denom > 1e-8, cross / denom, 0.0)
    corr = np.fft.fftshift(np.real(np.fft.ifft2(cross)))
    py, px = np.unravel_index(int(np.argmax(corr)), corr.shape)

    def _subpix(ym1: float, y0: float, yp1: float) -> float:
        d = 2.0 * (ym1 - 2.0 * y0 + yp1)
        return float(np.clip((ym1 - yp1) / d, -0.5, 0.5)) if abs(d) > 1e-6 else 0.0

    sub_x = _subpix(corr[py, (px - 1) % w], corr[py, px], corr[py, (px + 1) % w]) if 0 < px < w - 1 else 0.0
    sub_y = _subpix(corr[(py - 1) % h, px], corr[py, px], corr[(py + 1) % h, px]) if 0 < py < h - 1 else 0.0
    dx = (px + sub_x) - (w // 2)
    dy = (py + sub_y) - (h // 2)
    return -float(dx), -float(dy)


def _background_patches_shift(prev_gray: np.ndarray, cur_gray: np.ndarray) -> tuple[float, float]:
    """Estimate rigid background camera shift `(dx, dy)` from outer frame border regions (excluding center screen)."""
    h, w = prev_gray.shape
    patches = [
        (prev_gray[:int(h * 0.24), :], cur_gray[:int(h * 0.24), :]),
        (prev_gray[int(h * 0.18):int(h * 0.82), :int(w * 0.24)], cur_gray[int(h * 0.18):int(h * 0.82), :int(w * 0.24)]),
        (prev_gray[int(h * 0.18):int(h * 0.82), int(w * 0.76):], cur_gray[int(h * 0.18):int(h * 0.82), int(w * 0.76):]),
    ]
    shifts = [_phase_corr_shift(p0, p1) for p0, p1 in patches if p0.shape[0] >= 20 and p0.shape[1] >= 20]
    if not shifts:
        return _phase_corr_shift(prev_gray, cur_gray)
    return float(np.median([s[0] for s in shifts])), float(np.median([s[1] for s in shifts]))


def measure_background_motion_px(src_path: Path, ss: float = 0.0, dur: float = 2.5, sample_fps: float = 12.0) -> float:
    """Measure median per-frame camera motion (`px/frame` at 1280px width) on `src_path`."""
    if not src_path.is_file() or not tools.ffmpeg():
        return 0.0
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    w_s, h_s = 640, 360
    proc = subprocess.run([
        *nice_p, tools.ff(), "-v", "error", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{max(0.5, min(dur, 3.0)):.2f}",
        "-i", str(src_path), "-vf", f"fps={sample_fps:.1f},scale={w_s}:{h_s}", "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ], capture_output=True, check=False)
    buf = proc.stdout
    frame_sz = w_s * h_s
    if not buf or len(buf) < frame_sz * 2:
        return 0.0
    n_f = len(buf) // frame_sz
    frames = np.frombuffer(buf[:n_f * frame_sz], dtype=np.uint8).reshape((n_f, h_s, w_s)).astype(np.float32)
    scale_to_720p = 1280.0 / float(w_s)
    mags = []
    for i in range(n_f - 1):
        dx, dy = _background_patches_shift(frames[i], frames[i + 1])
        mags.append(math.hypot(dx, dy) * scale_to_720p)
    return round(float(np.median(mags)), 3) if mags else 0.0


def measure_pin_jitter_px(src_path: Path, ss: float = 0.0, dur: float = 2.5, sample_fps: float = 12.0) -> dict:
    """Measure corner-pin residual (`px/frame`) of bezel quad tracking against background optical feature flow."""
    if not src_path.is_file() or not tools.ffmpeg():
        return {"bg_motion_px": 0.0, "corner_residual_px": 0.0, "quad_frames": 0}
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-pinqc-") as tmp_s:
        tmp = Path(tmp_s)
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{max(0.6, min(dur, 3.0)):.2f}",
            "-i", str(src_path), "-vf", f"fps={sample_fps:.1f},scale=640:360", "-q:v", "2", str(tmp / "f%03d.jpg"),
        ], check=False)
        fps_list = sorted(tmp.glob("f*.jpg"))
        if len(fps_list) < 3:
            return {"bg_motion_px": 0.0, "corner_residual_px": 0.0, "quad_frames": 0}

        rgbs = [np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) for p in fps_list]
        grays = [0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2] for a in rgbs]
        quads = [_find_bezel_screen_quad(a) for a in rgbs]
        scale_720 = 2.0  # 640 -> 1280

        bg_mags: list[float] = []
        residuals: list[float] = []
        valid_q = sum(1 for q in quads if q is not None)
        for i in range(len(rgbs) - 1):
            dx_bg, dy_bg = _background_patches_shift(grays[i], grays[i + 1])
            bg_mags.append(math.hypot(dx_bg, dy_bg) * scale_720)
            if quads[i] is not None and quads[i + 1] is not None:
                dq = quads[i + 1] - quads[i]  # (4, 2)
                flow = np.array([dx_bg, dy_bg], dtype=np.float32)
                err = np.linalg.norm((dq - flow[None, :]) * scale_720, axis=1)
                residuals.append(float(np.sqrt(np.mean(err ** 2))))

        bg_med = round(float(np.median(bg_mags)), 3) if bg_mags else 0.0
        # If bezel quad couldn't even lock consistently across frames on a moving clip, residual equals camera motion
        res_rms = round(float(np.sqrt(np.mean(np.asarray(residuals) ** 2))), 3) if residuals else bg_med
        return {"bg_motion_px": bg_med, "corner_residual_px": res_rms, "quad_frames": valid_q}


def auto_crop_demo_panel(demo_path: Path, dst_w: int, dst_h: int, dur: float, fps: int, out_mp4: Path) -> dict:
    """Inspect a live screen recording (`demo_path`), strip outer browser/OS bars & letterbox margins,
    auto-crop to the active product UI panel at exact `dst_w:dst_h` aspect, and encode crisp MP4.
    """
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-democrop-") as tmp_s:
        tmp = Path(tmp_s)
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-i", str(demo_path),
            "-vf", "fps=2", "-frames:v", "6", "-q:v", "2", str(tmp / "d%02d.jpg"),
        ], check=False)
        dfiles = sorted(tmp.glob("d*.jpg"))
        if not dfiles:
            raise RuntimeError(f"Could not decode demo recording: {demo_path}")

        arrs = [np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) for p in dfiles]
        sh, sw = arrs[0].shape[:2]
        # Combine spatial UI edge density + temporal UI interaction to locate the active panel
        gray0 = 0.299 * arrs[0][..., 0] + 0.587 * arrs[0][..., 1] + 0.114 * arrs[0][..., 2]
        gy, gx = np.gradient(gray0)
        edge = np.hypot(gx, gy)
        temp_diff = np.zeros_like(gray0)
        for k in range(len(arrs) - 1):
            gk0 = 0.299 * arrs[k][..., 0] + 0.587 * arrs[k][..., 1] + 0.114 * arrs[k][..., 2]
            gk1 = 0.299 * arrs[k + 1][..., 0] + 0.587 * arrs[k + 1][..., 1] + 0.114 * arrs[k + 1][..., 2]
            temp_diff += np.abs(gk1 - gk0)

        sal = edge * 0.55 + temp_diff * 2.5
        # Trim top browser/title bar (top 6% if low temporal activity) & outer uniform letterbox margins
        row_sal = sal.mean(axis=1)
        col_sal = sal.mean(axis=0)
        r_thresh = max(1.2, float(np.percentile(row_sal, 18)))
        c_thresh = max(1.2, float(np.percentile(col_sal, 18)))
        act_rows = np.where(row_sal > r_thresh)[0]
        act_cols = np.where(col_sal > c_thresh)[0]

        if act_rows.size >= 16 and act_cols.size >= 16:
            y0 = max(0, int(np.percentile(act_rows, 2)) - int(sh * 0.03))
            y1 = min(sh, int(np.percentile(act_rows, 98)) + int(sh * 0.03))
            x0 = max(0, int(np.percentile(act_cols, 2)) - int(sw * 0.03))
            x1 = min(sw, int(np.percentile(act_cols, 98)) + int(sw * 0.03))
        else:
            x0, y0, x1, y1 = 0, 0, sw, sh

        # Fit bounding box cleanly to target `dst_w / dst_h` aspect without stretching!
        target_ar = dst_w / float(max(1, dst_h))
        cw, ch = max(64, x1 - x0), max(64, y1 - y0)
        cx, cy = x0 + cw * 0.5, y0 + ch * 0.5
        if (cw / float(ch)) > target_ar:
            new_h = min(sh, int(round(cw / target_ar)))
            new_w = min(sw, int(round(new_h * target_ar)))
        else:
            new_w = min(sw, int(round(ch * target_ar)))
            new_h = min(sh, int(round(new_w / target_ar)))

        # Ensure even dimensions for yuv420p encoding
        new_w = max(64, (new_w // 2) * 2)
        new_h = max(64, (new_h // 2) * 2)
        fx0 = max(0, min(sw - new_w, int(round(cx - new_w * 0.5))))
        fy0 = max(0, min(sh - new_h, int(round(cy - new_h * 0.5))))

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        vf = f"crop={new_w}:{new_h}:{fx0}:{fy0},scale={dst_w}:{dst_h}:flags=lanczos,fps={fps},format=yuv420p"
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-stream_loop", "-1", "-t", f"{dur + 0.25:.3f}", "-i", str(demo_path),
            "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out_mp4),
        ], check=True)
        return {"crop_rect": [fx0, fy0, new_w, new_h], "src_size": [sw, sh], "out_mp4": out_mp4}


def static_pin_screen_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                           fps: int, device_insert: dict, grade: dict | None, out_mp4: Path,
                           max_bg_motion_px: float = 0.50) -> dict:
    """Method (b): Static corner pin on a verified locked-off tripod shot (`<= 0.5 px/frame` motion).

    Uses ONE constant 4-corner quad (zero tracking swim!), plus matched optical blur, sensor grain & screen glow.
    """
    bg_motion = measure_background_motion_px(src_path, ss=ss, dur=dur)
    if bg_motion > max_bg_motion_px:
        return {"applied": False, "bg_motion_px": bg_motion, "corner_residual_px": bg_motion, "reason": "camera_moving"}

    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-staticpin-") as tmp_s:
        tmp = Path(tmp_s)
        in_dir, out_frames = tmp / "in", tmp / "out"
        in_dir.mkdir()
        out_frames.mkdir()
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur + 0.25:.3f}",
            "-i", str(src_path), "-vf", f"fps={fps}", "-q:v", "2", str(in_dir / "f%04d.jpg"),
        ], check=True)
        frame_files = sorted(in_dir.glob("f*.jpg"))
        if not frame_files:
            return {"applied": False, "bg_motion_px": bg_motion, "corner_residual_px": 0.0, "reason": "no_frames"}

        sample_q = []
        for fi in range(0, len(frame_files), max(1, len(frame_files) // 6)):
            q = _find_bezel_screen_quad(np.asarray(Image.open(frame_files[fi]).convert("RGB"), dtype=np.float32))
            if q is not None:
                sample_q.append(q)
        if not sample_q:
            return {"applied": False, "bg_motion_px": bg_motion, "corner_residual_px": 0.0, "reason": "no_bezel_quad"}

        # ONE strictly static quad across the entire shot -- zero per-frame corner drift!
        static_quad = np.median(np.stack(sample_q, axis=0), axis=0).astype(np.float32)
        src_q = np.array([[0, 0], [840, 0], [840, 540], [0, 540]], dtype=np.float32)
        coeffs = _homography_coeffs(src_q, static_quad)

        first_im = Image.open(frame_files[0]).convert("RGB")
        fw, fh = first_im.size
        # Measure native sensor grain sigma on a smooth patch of frame 0
        f0_arr = np.asarray(first_im, dtype=np.float32)
        grain_sigma = float(np.clip(np.std(f0_arr[:40, :40] - np.mean(f0_arr[:40, :40], axis=(0, 1))), 1.2, 3.8))

        mask_sharp = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mask_sharp).polygon([tuple(pt) for pt in static_quad], fill=236)
        mask_soft = mask_sharp.filter(ImageFilter.GaussianBlur(radius=0.8))
        glow_mask = np.asarray(mask_sharp.filter(ImageFilter.GaussianBlur(radius=11)), dtype=np.float32) / 255.0

        ui_cache: dict[int, Image.Image] = {}
        rng = np.random.default_rng(77)
        mean_cx = float(static_quad[:, 0].mean())
        target_ratio = width / float(height)
        src_ratio = fw / float(fh)

        for fi, fp in enumerate(frame_files):
            t_sec = fi / float(fps)
            bucket = min(15, int(t_sec * 12))
            if bucket not in ui_cache:
                # Matched optical softness (`radius=0.60`)
                ui_cache[bucket] = _render_netie_screen_ui(device_insert, t_sec, 840, 540).filter(ImageFilter.GaussianBlur(radius=0.60))
            warped = ui_cache[bucket].transform((fw, fh), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
            base_im = Image.open(fp).convert("RGB")
            comp_pil = Image.composite(warped.convert("RGB"), base_im, mask_soft)

            # Add subtle screen glow bloom + matched sensor grain inside pinned quad
            comp_arr = np.asarray(comp_pil, dtype=np.float32)
            glow_tint = np.array([38.0, 62.0, 96.0], dtype=np.float32)
            edge_only = np.clip(glow_mask - (np.asarray(mask_sharp, dtype=np.float32) / 255.0), 0.0, 1.0)
            comp_arr += edge_only[:, :, None] * glow_tint * 0.28
            noise = rng.normal(0.0, grain_sigma, size=(fh, fw, 1)).astype(np.float32)
            comp_arr += noise * (np.asarray(mask_soft, dtype=np.float32)[:, :, None] / 255.0) * 0.55
            comp_final = Image.fromarray(np.clip(comp_arr, 0, 255).astype(np.uint8))

            if abs(src_ratio - target_ratio) > 0.02:
                if src_ratio > target_ratio:
                    crop_w = int(round(fh * target_ratio))
                    x0 = max(0, min(fw - crop_w, int(round(mean_cx - crop_w * 0.48))))
                    comp_final = comp_final.crop((x0, 0, x0 + crop_w, fh))
                else:
                    crop_h = int(round(fw / target_ratio))
                    y0 = max(0, (fh - crop_h) // 2)
                    comp_final = comp_final.crop((0, y0, fw, y0 + crop_h))
            comp_final.resize((width, height), Image.Resampling.LANCZOS).save(out_frames / f"f{fi:04d}.jpg", quality=93)

        g = grade or {}
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-framerate", str(fps), "-i", str(out_frames / "f%04d.jpg"),
            "-vf", f"eq=contrast={float(g.get('contrast', 1.04)):.2f}:saturation={float(g.get('saturation', 1.03)):.2f},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", str(out_mp4),
        ], check=True)
        return {"applied": True, "mode": "locked_pin", "bg_motion_px": bg_motion, "corner_residual_px": bg_motion}


def defocus_screen_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                        fps: int, grade: dict | None, out_mp4: Path) -> Path:
    """Method (c) lead-in: softly defocus the OTS shot (`gblur=sigma=8`) before hard-cutting to crisp cutaway."""
    g = grade or {}
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},gblur=sigma=8,"
        f"eq=brightness=-0.06:contrast={float(g.get('contrast', 1.02)):.2f}:saturation=0.92,"
        f"fps={fps},format=yuv420p"
    )
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
        "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur + 0.25:.3f}",
        "-i", str(src_path), "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out_mp4),
    ], check=True)
    return out_mp4


def track_and_pin_screen_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                              fps: int, device_insert: dict, grade: dict | None, out_mp4: Path) -> bool:
    """Planar-track a real physical laptop/tablet screen in `src_path` and corner-pin live Netie UI onto it.

    Returns `True` when a physical bezel-enclosed screen was tracked and composited into `out_mp4`;
    returns `False` when `src_path` has no physical bright-bezel screen (caller falls back to HTML overlay).
    """
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-track-") as tmp_s:
        tmp = Path(tmp_s)
        in_dir = tmp / "in"
        out_frames = tmp / "out"
        in_dir.mkdir()
        out_frames.mkdir()

        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur + 0.25:.3f}",
            "-i", str(src_path), "-vf", f"fps={fps}", "-q:v", "2", str(in_dir / "f%04d.jpg"),
        ], check=True)
        frame_files = sorted(in_dir.glob("f*.jpg"))
        if not frame_files:
            return False

        # Sample every 5th frame for bezel quad detection, then interpolate & smooth across all frames
        n_f = len(frame_files)
        sampled_idx = list(range(0, n_f, 5))
        if (n_f - 1) not in sampled_idx:
            sampled_idx.append(n_f - 1)
        valid_quads: list[tuple[int, np.ndarray]] = []
        for fi in sampled_idx:
            arr = np.asarray(Image.open(frame_files[fi]).convert("RGB"), dtype=np.float32)
            q = _find_bezel_screen_quad(arr)
            if q is not None:
                valid_quads.append((fi, q))

        if len(valid_quads) < max(2, len(sampled_idx) // 2):
            return False

        # Interpolate 4x2 corner coordinates across all `n_f` frames and smooth with 5-tap box filter
        all_quads = np.zeros((n_f, 4, 2), dtype=np.float32)
        vx = np.array([k for k, _ in valid_quads], dtype=np.float32)
        for ci in range(4):
            for xy in range(2):
                vy = np.array([q[ci, xy] for _, q in valid_quads], dtype=np.float32)
                interp = np.interp(np.arange(n_f, dtype=np.float32), vx, vy)
                if n_f >= 5:
                    pad = np.pad(interp, (2, 2), mode="edge")
                    interp = np.convolve(pad, np.ones(5, dtype=np.float32) / 5.0, mode="valid")
                all_quads[:, ci, xy] = interp

        src_q = np.array([[0, 0], [840, 0], [840, 540], [0, 540]], dtype=np.float32)
        # Cache UI images at 0.1s steps so row animations render smoothly without redundant font rasterizing
        ui_cache: dict[int, Image.Image] = {}
        first_im = Image.open(frame_files[0]).convert("RGB")
        fw, fh = first_im.size
        # Compute crop window centered on the tracked screen's mean horizontal center so 4:5 keeps the full laptop!
        mean_cx = float(all_quads[:, :, 0].mean())
        target_ratio = width / float(height)
        src_ratio = fw / float(fh)

        for fi, fp in enumerate(frame_files):
            t_sec = fi / float(fps)
            bucket = min(15, int(t_sec * 12))
            if bucket not in ui_cache:
                ui_cache[bucket] = _render_netie_screen_ui(device_insert, t_sec, 840, 540)
            ui_img = ui_cache[bucket]
            base_im = Image.open(fp).convert("RGB")
            q = all_quads[fi]
            coeffs = _homography_coeffs(src_q, q)
            warped = ui_img.transform((fw, fh), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
            mask = Image.new("L", (fw, fh), 0)
            ImageDraw.Draw(mask).polygon([tuple(pt) for pt in q], fill=232)  # 91% UI + 9% real glass reflection
            comp = Image.composite(warped.convert("RGB"), base_im, mask)

            if abs(src_ratio - target_ratio) > 0.02:
                if src_ratio > target_ratio:
                    crop_w = int(round(fh * target_ratio))
                    x0 = max(0, min(fw - crop_w, int(round(mean_cx - crop_w * 0.46))))
                    comp = comp.crop((x0, 0, x0 + crop_w, fh))
                else:
                    crop_h = int(round(fw / target_ratio))
                    y0 = max(0, (fh - crop_h) // 2)
                    comp = comp.crop((0, y0, fw, y0 + crop_h))
            comp = comp.resize((width, height), Image.Resampling.LANCZOS)
            comp.save(out_frames / f"f{fi:04d}.jpg", quality=93)

        g = grade or {}
        contrast = float(g.get("contrast", 1.04))
        sat = float(g.get("saturation", 1.03))
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-framerate", str(fps), "-i", str(out_frames / "f%04d.jpg"),
            "-vf", f"eq=contrast={contrast:.2f}:saturation={sat:.2f},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", str(out_mp4),
        ], check=True)
        return True


def prepare_footage_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                         fps: int, grade: dict | None, out_mp4: Path,
                         slow_motion: float = 1.0, clean_plate: bool = False) -> Path:
    """Scale/crop `src_path` to exact `(width, height)`, support slow-motion & clean end-plates, and encode MP4."""
    g = grade or {}
    warmth = float(g.get("warmth", 1.04))
    contrast = float(g.get("contrast", 1.04))
    sat = float(g.get("saturation", 0.80 if clean_plate else 1.03))
    bright = -0.22 if clean_plate else 0.0
    rs = round((warmth - 1.0) * 0.45 + float(g.get("grade_rs", 0.0)), 3)
    bs = round(-rs * 0.75, 3)
    vig = ",vignette=PI/6" if g.get("vignette", True) else ""
    slow_pts = f"setpts={1.0 / max(0.45, min(1.0, float(slow_motion))):.3f}*PTS," if slow_motion and slow_motion < 0.98 else ""
    blur_plate = ",gblur=sigma=6" if clean_plate else ""
    vf = (
        f"{slow_pts}"
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},"
        f"unsharp=5:5:0.35:5:5:0.0{blur_plate},"
        f"eq=brightness={bright:.2f}:contrast={contrast:.2f}:saturation={sat:.2f},"
        f"colorbalance=rs={rs:.3f}:gs=0.008:bs={bs:.3f}{vig},"
        f"fps={fps},format=yuv420p"
    )
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
        "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur + 0.25:.3f}",
        "-i", str(src_path), "-vf", vf, "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out_mp4),
    ], check=True)
    return out_mp4


def key_greenscreen_clip(clip_path: Path, capture_path: Path, dst_rect: list[int],
                         dur: float, width: int, height: int, fps: int, out_mp4: Path) -> Path:
    """Chroma-key `#00FF00` screen, despill, and composite real capture cleanly via FFmpeg."""
    rx, ry, rw, rh = [int(v) for v in dst_rect]
    px, py, pw, ph = max(0, rx - 8), max(0, ry - 8), rw + 16, rh + 16
    is_img = capture_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    cap_in = (["-loop", "1", "-t", str(dur), "-i", str(capture_path)] if is_img
              else ["-stream_loop", "-1", "-t", str(dur), "-i", str(capture_path)])
    graph = (
        f"[0:v]scale={width}:{height}:flags=lanczos,format=rgba[fg];"
        f"color=c=black:s={width}x{height}:r={fps}:d={dur},format=rgba[bg];"
        f"[1:v]scale={pw}:{ph}:flags=lanczos,format=rgba[cap];"
        f"[bg][cap]overlay={px}:{py}:shortest=1[plate];"
        f"[fg]colorkey=0x00FF00:0.34:0.10,despill=type=green[keyed];"
        f"[plate][keyed]overlay=0:0:shortest=1,fps={fps},format=yuv420p[vout]"
    )
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [*nice_p, tools.ff(), "-y", "-v", "error", "-t", str(dur), "-i", str(clip_path), *cap_in,
         "-filter_complex", graph, "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "16", str(out_mp4)],
        check=True,
    )
    return out_mp4


def _motion_tweens_js(target_sel: str, motion_name: str, dur: float, bpm: float, start_offset: float = 0.04) -> list[str]:
    """Generate deterministic `tl.fromTo(...)` statements for a motion preset."""
    lines: list[str] = []
    if motion_name == "scale_slam":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0, scale: 2.25 }}, '
            f'{{ opacity: 1, scale: 1, duration: 0.20, ease: "power4.out" }}, {start_offset:.3f});'
        )
    elif motion_name == "blur_reveal":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0, filter: "blur(10px)" }}, '
            f'{{ opacity: 1, filter: "blur(0px)", duration: 0.28, ease: "power3.out" }}, {start_offset:.3f});'
        )
    elif motion_name == "logo_swipe":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0, x: -48 }}, '
            f'{{ opacity: 1, x: 0, duration: 0.34, ease: "power4.out" }}, {start_offset + 0.08:.3f});'
        )
    elif motion_name == "logo_morph":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0, scale: 0.72 }}, '
            f'{{ opacity: 1, scale: 1, duration: 0.46, ease: "expo.out" }}, {start_offset:.3f});'
        )
    elif motion_name == "mask_wipe_type":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ clipPath: "inset(0% 100% 0% 0%)", opacity: 1 }}, '
            f'{{ clipPath: "inset(0% 0% 0% 0%)", opacity: 1, duration: 0.42, ease: "expo.out" }}, {start_offset:.3f});'
        )
    elif motion_name == "kinetic_rise":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0, y: 42 }}, '
            f'{{ opacity: 1, y: 0, duration: 0.34, ease: "power3.out" }}, {start_offset:.3f});'
        )
    elif motion_name == "hard_cuts_beat":
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 1, scale: 1.05 }}, '
            f'{{ opacity: 1, scale: 1.0, duration: 0.16, ease: "power3.out" }}, 0);'
        )
    else:  # ken_burns / default
        lines.append(
            f'tl.fromTo("{target_sel}", {{ opacity: 0.92, scale: 1.0 }}, '
            f'{{ opacity: 1, scale: 1.05, duration: {max(0.4, dur - 0.08):.3f}, ease: "none" }}, 0);'
        )
    return lines


def _transition_markup_and_js(comp_id: str, trn: str, accent: str, accent2: str, dur: float) -> tuple[str, list[str]]:
    if trn == "logo_swipe":
        clip_dur = round(min(0.48, max(0.24, dur * 0.25)), 3)
        html = (
            f'<div id="{comp_id}-swipe-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-swipe-bar" style="position:absolute;inset:0;'
            f'background:linear-gradient(90deg, {accent}, {accent2});"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-swipe-bar", {{ clipPath: "inset(0% 100% 0% 0%)" }}, '
            f'{{ clipPath: "inset(0% 0% 0% 100%)", duration: {max(0.18, clip_dur - 0.04):.3f}, ease: "power4.inOut" }}, 0);'
        ]
        return html, js
    if trn in ("dip_white", "dip_dark", "light_flash"):
        clip_dur = round(min(0.22, max(0.10, dur * 0.14)), 3)
        fill = "#FFFFFF" if trn == "dip_white" else ("#0B0F17" if trn == "dip_dark" else accent)
        html = (
            f'<div id="{comp_id}-flash-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-flash-box" style="position:absolute;inset:0;background:{fill};"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-flash-box", {{ opacity: 0.72 }}, '
            f'{{ opacity: 0, duration: {max(0.08, clip_dur - 0.02):.3f}, ease: "power2.out" }}, 0);'
        ]
        return html, js
    if trn == "iris":
        clip_dur = round(min(0.42, max(0.22, dur * 0.22)), 3)
        html = (
            f'<div id="{comp_id}-iris-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-iris-box" style="position:absolute;inset:0;background:{accent};'
            f'clip-path:circle(0% at 50% 50%);"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-iris-box", {{ clipPath: "circle(0% at 50% 50%)", opacity: 0.85 }}, '
            f'{{ clipPath: "circle(80% at 50% 50%)", opacity: 0, duration: {max(0.16, clip_dur):.3f}, ease: "power3.out" }}, 0);'
        ]
        return html, js
    if trn in ("explode", "implode", "particle_burst"):
        clip_dur = round(min(0.36, max(0.18, dur * 0.16)), 3)
        html = (
            f'<div id="{comp_id}-burst-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-burst-box" style="position:absolute;inset:0;'
            f'background:radial-gradient(circle at 50% 48%, {accent}cc 0%, transparent 62%);"></div></div>'
        )
        ease = "power4.out" if trn == "explode" else ("power4.in" if trn == "implode" else "power3.out")
        start_op = "0.0" if trn == "implode" else "0.72"
        end_op = "0.72" if trn == "implode" else "0.0"
        js = [
            f'tl.fromTo("#{comp_id}-burst-box", {{ opacity: {start_op}, scale: {0.2 if trn != "implode" else 1.4} }}, '
            f'{{ opacity: {end_op}, scale: {1.6 if trn != "implode" else 0.15}, duration: {max(0.14, clip_dur):.3f}, ease: "{ease}" }}, 0);'
        ]
        return html, js
    if trn == "arc_wipe":
        clip_dur = round(min(0.40, max(0.22, dur * 0.20)), 3)
        html = (
            f'<div id="{comp_id}-arc-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-arc-box" style="position:absolute;inset:0;background:{accent};'
            f'clip-path:ellipse(0% 12% at 50% 50%);"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-arc-box", {{ clipPath: "ellipse(0% 8% at 50% 50%)", opacity: 0.9 }}, '
            f'{{ clipPath: "ellipse(90% 55% at 50% 50%)", opacity: 0, duration: {max(0.18, clip_dur):.3f}, ease: "power3.inOut" }}, 0);'
        ]
        return html, js
    if trn == "flash_cut":
        clip_dur = round(min(0.22, max(0.12, dur * 0.15)), 3)
        html = (
            f'<div id="{comp_id}-flash-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-flash-box" style="position:absolute;inset:0;background:{accent};"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-flash-box", {{ opacity: 0.55 }}, '
            f'{{ opacity: 0, duration: {max(0.10, clip_dur - 0.02):.3f}, ease: "power2.out" }}, 0);'
        ]
        return html, js
    if trn == "wipe":
        clip_dur = round(min(0.36, max(0.20, dur * 0.2)), 3)
        html = (
            f'<div id="{comp_id}-wipe-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;pointer-events:none;z-index:40;">'
            f'<div id="{comp_id}-wipe-box" style="position:absolute;left:0;top:0;bottom:0;width:8px;background:{accent};"></div></div>'
        )
        js = [
            f'tl.fromTo("#{comp_id}-wipe-box", {{ x: 0, opacity: 1 }}, '
            f'{{ x: 1920, opacity: 0, duration: {max(0.15, clip_dur - 0.03):.3f}, ease: "power3.out" }}, 0);'
        ]
        return html, js
    return "", []


def _word_spans(comp_id: str, prefix: str, text: str) -> tuple[str, int]:
    words = [w for w in str(text or "").split(" ") if w]
    if not words:
        return "", 0
    spans = " ".join(
        f'<span id="{comp_id}-{prefix}-w{i}" style="display:inline-block;">{_esc(w)}</span>'
        for i, w in enumerate(words)
    )
    return spans, len(words)


def _own_type(sc: dict, c: dict, W: int, H_px: int, on_film: bool) -> tuple[dict, int]:
    """Colours and type size of one own-words shot: type as large as the line allows, the first and last shot on the
    dark side of a light look, white over a clip."""
    text = str(sc.get("headline") or "")
    wide = sum(1.0 if ord(ch) > 0x2E7F else 0.54 for ch in text) or 1.0
    room, tall = W * 0.78, H_px * 0.46
    px = int(min(W, H_px) * 0.17)
    while px > 40 and math.ceil(wide * px / room * 1.08) * px * 1.14 > tall:
        px -= 2
    if wide <= 10 and " " not in text and room / wide * .97 >= min(W, H_px) * .09:      # a short line stays one line
        px = min(px, int(room / wide * .97))
    px = min(px, int(room / max((sum(1.0 if ord(ch) > 0x2E7F else 0.6 for ch in w) for w in re.findall(r"[^\s\u2e80-\uffff]+", text)), default=1) or px))
    if on_film:
        return {**c, "ink": "#FFFFFF", "muted": "#E5E7EB", "accent": "#FFD08A", "bg": "#0B0F17"}, px
    if sc.get("template") == "kinetic_card" and style_mod.luminance(c["bg"]) > 0.5:
        light = c["accent2"] if style_mod.contrast_ratio(c["accent2"], c["ink"]) >= 4.5 else "#FFD08A"
        return {**c, "bg": c["ink"], "ink": c["bg"], "muted": c["line"], "accent": light}, px
    return c, px


def _scene_subcomposition(comp_id: str, sc: dict, st: dict, ep: dict,
                          meta: dict, media_rel: str | None) -> tuple[str, str, list[str]]:
    """Build `(template_html, inline_body_html, js_lines)` for one scene."""
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    portrait = H_px > W
    dur = round(float(sc.get("dur", 4.0)), 3)
    clip_dur = dur

    c = st["colors"]
    f = st["fonts"]
    bpm = float(st["motion"].get("bpm") or 112.0)
    tpl = sc.get("template", "stage_plate")
    mot = sc.get("motion") or st["motion"]["default_motion"]
    trn = sc.get("transition") or "cut"
    brand = st["brand"]

    pad_x = int(W * (0.09 if portrait else 0.10))
    pad_y = int(H_px * (0.12 if portrait else 0.12))
    h1_px = int(short_edge * (0.064 if portrait else 0.068))
    sub_px = int(short_edge * (0.030 if portrait else 0.030))
    kick_px = int(short_edge * 0.022)

    own = "no_caption" in sc                       # a film from the person's own lines (plain.py)
    if own:
        c, h1_px = _own_type(sc, c, W, H_px, bool(media_rel))
        kick_px = int(short_edge * 0.036)
    js: list[str] = []
    trn_html, trn_js = _transition_markup_and_js(comp_id, trn, c["accent"], c["accent2"], dur)
    js.extend(trn_js)

    bg_decor = (
        "" if media_rel else
        f'<div data-layout-ignore style="position:absolute;inset:0;background:'
        f'radial-gradient(circle at 78% 22%, {c["accent"]}26 0%, transparent 52%),'
        f'radial-gradient(circle at 18% 82%, {c["accent2"]}1F 0%, transparent 48%),'
        f'{c["bg"]};"></div>'
        f'<div data-layout-ignore style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{int(H_px*0.07)}px;'
        f'height:1px;background:{c["line"]};opacity:0.55;"></div>'
    )

    media_html = ""
    if media_rel:
        ext = Path(media_rel).suffix.lower()
        if ext in {".mp4", ".webm", ".mov"}:
            media_html = (
                f'<video id="{comp_id}-vid" class="clip" data-start="0" data-duration="{clip_dur}" '
                f'src="{_esc(media_rel)}" muted playsinline '
                f'style="position:absolute;left:0;top:0;width:{W}px;height:{H_px}px;object-fit:cover;z-index:2;"></video>'
                f'<div data-layout-ignore style="position:absolute;inset:0;z-index:3;pointer-events:none;'
                f'background:linear-gradient(180deg, rgba(8,10,15,0.46) 0%, rgba(8,10,15,0.06) 28%, '
                f'rgba(8,10,15,0.10) 64%, rgba(8,10,15,0.68) 100%);"></div>'
            )
        else:
            media_html = (
                f'<img id="{comp_id}-img" class="clip" data-start="0" data-duration="{clip_dur}" '
                f'src="{_esc(media_rel)}" alt="" '
                f'style="position:absolute;left:0;top:0;width:{W}px;height:{H_px}px;object-fit:cover;z-index:2;">'
            )

    if own and media_html:                          # words over a clip: a scrim that keeps them readable on a bright picture
        media_html += ('<div data-layout-ignore style="position:absolute;inset:0;z-index:4;pointer-events:none;background:'
                       'linear-gradient(90deg, rgba(8,10,15,0.74) 0%, rgba(8,10,15,0.58) 60%, rgba(8,10,15,0.36) 100%);"></div>')
    body_blocks: list[str] = [bg_decor, media_html, trn_html]

    if tpl == "footage_shot":
        badge_txt = _esc(sc.get("badge") or "")
        headline_raw = str(sc.get("headline") or "").strip()
        subline_parts = [p.strip() for p in re.split(r"[\n|]|  ·  ", str(sc.get("subline") or "")) if p.strip()]

        overlay_parts: list[str] = []
        if badge_txt:
            overlay_parts.append(
                f'<div id="{comp_id}-badge" style="position:absolute;left:{pad_x}px;top:{int(H_px*0.065)}px;'
                f'padding:6px 14px;border-radius:999px;background:rgba(10,12,18,0.58);'
                f'border:1px solid rgba(255,255,255,0.22);color:#F8FAFC;font-family:\'{f["body"]}\',sans-serif;'
                f'font-size:{int(short_edge*0.019)}px;font-weight:600;letter-spacing:0.03em;">{badge_txt}</div>'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-badge", {{ opacity: 0 }}, '
                f'{{ opacity: 0.92, duration: 0.30, ease: "power2.out" }}, 0.10);'
            )
        if headline_raw:
            spans, nw = _word_spans(comp_id, "fhw", headline_raw)
            overlay_parts.append(
                f'<div id="{comp_id}-fhead" style="position:absolute;left:{pad_x}px;right:{pad_x}px;'
                f'top:{int(H_px*0.14)}px;color:#FFFFFF;font-family:\'{f["title"]}\',sans-serif;'
                f'font-size:{int(h1_px*0.78)}px;font-weight:700;line-height:1.14;'
                f'text-shadow:0 4px 24px rgba(0,0,0,0.82);">{spans or _esc(headline_raw)}</div>'
            )
            for wi in range(nw):
                wst = round(0.12 + wi * 0.065, 3)
                js.append(
                    f'tl.fromTo("#{comp_id}-fhw-w{wi}", {{ opacity: 0, filter: "blur(8px)" }}, '
                    f'{{ opacity: 1, filter: "blur(0px)", duration: 0.14, ease: "power3.out" }}, {wst:.3f});'
                )
        if subline_parts:
            is_label_frame = sc.get("ending_role") == "label_frame"
            sub_pos = (
                f"inset:0;display:flex;flex-direction:column;gap:8px;align-items:center;justify-content:center;padding:0 {pad_x}px;"
                if is_label_frame
                else f"left:{pad_x}px;right:{pad_x}px;bottom:{int(H_px*0.045)}px;display:flex;flex-direction:column;gap:4px;align-items:center;"
            )
            sub_font_px = int(short_edge * (0.025 if is_label_frame else 0.020))
            stacked_lines_html = "".join(f"<div>{_esc(ln)}</div>" for ln in subline_parts)
            overlay_parts.append(
                f'<div id="{comp_id}-fsub" data-layout-allow-caption-zone style="position:absolute;{sub_pos}'
                f'text-align:center;color:rgba(248,250,252,0.92);'
                f'font-family:\'{f["body"]}\',sans-serif;font-size:{sub_font_px}px;font-weight:500;line-height:1.45;'
                f'text-shadow:0 2px 12px rgba(0,0,0,0.88);">{stacked_lines_html}</div>'
            )
            fade_out_t = round(max(0.45, clip_dur - 0.30), 3)
            js.append(
                f'tl.fromTo("#{comp_id}-fsub", {{ opacity: 0 }}, '
                f'{{ opacity: 0.94, duration: 0.30, ease: "power2.out" }}, 0.16);'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-fsub", {{ opacity: 0.94 }}, '
                f'{{ opacity: 0, duration: 0.26, ease: "power2.out" }}, {fade_out_t:.3f});'
            )
        brand_tag = _esc(sc.get("brand_tag") or "")
        if brand_tag:
            # Post-composited subtle mid-film brand tag with Netie geometric mark (never on start/end of social cuts)
            overlay_parts.append(
                f'<div id="{comp_id}-btag" style="position:absolute;right:{pad_x}px;top:{int(H_px*0.065)}px;'
                f'display:inline-flex;align-items:center;gap:8px;padding:6px 14px;border-radius:999px;'
                f'background:rgba(12,16,24,0.72);border:1px solid {c["accent"]}66;color:#F8FAFC;'
                f'font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.019)}px;font-weight:700;">'
                f'<svg width="15" height="15" viewBox="0 0 20 20" fill="none">'
                f'<rect width="20" height="20" rx="5" fill="{c["accent"]}"/>'
                f'<path d="M5.5 14.5V5.5L14.5 14.5V5.5" stroke="#0B0F17" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
                f'</svg><span>{brand_tag}</span></div>'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-btag", {{ opacity: 0, x: 14 }}, '
                f'{{ opacity: 0.96, x: 0, duration: 0.28, ease: "power3.out" }}, 0.14);'
            )
        if overlay_parts:
            body_blocks.append(
                f'<div id="{comp_id}-fg-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
                f'style="position:absolute;inset:0;pointer-events:none;z-index:12;">{"".join(overlay_parts)}</div>'
            )

    elif tpl == "device_screen_insert" and sc.get("_pinned_in_video"):
        # Physical laptop/phone screen in `media_rel` already has live Netie UI planar-tracked & corner-pinned!
        pass

    elif tpl == "device_screen_insert":
        # Zero-swim Full-Frame Product Cutaway (Method a, default) or OTS-Defocus + Cutaway (Method c)
        di = sc.get("device_insert") or {}
        dev_kind = di.get("device", "laptop")
        app_brand = _esc(di.get("app_brand") or "Netie")
        workspace = _esc(di.get("workspace") or brand["name"] or "Order Desk")
        status_txt = _esc(di.get("status") or "Sorted at closing")
        rows = di.get("rows") or []
        demo_rel = sc.get("_demo_media_rel")
        cut_start = round(float(sc.get("_ots_split_t") or 0.0), 3)
        cut_dur = round(max(0.4, clip_dur - cut_start), 3)

        if dev_kind == "phone":
            sw = int(W * (0.78 if portrait else 0.36))
            sh = int(H_px * (0.56 if portrait else 0.68))
            bezel_r = 32
        else:
            sw = int(W * (0.86 if portrait else 0.72))
            sh = int(H_px * (0.48 if portrait else 0.60))
            bezel_r = 18
        sx = (W - sw) // 2
        sy = int(H_px * (0.17 if portrait else 0.14))

        # Clean studio stage backdrop behind the flat bezel so NO moving stock laptop ever swims behind it!
        stage_bg_html = (
            f'<div id="{comp_id}-cutstage" class="clip" data-start="{cut_start}" data-duration="{cut_dur}" data-layout-ignore '
            f'style="position:absolute;inset:0;z-index:12;background:'
            f'radial-gradient(circle at 50% 38%, {c["accent"]}24 0%, rgba(16,22,34,0.96) 58%, #0B0F19 100%);"></div>'
        )

        if demo_rel:
            # Real live product screen recording auto-cropped to the active panel inside our flat bezel!
            inner_screen_html = (
                f'<video id="{comp_id}-demovid" class="clip" data-start="{cut_start}" data-duration="{cut_dur}" '
                f'src="{_esc(demo_rel)}" muted playsinline '
                f'style="width:100%;height:100%;object-fit:cover;display:block;"></video>'
            )
        else:
            row_cards = []
            for ri, r_obj in enumerate(rows[:3]):
                rid = f"{comp_id}-drow-{ri}"
                rst = round(cut_start + 0.10 + ri * 0.16, 3)
                tag_txt = _esc(r_obj.get("tag") or "ITEM")
                is_alert = "ALERT" in tag_txt.upper() or "LOW" in str(r_obj.get("title") or "").upper()
                tag_bg = "#F59E0B26" if is_alert else f"{c['accent']}24"
                tag_col = "#FBBF24" if is_alert else c["accent"]
                chk_id = f"{comp_id}-dchk-{ri}"
                row_cards.append(
                    f'<div id="{rid}" style="opacity:0;display:flex;align-items:center;justify-content:space-between;'
                    f'gap:14px;padding:{int(sh*0.042)}px {int(sw*0.032)}px;border-radius:12px;'
                    f'background:#141C2B;border:1px solid #26334D;margin-bottom:{int(sh*0.024)}px;">'
                    f'<div style="display:flex;flex-direction:column;gap:4px;min-width:0;">'
                    f'<div style="display:flex;align-items:center;gap:8px;">'
                    f'<span style="padding:2px 8px;border-radius:6px;background:{tag_bg};color:{tag_col};'
                    f'font-size:{int(short_edge*0.016)}px;font-weight:800;letter-spacing:0.05em;">{tag_txt}</span>'
                    f'<span style="color:#F8FAFC;font-size:{int(short_edge*0.025)}px;font-weight:700;">{_esc(r_obj.get("title"))}</span>'
                    f'</div>'
                    f'<div style="color:#CBD5E1;font-size:{int(short_edge*0.020)}px;">{_esc(r_obj.get("detail"))}</div>'
                    f'</div>'
                    f'<div id="{chk_id}" style="width:28px;height:28px;border-radius:999px;background:#10B98128;border:1.5px solid #10B981;'
                    f'display:flex;align-items:center;justify-content:center;color:#34D399;font-size:15px;font-weight:900;flex-shrink:0;">&#10003;</div>'
                    f'</div>'
                )
                js.append(
                    f'tl.fromTo("#{rid}", {{ opacity: 0, y: 12 }}, '
                    f'{{ opacity: 1, y: 0, duration: 0.22, ease: "power3.out" }}, {rst:.3f});'
                )

            inner_screen_html = (
                f'<div style="padding:14px 20px;background:#0F172A;border-bottom:1px solid #26334D;'
                f'display:flex;align-items:center;justify-content:space-between;">'
                f'<div style="display:flex;align-items:center;gap:10px;">'
                f'<svg width="22" height="22" viewBox="0 0 20 20" fill="none">'
                f'<rect width="20" height="20" rx="5" fill="{c["accent"]}"/>'
                f'<path d="M5.5 14.5V5.5L14.5 14.5V5.5" stroke="#0B0F17" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
                f'</svg>'
                f'<span style="color:#F8FAFC;font-family:\'{f["title"]}\',sans-serif;font-weight:800;font-size:{int(short_edge*0.024)}px;">{app_brand}</span>'
                f'<span style="color:#94A3B8;font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.021)}px;">{workspace}</span>'
                f'</div>'
                f'<span id="{comp_id}-dpill" style="padding:4px 12px;border-radius:999px;background:#10B98122;border:1px solid #10B98166;'
                f'color:#34D399;font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.018)}px;font-weight:700;">{status_txt}</span>'
                f'</div>'
                f'<div style="flex:1;padding:18px 20px;display:flex;flex-direction:column;justify-content:center;overflow:hidden;">'
                f'{"".join(row_cards)}'
                f'</div>'
            )

        # One crisp cursor / tap action inside the flat screen (glides to primary row checkmark & clicks with ripple)
        tx_start, ty_start = int(sw * 0.62), int(sh * 0.80)
        tx_end, ty_end = int(sw * 0.90), int(sh * 0.52)
        cursor_svg = (
            f'<div style="width:28px;height:28px;border-radius:999px;background:rgba(255,255,255,0.85);'
            f'box-shadow:0 4px 14px rgba(0,0,0,0.45);"></div>'
            if dev_kind == "phone" else
            f'<svg width="24" height="24" viewBox="0 0 24 24" fill="none" style="filter:drop-shadow(0 4px 10px rgba(0,0,0,0.65));">'
            f'<path d="M5 3L19 11.5L12.2 13.2L9.5 19.5L5 3Z" fill="#FFFFFF" stroke="#0F172A" stroke-width="1.6" stroke-linejoin="round"/>'
            f'</svg>'
        )
        pointer_html = (
            f'<div id="{comp_id}-ripple" data-layout-ignore style="opacity:0;position:absolute;left:{tx_end - 18}px;top:{ty_end - 18}px;'
            f'width:36px;height:36px;border-radius:999px;border:2.5px solid #34D399;pointer-events:none;z-index:24;"></div>'
            f'<div id="{comp_id}-cursor" data-layout-ignore style="opacity:0;position:absolute;left:0;top:0;'
            f'pointer-events:none;z-index:25;">{cursor_svg}</div>'
        )

        chin_html = (
            f'<div style="width:{int(sw*1.10)}px;height:15px;margin-left:{-int(sw*0.05)}px;'
            f'background:linear-gradient(180deg,#475569,#1E293B);border-radius:0 0 14px 14px;'
            f'box-shadow:0 28px 60px rgba(0,0,0,0.75);"></div>'
            if dev_kind == "laptop" else ""
        )

        body_blocks.append(
            f'{stage_bg_html}'
            f'<div id="{comp_id}-dwrap-clip" class="clip" data-start="{cut_start}" data-duration="{cut_dur}" '
            f'style="position:absolute;left:{sx}px;top:{sy}px;width:{sw}px;z-index:16;">'
            f'<div id="{comp_id}-dwrap" style="transform-origin:center center;">'
            f'<div id="{comp_id}-dscreen" style="width:{sw}px;height:{sh}px;background:#0B101B;'
            f'border:9px solid #1E293B;border-radius:{bezel_r}px;box-sizing:border-box;display:flex;'
            f'flex-direction:column;overflow:hidden;position:relative;'
            f'box-shadow:0 32px 76px rgba(0,0,0,0.78), 0 0 0 1px rgba(255,255,255,0.12);">'
            f'<div data-layout-ignore style="position:absolute;inset:0;pointer-events:none;'
            f'background:linear-gradient(125deg, rgba(255,255,255,0.05) 0%, transparent 40%);z-index:20;"></div>'
            f'{inner_screen_html}'
            f'{pointer_html}'
            f'</div>'
            f'{chin_html}'
            f'</div></div>'
        )
        # Hard-cut entry on phrase boundary + gentle steady push-in (`0.985 -> 1.042`) + one cursor glide & click!
        js.append(
            f'tl.fromTo("#{comp_id}-dwrap", {{ scale: 0.985 }}, '
            f'{{ scale: 1.042, duration: {max(0.5, cut_dur):.3f}, ease: "none" }}, {cut_start:.3f});'
        )
        c_t0 = round(cut_start + min(0.55, cut_dur * 0.18), 3)
        c_click = round(c_t0 + 0.62, 3)
        js.append(
            f'tl.fromTo("#{comp_id}-cursor", {{ opacity: 0, x: {tx_start}, y: {ty_start}, scale: 1 }}, '
            f'{{ opacity: 1, x: {tx_end}, y: {ty_end}, scale: 1, duration: 0.58, ease: "power2.out" }}, {c_t0:.3f});'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-cursor", {{ x: {tx_end}, y: {ty_end}, scale: 1.0 }}, '
            f'{{ x: {tx_end}, y: {ty_end}, scale: 0.84, duration: 0.09, ease: "power2.in" }}, {c_click:.3f});'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-cursor", {{ x: {tx_end}, y: {ty_end}, scale: 0.84 }}, '
            f'{{ x: {tx_end}, y: {ty_end}, scale: 1.0, duration: 0.14, ease: "power2.out" }}, {round(c_click + 0.09, 3):.3f});'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-ripple", {{ opacity: 0.92, scale: 0.35 }}, '
            f'{{ opacity: 0, scale: 2.15, duration: 0.42, ease: "power2.out" }}, {round(c_click + 0.04, 3):.3f});'
        )

    elif tpl == "chat_conversation":
        chat = sc.get("chat") or {}
        device = chat.get("device", "phone")
        hdr = _esc(chat.get("header") or brand["name"] or "Messages")
        msgs = chat.get("messages") or []

        if device == "laptop":
            dw = int(W * (0.84 if portrait else 0.66))
            dh = int(H_px * (0.48 if portrait else 0.62))
            radius = 20
        else:
            dw = int(W * (0.76 if portrait else 0.34))
            dh = int(H_px * (0.58 if portrait else 0.70))
            radius = 36
        dx = (W - dw) // 2
        dy = int(H_px * (0.14 if portrait else 0.11))

        bubbles_html = []
        n_m = max(1, len(msgs))
        slot = max(0.45, (clip_dur - 0.35) / n_m)
        bub_font = int(short_edge * (0.026 if portrait else 0.025))
        for mi, m in enumerate(msgs):
            is_me = m.get("sender") == "me"
            m_start = round(0.18 + mi * slot, 3)
            align = "flex-end" if is_me else "flex-start"
            b_bg = c["accent"] if is_me else c["bg"]
            b_ink = "#0B0F17" if (is_me and style_mod.luminance(c["accent"]) > 0.35) else ("#FFFFFF" if is_me else c["ink"])
            b_border = "none" if is_me else f"1px solid {c['line']}"
            bid = f"{comp_id}-msg-{mi}"
            bubbles_html.append(
                f'<div style="display:flex;justify-content:{align};width:100%;margin-bottom:14px;">'
                f'<div id="{bid}" style="opacity:0;max-width:82%;padding:14px 20px;border-radius:20px;'
                f'background:{b_bg};color:{b_ink};border:{b_border};font-family:\'{f["body"]}\',sans-serif;'
                f'font-size:{bub_font}px;font-weight:500;line-height:1.35;">{_esc(m.get("text"))}</div></div>'
            )
            js.append(
                f'tl.fromTo("#{bid}", {{ opacity: 0, y: 18, scale: 0.94 }}, '
                f'{{ opacity: 1, y: 0, scale: 1, duration: 0.24, ease: "power3.out" }}, {m_start:.3f});'
            )

        cap_text = str(sc.get("caption") or (msgs[-1]["text"] if msgs else "")).strip()
        cap_html = ""
        if cap_text:
            cap_y = int(H_px * (0.80 if portrait else 0.85))
            cap_html = (
                f'<div id="{comp_id}-chatcap-clip" class="clip" data-start="0.12" data-duration="{round(clip_dur - 0.12, 3)}" '
                f'data-layout-allow-caption-zone '
                f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{cap_y}px;display:flex;justify-content:center;z-index:25;">'
                f'<div id="{comp_id}-chatcap" style="padding:10px 24px;border-radius:999px;background:{c["surface"]}E6;'
                f'border:1px solid {c["line"]};color:{c["ink"]};font-family:\'{f["caption"]}\',sans-serif;'
                f'font-size:{int(short_edge*0.027)}px;font-weight:600;">{_esc(cap_text)}</div></div>'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-chatcap", {{ opacity: 0, y: 10 }}, '
                f'{{ opacity: 1, y: 0, duration: 0.25, ease: "power3.out" }}, 0.12);'
            )

        body_blocks.append(
            f'<div id="{comp_id}-dev-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{dx}px;top:{dy}px;width:{dw}px;height:{dh}px;z-index:10;">'
            f'<div id="{comp_id}-dev" style="width:100%;height:100%;background:{c["surface"]};border:2px solid {c["line"]};'
            f'border-radius:{radius}px;box-sizing:border-box;display:flex;flex-direction:column;overflow:hidden;'
            f'box-shadow:0 28px 64px rgba(0,0,0,0.42);">'
            f'<div style="padding:18px 24px;border-bottom:1px solid {c["line"]};display:flex;align-items:center;gap:12px;">'
            f'<span style="width:11px;height:11px;border-radius:999px;background:{c["accent"]};display:inline-block;"></span>'
            f'<span style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;font-weight:700;font-size:{int(short_edge*0.025)}px;">{hdr}</span>'
            f'</div>'
            f'<div style="flex:1;padding:22px 24px;display:flex;flex-direction:column;justify-content:center;overflow:hidden;">'
            f'{"".join(bubbles_html)}'
            f'</div></div></div>'
            f'{cap_html}'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-dev", {{ opacity: 0, y: 26, scale: 0.97 }}, '
            f'{{ opacity: 1, y: 0, scale: 1, duration: 0.30, ease: "power3.out" }}, 0);'
        )

    elif tpl == "product_stage":
        prod = sc.get("product") or {}
        cards = prod.get("cards") or []
        win_t = _esc(prod.get("window_title") or brand["name"])
        kicker = _esc(sc.get("kicker") or "")
        headline = _esc(sc.get("headline") or "")

        cards_html = []
        for ci, card in enumerate(cards[:3]):
            cid = f"{comp_id}-pcard-{ci}"
            cst = round(0.18 + ci * 0.16, 3)
            cards_html.append(
                f'<div id="{cid}" style="flex:1;min-width:200px;background:{c["bg"]};border:1px solid {c["line"]};'
                f'border-radius:18px;padding:22px;display:flex;flex-direction:column;gap:8px;">'
                f'<div style="color:{c["accent"]};font-size:{int(short_edge*0.020)}px;font-weight:700;letter-spacing:0.06em;">{_esc(card.get("label"))}</div>'
                f'<div style="color:{c["ink"]};font-size:{int(short_edge*0.036)}px;font-weight:700;line-height:1.2;">{_esc(card.get("value"))}</div>'
                f'<div style="color:{c["muted"]};font-size:{int(short_edge*0.022)}px;">{_esc(card.get("note"))}</div>'
                f'</div>'
            )
            js.append(
                f'tl.fromTo("#{cid}", {{ opacity: 0, y: 22 }}, '
                f'{{ opacity: 1, y: 0, duration: 0.28, ease: "power3.out" }}, {cst:.3f});'
            )

        flex_dir = "column" if portrait else "row"
        body_blocks.append(
            f'<div id="{comp_id}-stage-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{pad_y}px;bottom:{int(H_px*0.20)}px;'
            f'display:flex;flex-direction:column;justify-content:center;gap:24px;z-index:10;">'
            f'<div id="{comp_id}-head">'
            + (f'<div style="color:{c["accent"]};font-family:\'{f["body"]}\',sans-serif;font-size:{kick_px}px;font-weight:700;letter-spacing:0.08em;margin-bottom:8px;">{kicker}</div>' if kicker else "")
            + f'<div style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;font-size:{int(h1_px*0.82)}px;font-weight:700;line-height:1.12;">{headline}</div>'
            f'</div>'
            f'<div id="{comp_id}-win" style="background:{c["surface"]};border:2px solid {c["line"]};border-radius:24px;padding:24px;'
            f'box-shadow:0 24px 56px rgba(0,0,0,0.38);">'
            f'<div style="display:flex;align-items:center;gap:10px;padding-bottom:16px;margin-bottom:18px;border-bottom:1px solid {c["line"]};">'
            f'<span style="width:10px;height:10px;border-radius:999px;background:{c["accent"]};"></span>'
            f'<span style="color:{c["ink"]};font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.022)}px;font-weight:600;">{win_t}</span>'
            f'</div>'
            f'<div style="display:flex;flex-direction:{flex_dir};gap:18px;">{"".join(cards_html)}</div>'
            f'</div></div>'
        )
        js.extend(_motion_tweens_js(f"#{comp_id}-head", mot, dur, bpm, 0.04))
        js.append(
            f'tl.fromTo("#{comp_id}-win", {{ opacity: 0, scale: 0.96 }}, '
            f'{{ opacity: 1, scale: 1, duration: 0.32, ease: "power3.out" }}, 0.10);'
        )

    elif tpl == "split_compare":
        sp = sc.get("split") or {}
        flex_dir = "column" if portrait else "row"
        body_blocks.append(
            f'<div id="{comp_id}-split-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{pad_y}px;bottom:{int(H_px*0.22)}px;'
            f'display:flex;flex-direction:{flex_dir};gap:24px;align-items:stretch;z-index:10;">'
            f'<div id="{comp_id}-left" style="flex:1;background:{c["surface"]};border:1px solid {c["line"]};border-radius:24px;'
            f'padding:32px;display:flex;flex-direction:column;justify-content:center;gap:14px;">'
            f'<div style="color:{c["muted"]};font-family:\'{f["body"]}\',sans-serif;font-size:{kick_px}px;font-weight:700;letter-spacing:0.08em;">{_esc(sp.get("left_label"))}</div>'
            f'<div style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;font-size:{int(h1_px*0.66)}px;font-weight:700;line-height:1.2;">{_esc(sp.get("left_text"))}</div>'
            f'</div>'
            f'<div id="{comp_id}-right" style="flex:1;background:{c["surface"]};border:2px solid {c["accent"]};border-radius:24px;'
            f'padding:32px;display:flex;flex-direction:column;justify-content:center;gap:14px;">'
            f'<div style="color:{c["accent"]};font-family:\'{f["body"]}\',sans-serif;font-size:{kick_px}px;font-weight:700;letter-spacing:0.08em;">{_esc(sp.get("right_label"))}</div>'
            f'<div style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;font-size:{int(h1_px*0.66)}px;font-weight:700;line-height:1.2;">{_esc(sp.get("right_text"))}</div>'
            f'</div></div>'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-left", {{ opacity: 0, x: -30 }}, '
            f'{{ opacity: 1, x: 0, duration: 0.26, ease: "power3.out" }}, 0.04);'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-right", {{ opacity: 0, scale: 0.92 }}, '
            f'{{ opacity: 1, scale: 1, duration: 0.32, ease: "power4.out" }}, {min(0.45, dur * 0.28):.3f});'
        )

    elif tpl == "end_card":
        bname = _esc(brand["name"] or meta.get("title") or "")
        initials = _esc(brand["logo_text"] or (bname[:2].upper() if bname else "VS"))
        headline = _esc(sc.get("headline") or "")
        concept = _esc(meta.get("concept_label") or "") if meta.get("spec_work") else ""
        badge_sz = int(short_edge * 0.11)

        body_blocks.append(
            f'<div id="{comp_id}-end-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{pad_y}px;bottom:{int(H_px*0.20)}px;'
            f'display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:20px;z-index:10;">'
            f'<div id="{comp_id}-morph-badge" style="width:{badge_sz}px;height:{badge_sz}px;border-radius:28px;'
            f'background:linear-gradient(135deg, {c["accent"]}, {c["accent2"]});display:flex;align-items:center;'
            f'justify-content:center;color:#0B0F17;font-family:\'{f["title"]}\',sans-serif;font-weight:900;'
            f'font-size:{int(badge_sz*0.40)}px;box-shadow:0 20px 48px {c["accent"]}44;">{initials}</div>'
            f'<div id="{comp_id}-bname" style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;'
            f'font-size:{int(h1_px*0.86)}px;font-weight:700;line-height:1.15;">{bname}</div>'
            + (f'<div id="{comp_id}-etag" style="color:{c["muted"]};font-family:\'{f["body"]}\',sans-serif;font-size:{sub_px}px;font-weight:500;">{headline}</div>' if headline else "")
            + (f'<div id="{comp_id}-concept" style="margin-top:8px;padding:6px 16px;border-radius:999px;border:1px solid {c["line"]};'
               f'color:{c["muted"]};font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.019)}px;">{concept}</div>' if concept else "")
            + '</div>'
        )
        # Logo morph animation: wide rounded pill morphs smoothly into square emblem
        js.append(
            f'tl.fromTo("#{comp_id}-morph-badge", '
            f'{{ scaleX: 2.2, scaleY: 0.45, borderRadius: "999px", opacity: 0 }}, '
            f'{{ scaleX: 1, scaleY: 1, borderRadius: "28px", opacity: 1, duration: 0.52, ease: "expo.inOut" }}, 0.04);'
        )
        js.append(
            f'tl.fromTo("#{comp_id}-bname", {{ opacity: 0, y: 18 }}, '
            f'{{ opacity: 1, y: 0, duration: 0.30, ease: "power3.out" }}, 0.26);'
        )

    else:
        # `stage_plate` and `kinetic_card` (supports Apple hard cuts on beat via `visual.beats` + per-word blur reveal)
        kicker = _esc(sc.get("kicker") or "")
        headline_raw = str(sc.get("headline") or "")
        subline = _esc(sc.get("subline") or "")
        vis = sc.get("visual") or {}
        beat_items = [str(x).strip() for x in (vis.get("beats") or []) if str(x).strip()]

        beat_html = ""
        if mot == "hard_cuts_beat" and len(beat_items) >= 2:
            # Crisp Apple-style hard cuts on beat across sub-cards before settling on main claim
            grid = presets.beat_grid(min(dur * 0.55, 2.0), bpm=bpm, every_n_beats=1)[:len(beat_items)]
            chips = []
            for bi, btxt in enumerate(beat_items[:len(grid)]):
                bst = round(grid[bi], 3)
                bend = round(grid[bi + 1] if bi + 1 < len(grid) else min(clip_dur, bst + 0.55), 3)
                bdur = round(max(0.15, bend - bst), 3)
                bid = f"{comp_id}-beat-{bi}"
                chips.append(
                    f'<div style="display:inline-flex;margin-right:12px;margin-bottom:14px;">'
                    f'<span id="{bid}" style="opacity:0;padding:8px 18px;border-radius:999px;background:{c["surface"]};'
                    f'border:1px solid {c["accent"]};color:{c["accent"]};font-family:\'{f["body"]}\',sans-serif;'
                    f'font-size:{kick_px}px;font-weight:700;">{_esc(btxt)}</span></div>'
                )
                js.append(
                    f'tl.fromTo("#{bid}", {{ scale: 1.14, opacity: 0 }}, '
                    f'{{ scale: 1.0, opacity: 1, duration: 0.12, ease: "power3.out" }}, {bst:.3f});'
                )
            beat_html = f'<div style="display:flex;flex-wrap:wrap;margin-bottom:8px;">{"".join(chips)}</div>'

        if own:
            # figures in the accent, so a date or an amount is seen first; the bar beside the words grows in
            h_inner = re.sub(r"(?<![&#\w])\d[\d:.,%/-]*(?<![.,:-])", lambda m: f'<span style="color:{c["accent"]}">{m[0]}</span>', _esc(headline_raw))
            js.append(f'tl.fromTo("#{comp_id}-hero", {{ opacity: 0, y: {int(short_edge * .05)} }}, {{ opacity: 1, y: 0, duration: 0.42, ease: "power3.out" }}, 0.05);')
            if tpl != "kinetic_card":
                js.append(f'tl.fromTo("#{comp_id}-bar", {{ scaleY: 0 }}, {{ scaleY: 1, duration: 0.5, ease: "expo.out" }}, 0.02);')
        elif mot == "blur_reveal" and " " in headline_raw:
            spans, nw = _word_spans(comp_id, "hw", headline_raw)
            h_inner = spans
            for wi in range(nw):
                wst = round(0.06 + wi * 0.06, 3)
                js.append(
                    f'tl.fromTo("#{comp_id}-hw-w{wi}", {{ opacity: 0, filter: "blur(9px)" }}, '
                    f'{{ opacity: 1, filter: "blur(0px)", duration: 0.16, ease: "power3.out" }}, {wst:.3f});'
                )
        else:
            h_inner = _esc(headline_raw)
            js.extend(_motion_tweens_js(f"#{comp_id}-hero", mot, dur, bpm, 0.05))

        align_css = "center" if tpl == "kinetic_card" else "flex-start"
        txt_align = "center" if tpl == "kinetic_card" else "left"
        ring_html = ""
        if mot == "scale_slam":
            ring_html = (
                f'<div id="{comp_id}-slam-ring" data-layout-ignore '
                f'style="position:absolute;left:50%;top:46%;width:320px;height:320px;margin-left:-160px;margin-top:-160px;'
                f'border-radius:999px;border:3px solid {c["accent"]};pointer-events:none;"></div>'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-slam-ring", {{ scale: 0.35, opacity: 0.85 }}, '
                f'{{ scale: 2.2, opacity: 0, duration: 0.48, ease: "expo.out" }}, 0.05);'
            )

        bar = (f'<div id="{comp_id}-bar" style="position:absolute;left:-{int(short_edge * .045)}px;top:6%;bottom:4%;width:{max(6, int(short_edge * .011))}px;'
               f'background:{c["accent"]};border-radius:99px;transform-origin:50% 0;"></div>') if own and tpl != "kinetic_card" else ""
        body_blocks.append(
            f'{ring_html}'
            f'<div id="{comp_id}-plate-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{pad_y}px;bottom:{int(H_px*0.22)}px;'
            f'display:flex;flex-direction:column;align-items:{align_css};justify-content:center;text-align:{txt_align};z-index:10;">'
            f'{beat_html}'
            f'<div id="{comp_id}-hero" style="max-width:{int(W*(0.80 if own else 0.78))}px;{"position:relative;text-wrap:balance;" if own else ""}">{bar}'
            + (f'<div style="color:{c["accent"]};font-family:\'{f["body"]}\',sans-serif;font-size:{kick_px}px;font-weight:700;letter-spacing:0.08em;margin-bottom:14px;">{kicker}</div>' if kicker and (own or not beat_html) else "")
            + f'<div style="color:{c["ink"]};font-family:\'{f["title"]}\',sans-serif;font-size:{h1_px}px;font-weight:700;line-height:1.12;">{h_inner}</div>'
            + (f'<div style="color:{c["muted"]};font-family:\'{f["body"]}\',sans-serif;font-size:{sub_px}px;font-weight:500;line-height:1.4;margin-top:18px;">{subline}</div>' if subline else "")
            + '</div></div>'
        )

    inner_html = "\n".join(b for b in body_blocks if b)
    cjk_face = (
        "@font-face { font-family: 'Noto Sans CJK SC'; src: local('Noto Sans CJK SC'), local('Noto Sans CJK'); }\n"
        if "Noto Sans CJK SC" in (f["title"], f["body"], f["caption"]) else ""
    )
    tpl_doc = f"""<template>
  <style>
    {cjk_face}#root {{
      position: absolute;
      inset: 0;
      overflow: hidden;
      background: {c["bg"]};
    }}
  </style>
  <div id="root" data-composition-id="{comp_id}" data-width="{W}" data-height="{H_px}">
    {inner_html}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {" ".join(js)}
    window.__timelines = window.__timelines || {{}};
    window.__timelines["{comp_id}"] = tl;
  </script>
</template>
"""
    return tpl_doc, inner_html, js


def _overlay_title_subcomposition(comp_id: str, t_obj: dict, st: dict, ep: dict) -> tuple[str, str, list[str]]:
    """Editorial title overlay: >= 1.5s hold with smooth IN and OUT motion, dead-still hold, zero overlap."""
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    dur = round(float(t_obj.get("dur", 2.4)), 3)
    clip_dur = round(max(0.24, dur - 0.02), 3)
    c = st["colors"]
    f = st["fonts"]
    place = t_obj.get("place", "top-center")
    mot = t_obj.get("motion", "blur_reveal")
    sz = int(short_edge * float(t_obj.get("size_pct") or 0.052))

    pos_style = {
        "top-center": f"top:{int(H_px*0.105)}px;left:{int(W*0.09)}px;right:{int(W*0.09)}px;justify-content:center;text-align:center;",
        "upper-left": f"top:{int(H_px*0.115)}px;left:{int(W*0.09)}px;right:{int(W*0.14)}px;justify-content:flex-start;text-align:left;",
        "lower-left": f"bottom:{int(H_px*0.26)}px;left:{int(W*0.09)}px;right:{int(W*0.14)}px;justify-content:flex-start;text-align:left;",
        "neg-space": f"top:{int(H_px*0.105)}px;right:{int(W*0.09)}px;left:{int(W*0.09)}px;justify-content:flex-end;text-align:right;",
        "center": f"inset:0;align-items:center;justify-content:center;text-align:center;",
    }.get(place, f"top:{int(H_px*0.11)}px;left:{int(W*0.09)}px;justify-content:center;text-align:center;")

    raw_txt = str(t_obj.get("text") or "").replace("|", " ").strip()
    js: list[str] = []
    if mot == "blur_reveal" and " " in raw_txt:
        spans, nw = _word_spans(comp_id, "tw", raw_txt)
        inner_txt = spans
        for wi in range(nw):
            wst = round(0.02 + wi * 0.062, 3)
            js.append(
                f'tl.fromTo("#{comp_id}-tw-w{wi}", {{ opacity: 0, filter: "blur(7px)" }}, '
                f'{{ opacity: 1, filter: "blur(0px)", duration: 0.14, ease: "power3.out" }}, {wst:.3f});'
            )
    else:
        inner_txt = _esc(raw_txt)
        js = _motion_tweens_js(f"#{comp_id}-pill", mot, dur, float(st["motion"].get("bpm") or 112), 0.02)

    # Smooth OUT motion at the end of the hold so titles never pop off abruptly
    fade_out_dur = min(pacing.TITLE_FADE_OUT_S, max(0.18, clip_dur * 0.18))
    fade_out_st = round(max(0.45, clip_dur - fade_out_dur - 0.02), 3)
    js.append(
        f'tl.fromTo("#{comp_id}-pill", {{ opacity: 1, y: 0 }}, '
        f'{{ opacity: 0, y: -6, duration: {fade_out_dur:.3f}, ease: "power2.inOut" }}, {fade_out_st:.3f});'
    )

    inner = (
        f'<div id="{comp_id}-clip" class="clip" data-start="0" data-duration="{clip_dur}" data-layout-allow-overlap '
        f'style="position:absolute;{pos_style}display:flex;pointer-events:none;z-index:50;">'
        f'<div id="{comp_id}-pill" style="padding:8px 18px;color:#FFFFFF;font-family:\'{f["title"]}\',sans-serif;'
        f'font-size:{sz}px;font-weight:700;letter-spacing:-0.01em;line-height:1.15;'
        f'text-shadow:0 4px 28px rgba(0,0,0,0.88), 0 2px 6px rgba(0,0,0,0.92);">'
        f'{inner_txt}</div></div>'
    )
    tpl_doc = f"""<template>
  <style>
    #root {{ position: absolute; inset: 0; overflow: hidden; pointer-events: none; }}
  </style>
  <div id="root" data-composition-id="{comp_id}" data-width="{W}" data-height="{H_px}">
    {inner}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {" ".join(js)}
    window.__timelines = window.__timelines || {{}};
    window.__timelines["{comp_id}"] = tl;
  </script>
</template>
"""
    return tpl_doc, inner, js


def _captions_subcomposition_events(comp_id: str, sub_events: list[dict], cap_style: str,
                                    chunk_start: float, chunk_dur: float,
                                    st: dict, ep: dict) -> tuple[str, str, list[str]]:
    """Render broadcast-compliant 2-line max subtitle events (`>= 1.0s` hold, `<= 17 cps`, `>= 2` frame gap)."""
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    c = st["colors"]
    f = st["fonts"]
    bottom_px = int(H_px * ep["caption_bottom_pct"])
    pad_x = int(W * 0.09)
    font_px = int(short_edge * (0.042 if st.get("own") else 0.030))

    blocks: list[str] = []
    js: list[str] = []

    for gi, ev in enumerate(sub_events):
        gs = round(max(0.0, float(ev["s"]) - chunk_start), 3)
        gd = round(min(chunk_dur - 0.01, float(ev["e"]) - chunk_start) - gs, 3)
        if gd <= 0.15 or gs >= chunk_dur - 0.05:
            continue
        gid = f"{comp_id}-p{gi}"
        lines = ev.get("lines") or [ev.get("text") or ""]
        txt_html = "<br>".join(_esc(ln) for ln in lines[:2])

        pill_bg = f"{c['accent']}" if cap_style == "boxed" else f"{c['surface']}EC"
        pill_ink = "#0B0F17" if (cap_style == "boxed" and style_mod.luminance(c["accent"]) > 0.35) else c["ink"]
        border = f"2px solid {c['accent']}" if cap_style == "pop" else f"1px solid {c['line']}"

        blocks.append(
            f'<div id="{gid}-clip" class="clip" data-start="{gs}" data-duration="{gd}" data-layout-allow-caption-zone '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;bottom:{bottom_px}px;'
            f'display:flex;justify-content:center;pointer-events:none;z-index:90;">'
            f'<div id="{gid}" style="padding:10px 22px;border-radius:14px;background:{pill_bg};border:{border};'
            f'color:{pill_ink};font-family:\'{f["caption"]}\',sans-serif;font-size:{font_px}px;font-weight:700;'
            f'text-align:center;line-height:1.32;box-shadow:0 10px 26px rgba(0,0,0,0.38);">{txt_html}</div></div>'
        )
        fade_out_st = round(gs + max(0.35, gd - 0.15), 3)
        if cap_style == "pop":
            js.append(
                f'tl.fromTo("#{gid}", {{ scale: 0.90, opacity: 0 }}, '
                f'{{ scale: 1, opacity: 1, duration: 0.14, ease: "power3.out" }}, {gs:.3f});'
            )
        else:
            js.append(
                f'tl.fromTo("#{gid}", {{ opacity: 0, y: 6 }}, '
                f'{{ opacity: 1, y: 0, duration: 0.14, ease: "power3.out" }}, {gs:.3f});'
            )
        js.append(
            f'tl.fromTo("#{gid}", {{ opacity: 1 }}, '
            f'{{ opacity: 0, duration: 0.13, ease: "power2.out" }}, {fade_out_st:.3f});'
        )

    inner = "\n".join(blocks)
    no_tl_attr = ' data-no-timeline="true"' if not js else ""
    script_part = (
        f"""<script>
    const tl = gsap.timeline({{ paused: true }});
    {" ".join(js)}
    window.__timelines = window.__timelines || {{}};
    window.__timelines["{comp_id}"] = tl;
  </script>"""
        if js else ""
    )
    tpl_doc = f"""<template>
  <style>
    #root {{ position: absolute; inset: 0; overflow: hidden; pointer-events: none; }}
  </style>
  <div id="root" data-composition-id="{comp_id}" data-width="{W}" data-height="{H_px}"{no_tl_attr}>
    {inner}
  </div>
  {script_part}
</template>
"""
    return tpl_doc, inner, js


def layout_non_overlapping_titles(titles: list[dict], sub_events: list[dict], total_dur: float) -> list[dict]:
    """Guarantee at most ONE active title at a time (`>= 1.5s` hold, `>= 0.35s` gap) and zero collision with captions."""
    if not titles:
        return []
    ordered = sorted([dict(t) for t in titles], key=lambda x: float(x.get("at", 0.0)))
    clean: list[dict] = []
    prev_end = -1.0

    for t in ordered:
        at = round(max(0.0, float(t.get("at", 0.0))), 3)
        dur = round(max(pacing.TITLE_MIN_HOLD_S, float(t.get("dur", 2.0))), 3)
        if prev_end >= 0 and at < prev_end + pacing.TITLE_MIN_GAP_S:
            at = round(prev_end + pacing.TITLE_MIN_GAP_S, 3)
        if at >= total_dur - 0.5:
            continue
        dur = round(min(dur, total_dur - at - 0.04), 3)
        if dur < 0.8:
            continue
        end_t = at + dur
        # If any subtitle is active during `[at, end_t]`, keep title strictly in the upper safe zone!
        overlaps_sub = any(not (ev["e"] <= at or ev["s"] >= end_t) for ev in sub_events)
        if overlaps_sub and t.get("place") in ("center", "lower-left"):
            t["place"] = "top-center"
        t["at"] = at
        t["dur"] = dur
        prev_end = end_t
        clean.append(t)
    return clean


def compile_composition(raw_spec: dict, out_dir: Path, vo_words: list[dict] | None = None,
                        base_dir: Path | None = None, vo_wav: Path | None = None) -> dict:
    """Compile `film.json` into a HyperFrames project in `out_dir` + interactive `preview.html`."""
    spec = spec_mod.normalise(raw_spec)
    errs = spec_mod.validate(spec)
    if errs:
        raise spec_mod.SpecError(errs)

    meta = spec["meta"]
    ep = presets.export_preset(meta.get("aspect"))
    W, H_px, fps = ep["width"], ep["height"], int(meta.get("fps") or ep["fps"])
    st = {**style_mod.resolve(spec.get("style")), "own": bool(meta.get("own_words"))}

    comp_dir = out_dir / "composition"
    sub_dir = comp_dir / "compositions"
    assets_dir = comp_dir / "assets"
    shutil.rmtree(comp_dir, ignore_errors=True)
    sub_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    gsap_src = _find_gsap_js()
    if gsap_src:
        shutil.copy2(gsap_src, assets_dir / "gsap.min.js")
        gsap_inline = gsap_src.read_text(encoding="utf-8")
    else:
        (assets_dir / "gsap.min.js").write_text(GSAP_SHIM_JS, encoding="utf-8")
        gsap_inline = GSAP_SHIM_JS

    assets_map = {a["id"]: a for a in (spec.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    hosts_html: list[str] = []
    preview_mounts: list[dict] = []
    used_clips: set[str] = set()
    lipsync_results: dict[str, dict] = {}
    device_pin_metrics: dict[str, dict] = {}
    forbidden_sub_windows: list[tuple[float, float]] = []

    cur_t = 0.0
    for idx, sc in enumerate(spec["scenes"], 1):
        sc.pop("_demo_media_rel", None)         # set further down by this compiler, never by a spec
        sc.pop("_pinned_in_video", None)
        comp_id = f"scene_{idx:02d}"
        dur = round(float(sc["dur"]), 3)
        media_rel = None
        end_role = sc.get("ending_role") or ""
        if end_role in ("clean_slogan", "label_frame") or sc.get("no_caption"):
            forbidden_sub_windows.append((cur_t, round(cur_t + dur, 3)))

        # Handle 'real demo' screen recording (`device_insert.demo_src`) auto-cropped to active panel!
        if sc.get("template") == "device_screen_insert" and sc.get("device_insert") and base_dir is not None:
            di_cfg = sc["device_insert"]
            demo_src_str = str(di_cfg.get("demo_src") or "").strip()
            if demo_src_str:
                demo_p = (base_dir / demo_src_str).resolve()
                if demo_p.is_file() and demo_p.is_relative_to(base_dir.resolve()):
                    portrait_f = H_px > W
                    dev_k = di_cfg.get("device", "laptop")
                    dw_p = int(W * ((0.78 if portrait_f else 0.36) if dev_k == "phone" else (0.86 if portrait_f else 0.72)))
                    dh_p = int(H_px * ((0.56 if portrait_f else 0.68) if dev_k == "phone" else (0.48 if portrait_f else 0.60)))
                    dw_p, dh_p = max(64, (dw_p // 2) * 2), max(64, (dh_p // 2) * 2)
                    demo_out_name = f"demo_crop_{idx:02d}.mp4"
                    crop_info = auto_crop_demo_panel(demo_p, dw_p, dh_p, dur, fps, assets_dir / demo_out_name)
                    sc = {**sc, "_demo_media_rel": f"assets/{demo_out_name}"}
                    device_pin_metrics[str(sc.get("id") or comp_id)] = {
                        "mode": "cutaway_demo", "corner_residual_px": 0.0, "bg_motion_px": 0.0,
                        "demo_crop_rect": crop_info["crop_rect"],
                    }

        src_candidate = ""
        if sc.get("asset") and sc["asset"] in assets_map:
            src_candidate = assets_map[sc["asset"]]["src"]
        elif sc.get("clip"):
            src_candidate = sc["clip"]

        if src_candidate and base_dir is not None and not src_candidate.startswith("data:"):
            resolved = (base_dir / src_candidate).resolve()
            if resolved.is_file() and resolved.is_relative_to(base_dir.resolve()):
                gs = sc.get("green_screen")
                if isinstance(gs, dict) and gs.get("capture") and gs.get("dst_rect"):
                    cap_p = (base_dir / str(gs["capture"])).resolve()
                    if cap_p.is_file() and cap_p.is_relative_to(base_dir.resolve()):
                        keyed_name = f"keyed_{idx:02d}.mp4"
                        key_greenscreen_clip(resolved, cap_p, gs["dst_rect"], dur, W, H_px, fps, assets_dir / keyed_name)
                        media_rel = f"assets/{keyed_name}"
                if not media_rel:
                    dst_ext = resolved.suffix.lower()
                    if dst_ext in {".mp4", ".mov", ".webm"}:
                        dst_name = f"media_{idx:02d}.mp4"
                        grade_cfg = dict((spec.get("style") or {}).get("grade") or {})
                        if sc.get("template") == "device_screen_insert" and sc.get("device_insert"):
                            di_obj = sc["device_insert"]
                            dmode = str(di_obj.get("mode") or "cutaway").strip().lower()
                            sid_key = str(sc.get("id") or comp_id)
                            if dmode == "cutaway":
                                # Method (a) Default: full-frame flat-bezel cutaway -- omit moving stock laptop behind it!
                                device_pin_metrics.setdefault(sid_key, {"mode": "cutaway", "corner_residual_px": 0.0, "bg_motion_px": 0.0})
                            elif dmode == "locked_pin":
                                # Method (b): Static corner pin ONLY when camera motion <= 0.50 px/frame!
                                lp_res = static_pin_screen_clip(
                                    resolved, float(sc.get("ss") or 0.0), dur, W, H_px, fps,
                                    di_obj, grade_cfg, assets_dir / dst_name,
                                )
                                device_pin_metrics[sid_key] = {"mode": "locked_pin", **lp_res}
                                if lp_res.get("applied"):
                                    sc = {**sc, "_pinned_in_video": True}
                                    media_rel = f"assets/{dst_name}"
                            elif dmode == "ots_defocus_cutaway":
                                # Method (c): OTS with defocused screen for opening beat, then hard-cut to flat cutaway!
                                split_t = round(min(1.30, dur * 0.28), 3)
                                defocus_screen_clip(
                                    resolved, float(sc.get("ss") or 0.0), split_t + 0.15, W, H_px, fps,
                                    grade_cfg, assets_dir / dst_name,
                                )
                                sc = {**sc, "_ots_split_t": split_t}
                                media_rel = f"assets/{dst_name}"
                                device_pin_metrics[sid_key] = {"mode": "ots_defocus_cutaway", "corner_residual_px": 0.0, "bg_motion_px": 0.0}
                            elif dmode == "tracked_screen" and di_obj.get("opt_in_tracking"):
                                # Opt-in ONLY planar tracking; QC enforces `corner_residual_px <= 0.65`!
                                pj = measure_pin_jitter_px(resolved, ss=float(sc.get("ss") or 0.0), dur=min(3.0, dur))
                                pinned = track_and_pin_screen_clip(
                                    resolved, float(sc.get("ss") or 0.0), dur, W, H_px, fps,
                                    di_obj, grade_cfg, assets_dir / dst_name,
                                )
                                device_pin_metrics[sid_key] = {"mode": "tracked_screen", "pinned": pinned, **pj}
                                if pinned:
                                    sc = {**sc, "_pinned_in_video": True}
                                    media_rel = f"assets/{dst_name}"
                            else:
                                # Un-opted `tracked_screen` automatically uses zero-swim `cutaway`
                                device_pin_metrics[sid_key] = {"mode": "cutaway", "corner_residual_px": 0.0, "bg_motion_px": 0.0}
                        elif str(sc.get("sync_mode") or "none") in lipsync.SHIPPABLE_SYNC_MODES:
                            s_mode_sync = str(sc.get("sync_mode"))
                            ls_res = lipsync.run_real_lipsync_or_presynced(
                                resolved, float(sc.get("ss") or 0.0), dur, W, H_px, fps,
                                vo_wav, cur_t, s_mode_sync, assets_dir / dst_name,
                            )
                            lipsync_results[str(sc.get("id") or comp_id)] = ls_res
                            if ls_res.get("applied") and (assets_dir / dst_name).is_file():
                                media_rel = f"assets/{dst_name}"
                        if not media_rel and sc.get("template") != "device_screen_insert":
                            how = dict(slow_motion=float(sc.get("slow_motion") or 1.0), clean_plate=end_role in ("clean_slogan", "label_frame"))
                            # cutting a clip to size takes seconds: an edit elsewhere in the film takes the one already cut
                            seen = resolved.stat()
                            key = hashlib.sha256(repr((str(resolved), seen.st_mtime_ns, seen.st_size, sc.get("ss"), dur, W, H_px, fps,
                                                       sorted(grade_cfg.items()), how)).encode()).hexdigest()[:20]
                            ready = out_dir / "prepared" / f"{key}.mp4"
                            if not ready.is_file():
                                ready.parent.mkdir(parents=True, exist_ok=True)
                                part = ready.with_name(f"{key}.part.mp4")
                                prepare_footage_clip(resolved, float(sc.get("ss") or 0.0), dur, W, H_px, fps, grade_cfg, part, **how)
                                part.replace(ready)
                            used_clips.add(ready.name)
                            shutil.copy2(ready, assets_dir / dst_name)
                            media_rel = f"assets/{dst_name}"
                    else:
                        dst_name = f"media_{idx:02d}{dst_ext}"
                        shutil.copy2(resolved, assets_dir / dst_name)
                        media_rel = f"assets/{dst_name}"

        tpl_doc, inner_html, js_lines = _scene_subcomposition(comp_id, sc, st, ep, meta, media_rel)
        (sub_dir / f"{comp_id}.html").write_text(tpl_doc, encoding="utf-8")
        hosts_html.append(
            f'    <div id="{comp_id}" data-composition-id="{comp_id}" '
            f'data-composition-src="compositions/{comp_id}.html" '
            f'data-start="{cur_t:.3f}" data-duration="{dur:.3f}" '
            f'data-track-index="0" data-track-kind="graphics" '
            f'data-width="{W}" data-height="{H_px}" style="z-index:{idx};"></div>'
        )
        preview_mounts.append({"id": comp_id, "start": cur_t, "dur": dur, "z": idx, "html": inner_html, "js": js_lines})
        cur_t = round(cur_t + dur, 3)

    total_dur = round(max(0.5, cur_t), 3)
    for old in (out_dir / "prepared").glob("*.mp4"):
        if old.name not in used_clips:
            old.unlink(missing_ok=True)

    # 1. Lay out titles first (max 1 concurrent title, >= 1.5s hold, >= 0.35s gap)
    laid_titles = layout_non_overlapping_titles(spec.get("titles") or [], [], total_dur)
    for t_obj in laid_titles:
        forbidden_sub_windows.append((round(max(0.0, float(t_obj["at"]) - 0.08), 3), round(float(t_obj["at"]) + float(t_obj["dur"]) + 0.08, 3)))

    # 2. Build broadcast-compliant subtitle events OUTSIDE all title & clean_slogan/label windows!
    cap_cfg = spec.get("captions") or {}
    cap_style = cap_cfg.get("style", "clean")
    subtitle_events: list[dict] = []
    if cap_cfg.get("enabled", True) and cap_style != "none" and vo_words:
        subtitle_events = pacing.build_subtitles_from_words(
            vo_words, total_dur=total_dur, aspect=str(meta.get("aspect") or "16:9"),
            forbidden_windows=forbidden_sub_windows,
        )

    for tidx, t_obj in enumerate(laid_titles, 1):
        at = round(float(t_obj["at"]), 3)
        tdur = round(float(t_obj["dur"]), 3)
        comp_id = f"title_{tidx:02d}"
        tpl_doc, inner_html, js_lines = _overlay_title_subcomposition(comp_id, t_obj, st, ep)
        (sub_dir / f"{comp_id}.html").write_text(tpl_doc, encoding="utf-8")
        hosts_html.append(
            f'    <div id="{comp_id}" data-composition-id="{comp_id}" '
            f'data-composition-src="compositions/{comp_id}.html" '
            f'data-start="{at:.3f}" data-duration="{tdur:.3f}" '
            f'data-track-index="1" data-track-kind="graphics" '
            f'data-width="{W}" data-height="{H_px}" style="z-index:{50 + tidx};"></div>'
        )
        preview_mounts.append({"id": comp_id, "start": at, "dur": tdur, "z": 50 + tidx, "html": inner_html, "js": js_lines})

    # Global captions on lane 2 in chunks of <= 3 events per sub-composition (keeps hyperframes lint 0 warnings)
    if subtitle_events:
        chunk_sz = 3
        for ci, off in enumerate(range(0, len(subtitle_events), chunk_sz), 1):
            chunk = subtitle_events[off:off + chunk_sz]
            c_start = round(chunk[0]["s"], 3)
            c_end = round(min(total_dur, chunk[-1]["e"] + 0.04), 3)
            c_dur = round(max(0.20, c_end - c_start), 3)
            comp_id = f"captions_{ci:02d}"
            tpl_doc, inner_html, js_lines = _captions_subcomposition_events(comp_id, chunk, cap_style, c_start, c_dur, st, ep)
            (sub_dir / f"{comp_id}.html").write_text(tpl_doc, encoding="utf-8")
            hosts_html.append(
                f'    <div id="{comp_id}" data-composition-id="{comp_id}" '
                f'data-composition-src="compositions/{comp_id}.html" '
                f'data-start="{c_start:.3f}" data-duration="{c_dur:.3f}" '
                f'data-track-index="2" data-track-kind="captions" '
                f'data-width="{W}" data-height="{H_px}" style="z-index:90;"></div>'
            )
            preview_mounts.append({"id": comp_id, "start": c_start, "dur": c_dur, "z": 90, "html": inner_html, "js": js_lines})

    vars_decl = json.dumps([
        {"id": "accent", "type": "color", "label": "Accent", "default": st["colors"]["accent"]},
        {"id": "bg", "type": "color", "label": "Background", "default": st["colors"]["bg"]},
        {"id": "title", "type": "string", "label": "Title", "default": meta.get("title", "")},
    ], ensure_ascii=False)

    index_html = f"""<!doctype html>
<html lang="{_esc(meta.get('lang', 'en'))}" data-composition-variables='{_esc(vars_decl)}'>
<head>
  <meta charset="utf-8">
  <title>{_esc(meta.get("title") or "Film Composition")}</title>
  <style>
    html, body {{ margin: 0; padding: 0; background: {st["colors"]["bg"]}; overflow: hidden; }}
    #root {{ position: relative; width: {W}px; height: {H_px}px; overflow: hidden; }}
    .stage-bg {{ position: absolute; inset: 0; background: {st["colors"]["bg"]}; }}
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{total_dur:.3f}" data-width="{W}" data-height="{H_px}" data-fps="{fps}" data-no-timeline="true">
    <div class="stage-bg" data-layout-ignore></div>
{chr(10).join(hosts_html)}
  </div>
  <script src="assets/gsap.min.js"></script>
</body>
</html>
"""
    (comp_dir / "index.html").write_text(index_html, encoding="utf-8")

    preview_str = build_preview_html(spec, st, ep, total_dur, fps, preview_mounts, gsap_inline)
    (out_dir / "preview.html").write_text(preview_str, encoding="utf-8")

    return {
        "composition_dir": comp_dir,
        "preview_path": out_dir / "preview.html",
        "preview_html": preview_str,
        "width": W,
        "height": H_px,
        "fps": fps,
        "duration_s": total_dur,
        "subtitle_events": subtitle_events,
        "laid_titles": laid_titles,
        "lipsync_results": lipsync_results,
        "device_pin_metrics": device_pin_metrics,
    }


def build_preview_html(spec: dict, st: dict, ep: dict, total_dur: float, fps: int,
                       mounts: list[dict], gsap_js: str | None = None) -> str:
    """Build one self-contained playable/scrubbable HTML document (`window.__vidSeek(t)`)."""
    W, H_px = ep["width"], ep["height"]
    gsap_code = gsap_js if gsap_js is not None else GSAP_SHIM_JS
    mount_divs = []
    mount_meta = []
    init_js = ["window.__vidTimelines = {};"]
    for m in mounts:
        cid = m["id"]
        inlined = str(m["html"]).replace('src="assets/', 'src="composition/assets/')
        mount_divs.append(
            f'<div id="host-{cid}" data-start="{m["start"]}" data-dur="{m["dur"]}" '
            f'style="position:absolute;inset:0;overflow:hidden;z-index:{m["z"]};display:none;">{inlined}</div>'
        )
        mount_meta.append({"id": cid, "start": m["start"], "dur": m["dur"]})
        if m["js"]:
            init_js.append(f"(function(){{ const tl = gsap.timeline({{ paused: true }}); {' '.join(m['js'])} window.__vidTimelines['{cid}'] = tl; }})();")

    return f"""<!doctype html>
<html lang="{_esc((spec.get('meta') or {}).get('lang', 'en'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc((spec.get('meta') or {}).get('title') or 'Preview')}</title>
<style>
  html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; background: {st["colors"]["bg"]}; overflow: hidden; display: flex; align-items: center; justify-content: center; }}
  #stage-wrap {{ position: relative; flex: none; width: {W}px; height: {H_px}px; background: {st["colors"]["bg"]}; overflow: hidden; transform-origin: center center; }}
</style>
</head>
<body>
<div id="stage-wrap" data-duration="{total_dur}" data-width="{W}" data-height="{H_px}" data-fps="{fps}">
  {"".join(mount_divs)}
</div>
<script>{gsap_code}</script>
<script>
(function(){{
  const MOUNTS = {json.dumps(mount_meta)};
  const TOTAL = {total_dur};
  const W = {W}, H = {H_px};
  {" ".join(init_js)}
  function fit() {{
    const wrap = document.getElementById('stage-wrap');
    if (!wrap || window.__vidFixedScale) return;
    const s = Math.min(window.innerWidth / W, window.innerHeight / H);
    wrap.style.transform = 'scale(' + s + ')';
  }}
  window.addEventListener('resize', fit);
  fit();
  window.__vidSeek = function(t) {{
    const clamped = Math.max(0, Math.min(TOTAL - 0.001, Number(t) || 0));
    for (let i = 0; i < MOUNTS.length; i++) {{
      const m = MOUNTS[i];
      const host = document.getElementById('host-' + m.id);
      if (!host) continue;
      const active = clamped >= m.start && clamped < (m.start + m.dur);
      host.style.display = active ? 'block' : 'none';
      if (!active) continue;
      const localT = clamped - m.start;
      const clips = host.querySelectorAll('.clip');
      for (let c = 0; c < clips.length; c++) {{
        const ce = clips[c];
        const cs = parseFloat(ce.getAttribute('data-start') || '0');
        const cd = parseFloat(ce.getAttribute('data-duration') || String(m.dur));
        ce.style.visibility = (localT >= cs && localT < cs + cd) ? 'visible' : 'hidden';
      }}
      const vids = host.querySelectorAll('video');
      for (let v = 0; v < vids.length; v++) {{
        try {{ if (Math.abs((vids[v].currentTime || 0) - localT) > 0.06) vids[v].currentTime = localT; }} catch (e) {{}}
      }}
      const tl = window.__vidTimelines[m.id];
      if (tl) tl.seek(localT, host);
    }}
    window.__vidTime = clamped;
  }};
  // for the frame by frame renderer: put every clip on this exact moment and wait until its picture is there
  window.__vidSettle = async function(t) {{
    window.__vidFixedScale = true;
    window.__vidSeek(t);
    const m = MOUNTS.filter((x) => t >= x.start && t < x.start + x.dur);
    const jobs = [];
    for (const x of m) for (const v of document.getElementById('host-' + x.id).querySelectorAll('video')) jobs.push(new Promise((ok, no) => {{
      const want = Math.min(t - x.start, Math.max(0, (v.duration || 1e9) - 0.001));
      const fin = () => {{ clearTimeout(stop); ok(); }};
      const stop = setTimeout(() => no(new Error('a clip did not show its picture at ' + t.toFixed(2) + ' s')), 20000);
      const go = () => {{
        if (Math.abs(v.currentTime - want) < 0.001 && !v.seeking && v.readyState >= 2) return fin();
        v.addEventListener('seeked', fin, {{ once: true }}); v.currentTime = want;
      }};
      v.onerror = () => {{ clearTimeout(stop); no(new Error('a clip cannot be played by this browser')); }};
      if (v.readyState >= 1) go(); else {{ v.preload = 'auto'; v.addEventListener('loadedmetadata', go, {{ once: true }}); }}
    }}));
    if (jobs.length) {{ await Promise.all(jobs); await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); }}
  }};
  window.__vidSeek(0.15);
  window.addEventListener('message', function(ev) {{
    if (ev.data && ev.data.type === 'vid-seek') window.__vidSeek(ev.data.time);
  }});
}})();
</script>
</body>
</html>
"""
