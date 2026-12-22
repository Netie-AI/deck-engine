"""Music beat detection, act pace curve, and voice-safe beat-snapped cuts (never shrinking below VO + pause)."""
from __future__ import annotations

import copy
import math
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import pacing
from . import tools

PACE_MULTIPLIERS = {
    "slow": 1.20,
    "medium": 1.00,
    "fast": 0.82,
    "held": 1.32,
}


def _decode_lowband_22k(audio_path: Path, duration_s: float) -> np.ndarray | None:
    sr = 22050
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
            lp145 = np.zeros_like(arr)
            lp30 = np.zeros_like(arr)
            a_hi = (2.0 * math.pi * 145.0) / (2.0 * math.pi * 145.0 + sr)
            a_lo = (2.0 * math.pi * 30.0) / (2.0 * math.pi * 30.0 + sr)
            y_hi, y_lo = 0.0, 0.0
            for i in range(arr.size):
                x = float(arr[i])
                y_hi += a_hi * (x - y_hi)
                y_lo += a_lo * (x - y_lo)
                lp145[i] = y_hi
                lp30[i] = y_lo
            return lp145 - lp30
        except Exception:
            if not tools.ffmpeg():
                return None

    proc = subprocess.run([
        tools.ff(), "-v", "error", "-i", str(audio_path), "-t", f"{max(8.0, duration_s):.2f}",
        "-af", "lowpass=f=145,highpass=f=30",
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-",
    ], capture_output=True, check=False)
    if proc.returncode != 0 or len(proc.stdout) < sr * 2:
        return None
    return np.frombuffer(proc.stdout, dtype=np.float32)


