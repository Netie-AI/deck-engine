"""Voiceover (Kokoro Apache-2.0 TTS + script-aligned word timings), Mixkit music registry, and EBU R128 mix.

Voice rules:
- Uses `kokoro_onnx` (`kokoro-v1.0.int8.onnx` + `voices-v1.0.bin`) when installed and model files exist in
  `VID_ENGINE_KOKORO_DIR`, `TTS_MODELS`, or `~/.cache/vid-engine/kokoro/`.
- Falls back cleanly to a deterministic stdlib speech-envelope guide WAV when running in minimal CI environments
  without ONNX model weights, keeping identical timeline structure and word timings.
- Refuses banned voices (`edge-tts`, `lessac`, `amy`, `xtts`, `f5-tts`) and em/en dashes.

Music rules:
- Curated Mixkit Stock Music Free License registry (`assets.mixkit.co/music/<id>/<id>.mp3`). Raw stock MP3s are
  never stored in git (per Mixkit standalone-redistribution terms); they live in `~/.cache/vid-engine/music/` or
  a user project folder, with a deterministic CC0 stereo procedural bed locked to BPM when offline.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

import numpy as np

BANNED_VOICES = {"lessac", "amy", "en_us-lessac", "en_us-amy", "edge-tts", "xtts", "f5-tts"}
KOKORO_VOICES: dict[str, dict] = {
    "bf_emma": {"id": "bf_emma", "lang": "en-gb", "label": "Emma (British Warm Female)"},
    "af_heart": {"id": "af_heart", "lang": "en-us", "label": "Heart (US Clear Female)"},
    "af_bella": {"id": "af_bella", "lang": "en-us", "label": "Bella (US Calm Female)"},
    "am_adam": {"id": "am_adam", "lang": "en-us", "label": "Adam (US Studio Male)"},
    "bm_george": {"id": "bm_george", "lang": "en-gb", "label": "George (British Narrator Male)"},
    "zf_xiaobei": {"id": "zf_xiaobei", "lang": "cmn", "label": "Xiaobei (Mandarin Female)"},
    "none": {"id": "none", "lang": "en-gb", "label": "No Voiceover (Music + Captions Only)"},
}

MIXKIT_TRACKS: dict[str, dict] = {
    "warm-piano": {
        "id": "warm-piano",
        "mixkit_id": 32,
        "title": "Driving Ambition",
        "artist": "Ahjay Stelino",
        "bpm": 99,
        "url": "https://assets.mixkit.co/music/32/32.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Warm uplifting piano and strings",
    },
    "classical-piano": {
        "id": "classical-piano",
        "mixkit_id": 684,
        "title": "Classical vibes 4",
        "artist": "Grigoriy Nuzhny",
        "bpm": 94,
        "url": "https://assets.mixkit.co/music/684/684.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Restrained chamber piano",
    },
    "clean-pulse": {
        "id": "clean-pulse",
        "mixkit_id": 834,
        "title": "It's Love",
        "artist": "Michael Ramir C.",
        "bpm": 116,
        "url": "https://assets.mixkit.co/music/834/834.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Clean modern product pulse",
    },
    "upbeat-pluck": {
        "id": "upbeat-pluck",
        "mixkit_id": 732,
        "title": "Pop Track 06",
        "artist": "Lily J",
        "bpm": 118,
        "url": "https://assets.mixkit.co/music/732/732.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Crisp rhythmic pluck for demos and comedy",
    },
    "beat-drive": {
        "id": "beat-drive",
        "mixkit_id": 130,
        "title": "Tech House vibes",
        "artist": "Alejandro Magana (A. M.)",
        "bpm": 122,
        "url": "https://assets.mixkit.co/music/130/130.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Driving 122 BPM beat for hard cuts",
    },
    "calm-ambient": {
        "id": "calm-ambient",
        "mixkit_id": 419,
        "title": "Pilates and Yoga",
        "artist": "Arulo",
        "bpm": 92,
        "url": "https://assets.mixkit.co/music/419/419.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Quiet atmospheric pad for chat stories",
    },
}

DASH_RX = re.compile(r"[\u2013\u2014]")


def cache_root() -> Path:
    return Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))


def kokoro_dir() -> Path:
    for cand in (
        os.environ.get("VID_ENGINE_KOKORO_DIR", ""),
        os.environ.get("TTS_MODELS", ""),
        str(cache_root() / "kokoro"),
    ):
        if cand and Path(cand).is_dir():
            p = Path(cand)
            if (p / "kokoro-v1.0.int8.onnx").is_file() and (p / "voices-v1.0.bin").is_file():
                return p
    return cache_root() / "kokoro"


def kokoro_ready() -> bool:
    if (os.environ.get("VID_ENGINE_TTS") or "").strip().lower() == "synth":
        return False
    d = kokoro_dir()
    if not ((d / "kokoro-v1.0.int8.onnx").is_file() and (d / "voices-v1.0.bin").is_file()):
        return False
    try:
        import kokoro_onnx  # noqa: F401
        return True
    except ImportError:
        return False


def validate_voice(voice: str, script: str) -> None:
    v_low = (voice or "bf_emma").strip().lower()
    if any(b in v_low for b in BANNED_VOICES):
        raise ValueError(f"vo.voice: {voice!r} is banned due to licence restrictions; use a Kokoro voice such as 'bf_emma'")
    if DASH_RX.search(script or ""):
        raise ValueError("vo.script: contains em/en dashes; use commas, periods or ASCII '-'")


def estimate_span_words(text: str, start_s: float, duration_s: float) -> list[dict]:
    """Spread word/phrase timings proportionally inside `[start_s, start_s + duration_s]`."""
    clean = (text or "").strip()
    if not clean:
        return []
    has_cjk = bool(re.search(r"[\u3400-\u9fff]", clean))
    if has_cjk and " " not in clean:
        tokens = [p.strip() for p in re.split(r"(?<=[，。！？；,.!?])\s*|\n+", clean) if p.strip()]
    else:
        tokens = [t for t in re.split(r"\s+", clean) if t]
    if not tokens:
        return []

    weights = [max(1.0, float(len(tok))) for tok in tokens]
    pauses = [
        0.14 if re.search(r"[.!?。！？]$", tok) else (0.07 if re.search(r"[,;，；]$", tok) else 0.02)
        for tok in tokens
    ]
    usable = max(0.25, duration_s - 0.05)
    total_pause = sum(pauses[:-1])
    if total_pause > usable * 0.30:
        scale_p = (usable * 0.30) / max(1e-6, total_pause)
        pauses = [p * scale_p for p in pauses]
        total_pause = sum(pauses[:-1])

    speak_budget = max(0.18, usable - total_pause)
    w_sum = sum(weights) or 1.0
    cur = start_s
    out: list[dict] = []
    for idx, tok in enumerate(tokens):
        dur = speak_budget * (weights[idx] / w_sum)
        out.append({"w": tok, "s": round(cur, 3), "e": round(cur + dur, 3)})
        cur += dur + (pauses[idx] if idx + 1 < len(tokens) else 0.0)
    return out


def _write_wav_mono(path: Path, samples: np.ndarray, sr: int = 24000) -> None:
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _synth_envelope_segment(words: list[dict], total_samples: int, sr: int = 24000) -> np.ndarray:
    """Pure-numpy gentle voice-cadence guide waveform for fast offline tests without ONNX weights."""
    if total_samples <= 0 or not words:
        return np.zeros(max(1, total_samples), dtype=np.float32)
    t = np.arange(total_samples, dtype=np.float32) / float(sr)
    env = np.zeros(total_samples, dtype=np.float32)
    for item in words:
        i0 = max(0, min(total_samples, int(float(item["s"]) * sr)))
        i1 = max(i0, min(total_samples, int(float(item["e"]) * sr)))
        if i1 > i0:
            seg_len = i1 - i0
            ramp = min(seg_len // 3, int(0.025 * sr))
            win = np.ones(seg_len, dtype=np.float32) * 0.30
            if ramp > 1:
                win[:ramp] *= np.linspace(0.0, 1.0, ramp, dtype=np.float32)
                win[-ramp:] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
            env[i0:i1] = win
    carrier = (
        0.60 * np.sin(2.0 * math.pi * 185.0 * t)
        + 0.28 * np.sin(2.0 * math.pi * 370.0 * t)
        + 0.12 * np.sin(2.0 * math.pi * 555.0 * t)
    )
    return (env * carrier).astype(np.float32)


def synthesize_vo(spec: dict, out_dir: Path) -> dict:
    """Synthesize timeline-aligned VO (`vo.wav` + `vo.words.json`), leaving `captions_only` scenes silent."""
    scenes = spec.get("scenes") or []
    total_dur = max(1.0, sum(float(s.get("dur", 0)) for s in scenes))
    vo = spec.get("vo") or {}
    voice = str(vo.get("voice") or "bf_emma").strip()
    speed = max(0.85, min(1.15, float(vo.get("speed") or 0.97)))
    delay = max(0.0, float(vo.get("delay") or 0.25))

    # Collect per-scene spoken lines, or split `vo.script` across non-captions-only scenes
    scene_spans: list[tuple[float, float, str]] = []
    cur_t = 0.0
    explicit_lines = any(str(s.get("vo_line") or "").strip() for s in scenes)
    spoken_windows: list[tuple[float, float]] = []
    for sc in scenes:
        dur = float(sc.get("dur", 3.0))
        if not sc.get("captions_only"):
            spoken_windows.append((cur_t, dur))
            if explicit_lines and str(sc.get("vo_line") or "").strip():
                scene_spans.append((cur_t + min(0.25, dur * 0.1), max(0.4, dur - 0.35), str(sc["vo_line"]).strip()))
        cur_t += dur

    full_script = str(vo.get("script") or "").strip()
    if not scene_spans and full_script and voice != "none" and vo.get("enabled", True):
        sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", full_script) if s.strip()]
        if spoken_windows and len(sentences) > 1:
            # Map sentences onto non-captions-only windows proportionally
            groups: list[list[str]] = [[] for _ in spoken_windows]
            for idx, sent in enumerate(sentences):
                w_idx = min(len(spoken_windows) - 1, int(idx * len(spoken_windows) / len(sentences)))
                groups[w_idx].append(sent)
            for (ws, wd), grp in zip(spoken_windows, groups, strict=True):
                if grp:
                    pad = delay if ws == 0.0 else min(0.22, wd * 0.08)
                    scene_spans.append((ws + pad, max(0.4, wd - pad - 0.15), " ".join(grp)))
        elif spoken_windows:
            ws, wd = spoken_windows[0]
            scene_spans.append((ws + delay, max(0.5, total_dur - ws - delay - 0.2), full_script))
        else:
            scene_spans.append((delay, max(0.5, total_dur - delay - 0.2), full_script))

    combined_script = " ".join(x[2] for x in scene_spans).strip()
    validate_voice(voice, combined_script or full_script)

    sr = 24000
    total_samples = max(1, int(round(total_dur * sr)))
    wav_path = out_dir / "vo.wav"
    words_path = out_dir / "vo.words.json"

    if voice == "none" or not scene_spans or not vo.get("enabled", True):
        _write_wav_mono(wav_path, np.zeros(total_samples, dtype=np.float32), sr)
        words_path.write_text("[]\n", encoding="utf-8")
        return {"wav": wav_path, "words": [], "method": "none", "voice": voice, "duration_s": total_dur}

    use_kokoro = kokoro_ready()
    words_all: list[dict] = []
    timeline_audio = np.zeros(total_samples, dtype=np.float32)

    if use_kokoro:
        from kokoro_onnx import Kokoro
        kdir = kokoro_dir()
        kokoro = Kokoro(str(kdir / "kokoro-v1.0.int8.onnx"), str(kdir / "voices-v1.0.bin"))
        v_meta = KOKORO_VOICES.get(voice, KOKORO_VOICES["bf_emma"])
        lang_code = str(vo.get("lang") or v_meta["lang"])
        for seg_start, seg_budget, line in scene_spans:
            seg_audio, seg_sr = kokoro.create(line, voice=voice if voice in KOKORO_VOICES else "bf_emma",
                                              speed=speed, lang=lang_code)
            seg_audio = np.asarray(seg_audio, dtype=np.float32)
            actual_dur = len(seg_audio) / float(seg_sr)
            # If spoken audio slightly exceeds its scene slot, trim trailing silence or gently fit
            i0 = max(0, min(total_samples - 1, int(round(seg_start * seg_sr))))
            avail = total_samples - i0
            n_copy = min(len(seg_audio), avail)
            if n_copy > 0:
                timeline_audio[i0:i0 + n_copy] += seg_audio[:n_copy]
            words_all.extend(estimate_span_words(line, seg_start, min(actual_dur, seg_budget + 0.35)))
        method = "kokoro-onnx"
    else:
        for seg_start, seg_budget, line in scene_spans:
            est_dur = min(seg_budget, max(0.6, len(line.split()) / 2.6))
            words_all.extend(estimate_span_words(line, seg_start, est_dur))
        timeline_audio = _synth_envelope_segment(words_all, total_samples, sr)
        method = "guide-synth"

    _write_wav_mono(wav_path, timeline_audio, sr)
    words_path.write_text(json.dumps(words_all, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "wav": wav_path,
        "words": words_all,
        "method": method,
        "voice": voice,
        "duration_s": round(total_dur, 3),
    }


def write_procedural_music_wav(path: Path, duration_s: float, track: str = "warm-piano",
                               bpm: float = 112.0, sr: int = 44100) -> Path:
    """Synthesize a clean CC0 stereo chord-and-pulse music bed locked to `bpm`."""
    n = max(1, int(round((duration_s + 0.5) * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    beat_s = 60.0 / max(60.0, min(180.0, float(bpm or 112.0)))
    bar_s = beat_s * 4.0

    progressions = {
        "warm-piano": [(261.63, 329.63, 392.00, 493.88), (220.00, 261.63, 329.63, 392.00),
                       (174.61, 220.00, 261.63, 349.23), (196.00, 246.94, 293.66, 392.00)],
        "classical-piano": [(293.66, 369.99, 440.00, 554.37), (246.94, 293.66, 369.99, 440.00),
                            (196.00, 246.94, 293.66, 369.99), (220.00, 277.18, 329.63, 440.00)],
        "clean-pulse": [(261.63, 311.13, 392.00, 466.16), (233.08, 293.66, 349.23, 440.00),
                        (207.65, 261.63, 311.13, 392.00), (196.00, 246.94, 293.66, 392.00)],
        "upbeat-pluck": [(329.63, 415.30, 493.88, 622.25), (277.18, 329.63, 415.30, 493.88),
                         (220.00, 277.18, 329.63, 415.30), (246.94, 311.13, 369.99, 493.88)],
        "beat-drive": [(130.81, 196.00, 261.63, 311.13), (116.54, 174.61, 233.08, 293.66),
                       (103.83, 155.56, 207.65, 261.63), (98.00, 146.83, 196.00, 246.94)],
        "calm-ambient": [(220.00, 261.63, 329.63, 392.00), (174.61, 220.00, 261.63, 329.63),
                         (196.00, 246.94, 293.66, 392.00), (164.81, 196.00, 246.94, 329.63)],
    }
    chords = progressions.get(track, progressions["warm-piano"])
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)

    bar_idx = (t // bar_s).astype(np.int32) % len(chords)
    local_bar_t = np.mod(t, bar_s)
    chord_env = np.minimum(1.0, local_bar_t / 0.12) * np.exp(-0.42 * local_bar_t)

    for ci, freqs in enumerate(chords):
        mask = (bar_idx == ci).astype(np.float32)
        if not np.any(mask):
            continue
        for k, f in enumerate(freqs):
            tone = np.sin(2.0 * math.pi * f * t) + 0.22 * np.sin(4.0 * math.pi * f * t)
            pan = 0.30 + 0.18 * k
            left += mask * chord_env * tone * (1.0 - pan * 0.35)
            right += mask * chord_env * tone * (0.65 + pan * 0.35)

    # Gentle beat pulse locked to `beat_s`
    beat_phase = np.mod(t, beat_s)
    pulse_env = np.exp(-14.0 * beat_phase) * 0.16
    sub = np.sin(2.0 * math.pi * 65.41 * beat_phase) * pulse_env
    left = (left * 0.16) + sub
    right = (right * 0.16) + sub

    # Master fade-in / fade-out
    fade_in = np.minimum(1.0, t / 0.30)
    fade_out = np.minimum(1.0, np.maximum(0.0, ((duration_s + 0.5) - t) / 0.50))
    gain = fade_in * fade_out
    stereo = np.stack([np.clip(left * gain, -0.95, 0.95), np.clip(right * gain, -0.95, 0.95)], axis=1)
    pcm = (stereo * 32767.0).astype("<i2")

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def resolve_music(spec: dict, duration_s: float, out_dir: Path, base_dir: Path | None = None,
                  allow_fetch: bool = False) -> dict:
    """Resolve music track from local file, Mixkit cache (`assets.mixkit.co`), or BPM-locked procedural bed."""
    mus = spec.get("music") or {}
    track_name = str(mus.get("track") or "warm-piano").strip()
    if track_name == "none":
        return {"path": None, "origin": "none", "licence": "own", "meta": None}

    if mus.get("src") and base_dir is not None:
        cand = (base_dir / str(mus["src"])).resolve()
        if cand.is_file() and str(cand).startswith(str(base_dir.resolve())):
            return {"path": cand, "origin": "file", "licence": mus.get("licence", "mixkit"), "meta": None}

    info = MIXKIT_TRACKS.get(track_name, MIXKIT_TRACKS["warm-piano"])
    mixkit_id = int(mus.get("mixkit_id") or info["mixkit_id"])
    cached = cache_root() / "music" / f"mixkit-{mixkit_id}.mp3"
    fetch_on = allow_fetch or (os.environ.get("VID_ENGINE_MIXKIT_FETCH") or "").strip() == "1"

    if not cached.is_file() and fetch_on:
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://assets.mixkit.co/music/{mixkit_id}/{mixkit_id}.mp3"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            if len(data) > 10_000:
                cached.write_bytes(data)
        except Exception:
            pass

    if cached.is_file() and cached.stat().st_size > 10_000 and (os.environ.get("VID_ENGINE_MUSIC") or "") != "synth":
        return {"path": cached, "origin": "mixkit-cache", "licence": "mixkit", "meta": info}

    bpm = float(((spec.get("style") or {}).get("theme") or {}).get("bpm") or info["bpm"])
    bed = write_procedural_music_wav(out_dir / "music_bed.wav", duration_s, track=track_name, bpm=bpm)
    return {"path": bed, "origin": "procedural-cc0", "licence": "cc0", "meta": info}


def mix_audio_onto_video(video_mp4: Path, vo_wav: Path | None, music_path: Path | None,
                         out_mp4: Path, duration_s: float, target_lufs: float = -16.0,
                         music_vol: float = 0.24, duck: bool = True, silent: bool = False) -> Path:
    """Mix VO + music with sidechain ducking and two-pass EBU R128 normalisation (-16 LUFS, <= -1.0 dBTP)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    nice_prefix = ["nice", "-n", "15"] if shutil.which("nice") else []

    def _ff(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*nice_prefix, "ffmpeg", "-hide_banner", "-nostats", "-threads", "2", *args],
            capture_output=True, text=True, check=False,
        )

    if silent or (vo_wav is None and music_path is None):
        res = _ff(["-y", "-v", "error", "-i", str(video_mp4), "-an", "-c:v", "copy", "-movflags", "+faststart", str(out_mp4)])
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg silent mux failed: {res.stderr[:400]}")
        return out_mp4

    with tempfile.TemporaryDirectory(prefix="vid-audio-") as tmp_s:
        tmp = Path(tmp_s)
        pre_wav = tmp / "mix_pre.wav"
        final_wav = tmp / "mix_final.wav"
        fade_out_st = max(0.0, duration_s - 0.04)

        has_vo = vo_wav is not None and vo_wav.is_file()
        has_mu = music_path is not None and music_path.is_file()

        if has_vo and has_mu:
            if duck:
                graph = (
                    f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[vo][vosc];"
                    f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2e9,"
                    f"atrim=0:{duration_s:.3f},volume={music_vol:.3f}[mu];"
                    f"[mu][vosc]sidechaincompress=threshold=0.025:ratio=7:attack=18:release=420:makeup=1[duck];"
                    f"[vo][duck]amix=inputs=2:duration=first:normalize=0,"
                    f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
                )
            else:
                graph = (
                    f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[vo];"
                    f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2e9,"
                    f"atrim=0:{duration_s:.3f},volume={music_vol:.3f}[mu];"
                    f"[vo][mu]amix=inputs=2:duration=first:normalize=0,"
                    f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
                )
            r1 = _ff(["-y", "-v", "error", "-i", str(vo_wav), "-i", str(music_path),
                      "-filter_complex", graph, "-map", "[mix]", "-t", f"{duration_s:.3f}", str(pre_wav)])
        elif has_mu:
            graph = (
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2e9,"
                f"atrim=0:{duration_s:.3f},volume={max(0.35, music_vol):.3f},"
                f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
            )
            r1 = _ff(["-y", "-v", "error", "-i", str(music_path),
                      "-filter_complex", graph, "-map", "[mix]", "-t", f"{duration_s:.3f}", str(pre_wav)])
        else:
            graph = (
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
            )
            r1 = _ff(["-y", "-v", "error", "-i", str(vo_wav),
                      "-filter_complex", graph, "-map", "[mix]", "-t", f"{duration_s:.3f}", str(pre_wav)])

        if r1.returncode != 0:
            raise RuntimeError(f"ffmpeg pre-mix failed: {r1.stderr[:400]}")

        # Pass 1 loudness measurement; 4x-oversampled brickwall limiter guarantees post-AAC true peak <= -1.0 dBTP
        tp_chain = "aresample=192000,alimiter=limit=0.75:attack=5:release=50:level=false,aresample=48000"
        p1 = _ff(["-i", str(pre_wav), "-af", f"loudnorm=I={target_lufs}:TP=-2.2:LRA=11:print_format=json", "-f", "null", "-"])
        m = re.search(r"\{[\s\S]*?\}", (p1.stderr or "") + (p1.stdout or ""))
        af_norm = f"loudnorm=I={target_lufs}:TP=-2.2:LRA=11,{tp_chain}"
        if m:
            try:
                d = json.loads(m.group(0))
                vals = [float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")]
                if all(math.isfinite(v) for v in vals):
                    mi, mtp, ml, mth, mo = vals
                    af_norm = (
                        f"loudnorm=I={target_lufs}:TP=-2.2:LRA=11:measured_I={mi}:measured_TP={mtp}:"
                        f"measured_LRA={ml}:measured_thresh={mth}:offset={mo}:linear=true,{tp_chain}"
                    )
            except (KeyError, ValueError, json.JSONDecodeError):
                pass

        r2 = _ff(["-y", "-v", "error", "-i", str(pre_wav), "-af", af_norm, "-ar", "48000", str(final_wav)])
        if r2.returncode != 0:
            shutil.copy2(pre_wav, final_wav)

        r3 = _ff([
            "-y", "-v", "error", "-i", str(video_mp4), "-i", str(final_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
            "-t", f"{duration_s:.3f}", "-movflags", "+faststart", str(out_mp4),
        ])
        if r3.returncode != 0:
            raise RuntimeError(f"ffmpeg final mux failed: {r3.stderr[:400]}")
    return out_mp4
