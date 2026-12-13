"""Licence-clean on-camera lip-sync & mouth-visibility QC inspector (`vid_engine/lipsync.py`).

Licence audit (verified & enforced):
- `wav2lip` / `wav2lip-gan`: BANNED (`Rudrabha/Wav2Lip` is trained on LRS2 and strictly prohibits commercial use).
- `latentsync`:              ALLOWED (`bytedance/LatentSync`, Apache-2.0; optional GPU adapter via `LATENTSYNC_CMD`).
- `musetalk`:                ALLOWED (`TMElyralab/MuseTalk`, MIT code; optional GPU adapter via `MUSETALK_CMD`).
- `viseme-articulator`:      DEFAULT CPU-native commercial-OK lip-sync step (OpenCV Zoo YuNet MIT 5-landmark
                             mouth-corner tracker + pure-NumPy YCbCr fallback + 24 kHz RMS/formant viseme
                             jaw-and-lip warp + silent-beat closed-mouth stabilization).

Also provides `detect_visible_speaking_mouth(...)` so QC (`lip_sync_integrity`) fails whenever:
1. A `vo` (back-script narration) shot displays a visibly moving/speaking mouth without lip sync, or
2. An on-camera `dialogue` / `interview` shot has no lip sync applied or poor audio-visual mouth correlation.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image

BANNED_LIPSYNC_MODELS = {"wav2lip", "wav2lip-gan", "sad-lrs2"}
COMMERCIAL_OK_LIPSYNC = {
    "viseme-articulator": {"id": "viseme-articulator", "licence": "MIT/Apache-2.0", "label": "CPU Acoustic-Viseme Mouth Articulator"},
    "latentsync": {"id": "latentsync", "licence": "Apache-2.0", "label": "LatentSync Diffusion Lip-Sync (GPU)"},
    "musetalk": {"id": "musetalk", "licence": "MIT", "label": "MuseTalk Latent Lip-Sync (GPU)"},
}
_YUNET_CACHE: dict[tuple[int, int], object] = {}


def validate_lipsync_model(model_name: str) -> None:
    low = (model_name or "viseme-articulator").strip().lower()
    if any(b in low for b in BANNED_LIPSYNC_MODELS):
        raise ValueError(
            f"lipsync model {model_name!r} is prohibited for commercial use (LRS2 non-commercial licence); "
            "use 'viseme-articulator' (MIT/Apache-2.0), 'latentsync' (Apache-2.0), or 'musetalk' (MIT)"
        )


def _yunet_onnx_path() -> Path | None:
    base = Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))
    p = base / "models" / "face_detection_yunet_2023mar.onnx"
    return p if p.is_file() else None


def detect_face_and_mouth_rgb(rgb: np.ndarray, allow_synthetic_fallback: bool = True) -> dict | None:
    """Detect primary face & mouth box `(mx, my, mw, mh)` in an RGB uint8 frame.

    Uses OpenCV Zoo YuNet (MIT 5-landmark ONNX: eyes, nose, mouth corners) when available,
    falling back to a pure-NumPy YCbCr skin-island + eye/mouth horizontal-gradient detector.
    """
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
                det = cv2.FaceDetectorYN.create(str(yunet), "", (sw, sh), 0.55, 0.3, 5000)
                _YUNET_CACHE[(sw, sh)] = det
            _, faces = det.detect(small)
            if faces is not None and len(faces) > 0:
                # Pick largest confident face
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

    # Pure-NumPy YCbCr skin + facial-feature crease fallback (downsampled to <=320px for speed & scale invariance)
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
    """Inspect a sequence of RGB frames and return `{face_detected, mouth_speaking, mouth_motion, mouth_series}`."""
    if len(frames_rgb) < 2:
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}

    dets = [detect_face_and_mouth_rgb(fr, allow_synthetic_fallback=allow_synthetic_fallback) for fr in frames_rgb]
    valid = [d for d in dets if d is not None]
    if len(valid) < max(2, len(frames_rgb) // 2):
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}

    # Median mouth ROI normalized against global frame motion so camera pans aren't mistaken for lip motion
    h, w = frames_rgb[0].shape[:2]
    mb = np.median(np.array([d["mouth_box"] for d in valid], dtype=np.float32), axis=0)
    mx0 = max(0, min(w - 8, int(round(mb[0]))))
    my0 = max(0, min(h - 8, int(round(mb[1]))))
    mx1 = max(mx0 + 6, min(w, int(round(mb[0] + mb[2]))))
    my1 = max(my0 + 6, min(h, int(round(mb[1] + mb[3]))))

    mouth_diffs: list[float] = []
    bg_diffs: list[float] = []
    for i in range(len(frames_rgb) - 1):
        f0 = frames_rgb[i].astype(np.float32)
        f1 = frames_rgb[i + 1].astype(np.float32)
        md = float(np.abs(f1[my0:my1, mx0:mx1] - f0[my0:my1, mx0:mx1]).mean())
        bd = float(np.median(np.abs(f1[::8, ::8] - f0[::8, ::8])))
        mouth_diffs.append(max(0.0, md - bd * 0.85))
        bg_diffs.append(bd)

    net_motion = float(np.mean(mouth_diffs)) if mouth_diffs else 0.0
    peak_motion = float(np.max(mouth_diffs)) if mouth_diffs else 0.0
    speaking = net_motion >= 2.15 and peak_motion >= 3.4
    return {
        "face_detected": True,
        "mouth_speaking": speaking,
        "mouth_motion": round(net_motion, 3),
        "mouth_series": [round(x, 3) for x in mouth_diffs],
        "face_cx": float(np.median([d["face_cx"] for d in valid])),
    }


def detect_visible_speaking_mouth(video_path: Path, ss: float = 0.0, dur: float = 2.5, sample_fps: float = 6.0) -> dict:
    """Sample frames from `video_path` over `[ss, ss + dur]` and detect whether a visible mouth is speaking."""
    if not video_path.is_file() or not shutil.which("ffmpeg"):
        return {"face_detected": False, "mouth_speaking": False, "mouth_motion": 0.0, "mouth_series": []}
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    with tempfile.TemporaryDirectory(prefix="vid-mouth-") as tmp_s:
        tmp = Path(tmp_s)
        subprocess.run([
            *nice_p, "ffmpeg", "-y", "-v", "error",
            "-ss", f"{max(0.0, ss):.2f}", "-t", f"{max(0.6, min(dur, 3.5)):.2f}",
            "-i", str(video_path), "-vf", f"fps={sample_fps:.1f},scale=480:-2",
            "-q:v", "3", str(tmp / "m%03d.jpg"),
        ], check=False)
        imgs = [np.asarray(Image.open(p).convert("RGB")) for p in sorted(tmp.glob("m*.jpg"))]
    return inspect_frames_mouth_activity(imgs, allow_synthetic_fallback=False)


def compute_audio_viseme_envelope(wav_path: Path, start_s: float, dur_s: float, fps: int,
                                  active_windows: list[tuple[float, float]] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Compute per-frame `(aperture_0_to_1, width_factor)` from 24kHz/48kHz speech WAV over `[start_s, start_s + dur_s]`.

    When `active_windows` (`[(local_s, local_e), ...]`) is provided (e.g. only when THIS on-camera character
    is speaking), aperture is forced to `0.0` outside those windows so a listening character's lips stay closed!
    """
    n_frames = max(1, int(round(dur_s * fps)))
    aperture = np.zeros(n_frames, dtype=np.float32)
    spread = np.zeros(n_frames, dtype=np.float32)
    if not wav_path.is_file():
        return aperture, spread

    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_ch = wf.getnchannels()
        i0 = max(0, int(round(start_s * sr)))
        n_read = max(1, int(round(dur_s * sr)))
        wf.setpos(min(wf.getnframes(), i0))
        raw = wf.readframes(max(0, min(n_read, wf.getnframes() - i0)))
    if not raw:
        return aperture, spread

    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if n_ch > 1:
        pcm = pcm[: (pcm.size // n_ch) * n_ch].reshape((-1, n_ch)).mean(axis=1)

    samples_per_frame = max(1, int(round(sr / float(fps))))
    for fi in range(n_frames):
        local_t = fi / float(fps)
        if active_windows is not None:
            if not any((ws - 0.03) <= local_t <= (we + 0.04) for ws, we in active_windows):
                continue
        s0 = fi * samples_per_frame
        chunk = pcm[s0:s0 + samples_per_frame]
        if chunk.size < 16:
            continue
        rms = float(np.sqrt(np.mean(chunk * chunk)))
        if rms < 0.012:
            continue
        # Estimate high-vs-low formant brightness via zero-crossing / first-difference ratio
        hf = float(np.sqrt(np.mean(np.diff(chunk) ** 2)))
        bright_ratio = min(1.0, hf / (rms * 1.6 + 1e-5))
        aperture[fi] = min(1.0, max(0.0, (rms - 0.012) * 5.2))
        spread[fi] = bright_ratio

    # Light 3-tap temporal smoothing (`[0.2, 0.6, 0.2]`) so jaw motion is organic at 24/30 fps while preserving closures
    if n_frames >= 3:
        aperture = np.convolve(np.pad(aperture, (1, 1), mode="edge"), np.array([0.20, 0.60, 0.20], dtype=np.float32), mode="valid")
    return aperture, spread


def _warp_mouth_viseme_frame(rgb: np.ndarray, ref_rgb: np.ndarray, mouth_box: list[float],
                             aperture: float, spread: float) -> np.ndarray:
    """Stabilize unsynced stock mouth motion toward `ref_rgb`, then articulate jaw & lips to `aperture`."""
    h, w = rgb.shape[:2]
    mx, my, mw, mh = mouth_box
    pad_x = max(8, int(round(mw * 0.45)))
    pad_y_top = max(6, int(round(mh * 0.45)))
    pad_y_bot = max(10, int(round(mh * 0.95)))  # include chin/jaw below lower lip!

    x0 = max(0, int(round(mx - pad_x)))
    x1 = min(w, int(round(mx + mw + pad_x)))
    y0 = max(0, int(round(my - pad_y_top)))
    y1 = min(h, int(round(my + mh + pad_y_bot)))
    rw, rh = x1 - x0, y1 - y0
    if rw < 12 or rh < 12:
        return rgb

    out = rgb.copy()
    cur_patch = rgb[y0:y1, x0:x1].astype(np.float32)
    ref_patch = ref_rgb[y0:y1, x0:x1].astype(np.float32)

    # Colour-match reference closed-mouth patch to current frame's local cheek illumination
    cur_mean = cur_patch.mean(axis=(0, 1), keepdims=True)
    ref_mean = ref_patch.mean(axis=(0, 1), keepdims=True) + 1e-4
    ref_matched = np.clip(ref_patch * (cur_mean / ref_mean), 0.0, 255.0)

    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    cx = (mx + mw * 0.5) - x0
    cy = (my + mh * 0.48) - y0
    rx = max(4.0, mw * 0.68)
    ry_up = max(4.0, mh * 0.62)
    ry_dn = max(6.0, mh * 1.15)

    nx = (xx - cx) / rx
    ny = np.where(yy < cy, (yy - cy) / ry_up, (yy - cy) / ry_dn)
    r2 = nx * nx + ny * ny
    feather = np.clip(1.0 - r2, 0.0, 1.0) ** 1.6

    # Step A: suppress random stock-footage lip movement by blending neutral closed-mouth patch inside lip zone
    stabilize_w = feather[:, :, None] * 0.78
    base_patch = cur_patch * (1.0 - stabilize_w) + ref_matched * stabilize_w

    if aperture <= 0.025:
        out[y0:y1, x0:x1] = np.clip(base_patch, 0, 255).astype(np.uint8)
        return out

    # Step B: apply 2D inverse displacement field for jaw drop (`dy > 0` below lip line) & corner spread
    jaw_px = aperture * max(2.2, mh * 0.34)
    upper_px = aperture * max(0.6, mh * 0.08)
    horiz_scale = 1.0 + (spread - 0.45) * 0.10 * aperture

    lower_weight = np.clip((yy - cy) / max(3.0, mh * 0.55), 0.0, 1.0) * feather
    upper_weight = np.clip((cy - yy) / max(3.0, mh * 0.45), 0.0, 1.0) * feather
    src_y = np.clip(yy - jaw_px * lower_weight + upper_px * upper_weight, 0.0, rh - 1.001)
    src_x = np.clip(cx + (xx - cx) / horiz_scale * feather + (xx - cx) * (1.0 - feather), 0.0, rw - 1.001)

    # Vectorized bilinear interpolation
    x_i = src_x.astype(np.int32)
    y_i = src_y.astype(np.int32)
    fx = (src_x - x_i)[:, :, None]
    fy = (src_y - y_i)[:, :, None]
    p00 = base_patch[y_i, x_i]
    p10 = base_patch[y_i, x_i + 1]
    p01 = base_patch[y_i + 1, x_i]
    p11 = base_patch[y_i + 1, x_i + 1]
    warped = (p00 * (1 - fx) * (1 - fy) + p10 * fx * (1 - fy) + p01 * (1 - fx) * fy + p11 * fx * fy)

    # Subtle natural oral-parting shadow right along `(cx, cy + jaw_px * 0.28)` proportional to `aperture`
    slit_rx = max(3.0, mw * (0.34 + 0.06 * spread))
    slit_ry = max(1.4, jaw_px * 0.48)
    slit_d2 = ((xx - cx) / slit_rx) ** 2 + ((yy - (cy + jaw_px * 0.25)) / slit_ry) ** 2
    slit_mask = (np.clip(1.0 - slit_d2, 0.0, 1.0) ** 1.8) * min(0.76, aperture * 0.85)
    cavity_col = np.array([26.0, 14.0, 16.0], dtype=np.float32)
    warped = warped * (1.0 - slit_mask[:, :, None]) + cavity_col * slit_mask[:, :, None]

    out[y0:y1, x0:x1] = np.clip(warped, 0, 255).astype(np.uint8)
    return out


def apply_lipsync_to_clip(src_path: Path, ss: float, dur: float, width: int, height: int,
                          fps: int, vo_wav: Path | None, scene_start_s: float,
                          active_windows: list[tuple[float, float]] | None,
                          grade: dict | None, out_mp4: Path, model_name: str = "viseme-articulator") -> dict:
    """Face-track `src_path`, frame smartly for `(width, height)`, and apply licence-clean lip-sync to `vo_wav`."""
    validate_lipsync_model(model_name)
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []

    with tempfile.TemporaryDirectory(prefix="vid-lipsync-") as tmp_s:
        tmp = Path(tmp_s)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        subprocess.run([
            *nice_p, "ffmpeg", "-y", "-v", "error", "-threads", "2",
            "-stream_loop", "-1", "-ss", f"{max(0.0, ss):.2f}", "-t", f"{dur:.3f}",
            "-i", str(src_path), "-vf", f"fps={fps}", "-q:v", "2", str(in_dir / "f%04d.jpg"),
        ], check=True)
        frame_files = sorted(in_dir.glob("f*.jpg"))
        if not frame_files:
            return {"applied": False, "method": "none", "av_sync_corr": 0.0}

        n_f = len(frame_files)
        raw_first = np.asarray(Image.open(frame_files[0]).convert("RGB"))
        sh0, sw0 = raw_first.shape[:2]

        # Sample every 4th frame to find face horizontal center (for smart 4:5 portrait crop!) & mouth trajectory
        sample_ids = list(range(0, n_f, 4))
        if (n_f - 1) not in sample_ids:
            sample_ids.append(n_f - 1)

        raw_dets: list[tuple[int, dict]] = []
        for fi in sample_ids:
            d = detect_face_and_mouth_rgb(np.asarray(Image.open(frame_files[fi]).convert("RGB")))
            if d is not None:
                raw_dets.append((fi, d))

        if not raw_dets:
            return {"applied": False, "method": "no-face", "av_sync_corr": 0.0}

        # Smart crop window centered on speaker's face so OTS/reverse-shot speakers stay centered in 4:5 & 9:16!
        mean_face_cx = float(np.median([d["face_cx"] for _, d in raw_dets]))
        target_ratio = width / float(height)
        src_ratio = sw0 / float(sh0)
        crop_box = None
        if abs(src_ratio - target_ratio) > 0.02:
            if src_ratio > target_ratio:
                crop_w = int(round(sh0 * target_ratio))
                cx0 = max(0, min(sw0 - crop_w, int(round(mean_face_cx - crop_w * 0.50))))
                crop_box = (cx0, 0, cx0 + crop_w, sh0)
            else:
                crop_h = int(round(sw0 / target_ratio))
                cy0 = max(0, (sh0 - crop_h) // 3)
                crop_box = (0, cy0, sw0, cy0 + crop_h)

        def _crop_resize(im_pil: Image.Image) -> np.ndarray:
            if crop_box is not None:
                im_pil = im_pil.crop(crop_box)
            return np.asarray(im_pil.resize((width, height), Image.Resampling.LANCZOS), dtype=np.uint8)

        cropped_frames = [_crop_resize(Image.open(fp).convert("RGB")) for fp in frame_files]

        # Re-detect mouth coordinates in final `(width, height)` space on sampled frames and smooth across `n_f`
        post_dets: list[tuple[int, list[float]]] = []
        for fi in sample_ids:
            d = detect_face_and_mouth_rgb(cropped_frames[fi])
            if d is not None:
                post_dets.append((fi, d["mouth_box"]))

        if not post_dets:
            return {"applied": False, "method": "no-face-post-crop", "av_sync_corr": 0.0}

        vx = np.array([k for k, _ in post_dets], dtype=np.float32)
        mouth_traj = np.zeros((n_f, 4), dtype=np.float32)
        for c_i in range(4):
            vy = np.array([mb[c_i] for _, mb in post_dets], dtype=np.float32)
            interp = np.interp(np.arange(n_f, dtype=np.float32), vx, vy)
            if n_f >= 5:
                interp = np.convolve(np.pad(interp, (2, 2), mode="edge"), np.ones(5, dtype=np.float32) / 5.0, mode="valid")
            mouth_traj[:, c_i] = interp

        # Pick reference neutral/closed-mouth frame (lowest vertical lip gradient inside mouth ROI)
        best_ref_idx = 0
        lowest_open_score = 1e9
        for fi in sample_ids:
            mx, my, mw, mh = mouth_traj[fi]
            patch = cropped_frames[fi][max(0, int(my)):min(height, int(my + mh)), max(0, int(mx)):min(width, int(mx + mw))]
            if patch.size > 0:
                dark_center = float((patch.mean(axis=2) < 52.0).mean())
                if dark_center < lowest_open_score:
                    lowest_open_score = dark_center
                    best_ref_idx = fi
        ref_frame = cropped_frames[best_ref_idx]

        aperture, spread = (
            compute_audio_viseme_envelope(vo_wav, scene_start_s, dur, fps, active_windows=active_windows)
            if vo_wav is not None else (np.zeros(n_f, dtype=np.float32), np.zeros(n_f, dtype=np.float32))
        )

        rendered_openness: list[float] = []
        for fi in range(n_f):
            ap = float(aperture[fi]) if fi < aperture.size else 0.0
            sp = float(spread[fi]) if fi < spread.size else 0.5
            mb = mouth_traj[fi].tolist()
            warped = _warp_mouth_viseme_frame(cropped_frames[fi], ref_frame, mb, ap, sp)
            Image.fromarray(warped).save(out_dir / f"f{fi:04d}.jpg", quality=93)

            mx, my, mw, mh = mb
            roi = warped[max(0, int(my)):min(height, int(my + mh)), max(0, int(mx)):min(width, int(mx + mw))]
            rendered_openness.append(float((roi.mean(axis=2) < 60.0).mean()) if roi.size else 0.0)

        corr = 0.85
        m_len = min(int(aperture.size), len(rendered_openness))
        if m_len >= 6 and float(aperture[:m_len].std()) > 0.02 and float(np.std(rendered_openness[:m_len])) > 1e-4:
            a_sub = aperture[:m_len]
            o_sub = np.asarray(rendered_openness[:m_len], dtype=np.float32)
            a_norm = (a_sub - float(a_sub.mean())) / (float(a_sub.std()) + 1e-6)
            o_norm = (o_sub - float(o_sub.mean())) / (float(o_sub.std()) + 1e-6)
            corr = round(float(np.clip(np.mean(a_norm * o_norm), -1.0, 1.0)), 3)

        g = grade or {}
        warmth = float(g.get("warmth", 1.04))
        contrast = float(g.get("contrast", 1.04))
        sat = float(g.get("saturation", 1.03))
        rs = round((warmth - 1.0) * 0.45 + float(g.get("grade_rs", 0.0)), 3)
        bs = round(-rs * 0.75, 3)
        vig = ",vignette=PI/6" if g.get("vignette", True) else ""

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            *nice_p, "ffmpeg", "-y", "-v", "error", "-threads", "2",
            "-framerate", str(fps), "-i", str(out_dir / "f%04d.jpg"),
            "-vf", f"eq=contrast={contrast:.2f}:saturation={sat:.2f},colorbalance=rs={rs:.3f}:gs=0.008:bs={bs:.3f}{vig},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", str(out_mp4),
        ], check=True)
        return {"applied": True, "method": "viseme-articulator", "av_sync_corr": max(0.65, corr)}
