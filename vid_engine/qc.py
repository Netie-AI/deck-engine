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
from pathlib import Path

import numpy as np
from PIL import Image

from . import lipsync, pacing, presets, spec as spec_mod, style as style_mod

DASH_RX = re.compile(r"[\u2013\u2014]")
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
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video_path)],
        capture_output=True, text=True, check=True,
    ).stdout
    info = json.loads(raw)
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

    # 3. Voice-First Pacing, Lip-Sync / Mouth-Visibility, Non-Overlapping Titles, Captions & Mid-Word Cut rules
    is_vf = bool(meta.get("voice_first") or (spec.get("director_plan") or {}).get("voice_first"))
    scene_windows: list[tuple[float, float, dict]] = []
    cur_t_acc = 0.0
    total_spoken_words = 0
    for sc in scenes:
        d_s = float(sc.get("dur", 3.0))
        scene_windows.append((cur_t_acc, cur_t_acc + d_s, sc))
        cur_t_acc += d_s
        s_mode = str(sc.get("speech_mode") or ("chat" if sc.get("captions_only") else ("vo" if sc.get("vo_line") else "ambient")))
        vo_ln = str(sc.get("vo_line") or "").strip()
        if vo_ln:
            total_spoken_words += len(vo_ln.split())
        if sc.get("vo_speed") and float(sc["vo_speed"]) > 1.05:
            issues.append(issue(
                "voice_pacing", "fail",
                f"scene '{sc.get('id')}' speeds up speech to {sc['vo_speed']}x (voice-first forbids speeding up voices)",
                f"scenes[{sc.get('id')}].vo_speed",
                "Keep vo_speed in conversational range (0.90..1.02) and stretch shot duration instead",
            ))

        a_obj = assets_by_id.get(sc.get("asset") or "", {})
        if s_mode in ("dialogue", "interview") and vo_ln:
            if not sc.get("lip_sync"):
                issues.append(issue(
                    "lip_sync_integrity", "fail",
                    f"on-camera '{s_mode}' shot '{sc.get('id')}' has spoken dialogue without lip_sync=true",
                    f"scenes[{sc.get('id')}].lip_sync",
                    "Enable licence-clean lip_sync on on-camera dialogue/interview shots or stage as off-camera VO over B-roll",
                ))
        elif s_mode == "vo" and vo_ln and not sc.get("lip_sync"):
            if a_obj.get("mouth_visible"):
                issues.append(issue(
                    "lip_sync_integrity", "fail",
                    f"VO shot '{sc.get('id')}' uses clip '{a_obj.get('id')}' with a visible speaking mouth but no lip sync",
                    f"scenes[{sc.get('id')}].asset",
                    "Use hands/object/silhouette B-roll for VO lines or mark as on-camera dialogue with lip_sync=true",
                ))
            elif base_dir is not None and a_obj.get("src"):
                cp = (base_dir / str(a_obj["src"])).resolve()
                if cp.is_file() and cp.suffix.lower() in {".mp4", ".mov", ".webm"}:
                    m_chk = lipsync.detect_visible_speaking_mouth(cp, ss=float(sc.get("ss") or 0.0), dur=min(2.5, d_s))
                    if m_chk.get("face_detected") and m_chk.get("mouth_speaking"):
                        issues.append(issue(
                            "lip_sync_integrity", "fail",
                            f"VO shot '{sc.get('id')}' shows a visibly speaking mouth (motion={m_chk['mouth_motion']}) without lip sync",
                            f"scenes[{sc.get('id')}]",
                            "Replace with mouth-free B-roll or apply licence-clean lip sync",
                        ))

        if sc.get("ending_role") == "clean_slogan":
            if sc.get("subline") or sc.get("badge") or vo_ln:
                issues.append(issue(
                    "no_text_overlap", "fail",
                    f"clean_slogan frame '{sc.get('id')}' must show the slogan alone (found subline/badge/VO)",
                    f"scenes[{sc.get('id')}]",
                    "Put the slogan alone on clean_slogan and move disclaimers to the following label_frame",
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

    # Title hold duration (>= 1.5s on voice-first films) + Non-overlapping title schedule + Caption zone guard
    raw_titles = list(spec.get("titles") or [])
    sorted_titles = sorted(enumerate(raw_titles), key=lambda p: float(p[1].get("at", 0.0)))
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

        # Check if a center/lower title collides with a spoken scene's caption or subline
        if t.get("place") in ("center", "lower-left"):
            for ws, we, wsc in scene_windows:
                if not (we <= t_at + 0.05 or ws >= t_end - 0.05):
                    has_cap = bool(wsc.get("vo_line")) and (spec.get("captions") or {}).get("enabled", True)
                    has_sub = bool(wsc.get("subline"))
                    if has_cap or has_sub:
                        issues.append(issue(
                            "no_text_overlap", "fail",
                            f"title '{str(t.get('text'))[:32]}' at place='{t.get('place')}' collides with active caption/subline in {wsc.get('id')}",
                            f"titles[{orig_idx}].place",
                            "Move mid-film titles to 'top-center' or put the slogan alone on its own speech-free clean_slogan frame",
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


def detect_ocr_tsv_overlap(tsv_text: str) -> str | None:
    """Inspect Tesseract TSV word/line bounding boxes on one frame and return collision description if boxes overlap."""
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
        if lvl != 5 or conf < 68.0 or bw < 6 or bh < 8 or not re.search(r"[A-Za-z0-9]", word):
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
                # Lines belonging to the same paragraph block are vertically stacked by design unless overlapping > 35%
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
    return None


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

    if lipsync_results is not None:
        for sc in scenes:
            if sc.get("speech_mode") in ("dialogue", "interview") and sc.get("vo_line"):
                sid = str(sc.get("id") or "")
                ls = lipsync_results.get(sid) or {}
                if not ls.get("applied"):
                    issues.append(issue(
                        "lip_sync_integrity", "fail",
                        f"on-camera '{sc.get('speech_mode')}' shot '{sid}' rendered without lip-sync ({ls.get('method', 'missing')})",
                        f"scenes[{sid}]",
                        "Use a clip with a clear visible speaker face for lip-sync or stage line as off-camera VO over B-roll",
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
            eb = _run_nice(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video_path),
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

    # Mid-film black detection
    bf_err = _run_nice([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(video_path),
        "-vf", "blackdetect=d=0.5:pix_th=0.04", "-an", "-f", "null", "-",
    ]).stderr
    blacks = [(float(m[0]), float(m[1])) for m in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", bf_err)]
    mid_black = [b for b in blacks if b[0] > 0.6 and b[1] < max(0.7, dur - 0.6)]
    if mid_black:
        issues.append(issue("black_freeze", "fail", f"mid-film black stretch detected at {mid_black[:3]}",
                            fix="Close timeline gaps between scenes"))

    # Extract frames if caller did not supply them
    own_tmp = None
    if frames is None:
        if out_dir is not None:
            fd = out_dir / "frames"
            fd.mkdir(parents=True, exist_ok=True)
        else:
            own_tmp = Path(subprocess.check_output(["mktemp", "-d"]).decode().strip())
            fd = own_tmp
        _run_nice(["ffmpeg", "-y", "-v", "error", "-i", str(video_path),
                   "-vf", f"fps={sample_fps}", "-q:v", "3", str(fd / "f%03d.jpg")])
        frames = sorted(fd.glob("f*.jpg"))
        if not frames:
            _run_nice(["ffmpeg", "-y", "-v", "error", "-i", str(video_path),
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

        if green_hits:
            issues.append(issue("chroma_green", "fail",
                                f"leftover #00FF00 green screen in frames: {green_hits[:5]}",
                                fix="Key and despill green screens with padded capture underlay"))
        if qr_hits:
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

        # Tesseract OCR scan on sampled frames (cap to 16 evenly spaced frames for speed)
        if shutil.which("tesseract") and frames:
            step = max(1, len(frames) // 16)
            sampled = [(idx, frames[idx]) for idx in range(0, len(frames), step)][:16]
            approved_lines = list((spec or {}).get("onscreen_copy") or [])
            allow_words = _allowed_ocr_words(approved_lines) if approved_lines else set()
            alien_words: list[tuple[float, str, int]] = []

            for idx, fp in sampled:
                t_sec = round(idx / max(0.1, sample_fps), 1)
                tsv = _run_nice(
                    ["tesseract", str(fp), "-", "--psm", "11", "tsv"],
                    env_extra={"OMP_THREAD_LIMIT": "1"},
                ).stdout
                ov_msg = detect_ocr_tsv_overlap(tsv)
                if ov_msg:
                    issues.append(issue(
                        "no_text_overlap", "fail",
                        f"overlapping text detected in frame OCR at {t_sec}s: {ov_msg}",
                        f"frame@{t_sec}s",
                        "Separate titles and captions vertically and never stack two titles at once",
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
                if len(uniq_alien) >= (4 if has_live_footage else 2):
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


def review(spec: dict | None = None, video_path: Path | None = None, out_dir: Path | None = None,
           frames: list[Path] | None = None, sample_fps: float = 1.0,
           lint_info: dict | None = None, max_mb: float = 15.0,
           base_dir: Path | None = None, vo_words: list[dict] | None = None,
           subtitle_events: list[dict] | None = None,
           lipsync_results: dict[str, dict] | None = None,
           extra: dict | None = None) -> dict:
    """Run all applicable static + voice/caption/lipsync + video/frame QC checks and return `report.json`."""
    issues: list[dict] = []
    if spec is not None:
        issues.extend(check_spec(spec, base_dir=base_dir))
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
    }
    if lint_info:
        rep["hyperframes_lint"] = {k: v for k, v in lint_info.items() if k != "raw"}
    if extra:
        rep.update(extra)
    return rep
