"""Footage search, multi-character dialogue casting, mouth-visibility routing, and `edit.md` ledger.

Supports all four Voice-First modes:
- `dialogue`:  two or more cast characters talking on screen (shot / reverse-shot / OTS / two-shot) with lip sync
- `interview`: single cast contributor speaking to camera or slightly off-axis with lip sync
- `vo`:        back-script narration over B-roll where NO speaking mouth is visible (`mouth_visible == False`)
- `ambient`:   natural-sound breathing moments with no speech (page turn, apron tie, footsteps, golden light)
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
UA = "Mozilla/5.0 (X11; Linux x86_64) VidEngine/0.5"

# Curated Mixkit Stock Video Free License index (every clip verified `copyrightNotice == "Free"`).
CURATED_FREE_STOCK: list[dict] = [
    # =========================================================================
    # WORLD 1: Tuition & Maths Mentorship Studio (`series_id: mixkit-501-pelita`)
    # Same room, warm desk lamp, dark wood bookshelves, two consistent cast actors!
    # =========================================================================
    {
        "id": "mk-50117",
        "mixkit_id": 50117,
        "title": "OTS medium close-up of mentor teacher in glasses and blue plaid shirt speaking",
        "tags": ["teacher", "tutor", "mentor", "harun", "talking", "speaking", "dialogue", "ots", "glasses", "lesson"],
        "actor_id": "mentor_harun_501",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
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
        "tags": ["student", "son", "danish", "explains", "talking", "speaking", "dialogue", "reverse", "hoodie", "notebook"],
        "actor_id": "student_danish_501",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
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
        "id": "mk-50130",
        "mixkit_id": 50130,
        "title": "Wide two-shot of mentor and student solving mathematical problem in sunlit study",
        "tags": ["teacher", "harun", "two-shot", "wide", "dialogue", "closing", "notebook", "study", "solved"],
        "actor_id": "mentor_harun_501",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "gender": "male",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Blue-and-white plaid button-down shirt, wireframe glasses",
        "url": "https://assets.mixkit.co/videos/50130/50130-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/a-teacher-helping-a-young-student-overcome-a-mathematical-problem-50130/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50130 'Teacher and student overcoming mathematical problem' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.8,
    },
    {
        "id": "mk-50128",
        "mixkit_id": 50128,
        "title": "Quiet ambient beat turning heavy textbook page under warm desk lamp",
        "tags": ["ambient", "page", "book", "turns", "quiet", "breath", "lamp", "study"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50128/50128-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/a-young-student-turns-the-page-of-a-book-and-50128/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50128 'Turning the page of a textbook' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.5,
    },
    {
        "id": "mk-50110",
        "mixkit_id": 50110,
        "title": "Close-up hands drawing mathematical graph on squared paper with ruler and pen",
        "tags": ["hands", "drawing", "mathematical", "chart", "squared", "notebook", "worksheet", "broll", "pen"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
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
    {
        "id": "mk-50111",
        "mixkit_id": 50111,
        "title": "Top-down wooden study desk with squared worksheets and warm lamp glow",
        "tags": ["wooden", "desk", "overhead", "clean", "frame", "slogan", "label", "worksheets", "calm"],
        "actor_id": "",
        "series_id": "mixkit-501-pelita",
        "setting": "tuition_workshop",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50111/50111-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/student-makes-a-note-over-wooden-desk-filled-with-mathematical-50111/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50111 'Overhead wooden desk with notes' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-51106",
        "mixkit_id": 51106,
        "title": "Golden late-afternoon sunbeams streaming through tropical tree canopy",
        "tags": ["golden", "sunbeams", "sunlight", "trees", "canopy", "wide", "reveal", "payoff", "special", "calm"],
        "actor_id": "",
        "series_id": "golden-canopy",
        "setting": "outdoor_golden",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/51106/51106-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/rays-of-the-sun-passing-through-the-branches-of-a-51106/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #51106 'Golden rays of sun passing through tree branches' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    # =========================================================================
    # WORLD 2: Family Ceramics & Pottery Workshop (`series_id: mixkit-400-tanah`)
    # =========================================================================
    {
        "id": "mk-40014",
        "mixkit_id": 40014,
        "title": "Medium shot of ceramicist Maya in red sweater and denim apron at wheel",
        "tags": ["pottery", "ceramic", "maya", "red", "apron", "wheel", "dialogue", "talking", "workshop"],
        "actor_id": "potter_maya_400",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Vibrant red ribbed sweater under blue denim workshop apron",
        "url": "https://assets.mixkit.co/videos/40014/40014-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/woman-in-a-pottery-workshop-working-with-clay-40014/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40014 'Woman in pottery workshop working with clay' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-40012",
        "mixkit_id": 40012,
        "title": "Two-shot of Rina in cream sweater smiling and speaking with Maya in pottery studio",
        "tags": ["pottery", "rina", "sisters", "smiling", "talking", "dialogue", "reverse", "apron", "workshop"],
        "actor_id": "potter_rina_400",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Cream knit sweater under matching blue denim workshop apron",
        "url": "https://assets.mixkit.co/videos/40012/40012-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/two-excited-girls-during-a-pottery-class-40012/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40012 'Two potters smiling at wheel' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-40020",
        "mixkit_id": 40020,
        "title": "Sunlit ceramic gallery shelves as Maya and Rina inspect finished stoneware vases",
        "tags": ["pottery", "shelves", "vases", "gallery", "sunlit", "dialogue", "maya", "wide", "reveal"],
        "actor_id": "potter_maya_400",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Vibrant red ribbed sweater under blue denim workshop apron",
        "url": "https://assets.mixkit.co/videos/40020/40020-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/two-girls-looking-at-clay-vases-in-a-pottery-shop-40020/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40020 'Inspecting clay vases on sunlit workshop shelves' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-40021",
        "mixkit_id": 40021,
        "title": "Ambient behind-the-scenes moment tying denim workshop apron straps",
        "tags": ["ambient", "apron", "straps", "pottery", "quiet", "breath", "workshop"],
        "actor_id": "",
        "series_id": "mixkit-400-tanah",
        "setting": "pottery_workshop",
        "gender": "neutral",
        "framing_mode": "hands_neutral",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/40021/40021-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/lgbtq-couple-of-girls-putting-on-aprons-40021/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #40021 'Putting on denim workshop aprons' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-1979",
        "mixkit_id": 1979,
        "title": "Macro hands trimming stoneware vase on spinning wheel with wooden rib tool",
        "tags": ["clay", "stoneware", "trimming", "vase", "hands", "wheel", "pottery", "broll", "craft"],
        "actor_id": "",
        "series_id": "mixkit-197-clay",
        "setting": "pottery_workshop",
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
    # Direct-to-camera Interview, Tracked Laptop, Phone Chat & Existing Worlds
    # =========================================================================
    {
        "id": "mk-42323",
        "mixkit_id": 42323,
        "title": "Direct-to-camera medium close-up interview contributor speaking",
        "tags": ["interview", "camera", "talking", "speaking", "direct", "contributor"],
        "actor_id": "interview_speaker_423",
        "series_id": "mixkit-423-interview",
        "setting": "studio",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "Blue studio pullover",
        "url": "https://assets.mixkit.co/videos/42323/42323-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/portrait-of-an-influencer-talking-to-the-camera-42323/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42323 'Speaking directly to camera' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-4915",
        "mixkit_id": 4915,
        "title": "Close-up hands holding smartphone on wooden bench",
        "tags": ["hands", "typing", "cell", "phone", "smartphone", "desk", "message", "chat"],
        "actor_id": "",
        "series_id": "cutaway-phone",
        "setting": "any",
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
        "tags": ["laptop", "screen", "device", "insert", "software", "dashboard", "netie", "dockets", "stock", "worksheets"],
        "actor_id": "",
        "series_id": "cutaway-device",
        "setting": "any",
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
        "id": "mk-42651",
        "mixkit_id": 42651,
        "title": "Founder woman working at her desk laptop (medium profile)",
        "tags": ["entrepreneur", "woman", "working", "laptop", "desk", "owner", "setup"],
        "actor_id": "founder_woman_426",
        "series_id": "mixkit-426-lin",
        "setting": "office",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "White linen jacket over black-and-white checkered top",
        "url": "https://assets.mixkit.co/videos/42651/42651-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/woman-working-on-laptop-42651/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42651 'Woman working on her laptop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-42652",
        "mixkit_id": 42652,
        "title": "Founder woman approving dockets on her laptop (three-quarter close-up)",
        "tags": ["woman", "finishes", "working", "computer", "laptop", "approve", "done", "owner", "typing"],
        "actor_id": "founder_woman_426",
        "series_id": "mixkit-426-lin",
        "setting": "office",
        "gender": "female",
        "framing_mode": "actor",
        "mouth_visible": True,
        "wardrobe": "White linen jacket over black-and-white checkered top",
        "url": "https://assets.mixkit.co/videos/42652/42652-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/entrepreneur-woman-typing-on-her-laptop-42652/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42652 'Entrepreneur woman typing on her laptop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-42131",
        "mixkit_id": 42131,
        "title": "Macro tape dispenser sealing brown cardboard shipping parcel",
        "tags": ["sealing", "package", "parcel", "boxes", "tape", "delivery", "dispatch", "kraft", "clue"],
        "actor_id": "",
        "series_id": "cutaway-parcels",
        "setting": "any",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/42131/42131-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/sealing-cardboard-box-42131/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42131 'Closing a box with duct tape' (Mixkit Stock Video Free License)",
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
        "id": "mk-8717",
        "mixkit_id": 8717,
        "title": "Mother holding young daughter's hand walking to school from behind",
        "tags": ["mother", "daughter", "walking", "school", "morning", "sidewalk", "palm", "silhouette", "back", "family"],
        "actor_id": "",
        "series_id": "cutaway-school-walk",
        "setting": "outdoor_golden",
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
    {
        "id": "mk-50037",
        "mixkit_id": 50037,
        "title": "Close-up inside mixer turning morning dough",
        "tags": ["bakery", "mixer", "dough", "kitchen", "bread", "pastry", "close", "craft"],
        "actor_id": "",
        "series_id": "cutaway-mixer",
        "setting": "bakery",
        "gender": "neutral",
        "framing_mode": "object_device",
        "mouth_visible": False,
        "wardrobe": "",
        "url": "https://assets.mixkit.co/videos/50037/50037-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/close-up-shot-of-the-inside-of-a-mixer-when-50037/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50037 'Close up shot of mixer mixing dough' (Mixkit Stock Video Free License)",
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
        out.append({
            "id": f"px-{v['id']}",
            "title": title,
            "tags": list(_tokens(page_url + " " + query)),
            "actor_id": f"pexels_user_{user_id}" if f_mode == "actor" else "",
            "series_id": f"pexels_series_{user_id}",
            "setting": "any",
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
    """Multi-character casting lock: lock one distinct `actor_id` per on-camera character (`@Harun`, `@Danish`, etc.)."""
    cast_map: dict[str, dict] = {}
    shots = plan.get("shots") or []
    claimed_actors: set[str] = set()

    for ch in plan.get("character_bible") or []:
        cid = ch.get("id") or ""
        if not cid or cid == "@Narrator":
            continue
        char_shots = [s for s in shots if s.get("character") == cid]
        if not char_shots:
            continue

        # Honor explicit `preferred_actor_id` when the world bible specifies a verified series actor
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
        else:
            best_total = -1.0
            for aid, clips in by_actor.items():
                coverage = min(len(clips), len(char_shots)) * 30.0
                rel = sum(
                    max(len(_tokens(s.get("footage_query", "")) & _tokens(c.get("title", "") + " " + " ".join(c.get("tags") or []))) for c in clips)
                    for s in char_shots
                ) * 10.0
                if coverage + rel > best_total:
                    best_total = coverage + rel
                    best_actor_id = aid
                    best_clips = clips

        if best_actor_id and best_clips:
            claimed_actors.add(best_actor_id)
            cast_wardrobe = next((c["wardrobe"] for c in best_clips if c.get("wardrobe")), ch.get("wardrobe", ""))
            if cast_wardrobe:
                ch["wardrobe"] = cast_wardrobe
            ch["cast_actor_id"] = best_actor_id
            cast_map[cid] = {"actor_id": best_actor_id, "clips": best_clips, "gender": want_gender}
            if len(best_clips) < len(char_shots):
                for extra_shot in char_shots[len(best_clips):]:
                    extra_shot["character"] = ""
                    extra_shot["framing_mode"] = "hands_neutral"

    return cast_map


def score_candidate(cand: dict, shot: dict, character: dict | None = None,
                    cast_info: dict | None = None, aspect: str = "16:9",
                    used_ids: set[str] | None = None) -> float:
    """Rank how well `cand` matches `shot` (0..100), strictly enforcing cast actor lock & VO mouth-free B-roll."""
    blob = f"{cand.get('title', '')} {' '.join(cand.get('tags') or [])}"
    if BANNED_SUBJECTS.search(blob):
        return -100.0

    shot_char = str(shot.get("character") or "").strip()
    s_mode = str(shot.get("speech_mode") or ("dialogue" if shot_char else "vo"))
    c_mode = cand.get("framing_mode") or "object_device"
    mouth_vis = bool(cand.get("mouth_visible", c_mode == "actor"))

    # VOICE-FIRST MOUTH-VISIBILITY LAW:
    # Back-script `vo` and `ambient` / `chat` cutaways must NEVER show an unsynced speaking mouth!
    if s_mode in ("vo", "ambient", "chat") and not shot_char and mouth_vis:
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
    """Synthesize a consistent cinema plate for offline tests (with a synthetic face+mouth on `dialogue`/`interview`!)."""
    s_mode = str(shot.get("speech_mode") or "")
    is_char = bool(shot.get("character"))
    char_seed = sum(ord(c) for c in str(shot.get("character") or ""))
    bg = ("#2B3340" if char_seed % 2 == 0 else "#362E28") if is_char else ("#241D17" if idx % 2 == 0 else "#1E262E")
    glow = "#D99B52" if not is_char else ("#587291" if char_seed % 2 == 0 else "#8C6D53")
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # On `dialogue` / `interview` offline plates, draw a clean stylized skin portrait oval + eye/mouth features
    # so `lipsync.apply_lipsync_to_clip` exercises the full face-detection + viseme-warp path in offline CI too!
    face_vf = ""
    if s_mode in ("dialogue", "interview") and is_char:
        face_vf = (
            ",drawbox=x=520:y=150:w=240:h=320:color=#C89678@1.0:t=fill"
            ",drawbox=x=565:y=245:w=42:h=14:color=#221814@0.9:t=fill"
            ",drawbox=x=673:y=245:w=42:h=14:color=#221814@0.9:t=fill"
            ",drawbox=x=595:y=380:w=90:h=14:color=#6E352F@0.95:t=fill"
        )

    subprocess.run([
        *nice_p, "ffmpeg", "-y", "-v", "error", "-threads", "2",
        "-f", "lavfi", "-i", f"color=c={bg}:s=1280x720:r=24:d={max(2.5, dur_s + 1.2):.2f}",
        "-vf", f"drawbox=x='80+t*32':y=90:w=520:h=520:color={glow}@0.24:t=fill{face_vf},vignette=PI/6",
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

    tag = re.sub(r"[^a-z0-9]", "", str(shot.get("character") or cid).lower()) or "plate"
    offline_path = cache_dir() / f"offline_{shot.get('speech_mode', 'vo')}_{tag}_{idx:02d}.mp4"
    if not offline_path.is_file():
        _make_offline_cinema_clip(offline_path, shot, idx, dur_s=float(shot.get("dur_s") or 5.0))
    return offline_path


def measure_clip_look(video_path: Path, sample_t: float = 0.6) -> dict:
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    proc = subprocess.run([
        *nice_p, "ffmpeg", "-v", "error", "-ss", f"{max(0.0, sample_t):.2f}",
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
        *nice_p, "ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, at_s):.2f}",
        "-i", str(video_path), "-vf", f"scale={width}:-2", "-frames:v", "1", "-q:v", "3", str(out_jpg),
    ], check=False)
    if not out_jpg.is_file():
        subprocess.run([
            *nice_p, "ffmpeg", "-y", "-v", "error", "-i", str(video_path),
            "-vf", f"scale={width}:-2", "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ], check=False)
    return out_jpg


def register_local_clip(src_path: Path, project_dir: Path, shot_id: str,
                        credit: str = "User uploaded footage", licence: str = "client-provided",
                        actor_id: str = "") -> dict:
    clips_dir = project_dir / "clips"
    thumbs_dir = project_dir / "thumbs"
    clips_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    ext = src_path.suffix.lower() if src_path.suffix.lower() in {".mp4", ".mov", ".webm"} else ".mp4"
    dst = clips_dir / f"{shot_id.lower()}_upload{ext}"
    shutil.copy2(src_path, dst)
    thumb = extract_thumbnail(dst, thumbs_dir / f"{shot_id}.jpg")
    look = measure_clip_look(dst)
    return {
        "id": f"local-{hashlib.sha1(str(dst).encode()).hexdigest()[:8]}",
        "shot_id": shot_id,
        "title": src_path.name,
        "actor_id": actor_id,
        "framing_mode": "actor" if actor_id else "object_device",
        "mouth_visible": bool(actor_id),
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


def resolve_plan_footage(plan: dict, work_dir: Path, aspect: str = "16:9",
                         allow_network: bool = True) -> dict[str, dict]:
    """Run multi-character casting first, then match clips (allowing clean plate reuse only on closing label frame)."""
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
    used_ids: set[str] = set()
    resolved: dict[str, dict] = {}
    ref_warmth: float | None = None

    for idx, shot in enumerate(plan.get("shots") or []):
        sid = shot["id"]
        cid = str(shot.get("character") or "").strip()
        char = chars.get(cid)
        c_info = cast_map.get(cid)
        eff_used = set() if shot.get("ending_role") == "label_frame" else used_ids

        candidates = search_for_shot(
            shot, character=char, cast_info=c_info, aspect=aspect,
            used_ids=eff_used, allow_network=allow_network, top_k=5,
        )
        picked = candidates[0] if candidates else {
            "id": f"fallback-{sid.lower()}", "title": shot.get("action", sid),
            "actor_id": (c_info or {}).get("actor_id", ""),
            "framing_mode": "actor" if cid else "object_device",
            "mouth_visible": bool(cid),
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
        "| Shot | Mode / Role | Character / Lip-Sync | Window | Clip ID | Provider | Licence | Credit |",
        "|---|---|---|---|---|---|---|---|",
    ]
    cur = 0.0
    for sc in spec.get("scenes") or []:
        dur = float(sc.get("dur", 0))
        a = assets_by_id.get(sc.get("asset") or "", {})
        cast_lbl = sc.get("character") or "B-roll / plate"
        if a.get("actor_id"):
            cast_lbl += f" ({a['actor_id']})"
        if sc.get("lip_sync"):
            cast_lbl += " [lip-sync]"
        s_mode = sc.get("speech_mode") or "vo"
        lines.append(
            f"| `{sc.get('id')}` | `{s_mode}` / `{sc.get('beat', '-')}` | `{cast_lbl}` | "
            f"`{cur:.1f}s - {cur + dur:.1f}s` | `{a.get('id', '-')}` | `{a.get('provider', '-')}` | "
            f"`{a.get('licence', '-')}` | {a.get('credit') or 'Procedural / N/A'} |"
        )
        cur += dur

    mus = spec.get("music") or {}
    vo = spec.get("vo") or {}
    lines += [
        "",
        "## 2. Voice-First Mix, Lip-Sync, Music Cues & SFX",
        "",
        f"- Voiceover & dialogue TTS: `{report.get('vo_method', vo.get('provider', 'kokoro'))}` | Forced aligner: `{report.get('vo_aligner', 'dtw')}`",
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
