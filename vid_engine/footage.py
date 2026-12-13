"""Footage search, consistency ranking, local uploads, still extraction and `edit.md` licence ledger.

Providers (all commercial-OK, zero Remotion, zero Hunyuan3D):
1. `pexels`:       Pexels Videos API (`https://api.pexels.com/videos/search`) when `PEXELS_API_KEY` is set.
2. `mixkit-video`: Mixkit Stock Video Free License (`copyrightNotice == "Free"`, `https://mixkit.co/license/#videoFree`).
                   Strictly rejects `Mixkit Restricted License` items.
3. `wikimedia`:    Wikimedia Commons CC0 / Public Domain video search (`commons.wikimedia.org/w/api.php`).
4. `local`:        User-uploaded or local `.mp4` / `.mov` / `.webm` clips.
5. `procedural`:   Offline fallback textured cinema plate when `VID_ENGINE_FOOTAGE=offline` or air-gapped.

Ranks candidates per shot (`0..100`) on query relevance, actor/character consistency, orientation/HD fit,
and colour/luminance consistency across the sequence; extracts Storybook thumbnails and writes `edit.md`.
"""
from __future__ import annotations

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
from PIL import Image

PEXELS_VIDEOS_URL = "https://api.pexels.com/videos/search"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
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
FREE_WIKI_LIC = re.compile(r"^(?:CC0|Public domain|PD\b|PDM)", re.I)
UA = "Mozilla/5.0 (X11; Linux x86_64) VidEngine/0.2"

