"""Compile `film.json` into a deterministic HyperFrames HTML composition (`index.html` + `compositions/*.html`).

Also builds a self-contained single-page `preview.html` (`window.__vidSeek(seconds)`) used by the Web UI
timeline scrubber and the zero-Node Playwright fallback renderer. No external network requests anywhere.
"""
from __future__ import annotations

import html as H
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

from . import presets, spec as spec_mod, style as style_mod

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
    candidates = [
        cache / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js",
        Path("/tmp/hf-probe/node_modules/gsap/dist/gsap.min.js"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def prepare_footage_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                         fps: int, grade: dict | None, out_mp4: Path) -> Path:
    """Scale/crop `src_path` to exact `(width, height)`, apply subtle cinema grade, and encode clean MP4."""
    g = grade or {}
    warmth = float(g.get("warmth", 1.04))
    contrast = float(g.get("contrast", 1.04))
    sat = float(g.get("saturation", 1.03))
    rs = round((warmth - 1.0) * 0.45 + float(g.get("grade_rs", 0.0)), 3)
    bs = round(-rs * 0.75, 3)
    vig = ",vignette=PI/6" if g.get("vignette", True) else ""
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},"
        f"unsharp=5:5:0.35:5:5:0.0,"
        f"eq=contrast={contrast:.2f}:saturation={sat:.2f},"
        f"colorbalance=rs={rs:.3f}:gs=0.008:bs={bs:.3f}{vig},"
        f"fps={fps},format=yuv420p"
    )
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *nice_p, "ffmpeg", "-y", "-v", "error", "-threads", "2",
        "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur:.3f}",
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
        [*nice_p, "ffmpeg", "-y", "-v", "error", "-t", str(dur), "-i", str(clip_path), *cap_in,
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


def _scene_subcomposition(comp_id: str, sc: dict, st: dict, ep: dict,
                          meta: dict, media_rel: str | None) -> tuple[str, str, list[str]]:
    """Build `(template_html, inline_body_html, js_lines)` for one scene."""
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    portrait = H_px > W
    dur = round(float(sc.get("dur", 4.0)), 3)
    clip_dur = round(max(0.2, dur - 0.02), 3)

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

    body_blocks: list[str] = [bg_decor, media_html, trn_html]

    if tpl == "footage_shot":
        badge_txt = _esc(sc.get("badge") or "")
        headline_raw = str(sc.get("headline") or "").strip()
        subline_raw = str(sc.get("subline") or "").strip().replace(" | ", "  ·  ")
        sub_bottom = int(H_px * (0.25 if portrait else 0.19))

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
        if subline_raw:
            overlay_parts.append(
                f'<div id="{comp_id}-fsub" data-layout-allow-caption-zone style="position:absolute;left:{pad_x}px;right:{pad_x}px;'
                f'bottom:{int(H_px*0.045)}px;text-align:center;color:rgba(248,250,252,0.88);'
                f'font-family:\'{f["body"]}\',sans-serif;font-size:{int(short_edge*0.019)}px;font-weight:500;'
                f'text-shadow:0 2px 10px rgba(0,0,0,0.85);">{_esc(subline_raw)}</div>'
            )
            js.append(
                f'tl.fromTo("#{comp_id}-fsub", {{ opacity: 0 }}, '
                f'{{ opacity: 0.92, duration: 0.35, ease: "power2.out" }}, 0.25);'
            )
        if overlay_parts:
            body_blocks.append(
                f'<div id="{comp_id}-fg-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
                f'style="position:absolute;inset:0;pointer-events:none;z-index:12;">{"".join(overlay_parts)}</div>'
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

        if mot == "blur_reveal" and " " in headline_raw:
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

        body_blocks.append(
            f'{ring_html}'
            f'<div id="{comp_id}-plate-clip" class="clip" data-start="0" data-duration="{clip_dur}" '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;top:{pad_y}px;bottom:{int(H_px*0.22)}px;'
            f'display:flex;flex-direction:column;align-items:{align_css};justify-content:center;text-align:{txt_align};z-index:10;">'
            f'{beat_html}'
            f'<div id="{comp_id}-hero" style="max-width:{int(W*0.78)}px;">'
            + (f'<div style="color:{c["accent"]};font-family:\'{f["body"]}\',sans-serif;font-size:{kick_px}px;font-weight:700;letter-spacing:0.08em;margin-bottom:14px;">{kicker}</div>' if kicker and not beat_html else "")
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
    """Natural editorial title added in the edit: per-word blur-in (0.13s, 0.067s stagger, dead-still hold)."""
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    dur = round(float(t_obj.get("dur", 2.4)), 3)
    clip_dur = round(max(0.18, dur - 0.02), 3)
    c = st["colors"]
    f = st["fonts"]
    place = t_obj.get("place", "neg-space")
    mot = t_obj.get("motion", "blur_reveal")
    sz = int(short_edge * float(t_obj.get("size_pct") or 0.054))

    pos_style = {
        "top-center": f"top:{int(H_px*0.11)}px;left:{int(W*0.10)}px;right:{int(W*0.10)}px;justify-content:center;text-align:center;",
        "upper-left": f"top:{int(H_px*0.12)}px;left:{int(W*0.10)}px;right:{int(W*0.14)}px;justify-content:flex-start;text-align:left;",
        "lower-left": f"bottom:{int(H_px*0.24)}px;left:{int(W*0.10)}px;right:{int(W*0.14)}px;justify-content:flex-start;text-align:left;",
        "neg-space": f"top:{int(H_px*0.11)}px;right:{int(W*0.10)}px;left:{int(W*0.10)}px;justify-content:flex-end;text-align:right;",
        "center": f"inset:0;align-items:center;justify-content:center;text-align:center;",
    }.get(place, f"top:{int(H_px*0.12)}px;left:{int(W*0.10)}px;justify-content:flex-start;")

    raw_txt = str(t_obj.get("text") or "").replace("|", " ").strip()
    js: list[str] = []
    if mot == "blur_reveal" and " " in raw_txt:
        spans, nw = _word_spans(comp_id, "tw", raw_txt)
        inner_txt = spans
        for wi in range(nw):
            wst = round(0.02 + wi * 0.067, 3)
            js.append(
                f'tl.fromTo("#{comp_id}-tw-w{wi}", {{ opacity: 0, filter: "blur(7px)" }}, '
                f'{{ opacity: 1, filter: "blur(0px)", duration: 0.13, ease: "power3.out" }}, {wst:.3f});'
            )
    else:
        inner_txt = _esc(raw_txt)
        js = _motion_tweens_js(f"#{comp_id}-pill", mot, dur, float(st["motion"].get("bpm") or 112), 0.02)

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


def _group_caption_phrases(words: list[dict], max_words: int = 5) -> list[dict]:
    """Group timed words into legible lower-third caption phrases."""
    groups: list[dict] = []
    cur: list[dict] = []
    for w in words:
        cur.append(w)
        ends_sent = str(w.get("w") or "").endswith((".", "!", "?", ",", ";", "。", "！", "？", "，"))
        if len(cur) >= max_words or ends_sent:
            groups.append({
                "s": round(float(cur[0]["s"]), 3),
                "e": round(float(cur[-1]["e"]) + 0.08, 3),
                "words": list(cur),
            })
            cur = []
    if cur:
        groups.append({
            "s": round(float(cur[0]["s"]), 3),
            "e": round(float(cur[-1]["e"]) + 0.10, 3),
            "words": list(cur),
        })
    # Prevent overlap between consecutive phrase groups
    for i in range(len(groups) - 1):
        if groups[i]["e"] > groups[i + 1]["s"]:
            groups[i]["e"] = round(max(groups[i]["s"] + 0.12, groups[i + 1]["s"] - 0.02), 3)
    return groups


def _captions_subcomposition(comp_id: str, words: list[dict], cap_style: str,
                             total_dur: float, st: dict, ep: dict) -> tuple[str, str, list[str]]:
    W, H_px = ep["width"], ep["height"]
    short_edge = min(W, H_px)
    c = st["colors"]
    f = st["fonts"]
    bottom_px = int(H_px * ep["caption_bottom_pct"])
    pad_x = int(W * 0.10)
    font_px = int(short_edge * 0.032)

    phrases = _group_caption_phrases(words)
    blocks: list[str] = []
    js: list[str] = []

    for gi, grp in enumerate(phrases):
        gs = grp["s"]
        gd = round(min(total_dur - 0.02, grp["e"]) - gs, 3)
        if gd <= 0.08 or gs >= total_dur - 0.05:
            continue
        gid = f"{comp_id}-p{gi}"
        if cap_style == "karaoke":
            w_spans = []
            for wi, w in enumerate(grp["words"]):
                wid = f"{gid}-w{wi}"
                w_spans.append(f'<span id="{wid}" style="display:inline-block;margin:0 4px;">{_esc(w["w"])}</span>')
                ws = max(gs, float(w["s"]))
                js.append(
                    f'tl.fromTo("#{wid}", {{ opacity: 0.62, scale: 1 }}, '
                    f'{{ opacity: 1, scale: 1.06, duration: 0.10, ease: "power2.out" }}, {ws:.3f});'
                )
            txt_html = "".join(w_spans)
        else:
            txt_html = _esc(" ".join(w["w"] for w in grp["words"]))

        pill_bg = f"{c['accent']}" if cap_style == "boxed" else f"{c['surface']}EC"
        pill_ink = "#0B0F17" if (cap_style == "boxed" and style_mod.luminance(c["accent"]) > 0.35) else c["ink"]
        border = f"2px solid {c['accent']}" if cap_style == "pop" else f"1px solid {c['line']}"

        blocks.append(
            f'<div id="{gid}-clip" class="clip" data-start="{gs}" data-duration="{gd}" data-layout-allow-caption-zone '
            f'style="position:absolute;left:{pad_x}px;right:{pad_x}px;bottom:{bottom_px}px;'
            f'display:flex;justify-content:center;pointer-events:none;z-index:90;">'
            f'<div id="{gid}" style="padding:10px 24px;border-radius:14px;background:{pill_bg};border:{border};'
            f'color:{pill_ink};font-family:\'{f["caption"]}\',sans-serif;font-size:{font_px}px;font-weight:700;'
            f'text-align:center;line-height:1.3;box-shadow:0 10px 26px rgba(0,0,0,0.38);">{txt_html}</div></div>'
        )
        if cap_style == "pop":
            js.append(
                f'tl.fromTo("#{gid}", {{ scale: 0.86, opacity: 0 }}, '
                f'{{ scale: 1, opacity: 1, duration: 0.14, ease: "power3.out" }}, {gs:.3f});'
            )
        else:
            js.append(
                f'tl.fromTo("#{gid}", {{ opacity: 0, y: 8 }}, '
                f'{{ opacity: 1, y: 0, duration: 0.14, ease: "power2.out" }}, {gs:.3f});'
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


def compile_composition(raw_spec: dict, out_dir: Path, vo_words: list[dict] | None = None,
                        base_dir: Path | None = None) -> dict:
    """Compile `film.json` into a HyperFrames project in `out_dir` + interactive `preview.html`."""
    spec = spec_mod.normalise(raw_spec)
    errs = spec_mod.validate(spec)
    if errs:
        raise spec_mod.SpecError(errs)

    meta = spec["meta"]
    ep = presets.export_preset(meta.get("aspect"))
    W, H_px, fps = ep["width"], ep["height"], int(meta.get("fps") or ep["fps"])
    st = style_mod.resolve(spec.get("style"))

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

    cur_t = 0.0
    for idx, sc in enumerate(spec["scenes"], 1):
        comp_id = f"scene_{idx:02d}"
        dur = round(float(sc["dur"]), 3)
        media_rel = None

        src_candidate = ""
        if sc.get("asset") and sc["asset"] in assets_map:
            src_candidate = assets_map[sc["asset"]]["src"]
        elif sc.get("clip"):
            src_candidate = sc["clip"]

        if src_candidate and base_dir is not None and not src_candidate.startswith("data:"):
            resolved = (base_dir / src_candidate).resolve()
            if resolved.is_file() and str(resolved).startswith(str(base_dir.resolve())):
                gs = sc.get("green_screen")
                if isinstance(gs, dict) and gs.get("capture") and gs.get("dst_rect"):
                    cap_p = (base_dir / str(gs["capture"])).resolve()
                    if cap_p.is_file() and str(cap_p).startswith(str(base_dir.resolve())):
                        keyed_name = f"keyed_{idx:02d}.mp4"
                        key_greenscreen_clip(resolved, cap_p, gs["dst_rect"], dur, W, H_px, fps, assets_dir / keyed_name)
                        media_rel = f"assets/{keyed_name}"
                if not media_rel:
                    dst_ext = resolved.suffix.lower()
                    if dst_ext in {".mp4", ".mov", ".webm"}:
                        dst_name = f"media_{idx:02d}.mp4"
                        grade_cfg = dict((spec.get("style") or {}).get("grade") or {})
                        prepare_footage_clip(
                            resolved, float(sc.get("ss") or 0.0), dur, W, H_px, fps,
                            grade_cfg, assets_dir / dst_name,
                        )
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

    # Standalone title overlays on lane 1
    for tidx, t_obj in enumerate(spec.get("titles") or [], 1):
        at = round(float(t_obj.get("at", 0.0)), 3)
        tdur = round(min(float(t_obj.get("dur", 2.0)), max(0.2, total_dur - at)), 3)
        if at >= total_dur - 0.1 or tdur <= 0.15:
            continue
        comp_id = f"title_{tidx:02d}"
        tpl_doc, inner_html, js_lines = _overlay_title_subcomposition(comp_id, {**t_obj, "dur": tdur}, st, ep)
        (sub_dir / f"{comp_id}.html").write_text(tpl_doc, encoding="utf-8")
        hosts_html.append(
            f'    <div id="{comp_id}" data-composition-id="{comp_id}" '
            f'data-composition-src="compositions/{comp_id}.html" '
            f'data-start="{at:.3f}" data-duration="{tdur:.3f}" '
            f'data-track-index="1" data-track-kind="graphics" '
            f'data-width="{W}" data-height="{H_px}" style="z-index:{50 + tidx};"></div>'
        )
        preview_mounts.append({"id": comp_id, "start": at, "dur": tdur, "z": 50 + tidx, "html": inner_html, "js": js_lines})

    # Global captions on lane 2 in chunks of <= 4 clips per sub-composition (keeps hyperframes lint 0 warnings)
    cap_cfg = spec.get("captions") or {}
    cap_style = cap_cfg.get("style", "clean")
    if cap_cfg.get("enabled", True) and cap_style != "none" and vo_words:
        all_phrases = [
            p for p in _group_caption_phrases(vo_words)
            if p["s"] < total_dur - 0.05 and (min(total_dur - 0.02, p["e"]) - p["s"]) > 0.08
        ]
        chunk_sz = 3
        for ci, off in enumerate(range(0, len(all_phrases), chunk_sz), 1):
            chunk = all_phrases[off:off + chunk_sz]
            c_start = round(chunk[0]["s"], 3)
            c_end = round(min(total_dur, chunk[-1]["e"] + 0.04), 3)
            c_dur = round(max(0.15, c_end - c_start), 3)
            local_words = []
            for grp in chunk:
                for w in grp["words"]:
                    local_words.append({
                        "w": w["w"],
                        "s": round(max(0.0, float(w["s"]) - c_start), 3),
                        "e": round(max(0.05, min(c_dur - 0.02, float(w["e"]) - c_start)), 3),
                    })
            comp_id = f"captions_{ci:02d}"
            tpl_doc, inner_html, js_lines = _captions_subcomposition(comp_id, local_words, cap_style, c_dur, st, ep)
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
  #stage-wrap {{ position: relative; width: {W}px; height: {H_px}px; background: {st["colors"]["bg"]}; overflow: hidden; transform-origin: center center; }}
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
  window.__vidSeek(0.15);
  window.addEventListener('message', function(ev) {{
    if (ev.data && ev.data.type === 'vid-seek') window.__vidSeek(ev.data.time);
  }});
}})();
</script>
</body>
</html>
"""
