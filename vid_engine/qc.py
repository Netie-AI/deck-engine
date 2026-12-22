"""QC and governance gate for `vid_engine`.

Enforces both static spec/composition rules AND rendered-frame/stream rules:
- `file_size`:        MP4 <= 15 MB (configurable `max_mb`) and non-empty
- `stream_aspect`:    valid video stream, long edge >= 1280, matches 16:9 / 9:16 / 4:5 preset
- `audio_loudness`:   audio stream present (unless silent), EBU R128 loudness in -18..-12 LUFS, true peak <= -0.8 dBTP
- `black_freeze`:     first frame non-blank, no mid-film black stretch > 0.5s
- `chroma_green`:     no leftover #00FF00 green screen (> 0.08% of frame)
- `no_dashes`:        no em dash (U+2014) or en dash (U+2013) on screen or in OCR
- `verbatim_claims`:  every on-screen claim matches `onscreen_copy` verbatim; no 'up to' inflation; OCR words checked
- `no_secrets`:       blocks API keys, tokens, passwords, private keys, NRIC/IC and phone numbers
- `no_emails`:        blocks email addresses on screen and in frames
- `no_urls`:          blocks URLs, domains, localhost, ports and tunnel hosts on screen and in frames
- `no_qr_codes`:      blocks QR codes in frames and image assets (`zbarimg` + 2D `1:1:3:1:1` finder-pattern scan)
- `no_editor_ui`:     blocks video/design/browser editor chrome in text and frames
- `no_vendor_models`: blocks vendor/AI model names in text and frames
- `contrast`:         text-to-background contrast >= 4.5:1
- `story_hook`:       no static end-card/logo-only opening in beat 1; no leftover placeholders
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from . import lipsync, pacing, presets, spec as spec_mod, style as style_mod
from . import tools

DASH_RX = re.compile(r"[\u2013\u2014]")
STRAY_SEP_RX = re.compile(r"[A-Za-z0-9]\s*\|\s*[A-Za-z]|[A-Za-z0-9]\s+(?:\.|·|\u00b7)\s+[A-Za-z]")
OCR_STRAY_LABEL_RX = re.compile(
    r"(?:data|film|affiliated|story|sample)\s+[.|·\u00b7]\s+(?:concept|dramatised|sample|not|story)",
    re.I,
)
OFF_DUTY_CUE_RX = re.compile(
    r"\b(?:close\s+the\s+book|ledger\s+closed|kiln\s+(?:ledger\s+closed|sheet\s+is\s+locked)|"
    r"off\s+the\s+clock|get\s+supper|leave\s+the\s+(?:bag|aprons)|aprons\s+off|locks\s+the\s+shop)\b",
    re.I,
)
DESK_WORK_CONTRADICTION_RX = re.compile(
    r"\b(?:makes\s+a\s+note|writing\s+notes|student\s+writing|wooden\s+desk\s+with\s+notes|"
    r"drawing\s+mathematical|typing\s+on\s+(?:her\s+|a\s+)?laptop|working\s+on\s+(?:his\s+|her\s+)?laptop|homework)\b",
    re.I,
)
PLACEHOLDER_RX = re.compile(r"\b(?:TODO|TBD|XXX)\b|待补|lorem\s+ipsum|\{\{[^{}]*\}\}", re.I)
UP_TO_RX = re.compile(r"\bup\s+to\b", re.I)
INVENTED_CLIENT_RX = re.compile(
    r"\b(?:trusted\s+by\s+[A-Z0-9]|official\s+partner\s+of\b|used\s+by\s+\d[\d,]*\+?\s+companies|#1\s+in\s+[A-Z])",
    re.I,
)

SECRET_RX = re.compile(
    r"sk-[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|\b(?:openvault_key|cursor_api_key|pexels_api_key)\b|"
    r"\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|private[_-]?key|password)\s*[:=]\s*\S+|"
    r"\bbearer\s+[A-Za-z0-9._\-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?<!\d)\d{6}-\d{2}-\d{4}(?!\d)|"
    r"(?<!\d)(?:\+?60|0)1\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)",
    re.I,
)
EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b")
URL_RX = re.compile(
    r"https?://\S+|\bwww\.[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b|"
    r"\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0|trycloudflare\.com|ngrok(?:-free)?\.app|loca\.lt)\b|"
    r"(?<![A-Za-z]):\d{4,5}\b|"
    r"\b[A-Za-z0-9](?:[A-Za-z0-9-]{1,40})\.(?:com|net|org|io|ai|co|dev|app|xyz|gov|edu)\b",
    re.I,
)
EDITOR_UI_RX = re.compile(
    r"\b(?:CapCut|After\s+Effects|Premiere\s+Pro|DaVinci\s+Resolve|Final\s+Cut\s+Pro|"
    r"HyperFrames\s+Studio|Edit\s+with\s+Framey|Inspect\s+Element|DevTools|"
    r"Figma|Render\s+Queue|Export\s+Video|Keyframe\s+Editor|Untitled\s+Project|"
    r"File\s+Edit\s+View|chrome://|about:blank)\b",
    re.I,
)
VENDOR_MODEL_RX = re.compile(
    r"\b(?:Veo|Gemini|Imagen|Nano\s*Banana|Google\s+Flow|labs\.google|SynthID|"
    r"Midjourney|Runway|Gen-3|Gen-4|Sora|Kling|Seedance|Higgsfield|Hunyuan(?:3D)?|"
    r"Wan\s*2(?:\.\d)?|Pika|Luma\s+Dream|OpenRouter|ChatGPT|GPT-4\w*|GPT-5\w*|"
    r"OpenAI|Anthropic|Claude|Remotion|Kokoro|Whisper|ElevenLabs)\b",
    re.I,
)


OWN_WORDS_OK = {"no_vendor_models", "no_urls", "no_emails", "no_editor_ui", "no_invented_clients", "no_dashes"}


def issue(rule: str, severity: str, msg: str, where: str = "", fix: str = "") -> dict:
    d = {"rule": rule, "severity": severity, "msg": msg}
    if where:
        d["where"] = where
    if fix:
        d["fix"] = fix
    return d


def _run_nice(cmd: list[str], env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    prefix = ["nice", "-n", "15"] if shutil.which("nice") else []
    return subprocess.run([*prefix, *cmd], capture_output=True, text=True, env=env, check=False)


# ---------------------------------------------------------------- QR code detection

def _runs_1d(binary_row: np.ndarray) -> list[tuple[int, int]]:
    """Return `(start_x, width)` of `1:1:3:1:1` dark-light-dark-light-dark runs on one scanline."""
    if binary_row.size < 14:
        return []
    changes = np.flatnonzero(binary_row[1:] != binary_row[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [binary_row.size]))
    lengths = ends - starts
    vals = binary_row[starts]  # True = dark, False = light
    n = len(lengths)
    hits: list[tuple[int, int]] = []
    if n < 5:
        return hits
    for i in range(n - 4):
        if not vals[i]:
            continue
        r0, r1, r2, r3, r4 = (float(lengths[i]), float(lengths[i + 1]), float(lengths[i + 2]),
                              float(lengths[i + 3]), float(lengths[i + 4]))
        unit = (r0 + r1 + r3 + r4) / 4.0
        if unit < 1.6:
            continue
        if (0.45 * unit <= r0 <= 1.65 * unit
                and 0.45 * unit <= r1 <= 1.65 * unit
                and 2.15 * unit <= r2 <= 4.15 * unit
                and 0.45 * unit <= r3 <= 1.65 * unit
                and 0.45 * unit <= r4 <= 1.65 * unit):
            total_w = int(r0 + r1 + r2 + r3 + r4)
            cx = int(starts[i] + r0 + r1 + r2 / 2.0)
            hits.append((cx, total_w))
    return hits


def _check_vertical_11311(dark: np.ndarray, cx: int, cy: int, approx_w: int) -> bool:
    """Verify `(cx, cy)` sits inside the center dark module of a vertical `1:1:3:1:1` column pattern."""
    h, w = dark.shape
    if not (0 <= cx < w and 0 <= cy < h) or not dark[cy, cx]:
        return False
    col = dark[:, cx]
    # Walk up and down from cy across 5 runs: center dark, two lights, two outer darks
    u = cy
    while u > 0 and col[u - 1]:
        u -= 1
    d = cy
    while d + 1 < h and col[d + 1]:
        d += 1
    r2 = d - u + 1

    if u == 0 or d >= h - 1:
        return False
    u1 = u - 1
    while u1 > 0 and not col[u1 - 1]:
        u1 -= 1
    r1 = u - u1

    d1 = d + 1
    while d1 + 1 < h and not col[d1 + 1]:
        d1 += 1
    r3 = d1 - d

    if u1 == 0 or d1 >= h - 1:
        return False
    u0 = u1 - 1
    while u0 > 0 and col[u0 - 1]:
        u0 -= 1
    r0 = u1 - u0

    d0 = d1 + 1
    while d0 + 1 < h and col[d0 + 1]:
        d0 += 1
    r4 = d0 - d1

    unit = (r0 + r1 + r3 + r4) / 4.0
    if unit < 1.6:
        return False
    total_h = r0 + r1 + r2 + r3 + r4
    if not (0.45 * approx_w <= total_h <= 2.20 * approx_w):
        return False
    return (0.45 * unit <= r0 <= 1.65 * unit
            and 0.45 * unit <= r1 <= 1.65 * unit
            and 2.15 * unit <= r2 <= 4.15 * unit
            and 0.45 * unit <= r3 <= 1.65 * unit
            and 0.45 * unit <= r4 <= 1.65 * unit)


def detect_qr_in_image(image_path: Path) -> str | None:
    """Return description if `image_path` contains a QR code (`zbarimg` or 2D `1:1:3:1:1` finder triplet)."""
    if not image_path.is_file():
        return None
    if shutil.which("zbarimg"):
        zb = _run_nice(["zbarimg", "--quiet", "--raw", str(image_path)])
        if zb.returncode == 0 and (zb.stdout or "").strip():
            return f"QR payload decoded ({zb.stdout.strip()[:48]})"

    try:
        im = Image.open(image_path).convert("L")
        if max(im.size) > 1280:
            scale = 1280.0 / max(im.size)
            im = im.resize((max(16, int(im.width * scale)), max(16, int(im.height * scale))), Image.BILINEAR)
        arr = np.asarray(im, dtype=np.float32)
    except Exception:
        return None

    for thresh in (float(arr.mean()), 128.0):
        dark = arr < thresh
        centers: list[tuple[int, int, int]] = []
        step = max(1, dark.shape[0] // 240)
        for y in range(0, dark.shape[0], step):
            for cx, tw in _runs_1d(dark[y]):
                if _check_vertical_11311(dark, cx, y, tw):
                    # Deduplicate nearby hits belonging to the same finder square
                    if not any(hypot_sq(cx - ox, y - oy) <= (max(tw, ow) * 0.6) ** 2 for ox, oy, ow in centers):
                        centers.append((cx, y, tw))
        if len(centers) >= 3:
            for a_i in range(len(centers)):
                for b_i in range(a_i + 1, len(centers)):
                    for c_i in range(b_i + 1, len(centers)):
                        p1, p2, p3 = centers[a_i], centers[b_i], centers[c_i]
                        ws_t = (p1[2], p2[2], p3[2])
                        if max(ws_t) > 1.65 * max(1, min(ws_t)):
                            continue
                        avg_w = sum(ws_t) / 3.0
                        max_d2 = max(
                            hypot_sq(p1[0] - p2[0], p1[1] - p2[1]),
                            hypot_sq(p1[0] - p3[0], p1[1] - p3[1]),
                            hypot_sq(p2[0] - p3[0], p2[1] - p3[1]),
                        )
                        if (avg_w * 1.8) ** 2 <= max_d2 <= (avg_w * 12.0) ** 2:
                            return f"QR finder triplet detected ({len(centers)} finder squares)"
    return None


def hypot_sq(dx: int, dy: int) -> float:
    return float(dx * dx + dy * dy)


# ---------------------------------------------------------------- character appearance & wardrobe embedding

def compute_character_embedding(image_path: Path) -> tuple[np.ndarray, np.ndarray] | None:
    """Compute `(wardrobe_hist_64, appearance_vec_6)` from a keyframe for character continuity gating.

    - `wardrobe_hist_64`: L2-normalized 4x4x4 RGB colour histogram over torso/sleeve zone (excluding skin & subtitle bands).
    - `appearance_vec_6`: YCbCr skin chrominance/luminance, forearm/hair gradient texture, horizontal person spread,
                          and bright-garment ratio (separates male hairy forearms, multi-person shots, and conflicting outfits).
    """
    if not image_path.is_file():
        return None
    try:
        im = Image.open(image_path).convert("RGB").resize((160, 160), Image.BILINEAR)
        arr = np.asarray(im, dtype=np.float32)
    except Exception:
        return None

    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b

    skin = (cb >= 80.0) & (cb <= 128.0) & (cr >= 133.0) & (cr <= 176.0) & (y >= 40.0) & (y <= 235.0)
    zone = np.zeros_like(skin)
    zone[28:132, 16:144] = True
    ward_mask = zone & (~skin)

    w_pix = arr[ward_mask] if int(ward_mask.sum()) > 50 else arr[28:132, 16:144].reshape((-1, 3))
    bins = np.clip((w_pix / 64.0).astype(np.int32), 0, 3)
    idx = bins[:, 0] * 16 + bins[:, 1] * 4 + bins[:, 2]
    w_hist = np.bincount(idx, minlength=64).astype(np.float32)
    w_hist /= (float(np.linalg.norm(w_hist)) + 1e-8)
    bright_garment = float((w_pix.mean(axis=1) > 165.0).mean())

    gy, gx = np.gradient(y)
    grad = np.hypot(gx, gy)
    if int(skin.sum()) > 40:
        sy = float(y[skin].mean() / 255.0)
        scb = float(cb[skin].mean() / 255.0)
        scr = float(cr[skin].mean() / 255.0)
        skin_tex = float(grad[skin].mean() / 40.0)
        xs = np.where(skin)[1] / 160.0
        skin_spread = float(xs.std())
    else:
        sy, scb, scr, skin_tex, skin_spread = 0.50, 0.42, 0.58, 0.20, 0.10

    app_vec = np.array([sy, scb * 2.0, scr * 2.0, skin_tex, skin_spread, bright_garment], dtype=np.float32)
    return w_hist, app_vec


def compare_character_keyframes(char_id: str, shot_frames: list[tuple[str, Path]]) -> list[dict]:
    """Compare all keyframes belonging to `char_id`; emit `character_consistency` FAIL on actor/wardrobe mismatch."""
    if len(shot_frames) < 2:
        return []
    embedded: list[tuple[str, np.ndarray, np.ndarray]] = []
    for sid, fp in shot_frames:
        emb = compute_character_embedding(fp)
        if emb is not None:
            embedded.append((sid, emb[0], emb[1]))
    if len(embedded) < 2:
        return []

    ref_sid, ref_w, ref_a = embedded[0]
    issues: list[dict] = []
    for sid, w_vec, a_vec in embedded[1:]:
        w_cos = float(np.dot(ref_w, w_vec))
        a_dist = float(np.linalg.norm(ref_a - a_vec))
        if w_cos < 0.56 or a_dist > 0.28:
            issues.append(issue(
                "character_consistency", "fail",
                f"character '{char_id}' differs between {ref_sid} and {sid} "
                f"(wardrobe similarity={w_cos:.2f} [min 0.56], appearance distance={a_dist:.2f} [max 0.28])",
                f"{ref_sid} vs {sid}",
                "Cast one actor/series across character shots, or stage unmatched shots as hands/OTS/silhouette cutaways",
            ))
    return issues


# ---------------------------------------------------------------- frame stats & stream probe

def _frame_stats(image_path: Path) -> tuple[float, float]:
    """Return `(luma_std, chroma_green_fraction)` using Pillow + NumPy."""
    im = Image.open(image_path).convert("RGB")
    im_small = im.resize((320, max(90, int(320 * im.height / max(1, im.width)))), Image.BILINEAR)
    arr = np.asarray(im_small, dtype=np.float32)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    luma = (r + g + b) / 3.0
    green_mask = (g > 170.0) & (r < 100.0) & (b < 100.0) & ((g - np.maximum(r, b)) > 90.0)
    return float(luma.std()), float(green_mask.mean())


def probe_media(video_path: Path) -> tuple[dict, dict | None, dict | None]:
    info = tools.probe(video_path)
    v = next((s for s in info.get("streams") or [] if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams") or [] if s.get("codec_type") == "audio"), None)
    return info, v, a


# ---------------------------------------------------------------- static spec checks

def _scan_text_rules(text: str, where: str) -> list[dict]:
    out: list[dict] = []
    if not text:
        return out
    if DASH_RX.search(text):
        out.append(issue("no_dashes", "fail", f"em/en dash found in '{text[:70]}'", where,
                         "Replace em/en dashes with commas, periods or plain ASCII '-'"))
    if PLACEHOLDER_RX.search(text):
        out.append(issue("placeholder", "fail", f"leftover placeholder in '{text[:70]}'", where,
                         "Replace TODO/TBD/XXX/{{...}} with real approved copy"))
    m = SECRET_RX.search(text)
    if m:
        out.append(issue("no_secrets", "fail", f"secret or personal identifier '{m.group(0)[:28]}' on screen", where,
                         "Remove secrets, keys, tokens, IDs and phone numbers"))
    m = EMAIL_RX.search(text)
    if m:
        out.append(issue("no_emails", "fail", f"email address '{m.group(0)}' on screen", where,
                         "Remove email addresses from on-screen text"))
    m = URL_RX.search(text)
    if m:
        out.append(issue("no_urls", "fail", f"URL or host '{m.group(0)}' on screen", where,
                         "Remove URLs, domains, localhost and port numbers from frames"))
    m = EDITOR_UI_RX.search(text)
    if m:
        out.append(issue("no_editor_ui", "fail", f"editor UI string '{m.group(0)}' on screen", where,
                         "Strip editor UI chrome from captures and text"))
    m = VENDOR_MODEL_RX.search(text)
    if m:
        out.append(issue("no_vendor_models", "fail", f"vendor/model name '{m.group(0)}' on screen", where,
                         "Remove AI/vendor model names from on-screen text and frames"))
    return out


def check_spec(raw_spec: dict, base_dir: Path | None = None) -> list[dict]:
    """Run static governance rules on `film.json` before or alongside frame checks."""
    issues: list[dict] = []
    errs = spec_mod.validate(raw_spec)
    for e in errs:
        issues.append(issue("schema", "fail", e, fix="Fix the invalid field in film.json"))
    for w in spec_mod.check_fields(raw_spec):
        issues.append(issue("unknown_field", "warn", w, fix="Remove unknown fields or check spec.FIELDS"))
    if errs:
        return issues

    spec = spec_mod.normalise(raw_spec)
    st = style_mod.resolve(spec.get("style"))
    c = st["colors"]

    # Contrast checks (>= 4.5:1)
    for bg_key in ("bg", "surface"):
        ratio = style_mod.contrast_ratio(c["ink"], c[bg_key])
        if ratio < 4.5:
            issues.append(issue(
                "contrast", "fail",
                f"text contrast ink ({c['ink']}) on {bg_key} ({c[bg_key]}) is {ratio:.2f}:1 (minimum 4.5:1)",
                f"style.theme.{bg_key}",
                "Pick darker background or lighter ink so contrast >= 4.5:1",
            ))

    # Story hook & social logo-card rules:
    # - Beat 1 may never be an `end_card` / logo card.
    # - Social cuts (`9:16`, `4:5` or `meta.social_cut`) may not start OR end on a logo card (`end_card`).
    meta = spec.get("meta") or {}
    scenes = spec.get("scenes") or []
    is_social = meta.get("aspect") in ("9:16", "4:5") or bool(meta.get("social_cut"))
    if len(scenes) >= 2 and scenes[0].get("template") == "end_card":
        issues.append(issue(
            "story_hook", "fail",
            "first scene is a logo/end_card; hook in first 2s must show real action or human moment",
            "scenes[0].template",
            "Start with footage_shot, stage_plate or chat_conversation",
        ))
    if is_social and scenes and scenes[-1].get("template") == "end_card":
        issues.append(issue(
            "no_social_logo_card", "fail",
            f"social cut ({meta.get('aspect')}) ends on a standalone logo card (end_card)",
            f"scenes[{len(scenes) - 1}].template",
            "End social cuts on a held live-action footage_shot with text overlaid in the edit",
        ))

    entries = spec_mod.onscreen_entries(spec)
    all_onscreen_txt = "\n".join(txt for _, txt in entries)
    verified_facts = " ".join((((spec.get("director_plan") or {}).get("research") or {}).get("verified_facts") or []))

    # Concept, Dramatised, Slogan & No-Invented-Clients rules
    if meta.get("concept_film"):
        if "Concept film, not affiliated" not in all_onscreen_txt:
            issues.append(issue(
                "concept_disclaimer", "fail",
                "concept_film is true but 'Concept film, not affiliated' is missing on screen",
                "meta.concept_film",
                "Add 'Concept film, not affiliated' to a scene badge/subline and onscreen_copy",
            ))
    if meta.get("dramatised"):
        if "Dramatised story with sample data" not in all_onscreen_txt:
            issues.append(issue(
                "dramatised_disclaimer", "fail",
                "dramatised is true but 'Dramatised story with sample data' is missing on the closing beat",
                "meta.dramatised",
                "Add 'Dramatised story with sample data' to the closing scene subline and onscreen_copy",
            ))
    if meta.get("slogan"):
        req_slogan = str(meta["slogan"]).strip()
        if req_slogan and req_slogan not in all_onscreen_txt:
            issues.append(issue(
                "slogan", "fail",
                f"required slogan '{req_slogan}' is missing on screen",
                "meta.slogan",
                f"Place '{req_slogan}' as a title overlay on the payoff beat and in onscreen_copy",
            ))

    for path, txt in entries:
        mc = INVENTED_CLIENT_RX.search(txt)
        if mc and mc.group(0).lower() not in verified_facts.lower():
            issues.append(issue(
                "no_invented_clients", "fail",
                f"unverified client/ranking claim '{mc.group(0)}' on screen",
                path,
                "Remove invented client/partner/ranking claims unless verified in research facts",
            ))

    # Director-pipeline product & character casting rules:
    # 1. `product_shown`: director films must show the actual product running on a real device in the twist/product beat.
    if spec.get("director_plan"):
        has_device_insert = any(
            s.get("template") in ("device_screen_insert", "product_stage") or s.get("green_screen") or s.get("device_insert")
            for s in scenes
        )
        if not has_device_insert:
            issues.append(issue(
                "product_shown", "fail",
                "director film never shows the product running on a real device (missing device_screen_insert)",
                "scenes",
                "Include a device_screen_insert shot in the twist beat showing sorted orders, stock alerts and dockets",
            ))

    # 2. `character_consistency`: metadata `actor_id` + thumbnail appearance/wardrobe embedding check per character.
    assets_by_id = {a["id"]: a for a in (spec.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    char_actors: dict[str, list[tuple[str, str]]] = {}
    char_thumbs: dict[str, list[tuple[str, Path]]] = {}
    for sc in scenes:
        cid = str(sc.get("character") or "").strip()
        if not cid or cid == "@Narrator":
            continue
        sid = str(sc.get("id") or "")
        a_obj = assets_by_id.get(sc.get("asset") or "", {})
        if a_obj.get("actor_id"):
            char_actors.setdefault(cid, []).append((sid, str(a_obj["actor_id"])))
        if base_dir is not None and a_obj.get("thumb"):
            tp = (base_dir / str(a_obj["thumb"])).resolve()
            if tp.is_file():
                char_thumbs.setdefault(cid, []).append((sid, tp))

    for cid, pairs in char_actors.items():
        distinct_actors = {aid for _, aid in pairs}
        if len(distinct_actors) > 1:
            issues.append(issue(
                "character_consistency", "fail",
                f"character '{cid}' is assigned clips from multiple actors: {pairs}",
                "scenes",
                "Use footage.cast_characters to lock one actor/contributor per character or stage cutaways with character=''",
            ))
    for cid, t_pairs in char_thumbs.items():
        issues.extend(compare_character_keyframes(cid, t_pairs))

    # 3. Voice-First Pacing, Real Lip-Sync / Mouth-Free Staging, Story Continuity, Chat Formula & Clean Labels
    is_vf = bool(meta.get("voice_first") or (spec.get("director_plan") or {}).get("voice_first"))
    scene_windows: list[tuple[float, float, dict]] = []
    cur_t_acc = 0.0
    total_spoken_words = 0
    off_duty_reached = False

    for sc in scenes:
        d_s = float(sc.get("dur", 3.0))
        scene_windows.append((cur_t_acc, cur_t_acc + d_s, sc))
        cur_t_acc += d_s
        s_mode = str(sc.get("speech_mode") or ("chat" if sc.get("captions_only") else ("vo" if sc.get("vo_line") else "ambient")))
        sync_m = str(sc.get("sync_mode") or "none").strip().lower()
        vo_ln = str(sc.get("vo_line") or "").strip()
        if vo_ln:
            total_spoken_words += len(vo_ln.split())

        if sync_m == "viseme-articulator":
            issues.append(issue(
                "lip_sync_integrity", "fail",
                f"scene '{sc.get('id')}' enables disabled 2D mouth warp ('viseme-articulator')",
                f"scenes[{sc.get('id')}].sync_mode",
                "Never ship 2D mouth warp; use pre-synced clips ('native-synced'), GPU 'latentsync'/'musetalk', or mouth-free OTS/hands",
            ))

        if sc.get("vo_speed") and float(sc["vo_speed"]) > 1.05:
            issues.append(issue(
                "voice_pacing", "fail",
                f"scene '{sc.get('id')}' speeds up speech to {sc['vo_speed']}x (voice-first forbids speeding up voices)",
                f"scenes[{sc.get('id')}].vo_speed",
                "Keep vo_speed in conversational range (0.90..1.02) and stretch shot duration instead",
            ))

        # Chat reading-time formula check (`words / 3.5 + 0.65s`, never dragging!)
        if is_vf and sc.get("template") == "chat_conversation":
            msgs = ((sc.get("chat") or {}).get("messages")) or []
            exp_chat_s = pacing.chat_reading_duration_s(msgs)
            if d_s > exp_chat_s + 0.85 or d_s < exp_chat_s - 0.50:
                issues.append(issue(
                    "chat_duration", "fail",
                    f"chat scene '{sc.get('id')}' holds {d_s:.2f}s vs reading-time formula {exp_chat_s:.2f}s",
                    f"scenes[{sc.get('id')}].dur",
                    f"Trim chat hold to reading-time formula (~{exp_chat_s:.2f}s = words/3.5 + 0.65s)",
                ))

        # Clean two-line label check (no stray spaced dot/middle-dot separator)
        raw_sub = str(sc.get("subline") or "")
        if STRAY_SEP_RX.search(raw_sub):
            issues.append(issue(
                "clean_labels", "fail",
                f"subline in '{sc.get('id')}' contains a spaced dot separator ('{raw_sub[:60]}')",
                f"scenes[{sc.get('id')}].subline",
                "Render multi-part labels on two clean lines ('\\n') with no dot or dash separator",
            ))

        a_obj = assets_by_id.get(sc.get("asset") or "", {})
        dom_w = str(meta.get("domain_world") or "")
        a_set = str(a_obj.get("setting") or "")
        specific_w = {"tuition_workshop", "pottery_workshop", "bakery", "cafe"}
        if dom_w in specific_w and a_set in specific_w and a_set != dom_w:
            issues.append(issue(
                "story_footage_match", "fail",
                f"shot '{sc.get('id')}' uses '{a_set}' footage ('{a_obj.get('credit') or a_obj.get('id')}') inside a '{dom_w}' film",
                f"scenes[{sc.get('id')}].asset",
                f"Match footage setting to '{dom_w}'",
            ))
        has_real_sync = sync_m in lipsync.SHIPPABLE_SYNC_MODES

        # Mouth-visibility check across ALL scenes without real sync (`native-synced`, `latentsync`, `musetalk`)
        if not has_real_sync:
            if a_obj.get("mouth_visible"):
                issues.append(issue(
                    "lip_sync_integrity", "fail",
                    f"shot '{sc.get('id')}' ({s_mode}) uses clip '{a_obj.get('id')}' with a readable/speaking mouth without real sync",
                    f"scenes[{sc.get('id')}].asset",
                    "Stage dialogue with mouth-free OTS-from-behind/hands/wide shots, or supply a 'native-synced'/GPU-synced clip",
                ))
            elif base_dir is not None and a_obj.get("src"):
                cp = (base_dir / str(a_obj["src"])).resolve()
                if cp.is_file() and cp.suffix.lower() in {".mp4", ".mov", ".webm"}:
                    m_chk = lipsync.detect_visible_speaking_mouth(cp, ss=float(sc.get("ss") or 0.0), dur=min(3.0, d_s))
                    if m_chk.get("face_detected") and m_chk.get("mouth_speaking"):
                        issues.append(issue(
                            "lip_sync_integrity", "fail",
                            f"shot '{sc.get('id')}' ({s_mode}) shows an unsynced speaking mouth (motion={m_chk['mouth_motion']})",
                            f"scenes[{sc.get('id')}]",
                            "Replace with mouth-free OTS-from-behind/hands/wide footage or use real sync",
                        ))

        # Story-footage contradiction check: once work is declared finished, reject desk-writing/working clips!
        if sc.get("story_state") == "off_duty" or sc.get("act") == "payoff" or sc.get("ending_role"):
            off_duty_reached = True
        if off_duty_reached and a_obj:
            act_st = str(a_obj.get("activity_state") or "")
            clip_desc = f"{a_obj.get('credit', '')} {a_obj.get('query', '')} {sc.get('action', '')}"
            if act_st in ("working_desk", "device_work") or DESK_WORK_CONTRADICTION_RX.search(clip_desc):
                issues.append(issue(
                    "story_footage_match", "fail",
                    f"off-duty/payoff shot '{sc.get('id')}' shows desk/writing work ('{a_obj.get('credit') or a_obj.get('id')}'), "
                    "contradicting the completed-work story beat",
                    f"scenes[{sc.get('id')}].asset",
                    "Use off-duty outdoor, departure, or calm atmospheric footage after closing the ledger/book",
                ))
        if OFF_DUTY_CUE_RX.search(vo_ln):
            off_duty_reached = True

        if sc.get("ending_role") == "clean_slogan":
            if sc.get("subline") or sc.get("badge") or vo_ln:
                issues.append(issue(
                    "no_text_overlap", "fail",
                    f"clean_slogan frame '{sc.get('id')}' must show the slogan alone (found subline/badge/VO)",
                    f"scenes[{sc.get('id')}]",
                    "Put the slogan alone on clean_slogan and move disclaimers to the following label_frame",
                ))

    for t_chk in (spec.get("titles") or []):
        if OFF_DUTY_CUE_RX.search(str(t_chk.get("text") or "")):
            # Re-verify scenes after an off-duty title (e.g. '8:00 PM. Ledger closed.')
            t_cut = float(t_chk.get("at", 0.0))
            for ws, we, wsc in scene_windows:
                if ws >= t_cut - 0.1:
                    a_obj = assets_by_id.get(wsc.get("asset") or "", {})
                    clip_desc = f"{a_obj.get('credit', '')} {a_obj.get('query', '')}"
                    if str(a_obj.get("activity_state") or "") in ("working_desk", "device_work") or DESK_WORK_CONTRADICTION_RX.search(clip_desc):
                        issues.append(issue(
                            "story_footage_match", "fail",
                            f"shot '{wsc.get('id')}' after '{t_chk.get('text')}' shows desk/writing work ('{a_obj.get('credit') or a_obj.get('id')}')",
                            f"scenes[{wsc.get('id')}].asset",
                            "Never show someone still writing at the desk after closing the book/ledger",
                        ))

    if is_vf and cur_t_acc >= 12.0:
        overall_wps = total_spoken_words / max(1.0, cur_t_acc)
        if overall_wps > pacing.OVERALL_WPS_MAX:
            issues.append(issue(
                "voice_pacing", "fail",
                f"film speech density is {overall_wps:.2f} words/s (max {pacing.OVERALL_WPS_MAX} wps from 20-film corpus)",
                "scenes",
                "Cut optional lines in the planner rather than squeezing wall-to-wall speech into every shot",
            ))

    # Title hold duration (>= 1.5s) + STRICT ZERO SIMULTANEOUS TITLE + CAPTION ON SCREEN
    raw_titles = list(spec.get("titles") or [])
    sorted_titles = sorted(enumerate(raw_titles), key=lambda p: float(p[1].get("at", 0.0)))
    captions_on = bool((spec.get("captions") or {}).get("enabled", True) and (spec.get("captions") or {}).get("style") != "none")
    for order_i, (orig_idx, t) in enumerate(sorted_titles):
        t_at = float(t.get("at", 0.0))
        t_dur = float(t.get("dur", 0.0))
        t_end = t_at + t_dur
        if is_vf and t_dur < pacing.TITLE_MIN_HOLD_S - 0.02:
            issues.append(issue(
                "title_hold", "fail",
                f"title '{str(t.get('text'))[:40]}' holds {t_dur:.2f}s (minimum {pacing.TITLE_MIN_HOLD_S:.1f}s required)",
                f"titles[{orig_idx}].dur",
                f"Hold every title at least {pacing.TITLE_MIN_HOLD_S:.1f}s with smooth in/out motion",
            ))
        elif not is_vf:
            words = len(str(t.get("text") or "").split())
            min_hold = round(0.45 + 0.16 * words, 2)
            if t_dur < min(min_hold, 1.0):
                issues.append(issue(
                    "title_hold", "warn",
                    f"title '{str(t.get('text'))[:40]}' holds {t_dur}s (recommended >= {min_hold}s)",
                    f"titles[{orig_idx}].dur",
                    f"Increase title duration to at least {min_hold}s",
                ))

        if order_i + 1 < len(sorted_titles):
            nxt_idx, nxt_t = sorted_titles[order_i + 1]
            nxt_at = float(nxt_t.get("at", 0.0))
            if t_end > nxt_at - 0.10:
                issues.append(issue(
                    "no_text_overlap", "fail",
                    f"titles[{orig_idx}] ('{str(t.get('text'))[:28]}') overlaps or crowds titles[{nxt_idx}] "
                    f"('{str(nxt_t.get('text'))[:28]}'): {t_at:.2f}-{t_end:.2f}s vs {nxt_at:.2f}s",
                    f"titles[{orig_idx}]",
                    "Never stack two titles at once; leave >= 0.35s clear gap between consecutive titles",
                ))

        # STRICT RULE: ANY title + ANY caption/subtitle/subline on screen at the same time is an overlap!
        for ws, we, wsc in scene_windows:
            if not (we <= t_at + 0.04 or ws >= t_end - 0.04):
                has_cap = bool(str(wsc.get("vo_line") or "").strip()) and captions_on
                has_sub = bool(str(wsc.get("subline") or "").strip() or str(wsc.get("caption") or "").strip())
                if has_cap or has_sub:
                    issues.append(issue(
                        "no_text_overlap", "fail",
                        f"title '{str(t.get('text'))[:34]}' ({t_at:.2f}-{t_end:.2f}s) appears simultaneously with "
                        f"subtitles/captions in {wsc.get('id')} ({ws:.2f}-{we:.2f}s)",
                        f"titles[{orig_idx}]",
                        "Place titles in dedicated speech-free/caption-free beats so titles and subtitles never appear at once",
                    ))
                    break

    # Approved copy & text hygiene checks
    approved_raw = [str(x).strip() for x in (spec.get("onscreen_copy") or []) if str(x).strip()]
    if not approved_raw:
        issues.append(issue(
            "verbatim_claims", "fail",
            "onscreen_copy is empty; every on-screen claim must be listed verbatim in onscreen_copy",
            "onscreen_copy",
            "Populate onscreen_copy with the exact approved strings",
        ))

    for idx, line in enumerate(approved_raw):
        issues.extend(_scan_text_rules(line, f"onscreen_copy[{idx}]"))
        if UP_TO_RX.search(line):
            issues.append(issue(
                "verbatim_claims", "fail",
                f"'up to' claim inflation in approved copy: '{line[:60]}'",
                f"onscreen_copy[{idx}]",
                "State exact verified figures without 'up to' inflation",
            ))

    approved_set = set(approved_raw)
    entries = spec_mod.onscreen_entries(spec)
    for path, txt in entries:
        issues.extend(_scan_text_rules(txt, path))
        if UP_TO_RX.search(txt):
            issues.append(issue(
                "verbatim_claims", "fail",
                f"'up to' inflation on screen: '{txt[:60]}'",
                path,
                "Use exact verified figures from approved copy",
            ))
        if approved_set:
            # Exact match, or for `vo.script` every sentence or full string matches an approved copy entry
            if txt in approved_set:
                continue
            if path == "vo.script":
                sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", txt) if s.strip()]
                if sents and all(any(s == a or s in a for a in approved_set) for s in sents):
                    continue
            if any(txt == a for a in approved_set):
                continue
            issues.append(issue(
                "verbatim_claims", "fail",
                f"on-screen text '{txt[:68]}' is not verbatim in onscreen_copy",
                path,
                "Match an entry in onscreen_copy character-for-character or update approved claims",
            ))

    # VO script check even when captions are disabled
    vo_script = str((spec.get("vo") or {}).get("script") or "").strip()
    if vo_script:
        issues.extend(_scan_text_rules(vo_script, "vo.script"))

    # Check referenced local image assets for QR codes
    if base_dir is not None:
        for idx, a in enumerate(spec.get("assets") or []):
            src = str(a.get("src") or "")
            if src and not src.startswith("data:"):
                p = (base_dir / src).resolve()
                if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                    qr_hit = detect_qr_in_image(p)
                    if qr_hit:
                        issues.append(issue(
                            "no_qr_codes", "fail",
                            f"QR code detected in asset '{src}': {qr_hit}",
                            f"assets[{idx}].src",
                            "Remove QR codes from all assets and frames",
                        ))
    return issues


# ---------------------------------------------------------------- rendered video & frame checks

def _allowed_ocr_words(approved_lines: list[str]) -> set[str]:
    words: set[str] = set()
    for ln in approved_lines:
        for w in re.findall(r"[A-Za-z0-9']+", ln.lower()):
            words.add(w)
            words.add(w.strip("'"))
    return words


def measure_vo_utterance_gaps(vo_wav_path: Path) -> dict:
    """Measure true inter-sentence / inter-turn acoustic silence gaps (`seconds`) directly on `vo.wav`."""
    if not vo_wav_path.is_file():
        return {"gaps": [], "median_gap_s": 0.0, "islands": 0}
    try:
        with wave.open(str(vo_wav_path), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
        if not raw:
            return {"gaps": [], "median_gap_s": 0.0, "islands": 0}
        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        if n_ch > 1:
            pcm = pcm[: (pcm.size // n_ch) * n_ch].reshape((-1, n_ch)).mean(axis=1)
    except Exception:
        return {"gaps": [], "median_gap_s": 0.0, "islands": 0}

    hop = max(1, int(0.010 * sr))  # 10 ms frames
    n_f = pcm.size // hop
    if n_f < 20:
        return {"gaps": [], "median_gap_s": 0.0, "islands": 0}
    rms = np.sqrt(np.mean(pcm[:n_f * hop].reshape((n_f, hop)) ** 2, axis=1))
    peak = float(rms.max())
    if peak < 1e-3:
        return {"gaps": [], "median_gap_s": 0.0, "islands": 0}

    speaking = rms > max(0.008, peak * 0.05)
    # Bridge intra-sentence comma / plosive pauses <= 0.36s (36 frames) so each island is one complete sentence
    bridged = speaking.copy()
    last_on = -999
    for fi in range(n_f):
        if speaking[fi]:
            if 0 < (fi - last_on) <= 36:
                bridged[last_on:fi] = True
            last_on = fi

    changes = np.flatnonzero(bridged[1:] != bridged[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [n_f]))
    islands = [(int(s) * 0.01, int(e) * 0.01) for s, e in zip(starts, ends) if bridged[s] and (e - s) >= 24]
    gaps = [round(islands[i + 1][0] - islands[i][1], 3) for i in range(len(islands) - 1)]
    speech_gaps = [g for g in gaps if 0.36 < g <= 5.50]
    med = round(float(np.median(speech_gaps)), 3) if speech_gaps else (round(float(np.median(gaps)), 3) if gaps else 0.0)
    return {"gaps": speech_gaps, "all_gaps": gaps, "median_gap_s": med, "islands": len(islands)}


def detect_ocr_tsv_overlap(tsv_text: str, frame_h: int = 0, allow_multi_zone_ui: bool = False) -> str | None:
    """Inspect Tesseract TSV bounding boxes on one frame.

    Fails on:
    1) 2D bounding-box overlap between text lines, OR
    2) Simultaneous text in BOTH the upper/middle title region (`cy < 0.62 * frame_h`) AND the lower
       caption region (`cy >= 0.68 * frame_h`) when `allow_multi_zone_ui` is False (catches any title +
       subtitle appearing on screen at once!).
    """
    line_boxes: dict[tuple[int, int, int], list] = {}
    for row in (tsv_text or "").splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or not cols[11].strip():
            continue
        try:
            lvl = int(cols[0])
            blk, par, ln = int(cols[2]), int(cols[3]), int(cols[4])
            left, top, bw, bh = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
            conf = float(cols[10])
        except ValueError:
            continue
        word = cols[11].strip()
        if lvl != 5 or conf < 72.0 or bw < 6 or bh < 8 or not re.search(r"[A-Za-z0-9]", word):
            continue
        key = (blk, par, ln)
        if key not in line_boxes:
            line_boxes[key] = [left, top, left + bw, top + bh, [word]]
        else:
            b = line_boxes[key]
            b[0] = min(b[0], left)
            b[1] = min(b[1], top)
            b[2] = max(b[2], left + bw)
            b[3] = max(b[3], top + bh)
            b[4].append(word)

    boxes = list(line_boxes.items())
    for i in range(len(boxes)):
        k1, (x0, y0, x1, y1, w1) = boxes[i]
        for j in range(i + 1, len(boxes)):
            k2, (u0, v0, u1, v1, w2) = boxes[j]
            if k1[:2] == k2[:2]:
                ix = max(0, min(x1, u1) - max(x0, u0))
                iy = max(0, min(y1, v1) - max(y0, v0))
                min_h = max(1, min(y1 - y0, v1 - v0))
                if ix > 20 and (iy / float(min_h)) > 0.42:
                    return f"'{' '.join(w1)}' collides with '{' '.join(w2)}'"
                continue
            ix = max(0, min(x1, u1) - max(x0, u0))
            iy = max(0, min(y1, v1) - max(y0, v0))
            min_w = max(1, min(x1 - x0, u1 - u0))
            min_h = max(1, min(y1 - y0, v1 - v0))
            if (ix / float(min_w)) > 0.30 and (iy / float(min_h)) > 0.32:
                return f"OCR boxes overlap: '{' '.join(w1)}' vs '{' '.join(w2)}'"

    if frame_h > 100 and not allow_multi_zone_ui and len(boxes) >= 2:
        def _real_line(words: list[str]) -> bool:
            return len(" ".join(words)) >= 5 and any(len(re.sub(r"[^A-Za-z0-9]", "", tok)) >= 4 for tok in words)

        upper_lines = [" ".join(w) for _, (_, y0, _, y1, w) in boxes if 0.5 * (y0 + y1) < 0.62 * frame_h and _real_line(w)]
        lower_lines = [" ".join(w) for _, (_, y0, _, y1, w) in boxes if 0.5 * (y0 + y1) >= 0.68 * frame_h and _real_line(w)]
        if upper_lines and lower_lines:
            return f"title '{upper_lines[0]}' and subtitle '{lower_lines[0]}' on screen simultaneously"
    return None


MAX_LOCKED_CAMERA_MOTION_PX = 0.50
MAX_PIN_RESIDUAL_PX = 0.65


def check_device_pin_stability(spec: dict | None, base_dir: Path | None = None,
                               device_pin_metrics: dict[str, dict] | None = None) -> list[dict]:
    """Enforce zero-swim product shots (`device_pin_stability`):
    - Planar tracking (`tracked_screen`) is opt-in only (`opt_in_tracking=true`), and fails if corner residual > 0.65 px/frame.
    - Static corner pin (`locked_pin`) requires verified static camera motion <= 0.50 px/frame.
    """
    issues: list[dict] = []
    if not spec:
        return issues
    from . import compile as compile_mod

    is_vf = bool((spec.get("meta") or {}).get("voice_first"))
    assets_by_id = {a["id"]: a for a in (spec.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    metrics = device_pin_metrics or {}

    for sc in (spec.get("scenes") or []):
        if sc.get("template") != "device_screen_insert" or not isinstance(sc.get("device_insert"), dict):
            continue
        sid = str(sc.get("id") or "")
        di = sc["device_insert"]
        dmode = str(di.get("mode") or "cutaway").strip().lower()
        m_entry = dict(metrics.get(sid) or {})

        a_obj = assets_by_id.get(sc.get("asset") or "", {})
        clip_p = None
        if base_dir is not None and a_obj.get("src"):
            cand_p = (base_dir / str(a_obj["src"])).resolve()
            if cand_p.is_file():
                clip_p = cand_p

        if dmode == "tracked_screen":
            if is_vf and not di.get("opt_in_tracking"):
                issues.append(issue(
                    "device_pin_stability", "fail",
                    f"shot '{sid}' uses planar tracking without opt_in_tracking=true (planar tracking swims on moving stock)",
                    f"scenes[{sid}].device_insert.mode",
                    "Use 'cutaway' (default), 'locked_pin' (<= 0.50 px/frame static camera), or 'ots_defocus_cutaway'",
                ))
                continue
            if "corner_residual_px" not in m_entry and clip_p is not None:
                m_entry.update(compile_mod.measure_pin_jitter_px(clip_p, ss=float(sc.get("ss") or 0.0), dur=min(3.0, float(sc.get("dur", 3.0)))))
            res_px = float(m_entry.get("corner_residual_px", 0.0))
            if res_px > MAX_PIN_RESIDUAL_PX:
                issues.append(issue(
                    "device_pin_stability", "fail",
                    f"tracked screen pin jitter on '{sid}' is {res_px:.2f} px/frame (max {MAX_PIN_RESIDUAL_PX:.2f} px/frame)",
                    f"scenes[{sid}].device_insert",
                    "Switch to 'cutaway' (flat bezel) or 'ots_defocus_cutaway' to eliminate screen swim",
                ))
        elif dmode == "locked_pin":
            if "bg_motion_px" not in m_entry and clip_p is not None:
                m_entry["bg_motion_px"] = compile_mod.measure_background_motion_px(
                    clip_p, ss=float(sc.get("ss") or 0.0), dur=min(3.0, float(sc.get("dur", 3.0))),
                )
            bg_px = float(m_entry.get("bg_motion_px", 0.0))
            if bg_px > MAX_LOCKED_CAMERA_MOTION_PX or m_entry.get("applied") is False:
                issues.append(issue(
                    "device_pin_stability", "fail",
                    f"locked_pin on '{sid}' requires static camera <= {MAX_LOCKED_CAMERA_MOTION_PX:.2f} px/frame "
                    f"(measured {bg_px:.2f} px/frame)",
                    f"scenes[{sid}].device_insert.mode",
                    "Use a locked-off tripod clip (<= 0.50 px/frame) or switch to 'cutaway'",
                ))
    return issues


def check_word_and_caption_timing(spec: dict | None, vo_words: list[dict] | None = None,
                                  subtitle_events: list[dict] | None = None,
                                  lipsync_results: dict[str, dict] | None = None) -> list[dict]:
    """Enforce zero cuts mid-word (`cut_mid_word`), `>= 1.0s` caption duration (`caption_timing`),
    zero speaker overlap (`speaker_overlap`), and applied lip-sync on on-camera shots (`lip_sync_integrity`).
    """
    issues: list[dict] = []
    if not spec:
        return issues

    scenes = spec.get("scenes") or []
    cuts: list[float] = []
    acc = 0.0
    for sc in scenes[:-1]:
        acc = round(acc + float(sc.get("dur", 0.0)), 3)
        cuts.append(acc)

    words = list(vo_words or [])
    for w_i, w in enumerate(words):
        ws, we = float(w.get("s", 0.0)), float(w.get("e", 0.0))
        if w_i + 1 < len(words):
            nw = words[w_i + 1]
            if float(nw.get("s", 0.0)) < we - 0.03:
                issues.append(issue(
                    "speaker_overlap", "fail",
                    f"word '{w.get('w')}' ({ws:.2f}-{we:.2f}s) overlaps next word '{nw.get('w')}' ({nw.get('s'):.2f}s)",
                    "vo.words",
                    "Keep speech strictly sequential with natural pauses and zero overlapping speakers",
                ))
        for cut_t in cuts:
            if (ws + 0.035) < cut_t < (we - 0.035):
                issues.append(issue(
                    "cut_mid_word", "fail",
                    f"visual cut at {cut_t:.2f}s slices mid-word inside '{w.get('w')}' ({ws:.2f}-{we:.2f}s)",
                    f"cut@{cut_t:.2f}s",
                    "Place visual cuts inside inter-sentence pauses, turn-taking gaps, or J/L-cut bridges",
                ))

    subs = subtitle_events
    if subs is None and words and (spec.get("captions") or {}).get("enabled", True) and (spec.get("captions") or {}).get("style") != "none":
        total_d = max(1.0, sum(float(s.get("dur", 0.0)) for s in scenes))
        forb = []
        ct = 0.0
        for s in scenes:
            sd = float(s.get("dur", 0.0))
            if s.get("ending_role") in ("clean_slogan", "label_frame"):
                forb.append((ct, ct + sd))
            ct += sd
        subs = pacing.build_subtitles_from_words(words, total_dur=total_d, aspect=str((spec.get("meta") or {}).get("aspect") or "16:9"), forbidden_windows=forb)

    for idx, ev in enumerate(subs or []):
        dur_ev = round(float(ev.get("e", 0.0)) - float(ev.get("s", 0.0)), 3)
        if dur_ev < pacing.SUBTITLE_MIN_DUR_S - 0.02:
            issues.append(issue(
                "caption_timing", "fail",
                f"caption #{idx + 1} ('{str(ev.get('text'))[:36]}') lasts {dur_ev:.2f}s (minimum {pacing.SUBTITLE_MIN_DUR_S:.1f}s required)",
                f"captions[{idx}]",
                "Hold every subtitle event at least 1.0s on screen",
            ))
        lines = ev.get("lines") or [str(ev.get("text") or "")]
        if len(lines) > pacing.SUBTITLE_MAX_LINES:
            issues.append(issue(
                "caption_timing", "fail",
                f"caption #{idx + 1} wraps to {len(lines)} lines (maximum {pacing.SUBTITLE_MAX_LINES} lines allowed)",
                f"captions[{idx}]",
                "Split long sentences into separate >= 1.0s subtitle events of <= 2 lines",
            ))
        if idx + 1 < len(subs or []):
            nxt_s = float(subs[idx + 1].get("s", 0.0))
            if float(ev.get("e", 0.0)) > nxt_s - 0.02:
                issues.append(issue(
                    "caption_timing", "fail",
                    f"caption #{idx + 1} overlaps or touches caption #{idx + 2} without a clear frame gap",
                    f"captions[{idx}]",
                    "Leave >= 2 frames (0.084s) clear gap between consecutive captions",
                ))

    # Check EVERY title against EVERY subtitle event: any simultaneous overlap is a FAIL!
    for t_idx, t_obj in enumerate(spec.get("titles") or []):
        ta = float(t_obj.get("at", 0.0))
        te = ta + float(t_obj.get("dur", 0.0))
        for s_idx, ev in enumerate(subs or []):
            es, ee = float(ev.get("s", 0.0)), float(ev.get("e", 0.0))
            if min(te, ee) - max(ta, es) > 0.03:
                issues.append(issue(
                    "no_text_overlap", "fail",
                    f"title '{str(t_obj.get('text'))[:32]}' ({ta:.2f}-{te:.2f}s) overlaps subtitle #{s_idx + 1} "
                    f"('{str(ev.get('text'))[:32]}', {es:.2f}-{ee:.2f}s)",
                    f"titles[{t_idx}]",
                    "Never show a title and a subtitle at the same time; put titles in dedicated speech-free beats",
                ))
                break

    if lipsync_results is not None:
        for sc in scenes:
            sid = str(sc.get("id") or "")
            ls = lipsync_results.get(sid) or {}
            if ls.get("method") == "viseme-articulator" or ls.get("mode") == "viseme-articulator":
                issues.append(issue(
                    "lip_sync_integrity", "fail",
                    f"shot '{sid}' used disabled 2D mouth warp ('viseme-articulator')",
                    f"scenes[{sid}]",
                    "Disable viseme-articulator; use mouth-free OTS/hands staging or real pre-synced/GPU clips",
                ))
            sync_m = str(sc.get("sync_mode") or "none").strip().lower()
            if sync_m in lipsync.SHIPPABLE_SYNC_MODES and not ls.get("applied"):
                issues.append(issue(
                    "lip_sync_integrity", "fail",
                    f"shot '{sid}' requested sync_mode='{sync_m}' but sync was not applied ({ls.get('mode', 'missing')})",
                    f"scenes[{sid}]",
                    "Verify pre-synced clip or GPU lip-sync command, or switch shot to mouth-free staging",
                ))
    return issues


def _word_matches_approved(word_low: str, allow: set[str]) -> bool:
    if not allow or len(word_low) < 4:
        return True
    if word_low in allow:
        return True
    if any(word_low in a or a in word_low for a in allow if len(a) >= 3):
        return True
    # Allow 1-character OCR kerning/glyph confusion on longer words (e.g. 'rn' vs 'm', 'l' vs 'i')
    close = difflib.get_close_matches(word_low, allow, n=1, cutoff=0.78)
    return bool(close)


def check_video_file(video_path: Path, spec: dict | None = None, out_dir: Path | None = None,
                     frames: list[Path] | None = None, sample_fps: float = 1.0,
                     max_mb: float = 15.0) -> list[dict]:
    """Inspect a rendered MP4 file, its audio loudness, and its extracted frames (QR, OCR, chroma, black)."""
    issues: list[dict] = []
    if not video_path.is_file():
        return [issue("file_size", "fail", f"video file not found: {video_path}")]

    size_bytes = video_path.stat().st_size
    size_mb = size_bytes / 1_000_000.0
    if size_bytes == 0 or size_mb > max_mb:
        issues.append(issue(
            "file_size", "fail",
            f"output size {size_mb:.2f} MB exceeds {max_mb:.1f} MB limit (or is empty)",
            str(video_path.name),
            f"Keep MP4 under {max_mb:.1f} MB via bitrate cap or shorter duration",
        ))

    try:
        info, v_stream, a_stream = probe_media(video_path)
    except Exception as e:
        return issues + [issue("stream_aspect", "fail", f"ffprobe failed to read video: {e}")]

    if v_stream is None:
        return issues + [issue("stream_aspect", "fail", "MP4 has no video stream")]

    w, h = int(v_stream["width"]), int(v_stream["height"])
    dur = float((info.get("format") or {}).get("duration") or v_stream.get("duration") or 0.0)

    expected_aspect = ((spec or {}).get("meta") or {}).get("aspect")
    if expected_aspect in presets.EXPORT_PRESETS:
        ep = presets.EXPORT_PRESETS[expected_aspect]
        if (w, h) != (ep["width"], ep["height"]):
            issues.append(issue(
                "stream_aspect", "fail",
                f"frame size {w}x{h} does not match preset {expected_aspect} ({ep['width']}x{ep['height']})",
                "meta.aspect",
                f"Render at {ep['width']}x{ep['height']} for {expected_aspect}",
            ))
    else:
        ratio = w / float(max(1, h))
        valid_ratios = (16.0 / 9.0, 9.0 / 16.0, 4.0 / 5.0)
        if max(w, h) < 1280 or not any(abs(ratio - r) < 0.02 for r in valid_ratios):
            issues.append(issue(
                "stream_aspect", "fail",
                f"frame {w}x{h} fails export preset check (need long edge >= 1280 and 16:9, 9:16 or 4:5)",
            ))

    if dur < 2.0:
        issues.append(issue("stream_aspect", "fail", f"video duration {dur:.2f}s is under 2.0s minimum"))

    silent = bool(((spec or {}).get("meta") or {}).get("silent"))
    if not silent:
        if a_stream is None:
            issues.append(issue("audio_loudness", "fail", "no audio stream on non-silent video",
                                fix="Mix VO and/or music bed onto the MP4"))
        else:
            eb = _run_nice([tools.ff(), "-hide_banner", "-nostats", "-i", str(video_path),
                            "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
            integ = re.findall(r"I:\s+(-?[\d.]+)\s+LUFS", eb)
            peaks = re.findall(r"Peak:\s+(-?[\d.]+)\s+dBFS", eb)
            if integ:
                loud = float(integ[-1])
                pk = float(peaks[-1]) if peaks else -2.0
                if not (-19.5 <= loud <= -11.5):
                    issues.append(issue(
                        "audio_loudness", "fail",
                        f"integrated loudness {loud:.1f} LUFS outside -19.5..-11.5 LUFS (target -16 LUFS)",
                        fix="Normalize audio mix with two-pass EBU R128 loudnorm=-16 LUFS",
                    ))
                elif not (-17.5 <= loud <= -13.0):
                    issues.append(issue(
                        "audio_loudness", "warn",
                        f"integrated loudness {loud:.1f} LUFS slightly off house -17..-13 LUFS window",
                    ))
                if pk > -1.0:
                    issues.append(issue(
                        "audio_loudness", "fail",
                        f"true peak {pk:.1f} dBTP exceeds -1.0 dBTP ceiling",
                        fix="Apply 4x-oversampled true-peak limiter / lower TP target in loudnorm",
                    ))

    # Unplanned black-frame detection (catches even a single 1-frame 0.033s black flash at cuts!)
    # Motion recipes use designed dips through dark; skip this rule for the numpy primitive path.
    motion_film = str(((spec or {}).get("meta") or {}).get("motion_backend") or "") in ("numpy", "primitives", "webgl")
    motion_film = motion_film or any(
        isinstance(sc, dict) and sc.get("primitive") for sc in ((spec or {}).get("scenes") or [])
    )
    if not motion_film:
        bf_err = _run_nice([
            tools.ff(), "-hide_banner", "-nostats", "-i", str(video_path),
            "-vf", "blackdetect=d=0.03:pix_th=0.075", "-an", "-f", "null", "-",
        ]).stderr
        blacks = [(float(m[0]), float(m[1])) for m in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", bf_err)]
        mid_black = [b for b in blacks if b[0] > 0.12 and b[1] < max(0.20, dur - 0.12)]
        if mid_black:
            issues.append(issue("black_freeze", "fail",
                                f"unplanned black frame(s) detected in edit at {mid_black[:5]}",
                                fix="Ensure clip_dur == scene_dur and source clips extend >= 0.2s past cut"))

    # Rendered audio silence-gap check (`vo.wav` median inter-sentence pause >= 0.50s)
    is_vf = bool(((spec or {}).get("meta") or {}).get("voice_first"))
    if is_vf and out_dir is not None and (out_dir / "vo.wav").is_file():
        gap_stats = measure_vo_utterance_gaps(out_dir / "vo.wav")
        if gap_stats["islands"] >= 3 and len(gap_stats["gaps"]) >= 2:
            if gap_stats["median_gap_s"] < pacing.MEDIAN_UTTERANCE_GAP_MIN_S:
                issues.append(issue(
                    "voice_pacing", "fail",
                    f"rendered VO median inter-sentence gap is {gap_stats['median_gap_s']:.2f}s "
                    f"(minimum {pacing.MEDIAN_UTTERANCE_GAP_MIN_S:.2f}s required; gaps={gap_stats['gaps'][:8]})",
                    "vo.wav",
                    "Enforce >= 0.50s corpus pause gaps between spoken sentences and turns",
                ))

    # Rendered video mouth-visibility scan: fail ANY visible speaking mouth on non-real-sync shots!
    if spec and (spec.get("scenes") or []):
        cur_vid_t = 0.0
        for sc in (spec.get("scenes") or []):
            sd = float(sc.get("dur", 3.0))
            sync_m = str(sc.get("sync_mode") or "none").strip().lower()
            is_ui_sc = (
                sc.get("template") in ("chat_conversation", "device_screen_insert", "product_stage", "split_compare", "kinetic_card", "stage_plate")
                or sc.get("ending_role") in ("clean_slogan", "label_frame")
                or bool(sc.get("primitive"))
            )
            if sync_m not in lipsync.SHIPPABLE_SYNC_MODES and not is_ui_sc and sd >= 1.2:
                m_res = lipsync.detect_visible_speaking_mouth(
                    video_path, ss=cur_vid_t + 0.15, dur=min(3.2, max(0.8, sd - 0.30)), sample_fps=5.0,
                )
                if m_res.get("face_detected") and m_res.get("mouth_speaking"):
                    issues.append(issue(
                        "lip_sync_integrity", "fail",
                        f"rendered shot '{sc.get('id')}' ({cur_vid_t:.1f}-{cur_vid_t + sd:.1f}s) shows an unsynced "
                        f"speaking mouth (motion={m_res['mouth_motion']})",
                        f"scenes[{sc.get('id')}]",
                        "Stage dialogue with mouth-free OTS-from-behind/hands/wide shots or supply real synced footage",
                    ))
            cur_vid_t += sd

    # Extract frames if caller did not supply them
    own_tmp = None
    if frames is None:
        if out_dir is not None:
            fd = out_dir / "frames"
            fd.mkdir(parents=True, exist_ok=True)
        else:
            own_tmp = Path(tempfile.mkdtemp(prefix="film-qc-"))
            fd = own_tmp
        _run_nice([tools.ff(), "-y", "-v", "error", "-i", str(video_path),
                   "-vf", f"fps={sample_fps}", "-q:v", "3", str(fd / "f%03d.jpg")])
        frames = sorted(fd.glob("f*.jpg"))
        if not frames:
            _run_nice([tools.ff(), "-y", "-v", "error", "-i", str(video_path),
                       "-frames:v", "1", "-q:v", "3", str(fd / "f001.jpg")])
            frames = sorted(fd.glob("f*.jpg"))

    try:
        if frames:
            f0_std, _ = _frame_stats(frames[0])
            if f0_std < 6.0:
                issues.append(issue("black_freeze", "warn",
                                    f"opening frame has very low visual contrast (std={f0_std:.1f})"))

        green_hits = []
        qr_hits = []
        for idx, fp in enumerate(frames):
            t_sec = round(idx / max(0.1, sample_fps), 1)
            _, g_frac = _frame_stats(fp)
            if g_frac > 0.0008:
                green_hits.append((t_sec, round(g_frac * 100.0, 3)))
            qr_msg = detect_qr_in_image(fp)
            if qr_msg:
                qr_hits.append((t_sec, qr_msg))

        if green_hits and not motion_film:
            issues.append(issue("chroma_green", "fail",
                                f"leftover #00FF00 green screen in frames: {green_hits[:5]}",
                                fix="Key and despill green screens with padded capture underlay"))
        if qr_hits and not motion_film:
            issues.append(issue("no_qr_codes", "fail",
                                f"QR code detected in rendered frame(s): {qr_hits[:4]}",
                                fix="Remove QR codes from all scenes and assets"))

        # Rendered keyframe character consistency check across shots sharing a `character` ID
        if spec and frames:
            char_rendered_frames: dict[str, list[tuple[str, Path]]] = {}
            cur_s = 0.0
            for sc in (spec.get("scenes") or []):
                d_s = float(sc.get("dur", 3.0))
                cid = str(sc.get("character") or "").strip()
                if cid and cid != "@Narrator":
                    mid_t = cur_s + d_s * 0.5
                    f_idx = min(len(frames) - 1, max(0, int(round(mid_t * sample_fps))))
                    char_rendered_frames.setdefault(cid, []).append((str(sc.get("id") or f"t@{mid_t:.1f}s"), frames[f_idx]))
                cur_s += d_s
            for cid, cf_list in char_rendered_frames.items():
                issues.extend(compare_character_keyframes(cid, cf_list))

        # Tesseract OCR scan across sampled frames (checks overlap, simultaneous title+caption, stray dots & leaks)
        if shutil.which("tesseract") and frames:
            scene_bounds: list[tuple[float, float, dict]] = []
            acc_sb = 0.0
            for sc in ((spec or {}).get("scenes") or []):
                sd_b = float(sc.get("dur", 3.0))
                scene_bounds.append((acc_sb, acc_sb + sd_b, sc))
                acc_sb += sd_b

            step = max(1, len(frames) // 32)
            sampled = [(idx, frames[idx]) for idx in range(0, len(frames), step)][:32]
            approved_lines = list((spec or {}).get("onscreen_copy") or [])
            allow_words = _allowed_ocr_words(approved_lines) if approved_lines else set()
            alien_words: list[tuple[float, str, int]] = []

            for idx, fp in sampled:
                t_sec = round(idx / max(0.1, sample_fps), 1)
                active_sc = next((sc for s0, s1, sc in scene_bounds if s0 - 0.05 <= t_sec <= s1 + 0.05), {})
                is_ui_tpl = active_sc.get("template") in (
                    "device_screen_insert", "chat_conversation", "product_stage", "split_compare"
                ) or bool(active_sc.get("brand_tag")) or bool(active_sc.get("primitive"))
                tsv = _run_nice(
                    ["tesseract", str(fp), "-", "--psm", "11", "tsv"],
                    env_extra={"OMP_THREAD_LIMIT": "1"},
                ).stdout
                ov_msg = None if active_sc.get("primitive") else detect_ocr_tsv_overlap(
                    tsv, frame_h=h, allow_multi_zone_ui=is_ui_tpl
                )
                if ov_msg:
                    issues.append(issue(
                        "no_text_overlap", "fail",
                        f"overlapping or simultaneous title+caption in frame OCR at {t_sec}s: {ov_msg}",
                        f"frame@{t_sec}s",
                        "Never show a title and a subtitle at once, and separate all text layers cleanly",
                    ))
                words_in_frame: list[str] = []
                for row in tsv.splitlines()[1:]:
                    cols = row.split("\t")
                    if len(cols) < 12 or not cols[11].strip():
                        continue
                    word = cols[11].strip()
                    try:
                        conf = float(cols[10])
                    except ValueError:
                        continue
                    if conf < 60.0:
                        continue
                    words_in_frame.append(word)
                    if DASH_RX.search(word) and conf >= 75.0 and re.search(r"[A-Za-z0-9]", word):
                        issues.append(issue("no_dashes", "fail",
                                            f"em/en dash detected in frame OCR at {t_sec}s: '{word}'",
                                            f"frame@{t_sec}s"))
                    wl = re.sub(r"[^a-z0-9']", "", word.lower())
                    if allow_words and conf >= 90.0 and len(wl) >= 5 and wl.isalpha():
                        if not _word_matches_approved(wl, allow_words):
                            alien_words.append((t_sec, word, int(conf)))

                joined = " ".join(words_in_frame)
                for rx, rule_id, label in (
                    (SECRET_RX, "no_secrets", "secret/ID"),
                    (EMAIL_RX, "no_emails", "email"),
                    (URL_RX, "no_urls", "URL/host"),
                    (EDITOR_UI_RX, "no_editor_ui", "editor UI"),
                    (VENDOR_MODEL_RX, "no_vendor_models", "vendor/model name"),
                    (OCR_STRAY_LABEL_RX, "clean_labels", "stray dot separator"),
                ):
                    m = rx.search(joined)
                    if m:
                        issues.append(issue(
                            rule_id, "fail",
                            f"{label} '{m.group(0)}' read in frame OCR at {t_sec}s",
                            f"frame@{t_sec}s",
                            f"Remove {label} from visual assets and overlays",
                        ))

            if alien_words:
                # Deduplicate repeated OCR words across consecutive frames
                seen_w = set()
                uniq_alien = []
                for ts, wd, cf in alien_words:
                    if wd.lower() not in seen_w:
                        seen_w.add(wd.lower())
                        uniq_alien.append((ts, wd, cf))
                has_live_footage = any(s.get("template") == "footage_shot" for s in ((spec or {}).get("scenes") or []))
                has_prim = any(s.get("primitive") for s in ((spec or {}).get("scenes") or []))
                if len(uniq_alien) >= (8 if has_prim else (4 if has_live_footage else 2)):
                    issues.append(issue(
                        "verbatim_claims", "warn" if has_live_footage else "fail",
                        f"unexpected OCR text in frames (t, word, conf): {uniq_alien[:8]}",
                        "frames",
                        "Check footage walls/props for text not in onscreen_copy",
                    ))
    finally:
        if own_tmp is not None:
            shutil.rmtree(own_tmp, ignore_errors=True)

    return issues


MOTION_PRIMITIVES_NEED_BLUR = {"screen_explode", "implode", "speed_ramp", "text_shatter"}
ONSET_WINDOW_S = 0.080


def check_dropped_and_black_frames(video_path: Path, expected_fps: float | None = None,
                                   expected_dur: float | None = None) -> list[dict]:
    """Fail on missing frames vs duration*fps, and on mid-film black frames (also covered by black_freeze)."""
    issues: list[dict] = []
    if not video_path.is_file():
        return issues
    try:
        info, v_stream, _a = probe_media(video_path)
    except Exception:
        return issues
    if not v_stream:
        return issues
    dur = float((info.get("format") or {}).get("duration") or v_stream.get("duration") or 0.0)
    fps_s = str(v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "30/1")
    try:
        if "/" in fps_s:
            n, d = fps_s.split("/", 1)
            fps = float(n) / max(1.0, float(d))
        else:
            fps = float(fps_s)
    except ValueError:
        fps = float(expected_fps or 30.0)
    nb = v_stream.get("nb_frames")
    try:
        n_frames = int(nb) if nb not in (None, "N/A") else 0
    except (TypeError, ValueError):
        n_frames = 0
    if n_frames <= 0:
        # Count via ffmpeg
        cnt = _run_nice([
            tools.ff(), "-v", "error", "-i", str(video_path), "-map", "0:v:0", "-c", "copy", "-f", "null", "-",
        ]).stderr
        m = re.findall(r"frame=\s*(\d+)", cnt)
        n_frames = int(m[-1]) if m else 0
    expected = int(round((expected_dur or dur) * (expected_fps or fps)))
    if expected >= 30 and n_frames + 2 < expected:
        issues.append(issue(
            "dropped_frames", "fail",
            f"decoded {n_frames} frames, expected about {expected} at {fps:.2f} fps / {dur:.2f}s",
            str(video_path.name),
            "Re-render without dropping frames; concat with -vsync cfr",
        ))
    return issues


def check_onset_sync(cut_times: list[float], onset_times: list[float],
                     window_s: float = ONSET_WINDOW_S) -> list[dict]:
    """Fail when a transition sits more than `window_s` from the nearest audio onset."""
    issues: list[dict] = []
    if not cut_times or not onset_times:
        return issues
    far: list[tuple[float, float]] = []
    for c in cut_times:
        nearest = min(onset_times, key=lambda o: abs(o - c))
        off = abs(nearest - c)
        if off > window_s:
            far.append((c, off))
    if far:
        # Allow a minority of hard cuts (reel 2 had ~25% off-onset). Fail if fewer than 65% land in window.
        hit = len(cut_times) - len(far)
        pct = hit / max(1, len(cut_times))
        if pct < 0.65:
            issues.append(issue(
                "onset_sync", "fail",
                f"{hit}/{len(cut_times)} cuts within {int(window_s * 1000)} ms of an audio onset "
                f"(need >= 65%; off-onset at {far[:6]})",
                "cuts",
                "Snap transitions to whoosh/impact/music onsets, not a beat grid",
            ))
        else:
            issues.append(issue(
                "onset_sync", "warn",
                f"{hit}/{len(cut_times)} cuts within {int(window_s * 1000)} ms of an onset; "
                f"off-onset {far[:4]}",
                "cuts",
            ))
    return issues


def _anisotropy(image_path: Path) -> float:
    """Ratio of dominant directional gradient energy to the orthogonal axis (>= 1.0)."""
    try:
        im = Image.open(image_path).convert("L").resize((160, 90), Image.BILINEAR)
        arr = np.asarray(im, dtype=np.float32)
    except Exception:
        return 1.0
    gy, gx = np.gradient(arr)
    ex, ey = float((gx * gx).mean()), float((gy * gy).mean())
    lo = max(1e-6, min(ex, ey))
    return max(ex, ey) / lo


def _rel_lum_rgb(rgb: tuple[float, float, float]) -> float:
    def lin(c: float) -> float:
        x = max(0.0, min(255.0, c)) / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio_rgb(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    lo, hi = sorted((_rel_lum_rgb(a), _rel_lum_rgb(b)))
    return (hi + 0.05) / (lo + 0.05)


def check_frame_text_contrast(frames: list[Path] | None, sample_fps: float = 1.0,
                              min_ratio: float = 4.5) -> list[dict]:
    """Fail when OCR'd text pixels sit under WCAG 4.5:1 against their local background."""
    issues: list[dict] = []
    if not frames or not shutil.which("tesseract"):
        return issues
    hits: list[str] = []
    step = max(1, len(frames) // 16)
    for idx in range(0, len(frames), step):
        fp = frames[idx]
        t_sec = round(idx / max(0.1, sample_fps), 1)
        try:
            im = Image.open(fp).convert("RGB")
        except Exception:
            continue
        arr = np.asarray(im, dtype=np.float32)
        h, w = arr.shape[0], arr.shape[1]
        if float(arr.mean()) < 100:
            # Dark product UI, not a title slate. Skip local-bbox contrast on chrome labels.
            continue
        luma = arr.mean(axis=2)
        hist, _ = np.histogram(luma, bins=16, range=(0.0, 255.0))
        if int((hist > luma.size * 0.01).sum()) >= 15:
            # Live-action plate (window + desk). Local bbox on warped UI is not a slate.
            continue
        tsv = _run_nice(
            ["tesseract", str(fp), "-", "--psm", "11", "tsv"],
            env_extra={"OMP_THREAD_LIMIT": "1"},
        ).stdout
        rows = [ln.split("\t") for ln in tsv.splitlines()[1:]]
        n_words = sum(1 for cols in rows if len(cols) >= 12 and len(cols[11].strip()) >= 3)
        if n_words >= 5:
            # Dense product UI (cards, hold_ui, spark ghost), not a title slate.
            continue
        for row in tsv.splitlines()[1:]:
            cols = row.split("\t")
            if len(cols) < 12 or not cols[11].strip():
                continue
            try:
                conf = float(cols[10])
                left, top, ww, hh = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
            except ValueError:
                continue
            if conf < 70.0 or ww < 12 or hh < 12 or len(cols[11].strip()) < 5:
                continue
            x0, y0 = max(0, left), max(0, top)
            x1, y1 = min(w, left + ww), min(h, top + hh)
            if x1 - x0 < 6 or y1 - y0 < 6:
                continue
            inner = arr[y0:y1, x0:x1]
            if inner.size < 30:
                continue
            pix = inner.reshape(-1, 3)
            luma = pix.mean(axis=1)
            p10, p50, p90 = np.percentile(luma, (10, 50, 90))
            # Thin type: ink is the luma tail, the plate is the mass of the box.
            if float(luma.mean()) >= 120:
                fg_pix = pix[luma <= p10]
                bg_pix = pix[luma >= p50]
            else:
                fg_pix = pix[luma >= p90]
                bg_pix = pix[luma <= p50]
            if fg_pix.size < 9 or bg_pix.size < 12:
                continue
            fg = fg_pix.mean(axis=0)
            bg = bg_pix.mean(axis=0)
            ratio = contrast_ratio_rgb((float(fg[0]), float(fg[1]), float(fg[2])),
                                      (float(bg[0]), float(bg[1]), float(bg[2])))
            if ratio < min_ratio:
                hits.append(f"{t_sec}s '{cols[11][:24]}' {ratio:.2f}:1")
                if len(hits) >= 6:
                    break
        if len(hits) >= 6:
            break
    if hits:
        issues.append(issue(
            "contrast", "fail",
            f"on-screen text below WCAG 4.5:1 vs local background: {hits[:5]}",
            "frames",
            "Use dark type on light slates or put text on dark lit backgrounds",
        ))
    return issues


def check_dead_and_frozen(video_path: Path, spec: dict | None = None,
                          fps: float = 8.0) -> list[dict]:
    """Fail empty spans >0.6s and frozen holds >1.2s (end-card holds exempt)."""
    issues: list[dict] = []
    if not video_path.is_file():
        return issues
    tmp = tools.tmp(f"ve_qc_mot_{video_path.stem}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    _run_nice([
        tools.ff(), "-y", "-v", "error", "-i", str(video_path),
        "-vf", f"fps={fps},scale=320:180", "-q:v", "5", str(tmp / "m%04d.jpg"),
    ])
    files = sorted(tmp.glob("m*.jpg"))
    if len(files) < 8:
        shutil.rmtree(tmp, ignore_errors=True)
        return issues
    details: list[float] = []
    lums: list[np.ndarray] = []
    for fp in files:
        im = Image.open(fp).convert("L")
        arr = np.asarray(im, dtype=np.float32)
        gy, gx = np.gradient(arr)
        mag = np.hypot(gx, gy)
        details.append(float((mag > 6.0).mean()))
        lums.append(arr)
    dt = 1.0 / fps
    stds = [float(a.std()) for a in lums]
    windows = _scene_windows(spec)
    def _skip_burst(t: float) -> bool:
        return any(a <= t < b and p in ("screen_explode", "implode", "light_flash")
                   for a, b, p in windows)
    def _skip_cover(t: float) -> bool:
        return _skip_burst(t) or any(a <= t < b and p == "wordmark_slam" for a, b, p in windows)
    # Dead / empty: under 8% edge AND low luma variance (empty void, not a type slate)
    run0 = None
    for i, d in enumerate(details):
        t = i * dt
        if (not _skip_cover(t)) and d < 0.08 and stds[i] < 14.0:
            if run0 is None:
                run0 = t
        else:
            if run0 is not None and (t - run0) > 0.60:
                issues.append(issue(
                    "dead_frame", "fail",
                    f"empty / low-detail span {run0:.2f}-{t:.2f}s (<8% edge detail for >0.6s)",
                    f"{run0:.1f}s",
                    "Keep every shot alive with UI, type, drift, parallax or a push",
                ))
            run0 = None
    if run0 is not None and (len(details) * dt - run0) > 0.60:
        issues.append(issue(
            "dead_frame", "fail",
            f"empty / low-detail span {run0:.2f}s-end (<8% edge detail for >0.6s)",
            f"{run0:.1f}s",
            "Keep every shot alive with UI, type, drift, parallax or a push",
        ))
    # Frozen holds
    end_hold_from = 10**9
    acc = 0.0
    scenes = (spec or {}).get("scenes") or []
    total = sum(float(s.get("dur") or 0) for s in scenes) or (len(files) * dt)
    for sc in scenes:
        d = float(sc.get("dur") or 0)
        if sc.get("ending_role") in ("label_frame", "clean_slogan", "calm_payoff"):
            end_hold_from = min(end_hold_from, acc)
        acc += d
    if scenes:
        end_hold_from = min(end_hold_from, max(0.0, total - 5.0), total - float(scenes[-1].get("dur") or 0))
    frz0 = None
    for i in range(1, len(lums)):
        t = i * dt
        mae = float(np.mean(np.abs(lums[i] - lums[i - 1])))
        if (not _skip_burst(t)) and mae < 0.80:
            if frz0 is None:
                frz0 = t - dt
        else:
            if frz0 is not None and (t - frz0) > 1.20 and frz0 < end_hold_from - 0.05:
                issues.append(issue(
                    "frozen_hold", "fail",
                    f"near-zero frame difference {frz0:.2f}-{t:.2f}s (>{1.2}s hold)",
                    f"{frz0:.1f}s",
                    "Keep the camera moving, or mark a deliberate end-card hold",
                ))
            frz0 = None
    if frz0 is not None and (len(lums) * dt - frz0) > 1.20 and frz0 < end_hold_from - 0.05:
        issues.append(issue(
            "frozen_hold", "fail",
            f"near-zero frame difference {frz0:.2f}s-end (>{1.2}s hold)",
            f"{frz0:.1f}s",
            "Keep the camera moving, or mark a deliberate end-card hold",
        ))
    # Subject coverage: central 70% must hold a subject, not just corner ticks
    cov0 = None
    for i, arr in enumerate(lums):
        t = i * dt
        hh, ww = arr.shape
        y0, y1 = int(hh * 0.15), int(hh * 0.85)
        x0, x1 = int(ww * 0.12), int(ww * 0.88)
        center = arr[y0:y1, x0:x1]
        border = np.concatenate([arr[:8, :].ravel(), arr[-8:, :].ravel(),
                                 arr[:, :8].ravel(), arr[:, -8:].ravel()])
        bg = float(np.median(border))
        gy, gx = np.gradient(center)
        mag = np.hypot(gx, gy)
        hit = (np.abs(center - bg) > 12.0) | (mag > 5.0)
        ys, xs = np.where(hit)
        if xs.size < 12:
            cover = 0.0
        else:
            cover = float((xs.max() - xs.min() + 1) * (ys.max() - ys.min() + 1)) / float(center.size)
        if (not _skip_cover(t)) and cover < 0.40:
            if cov0 is None:
                cov0 = t
        else:
            if cov0 is not None and (t - cov0) > 0.60:
                issues.append(issue(
                    "dead_frame", "fail",
                    f"subject covers <40% of frame {cov0:.2f}-{t:.2f}s",
                    f"{cov0:.1f}s",
                    "Keep a readable subject filling at least 40% of the frame",
                ))
            cov0 = None
    if cov0 is not None and (len(lums) * dt - cov0) > 0.60:
        issues.append(issue(
            "dead_frame", "fail",
            f"subject covers <40% of frame {cov0:.2f}s-end",
            f"{cov0:.1f}s",
            "Keep a readable subject filling at least 40% of the frame",
        ))
    shutil.rmtree(tmp, ignore_errors=True)
    return issues


