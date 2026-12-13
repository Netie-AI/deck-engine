"""Director Planner: brief or client link -> research -> logline -> 剧情 arc -> casting & character bible -> beat sheet -> shot list.

Stages:
1. Research notes (from brief and optional URL fetch, stripping PII/emails/keys) + human stake
2. Tone rotation (`warm`, `apple-drop`, `funny-pro`, `heartwarming` -- rotates away from the last film's tone)
3. Logline + 4-act 剧情 structure (`hook` with visible planted clue -> `setup` with misjudgement & human stake
   -> `layered_twist` with real Netie `device_screen_insert` + Shot-1 recontextualisation -> warm `payoff`)
4. Character bible & casting discipline (only cast same-actor shots carry `@Lin`/`@Mei`; cutaways use hands/OTS/back-silhouette)
5. Beat sheet with act pace curve (`setup` slow, `layered_twist` faster, `payoff` held hit) + shot list.

Writes editable `plan.json` and readable laptop-ASCII `director.md`.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from . import structures

SLOGAN = "Do more. Hire less."
CONCEPT_LABEL = "Concept film, not affiliated"
DRAMATISED_LABEL = "Dramatised story with sample data"

TONES: dict[str, dict] = {
    "warm": {
        "id": "warm",
        "label": "Warm Real-People Craft",
        "pack": "heartwarming",
        "default_structure": "S1",
        "setup_music": "classical-piano",
        "payoff_music": "warm-piano",
        "music_transition": "crossfade",
        "caption_style": "clean",
        "grade": {"warmth": 1.06, "contrast": 1.04, "saturation": 1.04, "vignette": True},
    },
    "apple-drop": {
        "id": "apple-drop",
        "label": "Apple Product Drop",
        "pack": "apple-reveal",
        "default_structure": "S6",
        "setup_music": "calm-ambient",
        "payoff_music": "clean-pulse",
        "music_transition": "stinger",
        "caption_style": "clean",
        "grade": {"warmth": 0.98, "contrast": 1.08, "saturation": 0.96, "vignette": True},
    },
    "funny-pro": {
        "id": "funny-pro",
        "label": "Funny but Professional (Deadpan)",
        "pack": "deadpan-comedy",
        "default_structure": "S8",
        "setup_music": "upbeat-pluck",
        "payoff_music": "clean-pulse",
        "music_transition": "stinger",
        "caption_style": "pop",
        "grade": {"warmth": 1.02, "contrast": 1.05, "saturation": 1.06, "vignette": False},
    },
    "heartwarming": {
        "id": "heartwarming",
        "label": "Heartwarming (Nuanxin)",
        "pack": "heartwarming",
        "default_structure": "S2",
        "setup_music": "classical-piano",
        "payoff_music": "warm-piano",
        "music_transition": "crossfade",
        "caption_style": "clean",
        "grade": {"warmth": 1.09, "contrast": 1.03, "saturation": 1.05, "vignette": True},
    },
}
TONE_ORDER = ("warm", "apple-drop", "funny-pro", "heartwarming")

ACT_PACE = {
    "hook": {"pace": "medium", "mult": 0.96, "vo_speed": 0.96},
    "setup": {"pace": "slow", "mult": 1.18, "vo_speed": 0.93},
    "layered_twist": {"pace": "fast", "mult": 0.84, "vo_speed": 1.00},
    "payoff": {"pace": "held", "mult": 1.24, "vo_speed": 0.92},
}

DASH_RX = re.compile(r"[\u2013\u2014]+")
EMAIL_STRIP = re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b")
URL_STRIP = re.compile(r"https?://\S+|www\.\S+", re.I)


def clean_line(text: str) -> str:
    s = DASH_RX.sub(", ", str(text or ""))
    s = EMAIL_STRIP.sub("", s)
    s = URL_STRIP.sub("", s)
    s = re.sub(r"\bup\s+to\b", "", s, flags=re.I)
    s = re.sub(r"[\u2018\u2019]", "'", re.sub(r"[\u201c\u201d]", "", s))
    return re.sub(r"\s+", " ", s).strip(" -|,;")


def pick_rotated_tone(requested_tone: str | None, history_path: Path | None = None) -> dict:
    last_tone = None
    if history_path and history_path.is_file():
        try:
            hist = json.loads(history_path.read_text(encoding="utf-8"))
            last_tone = hist.get("last_tone")
        except (OSError, ValueError):
            last_tone = None

    req_norm = str(requested_tone or "").strip().lower()
    alias = {
        "warm": "warm",
        "apple": "apple-drop",
        "apple-reveal": "apple-drop",
        "apple-drop": "apple-drop",
        "apple product drop": "apple-drop",
        "funny": "funny-pro",
        "deadpan": "funny-pro",
        "deadpan-comedy": "funny-pro",
        "funny-pro": "funny-pro",
        "funny but professional": "funny-pro",
        "heartwarming": "heartwarming",
    }
    chosen = alias.get(req_norm)
    rotated = False
    if not chosen:
        if last_tone in TONE_ORDER:
            idx = (TONE_ORDER.index(last_tone) + 1) % len(TONE_ORDER)
            chosen = TONE_ORDER[idx]
            rotated = True
        else:
            chosen = "warm"
    elif chosen == last_tone and not req_norm:
        idx = (TONE_ORDER.index(chosen) + 1) % len(TONE_ORDER)
        chosen = TONE_ORDER[idx]
        rotated = True

    if history_path:
        try:
            history_path.parent.mkdir(parents=True, exist_ok=True)
            history_path.write_text(json.dumps({"last_tone": chosen}, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass

    meta = dict(TONES[chosen])
    return {
        "picked": chosen,
        "label": meta["label"],
        "pack": meta["pack"],
        "previous_tone": last_tone,
        "rotated_from_last": rotated,
        "meta": meta,
    }


def research_source(brief: str, url: str | None = None, allow_fetch: bool = False) -> dict:
    notes = {
        "url": "",
        "page_title": "",
        "business": "",
        "domain_world": "roastery",
        "setting": "Southeast Asian shophouse roastery and morning espresso bar on Jalan Bunga",
        "human_moment": "Co-owner Lin used to miss morning school walks with her seven-year-old daughter because late hotel roast orders had to be reconciled by hand.",
        "human_stake": "Getting thirty wholesale roast bags out by 6 AM without missing her daughter Mei's morning walk to school.",
        "verified_facts": [],
        "concept_film": True,
        "dramatised": True,
    }

    if url and allow_fetch:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.hostname not in ("localhost", "127.0.0.1"):
            notes["url"] = f"{parsed.scheme}://{parsed.hostname}{parsed.path}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "VidEnginePlanner/0.3"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw_html = resp.read(250_000).decode("utf-8", errors="ignore")
                t_m = re.search(r"<title[^>]*>([\s\S]{1,140}?)</title>", raw_html, re.I)
                h1_m = re.search(r"<h1[^>]*>([\s\S]{1,160}?)</h1>", raw_html, re.I)
                if t_m:
                    notes["page_title"] = clean_line(html_mod.unescape(re.sub(r"<[^>]+>", "", t_m.group(1))))
                if h1_m:
                    h1_txt = clean_line(html_mod.unescape(re.sub(r"<[^>]+>", "", h1_m.group(1))))
                    if h1_txt:
                        notes["verified_facts"].append(h1_txt)
            except Exception:
                pass

    low = (brief or "").lower()
    if any(k in low for k in ("bakery", "bread", "pastry", "dough", "cake", "kaya")):
        notes["domain_world"] = "bakery"
        notes["setting"] = "Family shophouse bakery kitchen before sunrise"
        notes["human_moment"] = "Kneading the first batch while late hotel pastry orders threaten family mornings."
        notes["human_stake"] = "Finishing forty hotel trays before 6:30 AM and still walking her daughter to school."

    m = re.search(
        r"(?:for|about|called|named)\s+([A-Z][A-Za-z0-9 &']{2,30}?)(?=\s+(?:in|on|about|showing|where|that|who|a\b)\b|[,.!(]|$)",
        brief or "",
    )
    notes["business"] = clean_line(m.group(1)) if m else "Bunga Pagi Roasters"
    if "not dramatised" in low or "official client" in low:
        notes["dramatised"] = False
    if "own brand" in low or "signed client" in low:
        notes["concept_film"] = False
    return notes


def _world_pack(world: str, business: str) -> dict:
    """8-shot director blueprint with Shot-1 visual clue, same-actor casting, live Netie device insert, and warm human stake."""
    item_noun = "pastry boxes" if world == "bakery" else "roast parcels"
    craft_clip_q = "bakery mixer dough kitchen close" if world == "bakery" else "cup filled coffee machine espresso close"
    craft_tags = ["bakery", "mixer", "dough"] if world == "bakery" else ["coffee", "espresso", "machine"]
    alert_title = "Sabah Butter Stock Low" if world == "bakery" else "Sabah Dark Roast Low"

    return {
        "protagonist": {
            "id": "@Lin",
            "name": "Lin",
            "gender": "female",
            "role": f"{business} co-owner and mother",
            "age_build": "Early 30s Southeast Asian small-business owner",
            "face_lock": "Tan skin, dark curly hair in high ponytail, calm focused gaze",
            "wardrobe": "White linen jacket over black-and-white checkered top, clean natural nails",
            "lighting_lock": "Soft warm morning indoor light from camera left",
            "voice": "af_heart",
            "pace": 0.95,
            "visual_anchors": ["woman", "owner", "laptop", "female"],
        },
        "narrator_voice": "warm_narrator",
        "logline": (
            f"When thirty {item_noun} are being sealed at 5:45 AM on Jalan Bunga, everyone assumes "
            f"owner Lin pulled another all-nighter and missed evening time with her daughter; the two-layer twist "
            "reveals Netie sorted every late order, stock alert, and docket on her laptop at 8 PM so her morning "
            "roaster sealed the pre-labelled batch in fifteen minutes while Lin walked her daughter to school."
        ),
        "twist_clue": f"Shot 1 opens on sealing the brown kraft {item_noun} at 5:45 AM (the viewer assumes it is Lin after an all-nighter; Layer 2 reveals it is the morning roaster working from Netie's ready dockets).",
        "shots": [
            # SH01: Hook + Planted Clue VISIBLE on screen (macro box-sealing cutaway, character="")
            {
                "act": "hook",
                "template": "footage_shot",
                "character": "",
                "framing": "Macro Parcel Seal (Planted Clue)",
                "camera_move": "Crisp tabletop push",
                "action": f"Tape dispenser sealing brown kraft {item_noun} at 5:45 AM.",
                "footage_query": "sealing package parcel boxes tape delivery clue hook",
                "footage_tags": ["sealing", "package", "tape", "parcel", "boxes"],
                "vo": ("@Narrator", f"Five forty-five on Jalan Bunga. Thirty {item_noun} are already being sealed at the door."),
                "title": "5:45 AM. Thirty parcels sealed.",
                "sfx": ("room_tone", 0.0, 0.16),
            },
            # SH02: Setup -- Misjudgement + Human Stake (`@Lin` cast actor take A: `mk-42651`)
            {
                "act": "setup",
                "template": "footage_shot",
                "character": "@Lin",
                "framing": "Medium Side-Profile (@Lin)",
                "camera_move": "Calm observational hold",
                "action": "Lin at her desk laptop in white jacket over checkered top at closing time.",
                "footage_query": "entrepreneur woman working laptop desk owner setup",
                "footage_tags": ["entrepreneur", "woman", "working", "laptop", "setup"],
                "vo": ("@Narrator", "Everyone assumes Lin stayed up all night counting orders and missed bedtime with her daughter."),
                "title": "Did Lin work all night?",
                "sfx": ("room_tone", 0.1, 0.14),
            },
            # SH03: Setup -- Captions-Only Chat Scene (NO VO! `mk-4915` hands on phone)
            {
                "act": "setup",
                "template": "chat_conversation",
                "character": "",
                "framing": "Close-Up Smartphone Hands",
                "camera_move": "Locked-off tabletop",
                "action": "Hands holding smartphone as a late hotel buyer order lands.",
                "footage_query": "hands typing cell phone smartphone message chat",
                "footage_tags": ["hands", "phone", "smartphone", "chat"],
                "vo": ("", ""),  # Strictly silent VO on chat scene!
                "title": "",
                "chat": {
                    "device": "phone",
                    "header": "Straits Hotel Kitchen",
                    "messages": [
                        {"sender": "them", "text": "9:52 PM: Urgent, add twelve dark roast bags for 6 AM."},
                        {"sender": "me", "text": "Queued by Netie. Stock verified."},
                        {"sender": "them", "text": "5:48 AM: Wait, all thirty boxes are ready?"},
                    ],
                },
                "sfx": ("phone_buzz", 0.20, 0.30),
            },
            # SH04: Layered Twist Layer 1 -- Actual Netie Product Tracked onto Real Laptop Screen (`device_screen_insert`!)
            {
                "act": "layered_twist",
                "template": "device_screen_insert",
                "character": "",
                "framing": "Tracked Laptop Screen Insert",
                "camera_move": "Planar-tracked desk dolly",
                "action": "Angled laptop on sunlit wooden desk with Netie live UI tracked onto the physical screen.",
                "footage_query": "laptop screen device insert software dashboard netie dockets",
                "footage_tags": ["laptop", "screen", "device", "insert"],
                "vo": ("@Narrator", "She went home at eight. Netie sorted the late order, flagged stock, and queued every docket."),
                "title": "Sorted by Netie at closing.",
                "device_insert": {
                    "device": "laptop",
                    "mode": "tracked_screen",
                    "app_brand": "Netie",
                    "workspace": business,
                    "status": "Sorted at closing",
                    "rows": [
                        {"tag": "ORDERS", "title": "30 Morning Bags Sorted", "detail": "Straits Hotel +12 dark roast queued"},
                        {"tag": "STOCK ALERT", "title": alert_title, "detail": "Supplier reorder draft ready"},
                        {"tag": "DOCKETS", "title": "30 Dispatch Dockets Ready", "detail": "Approved by Lin"},
                    ],
                },
                "sfx": ("whoosh", 0.0, 0.28),
            },
            # SH05: Layered Twist Layer 2 -- Recontextualising Who Packed Shot 1's Sealed Parcels (`character: ""`)
            {
                "act": "layered_twist",
                "template": "footage_shot",
                "character": "",
                "framing": "Macro Craft Close-Up",
                "camera_move": "Smooth push-in",
                "action": "Fresh morning espresso extracting into a warm ceramic cup.",
                "footage_query": craft_clip_q,
                "footage_tags": craft_tags,
                "vo": ("@Narrator", "And the hands sealing boxes at five forty-five? Her morning roaster, working off Netie's ready labels."),
                "title": "Ready labels. Fifteen-minute pack.",
                "sfx": ("ui_tap", 0.15, 0.22),
            },
            # SH06: Proof -- `@Lin` Same Cast Actor & Same Wardrobe (`mk-42652`) + Mid-Film Netie Tag!
            {
                "act": "layered_twist",
                "template": "footage_shot",
                "character": "@Lin",
                "framing": "Three-Quarter Close-Up (@Lin Same Wardrobe)",
                "camera_move": "Soft settle",
                "action": "Lin in the same white jacket over checkered top approves on her laptop before heading home.",
                "footage_query": "woman typing computer laptop approve done owner payoff",
                "footage_tags": ["woman", "typing", "computer", "laptop", "approve", "payoff"],
                "vo": ("@Lin", "I stopped bringing order books home. I check what Netie flags at eight, approve, and go be a mum."),
                "title": "",
                "brand_tag": "Netie",
                "sfx": ("ui_tap", 0.12, 0.24),
            },
            # SH07: Warm Human Stake Payoff -- Next Morning School Walk (Back-View Silhouette `mk-8717`, `character: ""`)
            {
                "act": "payoff",
                "template": "footage_shot",
                "character": "",
                "framing": "Back-View Wide Silhouette",
                "camera_move": "Warm following walk",
                "action": "Next morning under sunny palms, casual morning walk hand-in-hand to school in uniform.",
                "footage_query": "mother daughter walking school morning sidewalk palm silhouette back",
                "footage_tags": ["mother", "daughter", "walking", "school", "silhouette", "back"],
                "vo": ("@Narrator", "Next morning, seven fifteen. Off the clock, walking her daughter to the school gate before the bell."),
                "title": "Off the clock for the school walk.",
                "sfx": ("crowd", 0.0, 0.15),
            },
            # SH08: Held Payoff Hit -- Sunlit Coffee Pour, Slogan + Disclaimers, NO Logo Card (`mk-43941`, `character: ""`)
            {
                "act": "payoff",
                "template": "footage_shot",
                "character": "",
                "framing": "Close-Up Hero Hold",
                "camera_move": "Held cinema settle",
                "action": "Pouring fresh black coffee into a ceramic cup on a sunlit rustic wooden table.",
                "footage_query": "pouring coffee cup table rustic sunlit hero payoff",
                "footage_tags": ["pouring", "coffee", "cup", "table", "rustic", "hero"],
                "vo": ("@Narrator", f"Real craft stays in human hands. {SLOGAN}"),
                "title": SLOGAN,
                "sfx": ("impact", 0.08, 0.28),
            },
        ],
    }


def plan_film(intake_or_brief: dict | str, url: str | None = None,
              history_path: Path | None = None, allow_fetch: bool = False) -> dict:
    """Run all 5 director planning stages and return the editable `plan` dict."""
    inp = {"brief": intake_or_brief} if isinstance(intake_or_brief, str) else dict(intake_or_brief or {})
    brief = clean_line(inp.get("brief") or "A warm 40s SEA small-business story about a shophouse coffee roastery.")
    target_s = float(inp.get("target_s") or 40.0)
    if isinstance(inp.get("length"), str):
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", inp["length"])]
        if nums and 12.0 <= nums[0] <= 90.0:
            target_s = nums[0]
    target_s = max(16.0, min(75.0, target_s))

    research = research_source(brief, url=url or inp.get("url"), allow_fetch=allow_fetch)
    if inp.get("business"):
        research["business"] = clean_line(inp["business"])
    if "dramatised" in inp:
        research["dramatised"] = bool(inp["dramatised"])
    if "concept_film" in inp:
        research["concept_film"] = bool(inp["concept_film"])

    tone = pick_rotated_tone(inp.get("tone") or inp.get("style_tone"), history_path=history_path)
    t_meta = tone["meta"]

    struct_def = structures.resolve(inp.get("structure") or inp.get("story") or t_meta["default_structure"])
    wp = _world_pack(research["domain_world"], research["business"])
    protagonist = dict(wp["protagonist"])
    narrator = {
        "id": "@Narrator",
        "name": "Narrator",
        "gender": "neutral",
        "role": "Warm documentary storyteller",
        "age_build": "Off-camera voiceover",
        "face_lock": "Off-camera",
        "wardrobe": "Off-camera",
        "lighting_lock": protagonist["lighting_lock"],
        "voice": str(inp.get("vo_voice") or wp["narrator_voice"]),
        "pace": 0.95,
        "visual_anchors": [],
    }

    raw_shots = wp["shots"]
    raw_weights = [ACT_PACE[s["act"]]["mult"] for s in raw_shots]
    raw_weights[-1] *= 1.16
    w_sum = sum(raw_weights)
    shot_durs = [round(target_s * w / w_sum, 2) for w in raw_weights]
    drift = round(round(target_s, 2) - sum(shot_durs), 2)
    shot_durs[-1] = round(max(3.5, shot_durs[-1] + drift), 2)

    shots: list[dict] = []
    cur_t = 0.0
    protagonist_shots: list[str] = []
    twist_idx = next((i for i, s in enumerate(raw_shots) if s["act"] == "layered_twist"), len(raw_shots) // 2)

    for idx, (rs, dur) in enumerate(zip(raw_shots, shot_durs, strict=True), 1):
        sid = f"SH{idx:02d}"
        act = rs["act"]
        pace_info = ACT_PACE[act]
        speaker, vo_line = rs["vo"]
        vo_line = clean_line(vo_line)
        is_chat = rs.get("template") == "chat_conversation"
        char_id = rs.get("character") or ""
        if char_id == protagonist["id"]:
            protagonist_shots.append(sid)

        cue_num = 1 if (idx - 1) < twist_idx else 2
        cue_track = t_meta["setup_music"] if cue_num == 1 else t_meta["payoff_music"]
        cue_trn = "start" if idx == 1 else (t_meta["music_transition"] if (idx - 1) == twist_idx else "hold")

        sfx_type, sfx_off, sfx_vol = rs["sfx"]
        voice_id = protagonist["voice"] if speaker == protagonist["id"] else narrator["voice"]
        caption_txt = clean_line(rs["chat"]["messages"][1]["text"]) if is_chat else vo_line

        shot_obj = {
            "id": sid,
            "index": idx,
            "act": act,
            "pace": pace_info["pace"],
            "template": rs.get("template", "footage_shot"),
            "start_s": round(cur_t, 2),
            "dur_s": dur,
            "framing": rs["framing"],
            "camera_move": rs["camera_move"],
            "character": char_id,
            "wardrobe": protagonist["wardrobe"] if char_id else "Cutaway (no face/wardrobe conflict)",
            "lighting": protagonist["lighting_lock"],
            "action": rs["action"],
            "footage_query": rs["footage_query"],
            "footage_tags": list(rs["footage_tags"]),
            "captions_only": is_chat,
            "vo": {
                "speaker": speaker or "",
                "voice": voice_id if vo_line else "none",
                "line": vo_line,
                "speed": pace_info["vo_speed"],
                "pause_before_s": 0.22 if idx == 1 else (0.26 if act == "payoff" else 0.16),
                "pause_after_s": 0.24 if act == "payoff" else 0.14,
                "breath": act in ("setup", "payoff") and bool(vo_line),
            },
            "caption": caption_txt,
            "chat": rs.get("chat"),
            "device_insert": rs.get("device_insert"),
            "brand_tag": rs.get("brand_tag") or "",
            "title_overlay": clean_line(rs.get("title") or ""),
            "sfx": {"cue": sfx_type, "offset_s": sfx_off, "volume": sfx_vol},
            "music_cue": {
                "cue_id": f"cue_{cue_num}",
                "track": cue_track,
                "transition": cue_trn,
                "mood": "intimate setup" if cue_num == 1 else "warm uplifting payoff",
            },
        }
        shots.append(shot_obj)
        cur_t = round(cur_t + dur, 2)

    protagonist["shots_used"] = protagonist_shots

    beat_sheet: list[dict] = []
    act_causes = {
        "hook": "Thirty sealed parcels sit visibly on screen at 5:45 AM, planting the overnight-work assumption.",
        "setup": "Because late hotel orders arrived at 9:52 PM, the driver assumes Lin missed another evening with her daughter.",
        "layered_twist": "Layer 1: Netie sorted orders, stock alerts & dockets on her laptop at closing; Layer 2: Shot 1's parcels took 20 calm morning minutes.",
        "payoff": f"Because admin ran itself, Lin walks her daughter to school before the bell: {SLOGAN}",
    }
    for act_name in ("hook", "setup", "layered_twist", "payoff"):
        act_shots = [s for s in shots if s["act"] == act_name]
        if not act_shots:
            continue
        b_start = act_shots[0]["start_s"]
        b_end = round(act_shots[-1]["start_s"] + act_shots[-1]["dur_s"], 2)
        beat_sheet.append({
            "beat_id": f"ACT_{act_name.upper()}",
            "act": act_name,
            "pace": ACT_PACE[act_name]["pace"],
            "start_s": b_start,
            "end_s": b_end,
            "dur_s": round(b_end - b_start, 2),
            "shots": [s["id"] for s in act_shots],
            "music_cue": act_shots[0]["music_cue"]["track"],
            "cause": act_causes[act_name],
        })

    twist_start = next((b["start_s"] for b in beat_sheet if b["act"] == "layered_twist"), round(cur_t * 0.45, 2))
    music_cues = [
        {
            "id": "cue_1",
            "track": t_meta["setup_music"],
            "start_s": 0.0,
            "end_s": twist_start,
            "transition_in": "fade_in",
            "mood": "Warm intimate setup",
            "licence": "mixkit",
        },
        {
            "id": "cue_2",
            "track": t_meta["payoff_music"],
            "start_s": twist_start,
            "end_s": cur_t,
            "transition_in": t_meta["music_transition"],
            "mood": "Uplifting twist & held payoff",
            "licence": "mixkit",
        },
    ]

    return {
        "kind": "director_plan",
        "title": f"{research['business']} - Thirty Parcels Before Dawn",
        "target_s": cur_t,
        "slogan": SLOGAN,
        "disclaimers": {
            "concept_film": research["concept_film"],
            "concept_label": CONCEPT_LABEL if research["concept_film"] else "",
            "dramatised": research["dramatised"],
            "dramatised_label": DRAMATISED_LABEL if research["dramatised"] else "",
        },
        "research": research,
        "tone": {k: v for k, v in tone.items() if k != "meta"},
        "grade": t_meta["grade"],
        "logline": wp["logline"],
        "structure": {
            "id": struct_def["id"],
            "arc": struct_def["arc"],
            "name_en": struct_def["name"]["en"],
            "name_zh": struct_def["name"]["zh"],
            "twist_clue": wp["twist_clue"],
            "twist_test": struct_def["twist_test"],
            "cause_chain": " -> ".join(b["cause"] for b in beat_sheet),
        },
        "character_bible": [protagonist, narrator],
        "beat_sheet": beat_sheet,
        "music_cues": music_cues,
        "shots": shots,
    }


def render_director_md(plan: dict) -> str:
    r = plan["research"]
    t = plan["tone"]
    st = plan["structure"]
    disc = plan["disclaimers"]

    lines = [
        f"# Director Plan: {plan['title']}",
        "",
        f"- Target duration: `{plan['target_s']:.1f}s`",
        f"- Tone pick: `{t['picked']}` ({t['label']}, pack `{t['pack']}`"
        + (f", rotated from `{t['previous_tone']}`)" if t.get("rotated_from_last") else ")"),
        f"- Story structure: `{st['id']}` {st['name_en']} ({st['arc']})",
        f"- Slogan: `{plan['slogan']}`",
        f"- Labels: `{disc['concept_label'] or 'none'}` | `{disc['dramatised_label'] or 'none'}`",
        "",
        "## 1. Research Notes & Human Stake",
        "",
        f"- Business (fictional/dramatised): {r['business']}",
        f"- Setting: {r['setting']}",
        f"- Human moment: {r['human_moment']}",
        f"- Human stake: {r.get('human_stake', '')}",
    ]
    if r.get("url"):
        lines.append(f"- Source link inspected: `{r['url']}`")
    if r.get("verified_facts"):
        lines.append("- Public facts noted: " + "; ".join(r["verified_facts"]))

    lines += [
        "",
        "## 2. Logline, Planted Clue & Layered Twist",
        "",
        f"{plan['logline']}",
        "",
        f"- Planted visual clue in Shot 1: {st['twist_clue']}",
        f"- Twist test: {st['twist_test']}",
        "",
        "## 3. Character Bible & Casting Lock",
        "",
        "| ID | Name | Role | Cast Actor Series | Wardrobe Lock | Voice | On-Camera Shots |",
        "|---|---|---|---|---|---|---|",
    ]
    for ch in plan["character_bible"]:
        shots_str = ", ".join(ch.get("shots_used") or ["VO only"])
        cast_id = ch.get("cast_actor_id") or ("off-camera" if ch["id"] == "@Narrator" else "locked-series")
        lines.append(
            f"| `{ch['id']}` | {ch['name']} | {ch['role']} | `{cast_id}` | {ch['wardrobe']} | "
            f"`{ch['voice']}` | {shots_str} |"
        )

    lines += [
        "",
        "## 4. Beat Sheet & Tempo Curve",
        "",
        "| Beat | Act | Window | Pace | Music Cue | Cause -> Effect |",
        "|---|---|---|---|---|---|",
    ]
    for b in plan["beat_sheet"]:
        lines.append(
            f"| `{b['beat_id']}` | `{b['act']}` | `{b['start_s']:.1f}s - {b['end_s']:.1f}s` ({b['dur_s']:.1f}s) | "
            f"`{b['pace']}` | `{b['music_cue']}` | {b['cause']} |"
        )

    lines += [
        "",
        "## 5. Shot List",
        "",
        "| Shot | Time | Template & Cast | Framing & Move | Action & Product/Clue | VO / Caption | SFX & Music |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in plan["shots"]:
        t0, t1 = s["start_s"], round(s["start_s"] + s["dur_s"], 2)
        vo_txt = f"{s['vo']['speaker']}: {s['vo']['line']}" if s["vo"]["line"] else f"[Captions-only, no VO] {s['caption']}"
        cast_tag = s["character"] or "cutaway"
        sfx_txt = f"SFX `{s['sfx']['cue']}` + Music `{s['music_cue']['track']}` ({s['music_cue']['transition']})"
        lines.append(
            f"| `{s['id']}` | `{t0:.1f}-{t1:.1f}s` | `{s['template']}` ({cast_tag}) | "
            f"{s['framing']}, {s['camera_move']} | {s['action']} | {vo_txt} | {sfx_txt} |"
        )
    lines.append("")
    return "\n".join(lines)


def plan_to_film_spec(plan: dict, aspect: str = "16:9", footage_map: dict[str, dict] | None = None) -> dict:
    """Convert a director `plan` + resolved `footage_map` into `film.json`."""
    from . import presets, spec as spec_mod, style as style_mod

    footage_map = footage_map or {}
    pack_name = plan["tone"]["pack"]
    pack = style_mod.load_pack(pack_name)
    disc = plan["disclaimers"]

    approved: list[str] = []

    def approve(txt: str) -> str:
        c = clean_line(txt)
        if c and c not in approved:
            approved.append(c)
        return c

    assets: list[dict] = []
    scenes: list[dict] = []
    titles: list[dict] = []
    sfx_events: list[dict] = []

    total_shots = len(plan["shots"])
    for idx, sh in enumerate(plan["shots"]):
        sid = sh["id"]
        dur = float(sh["dur_s"])
        start_s = float(sh["start_s"])
        is_last = idx == total_shots - 1
        ft = footage_map.get(sid) or {}

        asset_id = ""
        if ft.get("rel_path"):
            asset_id = f"clip_{sid.lower()}"
            assets.append({
                "id": asset_id,
                "kind": "video",
                "src": ft["rel_path"],
                "actor_id": ft.get("actor_id") or "",
                "framing_mode": ft.get("framing_mode") or "object_device",
                "licence": ft.get("licence") or "pexels",
                "provider": ft.get("provider") or "stock",
                "credit": ft.get("credit") or "",
                "source_url": ft.get("source_url") or "",
                "query": sh["footage_query"],
                "score": ft.get("score", 0),
                "thumb": ft.get("thumb_rel") or "",
            })

        tpl = sh.get("template") or ("chat_conversation" if sh.get("captions_only") else "footage_shot")
        trn = "cut"
        if idx > 0 and sh["act"] == "layered_twist" and plan["shots"][idx - 1]["act"] != "layered_twist":
            trn = "logo_swipe"

        sc: dict = {
            "id": sid,
            "beat": sh["act"],
            "pace": sh["pace"],
            "template": tpl,
            "dur": dur,
            "ss": float(ft.get("ss", 0.0)),
            "asset": asset_id,
            "motion": "hard_cuts_beat" if sh["pace"] == "fast" else ("ken_burns" if sh["pace"] in ("slow", "held") else "blur_reveal"),
            "transition": trn,
            "framing": sh["framing"],
            "action": sh["action"],
            "character": sh.get("character") or "",
            "footage_query": sh["footage_query"],
            "captions_only": bool(sh.get("captions_only")),
        }

        if sh.get("brand_tag"):
            sc["brand_tag"] = approve(sh["brand_tag"])

        vo_info = sh.get("vo") or {}
        if vo_info.get("line") and not sc["captions_only"]:
            sc["vo_line"] = approve(vo_info["line"])
            sc["vo_speaker"] = vo_info.get("speaker") or "@Narrator"
            sc["vo_voice"] = vo_info.get("voice") or "warm_narrator"
            sc["vo_speed"] = float(vo_info.get("speed") or 0.96)
            sc["vo_pause_before"] = float(vo_info.get("pause_before_s") or 0.16)
            sc["vo_pause_after"] = float(vo_info.get("pause_after_s") or 0.14)
            sc["vo_breath"] = bool(vo_info.get("breath", False))

        if tpl == "chat_conversation" and sh.get("chat"):
            chat = sh["chat"]
            hdr = approve(chat.get("header") or plan["research"]["business"])
            msgs = [{"sender": m["sender"], "text": approve(m["text"])} for m in chat["messages"]]
            sc["caption"] = approve(sh.get("caption") or msgs[1 % len(msgs)]["text"])
            sc["chat"] = {"device": chat.get("device", "phone"), "header": hdr, "messages": msgs}

        if tpl == "device_screen_insert" and sh.get("device_insert"):
            di = sh["device_insert"]
            rows_clean = [
                {
                    "tag": approve(r.get("tag") or "ITEM"),
                    "title": approve(r.get("title") or ""),
                    "detail": approve(r.get("detail") or ""),
                }
                for r in (di.get("rows") or [])
            ]
            sc["device_insert"] = {
                "device": di.get("device", "laptop"),
                "mode": di.get("mode", "tracked_screen"),
                "app_brand": approve(di.get("app_brand") or "Netie"),
                "workspace": approve(di.get("workspace") or plan["research"]["business"]),
                "status": approve(di.get("status") or "Sorted at closing"),
                "rows": rows_clean,
            }

        t_text = sh.get("title_overlay") or ""
        if t_text:
            approved_t = approve(t_text)
            t_at = round(start_s + (0.45 if is_last else 0.30), 2)
            t_dur = round(max(1.8, dur - (0.65 if is_last else 0.80)), 2)
            titles.append({
                "id": f"title_{sid.lower()}",
                "text": approved_t,
                "at": t_at,
                "dur": t_dur,
                "place": "center" if is_last else ("top-center" if aspect != "16:9" else "upper-left"),
                "motion": "blur_reveal",
                "size_pct": 0.062 if is_last else (0.044 if tpl == "device_screen_insert" else 0.048),
            })

        if idx == 0 and disc.get("concept_film") and disc.get("concept_label"):
            sc["badge"] = approve(disc["concept_label"])
        if is_last:
            closing_notes = []
            if disc.get("dramatised") and disc.get("dramatised_label"):
                closing_notes.append(approve(disc["dramatised_label"]))
            if disc.get("concept_film") and disc.get("concept_label"):
                closing_notes.append(approve(disc["concept_label"]))
            if closing_notes:
                sc["subline"] = " | ".join(closing_notes)

        sfx_info = sh.get("sfx") or {}
        if sfx_info.get("cue"):
            sfx_at = round(start_s + float(sfx_info.get("offset_s") or 0.0), 2)
            sfx_dur = round(min(dur, 4.5 if sfx_info["cue"] in ("room_tone", "crowd") else 0.85), 2)
            sfx_events.append({
                "id": f"sfx_{sid.lower()}",
                "shot": sid,
                "cue": sfx_info["cue"],
                "at": sfx_at,
                "dur": sfx_dur,
                "volume": float(sfx_info.get("volume") or 0.22),
                "licence": "mixkit",
            })

        scenes.append(sc)

    vo_script = " ".join(s["vo_line"] for s in scenes if s.get("vo_line")).strip()
    if vo_script:
        approve(vo_script)

    raw_spec = {
        "kind": "film",
        "meta": {
            "slug": re.sub(r"[^a-z0-9\-]+", "-", plan["research"]["business"].lower()).strip("-") or "sea-story",
            "title": plan["title"],
            "audience": "Small-business owners and teams on mobile and web",
            "lang": "en",
            "aspect": aspect,
            "fps": presets.export_preset(aspect)["fps"],
            "target_s": plan["target_s"],
            "spec_work": bool(disc.get("concept_film")),
            "concept_film": bool(disc.get("concept_film")),
            "concept_label": disc.get("concept_label") or "",
            "dramatised": bool(disc.get("dramatised")),
            "dramatised_label": disc.get("dramatised_label") or "",
            "social_cut": aspect in ("9:16", "4:5"),
            "slogan": plan["slogan"],
            "source": "Dramatised story with sample data, not real",
        },
        "style": {
            "pack": pack_name,
            "tone": plan["tone"]["picked"],
            "structure": plan["structure"]["id"],
            "arc": plan["structure"]["arc"],
            "grade": plan["grade"],
            "brand": {
                "name": plan["research"]["business"],
                "logo_text": "",
                "accent": pack["colors"]["accent"],
                "accent2": pack["colors"]["accent2"],
            },
            "theme": {
                "bg": pack["colors"]["bg"],
                "surface": pack["colors"]["surface"],
                "ink": pack["colors"]["ink"],
                "muted": pack["colors"]["muted"],
                "accent": pack["colors"]["accent"],
                "accent2": pack["colors"]["accent2"],
                "font_title": "Outfit",
                "font_body": "Inter",
                "font_caption": "Inter",
                "default_motion": "blur_reveal",
                "default_transition": "cut",
                "caption_style": TONES[plan["tone"]["picked"]]["caption_style"],
                "bpm": pack["motion"]["bpm"],
            },
        },
        "director_plan": {
            "logline": plan["logline"],
            "research": plan["research"],
            "tone": plan["tone"],
            "character_bible": plan["character_bible"],
            "beat_sheet": plan["beat_sheet"],
        },
        "storyboard": {
            "arc": plan["structure"]["arc"],
            "structure": plan["structure"]["id"],
            "structure_name": plan["structure"]["name_en"],
            "brand_name": plan["research"]["business"],
            "total_s": plan["target_s"],
            "cause_chain": plan["structure"]["cause_chain"],
            "twist_seed": plan["structure"]["twist_clue"],
            "claims": list(approved[:10]),
            "beats": [
                {
                    "index": s["index"],
                    "id": s["id"],
                    "role": s["act"],
                    "pace": s["pace"],
                    "template": s["template"],
                    "character": s["character"],
                    "start": s["start_s"],
                    "dur": s["dur_s"],
                    "framing": s["framing"],
                    "action": s["action"],
                    "footage_query": s["footage_query"],
                    "headline": s["title_overlay"] or s["action"],
                    "vo_line": s["vo"]["line"],
                    "caption": s["caption"],
                    "sfx_cue": s["sfx"]["cue"],
                    "music_cue": s["music_cue"]["track"],
                }
                for s in plan["shots"]
            ],
        },
        "assets": assets,
        "scenes": scenes,
        "titles": titles,
        "moves": [],
        "sfx": sfx_events,
        "vo": {
            "provider": "kokoro",
            "script": vo_script,
            "voice": plan["character_bible"][-1]["voice"],
            "speed": 0.95,
            "delay": 0.20,
            "breaths": True,
            "enabled": bool(vo_script),
        },
        "captions": {
            "style": TONES[plan["tone"]["picked"]]["caption_style"],
            "enabled": True,
        },
        "music": {
            "track": plan["music_cues"][-1]["track"],
            "licence": "mixkit",
            "volume": 0.22,
            "duck": True,
            "cues": plan["music_cues"],
        },
        "onscreen_copy": approved,
    }
    return spec_mod.normalise(raw_spec)
