"""Licence-clean SFX library (Mixkit SFX Free License + CC0 acoustic foley fallback) and timeline renderer.

Supports both editorial accents and natural-sound (`ambient`) breathing cues:
- `whoosh`:     twist / location shift transition (Mixkit #1490)
- `ui_tap`:     chat bubble / UI button tap (Mixkit #2582)
- `phone_buzz`: incoming order / parent message alert on phone (Mixkit #2356)
- `room_tone`:  warm indoor workshop / study room ambience (Mixkit #447)
- `crowd`:      gentle morning street / courtyard ambience (Mixkit #444)
- `footsteps`:  calm footsteps across timber workshop floorboards (Mixkit #536)
- `door`:       wooden shop / studio door latch & soft chime (Mixkit #2857)
- `page_turn`:  turning heavy notebook / ledger pages under desk lamp (Mixkit #1104)
- `laughter`:   warm quiet shared chuckle / breath (Mixkit #423)
- `impact`:     soft low hit (Mixkit #1143)
- `stinger`:    musical transition chime between cues (Mixkit #3108)
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import urllib.request
import wave
from pathlib import Path

import numpy as np
from . import tools

SFX_LIBRARY: dict[str, dict] = {
    "whoosh": {
        "id": "whoosh",
        "label": "Soft Transition Whoosh",
        "mixkit_id": 1490,
        "title": "Fast whoosh transition",
        "url": "https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.52,
        "default_vol": 0.22,
    },
    "ui_tap": {
        "id": "ui_tap",
        "label": "UI Tap",
        "mixkit_id": 2582,
        "title": "Quick switch click",
        "url": "https://assets.mixkit.co/active_storage/sfx/2582/2582-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.22,
        "default_vol": 0.20,
    },
    "phone_buzz": {
        "id": "phone_buzz",
        "label": "Phone Notification Buzz",
        "mixkit_id": 2356,
        "title": "Dry pop up notification alert",
        "url": "https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.60,
        "default_vol": 0.24,
    },
    "room_tone": {
        "id": "room_tone",
        "label": "Warm Room Tone",
        "mixkit_id": 447,
        "title": "Warm indoor room ambience",
        "url": "https://assets.mixkit.co/active_storage/sfx/447/447-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 4.50,
        "default_vol": 0.13,
    },
    "crowd": {
        "id": "crowd",
        "label": "Courtyard & Morning Street",
        "mixkit_id": 444,
        "title": "Quiet street and courtyard ambience",
        "url": "https://assets.mixkit.co/active_storage/sfx/444/444-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 4.50,
        "default_vol": 0.14,
    },
    "footsteps": {
        "id": "footsteps",
        "label": "Timber Floor Footsteps",
        "mixkit_id": 536,
        "title": "Slow footsteps on wooden floor",
        "url": "https://assets.mixkit.co/active_storage/sfx/536/536-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 2.40,
        "default_vol": 0.20,
    },
    "door": {
        "id": "door",
        "label": "Studio Door Latch & Chime",
        "mixkit_id": 2857,
        "title": "Shop door bell and wooden latch",
        "url": "https://assets.mixkit.co/active_storage/sfx/2857/2857-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 1.60,
        "default_vol": 0.20,
    },
    "page_turn": {
        "id": "page_turn",
        "label": "Notebook Page Turn",
        "mixkit_id": 1104,
        "title": "Crisp paper page turn",
        "url": "https://assets.mixkit.co/active_storage/sfx/1104/1104-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 1.40,
        "default_vol": 0.22,
    },
    "laughter": {
        "id": "laughter",
        "label": "Warm Quiet Chuckle",
        "mixkit_id": 423,
        "title": "Soft friendly chuckle",
        "url": "https://assets.mixkit.co/active_storage/sfx/423/423-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 1.50,
        "default_vol": 0.18,
    },
    "impact": {
        "id": "impact",
        "label": "Soft Reveal Hit",
        "mixkit_id": 1143,
        "title": "Cinematic soft impact",
        "url": "https://assets.mixkit.co/active_storage/sfx/1143/1143-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.85,
        "default_vol": 0.22,
    },
    "stinger": {
        "id": "stinger",
        "label": "Cue Change Stinger",
        "mixkit_id": 3108,
        "title": "Crystal chime stinger",
        "url": "https://assets.mixkit.co/active_storage/sfx/3108/3108-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 1.10,
        "default_vol": 0.20,
    },
    "riser": {
        "id": "riser",
        "label": "Whoosh Riser",
        "mixkit_id": 1491,
        "title": "Cinematic riser sweep",
        "url": "https://assets.mixkit.co/active_storage/sfx/1491/1491-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.90,
        "default_vol": 0.22,
    },
    "spark": {
        "id": "spark",
        "label": "Spark Burst",
        "mixkit_id": 2571,
        "title": "Short spark click",
        "url": "https://assets.mixkit.co/active_storage/sfx/2571/2571-preview.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#sfxFree",
        "default_dur": 0.35,
        "default_vol": 0.24,
    },
}


def sfx_cache_dir() -> Path:
    base = Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))
    d = base / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _synth_foley_samples(cue: str, dur_s: float, sr: int = 48000) -> np.ndarray:
    """Deterministic CC0 multi-band acoustic foley fallback for air-gapped CI runs."""
    n = max(1, int(round(dur_s * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    rng = np.random.default_rng(abs(hash(cue)) % 10000)
    noise = rng.standard_normal(n).astype(np.float32)
    smooth = np.zeros(n, dtype=np.float32)
    alpha = 0.08 if cue in ("room_tone", "crowd") else 0.24
    acc = 0.0
    for i in range(n):
        acc += alpha * (noise[i] - acc)
        smooth[i] = acc

    if cue == "whoosh":
        env = np.sin(np.pi * np.clip(t / max(0.15, dur_s), 0, 1)) ** 2
        sweep = np.sin(2.0 * math.pi * (140.0 + 380.0 * (t / max(0.1, dur_s))) * t)
        sig = (0.65 * smooth + 0.35 * sweep) * env * 0.50
    elif cue == "ui_tap":
        env = np.exp(-38.0 * t)
        sig = (np.sin(2.0 * math.pi * 1150.0 * t) + 0.5 * np.sin(2.0 * math.pi * 2300.0 * t)) * env * 0.45
    elif cue == "phone_buzz":
        pulse = ((t < 0.16) | ((t > 0.24) & (t < 0.42))).astype(np.float32)
        sig = np.sin(2.0 * math.pi * 165.0 * t) * pulse * 0.42 + np.sin(2.0 * math.pi * 880.0 * t) * np.exp(-9.0 * t) * 0.22
    elif cue == "footsteps":
        # Three gentle wooden floor steps at t=0.25s, 0.90s, 1.55s
        sig = np.zeros(n, dtype=np.float32)
        for st in (0.25, 0.90, 1.55, 2.20):
            if st < dur_s - 0.1:
                dt = np.maximum(0.0, t - st)
                mask = (t >= st).astype(np.float32)
                thud = (np.sin(2.0 * math.pi * 92.0 * dt) * np.exp(-26.0 * dt) + 0.35 * smooth * np.exp(-42.0 * dt)) * mask
                sig += thud * 0.48
    elif cue == "door":
        click_env = np.exp(-35.0 * t)
        chime_t = np.maximum(0.0, t - 0.12)
        chime_m = (t >= 0.12).astype(np.float32)
        chime = (np.sin(2.0 * math.pi * 659.25 * chime_t) + 0.5 * np.sin(2.0 * math.pi * 987.77 * chime_t)) * np.exp(-2.8 * chime_t) * chime_m
        sig = smooth * click_env * 0.45 + chime * 0.30
    elif cue == "page_turn":
        # Soft paper rustle arc peaking around 0.45s
        rustle_t = np.clip((t - 0.18) / 0.55, 0.0, 1.0)
        env = (np.maximum(0.0, np.sin(math.pi * rustle_t)) ** 1.8) * ((t >= 0.18) & (t <= 0.73)).astype(np.float32)
        crisp = np.diff(noise, prepend=noise[0]) * 0.32
        sig = (0.55 * crisp + 0.45 * smooth) * env * 0.52
    elif cue == "laughter":
        # Two gentle breathy formant puffs
        sig = np.zeros(n, dtype=np.float32)
        for st, f0 in ((0.18, 210.0), (0.42, 195.0)):
            if st < dur_s - 0.1:
                dt = np.maximum(0.0, t - st)
                m = ((t >= st) & (t <= st + 0.18)).astype(np.float32)
                env = (np.maximum(0.0, np.sin(math.pi * np.clip(dt / 0.18, 0.0, 1.0))) ** 1.5) * m
                sig += (0.45 * np.sin(2.0 * math.pi * f0 * dt) + 0.55 * smooth) * env * 0.32
    elif cue == "impact":
        env = np.exp(-5.5 * t)
        sub = np.sin(2.0 * math.pi * (95.0 * np.exp(-3.0 * t) + 38.0) * t)
        sig = (0.75 * sub + 0.25 * smooth) * env * 0.58
    elif cue == "stinger":
        env = np.exp(-3.2 * t)
        sig = (np.sin(2.0 * math.pi * 523.25 * t) + 0.6 * np.sin(2.0 * math.pi * 783.99 * t)) * env * 0.38
    elif cue == "riser":
        env = np.clip(t / max(0.12, dur_s * 0.85), 0.0, 1.0) ** 1.6
        sweep = np.sin(2.0 * math.pi * (90.0 + 920.0 * (t / max(0.1, dur_s))) * t)
        sig = (0.55 * sweep + 0.45 * smooth) * env * 0.48
    elif cue == "spark":
        env = np.exp(-28.0 * t)
        sig = (np.sin(2.0 * math.pi * 1840.0 * t) + 0.4 * np.diff(noise, prepend=noise[0])) * env * 0.55
    else:  # room_tone / crowd
        fade = np.minimum(1.0, np.minimum(t / 0.15, np.maximum(0.0, (dur_s - t) / 0.15)))
        hum = 0.10 * np.sin(2.0 * math.pi * 110.0 * t)
        sig = (smooth * 0.32 + hum) * fade * 0.28
    return np.clip(sig, -0.95, 0.95).astype(np.float32)


def _decode_to_mono_48k(audio_file: Path, max_dur: float, sr: int = 48000) -> np.ndarray | None:
    if not tools.ffmpeg():
        return None
    proc = subprocess.run([
        tools.ff(), "-v", "error", "-i", str(audio_file), "-t", f"{max_dur:.3f}",
        "-af", "silenceremove=start_periods=1:start_threshold=-42dB",
        "-ac", "1", "-ar", str(sr), "-f", "f32le", "-",
    ], capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        return None
    arr = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if arr.size == 0:
        return None
    peak = float(np.max(np.abs(arr)))
    if peak > 1e-4:
        arr = arr / peak * 0.72
    return arr


def load_cue_samples(cue: str, dur_s: float, allow_fetch: bool = True, sr: int = 48000) -> tuple[np.ndarray, str]:
    """Load `(samples_48k, origin)` for `cue` from Mixkit SFX cache or CC0 foley fallback."""
    info = SFX_LIBRARY.get(cue, SFX_LIBRARY["ui_tap"])
    offline = not allow_fetch or (os.environ.get("VID_ENGINE_SFX") or "").lower() == "synth"
    mp3_path = sfx_cache_dir() / f"mixkit-sfx-{info['mixkit_id']}.mp3"

    if not offline and not mp3_path.is_file():
        try:
            req = urllib.request.Request(info["url"], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                blob = resp.read(5_000_000)
            if len(blob) > 1000:
                mp3_path.write_bytes(blob)
        except Exception:
            pass

    if not offline and mp3_path.is_file():
        decoded = _decode_to_mono_48k(mp3_path, max_dur=max(0.15, dur_s), sr=sr)
        if decoded is not None and decoded.size > 100:
            fade_n = min(decoded.size // 3, int(0.025 * sr))
            if fade_n > 2:
                decoded[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
            return decoded, "mixkit-sfx"

    return _synth_foley_samples(cue, dur_s, sr=sr), "foley-cc0"


def render_sfx_track(sfx_events: list[dict], total_dur_s: float, out_wav: Path,
                     allow_fetch: bool = True, sr: int = 48000) -> dict:
    """Mix all `sfx_events` onto a sample-accurate 48kHz stereo WAV for the master mix."""
    n_total = max(1, int(round(total_dur_s * sr)))
    mix = np.zeros(n_total, dtype=np.float32)
    origins: set[str] = set()

    for ev in sfx_events or []:
        if not isinstance(ev, dict) or not ev.get("cue"):
            continue
        cue = str(ev["cue"])
        at_s = max(0.0, float(ev.get("at", 0.0)))
        info = SFX_LIBRARY.get(cue, SFX_LIBRARY["ui_tap"])
        dur_s = max(0.12, float(ev.get("dur") or info["default_dur"]))
        vol = max(0.0, min(1.0, float(ev.get("volume") if ev.get("volume") is not None else info["default_vol"])))

        samples, origin = load_cue_samples(cue, dur_s, allow_fetch=allow_fetch, sr=sr)
        origins.add(origin)
        i0 = min(n_total - 1, int(round(at_s * sr)))
        avail = n_total - i0
        if avail <= 0:
            continue
        need = min(avail, int(round(dur_s * sr)))
        if cue in ("room_tone", "crowd") and samples.size < need and samples.size > 0:
            reps = (need // samples.size) + 1
            seg = np.tile(samples, reps)[:need].copy()
            ramp = min(need // 4, int(0.06 * sr))
            if ramp > 2:
                seg[:ramp] *= np.linspace(0.0, 1.0, ramp, dtype=np.float32)
                seg[-ramp:] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
        else:
            seg = samples[:need]
        mix[i0:i0 + seg.size] += seg * vol

    stereo = np.stack([np.clip(mix, -0.92, 0.92), np.clip(mix, -0.92, 0.92)], axis=1)
    pcm = (stereo * 32767.0).astype("<i2")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    return {
        "wav": out_wav,
        "events": len(sfx_events or []),
        "origins": sorted(origins) or ["none"],
    }