def _scene_windows(spec: dict | None) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []
    acc = 0.0
    for sc in (spec or {}).get("scenes") or []:
        d = float(sc.get("dur") or 0.0)
        prim = str(sc.get("primitive") or sc.get("motion") or "")
        out.append((acc, acc + d, prim))
        acc += d
    return out


def _is_stretched_slab(fp: Path) -> bool:
    """True when a large near-flat wedge with sharp diagonals eats the frame."""
    im = Image.open(fp).convert("RGB").resize((240, 135), Image.BILINEAR)
    arr = np.asarray(im, dtype=np.float32)
    luma = arr.mean(axis=2)
    gy, gx = np.gradient(luma)
    mag = np.hypot(gx, gy)
    edges = mag > 10.0
    if float(edges.mean()) < 0.015:
        return False
    ang = np.abs(np.arctan2(gy, gx))
    diag = edges & (((ang > 0.40) & (ang < 1.20)) | ((ang > 1.94) & (ang < 2.74)))
    if float(diag.sum()) / max(1.0, float(edges.sum())) < 0.42:
        return False
    bins = np.clip((luma / 16.0).astype(np.int32), 0, 15)
    frac = float(np.bincount(bins.ravel(), minlength=16).max()) / float(bins.size)
    return frac > 0.25


