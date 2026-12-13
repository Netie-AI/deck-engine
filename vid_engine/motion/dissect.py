"""Dissect a reference reel: download, shots, onsets, sample frames. Never commits footage."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import onsets


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def download_reel(url: str, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        raise RuntimeError("yt-dlp is required to download a public reel")
    _run([
        ytdlp, "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(dest), url,
    ])
    if not dest.is_file():
        alt = dest.with_suffix(".mp4")
        if alt.is_file():
            return alt
        raise RuntimeError(f"yt-dlp did not write {dest}")
    return dest


def probe(path: Path) -> dict:
    proc = _run([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    return json.loads(proc.stdout or "{}")


def scene_cuts(path: Path, threshold: float = 0.28) -> list[float]:
    proc = _run([
        "ffmpeg", "-v", "info", "-i", str(path),
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ])
    times: list[float] = []
    blob = (proc.stderr or "") + (proc.stdout or "")
    for line in blob.splitlines():
        if "pts_time:" in line:
            try:
                part = line.split("pts_time:")[1].split()[0]
                times.append(round(float(part), 3))
            except (IndexError, ValueError):
                continue
    return times


def sample_frames(path: Path, out_dir: Path, every_s: float = 0.25, width: int = 480) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / "f%04d.jpg"
    fps = 1.0 / max(0.08, every_s)
    _run([
        "ffmpeg", "-y", "-v", "error", "-i", str(path),
        "-vf", f"fps={fps:.4f},scale={width}:-2",
        str(dest),
    ])
    return sorted(out_dir.glob("f*.jpg"))


def dissect(src: str | Path, out_dir: Path, url: str | None = None) -> dict:
    """Write shots, onsets, probe and sampled frames for a local mp4 or a public URL."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    src_s = str(src)
    if src_s.startswith("http://") or src_s.startswith("https://"):
        url = src_s
        mp4 = download_reel(src_s, out_dir / "reel.mp4")
    else:
        mp4 = Path(src)
        if not mp4.is_file():
            raise FileNotFoundError(mp4)
        dest = out_dir / "reel.mp4"
        if mp4.resolve() != dest.resolve():
            shutil.copy2(mp4, dest)
            mp4 = dest
    info = probe(mp4)
    fmt = info.get("format") or {}
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    dur = float(fmt.get("duration") or v.get("duration") or 0.0)
    cuts = scene_cuts(mp4)
    onset_info = onsets.detect_onsets(mp4, duration_s=dur)
    frames = sample_frames(mp4, out_dir / "frames")
    shots = [0.0, *cuts, round(dur, 3)]
    lengths = [round(shots[i + 1] - shots[i], 3) for i in range(len(shots) - 1)]
    report = {
        "src": str(mp4),
        "url": url or "",
        "duration_s": round(dur, 3),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "fps": v.get("r_frame_rate") or "",
        "vcodec": v.get("codec_name") or "",
        "acodec": a.get("codec_name") or "",
        "size_mb": round(mp4.stat().st_size / 1_000_000.0, 2),
        "ffmpeg_scene_cuts": cuts,
        "shot_starts": shots,
        "pacing_s": lengths,
        "n_shots_scene": len(lengths),
        "onsets": onset_info,
        "n_frames": len(frames),
        "note": (
            "ffmpeg scene cuts miss morphs. Combine these with a 0.25s frame read "
            "and word timestamps from faster-whisper before writing a recipe."
        ),
    }
    (out_dir / "dissect.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
