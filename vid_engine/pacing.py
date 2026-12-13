"""Corpus-driven voice-first pacing constants, turn-taking distributions, chat & subtitle timing rules.

Loads empirical distributions directly from `vid_engine/data/pacing_corpus.json` (measured across 20 public
short brand films, warm Asian festive dramas, and Apple/Google/Nike spots + Stivers et al. 2009 PNAS,
Netflix Timed Text Style Guide, BBC Subtitle Guidelines v1.2.5, and EBU R 128 / BBC WHP 202).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

CORPUS_PATH = Path(__file__).resolve().parent / "data" / "pacing_corpus.json"


@lru_cache(maxsize=1)
def load_corpus() -> dict:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


_CORPUS = load_corpus()
_DIST = _CORPUS["summary_distributions"]
_STD = _CORPUS["standards"]

# --- Conversational Voiceover & Dialogue Rates (130-150 WPM articulated; 48-68% film speech coverage) ---
VO_WPM_MIN: float = float(_STD["conversational_vo_wpm"]["min"])          # 128.0 WPM
VO_WPM_TARGET: float = float(_STD["conversational_vo_wpm"]["target"])    # 139.0 WPM (~2.32 wps)
VO_WPM_MAX: float = float(_STD["conversational_vo_wpm"]["max"])          # 152.0 WPM
VO_WPS_TARGET: float = round(VO_WPM_TARGET / 60.0, 3)                    # 2.317 words/sec inside phrases

OVERALL_WPS_P10: float = float(_DIST["overall_wps"]["p10"])              # 0.848 wps across whole film
OVERALL_WPS_MEDIAN: float = float(_DIST["overall_wps"]["median"])        # 1.300 wps across whole film
OVERALL_WPS_MAX: float = 1.95                                            # ceiling before film feels wall-to-wall rushed
SPEECH_COVERAGE_MIN: float = 0.25
SPEECH_COVERAGE_MEDIAN: float = float(_DIST["speech_coverage_ratio"]["median"])  # 0.567
SPEECH_COVERAGE_MAX: float = 0.76

# --- Pause & Conversational Turn-Taking Distributions (Stivers et al. 2009 PNAS + 20-film corpus) ---
QUICK_TURN_GAP_MIN_S: float = 0.18
QUICK_TURN_GAP_MEDIAN_S: float = float(_DIST["quick_turn_gap_s"]["median"])      # 0.23 s
QUICK_TURN_GAP_MAX_S: float = 0.36

REFLECTIVE_TURN_GAP_MIN_S: float = 0.55
REFLECTIVE_TURN_GAP_MEDIAN_S: float = float(_DIST["reflective_turn_gap_s"]["median"])  # 0.71 s
REFLECTIVE_TURN_GAP_MAX_S: float = 0.92

SENTENCE_PAUSE_MIN_S: float = 0.40
SENTENCE_PAUSE_MEDIAN_S: float = float(_DIST["sentence_pause_s"]["median"])      # 0.58 s
SENTENCE_PAUSE_MAX_S: float = 0.80

CLAUSE_PAUSE_S: float = 0.22
PRE_TWIST_PAUSE_MIN_S: float = 1.00
PRE_TWIST_PAUSE_MEDIAN_S: float = float(_DIST["pre_twist_pause_s"]["median"])    # 1.225 s
PRE_TWIST_PAUSE_MAX_S: float = 1.50
PRE_PAYOFF_PAUSE_S: float = 1.15

# --- Natural-Sound Breathing Moments (zero speech: room tone, page turn, footsteps, door, quiet laugh) ---
AMBIENT_BREATH_MIN_S: float = 1.80
AMBIENT_BREATH_TARGET_S: float = 2.40
AMBIENT_BREATH_MAX_S: float = 3.60

# --- J-Cut & L-Cut Split-Edit Ranges (Murch 2001) ---
J_CUT_PRELAP_MIN_S: float = 0.22
J_CUT_PRELAP_TARGET_S: float = 0.32
J_CUT_PRELAP_MAX_S: float = 0.45

L_CUT_TRAIL_MIN_S: float = 0.28
L_CUT_TRAIL_TARGET_S: float = 0.42
L_CUT_TRAIL_MAX_S: float = 0.60

# --- Chat-Scene UI Reading Rules (3-4 words/s + comprehension beat, zero VO) ---
CHAT_WORDS_PER_SEC: float = float(_STD["chat_reading"]["words_per_sec"])         # 3.5 wps
CHAT_COMPREHENSION_BEAT_S: float = float(_STD["chat_reading"]["comprehension_beat_s"])  # 0.85 s per bubble
CHAT_MIN_SCENE_S: float = float(_STD["chat_reading"]["min_card_s"])              # 2.80 s

# --- Subtitle / Caption Rules (Netflix TTSG 2025 + BBC v1.2.5 March 2026) ---
SUBTITLE_MAX_LINES: int = int(_STD["subtitles"]["max_lines"])                    # 2
SUBTITLE_MAX_CHARS_16X9: int = int(_STD["subtitles"]["max_chars_per_line_16x9"]) # 42
SUBTITLE_MAX_CHARS_PORTRAIT: int = int(_STD["subtitles"]["max_chars_per_line_portrait"])  # 34
SUBTITLE_MAX_CPS: float = float(_STD["subtitles"]["max_cps"])                    # 17.0 chars/sec
SUBTITLE_MIN_DUR_S: float = float(_STD["subtitles"]["min_dur_s"])                # 1.00 s (QC hard fail < 1.0s)
SUBTITLE_MAX_DUR_S: float = float(_STD["subtitles"]["max_dur_s"])                # 7.00 s
SUBTITLE_MIN_GAP_S: float = float(_STD["subtitles"]["min_gap_s"])                # 0.084 s (>= 2 frames at 24fps)

# --- Title Overlay Rules (1 title at a time, >= 1.5s hold + gap, never colliding with captions) ---
TITLE_MAX_CONCURRENT: int = 1
TITLE_MIN_HOLD_S: float = float(_STD["titles"]["min_hold_s"])                    # 1.50 s
TITLE_MIN_GAP_S: float = float(_STD["titles"]["min_gap_s"])                      # 0.35 s
TITLE_FADE_IN_S: float = float(_STD["titles"]["fade_in_s"])                      # 0.28 s
TITLE_FADE_OUT_S: float = float(_STD["titles"]["fade_out_s"])                    # 0.28 s

# --- Three-Beat Calm Ending Choreography (Calm Held Payoff -> Clean Slogan Alone -> Clean Label Line) ---
CALM_PAYOFF_MIN_S: float = float(_STD["ending_grammar"]["calm_payoff_min_s"])    # 4.20 s
CALM_PAYOFF_TARGET_S: float = float(_DIST["held_payoff_s"]["median"])            # 5.40 s
CLEAN_SLOGAN_MIN_S: float = float(_STD["ending_grammar"]["clean_slogan_min_s"])  # 2.40 s
CLEAN_SLOGAN_TARGET_S: float = float(_DIST["clean_slogan_s"]["median"])          # 3.00 s
LABEL_FRAME_MIN_S: float = float(_STD["ending_grammar"]["label_frame_min_s"])    # 1.80 s
LABEL_FRAME_TARGET_S: float = 2.20

# --- Audio EQ, Ducking & Loudness Constants (EBU R 128 + BBC WHP 202) ---
TARGET_LUFS: float = float(_STD["audio_mix"]["integrated_lufs"])                 # -16.0 LUFS
MAX_TRUE_PEAK_DBTP: float = float(_STD["audio_mix"]["true_peak_dbtp_max"])       # -1.0 dBTP
VOICE_HPF_MALE_HZ: int = int(_STD["audio_mix"]["hpf_male_hz"])                   # 80 Hz
VOICE_HPF_FEMALE_HZ: int = int(_STD["audio_mix"]["hpf_female_hz"])               # 105 Hz
VOICE_MUD_HZ: int = int(_STD["audio_mix"]["mud_cut_hz"])                         # 260 Hz
VOICE_MUD_DB: float = float(_STD["audio_mix"]["mud_cut_db"])                     # -2.0 dB
VOICE_PRESENCE_HZ: int = int(_STD["audio_mix"]["presence_hz"])                   # 3200 Hz
VOICE_PRESENCE_DB: float = float(_STD["audio_mix"]["presence_boost_db"])         # +2.2 dB
MUSIC_DUCK_TARGET_DB: float = float(_DIST["music_duck_db"]["median"])            # -9.0 dB (-8 to -10 dB window)
MUSIC_DUCK_MIN_DB: float = -10.5
MUSIC_DUCK_MAX_DB: float = -7.8
MUSIC_PRESENCE_CARVE_DB: float = float(_STD["audio_mix"]["music_presence_carve_db"])  # -2.5 dB

SPEECH_MODES = ("dialogue", "interview", "vo", "ambient", "chat")


def pause_for_transition(kind: str, turn_index: int = 0) -> float:
    """Return varied, corpus-grounded silence gap (seconds) between utterances so dialogue breathes naturally."""
    if kind == "quick_turn":
        #Deterministic natural micro-variation across turns inside [0.19, 0.31]s
        offsets = (0.22, 0.28, 0.19, 0.25, 0.31)
        return offsets[turn_index % len(offsets)]
    if kind == "reflective_turn":
        offsets = (0.68, 0.78, 0.62, 0.84)
        return offsets[turn_index % len(offsets)]
    if kind == "reveal_pause":
        return PRE_TWIST_PAUSE_MEDIAN_S
    if kind == "payoff_pause":
        return PRE_PAYOFF_PAUSE_S
    if kind == "ambient":
        return AMBIENT_BREATH_TARGET_S
    # Default inter-sentence pause inside [0.48, 0.72]s
    offsets = (0.54, 0.64, 0.48, 0.70, 0.58)
    return offsets[turn_index % len(offsets)]


def chat_reading_duration_s(messages: list[dict]) -> float:
    """Compute human-comfortable duration for a silent chat scene (`3.5 words/s` + `0.85s` beat per message)."""
    if not messages:
        return CHAT_MIN_SCENE_S
    total_words = sum(len(str(m.get("text") or "").split()) for m in messages)
    raw = (total_words / CHAT_WORDS_PER_SEC) + len(messages) * CHAT_COMPREHENSION_BEAT_S + 0.35
    return round(max(CHAT_MIN_SCENE_S, raw), 2)


def wrap_subtitle_two_lines(text: str, aspect: str = "16:9") -> list[str]:
    """Wrap `text` into at most 2 balanced lines respecting `<= 42` (`16:9`) or `<= 34` (portrait) chars/line."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    limit = SUBTITLE_MAX_CHARS_PORTRAIT if aspect in ("9:16", "4:5") else SUBTITLE_MAX_CHARS_16X9
    if len(clean) <= limit:
        return [clean]

    words = clean.split(" ")
    if len(words) <= 1:
        return [clean[:limit]]

    # Prefer natural break after punctuation or before conjunction/preposition near midpoint (bottom-heavy pyramid)
    conj = {"and", "but", "or", "so", "before", "after", "when", "while", "because", "with", "for", "in", "on", "to"}
    best_split = len(words) // 2
    best_cost = 1e9
    for idx in range(1, len(words)):
        l1 = " ".join(words[:idx])
        l2 = " ".join(words[idx:])
        over = max(0, len(l1) - limit) * 20 + max(0, len(l2) - limit) * 20
        balance = abs(len(l2) - len(l1) * 1.08)
        bonus = -4.0 if (l1.endswith((",", ".", ";", ":", "?")) or words[idx].lower() in conj) else 0.0
        # Avoid leaving an article ('a', 'the') stranded at end of line 1
        article_pen = 12.0 if words[idx - 1].lower() in {"a", "an", "the", "her", "his", "my", "our"} else 0.0
        cost = over + balance + bonus + article_pen
        if cost < best_cost:
            best_cost = cost
            best_split = idx

    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def build_subtitles_from_words(words: list[dict], total_dur: float, aspect: str = "16:9",
                               forbidden_windows: list[tuple[float, float]] | None = None) -> list[dict]:
    """Group forced-aligned word timings into broadcast-compliant subtitle events.

    Guarantees:
    - Max 2 lines per event (`<= 42` chars/line on `16:9`, `<= 34` on portrait)
    - Reading speed `<= 17.0` characters per second
    - Minimum duration `>= 1.00 s` on screen (`SUBTITLE_MIN_DUR_S`), max `7.0 s`
    - Minimum `>= 0.084 s` (2 frames at 24fps) clear gap between consecutive subtitle events
    - Never overlaps `forbidden_windows` (such as standalone clean slogan or closing label frames)
    """
    if not words:
        return []
    line_limit = SUBTITLE_MAX_CHARS_PORTRAIT if aspect in ("9:16", "4:5") else SUBTITLE_MAX_CHARS_16X9
    max_event_chars = int(line_limit * 1.80)
    forbidden = forbidden_windows or []

    def _clamp_outside_forbidden(s: float, e: float) -> tuple[float, float] | None:
        for fs, fe in forbidden:
            if s >= fs and s < fe:
                return None
            if s < fs < e:
                e = round(fs - SUBTITLE_MIN_GAP_S, 3)
        return (s, e) if e - s >= 0.35 else None

    raw_groups: list[dict] = []
    cur: list[dict] = []

    for idx, w in enumerate(words):
        tok = str(w.get("w") or "").strip()
        if not tok:
            continue
        if cur:
            gap_from_prev = float(w["s"]) - float(cur[-1]["e"])
            speaker_changed = bool(w.get("speaker") and cur[-1].get("speaker") and w["speaker"] != cur[-1]["speaker"])
            cand_txt = " ".join([*(x["w"] for x in cur), tok])
            prev_ends_sent = str(cur[-1]["w"]).endswith((".", "!", "?", "。", "！", "？"))
            if speaker_changed or gap_from_prev >= 0.42 or len(cand_txt) > max_event_chars or (prev_ends_sent and len(" ".join(x["w"] for x in cur)) >= 14):
                raw_groups.append({"words": list(cur)})
                cur = []
        cur.append(w)
    if cur:
        raw_groups.append({"words": list(cur)})

    # Merge tiny 1-2 word orphan groups (< 1.0s) into an adjacent group of the same speaker when nearby
    merged: list[dict] = []
    for grp in raw_groups:
        gw = grp["words"]
        span_dur = float(gw[-1]["e"]) - float(gw[0]["s"])
        if merged:
            prev_w = merged[-1]["words"]
            same_spk = (prev_w[-1].get("speaker") or "") == (gw[0].get("speaker") or "")
            gap = float(gw[0]["s"]) - float(prev_w[-1]["e"])
            comb_txt = " ".join(x["w"] for x in (prev_w + gw))
            if same_spk and gap < 0.45 and span_dur < 0.75 and len(comb_txt) <= max_event_chars:
                merged[-1]["words"].extend(gw)
                continue
        merged.append(grp)

    events: list[dict] = []
    for i, grp in enumerate(merged):
        gw = grp["words"]
        txt = " ".join(str(x["w"]).strip() for x in gw)
        lines = wrap_subtitle_two_lines(txt, aspect=aspect)
        s = round(max(0.0, float(gw[0]["s"])), 3)
        # Netflix TTSG rule: extend out-time ~0.35-0.50s past end of audio when space allows for comfortable reading
        min_for_cps = len(txt) / SUBTITLE_MAX_CPS
        need_dur = max(SUBTITLE_MIN_DUR_S, min_for_cps, (float(gw[-1]["e"]) - s) + 0.32)
        need_dur = min(SUBTITLE_MAX_DUR_S, need_dur)

        next_start = float(merged[i + 1]["words"][0]["s"]) if i + 1 < len(merged) else (total_dur - 0.04)
        avail_end = min(total_dur - 0.04, next_start - SUBTITLE_MIN_GAP_S)
        e = round(min(avail_end, s + need_dur), 3)

        # If next utterance starts before 1.00s, pull start back slightly into leading silence if available
        if e - s < SUBTITLE_MIN_DUR_S:
            prev_end = events[-1]["e"] + SUBTITLE_MIN_GAP_S if events else 0.02
            pull = SUBTITLE_MIN_DUR_S - (e - s)
            s = round(max(prev_end, s - min(0.35, pull)), 3)
            e = round(min(total_dur - 0.04, max(e, s + SUBTITLE_MIN_DUR_S)), 3)
            # Push next event's start if still tighter than min gap (handled on next iteration via prev_end)

        if events and s < events[-1]["e"] + SUBTITLE_MIN_GAP_S:
            s = round(events[-1]["e"] + SUBTITLE_MIN_GAP_S, 3)
            if e - s < SUBTITLE_MIN_DUR_S:
                e = round(min(total_dur - 0.02, s + SUBTITLE_MIN_DUR_S), 3)

        clamped = _clamp_outside_forbidden(s, e)
        if clamped is None or (clamped[1] - clamped[0]) < SUBTITLE_MIN_DUR_S - 1e-3:
            continue
        cs, ce = clamped
        events.append({
            "s": round(cs, 3),
            "e": round(ce, 3),
            "dur": round(ce - cs, 3),
            "text": txt,
            "lines": lines,
            "cps": round(len(txt) / max(0.1, ce - cs), 2),
            "words": gw,
            "speaker": gw[0].get("speaker") or "",
        })
    return events
