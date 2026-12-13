"""vid_engine: governed HTML-to-video engine (HyperFrames + FFmpeg + Kokoro TTS + Mixkit music).

Spec JSON (`film.json`) in, deterministic MP4 (16:9, 9:16, 4:5), poster, contact sheet and QC report out.
Core modules hold no keys and call no LLM (Law 3); Studio intake and repair live in `intake.py` / `work.py`.
"""
from __future__ import annotations

VERSION = "0.1.0"
