"""On-camera lip-sync policy, pre-synced clip hook, GPU model adapters, and mouth-visibility QC inspector.

Policy (enforced by default and by QC `lip_sync_integrity`):
1. `viseme-articulator` (2D pixel mouth warp) is PERMANENTLY DISABLED and NEVER shipped -- 2D jaw warping
   on stock faces looks uncanny and stiff.
2. `wav2lip` / `wav2lip-gan` is BANNED due to its LRS2 non-commercial dataset restriction.
3. Shippable lip-sync sources (`SHIPPABLE_SYNC_MODES`):
   - `native-synced`: pre-synced talking clips dropped in per shot (e.g. generated natively with dialogue in
     Google Veo / Flow or recorded studio sync sound; supports keeping embedded clip audio or pre-aligned track).
   - `latentsync`:    `bytedance/LatentSync` (Apache-2.0, real GPU diffusion lip-sync via `LATENTSYNC_CMD`).
   - `musetalk`:      `TMElyralab/MuseTalk` (MIT code, real GPU latent lip-sync via `MUSETALK_CMD`).
4. When no real GPU lip-sync model or `native-synced` clip is supplied, dialogue MUST be staged in authentic
   documentary grammar so mouths are not readable (over-the-shoulder from behind the speaker, listener reaction
   with still/unreadable mouth, expressive hands on work, or wide/silhouette shots). QC fails ANY visible
   speaking mouth that lacks real sync (`SHIPPABLE_SYNC_MODES`).
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from . import tools

BANNED_LIPSYNC_MODELS = {"wav2lip", "wav2lip-gan", "sad-lrs2", "viseme-articulator"}
SHIPPABLE_SYNC_MODES = {"native-synced", "latentsync", "musetalk"}

COMMERCIAL_OK_LIPSYNC = {
    "native-synced": {
        "id": "native-synced",
        "licence": "client-provided/own",
        "label": "Pre-Synced Native Dialogue Clip (Veo/Flow/Studio A-Roll)",
    },
    "latentsync": {
        "id": "latentsync",
        "licence": "Apache-2.0",
        "label": "LatentSync Diffusion Lip-Sync (GPU via LATENTSYNC_CMD)",
    },
    "musetalk": {
        "id": "musetalk",
        "licence": "MIT",
        "label": "MuseTalk Latent Lip-Sync (GPU via MUSETALK_CMD)",
    },
}
_YUNET_CACHE: dict[tuple[int, int], object] = {}


def gpu_lipsync_available() -> str | None:
    """Return `'latentsync'` or `'musetalk'` only when a real GPU command is configured in the environment."""
    if (os.environ.get("LATENTSYNC_CMD") or "").strip():
        return "latentsync"
    if (os.environ.get("MUSETALK_CMD") or "").strip():
        return "musetalk"
    return None


def validate_lipsync_model(model_name: str) -> None:
    low = (model_name or "").strip().lower()
    if not low or low == "none":
        return
    if low == "viseme-articulator":
        raise ValueError(
            "lipsync model 'viseme-articulator' (2D pixel mouth warp) is disabled and never shipped; "
            "use pre-synced clips ('native-synced'), GPU 'latentsync'/'musetalk', or mouth-free OTS/hands staging"
        )
    if any(b in low for b in BANNED_LIPSYNC_MODELS):
        raise ValueError(
            f"lipsync model {model_name!r} is prohibited for commercial use (LRS2 non-commercial licence); "
            "use 'native-synced', 'latentsync' (Apache-2.0), or 'musetalk' (MIT)"
        )
    if low not in SHIPPABLE_SYNC_MODES:
        raise ValueError(f"unknown lipsync mode {model_name!r}; expected one of {sorted(SHIPPABLE_SYNC_MODES)}")


def _yunet_onnx_path() -> Path | None:
    base = Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))
    p = base / "models" / "face_detection_yunet_2023mar.onnx"
    return p if p.is_file() else None


def detect_face_and_mouth_rgb(rgb: np.ndarray, allow_synthetic_fallback: bool = True) -> dict | None:
    """Detect primary face & mouth box `(mx, my, mw, mh)` in an RGB uint8 frame."""
    h, w = rgb.shape[:2]
    yunet = _yunet_onnx_path()
    if yunet is not None:
        try:
            os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
            import cv2  # type: ignore
            if hasattr(cv2, "setLogLevel"):
                cv2.setLogLevel(0)
            bgr = rgb[:, :, ::-1].copy()
            scale = min(1.0, 640.0 / max(w, h))
            sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
            small = cv2.resize(bgr, (sw, sh)) if scale < 1.0 else bgr
            det = _YUNET_CACHE.get((sw, sh))
            if det is None:
                det = cv2.FaceDetectorYN.create(str(yunet), "", (sw, sh), 0.76, 0.3, 5000)
                _YUNET_CACHE[(sw, sh)] = det
            _, faces = det.detect(small)
            if faces is not None and len(faces) > 0:
                best = max(faces, key=lambda r: float(r[2] * r[3]) * float(r[14]))
                inv = 1.0 / scale
                fx, fy, fw, fh = [float(v) * inv for v in best[:4]]
                rx_m, ry_m = float(best[10]) * inv, float(best[11]) * inv
                lx_m, ly_m = float(best[12]) * inv, float(best[13]) * inv
                mcx = 0.5 * (rx_m + lx_m)
                mcy = 0.5 * (ry_m + ly_m)
                mw = max(fw * 0.38, abs(lx_m - rx_m) * 1.45, 16.0)
                mh = max(fh * 0.24, mw * 0.62, 12.0)
                return {
                    "face_box": [fx, fy, fw, fh],
                    "mouth_box": [mcx - mw * 0.5, mcy - mh * 0.45, mw, mh],
                    "face_cx": fx + fw * 0.5,
                    "confidence": float(best[14]),
                    "detector": "yunet-onnx",
                }
            if not allow_synthetic_fallback and max(w, h) >= 360:
                return None
        except Exception:
            pass

    np_scale = min(1.0, 320.0 / max(w, h))
    if np_scale < 1.0:
        nw, nh = max(32, int(round(w * np_scale))), max(32, int(round(h * np_scale)))
        small_rgb = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
    else:
        nw, nh = w, h
        small_rgb = rgb.astype(np.float32)

    r, g, b = small_rgb[..., 0], small_rgb[..., 1], small_rgb[..., 2]
    y_l = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    skin = (cb >= 80.0) & (cb <= 127.0) & (cr >= 135.0) & (cr <= 175.0) & (y_l >= 45.0) & (y_l <= 235.0)

    band = np.zeros_like(skin)
    band[int(nh * 0.08):int(nh * 0.78), int(nw * 0.08):int(nw * 0.92)] = True
    smask = skin & band
    frac = float(smask.mean())
    if not (0.025 <= frac <= 0.48):
        return None

    ys, xs = np.where(smask)
    fy0, fy1 = float(np.percentile(ys, 5)), float(np.percentile(ys, 95))
    fx0, fx1 = float(np.percentile(xs, 10)), float(np.percentile(xs, 90))
    fw, fh = fx1 - fx0, fy1 - fy0
    if fw < nw * 0.08 or fh < nh * 0.12 or (fw / max(1.0, fh)) > 1.35 or (fh / max(1.0, fw)) > 2.4:
        return None

    roi_y = y_l[int(fy0):int(fy1), int(fx0):int(fx1)]
    if roi_y.shape[0] < 16 or roi_y.shape[1] < 12:
        return None
    gy = np.abs(np.diff(roi_y, axis=0))
    eye_band = float(gy[int(roi_y.shape[0] * 0.20):int(roi_y.shape[0] * 0.48)].mean())
    mouth_band = float(gy[int(roi_y.shape[0] * 0.62):int(roi_y.shape[0] * 0.88)].mean())
    cheek_band = float(gy[int(roi_y.shape[0] * 0.48):int(roi_y.shape[0] * 0.60)].mean()) + 1e-4
    if eye_band < 1.8 or mouth_band < 1.6 or (mouth_band / cheek_band) < 1.05:
        return None

    inv_np = 1.0 / np_scale
    fx0, fy0, fw, fh = fx0 * inv_np, fy0 * inv_np, fw * inv_np, fh * inv_np
    mcx = fx0 + fw * 0.5
    mcy = fy0 + fh * 0.74
    mw, mh = fw * 0.42, fh * 0.22
    return {
        "face_box": [fx0, fy0, fw, fh],
        "mouth_box": [mcx - mw * 0.5, mcy - mh * 0.5, mw, mh],
        "face_cx": mcx,
        "confidence": 0.65,
        "detector": "numpy-ycbcr",
    }


def inspect_frames_mouth_activity(frames_rgb: list[np.ndarray], allow_synthetic_fallback: bool = True) -> dict:
    """Inspect RGB frames and return `{face_detected, mouth_speaking, mouth_motion, mouth_series}`."""
    if len(frames_rgb) < 2:
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}

    dets = [detect_face_and_mouth_rgb(fr, allow_synthetic_fallback=allow_synthetic_fallback) for fr in frames_rgb]
    valid = [d for d in dets if d is not None]
    if len(valid) < max(2, len(frames_rgb) // 3):
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}

    h, w = frames_rgb[0].shape[:2]
    mb = np.median(np.array([d["mouth_box"] for d in valid], dtype=np.float32), axis=0)
    mx0 = max(0, min(w - 8, int(round(mb[0]))))
    my0 = max(0, min(h - 8, int(round(mb[1]))))
    mx1 = max(mx0 + 6, min(w, int(round(mb[0] + mb[2]))))
    my1 = max(my0 + 6, min(h, int(round(mb[1] + mb[3]))))

    mouth_diffs: list[float] = []
    for i in range(len(frames_rgb) - 1):
        f0 = frames_rgb[i].astype(np.float32)
        f1 = frames_rgb[i + 1].astype(np.float32)
        md = float(np.abs(f1[my0:my1, mx0:mx1] - f0[my0:my1, mx0:mx1]).mean())
        bd = float(np.median(np.abs(f1[::8, ::8] - f0[::8, ::8])))
        mouth_diffs.append(max(0.0, md - bd * 0.85))

    net_motion = float(np.mean(mouth_diffs)) if mouth_diffs else 0.0
    peak_motion = float(np.max(mouth_diffs)) if mouth_diffs else 0.0
    speaking = net_motion >= 1.90 and peak_motion >= 3.0
    return {
        "face_detected": True,
        "mouth_speaking": speaking,
        "mouth_motion": round(net_motion, 3),
        "mouth_series": [round(x, 3) for x in mouth_diffs],
        "face_cx": float(np.median([d["face_cx"] for d in valid])),
    }


def detect_visible_speaking_mouth(video_path: Path, ss: float = 0.0, dur: float = 3.0, sample_fps: float = 6.0) -> dict:
    """Sample frames from `video_path` over `[ss, ss + dur]` and detect whether a visible mouth is speaking."""
    if not video_path.is_file() or not tools.ffmpeg():
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-mouth-") as tmp_s:
        tmp = Path(tmp_s)
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error",
            "-ss", f"{max(0.0, ss):.2f}", "-t", f"{max(0.6, min(dur, 4.0)):.2f}",
            "-i", str(video_path), "-vf", f"fps={sample_fps:.1f},scale=480:-2",
            "-q:v", "3", str(tmp / "m%03d.jpg"),
        ], check=False)
        imgs = [np.asarray(Image.open(p).convert("RGB")) for p in sorted(tmp.glob("m*.jpg"))]
    return inspect_frames_mouth_activity(imgs, allow_synthetic_fallback=False)


def run_real_lipsync_or_presynced(src_path: Path, ss: float, dur: float, width: int, height: int,
                                  fps: int, vo_wav: Path | None, scene_start_s: float,
                                  sync_mode: str, out_mp4: Path) -> dict:
    """Clean per-shot hook for pre-synced dialogue clips (`native-synced`, e.g. Veo/Flow) or GPU lip-sync.

    NEVER runs a 2D pixel mouth warp. Returns `{"applied": True, "mode": sync_mode}` only when real sync
    is present (`native-synced` clip or successful `LATENTSYNC_CMD` / `MUSETALK_CMD` GPU run).
    """
    mode = (sync_mode or "").strip().lower()
    if not mode or mode == "none":
        return {"applied": False, "mode": "none"}
    validate_lipsync_model(mode)

    if mode == "native-synced":
        # Pre-synced dialogue clip (e.g. generated with native speech in Veo/Flow or studio sync take):
        # caller scales/grades the clip without warping faces, and `audio.py` can mix its embedded dialogue!
        return {"applied": True, "mode": "native-synced"}

    cmd_tpl = os.environ.get("LATENTSYNC_CMD" if mode == "latentsync" else "MUSETALK_CMD", "").strip()
    if not cmd_tpl or vo_wav is None or not vo_wav.is_file():
        return {"applied": False, "mode": f"{mode}-unavailable"}

    with tempfile.TemporaryDirectory(prefix="vid-gpuls-") as tmp_s:
        tmp = Path(tmp_s)
        seg_wav = tmp / "seg.wav"
        seg_vid = tmp / "seg.mp4"
        subprocess.run([
            tools.ff(), "-y", "-v", "error", "-ss", f"{scene_start_s:.3f}", "-t", f"{dur + 0.15:.3f}",
            "-i", str(vo_wav), str(seg_wav),
        ], check=True)
        subprocess.run([
            tools.ff(), "-y", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur + 0.15:.3f}",
            "-i", str(src_path), "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps}",
            "-an", str(seg_vid),
        ], check=True)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            tok.format(video=str(seg_vid), audio=str(seg_wav), out=str(out_mp4))
            for tok in shlex.split(cmd_tpl)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=600)
        if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 10_000:
            return {"applied": True, "mode": mode}
    return {"applied": False, "mode": f"{mode}-failed"}
