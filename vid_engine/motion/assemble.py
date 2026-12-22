"""Assemble a recipe film: VO first, onset-snap cuts, primitive frames, mix, QC, contact sheet."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .. import audio, footage, presets, qc, render as render_mod, sfx as sfx_mod, tempo
from . import backend, onsets, primitives, recipes as recipes_mod
from .. import tools


def _ffmpeg_env() -> dict:
    env = os.environ.copy()
    ld = env.get("LD_LIBRARY_PATH") or ""
    if "tmux-root" in ld or "exec-daemon" in ld:
        env.pop("LD_LIBRARY_PATH", None)
    return env


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    nice = ["nice", "-n", "15"] if shutil.which("nice") else []
    return subprocess.run([*nice, *cmd], capture_output=True, text=True, check=False, env=_ffmpeg_env())


def render_primitive_clip(name: str, dur: float, width: int, height: int, fps: int,
                          out_mp4: Path, seed: int = 7, params: dict | None = None) -> Path:
    """Render one primitive to a silent MP4 (preview / test / film shot)."""
    params = dict(params or {})
    n_frames = max(1, int(round(dur * fps)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = tools.tmp(f"ve_frames_{out_mp4.stem}")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = tools.tmp(f"ve_clip_{out_mp4.stem}.mp4")
    be = backend.get_backend(params.pop("backend", None) if "backend" in params else "numpy")
    pal_keys = ("bg", "bg2", "ink", "muted", "accent", "accent2", "paper", "dark", "stage",
                "ui_kind", "text", "items", "prompt", "button", "pill_text", "mode", "device",
                "color", "size", "count", "n", "n_lines", "bubbles", "orb_scale", "end_scale",
                "collapse_s", "burst_s", "rush_s", "pill_t", "per_word", "footage_id",
                "footage_ids", "fill")
    kw = {k: params[k] for k in pal_keys if k in params}
    kw.update({k: v for k, v in params.items() if k not in kw and k not in ("backend",)})
    use_gl = (
        name in ("screen_explode", "implode")
        and max(width, height) > 640
        and str(params.get("force_numpy") or "") != "1"
    )
    if use_gl:
        from . import webgl_r
        if not webgl_r.webgl_available():
            raise RuntimeError(
                "WebGL explode/implode is required (headless Chrome + Three.js SwiftShader). "
                "Numpy fallback is tests-only (width <= 640)."
            )
        return webgl_r.render_webgl_clip(name, dur, width, height, fps, out_mp4,
                                         seed=seed, params=kw)
    rw, rh = width, height
    if max(width, height) > 1600:
        rw = max(640, (int(width * 0.88) // 2) * 2)
        rh = max(360, (int(height * 0.88) // 2) * 2)
    for i in range(n_frames):
        t = i / float(fps)
        img = be.render_frame(name, t, dur, rw, rh, seed=seed, **kw)
        img.convert("RGB").save(tmp / f"f{i:05d}.jpg", quality=88, optimize=False)
    _run([
        tools.ff(), "-y", "-v", "error", "-threads", "2",
        "-framerate", str(fps), "-i", str(tmp / "f%05d.jpg"),
        "-vf", f"scale={width}:{height}:flags=bilinear",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
    ])
    shutil.rmtree(tmp, ignore_errors=True)
    if not tmp_mp4.is_file() or tmp_mp4.stat().st_size < 400:
        raise RuntimeError(f"primitive clip failed: {name} -> {tmp_mp4}")
    shutil.copy2(tmp_mp4, out_mp4)
    tmp_mp4.unlink(missing_ok=True)
    if not out_mp4.is_file() or out_mp4.stat().st_size < 400:
        raise RuntimeError(f"primitive clip copy failed: {name} -> {out_mp4}")
    return out_mp4


def _scene_params(sc: dict, spec: dict) -> dict:
    vis = sc.get("visual") or {}
    params = dict(vis.get("params") or {})
    st = (spec.get("style") or {}).get("theme") or {}
    params.setdefault("bg", st.get("bg") or "#0B0F17")
    params.setdefault("ink", st.get("ink") or "#F8FAFC")
    params.setdefault("accent", st.get("accent") or "#F4A261")
    params.setdefault("accent2", st.get("accent2") or "#38BDF8")
    params.setdefault("muted", st.get("muted") or "#CBD5E1")
    if sc.get("headline") and "text" not in params:
        params["text"] = sc["headline"]
    return params


def render_motion_film(raw_spec: dict, out_dir: Path, aspect: str | None = None,
                       strict: bool = False, allow_music_fetch: bool = False,
                       base_dir: Path | None = None, snap_onsets: bool = True) -> dict:
    """Voice-first primitive assembly used by recipe films (and any spec with scene.primitive)."""
    from .. import spec as spec_mod

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = spec_mod.normalise(raw_spec)
    if aspect:
        spec["meta"]["aspect"] = aspect
        spec["meta"]["social_cut"] = aspect in ("9:16", "4:5")
        spec["meta"]["fps"] = presets.export_preset(aspect)["fps"]

    errs = spec_mod.validate(spec)
    if errs:
        raise spec_mod.SpecError(errs)

    ep = presets.export_preset(spec["meta"].get("aspect"))
    width, height, fps = ep["width"], ep["height"], int(ep["fps"])

    prelim_dur = max(1.0, sum(float(s.get("dur", 0)) for s in spec["scenes"]))
    if allow_music_fetch:                                   # 90 MB from the public release page: only when asked to go online
        try:
            audio.ensure_kokoro_weights()
        except Exception:
            pass
    music_pre = audio.resolve_music(spec, prelim_dur + 12.0, out_dir, base_dir=base_dir, allow_fetch=allow_music_fetch)
    spec, vo_res = audio.build_voice_first_timeline(spec, out_dir, beats=None)
    vo_words = vo_res["words"]
    vo_wav = vo_res["wav"] if vo_res["method"] != "none" else None
    if vo_res.get("method") in ("guide-synth", "silent"):
        raise RuntimeError(
            "Kokoro TTS is required for recipe films (a guide tone or silence is not a voice). "
            "Install kokoro-onnx and place kokoro-v1.0.int8.onnx + voices-v1.0.bin in "
            "~/.cache/vid-engine/kokoro (Apache-2.0, hexgrad/Kokoro-82M)."
        )

    onset_info = onsets.detect_onsets(
        music_pre.get("primary_source") or music_pre.get("path"),
        duration_s=sum(float(s.get("dur", 0)) for s in spec["scenes"]) + 8.0,
    )
    # Pin SFX hits to scene-in points (the cuts). Reference reels cut on whooshes/impacts.
    acc_s = 0.0
    starts: dict[str, float] = {}
    for sc in spec["scenes"]:
        starts[str(sc.get("id"))] = acc_s
        acc_s = round(acc_s + float(sc.get("dur") or 0), 3)
    sfx_hits = []
    for sx in spec.get("sfx") or []:
        sid = str(sx.get("shot") or sx.get("scene_id") or "")
        if sid in starts:
            sx["at"] = round(starts[sid] + 0.04, 3)
            sfx_hits.append(sx["at"])
    merged_onsets = sorted(set(float(x) for x in (onset_info.get("onsets") or []) + sfx_hits))
    onset_info["onsets"] = merged_onsets
    onset_info["n"] = len(merged_onsets)
    onset_info["sfx_hits"] = sfx_hits
    if snap_onsets and merged_onsets:
        spec = onsets.snap_spec_to_onsets(spec, merged_onsets)

    acc_s = 0.0
    starts = {}
    for sc in spec["scenes"]:
        starts[str(sc.get("id"))] = acc_s
        acc_s = round(acc_s + float(sc.get("dur") or 0), 3)
    sfx_hits = []
    for sx in spec.get("sfx") or []:
        sid = str(sx.get("shot") or sx.get("scene_id") or "")
        if sid in starts:
            sx["at"] = round(starts[sid] + 0.04, 3)
            sfx_hits.append(sx["at"])
    onset_info["onsets"] = sorted(set(float(x) for x in (onset_info.get("onsets") or []) + sfx_hits))
    onset_info["n"] = len(onset_info["onsets"])
    onset_info["sfx_hits"] = sfx_hits

    # Render each scene as a silent clip, then concat
    clips_dir = tools.tmp(f"ve_clips_{out_dir.name}")
    shutil.rmtree(clips_dir, ignore_errors=True)
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip_paths: list[Path] = []
    for i, sc in enumerate(spec["scenes"]):
        dur = float(sc.get("dur") or 1.0)
        prim = str(sc.get("primitive") or (sc.get("visual") or {}).get("primitive") or sc.get("motion") or "hold_ui")
        if prim not in primitives.PRIMITIVES:
            prim = "hold_ui"
        clip_p = clips_dir / f"{i:02d}_{sc.get('id') or i}.mp4"
        render_primitive_clip(
            prim, dur, width, height, fps, clip_p,
            seed=7 + i * 13, params=_scene_params(sc, spec),
        )
        clip_paths.append(clip_p)

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("".join(f"file '{p.resolve()}'\n" for p in clip_paths), encoding="utf-8")
    silent = tools.tmp(f"{out_dir.name}_video_silent.mp4")
    r_cat = _run([
        tools.ff(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(fps), "-vsync", "cfr", "-an", str(silent),
    ])
    if r_cat.returncode != 0 or not silent.is_file() or silent.stat().st_size < 800:
        raise RuntimeError(f"concat failed: {(r_cat.stderr or '')[:400]}")
    duration_s = round(sum(float(s.get("dur", 0)) for s in spec["scenes"]), 3)

    music_res = audio.resolve_music(spec, duration_s, out_dir, base_dir=base_dir, allow_fetch=allow_music_fetch)
    sfx_events = spec.get("sfx") or []
    sfx_wav = None
    sfx_res = {"events": 0, "origins": ["none"]}
    silent_mode = bool((spec.get("meta") or {}).get("silent"))
    if sfx_events and not silent_mode:
        sfx_res = sfx_mod.render_sfx_track(sfx_events, duration_s, out_dir / "sfx_track.wav", allow_fetch=allow_music_fetch)
        sfx_wav = sfx_res["wav"]

    final_mp4 = out_dir / "film.mp4"
    tmp_final = tools.tmp(f"{out_dir.name}_film.mp4")
    mus_cfg = spec.get("music") or {}
    mix_stats = audio.mix_audio_onto_video(
        silent, vo_wav, music_res["path"], tmp_final,
        duration_s=duration_s, sfx_wav=sfx_wav, target_lufs=-16.0,
        music_vol=float(mus_cfg.get("volume", 0.20)), duck=bool(mus_cfg.get("duck", True)),
        duck_db=float(mus_cfg.get("duck_db", -9.0)), silent=silent_mode,
    )
    silent.unlink(missing_ok=True)
    render_mod._enforce_size_budget(tmp_final, max_mb=15.0, duration_s=duration_s)
    shutil.copy2(tmp_final, final_mp4)
    tmp_final.unlink(missing_ok=True)

    pkg = render_mod.write_packaging_artifacts(final_mp4, out_dir, duration_s)
    (out_dir / "film.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "onscreen.txt").write_text("\n".join(spec.get("onscreen_copy") or []) + "\n", encoding="utf-8")
    (out_dir / "onsets.json").write_text(json.dumps(onset_info, indent=2) + "\n", encoding="utf-8")

    size_mb = round(final_mp4.stat().st_size / 1_000_000.0, 2) if final_mp4.is_file() else 0.0
    gap_info = qc.measure_vo_utterance_gaps(vo_res["wav"]) if vo_wav else {"median_gap_s": 0.0, "gaps": []}
    cuts = []
    acc = 0.0
    for sc in spec["scenes"][:-1]:
        acc = round(acc + float(sc.get("dur", 0)), 3)
        cuts.append(acc)

    report = qc.review(
        spec=spec,
        video_path=final_mp4,
        out_dir=out_dir,
        frames=pkg["frames"],
        sample_fps=pkg["sample_fps"],
        base_dir=base_dir,
        vo_words=vo_words,
        extra={
            "renderer": "motion-primitives-webgl",
            "voice_first": True,
            "vo_method": vo_res["method"],
            "median_vo_gap_s": gap_info.get("median_gap_s", 0.0),
            "music_origin": music_res["origin"],
            "sfx_events": sfx_res["events"],
            "sfx_origins": sfx_res["origins"],
            "onset_n": onset_info.get("n", 0),
            "onset_method": onset_info.get("method"),
            "onset_times": onset_info.get("onsets") or [],
            "cut_times": cuts,
            "aspect": spec["meta"]["aspect"],
            "width": width,
            "height": height,
            "duration_s": duration_s,
            "size_mb": size_mb,
            "speech_to_music_db": mix_stats.get("speech_to_music_db", 9.0),
        },
    )
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    edit_md = footage.write_edit_md(spec, report, out_dir / "edit.md", extra_deliverables=[
        {"file": "film.mp4", "size_mb": size_mb, "aspect": spec["meta"]["aspect"], "ok": report["ok"]},
    ])
    if strict and not report["ok"]:
        from ..render import QualityError
        raise QualityError(report)
    return {
        "video": final_mp4,
        "poster": pkg["poster"],
        "contact": pkg["contact"],
        "edit_md": edit_md,
        "spec": spec,
        "report": report,
    }


def render_recipe(name: str, out_dir: Path, aspect: str = "16:9", strict: bool = False,
                  allow_music_fetch: bool = False) -> dict:
    recipe = recipes_mod.load_recipe(name)
    spec = recipes_mod.recipe_to_spec(recipe, aspect=aspect)
    return render_motion_film(spec, out_dir, aspect=aspect, strict=strict, allow_music_fetch=allow_music_fetch)


def side_by_side(ref_mp4: Path, ours_mp4: Path, beats: list[float], out_jpg: Path,
                 width: int = 640) -> Path:
    """Internal-only comparison sheet: reference vs Netie at matching beat times."""
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_jpg.parent / f"_{out_jpg.stem}_pair"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    tiles = []
    for i, t in enumerate(beats[:12]):
        a = tmp / f"a{i:02d}.jpg"
        b = tmp / f"b{i:02d}.jpg"
        _run([tools.ff(), "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(ref_mp4),
              "-frames:v", "1", "-vf", f"scale={width}:-2", str(a)])
        _run([tools.ff(), "-y", "-v", "error", "-ss", f"{min(t, 100):.2f}", "-i", str(ours_mp4),
              "-frames:v", "1", "-vf", f"scale={width}:-2", str(b)])
        pair = tmp / f"p{i:02d}.jpg"
        if a.is_file() and b.is_file():
            _run([tools.ff(), "-y", "-v", "error", "-i", str(a), "-i", str(b),
                  "-filter_complex", "hstack=inputs=2", str(pair)])
            if pair.is_file():
                tiles.append(pair)
    if not tiles:
        raise RuntimeError("side-by-side produced no tiles")
    n = len(tiles)
    cols = 2 if n > 2 else 1
    rows = max(1, math.ceil(n / cols))
    # Stack available pairs vertically after optional 2-col wrap
    inputs = []
    cmd = [tools.ff(), "-y", "-v", "error"]
    for p in tiles:
        cmd += ["-i", str(p)]
    if n == 1:
        shutil.copy2(tiles[0], out_jpg)
        shutil.rmtree(tmp, ignore_errors=True)
        return out_jpg
    filt = "".join(f"[{i}:v]" for i in range(n)) + f"vstack=inputs={n}"
    cmd += ["-filter_complex", filt, "-frames:v", "1", str(out_jpg)]
    _run(cmd)
    shutil.rmtree(tmp, ignore_errors=True)
    return out_jpg


def render_recipe_cuts(name: str, out_root: Path, aspects: tuple[str, ...] = ("16:9", "4:5"),
                       strict: bool = False, allow_music_fetch: bool = False) -> list[dict]:
    results = []
    for aspect in aspects:
        slug = aspect.replace(":", "x")
        dest = Path(out_root) / f"{name}-{slug}"
        results.append(render_recipe(name, dest, aspect=aspect, strict=strict,
                                     allow_music_fetch=allow_music_fetch))
    return results
