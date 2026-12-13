"""Voice-First Director Planner (`vid_engine/planner.py`).

Plans multi-mode short brand films driven by the 20-film empirical corpus (`vid_engine/pacing.py`):
1. Research & non-coffee SEA world selection (`tuition_workshop` default: *Pelita Maths Studio*; also supports
   `pottery_workshop`: *Tanah & Kiln Ceramics*, `bakery`, etc.).
2. Spoken Script First: fewer, complete, natural sentences combining:
   - Two-person on-camera `dialogue` (shot / reverse-shot / OTS / wide two-shot with lip sync & varied turn gaps),
   - Multi-shot back-script `vo` paragraphs over hands-only B-roll & planar-tracked Netie `device_screen_insert`,
   - Speech-free `ambient` natural-sound moments (page turn, apron straps, room tone) so the scene breathes,
   - Silent `chat` UI beat (`3.5 wps + 0.85s` beat).
3. Storyboard Escalation (`energy_curve` in `plan.json` & ASCII curve in `director.md`):
   - Act I (`setup`, energy `2..3`): intimate, still framing in one corner + natural-sound breathing beat,
   - Act II (`layered_twist`, energy `5..8`): rising motion, workbench laptop insert, wider two-shot turn,
   - Act III (`payoff`, energy `9 -> 4 -> 2`): special slow-motion golden wide reveal -> solitary clean slogan
     (`"Do more. Hire less."`) -> quiet closing label line.
4. Budget discipline: if estimated voice-first runtime exceeds `max_s`, optional lines are trimmed in the planner,
   never sped up or truncated in the edit.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from . import pacing, structures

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
    "hook": {"pace": "medium", "mult": 1.00, "vo_speed": 0.96},
    "setup": {"pace": "slow", "mult": 1.15, "vo_speed": 0.95},
    "layered_twist": {"pace": "fast", "mult": 0.88, "vo_speed": 0.97},
    "payoff": {"pace": "held", "mult": 1.28, "vo_speed": 0.94},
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
    """Default to a warm Southeast Asian neighbourhood tuition & study workshop (never defaulting to coffee!)."""
    notes = {
        "url": "",
        "page_title": "",
        "business": "Pelita Maths Studio",
        "domain_world": "tuition_workshop",
        "setting": "Warm timber-shelved neighbourhood maths & science tuition workshop in Petaling Jaya",
        "human_moment": "Mentor Cikgu Harun and his junior tutor nephew Danish used to stay past 10 PM matching parent fee receipts and re-booking Saturday make-up seats by hand.",
        "human_stake": "Finishing the last Form 5 problem at 8 PM and actually walking out together while the street supper stall is still open.",
        "verified_facts": [],
        "concept_film": True,
        "dramatised": True,
    }

    if url and allow_fetch:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.hostname not in ("localhost", "127.0.0.1"):
            notes["url"] = f"{parsed.scheme}://{parsed.hostname}{parsed.path}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "VidEnginePlanner/0.5"})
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
    if any(k in low for k in ("pottery", "ceramic", "clay", "kiln", "stoneware", "artisan", "family workshop")):
        notes["domain_world"] = "pottery_workshop"
        notes["business"] = "Tanah & Kiln Workshop"
        notes["setting"] = "Sunlit shophouse stoneware & pottery workshop with timber drying shelves"
        notes["human_moment"] = "Sisters Maya and Rina used to lose every evening reconciling boutique hotel dinnerware dockets and clay stock after throwing at the wheel."
        notes["human_stake"] = "Closing the kiln ledger at 6 PM so their evenings belong to the craft and each other."
    elif any(k in low for k in ("bakery", "bread", "pastry", "dough", "loaf")):
        notes["domain_world"] = "bakery"
        notes["business"] = "Kampung Loaf House"
        notes["setting"] = "Family shophouse bakery kitchen before sunrise"
        notes["human_moment"] = "Kneading the first batch while late hotel pastry orders threaten family mornings."
        notes["human_stake"] = "Finishing forty hotel trays on time without losing every evening to order books."

    m = re.search(
        r"(?:for|about|called|named)\s+([A-Z][A-Za-z0-9 &']{2,32}?)(?=\s+(?:in|on|about|showing|where|that|who|with|a\b)\b|[,.!(]|$)",
        brief or "",
    )
    if m:
        notes["business"] = clean_line(m.group(1))
    if "not dramatised" in low or "official client" in low:
        notes["dramatised"] = False
    if "own brand" in low or "signed client" in low:
        notes["concept_film"] = False
    return notes


def _world_pack(world: str, business: str) -> dict:
    """Multi-mode Voice-First blueprint: shot/reverse-shot dialogue + ambient breath + chat + 2-shot VO span + 3-beat calm ending."""
    if world == "pottery_workshop":
        chars = [
            {
                "id": "@Maya",
                "name": "Maya",
                "gender": "female",
                "preferred_actor_id": "potter_maya_400",
                "role": f"{business} lead ceramicist and elder sister",
                "age_build": "Early 30s Southeast Asian ceramic artist",
                "face_lock": "Dark hair tied back, warm focused expression",
                "wardrobe": "Vibrant red ribbed sweater under blue denim workshop apron",
                "lighting_lock": "Warm natural window light across brick and timber shelves",
                "voice": "af_heart",
                "pace": 0.95,
                "visual_anchors": ["pottery", "maya", "red", "apron"],
            },
            {
                "id": "@Rina",
                "name": "Rina",
                "gender": "female",
                "preferred_actor_id": "potter_rina_400",
                "role": f"{business} co-founder and glaze apprentice",
                "age_build": "Late 20s ceramicist",
                "face_lock": "Long dark hair, warm smile",
                "wardrobe": "Cream knit sweater under matching blue denim workshop apron",
                "lighting_lock": "Warm natural window light across brick and timber shelves",
                "voice": "af_bella",
                "pace": 0.96,
                "visual_anchors": ["pottery", "rina", "sisters", "apron"],
            },
        ]
        return {
            "characters": chars,
            "narrator_voice": "warm_narrator",
            "logline": (
                f"At {business}, sisters Maya and Rina finish trimming forty-two stoneware sets before dusk; "
                "instead of spending the night reconciling hotel dockets by hand, Netie sorted every order, "
                "clay alert, and firing batch on their workbench laptop so they lock up while the sky is still gold."
            ),
            "twist_clue": "Forty-two trimmed stoneware vessels rest cleanly on the drying shelf before dusk while neither sister touches a paper ledger.",
            "shots": [
                {
                    "act": "hook", "energy": 2, "speech_mode": "dialogue", "lip_sync": True,
                    "template": "footage_shot", "character": "@Maya", "ss": 0.8,
                    "framing": "Medium Wheel Shot (@Maya, On-Camera Lip-Sync)",
                    "camera_move": "Still locked tripod",
                    "action": "Maya in red sweater and denim apron centers stoneware clay at the wheel and asks Rina about the foot ring.",
                    "footage_query": "pottery ceramic maya red apron wheel dialogue workshop",
                    "footage_tags": ["pottery", "maya", "red", "apron", "wheel"],
                    "vo": ("@Maya", "Hold the rib steady. Did the glaze batch for Straits Hotel clear?"),
                    "pause_after_kind": "quick_turn",
                    "title": "",
                    "sfx": ("room_tone", 0.0, 0.13),
                },
                {
                    "act": "setup", "energy": 3, "speech_mode": "dialogue", "lip_sync": True,
                    "template": "footage_shot", "character": "@Rina", "ss": 4.2,
                    "framing": "Reverse Two-Shot (@Rina Replies, On-Camera Lip-Sync)",
                    "camera_move": "Gentle observational hold",
                    "action": "Rina in cream sweater looks across the wheel toward Maya and answers with a calm smile.",
                    "footage_query": "pottery rina sisters smiling talking dialogue reverse apron",
                    "footage_tags": ["pottery", "rina", "smiling", "dialogue", "apron"],
                    "vo": ("@Rina", "Checked before noon. Forty-two stoneware sets are drying on the rack."),
                    "pause_after_kind": "reflective_turn",
                    "title": "",
                    "sfx": ("laughter", 0.1, 0.14),
                },
                {
                    "act": "setup", "energy": 2, "speech_mode": "ambient", "lip_sync": False,
                    "template": "footage_shot", "character": "", "ss": 0.6, "dur_floor": 2.5,
                    "framing": "Intimate Close-Up (Ambient Natural Sound, No Speech)",
                    "camera_move": "Still breathing frame",
                    "action": "Quiet studio moment tying denim apron straps as warm afternoon light settles across the brick wall.",
                    "footage_query": "ambient apron straps pottery quiet breath workshop",
                    "footage_tags": ["ambient", "apron", "pottery", "quiet"],
                    "vo": ("", ""),
                    "title": "",
                    "sfx": ("footsteps", 0.15, 0.19),
                },
                {
                    "act": "setup", "energy": 5, "speech_mode": "chat", "lip_sync": False,
                    "template": "chat_conversation", "character": "", "ss": 0.4,
                    "framing": "Tabletop Smartphone Insert (Silent Reading Beat)",
                    "camera_move": "Locked tabletop",
                    "action": "Hands on wooden bench as a late boutique hotel buyer asks to add twelve stoneware bowls.",
                    "footage_query": "hands typing cell phone smartphone message chat",
                    "footage_tags": ["hands", "phone", "smartphone", "chat"],
                    "vo": ("", ""),
                    "title": "",
                    "chat": {
                        "device": "phone",
                        "header": "Straits Courtyard Kitchen",
                        "messages": [
                            {"sender": "them", "text": "5:40 PM: Can we add twelve stoneware bowls to Friday's kiln?"},
                            {"sender": "me", "text": "Added to Batch 14. Clay stock verified."},
                        ],
                    },
                    "sfx": ("phone_buzz", 0.18, 0.22),
                },
                {
                    "act": "layered_twist", "energy": 6, "speech_mode": "vo", "vo_group": "VG_TWIST", "lip_sync": False,
                    "template": "footage_shot", "character": "", "ss": 0.5,
                    "framing": "Macro Wooden Rib Trimming Clay (B-Roll Under VO)",
                    "camera_move": "Smooth tabletop push-in",
                    "action": "Hands shape the foot of a stoneware vase with a wooden rib tool while back-script VO begins.",
                    "footage_query": "clay stoneware trimming vase hands wheel pottery broll",
                    "footage_tags": ["clay", "trimming", "vase", "hands", "pottery"],
                    "vo": ("@Narrator", "Last year, forty-two hotel dockets and clay counts would keep both sisters at the desk past ten."),
                    "pause_after_kind": "sentence",
                    "title": "",
                    "sfx": ("room_tone", 0.0, 0.12),
                },
                {
                    "act": "layered_twist", "energy": 7, "speech_mode": "vo", "vo_group": "VG_TWIST", "lip_sync": False,
                    "template": "device_screen_insert", "character": "", "ss": 0.4,
                    "framing": "Planar-Tracked Workbench Laptop (New Angle + Live Netie UI)",
                    "camera_move": "Tracked over-the-shoulder dolly",
                    "action": "Sunlit wooden workbench laptop with live Netie queue corner-pinned onto the physical screen.",
                    "footage_query": "laptop screen device insert software dashboard netie dockets",
                    "footage_tags": ["laptop", "screen", "device", "insert"],
                    "vo": ("@Narrator", "Now Netie matches every invoice, flags low white clay, and queues Friday's kiln sheet before six."),
                    "pause_after_kind": "reveal_pause",
                    "title": "",
                    "brand_tag": "Netie",
                    "device_insert": {
                        "device": "laptop",
                        "mode": "tracked_screen",
                        "app_brand": "Netie",
                        "workspace": business,
                        "status": "Kiln ledger ready",
                        "rows": [
                            {"tag": "ORDERS", "title": "42 Stoneware Sets Matched", "detail": "Straits Courtyard +12 bowls added"},
                            {"tag": "CLAY STOCK", "title": "Ipoh White Clay Flagged", "detail": "Supplier restock draft ready"},
                            {"tag": "KILN #14", "title": "Friday Firing Sheet Queued", "detail": "Approved by Maya"},
                        ],
                    },
                    "sfx": ("ui_tap", 0.18, 0.20),
                },
                {
                    "act": "layered_twist", "energy": 8, "speech_mode": "dialogue", "lip_sync": True,
                    "template": "footage_shot", "character": "@Maya", "ss": 1.0,
                    "framing": "Sunlit Gallery Shelves Two-Shot (New Space, Lip-Sync)",
                    "camera_move": "Warm lateral glide behind drying racks",
                    "action": "In the sunlit front gallery, Maya and Rina inspect finished vases on wooden shelves and call it a day.",
                    "footage_query": "pottery shelves vases gallery sunlit dialogue maya wide",
                    "footage_tags": ["pottery", "shelves", "vases", "gallery", "sunlit"],
                    "vo": ("@Maya", "Kiln sheet is locked. Aprons off, dinner is on me tonight."),
                    "pause_after_kind": "reveal_pause",
                    "title": "6:00 PM. Kiln ledger closed.",
                    "sfx": ("door", 0.15, 0.18),
                },
                {
                    "act": "payoff", "energy": 9, "speech_mode": "vo", "lip_sync": False,
                    "ending_role": "calm_payoff", "slow_motion": 0.78,
                    "template": "footage_shot", "character": "", "ss": 0.5, "dur_floor": 5.2,
                    "framing": "Wide Golden-Hour Canopy Reveal (Slow Motion Payoff)",
                    "camera_move": "Slow floating upward drift",
                    "action": "Warm golden sunbeams stream through tropical leaves in slow motion as the evening belongs to them.",
                    "footage_query": "golden sunbeams sunlight trees canopy wide reveal payoff",
                    "footage_tags": ["golden", "sunbeams", "sunlight", "trees", "payoff"],
                    "vo": ("@Narrator", "So the hands that shape the work still have an evening left."),
                    "pause_after_kind": "payoff_pause",
                    "title": "",
                    "sfx": ("crowd", 0.0, 0.12),
                },
                {
                    "act": "payoff", "energy": 4, "speech_mode": "ambient", "lip_sync": False,
                    "ending_role": "clean_slogan",
                    "template": "footage_shot", "character": "", "ss": 2.0, "dur_floor": 3.0,
                    "framing": "Clean Warm Timber Frame (Slogan Alone)",
                    "camera_move": "Still calm hold",
                    "action": "Clean, calm warm-lit workshop table frame holding the solitary closing line.",
                    "footage_query": "wooden desk overhead clean frame slogan calm",
                    "footage_tags": ["wooden", "desk", "clean", "frame", "calm"],
                    "vo": ("", ""),
                    "title": SLOGAN,
                    "sfx": ("stinger", 0.08, 0.18),
                },
                {
                    "act": "payoff", "energy": 2, "speech_mode": "ambient", "lip_sync": False,
                    "ending_role": "label_frame",
                    "template": "footage_shot", "character": "", "ss": 5.0, "dur_floor": 2.2,
                    "framing": "Quiet Closing Label Frame",
                    "camera_move": "Dead-still settle",
                    "action": "Quiet closing frame displaying the dramatised and concept film notice alone after the slogan.",
                    "footage_query": "wooden desk overhead clean frame label calm",
                    "footage_tags": ["wooden", "desk", "clean", "label", "calm"],
                    "vo": ("", ""),
                    "title": "",
                    "sfx": ("room_tone", 0.0, 0.08),
                },
            ],
        }

    # DEFAULT NON-COFFEE WORLD: `tuition_workshop` (*Pelita Maths Studio* -- Cikgu Harun & Danish)
    chars = [
        {
            "id": "@Harun",
            "name": "Cikgu Harun",
            "gender": "male",
            "preferred_actor_id": "mentor_harun_501",
            "role": f"{business} founder and senior maths tutor",
            "age_build": "Late 40s mentor with wireframe glasses",
            "face_lock": "Short silver-flecked hair, beard, warm attentive eyes behind glasses",
            "wardrobe": "Blue-and-white plaid button-down shirt, wireframe glasses",
            "lighting_lock": "Warm swing-arm desk lamp against dark timber bookshelves",
            "voice": "bm_george",
            "pace": 0.95,
            "visual_anchors": ["teacher", "mentor", "harun", "glasses"],
        },
        {
            "id": "@Danish",
            "name": "Danish",
            "gender": "male",
            "preferred_actor_id": "student_danish_501",
            "role": f"{business} junior tutor and nephew",
            "age_build": "Early 20s engineering undergrad and assistant tutor",
            "face_lock": "Curly brown hair, earnest expressive face",
            "wardrobe": "Warm cream cotton hoodie",
            "lighting_lock": "Warm swing-arm desk lamp against dark timber bookshelves",
            "voice": "am_adam",
            "pace": 0.97,
            "visual_anchors": ["student", "danish", "hoodie", "reverse"],
        },
    ]
    return {
        "characters": chars,
        "narrator_voice": "warm_narrator",
        "logline": (
            f"At {business}, Cikgu Harun and his nephew Danish finish reviewing the last graph at 8:00 PM; "
            "instead of losing two more hours to thirty-eight parent fee receipts and Saturday make-up bookings, "
            "Netie reconciled the ledger on their workbench laptop so they walk out while the supper stall is still open."
        ),
        "twist_clue": "In Shot 1, thirty-eight graded squared notebooks sit stacked neatly beside an unhurried one-on-one conversation at 7:50 PM.",
        "shots": [
            # SH01: Act I Setup -- Dialogue Shot (OTS on @Harun speaking with lip-sync, quick turn gap 0.22s!)
            {
                "act": "hook", "energy": 2, "speech_mode": "dialogue", "lip_sync": True,
                "template": "footage_shot", "character": "@Harun", "ss": 1.0,
                "framing": "OTS Medium Close-Up (@Harun Speaks, Lip-Sync)",
                "camera_move": "Still locked tripod",
                "action": "Over Danish's shoulder under the warm desk lamp, Cikgu Harun points to line four on the graph and asks why the curve flattened.",
                "footage_query": "teacher tutor mentor harun talking speaking dialogue ots glasses",
                "footage_tags": ["teacher", "harun", "talking", "dialogue", "ots", "glasses"],
                "vo": ("@Harun", "Wait, read line four again. Why did the curve flatten there?"),
                "pause_after_kind": "quick_turn",
                "title": "",
                "sfx": ("room_tone", 0.0, 0.13),
            },
            # SH02: Act I Setup -- Dialogue Reverse-Shot (OTS on @Danish replying with lip-sync, reflective gap 0.72s!)
            {
                "act": "setup", "energy": 3, "speech_mode": "dialogue", "lip_sync": True,
                "template": "footage_shot", "character": "@Danish", "ss": 0.8,
                "framing": "Reverse Medium Shot (@Danish Replies, Lip-Sync)",
                "camera_move": "Gentle observational hold",
                "action": "Reverse angle across the study desk as Danish looks up at Harun and admits carrying Friday's column over.",
                "footage_query": "student danish explains talking speaking dialogue reverse hoodie",
                "footage_tags": ["student", "danish", "talking", "dialogue", "reverse", "hoodie"],
                "vo": ("@Danish", "Because I carried Friday's column over by mistake."),
                "pause_after_kind": "reflective_turn",
                "title": "",
                "sfx": ("room_tone", 0.0, 0.12),
            },
            # SH03: Act I Breathing Beat -- Natural Sound Only (`ambient`, ZERO speech, crisp page turn + lamp glow!)
            {
                "act": "setup", "energy": 2, "speech_mode": "ambient", "lip_sync": False,
                "template": "footage_shot", "character": "", "ss": 0.6, "dur_floor": 2.4,
                "framing": "Close-Up Textbook Page Turn (Ambient Breath, No Speech)",
                "camera_move": "Still breathing frame",
                "action": "Speech-free natural sound beat: turning a heavy textbook page under the warm swing-arm lamp so the scene breathes.",
                "footage_query": "ambient page book turns quiet breath lamp study",
                "footage_tags": ["ambient", "page", "book", "turns", "lamp"],
                "vo": ("", ""),
                "title": "",
                "sfx": ("page_turn", 0.18, 0.22),
            },
            # SH04: Act II Friction -- Silent Chat Beat (`3.5 wps + 0.85s` beat, zero VO!)
            {
                "act": "setup", "energy": 5, "speech_mode": "chat", "lip_sync": False,
                "template": "chat_conversation", "character": "", "ss": 0.4,
                "framing": "Tabletop Smartphone Insert (Silent Reading Beat)",
                "camera_move": "Locked tabletop",
                "action": "Smartphone on the wooden desk buzzes as a parent requests a Saturday make-up seat.",
                "footage_query": "hands typing cell phone smartphone message chat",
                "footage_tags": ["hands", "phone", "smartphone", "chat"],
                "vo": ("", ""),
                "title": "",
                "chat": {
                    "device": "phone",
                    "header": "Puan Nadia (Form 5 Parent)",
                    "messages": [
                        {"sender": "them", "text": "7:54 PM: Can Aiman join Saturday's make-up class?"},
                        {"sender": "me", "text": "Seat confirmed. Worksheet ready."},
                    ],
                },
                "sfx": ("phone_buzz", 0.18, 0.22),
            },
            # SH05 + SH06: Act II Twist -- ONE Multi-Sentence VO Paragraph Spanning Two Shots (`vo_group: VG_TWIST`)!
            {
                "act": "layered_twist", "energy": 6, "speech_mode": "vo", "vo_group": "VG_TWIST", "lip_sync": False,
                "template": "footage_shot", "character": "", "ss": 0.5,
                "framing": "Macro Hands Drawing Graph on Squared Paper (B-Roll Under VO)",
                "camera_move": "Smooth tabletop push-in",
                "action": "Extreme close-up of hands plotting a clean curve with ruler and black pen on squared paper while back-script VO begins.",
                "footage_query": "hands drawing mathematical chart squared notebook worksheet broll pen",
                "footage_tags": ["hands", "drawing", "mathematical", "chart", "squared", "notebook"],
                "vo": ("@Narrator", "Most nights, thirty-eight parent messages and fee receipts would steal the rest of their evening."),
                "pause_after_kind": "sentence",
                "title": "",
                "sfx": ("room_tone", 0.0, 0.11),
            },
            {
                "act": "layered_twist", "energy": 7, "speech_mode": "vo", "vo_group": "VG_TWIST", "lip_sync": False,
                "template": "device_screen_insert", "character": "", "ss": 0.4,
                "framing": "Planar-Tracked Workbench Laptop (New Angle + Live Netie UI)",
                "camera_move": "Tracked over-the-shoulder dolly",
                "action": "Second desk angle: sunlit wooden bench laptop with live Netie ledger corner-pinned onto the physical screen.",
                "footage_query": "laptop screen device insert software dashboard netie worksheets",
                "footage_tags": ["laptop", "screen", "device", "insert"],
                "vo": ("@Narrator", "Instead, Netie matched every receipt, booked Saturday's seat, and queued tomorrow's worksheets before eight."),
                "pause_after_kind": "reveal_pause",
                "title": "",
                "brand_tag": "Netie",
                "device_insert": {
                    "device": "laptop",
                    "mode": "tracked_screen",
                    "app_brand": "Netie",
                    "workspace": business,
                    "status": "8:00 PM ledger clear",
                    "rows": [
                        {"tag": "FEES", "title": "38 Parent Receipts Matched", "detail": "October tuition ledger reconciled"},
                        {"tag": "MAKE-UP", "title": "Saturday 10 AM Seat Booked", "detail": "Aiman added, parent notified"},
                        {"tag": "CLASSES", "title": "Form 5 Worksheets Queued", "detail": "Approved by Cikgu Harun"},
                    ],
                },
                "sfx": ("ui_tap", 0.18, 0.20),
            },
            # SH07: Act II->III Turn -- Wide Two-Shot Dialogue in Sunlit Study (`50130`, lip-sync + pre-payoff pause!)
            {
                "act": "layered_twist", "energy": 8, "speech_mode": "dialogue", "lip_sync": True,
                "template": "footage_shot", "character": "@Harun", "ss": 1.2,
                "framing": "Wide Study Room Two-Shot (Expanded Space, Lip-Sync)",
                "camera_move": "Warm wider reveal",
                "action": "Wider room angle revealing the sunlit window and full bookshelf wall as Harun taps the closed notebook and invites Danish to supper.",
                "footage_query": "teacher harun two-shot wide dialogue closing notebook study solved",
                "footage_tags": ["teacher", "harun", "two-shot", "wide", "dialogue", "study"],
                "vo": ("@Harun", "That is the last sheet. Close the book, let's get supper while the stall is open."),
                "pause_after_kind": "reveal_pause",
                "title": "8:00 PM. Ledger closed.",
                "sfx": ("door", 0.16, 0.18),
            },
            # SH08: Act III Payoff Beat 1 -- Special Slow-Motion Golden Canopy Wide Reveal (`calm_payoff`)
            {
                "act": "payoff", "energy": 9, "speech_mode": "vo", "lip_sync": False,
                "ending_role": "calm_payoff", "slow_motion": 0.78,
                "template": "footage_shot", "character": "", "ss": 0.5, "dur_floor": 5.2,
                "framing": "Wide Golden-Hour Canopy Reveal (Slow Motion Payoff)",
                "camera_move": "Slow floating upward drift",
                "action": "Special best-light shot: golden sunbeams stream through warm tropical leaves in 0.78x slow motion, held on the musical swell.",
                "footage_query": "golden sunbeams sunlight trees canopy wide reveal payoff special",
                "footage_tags": ["golden", "sunbeams", "sunlight", "trees", "payoff"],
                "vo": ("@Narrator", "More hours for the teaching, and the evening after."),
                "pause_after_kind": "payoff_pause",
                "title": "",
                "sfx": ("crowd", 0.0, 0.12),
            },
            # SH09: Act III Payoff Beat 2 -- Slogan Alone on a Clean Frame (`clean_slogan`, ZERO overlap!)
            {
                "act": "payoff", "energy": 4, "speech_mode": "ambient", "lip_sync": False,
                "ending_role": "clean_slogan",
                "template": "footage_shot", "character": "", "ss": 2.0, "dur_floor": 3.0,
                "framing": "Clean Warm Timber Frame (Slogan Alone)",
                "camera_move": "Still calm hold",
                "action": "Clean darkened warm timber desk plate carrying 'Do more. Hire less.' completely alone.",
                "footage_query": "wooden desk overhead clean frame slogan calm",
                "footage_tags": ["wooden", "desk", "clean", "frame", "slogan"],
                "vo": ("", ""),
                "title": SLOGAN,
                "sfx": ("stinger", 0.06, 0.18),
            },
            # SH10: Act III Payoff Beat 3 -- Label Line Alone on Clean Closing Frame (`label_frame`, ZERO overlap!)
            {
                "act": "payoff", "energy": 2, "speech_mode": "ambient", "lip_sync": False,
                "ending_role": "label_frame",
                "template": "footage_shot", "character": "", "ss": 5.0, "dur_floor": 2.2,
                "framing": "Quiet Closing Label Frame",
                "camera_move": "Dead-still settle",
                "action": "Quiet closing frame displaying the dramatised and concept film notice alone after the slogan fades out.",
                "footage_query": "wooden desk overhead clean frame label calm",
                "footage_tags": ["wooden", "desk", "clean", "label", "calm"],
                "vo": ("", ""),
                "title": "",
                "sfx": ("room_tone", 0.0, 0.08),
            },
        ],
    }


def _estimate_shot_voice_dur(rs: dict) -> float:
    mode = rs["speech_mode"]
    vo_line = clean_line(rs["vo"][1])
    if mode == "chat":
        return pacing.chat_reading_duration_s((rs.get("chat") or {}).get("messages") or [])
    if mode == "ambient" or not vo_line:
        return float(rs.get("dur_floor") or pacing.AMBIENT_BREATH_TARGET_S)
    words = len(vo_line.split())
    speak_s = words / pacing.VO_WPS_TARGET
    gap = pacing.pause_for_transition(str(rs.get("pause_after_kind") or "sentence"), 0)
    return round(max(float(rs.get("dur_floor") or 2.8), 0.24 + speak_s + gap), 2)


def plan_film(intake_or_brief: dict | str, url: str | None = None,
              history_path: Path | None = None, allow_fetch: bool = False) -> dict:
    """Run Voice-First Director Planning: Research -> Tone -> Spoken Script & Multi-Mode Shots -> Escalation Curve."""
    inp = {"brief": intake_or_brief} if isinstance(intake_or_brief, str) else dict(intake_or_brief or {})
    brief = clean_line(
        inp.get("brief")
        or "A warm 48s Southeast Asian dialogue-led story about Pelita Maths Studio, a neighbourhood tuition workshop."
    )
    requested_s = float(inp.get("target_s") or 48.0)
    if isinstance(inp.get("length"), str):
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", inp["length"])]
        if nums and 12.0 <= nums[0] <= 90.0:
            requested_s = nums[0]
    max_budget_s = max(24.0, min(65.0, requested_s + 7.0))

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
    cast_chars = [dict(c) for c in wp["characters"]]
    char_by_id = {c["id"]: c for c in cast_chars}
    narrator = {
        "id": "@Narrator",
        "name": "Narrator",
        "gender": "female",
        "role": "Warm documentary back-script storyteller",
        "age_build": "Off-camera voiceover",
        "face_lock": "Off-camera (never shown with unsynced lips)",
        "wardrobe": "Off-camera",
        "lighting_lock": cast_chars[0]["lighting_lock"],
        "voice": str(inp.get("vo_voice") or wp["narrator_voice"]),
        "pace": 0.96,
        "visual_anchors": [],
    }

    raw_shots = [dict(s) for s in wp["shots"]]

    # VOICE-FIRST BUDGET LAW: if target duration is shorter than full 10-shot script, cut optional lines/shots
    # in the PLANNER rather than ever speeding up or truncating words in the edit!
    est_total = sum(_estimate_shot_voice_dur(s) for s in raw_shots)
    if est_total > max_budget_s and len(raw_shots) > 7:
        for s in raw_shots:
            if s.get("ending_role") == "calm_payoff":
                s["vo"] = ("", "")
                s["speech_mode"] = "ambient"
                s["dur_floor"] = 4.2
        est_total = sum(_estimate_shot_voice_dur(s) for s in raw_shots)

    if requested_s <= 28.0 and len(raw_shots) >= 8:
        # Short social cut (e.g. 16-24s): keep essential 5-shot multi-mode arc (lip-sync dialogue + ambient +
        # tracked Netie device_screen_insert + clean_slogan + label_frame) with complete unhurried sentences!
        short_keep = [
            raw_shots[0],  # on-camera lip-sync dialogue hook
            raw_shots[2],  # speech-free ambient breathing beat
            {**raw_shots[5], "vo_group": ""},  # planar-tracked Netie device_screen_insert + complete VO line
            raw_shots[8],  # clean_slogan ('Do more. Hire less.')
            raw_shots[9],  # label_frame (disclaimers)
        ]
        raw_shots = short_keep

    shots: list[dict] = []
    cur_t = 0.0
    shots_per_char: dict[str, list[str]] = {c["id"]: [] for c in cast_chars}
    twist_idx = next((i for i, s in enumerate(raw_shots) if s["act"] == "layered_twist"), len(raw_shots) // 2)

    for idx, rs in enumerate(raw_shots, 1):
        sid = f"SH{idx:02d}"
        act = rs["act"]
        pace_info = ACT_PACE[act]
        dur = _estimate_shot_voice_dur(rs)
        speaker, vo_line = rs["vo"]
        vo_line = clean_line(vo_line)
        s_mode = rs["speech_mode"]
        is_chat = rs.get("template") == "chat_conversation"
        char_id = rs.get("character") or ""
        if char_id in shots_per_char:
            shots_per_char[char_id].append(sid)

        cue_num = 1 if (idx - 1) < twist_idx else 2
        cue_track = t_meta["setup_music"] if cue_num == 1 else t_meta["payoff_music"]
        cue_trn = "start" if idx == 1 else (t_meta["music_transition"] if (idx - 1) == twist_idx else "hold")

        sfx_type, sfx_off, sfx_vol = rs["sfx"]
        voice_id = char_by_id[speaker]["voice"] if speaker in char_by_id else narrator["voice"]
        caption_txt = clean_line(rs["chat"]["messages"][1]["text"]) if is_chat else vo_line
        pause_kind = str(rs.get("pause_after_kind") or "sentence")
        pause_after_s = pacing.pause_for_transition(pause_kind, idx) if vo_line else 0.0

        shots.append({
            "id": sid,
            "index": idx,
            "act": act,
            "energy": int(rs.get("energy", 5)),
            "pace": pace_info["pace"],
            "speech_mode": s_mode,
            "vo_group": rs.get("vo_group") or "",
            "lip_sync": bool(rs.get("lip_sync", False)),
            "ending_role": rs.get("ending_role") or "",
            "slow_motion": float(rs.get("slow_motion") or 1.0),
            "template": rs.get("template", "footage_shot"),
            "start_s": round(cur_t, 2),
            "dur_s": dur,
            "ss": float(rs.get("ss", 0.4)),
            "framing": rs["framing"],
            "camera_move": rs["camera_move"],
            "character": char_id,
            "wardrobe": char_by_id[char_id]["wardrobe"] if char_id in char_by_id else "Hands/B-roll/plate (zero mouth conflict)",
            "lighting": cast_chars[0]["lighting_lock"],
            "action": rs["action"],
            "footage_query": rs["footage_query"],
            "footage_tags": list(rs["footage_tags"]),
            "captions_only": is_chat,
            "pause_after_kind": pause_kind,
            "vo": {
                "speaker": speaker or "",
                "voice": voice_id if vo_line else "none",
                "line": vo_line,
                "mode": s_mode,
                "speed": pace_info["vo_speed"],
                "pause_before_s": 0.26 if idx == 1 else (0.30 if act == "payoff" else 0.20),
                "pause_after_s": round(pause_after_s, 2),
                "breath": s_mode in ("vo", "dialogue") and pause_kind in ("reflective_turn", "reveal_pause", "sentence") and bool(vo_line),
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
                "mood": "intimate setup" if cue_num == 1 else "warm escalating payoff",
            },
        })
        cur_t = round(cur_t + dur, 2)

    for c in cast_chars:
        c["shots_used"] = shots_per_char.get(c["id"], [])

    # Build spoken paragraphs summary (`script_paragraphs`) showing complete sentences & varied pauses
    script_paragraphs = []
    for s in shots:
        if s["speech_mode"] == "ambient" and not s.get("ending_role"):
            script_paragraphs.append(f"[Ambient breath {s['dur_s']:.1f}s -- {s['sfx']['cue']}, no speech]")
        elif s["speech_mode"] == "chat":
            msgs_txt = " / ".join(f"{m['sender']}: '{m['text']}'" for m in s["chat"]["messages"])
            script_paragraphs.append(f"[Silent UI chat {s['dur_s']:.1f}s -- {msgs_txt}]")
        elif s["vo"]["line"]:
            mode_lbl = "ON-CAM LIP-SYNC" if s["lip_sync"] else f"BACK-SCRIPT VO{(' (' + s['vo_group'] + ')') if s['vo_group'] else ''}"
            script_paragraphs.append(
                f"{s['vo']['speaker']} [{mode_lbl}]: \"{s['vo']['line']}\"  (pause after: {s['vo']['pause_after_s']:.2f}s {s['pause_after_kind']})"
            )

    beat_sheet: list[dict] = []
    act_causes = {
        "hook": "Intimate OTS question opens mid-conversation at 7:50 PM, establishing the mentor-apprentice bond.",
        "setup": "Reverse-shot reply + quiet textbook page-turn breath + late parent chat establish evening admin pressure.",
        "layered_twist": "Two-shot VO paragraph bridges hands B-roll to planar-tracked Netie laptop UI, then widens to full sunlit room as ledger closes at 8 PM.",
        "payoff": f"Slow-motion golden canopy reveal holds calmly, followed by '{SLOGAN}' alone on a clean frame, then the quiet closing label.",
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
            "energy_range": f"{min(x['energy'] for x in act_shots)} -> {max(x['energy'] for x in act_shots)}/10",
            "start_s": b_start,
            "end_s": b_end,
            "dur_s": round(b_end - b_start, 2),
            "shots": [s["id"] for s in act_shots],
            "music_cue": act_shots[0]["music_cue"]["track"],
            "cause": act_causes[act_name],
        })

    twist_start = next((b["start_s"] for b in beat_sheet if b["act"] == "layered_twist"), round(cur_t * 0.42, 2))
    music_cues = [
        {
            "id": "cue_1",
            "track": t_meta["setup_music"],
            "start_s": 0.0,
            "end_s": twist_start,
            "transition_in": "fade_in",
            "mood": "Intimate chamber piano (-9 dB under dialogue, blooms on page-turn breath)",
            "licence": "mixkit",
        },
        {
            "id": "cue_2",
            "track": t_meta["payoff_music"],
            "start_s": twist_start,
            "end_s": cur_t,
            "transition_in": t_meta["music_transition"],
            "mood": "Warm escalating piano & strings swelling into golden payoff",
            "licence": "mixkit",
        },
    ]

    energy_curve = [
        {"shot": s["id"], "act": s["act"], "mode": s["speech_mode"], "energy": s["energy"], "scale": s["framing"].split("(")[0].strip()}
        for s in shots
    ]

    return {
        "kind": "director_plan",
        "version": 5,
        "voice_first": True,
        "title": f"{research['business']} - Eight PM Ledger",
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
        "script_paragraphs": script_paragraphs,
        "energy_curve": energy_curve,
        "structure": {
            "id": struct_def["id"],
            "arc": struct_def["arc"],
            "name_en": struct_def["name"]["en"],
            "name_zh": struct_def["name"]["zh"],
            "twist_clue": wp["twist_clue"],
            "twist_test": struct_def["twist_test"],
            "cause_chain": " -> ".join(b["cause"] for b in beat_sheet),
        },
        "character_bible": [*cast_chars, narrator],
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
        f"# Director Plan (Voice-First): {plan['title']}",
        "",
        f"- Timing engine: `voice-first` (synthesizes full dialogue & VO first, aligns words, stretches shots to speech)",
        f"- Estimated duration: `{plan['target_s']:.1f}s` | Corpus target speech rate: `{pacing.VO_WPM_TARGET:.0f} WPM`",
        f"- Tone pick: `{t['picked']}` ({t['label']}, pack `{t['pack']}`"
        + (f", rotated from `{t['previous_tone']}`)" if t.get("rotated_from_last") else ")"),
        f"- Story structure: `{st['id']}` {st['name_en']} ({st['arc']})",
        f"- Slogan: `{plan['slogan']}` (held alone on clean frame before label line)",
        f"- Labels: `{disc['dramatised_label'] or 'none'}` | `{disc['concept_label'] or 'none'}`",
        "",
        "## 1. Research Notes & Human Stake",
        "",
        f"- Business (fictional/dramatised): {r['business']} (`{r['domain_world']}`)",
        f"- Setting: {r['setting']}",
        f"- Human moment: {r['human_moment']}",
        f"- Human stake: {r.get('human_stake', '')}",
        "",
        "## 2. Logline & Voice-First Script (Dialogue + Back-Script VO + Ambient Breath)",
        "",
        f"{plan['logline']}",
        "",
        f"- Planted visual clue in Shot 1: {st['twist_clue']}",
        "",
    ]
    for p_line in plan.get("script_paragraphs") or []:
        lines.append(f"- {p_line}")

    lines += [
        "",
        "## 3. Character Bible & Lip-Sync / Casting Lock",
        "",
        "| ID | Name | Role | Cast Actor Series | Wardrobe Lock | Voice | On-Camera Shots |",
        "|---|---|---|---|---|---|---|",
    ]
    for ch in plan["character_bible"]:
        shots_str = ", ".join(ch.get("shots_used") or ["Off-camera VO only"])
        cast_id = ch.get("cast_actor_id") or ch.get("preferred_actor_id") or ("off-camera" if ch["id"] == "@Narrator" else "locked-series")
        lines.append(
            f"| `{ch['id']}` | {ch['name']} | {ch['role']} | `{cast_id}` | {ch['wardrobe']} | "
            f"`{ch['voice']}` | {shots_str} |"
        )

    lines += [
        "",
        "## 4. Beat Sheet & Visual Escalation Energy Curve",
        "",
        "| Beat | Act | Window | Energy | Pace | Music Cue | Cause -> Effect |",
        "|---|---|---|---|---|---|---|",
    ]
    for b in plan["beat_sheet"]:
        lines.append(
            f"| `{b['beat_id']}` | `{b['act']}` | `{b['start_s']:.1f}s - {b['end_s']:.1f}s` ({b['dur_s']:.1f}s) | "
            f"`{b.get('energy_range', '-')}` | `{b['pace']}` | `{b['music_cue']}` | {b['cause']} |"
        )

    lines += [
        "",
        "### Storyboard Energy & Visual Scale Curve",
        "",
        "```text",
    ]
    for pt in plan.get("energy_curve") or []:
        bar = "#" * int(pt["energy"]) + "." * (10 - int(pt["energy"]))
        lines.append(f"{pt['shot']} [{bar}] {pt['energy']:2d}/10 | {pt['mode']:8s} | {pt['scale']}")
    lines += [
        "```",
        "",
        "## 5. Shot List",
        "",
        "| Shot | Time | Mode & Template | Framing & Move | Action | Spoken Line / UI / Sound | SFX & Music |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in plan["shots"]:
        t0, t1 = s["start_s"], round(s["start_s"] + s["dur_s"], 2)
        if s["vo"]["line"]:
            sync_tag = "lip-sync" if s.get("lip_sync") else "VO"
            vo_txt = f"{s['vo']['speaker']} ({sync_tag}): {s['vo']['line']}"
        elif s["speech_mode"] == "chat":
            vo_txt = f"[Silent chat @ 3.5 wps] {s['caption']}"
        elif s.get("ending_role") == "clean_slogan":
            vo_txt = f"[Clean slogan frame] {s['title_overlay']}"
        elif s.get("ending_role") == "label_frame":
            vo_txt = "[Clean closing label frame]"
        else:
            vo_txt = "[Ambient natural sound -- no speech]"
        cast_tag = s["character"] or "B-roll"
        sfx_txt = f"SFX `{s['sfx']['cue']}` + Music `{s['music_cue']['track']}`"
        lines.append(
            f"| `{s['id']}` | `{t0:.1f}-{t1:.1f}s` | `{s['speech_mode']}` / `{s['template']}` ({cast_tag}) | "
            f"{s['framing']}, {s['camera_move']} | {s['action']} | {vo_txt} | {sfx_txt} |"
        )
    lines.append("")
    return "\n".join(lines)


def plan_to_film_spec(plan: dict, aspect: str = "16:9", footage_map: dict[str, dict] | None = None) -> dict:
    """Convert a Voice-First director `plan` + resolved `footage_map` into `film.json`."""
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

    for idx, sh in enumerate(plan["shots"]):
        sid = sh["id"]
        dur = float(sh["dur_s"])
        start_s = float(sh["start_s"])
        ft = footage_map.get(sid) or {}
        end_role = sh.get("ending_role") or ""

        asset_id = ""
        if ft.get("rel_path"):
            asset_id = f"clip_{sid.lower()}"
            assets.append({
                "id": asset_id,
                "kind": "video",
                "src": ft["rel_path"],
                "actor_id": ft.get("actor_id") or "",
                "framing_mode": ft.get("framing_mode") or "object_device",
                "mouth_visible": bool(ft.get("mouth_visible", False)),
                "licence": ft.get("licence") or "mixkit",
                "provider": ft.get("provider") or "mixkit-video",
                "credit": ft.get("credit") or "",
                "source_url": ft.get("source_url") or "",
                "query": sh["footage_query"],
                "score": ft.get("score", 0),
                "thumb": ft.get("thumb_rel") or "",
            })

        tpl = sh.get("template") or ("chat_conversation" if sh.get("captions_only") else "footage_shot")
        # Keep transitions gentle & natural (no jarring logo_swipe or mid-sentence hard flash!)
        trn = "cut"

        sc: dict = {
            "id": sid,
            "beat": sh["act"],
            "pace": sh["pace"],
            "energy": int(sh.get("energy", 5)),
            "speech_mode": sh["speech_mode"],
            "lip_sync": bool(sh.get("lip_sync", False)),
            "template": tpl,
            "dur": dur,
            "ss": float(ft.get("ss", sh.get("ss", 0.4))),
            "asset": asset_id,
            "motion": "ken_burns" if sh["pace"] in ("slow", "held") else "blur_reveal",
            "transition": trn,
            "framing": sh["framing"],
            "action": sh["action"],
            "character": sh.get("character") or "",
            "footage_query": sh["footage_query"],
            "captions_only": bool(sh.get("captions_only")),
            "pause_after_kind": sh.get("pause_after_kind") or "sentence",
        }
        if sh.get("vo_group"):
            sc["vo_group"] = sh["vo_group"]
        if end_role:
            sc["ending_role"] = end_role
        if float(sh.get("slow_motion") or 1.0) != 1.0:
            sc["slow_motion"] = float(sh["slow_motion"])
        if sh.get("brand_tag"):
            sc["brand_tag"] = approve(sh["brand_tag"])

        vo_info = sh.get("vo") or {}
        if vo_info.get("line") and not sc["captions_only"] and sh["speech_mode"] not in ("ambient", "chat"):
            sc["vo_line"] = approve(vo_info["line"])
            sc["vo_speaker"] = vo_info.get("speaker") or "@Narrator"
            sc["vo_voice"] = vo_info.get("voice") or "warm_narrator"
            sc["vo_speed"] = float(vo_info.get("speed") or 0.96)
            sc["vo_pause_before"] = float(vo_info.get("pause_before_s") or 0.22)
            sc["vo_pause_after"] = float(vo_info.get("pause_after_s") or 0.55)
            sc["vo_breath"] = bool(vo_info.get("breath", False))

        if tpl == "chat_conversation" and sh.get("chat"):
            chat = sh["chat"]
            hdr = approve(chat.get("header") or plan["research"]["business"])
            msgs = [{"sender": m["sender"], "text": approve(m["text"])} for m in chat["messages"]]
            sc["caption"] = approve(sh.get("caption") or msgs[-1]["text"])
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
            is_slogan = end_role == "clean_slogan"
            t_at = round(start_s + 0.24, 2)
            t_dur = round(max(pacing.TITLE_MIN_HOLD_S, dur - 0.48), 2)
            titles.append({
                "id": f"title_{sid.lower()}",
                "scene_id": sid,
                "text": approved_t,
                "at": t_at,
                "dur": t_dur,
                # Slogan stands completely alone at center on `clean_slogan`; mid-film titles stay in upper safe zone!
                "place": "center" if is_slogan else "top-center",
                "motion": "blur_reveal",
                "size_pct": 0.064 if is_slogan else 0.046,
            })

        # Label line sits ALONE on `label_frame` (after `clean_slogan` has completely faded out!)
        if end_role == "label_frame":
            closing_notes = []
            if disc.get("dramatised") and disc.get("dramatised_label"):
                closing_notes.append(approve(disc["dramatised_label"]))
            if disc.get("concept_film") and disc.get("concept_label"):
                closing_notes.append(approve(disc["concept_label"]))
            if closing_notes:
                sc["subline"] = " | ".join(closing_notes)
        elif idx == 0 and disc.get("concept_film") and disc.get("concept_label"):
            sc["badge"] = approve(disc["concept_label"])

        sfx_info = sh.get("sfx") or {}
        if sfx_info.get("cue"):
            sfx_at = round(start_s + float(sfx_info.get("offset_s") or 0.0), 2)
            sfx_dur = round(min(dur - 0.1, 4.0 if sfx_info["cue"] in ("room_tone", "crowd") else 1.4), 2)
            sfx_events.append({
                "id": f"sfx_{sid.lower()}",
                "shot": sid,
                "scene_id": sid,
                "cue": sfx_info["cue"],
                "at": sfx_at,
                "dur": max(0.25, sfx_dur),
                "volume": float(sfx_info.get("volume") or 0.18),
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
            "audience": "Small-business owners, tutors, and independent workshops on mobile and web",
            "lang": "en",
            "aspect": aspect,
            "fps": presets.export_preset(aspect)["fps"],
            "target_s": plan["target_s"],
            "voice_first": True,
            "domain_world": plan["research"]["domain_world"],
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
            "voice_first": True,
            "logline": plan["logline"],
            "script_paragraphs": plan["script_paragraphs"],
            "energy_curve": plan["energy_curve"],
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
            "claims": list(approved[:12]),
            "beats": [
                {
                    "index": s["index"],
                    "id": s["id"],
                    "role": s["act"],
                    "energy": s["energy"],
                    "speech_mode": s["speech_mode"],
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
            "speed": 0.96,
            "delay": 0.22,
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
            "volume": 0.26,
            "duck": True,
            "duck_db": pacing.MUSIC_DUCK_TARGET_DB,
            "cues": plan["music_cues"],
        },
        "onscreen_copy": approved,
    }
    return spec_mod.normalise(raw_spec)