def detect_beats(audio_path: Path | None, fallback_bpm: float = 104.0, duration_s: float = 55.0) -> dict:
    """Detect BPM and beat timestamps `[seconds]` out to `duration_s + 25s` so stretched edits never run out of grid."""
    horizon = max(duration_s + 25.0, 60.0)
    if audio_path is None or not Path(audio_path).is_file():
        step = 60.0 / max(60.0, min(180.0, float(fallback_bpm)))
        beats = [round(i * step, 3) for i in range(int(horizon / step) + 2)]
        return {"bpm": round(float(fallback_bpm), 1), "beats": beats, "method": "grid"}

    sr = 22050
    hop = 220
    samples = _decode_lowband_22k(Path(audio_path), duration_s)
    if samples is None or samples.size < sr * 2:
        step = 60.0 / max(60.0, min(180.0, float(fallback_bpm)))
        return {"bpm": round(float(fallback_bpm), 1), "beats": [round(i * step, 3) for i in range(int(horizon / step) + 2)], "method": "grid"}
    n_frames = samples.size // hop
    if n_frames < 80:
        step = 60.0 / float(fallback_bpm)
        return {"bpm": round(float(fallback_bpm), 1), "beats": [round(i * step, 3) for i in range(int(horizon / step) + 2)], "method": "grid"}

    framed = samples[:n_frames * hop].reshape((n_frames, hop))
    energy = np.log1p(100.0 * np.sqrt(np.mean(framed * framed, axis=1)))
    smooth_e = np.convolve(energy, np.ones(4, dtype=np.float32) / 4.0, mode="same")
    onset = np.maximum(0.0, np.diff(smooth_e, prepend=smooth_e[0]))
    if float(onset.max()) > 1e-6:
        onset = onset / float(onset.max())

    fps_env = sr / float(hop)
    min_lag = int(round(fps_env * 60.0 / 160.0))
    max_lag = min(n_frames // 2, int(round(fps_env * 60.0 / 68.0)))
    best_lag = int(round(fps_env * 60.0 / fallback_bpm))
    if max_lag > min_lag + 2:
        centered = onset - float(onset.mean())
        raw_ac = np.correlate(centered, centered, mode="full")[n_frames - 1:]
        norm_counts = np.maximum(1.0, np.arange(n_frames, 0, -1, dtype=np.float32))
        ac = raw_ac / norm_counts
        best_val = -1e9
        for lag in range(min_lag, max_lag + 1):
            score = float(ac[lag]) + (0.5 * float(ac[2 * lag]) if 2 * lag < ac.size else 0.0)
            if score > best_val:
                best_val = score
                best_lag = lag

    bpm = round(60.0 * fps_env / max(1, best_lag), 1)
    beat_period = best_lag / fps_env

    best_phase = 0
    best_score = -1.0
    for ph in range(best_lag):
        sc = float(onset[np.arange(ph, n_frames, best_lag)].sum())
        if sc > best_score:
            best_score = sc
            best_phase = ph

    first_beat = best_phase / fps_env
    beats: list[float] = [0.0]
    t = first_beat if first_beat > 0.18 else first_beat + beat_period
    while t <= horizon + beat_period:
        beats.append(round(t, 3))
        t += beat_period

    return {"bpm": bpm, "beats": beats, "method": "onset-autocorr"}


def nearest_beat(target_t: float, beats: list[float], min_t: float, max_t: float) -> float:
    candidates = [b for b in beats if min_t <= b <= max_t]
    if not candidates:
        return round(target_t, 2)
    return round(min(candidates, key=lambda b: abs(b - target_t)), 2)


def snap_spec_to_beats(raw_spec: dict, beats: list[float], min_shot_s: float = 2.4) -> dict:
    """Snap scene boundaries to musical beats WITHOUT ever collapsing later scenes or overlapping titles."""
    spec = copy.deepcopy(raw_spec)
    scenes = spec.get("scenes") or []
    if len(scenes) < 2 or not beats:
        return spec

    old_starts: list[float] = []
    acc = 0.0
    for sc in scenes:
        old_starts.append(acc)
        acc += float(sc.get("dur", 4.0))
    old_total = acc

    new_cuts = [0.0]
    for sc in scenes[:-1]:
        dur = float(sc.get("dur", 4.0))
        desired = new_cuts[-1] + dur  # relative to actual previous cut so later scenes NEVER get crushed!
        vo_words = len(str(sc.get("vo_line") or "").split())
        vo_floor = max(min_shot_s, vo_words / pacing.VO_WPS_TARGET + 0.65) if vo_words else min_shot_s
        lo = max(new_cuts[-1] + vo_floor, desired - 0.35)
        hi = max(lo + 0.65, desired + 0.45)
        snapped = nearest_beat(desired, beats, lo, hi)
        new_cuts.append(snapped)

    last_sc = scenes[-1]
    last_dur = float(last_sc.get("dur", 3.0))
    last_words = len(str(last_sc.get("vo_line") or "").split())
    last_floor = max(2.2, last_words / pacing.VO_WPS_TARGET + 0.70, last_dur * 0.90)
    end_desired = new_cuts[-1] + max(last_dur, last_floor)
    end_snapped = nearest_beat(end_desired, beats, new_cuts[-1] + last_floor, end_desired + 0.55)
    new_cuts.append(end_snapped)

    new_starts = new_cuts[:-1]
    for i, sc in enumerate(scenes):
        sc["dur"] = round(max(1.8, new_cuts[i + 1] - new_cuts[i]), 2)

    def map_time(t_val: float) -> float:
        for idx in range(len(scenes) - 1, -1, -1):
            if t_val >= old_starts[idx] - 1e-4:
                offset = t_val - old_starts[idx]
                old_d = max(0.2, (old_starts[idx + 1] if idx + 1 < len(scenes) else old_total) - old_starts[idx])
                ratio = min(1.0, max(0.0, offset / old_d))
                return round(new_starts[idx] + ratio * float(scenes[idx]["dur"]), 2)
        return round(t_val, 2)

    prev_t_end = -1.0
    for tl in spec.get("titles") or []:
        t_mapped = map_time(float(tl.get("at", 0.0)))
        s_idx = max(0, min(len(scenes) - 1, next((k for k in range(len(scenes) - 1, -1, -1) if t_mapped >= new_starts[k] - 1e-3), 0)))
        sc_end = new_starts[s_idx] + float(scenes[s_idx]["dur"])
        t_at = max(t_mapped, prev_t_end + pacing.TITLE_MIN_GAP_S if prev_t_end >= 0 else 0.2)
        t_dur = min(float(tl.get("dur", 2.0)), max(pacing.TITLE_MIN_HOLD_S, sc_end - t_at - 0.20))
        tl["at"] = round(t_at, 2)
        tl["dur"] = round(max(pacing.TITLE_MIN_HOLD_S, t_dur), 2)
        prev_t_end = tl["at"] + tl["dur"]

    for sx in spec.get("sfx") or []:
        sx["at"] = map_time(float(sx.get("at", 0.0)))

    cues = (spec.get("music") or {}).get("cues") or []
    if cues:
        for ci, c in enumerate(cues):
            c["start_s"] = 0.0 if ci == 0 else cues[ci - 1]["end_s"]
            c["end_s"] = round(new_cuts[-1], 2) if ci == len(cues) - 1 else map_time(float(c.get("end_s", old_total / 2)))

    spec.setdefault("meta", {})["target_s"] = round(new_cuts[-1], 2)
    return spec
