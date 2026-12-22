"""Footage search, documentary mouth-free dialogue staging, pre-synced clip hook, and `edit.md` ledger.

Enforces two core visual-storytelling invariants:
1. Mouth-visibility law: unless a shot uses a pre-synced dialogue clip (`sync_mode == "native-synced"`, e.g.
   Google Veo / Flow native dialogue generation) or a configured GPU lip-sync model (`latentsync` / `musetalk`),
   dialogue and VO shots MUST select clips where mouths are not readable (`mouth_visible == False`: OTS from
   behind, expressive hands on work, wide/back-view paths, or silhouettes). `viseme-articulator` is never used.
2. Story-state continuity (`activity_state`): once a story enters `"off_duty"` (after `"close the book"`,
   `"ledger closed"`, `"off the clock"`, `"aprons off"`), `score_candidate` rejects clips showing someone
   still working, writing, studying, or typing at a desk (`activity_state == "working_desk"`).
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

from . import lipsync
from . import tools

PEXELS_VIDEOS_URL = "https://api.pexels.com/videos/search"
ALLOWED_VIDEO_HOSTS = {
    "videos.pexels.com",
    "player.vimeo.com",
    "assets.mixkit.co",
    "upload.wikimedia.org",
}
BANNED_SUBJECTS = re.compile(
    r"\b(?:hunyuan|hunyuan3d|cosmic|galaxy|nebula|cyborg|robot|sci-fi|abstract\s+orb|matrix)\b",
    re.I,
)
UA = "Mozilla/5.0 (X11; Linux x86_64) VidEngine/0.6"

# Curated Mixkit Stock Video Free License index (every clip verified `copyrightNotice == "Free"`).
CURATED_FREE_STOCK: list[dict] = [
    # =========================================================================
    # WORLD 1: Tuition & Maths Mentorship Studio (Mouth-Free Documentary Coverage)
    # =========================================================================
    {
        "id": "mk-50114",
        "mixkit_id": 50114,
        "title": "OTS from behind student as mentor's hand points to geometry diagram on open page",
        "tags": ["teacher", "mentor", "harun", "ots", "behind", "pointing", "diagram", "curve", "dialogue", "hook"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "neutral",
        "framing_mode": "ots_behind",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50114/50114-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/teacher-points-with-his-finger-to-a-mathematical-chart-over-50114/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50114 'Teacher points to mathematical chart over shoulder' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-50113",
        "mixkit_id": 50113,
        "title": "Close-up of student's cream-hoodie hands writing column calculation in notebook",
        "tags": ["student", "danish", "hoodie", "hands", "notebook", "column", "writing", "reverse", "dialogue"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50113/50113-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/a-young-student-with-a-black-pen-draws-a-mathematical-50113/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50113 'Hands in cream hoodie writing mathematical note' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-50112",
        "mixkit_id": 50112,
        "title": "Quiet close-up of wooden desk folder and highlighters in warm lamp light",
        "tags": ["ambient", "folder", "desk", "quiet", "breath", "lamp", "note", "study"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50112/50112-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/student-hand-takes-a-stiky-note-to-paste-it-on-50112/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50112 'Desk folder and note under warm lamp' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-50110",
        "mixkit_id": 50110,
        "title": "Close-up hands drawing mathematical graph on squared paper with ruler and pen",
        "tags": ["hands", "drawing", "mathematical", "chart", "squared", "worksheet", "broll", "pen"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50110/50110-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/student-draws-a-mathematical-chart-over-a-squared-notebook-with-50110/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50110 'Drawing mathematical chart on squared notebook' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    # =========================================================================
    # Off-Duty Evening Escalation, Sunset Silhouette & Calm Golden Canopy Plates
    # (Zero desk writing, zero readable mouths -- never contradicts "close the book"!)
    # =========================================================================
    {
        "id": "mk-1709",
        "mixkit_id": 1709,
        "title": "Warm late-day sunlight filtering through green tropical tree canopy",
        "tags": ["sunlight", "leaves", "trees", "evening", "eight", "closed", "calm", "title_beat"],
        "actor_id": "",
        "series_id": "golden-trees",
        "setting": "outdoor_golden",
        "activity_state": "nature_calm",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/1709/1709-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/sunlight-crossing-the-branches-of-trees-1709/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #1709 'Sunlight crossing the branches of trees' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 13.0,
    },
    {
        "id": "mk-2002",
        "mixkit_id": 2002,
        "title": "Wide back-view shot heading out along tree-lined evening park path toward warm light",
        "tags": ["leaving", "outdoor", "path", "park", "bicycle", "supper", "wide", "behind", "off_duty"],
        "actor_id": "",
        "series_id": "outdoor-path",
        "setting": "outdoor_golden",
        "activity_state": "off_duty_outdoor",
        "gender": "neutral",
        "framing_mode": "silhouette_back",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/2002/2002-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/cyclist-in-the-park-2002/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #2002 'Heading along tree-lined park path' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-4629",
        "mixkit_id": 4629,
        "title": "Golden sunset silhouette strolling peacefully along waterfront promenade",
        "tags": ["sunset", "golden", "silhouette", "walking", "evening", "payoff", "special", "reveal", "off_duty"],
        "actor_id": "",
        "series_id": "sunset-walk",
        "setting": "outdoor_golden",
        "activity_state": "off_duty_outdoor",
        "gender": "neutral",
        "framing_mode": "silhouette_back",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/4629/4629-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/backlit-woman-walking-at-sunset-4629/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #4629 'Silhouette walking at golden sunset' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    {
        "id": "mk-51106",
        "mixkit_id": 51106,
        "title": "Calm golden evening sky and soft sunbeams through pine branches",
        "tags": ["golden", "sky", "branches", "clean", "frame", "slogan", "label", "calm", "evening"],
        "actor_id": "",
        "series_id": "golden-canopy",
        "setting": "outdoor_golden",
        "activity_state": "nature_calm",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/51106/51106-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/rays-of-the-sun-passing-through-the-branches-of-a-51106/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #51106 'Golden rays of sun through branches' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    # =========================================================================
    # WORLD 2: Family Ceramics & Pottery Workshop (Mouth-Free OTS & Hands)
    # =========================================================================
    {
        "id": "mk-1974",
        "mixkit_id": 1974,
        "title": "Over-the-shoulder from behind potter shaping clay vessel on spinning wheel",
        "tags": ["pottery", "ots", "behind", "wheel", "maya", "clay", "workshop", "dialogue"],
        "actor_id": "",
        "series_id": "mixkit-197-clay",
        "setting": "pottery_workshop",
        "activity_state": "craft_hands",
        "gender": "neutral",
        "framing_mode": "ots_behind",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/1974/1974-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/woman-using-pottery-wheel-1974/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #1974 'Over-the-shoulder potter at wheel' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-40018",
        "mixkit_id": 40018,
        "title": "Four clay-covered hands shaping stoneware vessel together on wheel",
        "tags": ["pottery", "rina", "sisters", "four", "hands", "vase", "clay", "reverse", "workshop"],
        "actor_id": "",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "activity_state": "craft_hands",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/40018/40018-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/hands-of-two-girlfriends-shaping-a-vase-with-clay-40018/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40018 'Four hands shaping clay vase together' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-40024",
        "mixkit_id": 40024,
        "title": "Quiet ambient close-up of wet stoneware spinning smoothly on wheel",
        "tags": ["ambient", "pottery", "spinning", "clay", "quiet", "breath", "workshop"],
        "actor_id": "",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "activity_state": "craft_hands",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/40024/40024-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/face-and-hands-of-a-girl-making-a-clay-vase-40024/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40024 'Close-up hands shaping wet clay on wheel' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-1979",
        "mixkit_id": 1979,
        "title": "Macro hands trimming stoneware vase on spinning wheel with wooden rib tool",
        "tags": ["clay", "stoneware", "trimming", "vase", "hands", "wheel", "pottery", "broll", "craft"],
        "actor_id": "",
        "series_id": "mixkit-197-clay",
        "setting": "pottery_workshop",
        "activity_state": "craft_hands",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/1979/1979-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/ceramic-artist-with-clay-tool-1979/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #1979 'Ceramic artist shaping clay with wooden tool' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    # =========================================================================
    # Shared Device Inserts, Off-Duty Walk & Cast Face Clips (for GPU sync only!)
    # =========================================================================
    {
        "id": "mk-4915",
        "mixkit_id": 4915,
        "title": "Close-up hands holding smartphone on wooden bench",
        "tags": ["hands", "typing", "cell", "phone", "smartphone", "desk", "message", "chat"],
        "actor_id": "",
        "series_id": "cutaway-phone",
        "setting": "any",
        "activity_state": "device_work",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/4915/4915-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/hands-of-a-person-typing-on-a-cell-phone-4915/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #4915 'Hands typing on a cell phone' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 13.0,
    },
    {
        "id": "mk-308",
        "mixkit_id": 308,
        "title": "Angled laptop screen on sunlit wooden desk for planar-tracked Netie UI insert",
        "tags": ["laptop", "screen", "device", "insert", "software", "dashboard", "netie", "dockets", "worksheets"],
        "actor_id": "",
        "series_id": "cutaway-device",
        "setting": "any",
        "activity_state": "device_work",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/308/308-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/man-working-on-his-laptop-308/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #308 'Laptop on wooden desk' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    {
        "id": "mk-8717",
        "mixkit_id": 8717,
        "title": "Mother holding young daughter's hand walking to school from behind",
        "tags": ["mother", "daughter", "walking", "school", "morning", "sidewalk", "palm", "silhouette", "back", "off_duty"],
        "actor_id": "",
        "series_id": "cutaway-school-walk",
        "setting": "outdoor_golden",
        "activity_state": "off_duty_outdoor",
        "gender": "neutral",
        "framing_mode": "silhouette_back",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/8717/8717-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/woman-with-her-little-daughter-walking-on-the-sidewalk-8717/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #8717 'Mother and little daughter walking on sidewalk' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    # Speaking-face stock clips kept in catalog for GPU `latentsync`/`musetalk` runs or casting unit tests
    {
        "id": "mk-50117",
        "mixkit_id": 50117,
        "title": "OTS medium close-up of mentor teacher in glasses and blue plaid shirt speaking",
        "tags": ["teacher", "mentor", "harun", "speaking", "glasses"],
        "actor_id": "mentor_harun_501",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "male",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Blue-and-white plaid button-down shirt, wireframe glasses",
        "url": "https://assets.mixkit.co/videos/50117/50117-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/a-middle-age-man-teacher-wearing-glasses-talking-to-a-50117/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50117 'Teacher wearing glasses talking to student' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.7,
    },
    {
        "id": "mk-50123",
        "mixkit_id": 50123,
        "title": "Reverse-shot medium angle of young student in cream hoodie explaining across desk",
        "tags": ["student", "danish", "speaking", "hoodie"],
        "actor_id": "student_danish_501",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "male",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Warm cream cotton hoodie",
        "url": "https://assets.mixkit.co/videos/50123/50123-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/son-explains-to-his-father-his-academic-struggles-over-the-50123/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50123 'Student explains academic problem across desk' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 13.1,
    },
    {
        "id": "mk-50111",
        "mixkit_id": 50111,
        "title": "Top-down wooden desk with student actively writing mathematical notes",
        "tags": ["desk", "writing", "notes", "studying", "homework"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "activity_state": "working_desk",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50111/50111-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/student-makes-a-note-over-wooden-desk-filled-with-mathematical-50111/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50111 'Student writing notes on wooden desk' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-41859",
        "mixkit_id": 41859,
        "title": "Smooth fingertips pouring cappuccino rosette into white cup",
        "tags": ["serving", "cappuccino", "latte", "milk", "pouring", "cup", "coffee", "rosette"],
        "actor_id": "",
        "series_id": "cutaway-latte",
        "setting": "cafe",
        "activity_state": "craft_hands",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/41859/41859-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/serving-a-sparkling-cappuccino-in-a-cup-41859/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #41859 'Serving a sparkling cappuccino in a cup' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-41856",
        "mixkit_id": 41856,
        "title": "Male barista steaming milk at espresso machine",
        "tags": ["male", "man", "barista", "espresso", "steaming"],
        "actor_id": "barista_male_418",
        "series_id": "mixkit-418-male",
        "setting": "cafe",
        "activity_state": "working_desk",
        "gender": "male",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Dark leather apron over white tee",
        "url": "https://assets.mixkit.co/videos/41856/41856-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/skilled-employee-working-on-a-coffee-shop-41856/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #41856 'Barista working in coffee shop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
]


def cache_dir() -> Path:
    base = Path(os.environ.get("VID_ENGINE_CACHE") or (Path.home() / ".cache" / "vid-engine"))
    d = base / "footage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if w not in {"the", "and", "with", "for", "into", "from"}}


def search_pexels(query: str, aspect: str = "16:9", per_page: int = 12) -> list[dict]:
    key = (os.environ.get("PEXELS_API_KEY") or "").strip()
    if not key or not query.strip():
        return []
    orient = "portrait" if aspect in ("9:16", "4:5") else "landscape"
    params = urllib.parse.urlencode({"query": query.strip()[:80], "orientation": orient, "per_page": str(min(20, per_page))})
    req = urllib.request.Request(f"{PEXELS_VIDEOS_URL}?{params}", headers={"Authorization": key, "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read(4_000_000))
    except Exception:
        return []

    out: list[dict] = []
    for v in payload.get("videos") or []:
        files = [f for f in (v.get("video_files") or []) if f.get("file_type") == "video/mp4" and f.get("link")]
        if not files:
            continue
        files.sort(key=lambda f: (abs(max(int(f.get("width") or 0), int(f.get("height") or 0)) - 1280), int(f.get("width") or 0)))
        best_f = files[0]
        host = urllib.parse.urlparse(best_f["link"]).hostname or ""
        if not (host.endswith("pexels.com") or host.endswith("vimeo.com")):
            continue
        user = v.get("user") or {}
        user_name = user.get("name") or "Pexels Creator"
        user_id = str(user.get("id") or user_name)
        page_url = v.get("url") or f"https://www.pexels.com/video/{v.get('id')}/"
        slug_words = re.findall(r"[a-z0-9]+", page_url.lower())
        title = " ".join(w for w in slug_words if not w.isdigit() and w not in {"https", "www", "pexels", "com", "video"})[:90] or query
        low_t = title.lower()
        f_mode = (
            "silhouette_back" if "behind" in low_t or "silhouette" in low_t
            else "hands_neutral" if "hands" in low_t and "woman" not in low_t and "man" not in low_t
            else "actor" if any(k in low_t for k in ("woman", "man", "person", "teacher", "student", "potter", "baker", "worker"))
            else "object_device"
        )
        gender = "female" if "woman" in low_t or "girl" in low_t else ("male" if "man" in low_t else "neutral")
        act_state = (
            "working_desk" if any(k in low_t for k in ("writing", "typing", "desk", "studying", "working", "office"))
            else "off_duty_outdoor" if any(k in low_t for k in ("walking", "sunset", "park", "beach", "bicycle"))
            else "nature_calm"
        )
        out.append({
            "id": f"px-{v['id']}",
            "title": title,
            "tags": list(_tokens(page_url + " " + query)),
            "actor_id": f"pexels_user_{user_id}" if f_mode == "actor" else "",
            "series_id": f"pexels_series_{user_id}",
            "setting": "any",
            "activity_state": act_state,
            "gender": gender,
            "framing_mode": f_mode,
            "mouth_visible": f_mode == "actor",
            "wardrobe": "",
            "url": best_f["link"],
            "page_url": page_url,
            "provider": "pexels",
            "licence": "pexels",
            "credit": f"Video by {user_name} on Pexels ({page_url})",
            "width": int(best_f.get("width") or 1280),
            "height": int(best_f.get("height") or 720),
            "dur_s": float(v.get("duration") or 8.0),
        })
    return out


def cast_characters(plan: dict, pool: list[dict]) -> dict[str, dict]:
    """Multi-character casting lock: lock one distinct `actor_id` per on-camera character when real sync is active."""
    cast_map: dict[str, dict] = {}
    shots = plan.get("shots") or []
    claimed_actors: set[str] = set()
    gpu_sync = lipsync.gpu_lipsync_available()

    for ch in plan.get("character_bible") or []:
        cid = ch.get("id") or ""
        if not cid or cid == "@Narrator":
            continue
        char_shots = [s for s in shots if s.get("character") == cid]
        pref_aid = str(ch.get("preferred_actor_id") or "").strip()
        want_gender = ch.get("gender") or (
            "female" if any(w in (ch.get("age_build", "") + " " + " ".join(ch.get("visual_anchors") or [])).lower()
                            for w in ("woman", "female", "she", "mother", "sister")) else "male"
        )

        by_actor: dict[str, list[dict]] = defaultdict(list)
        for cand in pool:
            if cand.get("framing_mode") == "actor" and cand.get("actor_id") and cand["actor_id"] not in claimed_actors:
                if cand.get("gender") in (want_gender, "neutral"):
                    by_actor[cand["actor_id"]].append(cand)

        best_actor_id = None
        best_clips: list[dict] = []
        if pref_aid and pref_aid in by_actor:
            best_actor_id = pref_aid
            best_clips = by_actor[pref_aid]
        elif by_actor:
            best_actor_id, best_clips = max(by_actor.items(), key=lambda kv: len(kv[1]))

        if best_actor_id and best_clips:
            claimed_actors.add(best_actor_id)
            cast_wardrobe = next((c["wardrobe"] for c in best_clips if c.get("wardrobe")), ch.get("wardrobe", ""))
            if cast_wardrobe:
                ch["wardrobe"] = cast_wardrobe
            ch["cast_actor_id"] = best_actor_id
            cast_map[cid] = {"actor_id": best_actor_id, "clips": best_clips, "gender": want_gender}

        # When no real GPU lip-sync or native-synced clip is attached, keep character shots mouth-free!
        for s in char_shots:
            if s.get("sync_mode") not in lipsync.SHIPPABLE_SYNC_MODES and not gpu_sync:
                s["character"] = ""
                s["sync_mode"] = "none"
                s["lip_sync"] = False

    return cast_map


def score_candidate(cand: dict, shot: dict, character: dict | None = None,
                    cast_info: dict | None = None, aspect: str = "16:9",
                    used_ids: set[str] | None = None) -> float:
    """Rank how well `cand` matches `shot` (0..100), strictly enforcing mouth-free staging & off-duty story match."""
    blob = f"{cand.get('title', '')} {' '.join(cand.get('tags') or [])}"
    if BANNED_SUBJECTS.search(blob):
        return -100.0

    shot_char = str(shot.get("character") or "").strip()
    sync_mode = str(shot.get("sync_mode") or "none").strip().lower()
    has_real_sync = sync_mode in lipsync.SHIPPABLE_SYNC_MODES
    c_mode = cand.get("framing_mode") or "object_device"
    mouth_vis = bool(cand.get("mouth_visible", c_mode == "actor"))

    # 1. STRICT MOUTH-VISIBILITY RULE:
    # Any shot without real sync (`native-synced` / `latentsync` / `musetalk`) MUST NOT use a clip with a visible speaking mouth!
    if not has_real_sync and mouth_vis and not (shot_char and cast_info):
        return -100.0

    # 2. STRICT DOMAIN-SETTING & STORY-CONTINUITY RULES:
    domain_world = str(shot.get("domain_world") or "")
    cand_setting = str(cand.get("setting") or "any")
    specific_worlds = {"tuition_workshop", "pottery_workshop", "bakery", "cafe"}
    if domain_world in specific_worlds and cand_setting in specific_worlds and cand_setting != domain_world:
        return -100.0

    story_state = str(shot.get("story_state") or ("off_duty" if shot.get("act") == "payoff" or shot.get("ending_role") else "working"))
    act_state = str(cand.get("activity_state") or "")
    if story_state == "off_duty" and act_state in ("working_desk", "device_work"):
        return -100.0

    if shot_char and cast_info and cast_info.get("actor_id"):
        if c_mode == "actor":
            if cand.get("actor_id") != cast_info["actor_id"]:
                return -100.0
            actor_bonus = 30.0
        else:
            return -50.0
    elif not shot_char:
        if c_mode == "actor":
            return -80.0
        actor_bonus = 20.0
    else:
        actor_bonus = 14.0

    q_toks = _tokens(f"{shot.get('footage_query', '')} {shot.get('action', '')} {' '.join(shot.get('footage_tags') or [])}")
    c_toks = _tokens(blob)
    overlap = len(q_toks & c_toks)
    q_score = min(50.0, overlap * 12.0)

    w, h = int(cand.get("width") or 1280), int(cand.get("height") or 720)
    dur = float(cand.get("dur_s") or 8.0)
    need_dur = float(shot.get("dur_s") or 4.0)
    o_score = 10.0 + (4.0 if max(w, h) >= 1280 else 0.0) + (4.0 if dur >= need_dur else 0.0)
    dup_penalty = -45.0 if (used_ids and cand.get("id") in used_ids) else 0.0
    return round(max(0.0, min(100.0, q_score + actor_bonus + o_score + dup_penalty)), 1)


def search_for_shot(shot: dict, character: dict | None = None, cast_info: dict | None = None,
                    aspect: str = "16:9", used_ids: set[str] | None = None,
                    allow_network: bool = True, top_k: int = 6) -> list[dict]:
    pool: dict[str, dict] = {c["id"]: dict(c) for c in CURATED_FREE_STOCK}
    if allow_network and (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() != "offline":
        for px in search_pexels(shot.get("footage_query") or "", aspect=aspect, per_page=10):
            pool[px["id"]] = px

    ranked = []
    for cand in pool.values():
        sc = score_candidate(cand, shot, character=character, cast_info=cast_info, aspect=aspect, used_ids=used_ids)
        if sc > 0:
            ranked.append({**cand, "score": sc})
    ranked.sort(key=lambda x: (-x["score"], x["id"]))
    return ranked[:top_k]


def _make_offline_cinema_clip(out_mp4: Path, shot: dict, idx: int, dur_s: float = 6.0) -> Path:
    """Synthesize a clean mouth-free cinema plate for offline tests."""
    is_off_duty = shot.get("story_state") == "off_duty" or shot.get("act") == "payoff"
    bg = "#4A3F35" if is_off_duty else ("#3F352C" if idx % 2 == 0 else "#364454")
    glow = "#E8A85A" if is_off_duty else "#6C8BB0"
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *nice_p, tools.ff(), "-y", "-v", "error", "-threads", "2",
        "-f", "lavfi", "-i", f"color=c={bg}:s=1280x720:r=24:d={max(3.0, dur_s + 2.0):.2f}",
        "-vf", f"drawbox=x='80+t*32':y=90:w=520:h=520:color={glow}@0.28:t=fill",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ], check=True)
    return out_mp4


def fetch_clip(cand: dict, shot: dict, idx: int, allow_network: bool = True) -> Path:
    offline = not allow_network or (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() == "offline"
    cid = re.sub(r"[^a-zA-Z0-9_\-]", "", str(cand.get("id") or f"clip_{idx}"))
    cached = cache_dir() / f"{cid}.mp4"

    if not offline and cached.is_file() and cached.stat().st_size > 20_000:
        return cached

    url = str(cand.get("url") or "")
    host = urllib.parse.urlparse(url).hostname or ""
    if not offline and url.startswith("https://") and (host in ALLOWED_VIDEO_HOSTS or host.endswith(".pexels.com")):
        try:
            tmp = cached.with_suffix(".part.mp4")
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read(50_000_000)
            if len(data) > 20_000:
                tmp.write_bytes(data)
                tmp.replace(cached)
                return cached
        except Exception:
            pass

    tag = re.sub(r"[^a-z0-9]", "", str(shot.get("story_state") or cid).lower()) or "plate"
    offline_path = cache_dir() / f"offline_v6_{tag}_{idx:02d}.mp4"
    if not offline_path.is_file():
        _make_offline_cinema_clip(offline_path, shot, idx, dur_s=float(shot.get("dur_s") or 6.0))
    return offline_path


def measure_clip_look(video_path: Path, sample_t: float = 0.6) -> dict:
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    proc = subprocess.run([
        *nice_p, tools.ff(), "-v", "error", "-ss", f"{max(0.0, sample_t):.2f}",
        "-i", str(video_path), "-vf", "scale=160:90", "-frames:v", "1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], capture_output=True, check=False)
    buf = proc.stdout
    if not buf or len(buf) < 160 * 90 * 3:
        return {"luma": 90.0, "warmth_rb": 8.0, "sat": 35.0}
    arr = np.frombuffer(buf[:160 * 90 * 3], dtype=np.uint8).reshape((90, 160, 3)).astype(np.float32)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    luma = float((0.2126 * r + 0.7152 * g + 0.0722 * b).mean())
    warmth = float((r - b).mean())
    sat = float((np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)).mean())
    return {"luma": round(luma, 1), "warmth_rb": round(warmth, 1), "sat": round(sat, 1)}


def extract_thumbnail(video_path: Path, out_jpg: Path, at_s: float = 0.6, width: int = 640) -> Path:
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    subprocess.run([
        *nice_p, tools.ff(), "-y", "-v", "error", "-ss", f"{max(0.0, at_s):.2f}",
        "-i", str(video_path), "-vf", f"scale={width}:-2", "-frames:v", "1", "-q:v", "3", str(out_jpg),
    ], check=False)
    if not out_jpg.is_file():
        subprocess.run([
            *nice_p, tools.ff(), "-y", "-v", "error", "-i", str(video_path),
            "-vf", f"scale={width}:-2", "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ], check=False)
    return out_jpg


def register_local_clip(src_path: Path, project_dir: Path, shot_id: str,
                        credit: str = "User uploaded footage", licence: str = "client-provided",
                        actor_id: str = "", pre_synced: bool = False,
                        use_clip_audio: bool = False) -> dict:
    """Register a local clip; set `pre_synced=True` for natively synced talking clips (a clip whose speaker was recorded with sound)."""
    clips_dir = project_dir / "clips"
    thumbs_dir = project_dir / "thumbs"
    clips_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    ext = src_path.suffix.lower() if src_path.suffix.lower() in {".mp4", ".mov", ".webm"} else ".mp4"
    shot_id = re.sub(r"[^A-Za-z0-9_-]", "", shot_id)[:40] or "shot"
    dst = clips_dir / f"{shot_id.lower()}_upload{ext}"
    shutil.copy2(src_path, dst)
    thumb = extract_thumbnail(dst, thumbs_dir / f"{shot_id}.jpg")
    look = measure_clip_look(dst)
    return {
        "id": f"local-{hashlib.sha1(str(dst).encode()).hexdigest()[:8]}",
        "shot_id": shot_id,
        "title": src_path.name,
        "actor_id": actor_id,
        "framing_mode": "actor" if (actor_id or pre_synced) else "object_device",
        "mouth_visible": bool(pre_synced or actor_id),
        "sync_mode": "native-synced" if pre_synced else "none",
        "use_clip_audio": bool(use_clip_audio and pre_synced),
        "activity_state": "custom",
        "provider": "local",
        "licence": licence,
        "credit": credit,
        "source_url": "",
        "abs_path": str(dst),
        "rel_path": f"clips/{dst.name}",
        "thumb_rel": f"thumbs/{thumb.name}",
        "score": 100.0,
        "look": look,
        "ss": 0.0,
    }


def register_presynced_clip(src_path: Path, project_dir: Path, shot_id: str,
                            actor_id: str = "", use_clip_audio: bool = True,
                            credit: str = "Pre-synced native dialogue clip",
                            licence: str = "client-provided") -> dict:
    """Drop-in per-shot hook for pre-synced talking footage (e.g. generated with dialogue in Veo/Flow or studio sync)."""
    return register_local_clip(
        src_path, project_dir, shot_id, credit=credit, licence=licence,
        actor_id=actor_id, pre_synced=True, use_clip_audio=use_clip_audio,
    )


def register_demo_recording(src_path: Path, project_dir: Path, name: str = "live_demo") -> str:
    """Copy a live product screen recording MP4 into `project_dir/clips/` and return safe relative `demo_src`."""
    clips_dir = Path(project_dir) / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    ext = src_path.suffix.lower() if src_path.suffix.lower() in {".mp4", ".mov", ".webm"} else ".mp4"
    dst = clips_dir / f"{re.sub(r'[^a-zA-Z0-9_-]', '', name) or 'live_demo'}{ext}"
    if Path(src_path).resolve() != dst.resolve():
        shutil.copy2(src_path, dst)
    return f"clips/{dst.name}"


def resolve_plan_footage(plan: dict, work_dir: Path, aspect: str = "16:9",
                         allow_network: bool = True) -> dict[str, dict]:
    work_dir = Path(work_dir)
    clips_dir = work_dir / "clips"
    thumbs_dir = work_dir / "thumbs"
    clips_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    pool: list[dict] = [dict(c) for c in CURATED_FREE_STOCK]
    if allow_network and (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() != "offline" and os.environ.get("PEXELS_API_KEY"):
        for s in plan.get("shots") or []:
            pool.extend(search_pexels(s.get("footage_query") or "", aspect=aspect, per_page=8))

    cast_map = cast_characters(plan, pool)
    chars = {c["id"]: c for c in (plan.get("character_bible") or []) if c.get("id")}
    world = str((plan.get("research") or {}).get("domain_world") or "")
    used_ids: set[str] = set()
    resolved: dict[str, dict] = {}
    ref_warmth: float | None = None

    for idx, shot in enumerate(plan.get("shots") or []):
        sid = shot["id"]
        if world and not shot.get("domain_world"):
            shot["domain_world"] = world
        cid = str(shot.get("character") or "").strip()
        char = chars.get(cid)
        c_info = cast_map.get(cid)
        eff_used = set() if (shot.get("ending_role") in ("clean_slogan", "label_frame")) else used_ids

        candidates = search_for_shot(
            shot, character=char, cast_info=c_info, aspect=aspect,
            used_ids=eff_used, allow_network=allow_network, top_k=5,
        )
        picked = candidates[0] if candidates else {
            "id": f"fallback-{sid.lower()}", "title": shot.get("action", sid),
            "actor_id": (c_info or {}).get("actor_id", ""),
            "framing_mode": "object_device",
            "mouth_visible": False,
            "activity_state": shot.get("story_state") or "nature_calm",
            "provider": "generated-procedural", "licence": "generated-procedural",
            "credit": "Procedural cinema plate (CC0)", "url": "", "page_url": "", "score": 60.0,
        }
        used_ids.add(picked["id"])

        src_mp4 = fetch_clip(picked, shot, idx, allow_network=allow_network)
        is_offline_plate = src_mp4.name.startswith("offline_")
        dst_mp4 = clips_dir / f"{sid.lower()}.mp4"
        if src_mp4.resolve() != dst_mp4.resolve():
            shutil.copy2(src_mp4, dst_mp4)

        ss_val = float(shot.get("ss") if shot.get("ss") is not None else 0.4)
        thumb = extract_thumbnail(dst_mp4, thumbs_dir / f"{sid}.jpg", at_s=ss_val + 0.4)
        look = measure_clip_look(dst_mp4, sample_t=ss_val + 0.4)
        if ref_warmth is None:
            ref_warmth = look["warmth_rb"]
        warmth_delta = round(look["warmth_rb"] - (ref_warmth or 0.0), 1)
        rs_nudge = round(max(-0.10, min(0.12, -warmth_delta * 0.0025)), 3)

        resolved[sid] = {
            "id": picked["id"],
            "shot_id": sid,
            "title": picked["title"],
            "actor_id": picked.get("actor_id") or "",
            "framing_mode": picked.get("framing_mode") or "object_device",
            "mouth_visible": bool(picked.get("mouth_visible", False)),
            "activity_state": picked.get("activity_state") or "",
            "setting": picked.get("setting") or "",
            "sync_mode": shot.get("sync_mode") or "none",
            "provider": "generated-procedural" if is_offline_plate else picked["provider"],
            "licence": "generated-procedural" if is_offline_plate else picked["licence"],
            "credit": "Procedural cinema plate (CC0, offline mode)" if is_offline_plate else picked["credit"],
            "source_url": "" if is_offline_plate else picked.get("page_url", ""),
            "abs_path": str(dst_mp4),
            "rel_path": f"clips/{dst_mp4.name}",
            "thumb_rel": f"thumbs/{thumb.name}",
            "score": picked.get("score", 80.0),
            "alternatives": [
                {"id": c["id"], "title": c["title"], "provider": c["provider"], "score": c["score"], "credit": c["credit"]}
                for c in candidates[1:5]
            ],
            "look": look,
            "warmth_delta": warmth_delta,
            "grade_rs": rs_nudge,
            "consistent_colour": abs(warmth_delta) <= 42.0,
            "ss": ss_val,
        }
    return resolved


def write_edit_md(spec: dict, report: dict, out_path: Path, extra_deliverables: list[dict] | None = None) -> Path:
    meta = spec.get("meta") or {}
    assets_by_id = {a["id"]: a for a in (spec.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    lines = [
        f"# Edit Log & Licence Ledger: {meta.get('title', 'Film')}",
        "",
        f"- Aspect: `{meta.get('aspect', '16:9')}` (`{report.get('width', '')}x{report.get('height', '')}`)",
        f"- Duration: `{report.get('duration_s', meta.get('target_s', 0))}s` (voice-first aligned via `{report.get('vo_aligner', 'dtw')}`)",
        f"- Slogan: `{meta.get('slogan', '')}`",
        f"- Concept label: `{meta.get('concept_label') or 'none'}`",
        f"- Dramatised label: `{meta.get('dramatised_label') or 'none'}`",
        "",
        "## 1. Footage Trims, Casting, Licences & Credits",
        "",
        "| Shot | Mode / Role | Framing / Sync | Window | Clip ID | Provider | Licence | Credit |",
        "|---|---|---|---|---|---|---|---|",
    ]
    cur = 0.0
    for sc in spec.get("scenes") or []:
        dur = float(sc.get("dur", 0))
        a = assets_by_id.get(sc.get("asset") or "", {})
        sync_lbl = sc.get("sync_mode") or "mouth-free"
        s_mode = sc.get("speech_mode") or "vo"
        lines.append(
            f"| `{sc.get('id')}` | `{s_mode}` / `{sc.get('beat', '-')}` | `{sync_lbl}` | "
            f"`{cur:.1f}s - {cur + dur:.1f}s` | `{a.get('id', '-')}` | `{a.get('provider', '-')}` | "
            f"`{a.get('licence', '-')}` | {a.get('credit') or 'Procedural / N/A'} |"
        )
        cur += dur

    mus = spec.get("music") or {}
    vo = spec.get("vo") or {}
    lines += [
        "",
        "## 2. Voice-First Mix, Pause Gaps, Music Cues & SFX",
        "",
        f"- Voiceover & dialogue TTS: `{report.get('vo_method', vo.get('provider', 'kokoro'))}` | Forced aligner: `{report.get('vo_aligner', 'dtw')}`",
        f"- Measured median inter-sentence silence gap: `{report.get('median_vo_gap_s', '-')}`s (minimum `0.50s`)",
        f"- Music ducking under speech: `{report.get('music_duck_db', -9.0)} dB` (speech-to-music ratio: `{report.get('speech_to_music_db', 9.0)} dB`)",
    ]
    for c in mus.get("cues") or []:
        lines.append(
            f"- Music `{c.get('id')}` (`{c.get('start_s')}s - {c.get('end_s')}s`, `{c.get('transition_in')}`): "
            f"track `{c.get('track')}` (Mixkit Stock Music Free License)"
        )
    for sx in spec.get("sfx") or []:
        lines.append(
            f"- SFX `{sx.get('id')}` at `{sx.get('at')}s` (`{sx.get('dur')}s`): `{sx.get('cue')}` (Mixkit SFX Free License)"
        )
    lines += [
        f"- Loudness gate: target `-16.0 LUFS` integrated, `<= -1.0 dBTP` true peak (`ok={report.get('ok')}`)",
        "",
        "## 3. Deliverables & QC Gate",
        "",
        f"- Score: `{report.get('score')}/100` (`fails={report.get('fails')}`, `warns={report.get('warns')}`)",
    ]
    for d in extra_deliverables or []:
        lines.append(f"- `{d['file']}`: `{d['size_mb']:.2f} MB` ({d['aspect']}, `ok={d['ok']}`)")
    lines.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
