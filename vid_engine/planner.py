"""Director Planner: brief or client link -> research -> logline -> 剧情 arc -> character bible -> beat sheet -> shot list.

Stages:
1. Research notes (from brief and optional URL fetch, stripping PII/emails/keys)
2. Tone rotation (`warm`, `apple-drop`, `funny-pro`, `heartwarming` -- rotates away from the last film's tone)
3. Logline + 4-act 剧情 structure (`hook`, `setup`, `layered_twist`, `payoff`, reusing S1..S8)
4. Character bible (same person across shots, matching wardrobe & lighting within one day, assigned voice)
5. Beat sheet with act pace curve (`setup` slow, `layered_twist` faster, `payoff` held hit) + shot list
   with framing, action, character, footage query, VO line, caption, SFX cue and music cue.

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
    "hook": {"pace": "medium", "mult": 0.95, "vo_speed": 0.96},
    "setup": {"pace": "slow", "mult": 1.20, "vo_speed": 0.93},
    "layered_twist": {"pace": "fast", "mult": 0.78, "vo_speed": 1.01},
    "payoff": {"pace": "held", "mult": 1.28, "vo_speed": 0.91},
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
    """Pick a tone; when none is forced, rotate away from the last film's tone."""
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
    """Extract structured research notes from a brief and optional public URL."""
    notes = {
        "url": "",
        "page_title": "",
        "business": "",
        "domain_world": "roastery",
        "setting": "Southeast Asian shophouse roastery and morning cafe",
        "human_moment": "An owner-operator spending late nights reconciling wholesale orders instead of focusing on the morning craft.",
        "verified_facts": [],
        "concept_film": True,
        "dramatised": True,
    }

    if url and allow_fetch:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.hostname not in ("localhost", "127.0.0.1"):
            notes["url"] = f"{parsed.scheme}://{parsed.hostname}{parsed.path}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "VidEnginePlanner/0.2"})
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
    # Detect trade world so queries, props and wardrobe match the business
    if any(k in low for k in ("coffee", "roast", "kopi", "cafe", "barista", "espresso", "kopitiam")):
        notes["domain_world"] = "roastery"
        notes["setting"] = "Shophouse coffee roastery and morning espresso bar on Jalan Bunga"
        notes["human_moment"] = "Morning wholesale roast bags and cafe queues used to mean midnight spreadsheet tallying."
    elif any(k in low for k in ("bakery", "bread", "pastry", "dough", "cake", "kaya")):
        notes["domain_world"] = "bakery"
        notes["setting"] = "Family shophouse bakery kitchen before sunrise"
        notes["human_moment"] = "Kneading the first batch while juggling wholesale hotel pastry counts."
    elif any(k in low for k in ("logistics", "freight", "parcel", "dispatch", "delivery", "warehouse")):
        notes["domain_world"] = "logistics"
        notes["setting"] = "Regional dispatch bay and neighbourhood delivery route"
        notes["human_moment"] = "Drivers and dispatchers matching address changes before the morning trucks roll."
    elif any(k in low for k in ("tea", "teahouse", "matcha", "oolong")):
        notes["domain_world"] = "teahouse"
        notes["setting"] = "Heritage tea studio and tasting counter"
        notes["human_moment"] = "Steeping small-batch leaves while wholesale orders arrive on mobile."
    else:
        notes["domain_world"] = "craft_shop"
        notes["setting"] = "Independent Southeast Asian workshop and storefront"
        notes["human_moment"] = "A small team keeping craft quality high while daily admin runs quietly behind them."

    # Extract explicit named shop/subject if given in brief (fictional/dramatised)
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
    """Domain-authentic character bible + 8-shot story blueprint with real stock footage queries."""
    if world == "bakery":
        return {
            "protagonist": {
                "id": "@Mei",
                "name": "Mei",
                "role": "Head baker and second-generation co-owner",
                "age_build": "Early 30s Southeast Asian woman, calm focused posture",
                "face_lock": "Warm oval face, dark brown eyes, hair tied back neatly",
                "wardrobe": "Unbranded cream cotton baker apron over olive linen shirt, rolled sleeves, plain silver watch",
                "lighting_lock": "Warm 3400K morning bakery oven and window key light from camera left across all shots",
                "voice": "af_bella",
                "pace": 0.95,
                "visual_anchors": ["baker", "woman", "hands", "dough", "kitchen", "warm"],
            },
            "narrator_voice": "bf_emma",
            "logline": (
                f"At {business}, regulars wonder how Mei bakes forty morning trays with a team of two; "
                "the twist is that closing-time orders now sort themselves before she unties her apron."
            ),
            "twist_clue": "Pre-labelled hotel pastry crates already stacked calmly behind the flour table in shot 1.",
            "shots": [
                {"act": "hook", "framing": "Macro Close-Up", "camera_move": "Slow push-in",
                 "action": "Mixer hooks turning rich morning dough in warm kitchen light.",
                 "footage_query": "bakery mixer dough kitchen close up", "footage_tags": ["bakery", "dough", "mixer", "kitchen"],
                 "vo": ("@Narrator", "Five fifteen in the shophouse kitchen, and the street outside is still dark."),
                 "title": "", "sfx": ("room_tone", 0.0, 0.16)},
                {"act": "setup", "framing": "Medium Close-Up", "camera_move": "Subtle handheld observation",
                 "action": "Dusting fine sugar onto fresh warm pastries on a wooden tray.",
                 "footage_query": "dusting sugar fresh pastry bakery", "footage_tags": ["bread", "pastry", "bakery", "sugar"],
                 "vo": ("@Narrator", "Neighbours assume Mei stays past midnight counting every cafe and hotel tray by hand."),
                 "title": "Forty trays before sunrise.", "sfx": ("room_tone", 0.1, 0.14)},
                {"act": "setup", "framing": "Close-Up Hands", "camera_move": "Locked-off counter",
                 "action": "Hands tapping a smartphone beside the workbench as a morning order arrives.",
                 "footage_query": "hands typing cell phone desk", "footage_tags": ["smartphone", "phone", "hands"],
                 "vo": ("", ""), "title": "",
                 "chat": {"device": "phone", "header": "Morning Wholesale",
                          "messages": [
                              {"sender": "them", "text": "Can we add six sourdough loaves for 7 AM?"},
                              {"sender": "me", "text": "Already scaled into batch two."},
                              {"sender": "me", "text": "Warm at the counter by 6:45."},
                          ]},
                 "sfx": ("phone_buzz", 0.25, 0.30)},
                {"act": "layered_twist", "framing": "Medium Shot", "camera_move": "Crisp cut push",
                 "action": "Woman owner reviewing clean morning batch totals on her laptop.",
                 "footage_query": "entrepreneur woman typing laptop", "footage_tags": ["small-business", "laptop", "woman"],
                 "vo": ("@Narrator", "Here is the secret. Nobody stayed late."),
                 "title": "Zero midnight spreadsheets.", "sfx": ("whoosh", 0.0, 0.28)},
                {"act": "layered_twist", "framing": "Close-Up", "camera_move": "Tracking hands",
                 "action": "Shaping dough loaves briskly on the floured bench.",
                 "footage_query": "chef shaping dough flour kitchen", "footage_tags": ["bread", "dough", "kitchen"],
                 "vo": ("@Narrator", "Every message, invoice, and flour weight was tallied automatically at closing time."),
                 "title": "", "sfx": ("ui_tap", 0.15, 0.22)},
                {"act": "layered_twist", "framing": "Close-Up Hands", "camera_move": "Crisp tabletop",
                 "action": "Two pairs of hands sealing warm kraft boxes with paper tape for dispatch.",
                 "footage_query": "hands sealing package tape delivery", "footage_tags": ["delivery", "package", "hands"],
                 "vo": ("@Narrator", "By six thirty, every wholesale box is sealed and routed."),
                 "title": "Craft stays in human hands.", "sfx": ("whoosh", 0.0, 0.24)},
                {"act": "payoff", "framing": "Medium Two-Shot", "camera_move": "Warm steady hold",
                 "action": "Regulars smiling and talking together across the morning counter.",
                 "footage_query": "customers chatting counter coffee shop", "footage_tags": ["cafe", "customers", "counter"],
                 "vo": ("@Mei", "Two of us run the whole bakehouse, and we still make breakfast on time."),
                 "title": "", "sfx": ("crowd", 0.0, 0.16)},
                {"act": "payoff", "framing": "Close-Up Hero Hold", "camera_move": "Slow cinema settle",
                 "action": "Pouring hot morning kopi beside fresh loaves on rustic wood.",
                 "footage_query": "pouring coffee cup rustic table", "footage_tags": ["coffee", "cafe", "pouring", "tea"],
                 "vo": ("@Narrator", f"Built for small teams doing real work. {SLOGAN}"),
                 "title": SLOGAN, "sfx": ("impact", 0.08, 0.28)},
            ],
        }

    # Default SEA small-business scenario: shophouse coffee roastery & espresso bar ("Bunga Pagi Roasters", Jalan Bunga)
    return {
        "protagonist": {
            "id": "@Lin",
            "name": "Lin",
            "role": "Head roaster and shophouse cafe co-owner",
            "age_build": "Early 30s Southeast Asian craft roaster, calm steady hands",
            "face_lock": "Warm approachable expression, dark eyes, neat tied hair",
            "wardrobe": "Unbranded indigo canvas roaster apron over plain stone-grey cotton tee, rolled sleeves, steel watch",
            "lighting_lock": "Warm golden morning shophouse light from camera left, rich espresso browns and brass highlights",
            "voice": "af_heart",
            "pace": 0.95,
            "visual_anchors": ["barista", "coffee", "woman", "hands", "cafe", "warm"],
        },
        "narrator_voice": "bf_emma",
        "logline": (
            f"On Jalan Bunga, hotel buyers wonder how {business} ships thirty custom roast bags before 7 AM "
            "with a team of two; the twist is that closing-time orders reconcile themselves overnight so morning belongs to the roast."
        ),
        "twist_clue": "Sealed kraft roast parcels already lined up neatly beside the espresso bar in shot 1.",
        "shots": [
            {"act": "hook", "framing": "Macro Close-Up", "camera_move": "Slow push-in",
             "action": "Rich espresso extracting into a warm ceramic cup before the street wakes.",
             "footage_query": "cup filled coffee machine espresso close up", "footage_tags": ["coffee", "barista", "espresso"],
             "vo": ("@Narrator", "Five thirty on Jalan Bunga, and the shophouse shutter is still half down."),
             "title": "", "sfx": ("room_tone", 0.0, 0.16)},
            {"act": "setup", "framing": "Medium Shot", "camera_move": "Calm observational pan",
             "action": "Skilled barista working calmly behind the warm timber espresso bar.",
             "footage_query": "skilled employee working coffee shop barista", "footage_tags": ["barista", "coffee", "cafe"],
             "vo": ("@Narrator", "Regulars think Lin stays up past midnight matching hotel roast orders by hand."),
             "title": "Thirty bags before seven.", "sfx": ("room_tone", 0.1, 0.15)},
            {"act": "setup", "framing": "Close-Up Hands", "camera_move": "Locked-off tabletop",
             "action": "Hands holding a smartphone at the wooden bench as a buyer message lands.",
             "footage_query": "hands person typing cell phone desk", "footage_tags": ["smartphone", "phone", "hands"],
             "vo": ("", ""), "title": "",
             "chat": {"device": "phone", "header": "Straits Hotel Kitchen",
                      "messages": [
                          {"sender": "them", "text": "Need twelve bags of house roast by 7 AM."},
                          {"sender": "me", "text": "Already weighed and ground."},
                          {"sender": "me", "text": "Leaving for your kitchen now."},
                      ]},
             "sfx": ("phone_buzz", 0.20, 0.30)},
            {"act": "layered_twist", "framing": "Medium Close-Up", "camera_move": "Crisp beat cut",
             "action": "Woman co-owner glancing once at clean dispatch totals on her laptop.",
             "footage_query": "entrepreneur woman typing laptop desk", "footage_tags": ["small-business", "laptop", "woman"],
             "vo": ("@Narrator", "She never stayed late. Every wholesale note sorted itself at closing time."),
             "title": "Sorted at closing time.", "sfx": ("whoosh", 0.0, 0.28)},
            {"act": "layered_twist", "framing": "Close-Up", "camera_move": "Tracking pour",
             "action": "Steamed milk pouring crisp latte art in one smooth motion.",
             "footage_query": "barista latte art pouring milk coffee", "footage_tags": ["barista", "coffee", "latte"],
             "vo": ("@Narrator", "Roast weights, stock alerts, and delivery dockets lined up before she locked the door."),
             "title": "", "sfx": ("ui_tap", 0.15, 0.22)},
            {"act": "layered_twist", "framing": "Close-Up Hands", "camera_move": "Brisk bench cut",
             "action": "Two pairs of hands sealing brown kraft coffee boxes cleanly with tape.",
             "footage_query": "hands sealing package tape delivery", "footage_tags": ["delivery", "package", "hands"],
             "vo": ("@Narrator", "No lost slips. No re-typing the same order three times."),
             "title": "Craft stays in human hands.", "sfx": ("whoosh", 0.0, 0.25)},
            {"act": "payoff", "framing": "Medium Two-Shot", "camera_move": "Warm steady frame",
             "action": "Morning regulars chatting warmly across the neighbourhood coffee counter.",
             "footage_query": "customers chatting counter coffee shop", "footage_tags": ["cafe", "customers", "counter"],
             "vo": ("@Lin", "Two of us run the roastery and the bar, without taking admin home."),
             "title": "", "sfx": ("crowd", 0.0, 0.17)},
            {"act": "payoff", "framing": "Close-Up Hero Hold", "camera_move": "Held cinema settle",
             "action": "Pouring fresh black kopi into a cup on a sunlit rustic table.",
             "footage_query": "pouring coffee cup coffee shop table", "footage_tags": ["cafe", "coffee", "pouring", "tea"],
             "vo": ("@Narrator", f"Made for small teams who build real things. {SLOGAN}"),
             "title": SLOGAN, "sfx": ("impact", 0.08, 0.28)},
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

    # Stage 1: Research notes
    research = research_source(brief, url=url or inp.get("url"), allow_fetch=allow_fetch)
    if inp.get("business"):
        research["business"] = clean_line(inp["business"])
    if "dramatised" in inp:
        research["dramatised"] = bool(inp["dramatised"])
    if "concept_film" in inp:
        research["concept_film"] = bool(inp["concept_film"])

    # Stage 2: Tone pick (rotates away from previous film automatically)
    tone = pick_rotated_tone(inp.get("tone") or inp.get("style_tone"), history_path=history_path)
    t_meta = tone["meta"]

    # Stage 3: Structure + Logline + Character Bible
    struct_def = structures.resolve(inp.get("structure") or inp.get("story") or t_meta["default_structure"])
    wp = _world_pack(research["domain_world"], research["business"])
    protagonist = dict(wp["protagonist"])
    narrator = {
        "id": "@Narrator",
        "name": "Narrator",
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
    # Stage 4: Beat sheet with act pace curve (`setup` slow, `layered_twist` faster, `payoff` held)
    raw_weights = [ACT_PACE[s["act"]]["mult"] for s in raw_shots]
    # Give final payoff shot extra breathing room so slogan + disclaimers land unhurried
    raw_weights[-1] *= 1.18
    w_sum = sum(raw_weights)
    shot_durs = [round(target_s * w / w_sum, 2) for w in raw_weights]
    drift = round(round(target_s, 2) - sum(shot_durs), 2)
    shot_durs[-1] = round(max(3.5, shot_durs[-1] + drift), 2)

    shots: list[dict] = []
    cur_t = 0.0
    protagonist_shots: list[str] = []

    # Determine music cue change point (at start of `layered_twist`)
    twist_idx = next((i for i, s in enumerate(raw_shots) if s["act"] == "layered_twist"), len(raw_shots) // 2)

    for idx, (rs, dur) in enumerate(zip(raw_shots, shot_durs, strict=True), 1):
        sid = f"SH{idx:02d}"
        act = rs["act"]
        pace_info = ACT_PACE[act]
        speaker, vo_line = rs["vo"]
        vo_line = clean_line(vo_line)
        is_chat = bool(rs.get("chat"))
        char_id = protagonist["id"] if act in ("setup", "layered_twist", "payoff") else protagonist["id"]
        protagonist_shots.append(sid)

        cue_num = 1 if (idx - 1) < twist_idx else 2
        cue_track = t_meta["setup_music"] if cue_num == 1 else t_meta["payoff_music"]
        cue_trn = "start" if idx == 1 else (t_meta["music_transition"] if (idx - 1) == twist_idx else "hold")

        sfx_type, sfx_off, sfx_vol = rs["sfx"]
        voice_id = protagonist["voice"] if speaker == protagonist["id"] else narrator["voice"]
        caption_txt = (
            clean_line(rs["chat"]["messages"][-1]["text"])
            if is_chat else vo_line
        )

        shot_obj = {
            "id": sid,
            "index": idx,
            "act": act,
            "pace": pace_info["pace"],
            "start_s": round(cur_t, 2),
            "dur_s": dur,
            "framing": rs["framing"],
            "camera_move": rs["camera_move"],
            "character": char_id,
            "wardrobe": protagonist["wardrobe"],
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
                "pause_before_s": 0.22 if idx == 1 else (0.28 if act == "payoff" else 0.16),
                "pause_after_s": 0.24 if act == "payoff" else 0.14,
                "breath": act in ("setup", "payoff") and bool(vo_line),
            },
            "caption": caption_txt,
            "chat": rs.get("chat"),
            "title_overlay": clean_line(rs.get("title") or ""),
            "sfx": {
                "cue": sfx_type,
                "offset_s": sfx_off,
                "volume": sfx_vol,
            },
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

    # Group shots into the 4-act Beat Sheet
    beat_sheet: list[dict] = []
    act_Order = ["hook", "setup", "layered_twist", "payoff"]
    act_causes = {
        "hook": "Opens in media res before dawn with a tangible craft image and planted clue.",
        "setup": "Because the work looks labour-intensive, regulars assume late-night manual admin.",
        "layered_twist": "Because orders arrived and reconciled automatically at closing, the overnight grind is revealed as a myth.",
        "payoff": f"Because admin runs quietly, a two-person shop thrives and delivers the truth: {SLOGAN}",
    }
    for act_name in act_Order:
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

    plan = {
        "kind": "director_plan",
        "title": f"{research['business']} - The Morning Batch",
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
    return plan


def render_director_md(plan: dict) -> str:
    """Format `plan` as a clean laptop-ASCII `director.md` shooting script & bible."""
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
        "## 1. Research Notes",
        "",
        f"- Business (fictional/dramatised): {r['business']}",
        f"- Setting: {r['setting']}",
        f"- Human moment: {r['human_moment']}",
    ]
    if r.get("url"):
        lines.append(f"- Source link inspected: `{r['url']}`")
    if r.get("verified_facts"):
        lines.append("- Public facts noted: " + "; ".join(r["verified_facts"]))

    lines += [
        "",
        "## 2. Logline & Twist Test",
        "",
        f"{plan['logline']}",
        "",
        f"- Planted clue in Shot 1: {st['twist_clue']}",
        f"- Twist test: {st['twist_test']}",
        "",
        "## 3. Character Bible (Wardrobe & Voice Lock)",
        "",
        "| ID | Name | Role | Wardrobe (locked within one day) | Lighting Lock | Voice | Shots |",
        "|---|---|---|---|---|---|---|",
    ]
    for ch in plan["character_bible"]:
        shots_str = ", ".join(ch.get("shots_used") or ["VO"])
        lines.append(
            f"| `{ch['id']}` | {ch['name']} | {ch['role']} | {ch['wardrobe']} | "
            f"{ch['lighting_lock']} | `{ch['voice']}` | {shots_str} |"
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
        "| Shot | Time | Act / Pace | Framing & Move | Action & Footage Query | VO / Caption | Title in Edit | SFX & Music |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in plan["shots"]:
        t0, t1 = s["start_s"], round(s["start_s"] + s["dur_s"], 2)
        vo_txt = f"{s['vo']['speaker']}: {s['vo']['line']}" if s["vo"]["line"] else f"[Captions-only chat] {s['caption']}"
        title_txt = s["title_overlay"] or "-"
        sfx_txt = f"SFX `{s['sfx']['cue']}` + Music `{s['music_cue']['track']}` ({s['music_cue']['transition']})"
        lines.append(
            f"| `{s['id']}` | `{t0:.1f}-{t1:.1f}s` | `{s['act']}` ({s['pace']}) | "
            f"{s['framing']}, {s['camera_move']} | {s['action']} (`{s['footage_query']}`) | "
            f"{vo_txt} | {title_txt} | {sfx_txt} |"
        )
    lines.append("")
    return "\n".join(lines)


def plan_to_film_spec(plan: dict, aspect: str = "16:9", footage_map: dict[str, dict] | None = None) -> dict:
    """Convert a director `plan` + resolved `footage_map` (`shot_id -> asset_dict`) into `film.json`."""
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
                "licence": ft.get("licence") or "pexels",
                "provider": ft.get("provider") or "stock",
                "credit": ft.get("credit") or "",
                "source_url": ft.get("source_url") or "",
                "query": sh["footage_query"],
                "score": ft.get("score", 0),
                "thumb": ft.get("thumb_rel") or "",
            })

        tpl = "chat_conversation" if sh.get("captions_only") and sh.get("chat") else "footage_shot"
        trn = "cut"
        if idx > 0:
            if sh["act"] == "layered_twist" and plan["shots"][idx - 1]["act"] != "layered_twist":
                trn = "logo_swipe"
            elif sh["pace"] == "fast":
                trn = "cut"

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
            "character": sh["character"],
            "footage_query": sh["footage_query"],
            "captions_only": bool(sh.get("captions_only")),
        }

        vo_info = sh.get("vo") or {}
        if vo_info.get("line") and not sc["captions_only"]:
            sc["vo_line"] = approve(vo_info["line"])
            sc["vo_speaker"] = vo_info.get("speaker") or "@Narrator"
            sc["vo_voice"] = vo_info.get("voice") or "bf_emma"
            sc["vo_speed"] = float(vo_info.get("speed") or 0.96)
            sc["vo_pause_before"] = float(vo_info.get("pause_before_s") or 0.16)
            sc["vo_pause_after"] = float(vo_info.get("pause_after_s") or 0.14)
            sc["vo_breath"] = bool(vo_info.get("breath", False))

        if tpl == "chat_conversation":
            chat = sh["chat"]
            hdr = approve(chat.get("header") or plan["research"]["business"])
            msgs = [{"sender": m["sender"], "text": approve(m["text"])} for m in chat["messages"]]
            sc["caption"] = approve(sh.get("caption") or msgs[-1]["text"])
            sc["chat"] = {"device": chat.get("device", "phone"), "header": hdr, "messages": msgs}

        # Titles added in the edit (never burned into raw footage; never a standalone logo card on social cuts)
        t_text = sh.get("title_overlay") or ""
        if t_text:
            approved_t = approve(t_text)
            t_at = round(start_s + (0.45 if is_last else 0.35), 2)
            t_dur = round(max(1.8, dur - (0.65 if is_last else 0.85)), 2)
            titles.append({
                "id": f"title_{sid.lower()}",
                "text": approved_t,
                "at": t_at,
                "dur": t_dur,
                "place": "center" if is_last else ("top-center" if aspect != "16:9" else "upper-left"),
                "motion": "blur_reveal",
                "size_pct": 0.062 if is_last else 0.048,
            })

        # Stamp Concept & Dramatised disclaimers cleanly on the opening/closing live-action shots
        if idx == 0 and disc.get("concept_film") and disc.get("concept_label"):
            sc["badge"] = approve(disc["concept_label"])
        if is_last:
            closing_notes = []
            if disc.get("dramatised") and disc.get("dramatised_label"):
                closing_notes.append(approve(disc["dramatised_label"]))
            if disc.get("concept_film") and disc.get("concept_label"):
                closing_notes.append(approve(disc["concept_label"]))
            if closing_notes:
                sc["subline"] = approve(" | ".join(closing_notes))
                for part in closing_notes:
                    approve(part)

        # SFX track event per shot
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
            "claims": list(approved[:8]),
            "beats": [
                {
                    "index": s["index"],
                    "id": s["id"],
                    "role": s["act"],
                    "pace": s["pace"],
                    "template": "chat_conversation" if s["captions_only"] else "footage_shot",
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