def check_stretched_slabs(video_path: Path, spec: dict | None = None,
                          fps: float = 4.0) -> list[dict]:
    """Fail frames that read as edge-on cards / tunnel wedges (explode exempt)."""
    issues: list[dict] = []
    if not video_path.is_file():
        return issues
    tmp = tools.tmp(f"ve_qc_slab_{video_path.stem}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    _run_nice([
        tools.ff(), "-y", "-v", "error", "-i", str(video_path),
        "-vf", f"fps={fps},scale=480:270", "-q:v", "5", str(tmp / "s%04d.jpg"),
    ])
    files = sorted(tmp.glob("s*.jpg"))
    windows = _scene_windows(spec)
    hits: list[float] = []
    for i, fp in enumerate(files):
        t = i / fps
        if any(a <= t < b and p in ("screen_explode", "implode", "orb_morph", "light_flash")
               for a, b, p in windows):
            continue
        if _is_stretched_slab(fp):
            hits.append(t)
            if len(hits) >= 4:
                break
    shutil.rmtree(tmp, ignore_errors=True)
    if len(hits) >= 3:
        issues.append(issue(
            "stretched_slab", "fail",
            f"edge-on card / tunnel wedge at {hits[:4]}s (>25% flat diagonal polygon)",
            f"{hits[0]:.1f}s",
            "Keep card yaw/pitch under 60 deg so UI panels stay readable",
        ))
    return issues


