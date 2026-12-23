"""Render pipeline: HyperFrames (HTML -> MP4) + FFmpeg packaging + Kokoro VO + Mixkit music + QC gate.

Primary renderer: HeyGen HyperFrames CLI (`hyperframes@0.10.40`, Apache-2.0).
Fallback renderer: deterministic Playwright frame-by-frame stepper (`window.__vidSeek`) + FFmpeg `libx264`
when Node 22.19+ / HyperFrames is unavailable (for example in offline Python-only containers).
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import audio, compile as compile_mod, footage, presets, qc, sfx as sfx_mod, spec as spec_mod, tempo
from . import tools


class QualityError(Exception):
    def __init__(self, report: dict):
        self.report = report
        super().__init__(f"governance failed: {report.get('fails', 1)} fail(s)")


def hyperframes_bin() -> str | None:
    """The HyperFrames CLI when it is installed; None means frames are taken with Chrome or Edge."""
    if (os.environ.get("VID_ENGINE_RENDERER") or "").strip().lower() == "playwright":
        return None
    explicit = os.environ.get("VID_ENGINE_HYPERFRAMES")
    if explicit and Path(explicit).is_file():
        return explicit
    on_path = shutil.which("hyperframes")
    if on_path:
        return on_path

    cache_prefix = audio.cache_root() / "hyperframes"
    cached_bin = cache_prefix / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    if cached_bin.is_file():
        return str(cached_bin)

    # Installing it is the person's choice: VID_ENGINE_BOOTSTRAP_HF=1 (npm, Node >= 22.19)
    npm = shutil.which("npm")
    node = shutil.which("node")
    if npm and node and (os.environ.get("VID_ENGINE_BOOTSTRAP_HF") == "1"):
        try:
            ver = subprocess.run([node, "-v"], capture_output=True, text=True, timeout=5).stdout.strip().lstrip("v")
            parts = [int(x) for x in ver.split(".")[:2]]
            if (parts[0], parts[1]) >= (22, 19):
                cache_prefix.mkdir(parents=True, exist_ok=True)
                r = subprocess.run(
                    [npm, "install", "--no-save", "--prefix", str(cache_prefix), "hyperframes@0.10.40", "gsap@3.14.2"],
                    capture_output=True, text=True, timeout=120,
                )
                if r.returncode == 0 and cached_bin.is_file():
                    return str(cached_bin)
        except Exception:
            pass
    return None


def lint_composition(comp_dir: Path) -> dict:
    """Run `hyperframes lint` when available; return `{ran, ok, errors, warnings, raw}`."""
    hf = hyperframes_bin()
    if not hf:
        return {"ran": False, "ok": True, "errors": 0, "warnings": 0, "raw": ""}
    env = {**os.environ, "HYPERFRAMES_TELEMETRY": "0", "CI": "1"}
    proc = subprocess.run([hf, "lint", str(comp_dir)], capture_output=True, text=True, env=env, timeout=60)
    raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
    m = re.search(r"(\d+)\s+error\(s\),\s*(\d+)\s+warning\(s\)", raw)
    errs = int(m.group(1)) if m else (0 if proc.returncode == 0 else 1)
    warns = int(m.group(2)) if m else 0
    return {"ran": True, "ok": proc.returncode == 0 and errs == 0, "errors": errs, "warnings": warns, "raw": raw.strip()}


_FRAME: contextvars.ContextVar = contextvars.ContextVar("frame", default=None)


@contextlib.contextmanager
def telling(stage, key: str = "render"):
    """Inside, the page hears every tenth frame: how far a film is and how long it still takes is measured, not guessed."""
    t = _FRAME.set(lambda i, n: stage(key, "running", f"frame {i} of {n}") if i % 10 == 0 or i == n else None)
    try:
        yield
    finally:
        _FRAME.reset(t)


def _render_via_hyperframes(hf_bin: str, comp_dir: Path, out_mp4: Path, fps: int,
                            width: int, height: int, quality: str = "draft") -> bool:
    """Render composition to raw silent MP4 via `hyperframes render`."""
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    env = {**os.environ, "HYPERFRAMES_TELEMETRY": "0", "CI": "1"}
    cmd = [
        *nice_p, hf_bin, "render", str(comp_dir),
        "-o", str(out_mp4),
        "--fps", str(fps),
        "--quality", quality,
        "--workers", os.environ.get("VID_ENGINE_HF_WORKERS", "2"),
        "--quiet",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=420)
    return proc.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 1024


def _launch_chromium(playwright, args: list[str]):
    for ch in ("chrome", "msedge", None):
        try:
            return playwright.chromium.launch(channel=ch, args=args) if ch else playwright.chromium.launch(args=args)
        except Exception:
            continue
    raise RuntimeError("No installed Chrome, Edge or Playwright Chromium found")


def _render_via_playwright(preview_path: Path, out_mp4: Path, width: int, height: int,
                           fps: int, duration_s: float) -> None:
    """Deterministic Playwright frame-seeking renderer (locks network, steps `window.__vidSeek`)."""
    from playwright.sync_api import sync_playwright

    total_frames = max(1, int(round(duration_s * fps)))
    chrom_args = [a for a in (os.environ.get("DECK_ENGINE_CHROMIUM_ARGS") or "--no-sandbox --disable-dev-shm-usage --disable-gpu").split() if a]
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []

    with tempfile.TemporaryDirectory(prefix="vid-pw-frames-") as tmp_s:
        frames_dir = Path(tmp_s)
        with sync_playwright() as p:
            browser = _launch_chromium(p, chrom_args)
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            # Block external network requests (server lock-down law)
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(("file://", "data:")) else route.abort())
            page = context.new_page()
            page.goto(preview_path.resolve().as_uri(), wait_until="load")
            page.evaluate("window.__vidFixedScale = true; document.getElementById('stage-wrap').style.transform = 'none';")
            for fi in range(total_frames):
                t = fi / float(fps)
                page.evaluate(f"window.__vidSettle({t:.5f})")
                page.screenshot(path=str(frames_dir / f"f{fi:05d}.jpg"), type="jpeg", quality=92)
                if tell := _FRAME.get():
                    tell(fi + 1, total_frames)
            browser.close()

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
                "-framerate", str(fps),
                "-i", str(frames_dir / "f%05d.jpg"),
                "-vf", f"scale={width}:{height}:flags=lanczos",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(out_mp4),
            ],
            check=True,
        )


def _enforce_size_budget(mp4_path: Path, max_mb: float, duration_s: float) -> None:
    """If the rendered MP4 exceeds `max_mb`, transcode once with constrained bitrate so it stays under limit."""
    limit_bytes = int(max_mb * 1_000_000)
    if not mp4_path.is_file() or mp4_path.stat().st_size <= limit_bytes:
        return
    target_kbps = max(400, int((limit_bytes * 8 * 0.85) / max(1.0, duration_s) / 1000) - 160)
    tmp_out = mp4_path.with_suffix(".capped.mp4")
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    subprocess.run(
        [
            *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
            "-i", str(mp4_path),
            "-c:v", "libx264", "-b:v", f"{target_kbps}k", "-maxrate", f"{int(target_kbps*1.2)}k",
            "-bufsize", f"{int(target_kbps*2)}k", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", str(tmp_out),
        ],
        check=True,
    )
    tmp_out.replace(mp4_path)


def write_packaging_artifacts(mp4_path: Path, out_dir: Path, duration_s: float) -> dict:
    """Extract `poster.jpg` (at ~15% into film) and tiled `contact.jpg` sheet."""
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    poster = out_dir / "poster.jpg"
    poster_t = min(max(0.25, duration_s * 0.12), max(0.1, duration_s - 0.2))
    subprocess.run(
        [*nice_p, tools.ff(), "-y", "-v", "error", "-ss", f"{poster_t:.2f}", "-i", str(mp4_path),
         "-frames:v", "1", "-q:v", "3", str(poster)],
        check=False,
    )

    frames_dir = out_dir / "frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    sample_fps = 1.0 if duration_s <= 36.0 else round(30.0 / duration_s, 3)
    subprocess.run(
        [*nice_p, tools.ff(), "-y", "-v", "error", "-i", str(mp4_path),
         "-vf", f"fps={sample_fps}", "-q:v", "3", str(frames_dir / "f%03d.jpg")],
        check=False,
    )
    frame_files = sorted(frames_dir.glob("f*.jpg"))
    if not frame_files and poster.is_file():
        shutil.copy2(poster, frames_dir / "f001.jpg")
        frame_files = sorted(frames_dir.glob("f*.jpg"))

    contact = out_dir / "contact.jpg"
    if frame_files:
        cols = min(6, len(frame_files))
        rows = max(1, math.ceil(len(frame_files) / cols))
        subprocess.run(
            [*nice_p, tools.ff(), "-y", "-v", "error", "-start_number", "1",
             "-i", str(frames_dir / "f%03d.jpg"),
             "-vf", f"scale=320:-2,tile={cols}x{rows}", "-frames:v", "1", str(contact)],
            check=False,
        )
    return {"poster": poster, "contact": contact, "frames": frame_files, "sample_fps": sample_fps}


def render(raw_spec: dict, out_dir: Path, aspect: str | None = None, pack: str | None = None,
           strict: bool = False, quality: str = "draft", base_dir: Path | None = None,
           allow_music_fetch: bool = False, snap_beats: bool = False) -> dict:
    """Full end-to-end render: beat detect -> VO -> SFX -> compile HyperFrames -> render -> mix -> edit.md -> QC."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec = spec_mod.normalise(raw_spec)
    if aspect:
        spec["meta"]["aspect"] = aspect
        spec["meta"]["social_cut"] = aspect in ("9:16", "4:5")
        spec["meta"]["fps"] = presets.export_preset(aspect)["fps"]
    if pack:
        spec["style"]["pack"] = pack

    errs = spec_mod.validate(spec)
    if errs:
        raise spec_mod.SpecError(errs)

    has_prim = any(isinstance(s, dict) and s.get("primitive") for s in spec.get("scenes") or [])
    if has_prim or str((spec.get("meta") or {}).get("motion_backend") or "") in ("numpy", "primitives"):
        from .motion.assemble import render_motion_film
        return render_motion_film(
            spec, out_dir, aspect=aspect, strict=strict,
            allow_music_fetch=allow_music_fetch, base_dir=base_dir, snap_onsets=True,
        )

    # 1. Pre-resolve primary music cue for beat detection, then run VOICE-FIRST synthesis & forced alignment!
    prelim_dur = max(1.0, sum(float(s.get("dur", 0)) for s in spec["scenes"]))
    fallback_bpm = float(((spec.get("style") or {}).get("theme") or {}).get("bpm") or 104.0)
    music_pre = audio.resolve_music(spec, prelim_dur + 12.0, out_dir, base_dir=base_dir, allow_fetch=allow_music_fetch)
    beat_info = tempo.detect_beats(
        music_pre.get("primary_source") or music_pre.get("path"),
        fallback_bpm=fallback_bpm, duration_s=prelim_dur + 12.0,
    )

    # 2. Voice-first engine default: synthesize full dialogue & VO FIRST, measure real word timings, stretch scenes!
    spec, vo_res = audio.build_voice_first_timeline(
        spec, out_dir, beats=beat_info.get("beats") if snap_beats else None,
    )
    if vo_res["method"] == "none" and snap_beats and beat_info.get("beats"):
        spec = tempo.snap_spec_to_beats(spec, beat_info["beats"])
    vo_words = vo_res["words"]
    vo_wav_for_mix = vo_res["wav"] if vo_res["method"] not in ("none", "silent") else None

    # 3. Compile HyperFrames composition + planar laptop tracking + on-camera lip-sync + 2-line broadcast captions
    comp_info = compile_mod.compile_composition(
        spec, out_dir, vo_words=vo_words, base_dir=base_dir, vo_wav=vo_wav_for_mix,
    )
    lint_res = lint_composition(comp_info["composition_dir"])

    # 4. Render silent video frames via HyperFrames (fallback to Playwright if unavailable)
    raw_video = out_dir / "_video_silent.mp4"
    hf_bin = hyperframes_bin()
    renderer_used = "playwright-fallback"
    if hf_bin and _render_via_hyperframes(
        hf_bin, comp_info["composition_dir"], raw_video,
        fps=comp_info["fps"], width=comp_info["width"], height=comp_info["height"], quality=quality,
    ):
        renderer_used = "hyperframes"
    else:
        _render_via_playwright(
            comp_info["preview_path"], raw_video,
            width=comp_info["width"], height=comp_info["height"],
            fps=comp_info["fps"], duration_s=comp_info["duration_s"],
        )

    # 5. Resolve final duration music score + SFX track and mix (-9 dB speech ducking, -16 LUFS, <= -1.0 dBTP)
    silent_mode = bool((spec.get("meta") or {}).get("silent"))
    music_res = audio.resolve_music(
        spec, comp_info["duration_s"], out_dir, base_dir=base_dir, allow_fetch=allow_music_fetch,
    )
    sfx_events = spec.get("sfx") or []
    sfx_wav = None
    sfx_res = {"events": 0, "origins": ["none"]}
    if sfx_events and not silent_mode:
        sfx_res = sfx_mod.render_sfx_track(
            sfx_events, comp_info["duration_s"], out_dir / "sfx_track.wav", allow_fetch=allow_music_fetch,
        )
        sfx_wav = sfx_res["wav"]

    final_mp4 = out_dir / "film.mp4"
    mus_cfg = spec.get("music") or {}
    mix_stats = audio.mix_audio_onto_video(
        raw_video, vo_wav_for_mix, music_res["path"], final_mp4,
        duration_s=comp_info["duration_s"], sfx_wav=sfx_wav, target_lufs=-16.0,
        music_vol=float(mus_cfg.get("volume", 0.26)), duck=bool(mus_cfg.get("duck", True)),
        duck_db=float(mus_cfg.get("duck_db", -9.0)), silent=silent_mode,
    )
    raw_video.unlink(missing_ok=True)
    _enforce_size_budget(final_mp4, max_mb=15.0, duration_s=comp_info["duration_s"])

    # 6. Extract poster + contact sheet + frames, write spec & onscreen allowlist
    pkg = write_packaging_artifacts(final_mp4, out_dir, comp_info["duration_s"])
    (out_dir / "film.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "onscreen.txt").write_text("\n".join(spec.get("onscreen_copy") or []) + "\n", encoding="utf-8")

    # 7. Governance / QC gate + edit.md licence ledger
    size_mb = round(final_mp4.stat().st_size / 1_000_000.0, 2) if final_mp4.is_file() else 0.0
    gap_info = qc.measure_vo_utterance_gaps(vo_res["wav"]) if vo_wav_for_mix else {"median_gap_s": 0.0, "gaps": []}
    report = qc.review(
        spec=spec,
        video_path=final_mp4,
        out_dir=out_dir,
        frames=pkg["frames"],
        sample_fps=pkg["sample_fps"],
        lint_info=lint_res,
        base_dir=base_dir,
        vo_words=vo_words,
        subtitle_events=comp_info.get("subtitle_events"),
        lipsync_results=comp_info.get("lipsync_results"),
        device_pin_metrics=comp_info.get("device_pin_metrics"),
        extra={
            "renderer": renderer_used,
            "voice_first": True,
            "voice_notes": vo_res.get("notes") or [],
            "vo_method": vo_res["method"],
            "vo_aligner": vo_res.get("aligner", "dtw"),
            "median_vo_gap_s": gap_info.get("median_gap_s", 0.0),
            "vo_gaps_s": gap_info.get("gaps", []),
            "device_pin_metrics": comp_info.get("device_pin_metrics", {}),
            "music_origin": music_res["origin"],
            "music_licence": music_res["licence"],
            "music_cues": music_res.get("cues", 1),
            "music_duck_db": mix_stats.get("music_duck_db", -9.0),
            "speech_to_music_db": mix_stats.get("speech_to_music_db", 9.0),
            "sfx_events": sfx_res["events"],
            "sfx_origins": sfx_res["origins"],
            "lipsync_shots": list((comp_info.get("lipsync_results") or {}).keys()),
            "detected_bpm": beat_info["bpm"],
            "beat_method": beat_info["method"],
            "aspect": spec["meta"]["aspect"],
            "width": comp_info["width"],
            "height": comp_info["height"],
            "duration_s": comp_info["duration_s"],
            "size_mb": size_mb,
        },
    )
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    edit_md = footage.write_edit_md(spec, report, out_dir / "edit.md", extra_deliverables=[
        {"file": "film.mp4", "size_mb": size_mb, "aspect": spec["meta"]["aspect"], "ok": report["ok"]},
    ])

    if strict and not report["ok"]:
        raise QualityError(report)

    return {
        "video": final_mp4,
        "poster": pkg["poster"],
        "contact": pkg["contact"],
        "edit_md": edit_md,
        "preview": comp_info["preview_path"],
        "composition": comp_info["composition_dir"],
        "spec": spec,
        "report": report,
    }
