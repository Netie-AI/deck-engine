"""Cover photos found online, free to use on a slide.

Sources: Wikimedia Commons (no key; only files marked CC0 or public domain are kept) and Pexels when
PEXELS_API_KEY is set (Pexels licence). Thumbnails and the chosen photo are downloaded by the studio
into the project folder, re-encoded as JPEG, and go into the deck as data: URIs, so the renderer still
makes no network request. Every photo keeps its licence and credit; the credit is printed on the
cover. The pack's own photo (hero.photo, a CC0 file shipped in assets/) needs no download.

Requests carry a generic client name and the search words, nothing about the user.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "DeckStudio/0.7 (https://netie.ai; contact@netie.ai) python-urllib"   # Wikimedia refuses files to clients without a contact (HTTP 403)
COMMONS = "https://commons.wikimedia.org/w/api.php"
PEXELS = "https://api.pexels.com/v1/search"
OPENVERSE = "https://api.openverse.org/v1/images/"
HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org", "images.pexels.com")
_SEEN_HOSTS: set[str] = set()
FREE = re.compile(r"^(CC0|Public domain|PD\b|PDM)", re.I)
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT = 25


class PhotoError(Exception):
    pass


def _get(url: str, headers: dict | None = None, limit: int = MAX_BYTES) -> bytes:
    last = None
    for attempt in range(3):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                blob = r.read(limit + 1)
            if len(blob) > limit:
                raise PhotoError("photo too large")
            return blob
        except PhotoError:
            raise
        except Exception as e:  # network, DNS, HTTP errors: retry, then the studio works without photos
            last = e
            if attempt < 2:
                time.sleep(0.4 * (2 ** attempt))
    raise PhotoError(f"photo search is offline ({type(last).__name__})") from None


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def search(query: str, n: int = 8) -> list[dict]:
    """Landscape photos for `query`, free licences only: [{id, title, thumb, full, page, credit, licence, provider, w, h}]."""
    q = re.sub(r"[^\w\s-]", " ", query or "").strip()[:80]
    if not q:
        return []
    out: list[dict] = []
    if os.environ.get("PEXELS_API_KEY"):
        try:
            out += _pexels(q, n)
        except PhotoError:
            pass
    if len(out) < n:
        got = []
        for attempt in range(3):
            try:
                got = _commons(q, n - len(out))
                if got:
                    break
            except PhotoError:
                got = []
            if attempt < 2:
                time.sleep(0.4 * (2 ** attempt))
        out += got
    if len(out) < n:
        got = []
        for attempt in range(3):
            try:
                got = _openverse(q, n - len(out))
                if got:
                    break
            except PhotoError:
                got = []
            if attempt < 2:
                time.sleep(0.4 * (2 ** attempt))
        out += got
    _remember(out)
    return out[:n]


def _commons(q: str, n: int) -> list[dict]:
    params = {"action": "query", "generator": "search", "gsrsearch": f"{q} filetype:bitmap", "gsrnamespace": "6",
              "gsrlimit": "50", "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": "480",
              "iiextmetadatafilter": "LicenseShortName|Artist", "format": "json"}
    d = json.loads(_get(COMMONS + "?" + urllib.parse.urlencode(params), limit=4_000_000))
    if d.get("error"):
        raise PhotoError(str((d.get("error") or {}).get("info") or "commons error"))
    pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = _strip((md.get("LicenseShortName") or {}).get("value", ""))
        w, h = ii.get("width") or 0, ii.get("height") or 0
        if not FREE.match(lic) or w < 1200 or w < h * 1.05:
            continue
        if not ii.get("url", "").startswith("https://upload.wikimedia.org/"):
            continue
        artist = _strip((md.get("Artist") or {}).get("value", ""))[:60] or "Wikimedia Commons"
        title = re.sub(r"^File:|\.(jpe?g|png|tiff?)$", "", p.get("title", ""), flags=re.I)[:90]
        out.append({"id": "wm-" + hashlib.sha1(ii["url"].encode()).hexdigest()[:12], "title": title,
                    "thumb": ii.get("thumburl") or ii["url"], "full": _sized(ii["url"], ii.get("thumburl"), w, 1920),
                    "page": ii.get("descriptionurl", ""), "credit": f"Photo: {artist}, {'CC0' if lic.upper().startswith('CC0') else 'public domain'}",
                    "licence": "CC0" if lic.upper().startswith("CC0") else "Public domain", "provider": "Wikimedia Commons",
                    "w": w, "h": h})
        if len(out) >= n:
            break
    return out


def _sized(url: str, thumb: str | None, w: int, want: int = 2400) -> str:
    """A `want` px rendition when the original is bigger (Commons thumbnails take /<n>px- in the name)."""
    if thumb and w > want and re.search(r"/\d+px-", thumb):
        return re.sub(r"/\d+px-", f"/{want}px-", thumb)
    return url


def _pexels(q: str, n: int) -> list[dict]:
    url = PEXELS + "?" + urllib.parse.urlencode({"query": q, "per_page": str(min(n * 2, 30)), "orientation": "landscape"})
    d = json.loads(_get(url, headers={"Authorization": os.environ["PEXELS_API_KEY"]}, limit=4_000_000))
    out = []
    for ph in d.get("photos") or []:
        src = ph.get("src") or {}
        if not str(src.get("large2x", "")).startswith("https://images.pexels.com/"):
            continue
        out.append({"id": f"px-{ph['id']}", "title": (ph.get("alt") or q)[:90], "thumb": src.get("medium") or src["large2x"],
                    "full": src["large2x"], "page": ph.get("url", ""), "credit": f"Photo: {ph.get('photographer', 'Pexels')}, Pexels",
                    "licence": "Pexels", "provider": "Pexels", "w": ph.get("width", 0), "h": ph.get("height", 0)})
        if len(out) >= n:
            break
    return out


def _remember(hits: list[dict]) -> None:
    for h in hits:
        for key in ("full", "thumb"):
            host = urllib.parse.urlparse(h.get(key) or "").hostname
            if host:
                _SEEN_HOSTS.add(host)


def _openverse(q: str, n: int) -> list[dict]:
    """A second free source: Openverse, CC0 and public-domain only."""
    url = OPENVERSE + "?" + urllib.parse.urlencode({"q": q, "license": "cc0,pdm", "page_size": str(min(max(n * 2, 8), 20))})
    d = json.loads(_get(url, limit=4_000_000))
    out = []
    for ph in d.get("results") or []:
        lic = str(ph.get("license") or "").lower()
        if lic not in ("cc0", "pdm", "cc0 1.0"):
            continue
        full = str(ph.get("url") or "")
        thumb = str(ph.get("thumbnail") or full)
        if not full.startswith("https://"):
            continue
        w, h = int(ph.get("width") or 0), int(ph.get("height") or 0)
        if w and h and (w < 800 or w < h):
            continue
        out.append({"id": "ov-" + str(ph.get("id") or hashlib.sha1(full.encode()).hexdigest()[:12]),
                    "title": (ph.get("title") or q)[:90], "thumb": thumb, "full": full,
                    "page": ph.get("foreign_landing_url") or "", "credit": f"Photo: {ph.get('creator') or 'Openverse'}, CC0",
                    "licence": "CC0", "provider": "Openverse", "w": w, "h": h})
        if len(out) >= n:
            break
    return out


def _host_ok(url: str) -> bool:
    u = urllib.parse.urlparse(url)
    return u.scheme == "https" and bool(u.hostname) and (u.hostname in HOSTS or u.hostname in _SEEN_HOSTS)


def save(url: str, out: Path, max_w: int = 2400) -> dict:
    """Download a photo from an allowed host, re-encode it as JPEG and say whether it is light or dark
    on its left half (where the cover text sits)."""
    if not _host_ok(url):
        raise PhotoError("photos come from Wikimedia Commons, Openverse or Pexels only")
    from PIL import Image, ImageStat
    blob = _get(url)
    try:
        im = Image.open(io.BytesIO(blob))
        im.load()
    except Exception:
        raise PhotoError("not an image") from None
    im = im.convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=84, optimize=True)
    left = im.crop((0, 0, im.width // 2, im.height)).convert("L")
    light = ImageStat.Stat(left).mean[0] / 255 > 0.58
    return {"w": im.width, "h": im.height, "tone": "light" if light else "dark"}


def data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def cover_image(path: Path, choice: dict) -> dict:
    """The cover slide's image block for a downloaded photo."""
    return {"src": data_uri(path), "licence": choice.get("licence") or "CC0", "credit": choice.get("credit", "")[:80],
            "tone": choice.get("tone") or "dark", "focus": "50% 45%", "alt": choice.get("title", "")[:80], "studio_photo": True}


