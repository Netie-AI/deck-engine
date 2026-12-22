"""Onset detection and cut snapping.

Reference reels cut on sound hits (whooshes, impacts, musical onsets), not on a beat grid:
71% / 75% / 95% of cuts landed within 80 ms of an onset. The planner therefore snaps
transitions to the nearest onset inside that window, never shrinking a voice-first shot
below its speech floor.
"""
from __future__ import annotations

import copy
import math
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
from .. import tools

ONSET_WINDOW_S = 0.080


def _decode_mono(audio_path: Path, duration_s: float, sr: int = 22050) -> np.ndarray | None:
    if audio_path.suffix.lower() == ".wav" or not tools.ffmpeg():
        try:
            with wave.open(str(audio_path), "rb") as wf:
                in_sr = wf.getframerate()
                n_ch = wf.getnchannels()
                max_frames = min(wf.getnframes(), int((duration_s + 1.0) * in_sr))
                raw = wf.readframes(max_frames)
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if n_ch > 1:
                arr = arr[: (arr.size // n_ch) * n_ch].reshape((-1, n_ch)).mean(axis=1)
            if in_sr != sr and arr.size > 10:
                idx = np.linspace(0, arr.size - 1, int(round(arr.size * sr / float(in_sr)))).astype(np.int32)
                arr = arr[idx]
            return arr
        except Exception:
            if not tools.ffmpeg():
                return None
    proc = subprocess.run([
        tools.ff(), "-v", "error", "-i", str(audio_path), "-t", f"{max(4.0, duration_s):.2f}",
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-",
    ], capture_output=True, check=False)
    if proc.returncode != 0 or len(proc.stdout) < sr:
        return None
    return np.frombuffer(proc.stdout, dtype=np.float32)


def detect_onsets(audio_path: Path | None, duration_s: float = 48.0, hop: int = 220,
                  sr: int = 22050) -> dict:
    """Return `{onsets: [seconds], method}` via spectral-flux peaks (plus SFX-like high-band bursts)."""
    horizon = max(duration_s + 4.0, 8.0)
    if audio_path is None or not Path(audio_path).is_file():
        return {"onsets": [], "method": "none", "n": 0}

    samples = _decode_mono(Path(audio_path), horizon, sr=sr)
    if samples is None or samples.size < sr:
        return {"onsets": [], "method": "none", "n": 0}

    n_frames = samples.size // hop
    if n_frames < 24:
        return {"onsets": [], "method": "none", "n": 0}
    framed = samples[:n_frames * hop].reshape((n_frames, hop))
    # Two-band flux: low (whoosh/impact body) + high (hits, hats)
    win = np.hanning(hop).astype(np.float32)
    spec = np.abs(np.fft.rfft(framed * win[None, :], axis=1))
    flux = np.maximum(0.0, np.diff(spec, axis=0, prepend=spec[:1])).mean(axis=1)
    high = spec[:, spec.shape[1] // 3:].mean(axis=1)
    high_flux = np.maximum(0.0, np.diff(high, prepend=high[:1]))
    env = flux * 0.65 + high_flux * 0.35
    if float(env.max()) < 1e-8:
        return {"onsets": [], "method": "spectral-flux", "n": 0}
    env = env / float(env.max())
    smooth = np.convolve(env, np.ones(3, dtype=np.float32) / 3.0, mode="same")
    thresh = max(0.12, float(np.median(smooth) * 2.4))
    min_gap = int(round(0.090 * sr / hop))  # 90 ms
    peaks: list[int] = []
    for i in range(2, n_frames - 2):
        if smooth[i] >= thresh and smooth[i] >= smooth[i - 1] and smooth[i] >= smooth[i + 1]:
            if not peaks or (i - peaks[-1]) >= min_gap:
                peaks.append(i)
            elif smooth[i] > smooth[peaks[-1]]:
                peaks[-1] = i
    fps = sr / float(hop)
    onsets = [round(i / fps, 4) for i in peaks if 0.04 < (i / fps) < horizon]
    return {"onsets": onsets, "method": "spectral-flux", "n": len(onsets), "threshold": round(thresh, 3)}


def nearest_onset(target_t: float, onsets: list[float], min_t: float, max_t: float,
                  window_s: float = ONSET_WINDOW_S) -> float:
    """Snap `target_t` to the nearest onset inside `[min_t, max_t]` if it sits within `window_s`."""
    candidates = [o for o in onsets if min_t <= o <= max_t]
    if not candidates:
        return round(target_t, 3)
    best = min(candidates, key=lambda o: abs(o - target_t))
    if abs(best - target_t) <= window_s:
        return round(best, 3)
    return round(target_t, 3)


def snap_spec_to_onsets(raw_spec: dict, onsets: list[float], window_s: float = ONSET_WINDOW_S,
                        min_shot_s: float = 0.22) -> dict:
    """Nudge scene boundaries onto nearby onsets without collapsing voice-first floors."""
    spec = copy.deepcopy(raw_spec)
    scenes = spec.get("scenes") or []
    if len(scenes) < 2 or not onsets:
        spec.setdefault("meta", {})["onset_sync"] = {"applied": False, "n_onsets": len(onsets or [])}
        return spec

    from .. import pacing

    old_starts: list[float] = []
    acc = 0.0
    for sc in scenes:
        old_starts.append(acc)
        acc += float(sc.get("dur", 4.0))
    old_total = acc

    new_cuts = [0.0]
    for sc in scenes[:-1]:
        dur = float(sc.get("dur", 4.0))
        desired = new_cuts[-1] + dur
        vo_words = len(str(sc.get("vo_line") or "").split())
        vo_floor = (vo_words / pacing.VO_WPS_TARGET + 0.45) if vo_words else min_shot_s
        vo_floor = max(min_shot_s, vo_floor)
        lo = new_cuts[-1] + vo_floor
        hi = max(lo + 0.04, desired + window_s)
        snapped = nearest_onset(desired, onsets, lo, hi, window_s=window_s)
        if snapped < lo:
            snapped = desired
        new_cuts.append(snapped)

    last = scenes[-1]
    last_dur = float(last.get("dur", 3.0))
    last_words = len(str(last.get("vo_line") or "").split())
    last_floor = max(min_shot_s, last_words / pacing.VO_WPS_TARGET + 0.50 if last_words else last_dur)
    end_desired = new_cuts[-1] + max(last_dur, last_floor)
    new_cuts.append(round(end_desired, 3))

    n_snapped = 0
    for i, sc in enumerate(scenes):
        new_d = round(max(min_shot_s, new_cuts[i + 1] - new_cuts[i]), 3)
        if i < len(scenes) - 1 and abs((old_starts[i] + float(sc.get("dur", 0))) - new_cuts[i + 1]) > 0.005:
            n_snapped += 1
        sc["dur"] = new_d

    def map_time2(t_val: float) -> float:
        for idx in range(len(scenes) - 1, -1, -1):
            if t_val >= old_starts[idx] - 1e-4:
                offset = t_val - old_starts[idx]
                old_d = max(0.2, (old_starts[idx + 1] if idx + 1 < len(scenes) else old_total) - old_starts[idx])
                ratio = min(1.0, max(0.0, offset / old_d))
                return round(new_cuts[idx] + ratio * float(scenes[idx]["dur"]), 3)
        return round(t_val, 3)

    for tl in spec.get("titles") or []:
        tl["at"] = map_time2(float(tl.get("at", 0.0)))
    for sx in spec.get("sfx") or []:
        sx["at"] = map_time2(float(sx.get("at", 0.0)))

    spec.setdefault("meta", {})["target_s"] = round(new_cuts[-1], 3)
    spec["meta"]["onset_sync"] = {
        "applied": True, "n_onsets": len(onsets), "n_cuts_nudged": n_snapped, "window_s": window_s,
    }
    return spec


def cut_onset_offsets(cut_times: list[float], onsets: list[float]) -> list[float]:
    """Absolute seconds from each cut to the nearest onset (inf if no onsets)."""
    if not onsets:
        return [999.0] * len(cut_times)
    out = []
    for c in cut_times:
        out.append(abs(min(onsets, key=lambda o: abs(o - c)) - c))
    return out