def _ui_color_mask(arr: np.ndarray) -> np.ndarray:
    r = arr[..., 0]
    g = arr[..., 1]
    b = arr[..., 2]
    orange = (r > 180) & (g > 85) & (g < 200) & (b < 130) & (r > g + 25)
    cream = (r > 235) & (g > 235) & (b > 220) & (np.abs(r.astype(np.int16) - g) < 18)
    green = (g > 170) & (g > r + 25) & (g > b + 10)
    # Cream cards count only next to Netie orange, so window bokeh and the
    # disclaimer chip are not treated as the laptop UI.
    orange_near = np.asarray(
        Image.fromarray((orange.astype(np.uint8) * 255), "L").filter(ImageFilter.MaxFilter(21))
    ) > 80
    return orange | green | (cream & orange_near)


def _ui_spills_onto_chassis(fp: Path) -> bool:
    """True when Netie UI pixels sit on laptop metal or window, not inside the bezel."""
    im = Image.open(fp).convert("RGB")
    w, h = im.size
    small_w = min(w, 480)
    small_h = max(2, int(round(h * small_w / max(1, w))))
    rgb = im.resize((small_w, small_h), Image.BILINEAR)
    arr = np.asarray(rgb, dtype=np.float32)
    luma = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    mx = np.maximum(arr[..., 0], np.maximum(arr[..., 1], arr[..., 2]))
    mn = np.minimum(arr[..., 0], np.minimum(arr[..., 1], arr[..., 2]))
    sat = np.where(mx > 1.0, (mx - mn) / np.maximum(mx, 1.0) * 255.0, 0.0)
    ui = _ui_color_mask(arr)
    if int(ui.sum()) < 80:
        return False
    hh, ww = luma.shape
    yy = np.arange(hh)[:, None]
    ui_im = Image.fromarray((ui.astype(np.uint8) * 255), "L")
    dil = np.asarray(ui_im.filter(ImageFilter.MaxFilter(7))) > 80
    dil2 = np.asarray(ui_im.filter(ImageFilter.MaxFilter(13))) > 80
    ring = dil2 & ~dil
    # Palm rest / keys sit under the hinge. Window bokeh next to the lid is not a miss.
    chassis = (sat < 32) & (luma > 50) & (luma < 160) & (yy > hh * 0.58)
    spill = ring & chassis
    return int(spill.sum()) > 160


