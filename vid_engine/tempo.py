"""Music beat detection, act pace curve (`setup` slow -> `twist` fast -> `payoff` held), and beat-snapped cuts."""
from __future__ import annotations

import copy
import math
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

PACE_MULTIPLIERS = {
    "slow": 1.20,
    "medium": 1.00,
    "fast": 0.78,
    "held": 1.28,
}


def _decode_lowband_22k(audio_path: Path, duration_s: float) -> np.ndarray | None:
    """Decode `audio_path` to 22.05kHz mono low-band (~30..145 Hz) float32; pure stdlib `wave` on `.wav`."""
    sr = 22050
    if audio_path.suffix.lower() == ".wav" or not shutil.which("ffmpeg"):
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
            # 1-pole lowpass at ~145 Hz (`alpha = 2*pi*145 / (2*pi*145 + sr)`) minus DC/30Hz baseline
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
            if not shutil.which("ffmpeg"):
                return None

    proc = subprocess.run([
        "ffmpeg", "-v", "error", "-i", str(audio_path), "-t", f"{max(8.0, duration_s):.2f}",
        "-af", "lowpass=f=145,highpass=f=30",
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-",
    ], capture_output=True, check=False)
    if proc.returncode != 0 or len(proc.stdout) < sr * 2:
        return None
    return np.frombuffer(proc.stdout, dtype=np.float32)


def detect_beats(audio_path: Path | None, fallback_bpm: float = 104.0, duration_s: float = 45.0) -> dict:
    """Detect BPM and beat timestamps `[seconds]` from an audio file via spectral-flux onset autocorrelation."""
    if audio_path is None or not Path(audio_path).is_file():
        step = 60.0 / max(60.0, min(180.0, float(fallback_bpm)))
        beats = [round(i * step, 3) for i in range(int(duration_s / step) + 2)]
        return {"bpm": round(float(fallback_bpm), 1), "beats": beats, "method": "grid"}

    sr = 22050
    hop = 220  # ~10 ms per frame
    samples = _decode_lowband_22k(Path(audio_path), duration_s)
    if samples is None or samples.size < sr * 2:
        step = 60.0 / max(60.0, min(180.0, float(fallback_bpm)))
        return {"bpm": round(float(fallback_bpm), 1), "beats": [round(i * step, 3) for i in range(int(duration_s / step) + 2)], "method": "grid"}
    n_frames = samples.size // hop
    if n_frames < 80:
        step = 60.0 / float(fallback_bpm)
        return {"bpm": round(float(fallback_bpm), 1), "beats": [round(i * step, 3) for i in range(int(duration_s / step) + 2)], "method": "grid"}

    framed = samples[:n_frames * hop].reshape((n_frames, hop))
    energy = np.log1p(100.0 * np.sqrt(np.mean(framed * framed, axis=1)))
    smooth_e = np.convolve(energy, np.ones(4, dtype=np.float32) / 4.0, mode="same")
    onset = np.maximum(0.0, np.diff(smooth_e, prepend=smooth_e[0]))
    if float(onset.max()) > 1e-6:
        onset = onset / float(onset.max())

    fps_env = sr / float(hop)  # 100.227 Hz
    # Autocorrelation over 68..160 BPM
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
            # Ellis harmonic comb: reinforce fundamental beat lag with 2x bar/half-note harmonic
            score = float(ac[lag]) + (0.5 * float(ac[2 * lag]) if 2 * lag < ac.size else 0.0)
            if score > best_val:
                best_val = score
                best_lag = lag

    bpm = round(60.0 * fps_env / max(1, best_lag), 1)
    beat_period = best_lag / fps_env

    # Phase search: find the phase offset in [0, best_lag) with maximum onset sum
    best_phase = 0
    best_score = -1.0
    for ph in range(best_lag):
        idxs = np.arange(ph, n_frames, best_lag)
        sc = float(onset[idxs].sum())
        if sc > best_score:
            best_score = sc
            best_phase = ph

    first_beat = best_phase / fps_env
    total_target = max(duration_s, samples.size / float(sr))
    beats: list[float] = [0.0]
    t = first_beat if first_beat > 0.18 else first_beat + beat_period
    while t <= total_target + beat_period:
        beats.append(round(t, 3))
        t += beat_period

    return {"bpm": bpm, "beats": beats, "method": "onset-autocorr"}


def nearest_beat(target_t: float, beats: list[float], min_t: float, max_t: float) -> float:
    """Snap `target_t` to the closest detected musical beat inside `[min_t, max_t]`."""
    candidates = [b for b in beats if min_t <= b <= max_t]
    if not candidates:
        return round(target_t, 2)
    return round(min(candidates, key=lambda b: abs(b - target_t)), 2)


def snap_spec_to_beats(raw_spec: dict, beats: list[float], min_shot_s: float = 2.4) -> dict:
    """Snap scene boundaries to musical beats while keeping VO-safe minimums and shifting titles/SFX/cues."""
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

    # Snap each internal cut point to the nearest beat within +/- 0.45s while respecting VO word counts
    new_cuts = [0.0]
    desired = 0.0
    for i, sc in enumerate(scenes[:-1]):
        dur = float(sc.get("dur", 4.0))
        desired += dur
        vo_words = len(str(sc.get("vo_line") or "").split())
        vo_floor = max(min_shot_s, vo_words / 3.1 + 0.40) if vo_words else min_shot_s
        lo = max(new_cuts[-1] + vo_floor, desired - 0.45)
        hi = max(lo + 0.80, desired + 0.45)
        snapped = nearest_beat(desired, beats, lo, hi)
        new_cuts.append(snapped)

    last_sc = scenes[-1]
    last_words = len(str(last_sc.get("vo_line") or "").split())
    last_floor = max(3.2, last_words / 2.8 + 0.70) if last_words else 3.2
    end_desired = max(new_cuts[-1] + last_floor, old_total)
    end_snapped = nearest_beat(end_desired, beats, new_cuts[-1] + last_floor, end_desired + 0.65)
    new_cuts.append(end_snapped)

    new_starts = new_cuts[:-1]
    for i, sc in enumerate(scenes):
        sc["dur"] = round(max(1.2, new_cuts[i + 1] - new_cuts[i]), 2)

    def map_time(t_val: float) -> float:
        for idx in range(len(scenes) - 1, -1, -1):
            if t_val >= old_starts[idx] - 1e-4:
                offset = t_val - old_starts[idx]
                old_d = max(0.2, (old_starts[idx + 1] if idx + 1 < len(scenes) else old_total) - old_starts[idx])
                ratio = min(1.0, max(0.0, offset / old_d))
                return round(new_starts[idx] + ratio * float(scenes[idx]["dur"]), 2)
        return round(t_val, 2)

    for tl in spec.get("titles") or []:
        tl["at"] = map_time(float(tl.get("at", 0.0)))
    for sx in spec.get("sfx") or []:
        sx["at"] = map_time(float(sx.get("at", 0.0)))

    cues = (spec.get("music") or {}).get("cues") or []
    if cues:
        for ci, c in enumerate(cues):
            c["start_s"] = 0.0 if ci == 0 else cues[ci - 1]["end_s"]
            c["end_s"] = round(new_cuts[-1], 2) if ci == len(cues) - 1 else map_time(float(c.get("end_s", old_total / 2)))

    spec.setdefault("meta", {})["target_s"] = round(new_cuts[-1], 2)
    return spec
