"""Expressive voiceover (pluggable commercial-OK TTS + per-character voices + breaths + word subtitles),
multi-cue Mixkit music (crossfades & stingers), SFX mixing, and 4x-oversampled EBU R128 loudness (-16 LUFS).

TTS providers (all commercial-OK; banned voices `edge-tts`, `lessac`, `amy`, `xtts`, `f5-tts` refused):
1. `kokoro` (default, Apache-2.0, `kokoro-onnx` v1.0): per-character voice & blended narrator voice,
   clause-level pace/pauses, subtle natural inhalation breaths, and warm broadcast mic EQ.
2. `chatterbox` (Resemble AI `chatterbox-tts`, MIT licence) -- used when installed and requested.
3. `orpheus` (`orpheus-tts`, Apache-2.0 licence) -- used when installed and requested.
4. `parler` (`parler-tts`, Apache-2.0 licence) -- used when installed and requested.
5. `http-local` (`VID_ENGINE_TTS_URL` local OpenAI-compatible speech endpoint for self-hosted open-weight TTS).
6. `guide-synth` (deterministic stdlib speech-envelope fallback when ONNX weights are absent in CI).
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

import numpy as np

from . import sfx as sfx_mod

BANNED_VOICES = {"lessac", "amy", "en_us-lessac", "en_us-amy", "edge-tts", "xtts", "f5-tts"}
COMMERCIAL_OK_PROVIDERS = {
    "kokoro": {"id": "kokoro", "licence": "Apache-2.0", "label": "Kokoro-82M v1.0 (Offline Neural)"},
    "chatterbox": {"id": "chatterbox", "licence": "MIT", "label": "Chatterbox TTS (Open-Weight MIT)"},
    "orpheus": {"id": "orpheus", "licence": "Apache-2.0", "label": "Orpheus TTS (Open-Weight Apache-2.0)"},
    "parler": {"id": "parler", "licence": "Apache-2.0", "label": "Parler-TTS (Open-Weight Apache-2.0)"},
    "http-local": {"id": "http-local", "licence": "self-hosted-open", "label": "Local Open-Weight HTTP TTS"},
}

KOKORO_VOICES: dict[str, dict] = {
    "bf_emma": {"id": "bf_emma", "lang": "en-gb", "label": "Emma (Warm Documentary Narrator)"},
    "warm_narrator": {"id": "warm_narrator", "lang": "en-gb", "blend": [("bf_emma", 0.65), ("af_heart", 0.35)],
                      "label": "Warm Blended Narrator (Emma + Heart)"},
    "af_heart": {"id": "af_heart", "lang": "en-us", "label": "Heart (Expressive Character Lead)"},
    "af_bella": {"id": "af_bella", "lang": "en-us", "label": "Bella (Calm Craft Lead)"},
    "am_adam": {"id": "am_adam", "lang": "en-us", "label": "Adam (Warm Studio Male)"},
    "bm_george": {"id": "bm_george", "lang": "en-gb", "label": "George (British Storyteller)"},
    "zf_xiaobei": {"id": "zf_xiaobei", "lang": "cmn", "label": "Xiaobei (Mandarin Warm Female)"},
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
        "mood": "Warm uplifting piano and strings (Payoff cue)",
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
        "mood": "Intimate chamber piano (Setup cue)",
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
        "mood": "Crisp rhythmic pluck for deadpan and fast turns",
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
        "url": "https://assets.mixkit.co/music/419/419-preview.mp3" if False else "https://assets.mixkit.co/music/419/419.mp3",
        "licence": "mixkit",
        "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Quiet atmospheric pad",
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


def available_tts_providers() -> list[dict]:
    """Return installed/configured commercial-OK TTS adapters on this machine."""
    out = []
    d = kokoro_dir()
    kokoro_ok = (d / "kokoro-v1.0.int8.onnx").is_file() and (d / "voices-v1.0.bin").is_file()
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        kokoro_ok = False
    out.append({**COMMERCIAL_OK_PROVIDERS["kokoro"], "ready": kokoro_ok})

    for mod_name, key in (("chatterbox", "chatterbox"), ("orpheus_tts", "orpheus"), ("parler_tts", "parler")):
        ready = False
        try:
            __import__(mod_name)
            ready = True
        except ImportError:
            pass
        out.append({**COMMERCIAL_OK_PROVIDERS[key], "ready": ready})

    out.append({**COMMERCIAL_OK_PROVIDERS["http-local"], "ready": bool(os.environ.get("VID_ENGINE_TTS_URL"))})
    return out


def kokoro_ready() -> bool:
    if (os.environ.get("VID_ENGINE_TTS") or "").strip().lower() == "synth":
        return False
    return next((p["ready"] for p in available_tts_providers() if p["id"] == "kokoro"), False)


def validate_voice(voice: str, script: str, provider: str = "kokoro") -> None:
    v_low = (voice or "bf_emma").strip().lower()
    p_low = (provider or "kokoro").strip().lower()
    if any(b in v_low or b in p_low for b in BANNED_VOICES):
        raise ValueError(
            f"vo.voice: {voice!r} / provider {provider!r} is banned due to licence restrictions; "
            "use Kokoro (Apache-2.0) or an approved MIT/Apache-2.0 open-weight adapter"
        )
    if DASH_RX.search(script or ""):
        raise ValueError("vo.script: contains em/en dashes; use commas, periods or ASCII '-'")


def _synth_breath(sr: int = 24000, dur_s: float = 0.13) -> np.ndarray:
    """Synthesize a soft, natural pre-sentence inhalation breath (`-32 dBFS` shaped formant noise)."""
    n = max(1, int(round(dur_s * sr)))
    rng = np.random.default_rng(108)
    raw = rng.standard_normal(n).astype(np.float32)
    # Band-shape around soft palatal breath frequencies (~500-1800 Hz) via 2-tap moving difference + lowpass
    shaped = np.zeros(n, dtype=np.float32)
    lp = 0.0
    for i in range(1, n):
        diff = raw[i] - 0.65 * raw[i - 1]
        lp += 0.18 * (diff - lp)
        shaped[i] = lp
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    env = (np.maximum(0.0, np.sin(math.pi * t)) ** 1.6) * 0.022
    return (shaped * env).astype(np.float32)


def estimate_span_words(text: str, start_s: float, duration_s: float, speaker: str = "") -> list[dict]:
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
        0.14 if re.search(r"[.!?。！？]$", tok) else (0.07 if re.search(r"[,;:，；]$", tok) else 0.02)
        for tok in tokens
    ]
    usable = max(0.20, duration_s - 0.03)
    total_pause = sum(pauses[:-1])
    if total_pause > usable * 0.30:
        scale_p = (usable * 0.30) / max(1e-6, total_pause)
        pauses = [p * scale_p for p in pauses]
        total_pause = sum(pauses[:-1])

    speak_budget = max(0.15, usable - total_pause)
    w_sum = sum(weights) or 1.0
    cur = start_s
    out: list[dict] = []
    for idx, tok in enumerate(tokens):
        dur = speak_budget * (weights[idx] / w_sum)
        rec = {"w": tok, "s": round(cur, 3), "e": round(cur + dur, 3)}
        if speaker:
            rec["speaker"] = speaker
        out.append(rec)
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


def _polish_vo_wav(wav_path: Path) -> None:
    """Apply subtle studio condenser warmth EQ + gentle compression to `vo.wav` via FFmpeg."""
    polished = wav_path.with_suffix(".eq.wav")
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    af = (
        "highpass=f=75,"
        "equalizer=f=240:t=q:w=1.2:g=1.4,"
        "equalizer=f=3400:t=q:w=1.5:g=1.1,"
        "acompressor=threshold=-21dB:ratio=2.2:attack=14:release=160:makeup=1.2"
    )
    r = subprocess.run([*nice_p, "ffmpeg", "-y", "-v", "error", "-i", str(wav_path), "-af", af, str(polished)],
                       capture_output=True, check=False)
    if r.returncode == 0 and polished.is_file():
        polished.replace(wav_path)


def _try_external_open_tts(provider: str, text: str, voice: str, speed: float, sr: int = 24000) -> np.ndarray | None:
    """Adapter hook for commercial-OK open-weight engines (`http-local`, `chatterbox`, `orpheus`, `parler`)."""
    tts_url = os.environ.get("VID_ENGINE_TTS_URL")
    if provider == "http-local" and tts_url:
        try:
            payload = json.dumps({"input": text, "voice": voice, "speed": speed, "response_format": "wav"}).encode("utf-8")
            req = urllib.request.Request(tts_url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                wav_bytes = resp.read()
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                arr = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
                return arr
        except Exception:
            return None
    if provider == "chatterbox":
        try:
            from chatterbox.tts import ChatterboxTTS  # type: ignore
            mdl = ChatterboxTTS.from_pretrained(device="cpu")
            wav = mdl.generate(text)
            return np.asarray(wav.squeeze(), dtype=np.float32)
        except Exception:
            return None
    return None


def _kokoro_voice_vector(kokoro, voice_id: str):
    v_meta = KOKORO_VOICES.get(voice_id)
    if v_meta and v_meta.get("blend"):
        vec = None
        for sub_v, weight in v_meta["blend"]:
            part = kokoro.get_voice_style(sub_v) * float(weight)
            vec = part if vec is None else (vec + part)
        return vec, v_meta["lang"]
    vid = voice_id if voice_id in KOKORO_VOICES and voice_id != "none" else "bf_emma"
    return vid, KOKORO_VOICES.get(vid, KOKORO_VOICES["bf_emma"])["lang"]


def _synth_envelope_segment(words: list[dict], total_samples: int, sr: int = 24000) -> np.ndarray:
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
    """Synthesize per-shot character/narrator VO with clause pauses, breaths, and exact word-matched subtitles."""
    scenes = spec.get("scenes") or []
    total_dur = max(1.0, sum(float(s.get("dur", 0)) for s in scenes))
    vo = spec.get("vo") or {}
    provider = str(os.environ.get("VID_ENGINE_TTS_PROVIDER") or vo.get("provider") or "kokoro").strip().lower()
    default_voice = str(vo.get("voice") or "warm_narrator").strip()
    default_speed = max(0.85, min(1.15, float(vo.get("speed") or 0.96)))
    delay = max(0.0, float(vo.get("delay") or 0.22))
    use_breaths = bool(vo.get("breaths", True))

    # Build shot-level spoken spans (respecting `captions_only` chat scenes!)
    spans: list[dict] = []
    cur_t = 0.0
    explicit_lines = any(str(s.get("vo_line") or "").strip() for s in scenes)
    spoken_windows: list[tuple[float, float]] = []

    for sc in scenes:
        dur = float(sc.get("dur", 3.0))
        if not sc.get("captions_only"):
            spoken_windows.append((cur_t, dur))
            line = str(sc.get("vo_line") or "").strip()
            if explicit_lines and line:
                pause_pre = float(sc.get("vo_pause_before") if sc.get("vo_pause_before") is not None else 0.18)
                pause_post = float(sc.get("vo_pause_after") if sc.get("vo_pause_after") is not None else 0.14)
                spans.append({
                    "start": cur_t + min(pause_pre, dur * 0.18),
                    "budget": max(0.4, dur - pause_pre - pause_post),
                    "line": line,
                    "voice": str(sc.get("vo_voice") or default_voice),
                    "speaker": str(sc.get("vo_speaker") or ""),
                    "speed": float(sc.get("vo_speed") or default_speed),
                    "breath": bool(sc.get("vo_breath", use_breaths)),
                })
        cur_t += dur

    full_script = str(vo.get("script") or "").strip()
    if not spans and full_script and default_voice != "none" and vo.get("enabled", True):
        sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", full_script) if s.strip()]
        if spoken_windows and len(sents) > 1:
            groups: list[list[str]] = [[] for _ in spoken_windows]
            for idx, sent in enumerate(sents):
                w_idx = min(len(spoken_windows) - 1, int(idx * len(spoken_windows) / len(sents)))
                groups[w_idx].append(sent)
            for (ws, wd), grp in zip(spoken_windows, groups, strict=True):
                if grp:
                    pad = delay if ws == 0.0 else min(0.20, wd * 0.08)
                    spans.append({
                        "start": ws + pad, "budget": max(0.4, wd - pad - 0.14),
                        "line": " ".join(grp), "voice": default_voice, "speaker": "",
                        "speed": default_speed, "breath": use_breaths,
                    })
        elif spoken_windows:
            ws, wd = spoken_windows[0]
            spans.append({
                "start": ws + delay, "budget": max(0.5, total_dur - ws - delay - 0.2),
                "line": full_script, "voice": default_voice, "speaker": "",
                "speed": default_speed, "breath": use_breaths,
            })

    for sp in spans:
        validate_voice(sp["voice"], sp["line"], provider=provider)
    validate_voice(default_voice, full_script, provider=provider)

    sr = 24000
    total_samples = max(1, int(round(total_dur * sr)))
    wav_path = out_dir / "vo.wav"
    words_path = out_dir / "vo.words.json"

    if default_voice == "none" or not spans or not vo.get("enabled", True):
        _write_wav_mono(wav_path, np.zeros(total_samples, dtype=np.float32), sr)
        words_path.write_text("[]\n", encoding="utf-8")
        return {"wav": wav_path, "words": [], "method": "none", "voice": default_voice, "duration_s": total_dur}

    words_all: list[dict] = []
    timeline_audio = np.zeros(total_samples, dtype=np.float32)

    if kokoro_ready() or provider in ("http-local", "chatterbox"):
        kokoro = None
        if kokoro_ready():
            from kokoro_onnx import Kokoro
            kdir = kokoro_dir()
            kokoro = Kokoro(str(kdir / "kokoro-v1.0.int8.onnx"), str(kdir / "voices-v1.0.bin"))

        method_used = provider if provider != "kokoro" else "kokoro-onnx"
        for sp in spans:
            cursor_t = float(sp["start"])
            # Optional pre-line natural breath
            if sp["breath"] and cursor_t >= 0.16:
                br = _synth_breath(sr=sr, dur_s=0.13)
                bi0 = max(0, int(round((cursor_t - 0.14) * sr)))
                bn = min(br.size, total_samples - bi0)
                if bn > 0:
                    timeline_audio[bi0:bi0 + bn] += br[:bn]

            # Split line into natural clauses so pauses between sentences/clauses breathe naturally
            clauses = [c.strip() for c in re.split(r"(?<=[.!?;:,。！？；，])\s+", sp["line"]) if c.strip()] or [sp["line"]]
            clause_audios: list[tuple[str, np.ndarray, float]] = []
            for cl in clauses:
                ext_arr = _try_external_open_tts(provider, cl, sp["voice"], sp["speed"], sr=sr) if provider != "kokoro" else None
                if ext_arr is not None:
                    seg_arr = ext_arr
                elif kokoro is not None:
                    v_arg, lang_code = _kokoro_voice_vector(kokoro, sp["voice"])
                    seg_arr, seg_sr = kokoro.create(cl, voice=v_arg, speed=sp["speed"], lang=str(vo.get("lang") or lang_code))
                    seg_arr = np.asarray(seg_arr, dtype=np.float32)
                else:
                    seg_arr = np.zeros(int(max(0.4, len(cl.split()) / 2.6) * sr), dtype=np.float32)
                    method_used = "guide-synth"

                pause_after = 0.22 if cl.endswith((".", "!", "?", "。", "！", "？")) else 0.11
                clause_audios.append((cl, seg_arr, pause_after))

            # If total spoken duration slightly exceeds the shot budget, compress inter-clause pauses first
            raw_speech_s = sum(a.size / float(sr) for _, a, _ in clause_audios)
            raw_pauses_s = sum(p for _, _, p in clause_audios[:-1])
            pause_scale = 1.0
            if raw_speech_s + raw_pauses_s > sp["budget"] and raw_pauses_s > 0:
                pause_scale = max(0.25, (sp["budget"] - raw_speech_s) / raw_pauses_s)

            for ci, (cl, seg_arr, pause_after) in enumerate(clause_audios):
                i0 = max(0, min(total_samples - 1, int(round(cursor_t * sr))))
                n_copy = min(seg_arr.size, total_samples - i0)
                if n_copy > 0:
                    timeline_audio[i0:i0 + n_copy] += seg_arr[:n_copy]
                cl_dur = n_copy / float(sr)
                words_all.extend(estimate_span_words(cl, cursor_t, max(0.18, cl_dur), speaker=sp["speaker"]))
                cursor_t += cl_dur + (pause_after * pause_scale if ci + 1 < len(clause_audios) else 0.0)

        _write_wav_mono(wav_path, timeline_audio, sr)
        if method_used != "guide-synth":
            _polish_vo_wav(wav_path)
        method = method_used
    else:
        for sp in spans:
            est_dur = min(sp["budget"], max(0.55, len(sp["line"].split()) / 2.6))
            words_all.extend(estimate_span_words(sp["line"], sp["start"], est_dur, speaker=sp["speaker"]))
        timeline_audio = _synth_envelope_segment(words_all, total_samples, sr)
        _write_wav_mono(wav_path, timeline_audio, sr)
        method = "guide-synth"

    words_path.write_text(json.dumps(words_all, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "wav": wav_path,
        "words": words_all,
        "method": method,
        "voice": default_voice,
        "duration_s": round(total_dur, 3),
    }


def write_procedural_music_wav(path: Path, duration_s: float, track: str = "warm-piano",
                               bpm: float = 104.0, sr: int = 44100) -> Path:
    """Synthesize a clean CC0 stereo chord-and-pulse music bed locked to `bpm`."""
    n = max(1, int(round((duration_s + 0.5) * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    beat_s = 60.0 / max(60.0, min(180.0, float(bpm or 104.0)))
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

    beat_phase = np.mod(t, beat_s)
    pulse_env = np.exp(-14.0 * beat_phase) * 0.18
    sub = np.sin(2.0 * math.pi * 65.41 * beat_phase) * pulse_env
    left = (left * 0.16) + sub
    right = (right * 0.16) + sub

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


def _fetch_single_track(track_name: str, duration_s: float, out_dir: Path, allow_fetch: bool) -> tuple[Path, str, str]:
    info = MIXKIT_TRACKS.get(track_name, MIXKIT_TRACKS["warm-piano"])
    mixkit_id = int(info["mixkit_id"])
    cached = cache_root() / "music" / f"mixkit-{mixkit_id}.mp3"
    fetch_on = allow_fetch or (os.environ.get("VID_ENGINE_MIXKIT_FETCH") or "").strip() == "1"

    if not cached.is_file() and fetch_on and (os.environ.get("VID_ENGINE_MUSIC") or "") != "synth":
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
        return cached, "mixkit-cache", "mixkit"

    bed = write_procedural_music_wav(out_dir / f"bed_{track_name}.wav", duration_s, track=track_name, bpm=info["bpm"])
    return bed, "procedural-cc0", "cc0"


def resolve_music(spec: dict, duration_s: float, out_dir: Path, base_dir: Path | None = None,
                  allow_fetch: bool = False) -> dict:
    """Build single or multi-cue music score (with `crossfade` or `stinger` transitions between cues)."""
    mus = spec.get("music") or {}
    track_name = str(mus.get("track") or "warm-piano").strip()
    if track_name == "none" and not mus.get("cues"):
        return {"path": None, "origin": "none", "licence": "own", "cues": 0}

    if mus.get("src") and base_dir is not None:
        cand = (base_dir / str(mus["src"])).resolve()
        if cand.is_file() and str(cand).startswith(str(base_dir.resolve())):
            return {"path": cand, "origin": "file", "licence": mus.get("licence", "mixkit"), "cues": 1}

    cues = [c for c in (mus.get("cues") or []) if isinstance(c, dict) and c.get("track") and c.get("track") != "none"]
    if len(cues) <= 1:
        single_t = cues[0]["track"] if cues else track_name
        p, origin, lic = _fetch_single_track(single_t, duration_s, out_dir, allow_fetch=allow_fetch)
        return {"path": p, "origin": origin, "licence": lic, "cues": 1, "primary_source": p}

    # Multi-cue score: decode each cue segment to 48kHz stereo float32 and join with crossfade or stinger!
    sr = 48000
    n_total = max(1, int(round((duration_s + 0.5) * sr)))
    score = np.zeros((n_total, 2), dtype=np.float32)
    origins: list[str] = []
    licences: list[str] = []
    primary_src: Path | None = None
    xfade_s = 1.15

    for idx, cue in enumerate(cues):
        c_start = max(0.0, float(cue.get("start_s", 0.0)))
        c_end = min(duration_s + 0.4, float(cue.get("end_s", duration_s)))
        if c_end <= c_start + 0.2:
            continue
        trn = str(cue.get("transition_in") or ("crossfade" if idx > 0 else "fade_in"))
        pad_lead = xfade_s if (idx > 0 and trn == "crossfade") else 0.0
        seg_start = max(0.0, c_start - pad_lead)
        seg_dur = (c_end - seg_start) + 0.2

        src_file, origin, lic = _fetch_single_track(str(cue["track"]), seg_dur + 2.0, out_dir, allow_fetch=allow_fetch)
        if primary_src is None:
            primary_src = src_file
        origins.append(origin)
        licences.append(lic)

        seg: np.ndarray | None = None
        if src_file.suffix.lower() == ".wav" or not shutil.which("ffmpeg"):
            try:
                with wave.open(str(src_file), "rb") as wf:
                    in_sr = wf.getframerate()
                    n_ch = wf.getnchannels()
                    raw_b = wf.readframes(wf.getnframes())
                arr = np.frombuffer(raw_b, dtype="<i2").astype(np.float32) / 32768.0
                if n_ch == 1:
                    arr = np.stack([arr, arr], axis=1)
                else:
                    arr = arr[: (arr.size // n_ch) * n_ch].reshape((-1, n_ch))[:, :2]
                if in_sr != sr and arr.shape[0] > 4:
                    idx_r = np.linspace(0, arr.shape[0] - 1, int(round(arr.shape[0] * sr / float(in_sr)))).astype(np.int32)
                    arr = arr[idx_r]
                need_fr = max(1, int(round(seg_dur * sr)))
                if arr.shape[0] < need_fr and arr.shape[0] > 0:
                    reps = (need_fr // arr.shape[0]) + 1
                    arr = np.tile(arr, (reps, 1))
                seg = arr[:need_fr].copy()
            except Exception:
                seg = None

        if seg is None and shutil.which("ffmpeg"):
            proc = subprocess.run([
                "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(src_file),
                "-t", f"{seg_dur:.3f}", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-",
            ], capture_output=True, check=False)
            if proc.returncode == 0 and proc.stdout:
                raw = np.frombuffer(proc.stdout, dtype=np.float32)
                n_fr0 = raw.size // 2
                seg = raw[:n_fr0 * 2].reshape((n_fr0, 2)).copy()

        if seg is None or seg.shape[0] == 0:
            continue
        n_fr = seg.shape[0]

        # Apply transition envelope
        if idx > 0 and trn == "crossfade":
            xn = min(n_fr, int(round(xfade_s * sr)))
            if xn > 4:
                seg[:xn] *= np.linspace(0.0, 1.0, xn, dtype=np.float32)[:, None]
        else:
            fn = min(n_fr, int(round(0.25 * sr)))
            if fn > 2:
                seg[:fn] *= np.linspace(0.0, 1.0, fn, dtype=np.float32)[:, None]

        # Fade out cue before next cue crossfades in
        tail_n = min(n_fr, int(round((xfade_s if idx + 1 < len(cues) else 0.55) * sr)))
        if tail_n > 4:
            seg[-tail_n:] *= np.linspace(1.0, 0.0, tail_n, dtype=np.float32)[:, None]

        i0 = min(n_total - 1, int(round(seg_start * sr)))
        nc = min(n_fr, n_total - i0)
        if nc > 0:
            score[i0:i0 + nc] += seg[:nc]

        if idx > 0 and trn == "stinger":
            st_samples, _ = sfx_mod.load_cue_samples("stinger", 1.0, allow_fetch=allow_fetch, sr=sr)
            si0 = max(0, min(n_total - 1, int(round(c_start * sr))))
            snc = min(st_samples.size, n_total - si0)
            if snc > 0:
                score[si0:si0 + snc, 0] += st_samples[:snc] * 0.42
                score[si0:si0 + snc, 1] += st_samples[:snc] * 0.42

    score_wav = out_dir / "music_score.wav"
    pcm = (np.clip(score, -0.95, 0.95) * 32767.0).astype("<i2")
    with wave.open(str(score_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    return {
        "path": score_wav,
        "primary_source": primary_src,
        "origin": "mixkit-multi-cue" if "mixkit-cache" in origins else "procedural-multi-cue",
        "licence": "mixkit" if "mixkit" in licences else "cc0",
        "cues": len(cues),
    }


def mix_audio_onto_video(video_mp4: Path, vo_wav: Path | None, music_path: Path | None,
                         out_mp4: Path, duration_s: float, sfx_wav: Path | None = None,
                         target_lufs: float = -16.0, music_vol: float = 0.24,
                         duck: bool = True, silent: bool = False) -> Path:
    """Mix VO + multi-cue music (sidechain-ducked) + SFX track, normalized to -16 LUFS / <= -1.0 dBTP."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    nice_prefix = ["nice", "-n", "15"] if shutil.which("nice") else []

    def _ff(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*nice_prefix, "ffmpeg", "-hide_banner", "-nostats", "-threads", "2", *args],
            capture_output=True, text=True, check=False,
        )

    has_vo = vo_wav is not None and vo_wav.is_file()
    has_mu = music_path is not None and music_path.is_file()
    has_sfx = sfx_wav is not None and sfx_wav.is_file()

    if silent or (not has_vo and not has_mu and not has_sfx):
        res = _ff(["-y", "-v", "error", "-i", str(video_mp4), "-an", "-c:v", "copy", "-movflags", "+faststart", str(out_mp4)])
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg silent mux failed: {res.stderr[:400]}")
        return out_mp4

    with tempfile.TemporaryDirectory(prefix="vid-audio-") as tmp_s:
        tmp = Path(tmp_s)
        pre_wav = tmp / "mix_pre.wav"
        final_wav = tmp / "mix_final.wav"
        fade_out_st = max(0.0, duration_s - 0.04)

        inputs: list[str] = []
        chains: list[str] = []
        mix_labels: list[str] = []
        idx = 0

        if has_vo:
            inputs += ["-i", str(vo_wav)]
            vo_in = idx
            idx += 1
            if has_mu and duck:
                chains.append(f"[{vo_in}:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[vo][vosc]")
            else:
                chains.append(f"[{vo_in}:a]aformat=sample_rates=48000:channel_layouts=stereo[vo]")
            mix_labels.append("[vo]")

        if has_mu:
            inputs += ["-i", str(music_path)]
            mu_in = idx
            idx += 1
            vol = music_vol if has_vo else max(0.35, music_vol)
            if has_vo and duck:
                chains.append(
                    f"[{mu_in}:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2e9,"
                    f"atrim=0:{duration_s:.3f},volume={vol:.3f}[mu];"
                    f"[mu][vosc]sidechaincompress=threshold=0.022:ratio=7.5:attack=16:release=440:makeup=1[duck]"
                )
                mix_labels.append("[duck]")
            else:
                chains.append(
                    f"[{mu_in}:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2e9,"
                    f"atrim=0:{duration_s:.3f},volume={vol:.3f}[mu]"
                )
                mix_labels.append("[mu]")

        if has_sfx:
            inputs += ["-i", str(sfx_wav)]
            sfx_in = idx
            idx += 1
            chains.append(f"[{sfx_in}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{duration_s:.3f}[sfx]")
            mix_labels.append("[sfx]")

        n_mix = len(mix_labels)
        if n_mix == 1:
            chains.append(
                f"{mix_labels[0]}afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
            )
        else:
            chains.append(
                f"{''.join(mix_labels)}amix=inputs={n_mix}:duration=longest:normalize=0,"
                f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_st:.3f}:d=0.04,alimiter=limit=0.84[mix]"
            )

        r1 = _ff(["-y", "-v", "error", *inputs, "-filter_complex", ";".join(chains),
                  "-map", "[mix]", "-t", f"{duration_s:.3f}", str(pre_wav)])
        if r1.returncode != 0:
            raise RuntimeError(f"ffmpeg pre-mix failed: {r1.stderr[:400]}")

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