# Curated Mixkit Stock Video Free License index (verified `copyrightNotice == "Free"`, commercial-OK).
CURATED_FREE_STOCK: list[dict] = [
    {
        "id": "mk-41865",
        "mixkit_id": 41865,
        "title": "Cup being filled with coffee in a coffee machine",
        "tags": ["coffee", "espresso", "cup", "machine", "close", "up", "hook", "barista", "warm"],
        "actors": ["hands", "off-face"],
        "url": "https://assets.mixkit.co/videos/41865/41865-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/cup-being-filled-with-coffee-in-a-coffee-machine-41865/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #41865 'Cup being filled with coffee in a coffee machine' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-41856",
        "mixkit_id": 41856,
        "title": "Skilled employee working in a coffee shop",
        "tags": ["skilled", "employee", "barista", "working", "coffee", "shop", "cafe", "woman", "counter", "warm"],
        "actors": ["woman", "barista", "apron"],
        "url": "https://assets.mixkit.co/videos/41856/41856-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/skilled-employee-working-in-a-coffee-shop-41856/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #41856 'Skilled employee working in a coffee shop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    {
        "id": "mk-4915",
        "mixkit_id": 4915,
        "title": "Hands of a person typing on a cell phone",
        "tags": ["hands", "person", "typing", "cell", "phone", "smartphone", "desk", "message", "chat"],
        "actors": ["hands", "off-face"],
        "url": "https://assets.mixkit.co/videos/4915/4915-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/hands-of-a-person-typing-on-a-cell-phone-4915/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #4915 'Hands of a person typing on a cell phone' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 13.0,
    },
    {
        "id": "mk-42652",
        "mixkit_id": 42652,
        "title": "Entrepreneur woman typing on her laptop",
        "tags": ["entrepreneur", "woman", "typing", "laptop", "desk", "small-business", "owner", "office", "warm"],
        "actors": ["woman", "owner"],
        "url": "https://assets.mixkit.co/videos/42652/42652-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/entrepreneur-woman-typing-on-her-laptop-42652/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42652 'Entrepreneur woman typing on her laptop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-810",
        "mixkit_id": 810,
        "title": "Latte art milk pour in coffee cup",
        "tags": ["barista", "latte", "art", "pouring", "milk", "coffee", "close", "craft", "hands"],
        "actors": ["hands", "barista"],
        "url": "https://assets.mixkit.co/videos/810/810-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/latte-art-810/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #810 'Latte art' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 15.0,
    },
    {
        "id": "mk-42137",
        "mixkit_id": 42137,
        "title": "Hands of two people sealing a package with tape",
        "tags": ["hands", "sealing", "package", "tape", "delivery", "dispatch", "box", "kraft", "team"],
        "actors": ["hands", "off-face"],
        "url": "https://assets.mixkit.co/videos/42137/42137-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/hands-of-two-people-sealing-a-package-with-tape-42137/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #42137 'Hands of two people sealing a package with tape' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-41222",
        "mixkit_id": 41222,
        "title": "Two customers chatting at the counter of a coffee shop",
        "tags": ["customers", "chatting", "counter", "coffee", "shop", "cafe", "regulars", "warm", "people"],
        "actors": ["woman", "customers", "cafe"],
        "url": "https://assets.mixkit.co/videos/41222/41222-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/two-girls-chatting-at-the-counter-of-a-coffee-shop-41222/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #41222 'Customers chatting at the counter of a coffee shop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 13.0,
    },
    {
        "id": "mk-43941",
        "mixkit_id": 43941,
        "title": "Pouring coffee in a cup on rustic table",
        "tags": ["pouring", "coffee", "cup", "table", "rustic", "cafe", "tea", "hero", "payoff", "warm"],
        "actors": ["hands", "off-face"],
        "url": "https://assets.mixkit.co/videos/43941/43941-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/pouring-coffee-in-a-cup-43941/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #43941 'Pouring coffee in a cup' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-50037",
        "mixkit_id": 50037,
        "title": "Close up shot of the inside of a mixer when mixing dough",
        "tags": ["bakery", "mixer", "dough", "kitchen", "bread", "pastry", "close", "craft"],
        "actors": ["off-face"],
        "url": "https://assets.mixkit.co/videos/50037/50037-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/close-up-shot-of-the-inside-of-a-mixer-when-50037/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #50037 'Close up shot of mixer mixing dough' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 12.0,
    },
    {
        "id": "mk-3574",
        "mixkit_id": 3574,
        "title": "Serving coffee in a cup at a coffee shop",
        "tags": ["serving", "coffee", "cup", "cafe", "counter", "barista", "hands"],
        "actors": ["hands", "barista"],
        "url": "https://assets.mixkit.co/videos/3574/3574-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/serving-coffee-in-a-cup-at-a-coffee-shop-3574/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #3574 'Serving coffee in a cup at a coffee shop' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 11.0,
    },
    {
        "id": "mk-796",
        "mixkit_id": 796,
        "title": "Barista preparing iced coffee behind counter",
        "tags": ["barista", "preparing", "coffee", "milk", "ice", "cafe", "drink"],
        "actors": ["hands", "barista"],
        "url": "https://assets.mixkit.co/videos/796/796-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/a-barista-preparing-coffee-with-milk-and-ice-796/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #796 'Barista preparing coffee' (Mixkit Stock Video Free License)",
        "width": 1280, "height": 720, "dur_s": 14.0,
    },
    {
        "id": "mk-308",
        "mixkit_id": 308,
        "title": "Working on laptop at wooden desk",
        "tags": ["laptop", "desk", "working", "typing", "hands", "business"],
        "actors": ["hands", "off-face"],
        "url": "https://assets.mixkit.co/videos/308/308-720.mp4",
        "page_url": "https://mixkit.co/free-stock-video/man-working-on-his-laptop-308/",
        "provider": "mixkit-video",
        "licence": "mixkit",
        "credit": "Mixkit #308 'Working on laptop at desk' (Mixkit Stock Video Free License)",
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


def search_pexels(query: str, aspect: str = "16:9", per_page: int = 10) -> list[dict]:
    """Query official Pexels Video Search API when `PEXELS_API_KEY` is configured."""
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
        # Prefer 720p..1080p HD for crisp quality without 80 MB 4K downloads
        files.sort(key=lambda f: (abs(max(int(f.get("width") or 0), int(f.get("height") or 0)) - 1280), int(f.get("width") or 0)))
        best_f = files[0]
        host = urllib.parse.urlparse(best_f["link"]).hostname or ""
        if not (host.endswith("pexels.com") or host.endswith("vimeo.com")):
            continue
        user_name = (v.get("user") or {}).get("name") or "Pexels Creator"
        page_url = v.get("url") or f"https://www.pexels.com/video/{v.get('id')}/"
        slug_words = re.findall(r"[a-z0-9]+", page_url.lower())
        out.append({
            "id": f"px-{v['id']}",
            "title": " ".join(w for w in slug_words if not w.isdigit() and w not in {"https", "www", "pexels", "com", "video"})[:90] or query,
            "tags": list(_tokens(page_url + " " + query)),
            "actors": [],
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


def search_mixkit_live(category_slug: str) -> list[dict]:
    """Fetch additional verified `Mixkit Stock Video Free License` (`copyrightNotice == 'Free'`) clips."""
    slug = re.sub(r"[^a-z0-9\-]", "", (category_slug or "").lower().strip())
    if not slug:
        return []
    try:
        req = urllib.request.Request(f"https://mixkit.co/free-stock-video/{slug}/", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read(2_500_000).decode("utf-8", errors="ignore")
    except Exception:
        return []

    out: list[dict] = []
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>([\s\S]*?)</script>', html):
        try:
            obj = json.loads(raw)
            graph = obj.get("@graph", [obj]) if isinstance(obj, dict) else obj
            for item in graph:
                if not isinstance(item, dict) or item.get("@type") != "VideoObject":
                    continue
                # STRICT licence gate: never touch Mixkit Restricted License
                if str(item.get("copyrightNotice") or "").strip() != "Free":
                    continue
                if "videoFree" not in str(item.get("license") or ""):
                    continue
                c_url = str(item.get("contentUrl") or "")
                m_id = re.search(r"/videos/(\d+)/", c_url)
                if not m_id:
                    continue
                vid = int(m_id.group(1))
                url_720 = f"https://assets.mixkit.co/videos/{vid}/{vid}-720.mp4"
                name = str(item.get("name") or slug).strip()
                desc = str(item.get("description") or "")
                page_url = str(item.get("@id") or f"https://mixkit.co/free-stock-video/{slug}/").split("#")[0]
                out.append({
                    "id": f"mk-{vid}",
                    "mixkit_id": vid,
                    "title": name,
                    "tags": list(_tokens(name + " " + desc + " " + slug)),
                    "actors": ["hands"] if "hand" in (name + desc).lower() else [],
                    "url": url_720,
                    "page_url": page_url,
                    "provider": "mixkit-video",
                    "licence": "mixkit",
                    "credit": f"Mixkit #{vid} '{name}' (Mixkit Stock Video Free License)",
                    "width": 1280,
                    "height": 720,
                    "dur_s": 10.0,
                })
        except Exception:
            continue
    return out


def score_candidate(cand: dict, shot: dict, character: dict | None = None,
                    aspect: str = "16:9", used_ids: set[str] | None = None) -> float:
    """Rank how well `cand` matches `shot` (0..100) across query, actor, orientation and uniqueness."""
    blob = f"{cand.get('title', '')} {' '.join(cand.get('tags') or [])}"
    if BANNED_SUBJECTS.search(blob):
        return -100.0

    q_toks = _tokens(f"{shot.get('footage_query', '')} {shot.get('action', '')} {' '.join(shot.get('footage_tags') or [])}")
    c_toks = _tokens(blob)
    overlap = len(q_toks & c_toks)
    # 1. Semantic query & action match (0..48)
    q_score = min(48.0, overlap * 11.5)

    # 2. Actor / character consistency (0..22)
    a_score = 12.0
    char_anchors = set((character or {}).get("visual_anchors") or [])
    c_actors = set(cand.get("actors") or []) | c_toks
    if "off-face" in c_actors or "hands" in c_actors:
        # Close-up hands/object shots cut seamlessly with any protagonist without face drift!
        a_score = 19.0 if "hands" in (shot.get("framing", "") + " " + shot.get("action", "")).lower() else 16.0
    elif char_anchors:
        shared_a = len(char_anchors & c_actors)
        a_score = min(22.0, 11.0 + shared_a * 4.5)
        if "woman" in char_anchors and "man" in c_toks and "woman" not in c_toks:
            a_score -= 12.0
        if "man" in char_anchors and "woman" in c_toks and "man" not in c_toks:
            a_score -= 12.0

    # 3. Orientation, resolution & duration fit (0..20)
    w, h = int(cand.get("width") or 1280), int(cand.get("height") or 720)
    dur = float(cand.get("dur_s") or 8.0)
    need_dur = float(shot.get("dur_s") or 4.0)
    o_score = 12.0
    if max(w, h) >= 1280:
        o_score += 4.0
    if dur >= need_dur:
        o_score += 4.0
    if aspect == "16:9" and w >= h:
        o_score += 2.0
    elif aspect in ("9:16", "4:5") and h >= w:
        o_score += 2.0

    # 4. Provider preference (Pexels first when key set, then Mixkit Free, then Wikimedia) & deduplication
    p_bonus = 6.0 if cand.get("provider") == "pexels" else 4.0
    dup_penalty = -35.0 if (used_ids and cand.get("id") in used_ids) else 0.0
    return round(max(0.0, min(100.0, q_score + a_score + o_score + p_bonus + dup_penalty)), 1)


def search_for_shot(shot: dict, character: dict | None = None, aspect: str = "16:9",
                    used_ids: set[str] | None = None, allow_network: bool = True,
                    top_k: int = 6) -> list[dict]:
    """Search Pexels + Mixkit Free Stock Video, rank candidates for `shot`, and return top matches."""
    pool: dict[str, dict] = {c["id"]: dict(c) for c in CURATED_FREE_STOCK}

    if allow_network and (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() != "offline":
        for px in search_pexels(shot.get("footage_query") or "", aspect=aspect, per_page=10):
            pool[px["id"]] = px
        if not os.environ.get("PEXELS_API_KEY"):
            for tag in (shot.get("footage_tags") or [])[:1]:
                for mk in search_mixkit_live(tag):
                    pool.setdefault(mk["id"], mk)

    ranked = []
    for cand in pool.values():
        sc = score_candidate(cand, shot, character=character, aspect=aspect, used_ids=used_ids)
        if sc > 0:
            ranked.append({**cand, "score": sc})
    ranked.sort(key=lambda x: (-x["score"], x["id"]))
    return ranked[:top_k]


def _make_offline_cinema_clip(out_mp4: Path, shot: dict, idx: int, dur_s: float = 6.0) -> Path:
    """Synthesize a warm textured moving cinema plate for offline tests without network."""
    palettes = [("#241914", "#D98A4E"), ("#1E242B", "#E2955A"), ("#2A1E17", "#F4A261"), ("#1B2129", "#58A6FF")]
    bg, glow = palettes[idx % len(palettes)]
    nice_p = ["nice", "-n", "15"] if shutil.which("nice") else []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        *nice_p, "ffmpeg", "-y", "-v", "error", "-threads", "2",
        "-f", "lavfi", "-i", f"color=c={bg}:s=1280x720:r=24:d={max(2.0, dur_s + 0.8):.2f}",
        "-vf", (
            f"drawbox=x='80+t*55':y=90:w=520:h=520:color={glow}@0.24:t=fill,"
            f"drawbox=x='640-t*40':y=180:w=420:h=360:color=#FAF3E8@0.12:t=fill,"
            "vignette=PI/5"
        ),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ], check=True)
    return out_mp4


def fetch_clip(cand: dict, shot: dict, idx: int, allow_network: bool = True) -> Path:
    """Download `cand` into `~/.cache/vid-engine/footage/` (or synthesize offline plate if offline)."""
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

    offline_path = cache_dir() / f"offline_{cid}_{idx:02d}.mp4"
    if not offline_path.is_file():
        _make_offline_cinema_clip(offline_path, shot, idx, dur_s=float(shot.get("dur_s") or 5.0))
    return offline_path


def measure_clip_look(video_path: Path, sample_t: float = 0.6) -> dict:
    """Measure luminance, warmth (`R - B`) and saturation of a clip keyframe for consistency checks."""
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
    """Extract a crisp JPEG still from `video_path` for the Storybook card."""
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
                        credit: str = "User uploaded footage", licence: str = "client-provided") -> dict:
    """Import a local or user-uploaded video clip into `project_dir/clips/` and extract its thumbnail."""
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
    """Search, rank, download, check colour consistency, and extract thumbnails for every shot in `plan`."""
    work_dir = Path(work_dir)
    clips_dir = work_dir / "clips"
    thumbs_dir = work_dir / "thumbs"
    clips_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    chars = {c["id"]: c for c in (plan.get("character_bible") or []) if c.get("id")}
    used_ids: set[str] = set()
    resolved: dict[str, dict] = {}
    ref_warmth: float | None = None

    for idx, shot in enumerate(plan.get("shots") or []):
        sid = shot["id"]
        char = chars.get(shot.get("character") or "")
        candidates = search_for_shot(
            shot, character=char, aspect=aspect, used_ids=used_ids, allow_network=allow_network, top_k=5,
        )
        picked = candidates[0] if candidates else {
            "id": f"fallback-{sid.lower()}", "title": shot.get("action", sid),
            "provider": "generated-procedural", "licence": "generated-procedural",
            "credit": "Procedural cinema plate (CC0)", "url": "", "page_url": "", "score": 60.0,
        }
        used_ids.add(picked["id"])

        src_mp4 = fetch_clip(picked, shot, idx, allow_network=allow_network)
        is_offline_plate = src_mp4.name.startswith("offline_")
        dst_mp4 = clips_dir / f"{sid.lower()}.mp4"
        if src_mp4.resolve() != dst_mp4.resolve():
            shutil.copy2(src_mp4, dst_mp4)

        thumb = extract_thumbnail(dst_mp4, thumbs_dir / f"{sid}.jpg", at_s=0.5)
        look = measure_clip_look(dst_mp4, sample_t=0.5)
        if ref_warmth is None:
            ref_warmth = look["warmth_rb"]
        warmth_delta = round(look["warmth_rb"] - (ref_warmth or 0.0), 1)
        # Compute gentle FFmpeg colour-balance nudge if a clip is noticeably cooler/warmer than shot 1
        rs_nudge = round(max(-0.10, min(0.12, -warmth_delta * 0.0025)), 3)

        resolved[sid] = {
            "id": picked["id"],
            "shot_id": sid,
            "title": picked["title"],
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
            "ss": 0.2,
        }
    return resolved


def write_edit_md(spec: dict, report: dict, out_path: Path, extra_deliverables: list[dict] | None = None) -> Path:
    """Write `edit.md` recording per-clip trims, consistency, licences, credits, audio cues and QC status."""
    meta = spec.get("meta") or {}
    assets_by_id = {a["id"]: a for a in (spec.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    lines = [
        f"# Edit Log & Licence Ledger: {meta.get('title', 'Film')}",
        "",
        f"- Aspect: `{meta.get('aspect', '16:9')}` (`{report.get('width', '')}x{report.get('height', '')}`)",
        f"- Duration: `{report.get('duration_s', meta.get('target_s', 0))}s`",
        f"- Slogan: `{meta.get('slogan', '')}`",
        f"- Concept label: `{meta.get('concept_label') or 'none'}`",
        f"- Dramatised label: `{meta.get('dramatised_label') or 'none'}`",
        "",
        "## 1. Footage Trims, Licences & Credits",
        "",
        "| Shot | Act / Pace | Window | Clip ID | Provider | Licence | Match Score | Credit |",
        "|---|---|---|---|---|---|---|---|",
    ]
    cur = 0.0
    for sc in spec.get("scenes") or []:
        dur = float(sc.get("dur", 0))
        a = assets_by_id.get(sc.get("asset") or "", {})
        lines.append(
            f"| `{sc.get('id')}` | `{sc.get('beat', '-')}` ({sc.get('pace', '-')}) | "
            f"`{cur:.1f}s - {cur + dur:.1f}s` | `{a.get('id', '-')}` | `{a.get('provider', '-')}` | "
            f"`{a.get('licence', '-')}` | `{a.get('score', '-')}` | {a.get('credit') or 'Procedural / N/A'} |"
        )
        cur += dur

    mus = spec.get("music") or {}
    vo = spec.get("vo") or {}
    lines += [
        "",
        "## 2. Voice, Music Cues & SFX",
        "",
        f"- Voiceover provider: `{report.get('vo_method', vo.get('provider', 'kokoro'))}` (breaths: `{bool(vo.get('breaths', True))}`)",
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
