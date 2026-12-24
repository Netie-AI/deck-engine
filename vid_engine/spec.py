"""`film.json` schema, field registry, normalisation and static validation.

Accepts both `scenes` (timeline-rich scenes) and `segments` (`edit-plan.json` compatibility).
Returns `(errors, warnings)` or plain `errors` via `validate(spec)`.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from deck_engine.util import is_data_image

from . import presets, structures, style

ID_RX = re.compile(r"^[A-Za-z0-9_-]{1,40}$")      # a scene id becomes a file name
HEX_RX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SAFE_REL_RX = re.compile(r"^[A-Za-z0-9_./\-]+$")
ALLOWED_LICENCES = {
    "cc0",
    "public-domain",
    "pexels",
    "mixkit",
    "mixkit-video",
    "mixkit-sfx",
    "own",
    "generated-procedural",
    "generated-flow",
    "client-provided",
}

FIELDS: dict[str, set[str]] = {
    "root": {
        "kind", "meta", "style", "director_plan", "storyboard", "assets", "scenes", "segments",
        "titles", "moves", "sfx", "vo", "captions", "music", "onscreen_copy",
    },
    "meta": {
        "slug", "title", "subtitle", "audience", "lang", "aspect", "fps",
        "target_s", "spec_work", "concept_film", "concept_label",
        "dramatised", "dramatised_label", "social_cut", "slogan", "source", "silent",
        "voice_first", "domain_world", "recipe", "motion_backend", "onset_sync", "own_words", "not_checked",
    },
    "style": {"pack", "tone", "structure", "arc", "grade", "brand", "theme"},
    "brand": {"name", "logo", "logo_text", "accent", "accent2", "font", "licence"},
    "theme": {
        "bg", "surface", "ink", "muted", "accent", "accent2", "line",
        "font_title", "font_body", "font_caption",
        "default_motion", "default_transition", "caption_style", "bpm",
    },
    "scene": {
        "id", "beat", "pace", "template", "dur", "ss", "asset", "clip", "motion", "transition",
        "framing", "framing_mode", "action", "character", "footage_query", "setting",
        "kicker", "headline", "subline", "badge", "brand_tag", "captions_only", "caption",
        "visual", "chat", "product", "device_insert", "split", "green_screen", "logo_xy",
        "vo_line", "vo_speaker", "vo_voice", "vo_speed", "vo_pause_before", "vo_pause_after", "vo_breath",
        "speech_mode", "vo_group", "j_cut_s", "l_cut_s", "pause_after_kind",
        "ending_role", "energy", "slow_motion", "lip_sync", "sync_mode", "use_clip_audio",
        "story_state", "no_caption", "primitive", "pin_dur",
        "_active_speech_local", "_pinned_in_video", "_demo_media_rel", "_ots_split_t",
    },
    "title": {"id", "scene_id", "text", "at", "start", "end", "dur", "place", "pos", "motion", "anim", "size_pct", "color"},
    "move": {"id", "move", "at", "dur", "target", "text"},
    "sfx": {"id", "shot", "scene_id", "cue", "at", "dur", "volume", "licence"},
    "vo": {"provider", "script", "text", "voice", "speed", "delay", "breaths", "lang", "wav", "words", "enabled"},
    "captions": {"style", "enabled", "source"},
    "music": {"track", "src", "licence", "mixkit_id", "volume", "duck", "duck_db", "bpm", "cues"},
}


class SpecError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors[:6]))


def normalise(raw: dict) -> dict:
    """Return a deep-copied `film.json` with `segments` normalised into `scenes` and defaults filled."""
    if not isinstance(raw, dict):
        raise SpecError(["spec must be a JSON object"])
    spec = copy.deepcopy(raw)
    spec.setdefault("kind", "film")

    meta = spec.setdefault("meta", {})
    meta.setdefault("aspect", "16:9")
    ep = presets.export_preset(meta.get("aspect"))
    meta.setdefault("fps", ep["fps"])
    meta.setdefault("lang", "en")
    if meta.get("spec_work") and not meta.get("concept_label"):
        meta["concept_label"] = "Concept by Netie"

    st = spec.setdefault("style", {})
    st.setdefault("pack", "apple-reveal")
    pack_names = set(style.pack_names())
    pack = style.load_pack(st["pack"]) if st.get("pack") in pack_names else style.load_pack("apple-reveal")
    st.setdefault("structure", pack.get("default_structure", "S1"))
    s_def = structures.resolve(st.get("structure"))
    st["structure"] = s_def["id"]
    st.setdefault("arc", s_def["arc"])

    # Convert `segments` (from PLAN.md / edit-plan.json) to `scenes` when `scenes` is absent
    if not spec.get("scenes") and isinstance(spec.get("segments"), list):
        scenes = []
        for idx, seg in enumerate(spec["segments"], 1):
            if not isinstance(seg, dict):
                continue
            scenes.append({
                "id": seg.get("id") or f"s{idx}",
                "beat": seg.get("beat") or ("hook" if idx == 1 else "payoff" if idx == len(spec["segments"]) else "product"),
                "template": seg.get("template") or ("product_stage" if seg.get("green_screen") else "stage_plate"),
                "dur": float(seg.get("dur", 3.0)),
                "ss": float(seg.get("ss", 0.0)),
                "asset": seg.get("asset") or "",
                "clip": seg.get("clip") or "",
                "motion": seg.get("motion") or pack["motion"]["default_motion"],
                "transition": seg.get("transition") or pack["motion"]["default_transition"],
                "headline": seg.get("headline") or "",
                "subline": seg.get("subline") or "",
                "green_screen": seg.get("green_screen"),
            })
        spec["scenes"] = scenes

    scenes = spec.setdefault("scenes", [])
    for idx, sc in enumerate(scenes, 1):
        if not isinstance(sc, dict):
            continue
        sc.setdefault("id", f"s{idx}")
        tpl = sc.get("template") or "stage_plate"
        sc["template"] = tpl
        sc.setdefault("dur", 4.0)
        sc.setdefault("ss", 0.0)
        sc.setdefault("motion", pack["motion"]["default_motion"])
        sc.setdefault("transition", "cut" if idx == 1 else pack["motion"]["default_transition"])
        if tpl == "chat_conversation" and "captions_only" not in sc:
            sc["captions_only"] = True

    # Normalise titles (`start`/`end` -> `at`/`dur`, `pos` -> `place`, `anim` -> `motion`)
    norm_titles = []
    for idx, t in enumerate(spec.get("titles") or [], 1):
        if not isinstance(t, dict):
            continue
        nt = dict(t)
        nt.setdefault("id", f"t{idx}")
        if "at" not in nt and "start" in nt:
            nt["at"] = float(nt["start"])
        nt.setdefault("at", 0.0)
        if "dur" not in nt:
            if "end" in nt:
                nt["dur"] = max(0.4, round(float(nt["end"]) - float(nt["at"]), 3))
            else:
                nt["dur"] = 2.4
        if "place" not in nt:
            pos_map = {"upper-center": "top-center", "lower-third": "lower-left"}
            raw_pos = str(nt.get("pos") or "neg-space")
            nt["place"] = pos_map.get(raw_pos, raw_pos if raw_pos in presets.TITLE_PLACES else "neg-space")
        if "motion" not in nt:
            anim_map = {"blur-in": "blur_reveal", "words": "blur_reveal", "line": "kinetic_rise", "slam": "scale_slam"}
            raw_anim = str(nt.get("anim") or pack["motion"]["default_motion"])
            nt["motion"] = anim_map.get(raw_anim, raw_anim if raw_anim in presets.MOTION_PRESETS else "blur_reveal")
        nt.setdefault("size_pct", 0.056)
        norm_titles.append(nt)
    spec["titles"] = norm_titles

    spec.setdefault("moves", [])
    spec.setdefault("sfx", [])
    vo = spec.setdefault("vo", {})
    if "text" in vo and "script" not in vo:
        vo["script"] = vo["text"]
    vo.setdefault("voice", "bf_emma")
    vo.setdefault("speed", 0.97)
    vo.setdefault("delay", 0.30)
    has_scene_vo = any(isinstance(s, dict) and str(s.get("vo_line") or "").strip() for s in scenes)
    vo.setdefault("enabled", bool((vo.get("script") or "").strip() or vo.get("wav") or has_scene_vo))

    cap = spec.setdefault("captions", {})
    cap.setdefault("style", pack["motion"]["caption_style"])
    cap.setdefault("enabled", cap["style"] != "none")

    mus = spec.setdefault("music", {})
    mus.setdefault("track", pack.get("music", "warm-piano"))
    mus.setdefault("licence", "mixkit")
    mus.setdefault("volume", 0.22)
    mus.setdefault("duck", True)

    total_dur = round(sum(float(s.get("dur", 0)) for s in scenes if isinstance(s, dict)), 2)
    if total_dur > 0 and not meta.get("target_s"):
        meta["target_s"] = total_dur

    spec.setdefault("onscreen_copy", [])
    return spec


def _safe_asset_path(p: str) -> bool:
    if not p:
        return True
    if p.startswith("data:"):
        return is_data_image(p)
    if "://" in p or p.startswith(("/", "\\")) or ".." in Path(p).parts:
        return False
    return bool(SAFE_REL_RX.match(p))


def check_fields(spec: dict) -> list[str]:
    """Return unknown-field warnings (mirrors `app_studio/spec.py`)."""
    warns: list[str] = []
    if not isinstance(spec, dict):
        return warns

    def _chk(obj, key, where):
        if isinstance(obj, dict):
            allowed = FIELDS[key]
            for k in obj:
                if k not in allowed:
                    warns.append(f"{where}.{k}" if where else k)

    _chk(spec, "root", "")
    _chk(spec.get("meta"), "meta", "meta")
    _chk(spec.get("style"), "style", "style")
    if isinstance(spec.get("style"), dict):
        _chk(spec["style"].get("brand"), "brand", "style.brand")
        _chk(spec["style"].get("theme"), "theme", "style.theme")
    for i, sc in enumerate(spec.get("scenes") or []):
        _chk(sc, "scene", f"scenes[{i}]")
    for i, t in enumerate(spec.get("titles") or []):
        _chk(t, "title", f"titles[{i}]")
    for i, m in enumerate(spec.get("moves") or []):
        _chk(m, "move", f"moves[{i}]")
    for i, sx in enumerate(spec.get("sfx") or []):
        _chk(sx, "sfx", f"sfx[{i}]")
    _chk(spec.get("vo"), "vo", "vo")
    _chk(spec.get("captions"), "captions", "captions")
    _chk(spec.get("music"), "music", "music")
    return [f"unknown field '{w}'" for w in warns]


def validate(raw: dict) -> list[str]:
    """Validate `film.json`; return a list of readable path-prefixed error strings ([] = valid)."""
    if not isinstance(raw, dict):
        return ["root: spec must be a JSON object"]
    errs: list[str] = []
    if raw.get("kind", "film") != "film":
        errs.append(f"kind: expected 'film', got {raw.get('kind')!r}")

    meta = raw.get("meta")
    if not isinstance(meta, dict):
        errs.append("meta: required object")
        meta = {}
    aspect = meta.get("aspect", "16:9")
    if aspect not in presets.EXPORT_PRESETS:
        errs.append(f"meta.aspect: must be one of {', '.join(presets.EXPORT_PRESETS)} (got {aspect!r})")
    fps = meta.get("fps", 30)
    if not isinstance(fps, int) or not (15 <= fps <= 60):
        errs.append(f"meta.fps: must be integer 15..60 (got {fps!r})")

    st = raw.get("style") or {}
    if not isinstance(st, dict):
        errs.append("style: must be an object")
        st = {}
    pack = st.get("pack", "apple-reveal")
    if pack not in style.pack_names():
        errs.append(f"style.pack: unknown video pack {pack!r} (expected one of {', '.join(style.pack_names())})")
    struct_val = st.get("structure")
    if struct_val is not None:
        up = str(struct_val).upper()
        low = str(struct_val).lower()
        if up not in structures.STRUCTURES and low not in structures.ARCS:
            errs.append(f"style.structure: unknown 剧情 structure {struct_val!r} (expected warm|twist|payoff or S1..S8)")

    brand = st.get("brand") or {}
    if isinstance(brand, dict):
        for ck in ("accent", "accent2"):
            if brand.get(ck) and not HEX_RX.match(str(brand[ck])):
                errs.append(f"style.brand.{ck}: colour must be #RRGGBB")
        if brand.get("logo") and not _safe_asset_path(str(brand["logo"])):
            errs.append("style.brand.logo: must be a relative asset path or data:image/ URI (no external URL)")
        if brand.get("logo") and brand.get("licence") and brand["licence"] not in ALLOWED_LICENCES:
            errs.append(f"style.brand.licence: unapproved licence {brand['licence']!r}")

    theme = st.get("theme") or {}
    if isinstance(theme, dict):
        for ck in ("bg", "surface", "ink", "muted", "accent", "accent2", "line"):
            if theme.get(ck) and not HEX_RX.match(str(theme[ck])):
                errs.append(f"style.theme.{ck}: colour must be #RRGGBB")
        for fk in ("font_title", "font_body", "font_caption"):
            if theme.get(fk) and theme[fk] not in presets.SAFE_FONTS:
                errs.append(f"style.theme.{fk}: font {theme[fk]!r} not in bundled safe list")
        if theme.get("default_motion") and theme["default_motion"] not in presets.MOTION_PRESETS:
            errs.append(f"style.theme.default_motion: unknown preset {theme['default_motion']!r}")
        if theme.get("default_transition") and theme["default_transition"] not in presets.TRANSITION_PRESETS:
            errs.append(f"style.theme.default_transition: unknown transition {theme['default_transition']!r}")

    assets_by_id: dict[str, dict] = {}
    for i, a in enumerate(raw.get("assets") or []):
        if not isinstance(a, dict):
            errs.append(f"assets[{i}]: must be an object")
            continue
        aid = str(a.get("id") or "").strip()
        if not aid:
            errs.append(f"assets[{i}].id: required")
        else:
            assets_by_id[aid] = a
        src = str(a.get("src") or "")
        if not src or not _safe_asset_path(src):
            errs.append(f"assets[{i}].src: must be a safe relative path or data:image/ URI (no URL)")
        lic = str(a.get("licence") or "").strip().lower()
        if lic not in ALLOWED_LICENCES:
            errs.append(f"assets[{i}].licence: required and must be in {sorted(ALLOWED_LICENCES)} (got {a.get('licence')!r})")

    scenes = raw.get("scenes") if raw.get("scenes") is not None else raw.get("segments")
    if not isinstance(scenes, list) or not scenes:
        errs.append("scenes: must be a non-empty list of scenes (or segments)")
        scenes = []
    if len(scenes) > 40:
        errs.append(f"scenes: limit is 40 scenes (got {len(scenes)})")

    total_dur = 0.0
    for i, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            errs.append(f"scenes[{i}]: must be an object")
            continue
        if sc.get("id") is not None and not ID_RX.match(str(sc["id"])):
            errs.append(f"scenes[{i}].id: letters, digits, - and _ only, 40 at most")
        tpl = sc.get("template", "stage_plate")
        if tpl not in presets.SCENE_TEMPLATES:
            errs.append(f"scenes[{i}].template: unknown template {tpl!r}")
        try:
            dur = float(sc.get("dur", 0))
        except (TypeError, ValueError):
            dur = 0.0
        if not (0.20 <= dur <= 30.0):
            errs.append(f"scenes[{i}].dur: must be 0.20..30.0 seconds (got {sc.get('dur')!r})")
        else:
            total_dur += dur
        mot = sc.get("motion")
        if mot and mot not in presets.MOTION_PRESETS:
            errs.append(f"scenes[{i}].motion: unknown motion preset {mot!r}")
        trn = sc.get("transition")
        if trn and trn not in presets.TRANSITION_PRESETS:
            errs.append(f"scenes[{i}].transition: unknown transition {trn!r}")
        if sc.get("asset") and sc["asset"] not in assets_by_id:
            errs.append(f"scenes[{i}].asset: unknown asset id {sc['asset']!r}")
        if sc.get("clip") and not _safe_asset_path(str(sc["clip"])):
            errs.append(f"scenes[{i}].clip: unsafe path or external URL")
        if tpl == "device_screen_insert":
            di = sc.get("device_insert") or {}
            if isinstance(di, dict):
                dmode = str(di.get("mode") or "cutaway")
                if dmode not in ("cutaway", "locked_pin", "ots_defocus_cutaway", "tracked_screen"):
                    errs.append(f"scenes[{i}].device_insert.mode: unknown mode {dmode!r}")
                if di.get("demo_src") and not _safe_asset_path(str(di["demo_src"])):
                    errs.append(f"scenes[{i}].device_insert.demo_src: unsafe path or external URL")
        if tpl == "chat_conversation":
            chat = sc.get("chat")
            if not isinstance(chat, dict):
                errs.append(f"scenes[{i}].chat: required object for chat_conversation template")
            else:
                if chat.get("device", "phone") not in ("phone", "laptop"):
                    errs.append(f"scenes[{i}].chat.device: must be 'phone' or 'laptop'")
                msgs = chat.get("messages")
                if not isinstance(msgs, list) or not (1 <= len(msgs) <= 8):
                    errs.append(f"scenes[{i}].chat.messages: must have 1 to 8 messages")
                else:
                    for j, m in enumerate(msgs):
                        if not isinstance(m, dict) or not str(m.get("text") or "").strip():
                            errs.append(f"scenes[{i}].chat.messages[{j}]: requires non-empty text")
                        elif m.get("sender", "them") not in ("them", "me"):
                            errs.append(f"scenes[{i}].chat.messages[{j}].sender: must be 'them' or 'me'")

    if total_dur > 120.0:
        errs.append(f"scenes: total duration {total_dur:.1f}s exceeds 120s limit")

    for i, t in enumerate(raw.get("titles") or []):
        if not isinstance(t, dict):
            errs.append(f"titles[{i}]: must be an object")
            continue
        if not str(t.get("text") or "").strip():
            errs.append(f"titles[{i}].text: required")
        at = t.get("at", t.get("start", 0.0))
        dur = t.get("dur", (float(t["end"]) - float(at)) if "end" in t else 2.0)
        try:
            at_f, dur_f = float(at), float(dur)
            if at_f < 0 or dur_f <= 0.2:
                errs.append(f"titles[{i}]: invalid timing at={at_f}, dur={dur_f}")
        except (TypeError, ValueError):
            errs.append(f"titles[{i}]: timing must be numeric")
        mot = t.get("motion")
        if mot and mot not in presets.MOTION_PRESETS:
            errs.append(f"titles[{i}].motion: unknown motion preset {mot!r}")

    for i, m in enumerate(raw.get("moves") or []):
        if not isinstance(m, dict) or m.get("move") not in presets.MOTION_PRESETS:
            errs.append(f"moves[{i}].move: must be a valid motion preset")

    cap = raw.get("captions") or {}
    if isinstance(cap, dict) and cap.get("style", "clean") not in presets.CAPTION_STYLES:
        errs.append(f"captions.style: unknown style {cap.get('style')!r}")

    mus = raw.get("music") or {}
    if isinstance(mus, dict):
        if mus.get("src") and not _safe_asset_path(str(mus["src"])):
            errs.append("music.src: must be a safe relative path (no URL)")
        lic = str(mus.get("licence", "mixkit")).lower()
        if lic not in ALLOWED_LICENCES and mus.get("track", "none") != "none":
            errs.append(f"music.licence: unapproved licence {mus.get('licence')!r}")

    copy_list = raw.get("onscreen_copy")
    if copy_list is not None and (not isinstance(copy_list, list) or any(not isinstance(x, str) for x in copy_list)):
        errs.append("onscreen_copy: must be a list of approved copy strings")

    return errs


def onscreen_entries(spec: dict) -> list[tuple[str, str]]:
    """Return `[(json_path, text)]` for every text element that appears visually on screen."""
    norm = normalise(spec)
    out: list[tuple[str, str]] = []
    meta = norm.get("meta") or {}
    brand = (norm.get("style") or {}).get("brand") or {}

    for i, sc in enumerate(norm.get("scenes") or []):
        tpl = sc.get("template", "stage_plate")
        for fld in ("kicker", "headline", "subline", "badge", "brand_tag", "caption"):
            val = str(sc.get(fld) or "").strip()
            if val:
                for part in re.split(r"[\n|]", val):
                    if part.strip():
                        out.append((f"scenes[{i}].{fld}", part.strip()))
        if tpl == "device_screen_insert":
            di = sc.get("device_insert") or {}
            if not di.get("demo_src"):
                for df in ("app_brand", "workspace", "status"):
                    if str(di.get(df) or "").strip():
                        out.append((f"scenes[{i}].device_insert.{df}", str(di[df]).strip()))
                for j, r in enumerate(di.get("rows") or []):
                    if isinstance(r, dict):
                        for rf in ("tag", "title", "detail"):
                            if str(r.get(rf) or "").strip():
                                out.append((f"scenes[{i}].device_insert.rows[{j}].{rf}", str(r[rf]).strip()))
        vis = sc.get("visual") or {}
        if isinstance(vis, dict):
            for j, b in enumerate(vis.get("beats") or []):
                if str(b).strip():
                    out.append((f"scenes[{i}].visual.beats[{j}]", str(b).strip()))
        if tpl == "chat_conversation":
            chat = sc.get("chat") or {}
            if str(chat.get("header") or "").strip():
                out.append((f"scenes[{i}].chat.header", str(chat["header"]).strip()))
            for j, m in enumerate(chat.get("messages") or []):
                txt = str(m.get("text") or "").strip()
                if txt:
                    out.append((f"scenes[{i}].chat.messages[{j}].text", txt))
        if tpl == "product_stage":
            prod = sc.get("product") or {}
            if str(prod.get("window_title") or "").strip():
                out.append((f"scenes[{i}].product.window_title", str(prod["window_title"]).strip()))
            for j, card in enumerate(prod.get("cards") or []):
                if isinstance(card, dict):
                    for cf in ("label", "value", "note"):
                        if str(card.get(cf) or "").strip():
                            out.append((f"scenes[{i}].product.cards[{j}].{cf}", str(card[cf]).strip()))
        if tpl == "split_compare":
            sp = sc.get("split") or {}
            for sf in ("left_label", "left_text", "right_label", "right_text"):
                if str(sp.get(sf) or "").strip():
                    out.append((f"scenes[{i}].split.{sf}", str(sp[sf]).strip()))
        if tpl == "end_card":
            bname = str(brand.get("name") or "").strip()
            if bname:
                out.append((f"scenes[{i}].brand.name", bname))
            if meta.get("spec_work") and str(meta.get("concept_label") or "").strip():
                out.append((f"meta.concept_label", str(meta["concept_label"]).strip()))

    for i, t in enumerate(norm.get("titles") or []):
        for part in str(t.get("text") or "").split("|"):
            if part.strip():
                out.append((f"titles[{i}].text", part.strip()))

    for i, mv in enumerate(norm.get("moves") or []):
        if str(mv.get("text") or "").strip():
            out.append((f"moves[{i}].text", str(mv["text"]).strip()))

    # Global captions also display VO script words when captions are enabled
    cap = norm.get("captions") or {}
    vo = norm.get("vo") or {}
    if cap.get("enabled", True) and cap.get("style", "clean") != "none" and str(vo.get("script") or "").strip():
        out.append(("vo.script", str(vo["script"]).strip()))

    return out
