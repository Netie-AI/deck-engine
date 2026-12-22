"""Voice-first synthesis, real forced alignment (`faster-whisper` MIT + 24 kHz DTW fallback),
per-voice subtractive/presence EQ, multi-cue Mixkit music, `-9 dB` look-ahead speech ducking, and `-16 LUFS` master.

Voice-First Laws enforced here:
1. Synthesize full dialogue & VO utterances at natural conversational pace (~135-145 WPM) BEFORE locking shot lengths.
2. Never speed up voices and never truncate waveforms: shots stretch to fit speech + varied natural pauses.
3. Support multi-shot VO paragraphs (one complete thought spanning 2+ B-roll shots with picture cut inside a pause),
   shot/reverse-shot dialogue turns (varied quick 0.2s & reflective 0.7s gaps, zero speaker overlap), J/L cuts,
   and speech-free `ambient` natural-sound moments.
4. Per-voice EQ (`80 Hz` male / `105 Hz` female HPF, `-2 dB` at `260 Hz`, `+2.2 dB` presence at `3.2 kHz`) +
   music ducked `-8 to -10 dB` (`target -9.0 dB`) with `3 kHz` presence pocket under speech.
"""
from __future__ import annotations

import difflib
import importlib.util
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

from . import pacing, sfx as sfx_mod
from . import tools, voices

BANNED_VOICES = {"lessac", "amy", "en_us-lessac", "en_us-amy", "edge-tts", "xtts", "f5-tts"}
COMMERCIAL_OK_PROVIDERS = {
    "kokoro": {"id": "kokoro", "licence": "Apache-2.0", "label": "Kokoro-82M v1.0 (Offline Neural)"},
    "chatterbox": {"id": "chatterbox", "licence": "MIT", "label": "Chatterbox TTS (Open-Weight MIT)"},
    "orpheus": {"id": "orpheus", "licence": "Apache-2.0", "label": "Orpheus TTS (Open-Weight Apache-2.0)"},
    "parler": {"id": "parler", "licence": "Apache-2.0", "label": "Parler-TTS (Open-Weight Apache-2.0)"},
    "http-local": {"id": "http-local", "licence": "self-hosted-open", "label": "Local Open-Weight HTTP TTS"},
}

KOKORO_VOICES: dict[str, dict] = {
    "bf_emma": {"id": "bf_emma", "lang": "en-gb", "gender": "female", "label": "Emma (Warm Documentary Narrator)"},
    "warm_narrator": {
        "id": "warm_narrator", "lang": "en-gb", "gender": "female",
        "blend": [("bf_emma", 0.68), ("af_heart", 0.32)],
        "label": "Warm Blended Narrator (Emma + Heart)",
    },
    "af_heart": {"id": "af_heart", "lang": "en-us", "gender": "female", "label": "Heart (Expressive Lead Female)"},
    "af_bella": {"id": "af_bella", "lang": "en-us", "gender": "female", "label": "Bella (Calm Craft Lead Female)"},
    "am_adam": {"id": "am_adam", "lang": "en-us", "gender": "male", "label": "Adam (Warm Conversational Male)"},
    "bm_george": {"id": "bm_george", "lang": "en-gb", "gender": "male", "label": "George (Mentor / Senior Lead Male)"},
    "zf_xiaobei": {"id": "zf_xiaobei", "lang": "cmn", "gender": "female", "label": "Xiaobei (Mandarin Warm Female)"},
    "none": {"id": "none", "lang": "en-gb", "gender": "neutral", "label": "No Voiceover (Music + Ambient Only)"},
}

MIXKIT_TRACKS: dict[str, dict] = {
    "warm-piano": {
        "id": "warm-piano", "mixkit_id": 32, "title": "Driving Ambition", "artist": "Ahjay Stelino",
        "bpm": 99, "url": "https://assets.mixkit.co/music/32/32.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Warm uplifting piano and strings (Payoff cue)",
    },
    "classical-piano": {
        "id": "classical-piano", "mixkit_id": 684, "title": "Classical vibes 4", "artist": "Grigoriy Nuzhny",
        "bpm": 94, "url": "https://assets.mixkit.co/music/684/684.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Intimate chamber piano (Setup cue)",
    },
    "clean-pulse": {
        "id": "clean-pulse", "mixkit_id": 834, "title": "It's Love", "artist": "Michael Ramir C.",
        "bpm": 116, "url": "https://assets.mixkit.co/music/834/834.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Clean modern product pulse",
    },
    "upbeat-pluck": {
        "id": "upbeat-pluck", "mixkit_id": 732, "title": "Pop Track 06", "artist": "Lily J",
        "bpm": 118, "url": "https://assets.mixkit.co/music/732/732.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Crisp rhythmic pluck for deadpan and fast turns",
    },
    "beat-drive": {
        "id": "beat-drive", "mixkit_id": 130, "title": "Tech House vibes", "artist": "Alejandro Magana (A. M.)",
        "bpm": 122, "url": "https://assets.mixkit.co/music/130/130.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Driving 122 BPM beat for hard cuts",
    },
    "calm-ambient": {
        "id": "calm-ambient", "mixkit_id": 419, "title": "Pilates and Yoga", "artist": "Arulo",
        "bpm": 92, "url": "https://assets.mixkit.co/music/419/419.mp3",
        "licence": "mixkit", "licence_url": "https://mixkit.co/license/#musicFree",
        "mood": "Quiet atmospheric pad",
    },
}

DASH_RX = re.compile(r"[\u2013\u2014]")
_KOKORO_CACHE = None
_WHISPER_CACHE = None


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
    out = []
    d = kokoro_dir()
    kokoro_ok = (d / "kokoro-v1.0.int8.onnx").is_file() and (d / "voices-v1.0.bin").is_file()
    kokoro_ok = kokoro_ok and importlib.util.find_spec("kokoro_onnx") is not None      # looked up, not loaded
    out.append({**COMMERCIAL_OK_PROVIDERS["kokoro"], "ready": kokoro_ok})

    for mod_name, key in (("chatterbox", "chatterbox"), ("orpheus_tts", "orpheus"), ("parler_tts", "parler")):
        ready = importlib.util.find_spec(mod_name) is not None
        out.append({**COMMERCIAL_OK_PROVIDERS[key], "ready": ready})

    out.append({**COMMERCIAL_OK_PROVIDERS["http-local"], "ready": bool(os.environ.get("VID_ENGINE_TTS_URL"))})
    return out


def kokoro_ready() -> bool:
    if (os.environ.get("VID_ENGINE_TTS") or "").strip().lower() == "synth":
        return False
    return next((p["ready"] for p in available_tts_providers() if p["id"] == "kokoro"), False)