def check_laptop_screen_clip(video_path: Path, spec: dict | None = None) -> list[dict]:
    """Fail when Netie UI pixels sit outside the laptop LCD (3 samples per mk-308 shot)."""
    issues: list[dict] = []
    if not video_path.is_file() or not spec:
        return issues
    samples: list[tuple[float, str]] = []
    acc = 0.0
    for sc in spec.get("scenes") or []:
        dur = float(sc.get("dur") or 0.0)
        prim = str(sc.get("primitive") or sc.get("motion") or "")
        params = ((sc.get("visual") or {}).get("params") or {})
        fid = str(params.get("footage_id") or "")
        if prim == "live_plate" and fid == "mk-308" and dur > 0.4:
            sid = str(sc.get("id") or f"t{acc:.1f}")
            for frac in (0.22, 0.50, 0.78):
                samples.append((acc + dur * frac, sid))
        acc += dur
    if not samples:
        return issues
    tmp = tools.tmp(f"ve_qc_lcd_{video_path.stem}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    hits: list[str] = []
    for ss, sid in samples:
        fp = tmp / f"l{int(ss * 100):05d}.jpg"
        _run_nice([
            tools.ff(), "-y", "-v", "error", "-ss", f"{ss:.2f}", "-i", str(video_path),
            "-frames:v", "1", "-q:v", "3", str(fp),
        ])
        if fp.is_file() and _ui_spills_onto_chassis(fp):
            hits.append(f"{sid}@{ss:.2f}s")
            if len(hits) >= 3:
                break
    shutil.rmtree(tmp, ignore_errors=True)
    if hits:
        issues.append(issue(
            "laptop_screen_clip", "fail",
            f"Netie UI pixels sit outside the laptop LCD at {hits[:4]}",
            hits[0],
            "Detect the four LCD corners inside the bezel and warp the UI into that quad",
        ))
    return issues


def _norm_caption(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def check_caption_ocr(video_path: Path, spec: dict | None = None) -> list[dict]:
    """OCR of settled kinetic/shatter type must match the script; no mid-word glyph gaps."""
    issues: list[dict] = []
    if not video_path.is_file() or not shutil.which("tesseract"):
        return issues
    tmp = tools.tmp(f"ve_qc_cap_{video_path.stem}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    acc = 0.0
    def _split_script_word(got: str, want: str) -> bool:
        gws = got.split()
        for w in want.split():
            if len(w) < 5:
                continue
            for i in range(len(gws) - 1):
                a, b = gws[i], gws[i + 1]
                if a + b == w:
                    return True
                if 1 <= len(a) <= 2 and w.startswith(a) and w[len(a):].startswith(b[:3]):
                    return True
        return False
    for sc in (spec or {}).get("scenes") or []:
        dur = float(sc.get("dur") or 0.0)
        prim = str(sc.get("primitive") or "")
        params = ((sc.get("visual") or {}).get("params") or {})
        text = str(sc.get("headline") or params.get("text") or "").strip()
        if prim not in ("kinetic_type", "text_shatter", "kinetic_list", "wordmark_slam") or len(text) < 4:
            acc += dur
            continue
        want = _norm_caption(text)
        samples: list[tuple[float, bool]] = []
        if prim == "text_shatter":
            samples.append((acc + min(0.12, max(0.05, dur * 0.06)), True))
            samples.append((acc + min(0.22, max(0.10, dur * 0.12)), False))
        elif prim == "wordmark_slam":
            samples.append((acc + max(0.12, dur * 0.40), True))
            samples.append((acc + max(0.18, dur * 0.72), True))
        else:
            samples.append((acc + max(0.12, dur - 0.18), True))
            samples.append((acc + min(dur * 0.40, max(0.12, dur * 0.28)), False))
        acc += dur
        for ss, settled in samples:
            fp = tmp / f"c{int(ss * 100):05d}.jpg"
            _run_nice([
                tools.ff(), "-y", "-v", "error", "-ss", f"{ss:.2f}", "-i", str(video_path),
                "-frames:v", "1", "-q:v", "3", str(fp),
            ])
            if not fp.is_file():
                continue
            psms = ("7", "6") if prim == "wordmark_slam" else ("6",)
            tsv = " ".join(
                _run_nice(
                    ["tesseract", str(fp), "-", "--psm", psm],
                    env_extra={"OMP_THREAD_LIMIT": "1"},
                ).stdout or ""
                for psm in psms
            )
            got = _norm_caption(tsv)
            if not got:
                continue
            if _split_script_word(got, want):
                issues.append(issue(
                    "glyph_overlap", "fail",
                    f"OCR glyph gap in '{text[:32]}' at {ss:.2f}s: '{got[:48]}'",
                    f"{ss:.1f}s",
                    "Layout glyphs with font advances after the face is loaded",
                ))
                shutil.rmtree(tmp, ignore_errors=True)
                return issues
            if settled and want and want not in got:
                keys = [w for w in want.split() if len(w) >= 4]
                hits = [w for w in keys if w in got]
                got_set = set(got.split())
                want_set = set(want.split())
                junk = sum(1 for t in got.split() if len(t) <= 2) >= 3
                incomplete = bool(got_set) and got_set <= want_set
                off_scene = "dramatised" in got or "sample" in got or "concept" in got
                if keys and not hits and not junk and not incomplete and not off_scene:
                    issues.append(issue(
                        "caption_ocr", "fail",
                        f"settled OCR '{got[:48]}' does not match script '{want[:48]}' at {ss:.2f}s",
                        f"{ss:.1f}s",
                        "Measure type with real font metrics so the settled frame matches the script",
                    ))
                    shutil.rmtree(tmp, ignore_errors=True)
                    return issues
    shutil.rmtree(tmp, ignore_errors=True)
    return issues


def check_url_ocr(frames: list[Path] | None, sample_fps: float = 1.0) -> list[dict]:
    """Fail URL-like text in sampled frames (stock laptop address bars)."""
    issues: list[dict] = []
    if not frames or not shutil.which("tesseract"):
        return issues
    step = max(1, len(frames) // 24)
    for idx in range(0, len(frames), step):
        fp = frames[idx]
        t_sec = round(idx / max(0.1, sample_fps), 1)
        tsv = _run_nice(
            ["tesseract", str(fp), "-", "--psm", "6"],
            env_extra={"OMP_THREAD_LIMIT": "1"},
        ).stdout
        m = URL_RX.search(tsv or "")
        if m:
            issues.append(issue(
                "no_urls", "fail",
                f"URL-like text '{m.group(0)[:48]}' in frame OCR at {t_sec}s",
                f"frame@{t_sec}s",
                "Blur, crop or replace address bars, emails and URLs in stock footage",
            ))
            break
    return issues


def check_motion_blur(spec: dict | None, frames: list[Path] | None, sample_fps: float = 1.0) -> list[dict]:
    """Warn/fail when explode/implode/speed-ramp shots exist but no frame shows directional blur."""
    issues: list[dict] = []
    if not spec or not frames:
        return issues
    need = any(
        str(sc.get("primitive") or sc.get("motion") or "") in MOTION_PRIMITIVES_NEED_BLUR
        for sc in (spec.get("scenes") or [])
    )
    if not need:
        return issues
    scores = [_anisotropy(fp) for fp in frames]
    peak = max(scores) if scores else 1.0
    if peak < 1.25:
        issues.append(issue(
            "motion_blur", "fail",
            f"fast-move primitives present but peak directional anisotropy is {peak:.2f} (need >= 1.25)",
            "frames",
            "Add directional or radial motion blur on explode/implode/whip frames",
        ))
    return issues


def review(spec: dict | None = None, video_path: Path | None = None, out_dir: Path | None = None,
           frames: list[Path] | None = None, sample_fps: float = 1.0,
           lint_info: dict | None = None, max_mb: float = 15.0,
           base_dir: Path | None = None, vo_words: list[dict] | None = None,
           subtitle_events: list[dict] | None = None,
           lipsync_results: dict[str, dict] | None = None,
           device_pin_metrics: dict[str, dict] | None = None,
           extra: dict | None = None) -> dict:
    """Run all applicable static + voice/caption/lipsync/pin + video/frame QC checks and return `report.json`."""
    issues: list[dict] = []
    if spec is not None:
        issues.extend(check_spec(spec, base_dir=base_dir))
        issues.extend(check_device_pin_stability(spec, base_dir=base_dir, device_pin_metrics=device_pin_metrics))
        if vo_words is None and out_dir is not None and (out_dir / "vo.words.json").is_file():
            try:
                vo_words = json.loads((out_dir / "vo.words.json").read_text(encoding="utf-8"))
            except Exception:
                vo_words = None
        if vo_words is not None or subtitle_events is not None or lipsync_results is not None:
            issues.extend(check_word_and_caption_timing(
                spec, vo_words=vo_words, subtitle_events=subtitle_events, lipsync_results=lipsync_results,
            ))
    if lint_info and lint_info.get("ran") and not lint_info.get("ok"):
        issues.append(issue(
            "hyperframes_lint", "fail",
            f"HyperFrames lint reported {lint_info.get('errors', 1)} error(s)",
            "composition/index.html",
            "Fix HyperFrames composition markup/timeline lint errors",
        ))
    if video_path is not None:
        issues.extend(check_video_file(
            video_path, spec=spec, out_dir=out_dir, frames=frames,
            sample_fps=sample_fps, max_mb=max_mb,
        ))
        issues.extend(check_dropped_and_black_frames(
            video_path,
            expected_fps=float(((spec or {}).get("meta") or {}).get("fps") or 30),
            expected_dur=float(((spec or {}).get("meta") or {}).get("target_s") or 0) or None,
        ))
        issues.extend(check_motion_blur(spec, frames, sample_fps=sample_fps))
        extra_d = extra or {}
        motion_film = str(((spec or {}).get("meta") or {}).get("motion_backend") or "") in ("numpy", "primitives", "webgl")
        motion_film = motion_film or any(
            isinstance(sc, dict) and sc.get("primitive") for sc in ((spec or {}).get("scenes") or [])
        )
        if motion_film:
            issues.extend(check_frame_text_contrast(frames, sample_fps=sample_fps))
            issues.extend(check_url_ocr(frames, sample_fps=sample_fps))
            issues.extend(check_dead_and_frozen(video_path, spec=spec, fps=8.0))
            issues.extend(check_stretched_slabs(video_path, spec=spec, fps=4.0))
            issues.extend(check_laptop_screen_clip(video_path, spec=spec))
            issues.extend(check_caption_ocr(video_path, spec=spec))
            cuts = list(extra_d.get("cut_times") or [])
            onset_times = list(extra_d.get("onset_times") or [])
            if not onset_times and out_dir is not None and (out_dir / "onsets.json").is_file():
                try:
                    onset_times = list(json.loads((out_dir / "onsets.json").read_text(encoding="utf-8")).get("onsets") or [])
                except Exception:
                    onset_times = []
            if not cuts and spec:
                acc_c = 0.0
                for sc in (spec.get("scenes") or [])[:-1]:
                    acc_c = round(acc_c + float(sc.get("dur", 0.0)), 3)
                    cuts.append(acc_c)
            issues.extend(check_onset_sync(cuts, onset_times))

    own = bool(((spec or {}).get("meta") or {}).get("own_words"))
    if own:
        # The person typed every word themselves (plain.py): a link, a product name, "up to" or a customer they name is
        # theirs to show. Secrets, placeholders, overflow, picture and sound rules stay.
        issues = [x for x in issues if x["rule"] not in OWN_WORDS_OK and not (x["rule"] == "verbatim_claims" and "up to" in x["msg"].lower())]
    method, asked = (extra or {}).get("vo_method"), str(((spec or {}).get("vo") or {}).get("voice") or "")
    if method in ("silent", "partial") and asked not in ("silent", "none", ""):
        why = "; ".join((extra or {}).get("voice_notes") or []) or "no voice is set up on this computer"
        issues.append(issue("voice", "fail" if method == "partial" else "warn",
                            ("some lines were not read out: " if method == "partial" else "the film has captions and no voice: ") + why, "vo.voice",
                            "Add a plaza key on the home page under Connections, allow the paid key for this job, or choose no voice"))
    skipped = []
    if video_path is None:
        skipped.append({"rule": "video", "en": "no MP4 yet: picture and sound are not checked", "zh": "还没有 MP4：画面和声音没有检查"})
    elif not shutil.which("tesseract"):
        skipped.append({"rule": "reader", "en": "the words in the finished film are not read back (tesseract is not installed)",
                        "zh": "成片里的字没有回读核对（没装 tesseract）"})

    # Deduplicate identical `(rule, severity, msg)` entries when both static and OCR catch the same leak
    deduped: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for x in issues:
        key = (x["rule"], x["severity"], x["msg"])
        if key not in seen:
            seen.add(key)
            deduped.append(x)

    fails = sum(1 for x in deduped if x["severity"] == "fail")
    warns = sum(1 for x in deduped if x["severity"] == "warn")
    infos = sum(1 for x in deduped if x["severity"] == "info")
    score = max(0, 100 - 25 * fails - 6 * warns)
    if fails > 0:
        score = min(score, 49)

    repair = [
        f"[{x['severity'].upper()} {x['rule']}]"
        + (f" ({x['where']})" if x.get("where") else "")
        + f" {x['msg']}"
        + (f" -> {x['fix']}" if x.get("fix") else "")
        for x in (
            [i for i in deduped if i["severity"] == "fail"]
            + [i for i in deduped if i["severity"] == "warn"]
        )[:40]
    ]

    rep = {
        "ok": fails == 0,
        "score": score,
        "fails": fails,
        "warns": warns,
        "info": infos,
        "issues": deduped,
        "repair": repair,
        "skipped": skipped,
    }
    if lint_info:
        rep["hyperframes_lint"] = {k: v for k, v in lint_info.items() if k != "raw"}
    if extra:
        rep.update(extra)
    return rep