def apply(spec: dict, choice: dict | None, photo_path: Path | None, pack_has_photo: bool) -> dict:
    """The spec to render, with the cover photo the user chose: the pack's own (meta.cover_photo),
    a downloaded one (the cover slide's image) or none. The stored spec never carries the photo."""
    import copy
    mode = (choice or {}).get("mode") or ("pack" if pack_has_photo else "none")
    s = copy.deepcopy(spec)
    s.get("meta", {}).pop("cover_photo", None)          # a re-render starts from no photo
    for sl in s.get("slides") or []:
        if isinstance(sl.get("image"), dict) and sl["image"].get("studio_photo"):
            sl.pop("image")
            if isinstance(sl.get("variant"), dict):
                sl["variant"].pop("cover", None)
    if mode == "none":
        return s
    if mode == "pack":
        if pack_has_photo:
            s.setdefault("meta", {})["cover_photo"] = True
        return s
    if mode == "chosen" and photo_path and photo_path.is_file():
        img = cover_image(photo_path, choice)
        for sl in s.get("slides") or []:
            if sl.get("layout") == "cover":
                sl["image"] = img
                var = sl.get("variant") if isinstance(sl.get("variant"), dict) else {}
                sl["variant"] = {**var, "cover": "wash" if img["tone"] == "light" else "full-bleed"}
                break
    return s