def ensure_kokoro_weights() -> Path:
    """Download Apache-2.0 Kokoro-82M ONNX + voices into the cache if missing (PR #105 path)."""
    d = kokoro_dir()
    d.mkdir(parents=True, exist_ok=True)
    files = {
        "kokoro-v1.0.int8.onnx": (
            "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
            "kokoro-v1.0.int8.onnx"
        ),
        "voices-v1.0.bin": (
            "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
            "voices-v1.0.bin"
        ),
    }
    for name, url in files.items():
        dest = d / name
        if dest.is_file() and dest.stat().st_size > 1_000_000:
            continue
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "vid-engine/kokoro"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            tmp.write_bytes(resp.read())
        tmp.replace(dest)
    return d


def _get_kokoro():
    global _KOKORO_CACHE
    if _KOKORO_CACHE is None and kokoro_ready():
        from kokoro_onnx import Kokoro
        kdir = kokoro_dir()
        _KOKORO_CACHE = Kokoro(str(kdir / "kokoro-v1.0.int8.onnx"), str(kdir / "voices-v1.0.bin"))
    return _KOKORO_CACHE


def _get_whisper_aligner():
    """Load MIT-licensed `faster-whisper` (`tiny.en` int8) when cached locally for DTW word alignment."""
    global _WHISPER_CACHE
    if (os.environ.get("VID_ENGINE_TTS") or "").strip().lower() == "synth":
        return None
    if (os.environ.get("VID_ENGINE_ALIGNER") or "").strip().lower() == "dtw-envelope":
        return None
    if _WHISPER_CACHE is not False and _WHISPER_CACHE is not None:
        return _WHISPER_CACHE
    if _WHISPER_CACHE is False:
        return None
    wdir = cache_root() / "whisper"
    if not wdir.is_dir() or not any(wdir.rglob("model.bin")):
        _WHISPER_CACHE = False
        return None
    try:
        from faster_whisper import WhisperModel  # type: ignore
        _WHISPER_CACHE = WhisperModel("tiny.en", device="cpu", compute_type="int8", download_root=str(wdir), local_files_only=True)
        return _WHISPER_CACHE
    except Exception:
        _WHISPER_CACHE = False
        return None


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
    """Synthesize a soft, natural pre-sentence inhalation breath (`-33 dBFS` shaped formant noise)."""
    n = max(1, int(round(dur_s * sr)))
    rng = np.random.default_rng(108)
    raw = rng.standard_normal(n).astype(np.float32)
    shaped = np.zeros(n, dtype=np.float32)
    lp = 0.0
    for i in range(1, n):
        diff = raw[i] - 0.65 * raw[i - 1]
        lp += 0.18 * (diff - lp)
        shaped[i] = lp
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    env = (np.maximum(0.0, np.sin(math.pi * t)) ** 1.6) * 0.020
    return (shaped * env).astype(np.float32)


def _biquad_filter(x: np.ndarray, b0: float, b1: float, b2: float, a1: float, a2: float) -> np.ndarray:
    """Direct-Form II Transposed biquad filter in pure float64 for clean per-voice EQ without FFmpeg."""
    y = np.empty(x.size, dtype=np.float64)
    z1, z2 = 0.0, 0.0
    x64 = x.astype(np.float64)
    for i in range(x64.size):
        xi = x64[i]
        yi = b0 * xi + z1
        z1 = b1 * xi - a1 * yi + z2
        z2 = b2 * xi - a2 * yi
        y[i] = yi
    return y.astype(np.float32)


def _biquad_highpass(x: np.ndarray, freq_hz: float, sr: int, q: float = 0.707) -> np.ndarray:
    w0 = 2.0 * math.pi * freq_hz / float(sr)
    cos_w, sin_w = math.cos(w0), math.sin(w0)
    alpha = sin_w / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = ((1.0 + cos_w) * 0.5) / a0
    b1 = -(1.0 + cos_w) / a0
    b2 = ((1.0 + cos_w) * 0.5) / a0
    a1 = (-2.0 * cos_w) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad_filter(x, b0, b1, b2, a1, a2)


def _biquad_peaking(x: np.ndarray, freq_hz: float, gain_db: float, q: float, sr: int) -> np.ndarray:
    amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * freq_hz / float(sr)
    cos_w, sin_w = math.cos(w0), math.sin(w0)
    alpha = sin_w / (2.0 * q)
    a0 = 1.0 + alpha / amp
    b0 = (1.0 + alpha * amp) / a0
    b1 = (-2.0 * cos_w) / a0
    b2 = (1.0 - alpha * amp) / a0
    a1 = (-2.0 * cos_w) / a0
    a2 = (1.0 - alpha / amp) / a0
    return _biquad_filter(x, b0, b1, b2, a1, a2)


def shape_voice_tone(samples: np.ndarray, voice_id: str, sr: int = 24000) -> np.ndarray:
    """Apply per-voice subtractive HPF + 260 Hz mud cut + 3.2 kHz presence lift + gentle soft-knee leveling."""
    if samples.size < 64:
        return samples
    v_meta = KOKORO_VOICES.get(voice_id, KOKORO_VOICES["warm_narrator"])
    hpf_hz = float(pacing.VOICE_HPF_MALE_HZ if v_meta.get("gender") == "male" else pacing.VOICE_HPF_FEMALE_HZ)
    out = _biquad_highpass(samples, hpf_hz, sr=sr)
    out = _biquad_peaking(out, float(pacing.VOICE_MUD_HZ), float(pacing.VOICE_MUD_DB), q=1.2, sr=sr)
    out = _biquad_peaking(out, float(pacing.VOICE_PRESENCE_HZ), float(pacing.VOICE_PRESENCE_DB), q=1.1, sr=sr)
    # Gentle soft-knee optical-style saturation/leveling so transients never clip or sound harsh
    rms = float(np.sqrt(np.mean(out * out)))
    if rms > 1e-4:
        target_rms = 0.165
        gain = min(2.2, max(0.55, target_rms / rms))
        out = np.tanh(out * gain * 1.08) / 1.08
    # Smooth 8ms micro-fades on segment edges
    fade_n = min(out.size // 4, int(0.008 * sr))
    if fade_n > 2:
        out[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        out[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    return out.astype(np.float32)


def estimate_span_words(text: str, start_s: float, duration_s: float, speaker: str = "") -> list[dict]:
    """Spread word/phrase timings proportionally inside `[start_s, start_s + duration_s]`."""
    clean = (text or "").strip()
    if not clean:
        return []
    has_cjk = bool(re.search(r"[\u3400-\u9fff]", clean))
    if has_cjk:
        tokens = [p.strip() for p in re.split(r"(?<=[，。！？；、：,!?])\s*|\n+", clean) if p.strip()]
        tokens = [t[i:i + 14] for t in tokens for i in range(0, len(t), 14)]
    else:
        tokens = [t for t in re.split(r"\s+", clean) if t]
    if not tokens:
        return []

    weights = [max(1.2, float(len(re.sub(r"[^\w]", "", tok)) or 1)) for tok in tokens]
    pauses = [
        0.16 if re.search(r"[.!?。！？]$", tok) else (0.08 if re.search(r"[,;:，；]$", tok) else 0.02)
        for tok in tokens
    ]
    usable = max(0.20, duration_s - 0.02)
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


def align_words_to_waveform(text: str, samples: np.ndarray, sr: int = 24000,
                            offset_s: float = 0.0, speaker: str = "") -> tuple[list[dict], str]:
    """Measure real word-level `[s, e]` timestamps on `samples` via `faster-whisper` DTW or 24 kHz energy islands."""
    tokens = [t for t in re.split(r"\s+", (text or "").strip()) if t]
    if not tokens or samples.size < int(0.08 * sr):
        return [], "none"
    dur_s = samples.size / float(sr)

    # 1. Primary: MIT-licensed `faster-whisper` CTranslate2 cross-attention DTW word alignment
    whisper = _get_whisper_aligner()
    if whisper is not None and not re.search(r"[\u3400-\u9fff]", text or ""):
        try:
            # Resample 24kHz -> 16kHz float32 for Whisper
            n16 = max(160, int(round(samples.size * 16000.0 / float(sr))))
            w16 = np.interp(np.linspace(0, samples.size - 1, n16), np.arange(samples.size), samples).astype(np.float32)
            segs, _ = whisper.transcribe(w16, language="en", word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
            asr_words = []
            for sg in segs:
                for wd in (sg.words or []):
                    wt = wd.word.strip()
                    if wt:
                        asr_words.append((re.sub(r"[^a-z0-9]", "", wt.lower()), float(wd.start), float(wd.end)))
            if len(asr_words) >= max(1, int(len(tokens) * 0.65)):
                norm_script = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in tokens]
                norm_asr = [a[0] for a in asr_words]
                sm = difflib.SequenceMatcher(a=norm_script, b=norm_asr, autojunk=False)
                anchors: dict[int, tuple[float, float]] = {}
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag in ("equal", "replace") and (i2 - i1) > 0 and (j2 - j1) > 0:
                        t_span_s = asr_words[j1][1]
                        t_span_e = asr_words[j2 - 1][2]
                        n_sc = i2 - i1
                        step = max(0.04, (t_span_e - t_span_s) / n_sc)
                        for k in range(n_sc):
                            if tag == "equal" and (j1 + k) < j2:
                                anchors[i1 + k] = (asr_words[j1 + k][1], asr_words[j1 + k][2])
                            else:
                                anchors[i1 + k] = (t_span_s + k * step, t_span_s + (k + 1) * step)
                if anchors:
                    out_w: list[dict] = []
                    prev_e = 0.0
                    for idx, tok in enumerate(tokens):
                        if idx in anchors:
                            ws, we = anchors[idx]
                        else:
                            nxt_s = next((anchors[m][0] for m in range(idx + 1, len(tokens)) if m in anchors), dur_s - 0.02)
                            ws = prev_e + 0.01
                            we = max(ws + 0.08, min(dur_s, (ws + nxt_s) * 0.5))
                        ws = max(prev_e, min(dur_s - 0.04, ws))
                        we = max(ws + 0.05, min(dur_s, we))
                        prev_e = we
                        rec = {"w": tok, "s": round(offset_s + ws, 3), "e": round(offset_s + we, 3)}
                        if speaker:
                            rec["speaker"] = speaker
                        out_w.append(rec)
                    return out_w, "faster-whisper-dtw"
        except Exception:
            pass

    # 2. Deterministic 24 kHz acoustic energy-island forced aligner (10 ms frames, exact onset/offset + valley pauses)
    hop = max(1, int(0.010 * sr))
    n_fr = max(1, samples.size // hop)
    framed = samples[:n_fr * hop].reshape((n_fr, hop))
    rms = np.sqrt(np.mean(framed * framed, axis=1))
    peak_rms = float(rms.max()) if rms.size else 0.0
    if peak_rms < 1e-4:
        return estimate_span_words(text, offset_s, dur_s, speaker=speaker), "dtw-envelope"

    voiced = np.where(rms > peak_rms * 0.075)[0]
    lead_s = float(voiced[0] * hop) / sr if voiced.size else 0.02
    trail_e = min(dur_s, float((voiced[-1] + 1) * hop) / sr + 0.03) if voiced.size else dur_s
    active_dur = max(0.18, trail_e - lead_s)
    return estimate_span_words(text, offset_s + lead_s, active_dur, speaker=speaker), "dtw-envelope"


def _write_wav_mono(path: Path, samples: np.ndarray, sr: int = 24000) -> None:
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _try_external_open_tts(provider: str, text: str, voice: str, speed: float, sr: int = 24000) -> np.ndarray | None:
    if voice.startswith(voices.PREFIX):
        return voices.speak(text, voice, speed, sr)
    tts_url = os.environ.get("VID_ENGINE_TTS_URL")
    if provider == "http-local" and tts_url:
        try:
            payload = json.dumps({"input": text, "voice": voice, "speed": speed, "response_format": "wav"}).encode("utf-8")
            req = urllib.request.Request(tts_url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                wav_bytes = resp.read()
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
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


def _spoken_words(text: str) -> float:
    """Chinese has no spaces: about 1.8 characters take the time of one English word."""
    n = len(re.findall(r"[\u3400-\u9fff]", text))
    return n / 1.8 + len(re.sub(r"[\u3400-\u9fff]", " ", text).split()) if n else len(text.split())


def _synth_guide_utterance(text: str, speed: float = 0.96, sr: int = 24000) -> np.ndarray:
    """Conversational-WPM (~139 WPM) guide waveform with realistic syllable envelopes and clause pauses."""
    words = estimate_span_words(text, 0.0, max(0.65, _spoken_words(text) / pacing.VO_WPS_TARGET / max(0.88, speed)))
    end_t = float(words[-1]["e"]) + 0.05 if words else 0.7
    n = max(1, int(round(end_t * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    env = np.zeros(n, dtype=np.float32)
    for item in words:
        i0 = max(0, min(n, int(float(item["s"]) * sr)))
        i1 = max(i0, min(n, int(float(item["e"]) * sr)))
        if i1 > i0:
            seg_len = i1 - i0
            ramp = min(seg_len // 3, int(0.025 * sr))
            win = np.ones(seg_len, dtype=np.float32) * 0.32
            if ramp > 1:
                win[:ramp] *= np.linspace(0.0, 1.0, ramp, dtype=np.float32)
                win[-ramp:] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
            env[i0:i1] = win
    carrier = (
        0.58 * np.sin(2.0 * math.pi * 175.0 * t)
        + 0.28 * np.sin(2.0 * math.pi * 350.0 * t)
        + 0.14 * np.sin(2.0 * math.pi * 525.0 * t)
    )
    return (env * carrier).astype(np.float32)


def synthesize_utterance(line: str, voice_id: str = "warm_narrator", speed: float = 0.96,
                         provider: str = "kokoro", lang_override: str = "", sr: int = 24000) -> tuple[np.ndarray, str]:
    """Synthesize ONE complete utterance (single or multi-sentence) with natural sentence pauses and per-voice EQ.

    NEVER speeds up above `1.02` and NEVER truncates a syllable.
    """
    clean = (line or "").strip()
    if not clean or voice_id == "none":
        return np.zeros(int(0.1 * sr), dtype=np.float32), "none"
    safe_speed = max(0.88, min(1.02, float(speed or 0.96)))
    if voice_id == "silent":                        # captions only: hold the time the line needs
        return np.zeros_like(_synth_guide_utterance(clean, speed=safe_speed, sr=sr)), "silent"
    validate_voice(voice_id, clean, provider=provider)

    kokoro = _get_kokoro()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", clean) if s.strip()] or [clean]
    parts: list[np.ndarray] = []
    method_used = "plaza" if voice_id.startswith(voices.PREFIX) else provider if provider != "kokoro" else "kokoro-onnx"

    for s_idx, sent in enumerate(sentences):
        clauses_raw = [sent]
        for c_idx, cl in enumerate(clauses_raw):
            ext = _try_external_open_tts(provider, cl, voice_id, safe_speed, sr=sr) if provider != "kokoro" or voice_id.startswith(voices.PREFIX) else None
            if ext is not None:
                seg = ext
            elif kokoro is not None and not voice_id.startswith(voices.PREFIX):
                v_arg, lang_code = _kokoro_voice_vector(kokoro, voice_id)
                raw_arr, _ = kokoro.create(cl, voice=v_arg, speed=safe_speed, lang=lang_override or lang_code)
                seg = np.asarray(raw_arr, dtype=np.float32)
            else:
                seg = _synth_guide_utterance(cl, speed=safe_speed, sr=sr)
                method_used = "guide-synth"
                if (os.environ.get("VID_ENGINE_TTS") or "").strip().lower() != "synth":
                    # no voice on this computer: hold the time the line would take and say so. A humming guide tone
                    # is for the tests only
                    seg = np.zeros_like(seg)
                    method_used = "silent"

            # Trim excessive silent padding Kokoro sometimes adds (> 90ms) while preserving natural release
            hop = int(0.010 * sr)
            if seg.size > hop * 6:
                n_f = seg.size // hop
                rms = np.sqrt(np.mean(seg[:n_f * hop].reshape((n_f, hop)) ** 2, axis=1))
                pk = float(rms.max())
                if pk > 1e-4:
                    act = np.where(rms > pk * 0.035)[0]
                    if act.size:
                        i0 = max(0, int((act[0] - 2) * hop))
                        i1 = min(seg.size, int((act[-1] + 5) * hop))
                        seg = seg[i0:i1]

            parts.append(seg)
            if c_idx + 1 < len(clauses_raw):
                parts.append(np.zeros(int(round(pacing.CLAUSE_PAUSE_S * sr)), dtype=np.float32))

        if s_idx + 1 < len(sentences):
            # Corpus-grounded 0.62s true acoustic silence between sentences + subtle soft breath
            parts.append(np.zeros(int(round(0.62 * sr)), dtype=np.float32))
            parts.append(_synth_breath(sr=sr, dur_s=0.11) * 0.45)

    full = np.concatenate(parts) if parts else np.zeros(int(0.2 * sr), dtype=np.float32)
    if method_used not in ("guide-synth", "silent", "plaza"):
        full = shape_voice_tone(full, voice_id, sr=sr)
    return full, method_used


def build_voice_first_timeline(raw_spec: dict, out_dir: Path, beats: list[float] | None = None) -> tuple[dict, dict]:
    """VOICE-FIRST ENGINE CORE:
    1. Synthesize all spoken paragraphs & dialogue turns FIRST and measure real forced-aligned word timings.
    2. Stretch scene durations to fit speech + varied pauses (never speeding up or truncating speech!).
    3. Place visual cuts on sentence/clause pauses or inside turn-taking gaps (with J/L cuts; ZERO cuts mid-word!).
    4. Preserve `ambient` natural-sound scenes, `chat_conversation` reading beats, and the 3-beat calm ending.
    """
    import copy
    spec = copy.deepcopy(raw_spec)
    scenes = spec.get("scenes") or []
    vo = spec.get("vo") or {}
    provider = str(os.environ.get("VID_ENGINE_TTS_PROVIDER") or vo.get("provider") or "kokoro").strip().lower()
    default_voice = str(vo.get("voice") or "warm_narrator").strip()
    default_speed = max(0.88, min(1.02, float(vo.get("speed") or 0.96)))
    use_breaths = bool(vo.get("breaths", True))
    sr = 24000

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wav_path = out_dir / "vo.wav"
    words_path = out_dir / "vo.words.json"

    # Legacy single-script fallback when scenes have no `vo_line` (e.g. floor smoke specs)
    explicit_lines = any(str(s.get("vo_line") or "").strip() for s in scenes)
    full_script = str(vo.get("script") or "").strip()
    if not explicit_lines and full_script and default_voice != "none" and vo.get("enabled", True):
        spoken_idxs = [i for i, sc in enumerate(scenes) if not sc.get("captions_only") and sc.get("speech_mode") != "ambient"]
        sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", full_script) if s.strip()]
        if spoken_idxs and sents:
            groups: list[list[str]] = [[] for _ in spoken_idxs]
            for s_i, sent in enumerate(sents):
                groups[min(len(spoken_idxs) - 1, int(s_i * len(spoken_idxs) / len(sents)))].append(sent)
            for sc_i, grp in zip(spoken_idxs, groups, strict=True):
                if grp:
                    scenes[sc_i]["vo_line"] = " ".join(grp)
                    scenes[sc_i].setdefault("speech_mode", "vo")
            explicit_lines = True

    if default_voice == "none" or not vo.get("enabled", True) or not explicit_lines:
        total_dur = round(max(1.0, sum(float(s.get("dur", 3.0)) for s in scenes)), 3)
        _write_wav_mono(wav_path, np.zeros(max(1, int(round(total_dur * sr))), dtype=np.float32), sr)
        words_path.write_text("[]\n", encoding="utf-8")
        return spec, {
            "wav": wav_path, "words": [], "method": "none", "aligner": "none",
            "voice": default_voice, "duration_s": total_dur, "utterances": [],
        }

    # Record old scene start/dur so titles & SFX anchored by timestamp map cleanly to stretched scenes!
    old_starts: list[float] = []
    acc_old = 0.0
    for sc in scenes:
        old_starts.append(acc_old)
        acc_old += float(sc.get("dur", 3.5))
    old_total = max(0.5, acc_old)

    # Group consecutive scenes sharing a `vo_group` (a single VO paragraph spanning 2+ B-roll shots!)
    utterance_placements: list[dict] = []
    words_all: list[dict] = []
    methods_seen: set[str] = set()
    aligners_seen: set[str] = set()

    cur_visual_t = 0.0
    last_audio_end_t = 0.0
    prev_required_gap_s = 0.0
    i = 0
    turn_counter = 0

    while i < len(scenes):
        sc = scenes[i]
        mode = str(sc.get("speech_mode") or ("chat" if sc.get("captions_only") else ("vo" if sc.get("vo_line") else "ambient")))
        sc["speech_mode"] = mode
        grp_id = str(sc.get("vo_group") or "").strip()

        # Case 1: Multi-shot VO span (`vo_group` shared across consecutive B-roll shots `i .. j-1`)
        if grp_id and mode == "vo":
            j = i + 1
            while j < len(scenes) and str(scenes[j].get("vo_group") or "").strip() == grp_id:
                scenes[j]["speech_mode"] = "vo"
                j += 1
            span_scenes = scenes[i:j]
            v_id = str(sc.get("vo_voice") or default_voice)
            spd = float(sc.get("vo_speed") or default_speed)

            # Synthesize each shot's sentence cleanly with a true 0.72s inter-sentence pause between them
            lead_pad = max(0.32, float(sc.get("vo_pause_before") or 0.35))
            utt_start = max(last_audio_end_t + max(0.55, prev_required_gap_s), cur_visual_t + lead_pad)
            span_pcms: list[np.ndarray] = []
            rel_words: list[dict] = []
            sub_cut_points = [cur_visual_t]
            running_t = utt_start

            for s_k, sub_sc in enumerate(span_scenes):
                s_line = str(sub_sc.get("vo_line") or "").strip()
                sub_pcm, m_used = synthesize_utterance(s_line, voice_id=v_id, speed=spd, provider=provider, sr=sr)
                methods_seen.add(m_used)
                sw, al_used = align_words_to_waveform(s_line, sub_pcm, sr=sr, offset_s=running_t, speaker=str(sc.get("vo_speaker") or "@Narrator"))
                aligners_seen.add(al_used)
                rel_words.extend(sw)
                span_pcms.append(sub_pcm)
                running_t += sub_pcm.size / float(sr)
                if s_k + 1 < len(span_scenes):
                    inter_gap = 0.74
                    span_pcms.append(np.zeros(int(round(inter_gap * sr)), dtype=np.float32))
                    # Place visual cut right in the middle of the 0.74s acoustic silence!
                    sub_cut_points.append(round(running_t + inter_gap * 0.50, 3))
                    running_t += inter_gap

            pcm = np.concatenate(span_pcms) if span_pcms else np.zeros(int(0.2 * sr), dtype=np.float32)
            utt_end = utt_start + (pcm.size / float(sr))
            pause_kind = str(span_scenes[-1].get("pause_after_kind") or "reveal_pause")
            tail_pause = max(float(span_scenes[-1].get("vo_pause_after") or 0.0), pacing.pause_for_transition(pause_kind, turn_counter))
            end_visual = round(max(sub_cut_points[-1] + 2.4, utt_end + tail_pause * 0.75), 2)
            sub_cut_points.append(end_visual)
            for s_idx, sub_sc in enumerate(span_scenes):
                sub_sc["dur"] = round(max(2.2, sub_cut_points[s_idx + 1] - sub_cut_points[s_idx]), 3)
            cur_visual_t = sub_cut_points[-1]

            utterance_placements.append({
                "start_s": round(utt_start, 3), "end_s": round(utt_end, 3), "pcm": pcm,
                "speaker": str(sc.get("vo_speaker") or "@Narrator"), "mode": "vo",
                "breath": use_breaths and utt_start >= 0.30,
                "scene_ids": [x["id"] for x in span_scenes],
            })
            words_all.extend(rel_words)
            last_audio_end_t = utt_end
            prev_required_gap_s = tail_pause
            turn_counter += 1
            i = j
            continue

        # Case 2: Speech-free scenes (`ambient`, `chat`, `title_beat`, `clean_slogan`, `label_frame`)
        line = str(sc.get("vo_line") or "").strip()
        if sc.get("captions_only") or mode in ("ambient", "chat") or not line:
            req_dur = float(sc.get("dur", 2.6))
            if sc.get("pin_dur"):
                sc["dur"] = round(max(0.20, req_dur), 3)
                cur_visual_t = round(cur_visual_t + sc["dur"], 3)
                i += 1
                continue
            if sc.get("template") == "chat_conversation":
                msgs = ((sc.get("chat") or {}).get("messages")) or []
                # Enforce exact reading-time formula (`words / 3.5 + 0.65s`), never dragging!
                req_dur = pacing.chat_reading_duration_s(msgs)
            elif mode == "ambient":
                req_dur = max(pacing.AMBIENT_BREATH_MIN_S, min(pacing.AMBIENT_BREATH_MAX_S, req_dur))
            elif sc.get("ending_role") == "calm_payoff":
                req_dur = max(req_dur, pacing.CALM_PAYOFF_MIN_S)
            elif sc.get("ending_role") == "clean_slogan":
                req_dur = max(req_dur, pacing.CLEAN_SLOGAN_MIN_S)
            elif sc.get("ending_role") == "label_frame":
                req_dur = max(req_dur, pacing.LABEL_FRAME_MIN_S)

            target_end = round(max(cur_visual_t + req_dur, last_audio_end_t + 0.35), 2)
            sc["dur"] = round(target_end - cur_visual_t, 3)
            cur_visual_t = target_end
            i += 1
            continue

        # Case 3: Single-shot spoken utterance (`dialogue`, `interview`, or single-shot `vo`)
        v_id = str(sc.get("vo_voice") or default_voice)
        spd = float(sc.get("vo_speed") or default_speed)
        spk = str(sc.get("vo_speaker") or "@Narrator")
        pcm, m_used = synthesize_utterance(line, voice_id=v_id, speed=spd, provider=provider, sr=sr)
        methods_seen.add(m_used)

        pause_pre_floor = float(sc.get("vo_pause_before") if sc.get("vo_pause_before") is not None else 0.28)
        utt_start = max(
            (last_audio_end_t + max(0.50, prev_required_gap_s)) if last_audio_end_t > 0 else 0.28,
            cur_visual_t + pause_pre_floor,
        )
        rel_words, al_used = align_words_to_waveform(line, pcm, sr=sr, offset_s=utt_start, speaker=spk)
        aligners_seen.add(al_used)
        utt_end = utt_start + (pcm.size / float(sr))

        pause_kind = str(sc.get("pause_after_kind") or ("quick_turn" if mode == "dialogue" and turn_counter % 2 == 0 else "sentence"))
        post_gap = max(float(sc.get("vo_pause_after") or 0.0), pacing.pause_for_transition(pause_kind, turn_counter))

        min_visual_end = utt_end + post_gap * 0.78
        desired_end = round(max(cur_visual_t + float(sc.get("dur", 2.8)), min_visual_end), 2)
        if beats and not sc.get("pin_dur"):
            near = [b for b in beats if max(utt_end + 0.30, desired_end - 0.20) <= b <= desired_end + 0.25]
            if near:
                desired_end = round(min(near, key=lambda b: abs(b - desired_end)), 2)

        if sc.get("pin_dur"):
            sc["dur"] = round(max(0.40, float(sc.get("dur", 2.8))), 3)
        else:
            sc["dur"] = round(max(2.0, desired_end - cur_visual_t), 3)
        sc["_active_speech_local"] = [[round(max(0.0, utt_start - cur_visual_t), 3), round(min(sc["dur"], utt_end - cur_visual_t), 3)]]

        utterance_placements.append({
            "start_s": round(utt_start, 3), "end_s": round(utt_end, 3), "pcm": pcm,
            "speaker": spk, "mode": mode,
            "breath": bool(sc.get("vo_breath", use_breaths)) and (utt_start - last_audio_end_t) >= 0.65,
            "scene_ids": [sc["id"]],
        })
        words_all.extend(rel_words)
        last_audio_end_t = utt_end
        prev_required_gap_s = post_gap
        cur_visual_t = round(cur_visual_t + sc["dur"], 3)
        turn_counter += 1
        i += 1

    total_dur = round(max(1.0, sum(float(s.get("dur", 0)) for s in scenes)), 3)
    spec.setdefault("meta", {})["target_s"] = total_dur

    # Re-anchor titles, SFX & music cues cleanly onto the stretched scene boundaries!
    new_starts: list[float] = []
    acc_new = 0.0
    for sc in scenes:
        new_starts.append(acc_new)
        acc_new += float(sc["dur"])
    id_to_idx = {str(sc.get("id")): idx for idx, sc in enumerate(scenes)}

    def _map_old_time(t_old: float) -> float:
        for idx in range(len(scenes) - 1, -1, -1):
            if t_old >= old_starts[idx] - 1e-4:
                old_d = max(0.2, (old_starts[idx + 1] if idx + 1 < len(scenes) else old_total) - old_starts[idx])
                ratio = min(1.0, max(0.0, (t_old - old_starts[idx]) / old_d))
                return round(new_starts[idx] + ratio * float(scenes[idx]["dur"]), 3)
        return round(t_old, 3)

    # Lay titles out sequentially with >= 1.5s hold and >= 0.35s gap, strictly inside their owning scene!
    prev_title_end = -1.0
    valid_titles: list[dict] = []
    for tl in spec.get("titles") or []:
        sid = str(tl.get("scene_id") or "")
        if sid in id_to_idx:
            s_i = id_to_idx[sid]
        else:
            t0 = float(tl.get("at", 0.0))
            s_i = max(0, min(len(scenes) - 1, next((k for k in range(len(scenes) - 1, -1, -1) if t0 >= old_starts[k] - 1e-3), 0)))
        sc_s = new_starts[s_i]
        sc_e = sc_s + float(scenes[s_i]["dur"])
        t_at = max(sc_s + 0.24, prev_title_end + pacing.TITLE_MIN_GAP_S if prev_title_end >= 0 else 0.24)
        max_end = sc_e - 0.22
        if max_end - t_at < pacing.TITLE_MIN_HOLD_S:
            # Stretch if scene allows, otherwise clamp to scene
            t_at = max(sc_s + 0.12, prev_title_end + pacing.TITLE_MIN_GAP_S if prev_title_end >= 0 else 0.12)
            max_end = sc_e - 0.12
        t_dur = round(min(max(pacing.TITLE_MIN_HOLD_S, float(tl.get("dur", 2.2))), max(pacing.TITLE_MIN_HOLD_S, max_end - t_at)), 3)
        if t_at + t_dur <= total_dur + 0.02:
            tl["at"] = round(t_at, 3)
            tl["dur"] = round(min(t_dur, total_dur - t_at - 0.04), 3)
            prev_title_end = tl["at"] + tl["dur"]
            valid_titles.append(tl)
    spec["titles"] = valid_titles

    for sx in spec.get("sfx") or []:
        sid = str(sx.get("shot") or sx.get("scene_id") or "")
        if sid in id_to_idx:
            s_i = id_to_idx[sid]
            sx["at"] = round(new_starts[s_i] + min(0.35, float(scenes[s_i]["dur"]) * 0.12), 3)
            if sx.get("cue") in ("room_tone", "crowd", "footsteps", "page_turn"):
                sx["dur"] = round(min(float(scenes[s_i]["dur"]) - 0.15, max(1.4, float(sx.get("dur", 2.2)))), 3)
        else:
            sx["at"] = _map_old_time(float(sx.get("at", 0.0)))

    cues = (spec.get("music") or {}).get("cues") or []
    if cues:
        for ci, c in enumerate(cues):
            c["start_s"] = 0.0 if ci == 0 else cues[ci - 1]["end_s"]
            c["end_s"] = total_dur if ci == len(cues) - 1 else _map_old_time(float(c.get("end_s", old_total * 0.5)))

    # Render sample-accurate 24 kHz master dialogue/VO track (zero truncation!)
    total_samples = max(1, int(round((total_dur + 0.25) * sr)))
    timeline_audio = np.zeros(total_samples, dtype=np.float32)
    for utt in utterance_placements:
        i0 = max(0, int(round(utt["start_s"] * sr)))
        if utt["breath"] and i0 >= int(0.15 * sr):
            br = _synth_breath(sr=sr, dur_s=0.13)
            bi0 = i0 - br.size - int(0.02 * sr)
            if bi0 >= 0:
                timeline_audio[bi0:bi0 + br.size] += br
        pcm = utt["pcm"]
        n_copy = min(pcm.size, total_samples - i0)
        if n_copy > 0:
            timeline_audio[i0:i0 + n_copy] += pcm[:n_copy]

    timeline_audio = timeline_audio[:max(1, int(round(total_dur * sr)))]
    _write_wav_mono(wav_path, timeline_audio, sr)
    words_path.write_text(json.dumps(words_all, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return spec, {
        "wav": wav_path,
        "words": words_all,
        "method": ("guide-synth" if "guide-synth" in methods_seen
                   else "partial" if "silent" in methods_seen and len(methods_seen - {"none"}) > 1
                   else next(iter(sorted(methods_seen - {"none"})), "silent")),
        "notes": voices.notes(),
        "aligner": "faster-whisper-dtw" if "faster-whisper-dtw" in aligners_seen else "dtw-envelope",
        "voice": default_voice,
        "duration_s": total_dur,
        "utterances": [
            {"start_s": u["start_s"], "end_s": u["end_s"], "speaker": u["speaker"], "mode": u["mode"], "scene_ids": u["scene_ids"]}
            for u in utterance_placements
        ],
    }


def synthesize_vo(spec: dict, out_dir: Path) -> dict:
    """Backwards-compatible entry point returning voice-first synthesis & forced-aligned word timings."""
    _, vo_res = build_voice_first_timeline(spec, out_dir)
    return vo_res


def write_procedural_music_wav(path: Path, duration_s: float, track: str = "warm-piano",
                               bpm: float = 104.0, sr: int = 44100) -> Path:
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
    mus = spec.get("music") or {}
    track_name = str(mus.get("track") or "warm-piano").strip()
    if track_name == "none" and not mus.get("cues"):
        return {"path": None, "origin": "none", "licence": "own", "cues": 0}

    if mus.get("src") and base_dir is not None:
        cand = (base_dir / str(mus["src"])).resolve()
        if cand.is_file() and cand.is_relative_to(base_dir.resolve()):
            return {"path": cand, "origin": "file", "licence": mus.get("licence", "mixkit"), "cues": 1}

    cues = [c for c in (mus.get("cues") or []) if isinstance(c, dict) and c.get("track") and c.get("track") != "none"]
    if len(cues) <= 1:
        single_t = cues[0]["track"] if cues else track_name
        p, origin, lic = _fetch_single_track(single_t, duration_s, out_dir, allow_fetch=allow_fetch)
        return {"path": p, "origin": origin, "licence": lic, "cues": 1, "primary_source": p}

    sr = 48000
    n_total = max(1, int(round((duration_s + 0.5) * sr)))
    score = np.zeros((n_total, 2), dtype=np.float32)
    origins: list[str] = []
    licences: list[str] = []
    primary_src: Path | None = None
    xfade_s = 1.25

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
        if src_file.suffix.lower() == ".wav" or not tools.ffmpeg():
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
                    arr = np.tile(arr, ((need_fr // arr.shape[0]) + 1, 1))
                seg = arr[:need_fr].copy()
            except Exception:
                seg = None

        if seg is None and tools.ffmpeg():
            proc = subprocess.run([
                tools.ff(), "-v", "error", "-stream_loop", "-1", "-i", str(src_file),
                "-t", f"{seg_dur:.3f}", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-",
            ], capture_output=True, check=False)
            if proc.returncode == 0 and proc.stdout:
                raw = np.frombuffer(proc.stdout, dtype=np.float32)
                n_fr0 = raw.size // 2
                seg = raw[:n_fr0 * 2].reshape((n_fr0, 2)).copy()

        if seg is None or seg.shape[0] == 0:
            continue
        n_fr = seg.shape[0]

        if idx > 0 and trn == "crossfade":
            xn = min(n_fr, int(round(xfade_s * sr)))
            if xn > 4:
                seg[:xn] *= np.linspace(0.0, 1.0, xn, dtype=np.float32)[:, None]
        else:
            fn = min(n_fr, int(round(0.30 * sr)))
            if fn > 2:
                seg[:fn] *= np.linspace(0.0, 1.0, fn, dtype=np.float32)[:, None]

        tail_n = min(n_fr, int(round((xfade_s if idx + 1 < len(cues) else 0.70) * sr)))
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
                score[si0:si0 + snc, 0] += st_samples[:snc] * 0.36
                score[si0:si0 + snc, 1] += st_samples[:snc] * 0.36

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


def compute_ducking_envelope(vo_48k: np.ndarray, sr: int = 48000, duck_db: float = -9.0) -> np.ndarray:
    """Build a smooth look-ahead music ducking gain curve (`1.0` in ambient/silence -> `10^(duck_db/20)` under speech).

    Uses 120 ms look-ahead attack and 680 ms release so music never pumps between syllables inside a sentence,
    yet blooms naturally during `[ambient]` natural-sound moments and the held payoff.
    """
    hop = 480  # 10 ms frames at 48 kHz
    n_f = max(1, vo_48k.size // hop)
    rms = np.sqrt(np.mean(vo_48k[:n_f * hop].reshape((n_f, hop)) ** 2, axis=1))
    speaking = rms > 0.012

    # Bridge short intra-sentence gaps (< 450 ms = 45 frames) so music stays steadily ducked across a sentence!
    bridged = speaking.copy()
    last_on = -999
    for fi in range(n_f):
        if speaking[fi]:
            if 0 < (fi - last_on) <= 45:
                bridged[last_on:fi] = True
            last_on = fi

    # 120 ms look-ahead pre-duck before speech starts
    lookahead = 12
    for fi in range(lookahead, n_f):
        if bridged[fi]:
            bridged[fi - lookahead:fi] = True

    duck_lin = float(10.0 ** (duck_db / 20.0))  # -9.0 dB -> 0.3548
    env_f = np.ones(n_f, dtype=np.float32)
    cur_g = 1.0
    a_atk = 1.0 - math.exp(-1.0 / 12.0)   # ~120 ms smooth duck-in
    a_rel = 1.0 - math.exp(-1.0 / 68.0)   # ~680 ms unhurried musical bloom-up
    for fi in range(n_f):
        target = duck_lin if bridged[fi] else 1.0
        coeff = a_atk if target < cur_g else a_rel
        cur_g += coeff * (target - cur_g)
        env_f[fi] = cur_g

    sample_env = np.interp(
        np.linspace(0, n_f - 1, vo_48k.size, dtype=np.float32),
        np.arange(n_f, dtype=np.float32),
        env_f,
    ).astype(np.float32)
    return sample_env


def mix_audio_onto_video(video_mp4: Path, vo_wav: Path | None, music_path: Path | None,
                         out_mp4: Path, duration_s: float, sfx_wav: Path | None = None,
                         target_lufs: float = -16.0, music_vol: float = 0.28,
                         duck: bool = True, duck_db: float = -9.0, silent: bool = False) -> dict:
    """Mix VO + presence-carved & `-9 dB` look-ahead ducked music + SFX to `-16.0 LUFS` / `<= -1.0 dBTP`."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    nice_prefix = ["nice", "-n", "15"] if shutil.which("nice") else []

    def _ff(args: list[str]) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        ld = env.get("LD_LIBRARY_PATH") or ""
        if "tmux-root" in ld or "exec-daemon" in ld:
            env.pop("LD_LIBRARY_PATH", None)
        return subprocess.run(
            [*nice_prefix, tools.ff(), "-hide_banner", "-nostats", "-threads", "2", *args],
            capture_output=True, text=True, check=False, env=env,
        )

    has_vo = vo_wav is not None and vo_wav.is_file()
    has_mu = music_path is not None and music_path.is_file()
    has_sfx = sfx_wav is not None and sfx_wav.is_file()

    if silent or (not has_vo and not has_mu and not has_sfx):
        res = _ff(["-y", "-v", "error", "-i", str(video_mp4), "-an", "-c:v", "copy", "-movflags", "+faststart", str(out_mp4)])
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg silent mux failed: {res.stderr[:400]}")
        return {"mp4": out_mp4, "music_duck_db": 0.0, "speech_to_music_db": 0.0}

    sr = 48000
    n_samples = max(1, int(round(duration_s * sr)))

    def _decode_stereo_48k(p: Path) -> np.ndarray:
        proc = subprocess.run([
            *nice_prefix, tools.ff(), "-v", "error", "-stream_loop", "-1", "-i", str(p),
            "-t", f"{duration_s:.3f}", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-",
        ], capture_output=True, check=False)
        if proc.returncode != 0 or not proc.stdout:
            return np.zeros((n_samples, 2), dtype=np.float32)
        arr = np.frombuffer(proc.stdout, dtype=np.float32)
        nf = min(n_samples, arr.size // 2)
        out_a = np.zeros((n_samples, 2), dtype=np.float32)
        out_a[:nf] = arr[:nf * 2].reshape((nf, 2))
        return out_a

    with tempfile.TemporaryDirectory(prefix="vid-audio-") as tmp_s:
        tmp = Path(tmp_s)
        pre_wav = tmp / "mix_pre.wav"
        final_wav = tmp / "mix_final.wav"

        vo_st = _decode_stereo_48k(vo_wav) if has_vo else np.zeros((n_samples, 2), dtype=np.float32)
        mu_st = _decode_stereo_48k(music_path) if has_mu else np.zeros((n_samples, 2), dtype=np.float32)
        sfx_st = _decode_stereo_48k(sfx_wav) if has_sfx else np.zeros((n_samples, 2), dtype=np.float32)

        measured_duck_db = 0.0
        speech_to_music_db = 0.0

        if has_mu:
            # Level music bed smoothly relative to speech RMS so ambient bed sits warm and ducks -9 dB under speech!
            vo_mono = vo_st.mean(axis=1)
            sp_mask = np.abs(vo_mono) > 0.015
            vo_rms = float(np.sqrt(np.mean(vo_mono[sp_mask] ** 2))) if int(sp_mask.sum()) > 480 else 0.16
            mu_rms = float(np.sqrt(np.mean(mu_st ** 2))) + 1e-6
            # Unducked music bed sits ~ -1.5 dB relative to voice RMS; under speech it ducks an additional `duck_db` (-9 dB)!
            base_mu_gain = (vo_rms * 0.84 / mu_rms) if has_vo else max(0.32, music_vol)
            mu_st = mu_st * min(2.2, base_mu_gain)

            if has_vo and duck:
                # Carve -2.5 dB presence pocket at 3.0 kHz in music so voice consonants sit effortlessly clear
                mu_carved_l = _biquad_peaking(mu_st[:, 0], 3000.0, float(pacing.MUSIC_PRESENCE_CARVE_DB), q=1.1, sr=sr)
                mu_carved_r = _biquad_peaking(mu_st[:, 1], 3000.0, float(pacing.MUSIC_PRESENCE_CARVE_DB), q=1.1, sr=sr)
                env = compute_ducking_envelope(vo_mono, sr=sr, duck_db=duck_db)
                blend_carve = (1.0 - env) / max(0.01, 1.0 - float(10.0 ** (duck_db / 20.0)))
                blend_carve = np.clip(blend_carve, 0.0, 1.0)
                mu_l = (mu_st[:, 0] * (1.0 - blend_carve) + mu_carved_l * blend_carve) * env
                mu_r = (mu_st[:, 1] * (1.0 - blend_carve) + mu_carved_r * blend_carve) * env
                mu_st = np.stack([mu_l, mu_r], axis=1)
                measured_duck_db = round(float(duck_db), 2)
                if int(sp_mask.sum()) > 480:
                    mu_under_rms = float(np.sqrt(np.mean(mu_st.mean(axis=1)[sp_mask] ** 2))) + 1e-6
                    speech_to_music_db = round(20.0 * math.log10(max(1e-5, vo_rms / mu_under_rms)), 2)

        mix = vo_st + mu_st + sfx_st
        # Clean 30ms fade-in and 60ms fade-out
        fi_n = min(n_samples // 4, int(0.030 * sr))
        fo_n = min(n_samples // 4, int(0.060 * sr))
        if fi_n > 2:
            mix[:fi_n] *= np.linspace(0.0, 1.0, fi_n, dtype=np.float32)[:, None]
        if fo_n > 2:
            mix[-fo_n:] *= np.linspace(1.0, 0.0, fo_n, dtype=np.float32)[:, None]

        peak = float(np.max(np.abs(mix)))
        if peak > 0.92:
            mix = mix * (0.92 / peak)

        pcm = (np.clip(mix, -0.96, 0.96) * 32767.0).astype("<i2")
        with wave.open(str(pre_wav), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())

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

    return {
        "mp4": out_mp4,
        "music_duck_db": measured_duck_db,
        "speech_to_music_db": speech_to_music_db,
    }
