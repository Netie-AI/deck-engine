"""Cover photos found online, free to use on a slide.

Sources (no extra key): Wikimedia Commons (CC0 / public domain) then Openverse (CC0, public
domain, CC-BY with credit). Pexels when PEXELS_API_KEY is set. DuckDuckGo and Bing image
search are not used (watermarked stock previews, or nothing). Stock-agency hosts are dropped.
A front-page deck only places a hit the model says matches the query. Downloads go through
connectors.fetch_public (private addresses refused). Files land in the project folder, never
the repo. On the Ascend company lane, search stays off unless the person opts in (web on the
plan card, a request that asks for photos, or DECK_STUDIO_PHOTOS=1). Non-Ascend
providers search by default. DECK_STUDIO_PHOTOS=0 turns search off.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

UA = "DeckStudio/0.7 (https://netie.ai; contact@netie.ai) python-urllib"   # Wikimedia refuses files to clients without a contact (HTTP 403)
COMMONS = "https://commons.wikimedia.org/w/api.php"
OPENVERSE = "https://api.openverse.org/v1/images/"
PEXELS = "https://api.pexels.com/v1/search"
HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org", "images.pexels.com",
         "api.openverse.org", "images.openverse.org")
STOCK = re.compile(
    r"shutterstock|gettyimages|istockphoto|\bistock\b|adobe\.stock|stock\.adobe|"
    r"alamy|dreamstime|123rf|depositphotos|fotolia|pond5|pixelsquid|"
    r"stockphoto|watermark", re.I)
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT = 25


class PhotoError(Exception):
    pass


def allowed(opt_in: bool = False) -> bool:
    """False on the Ascend company lane unless the person opted in to outbound search."""
    from . import provider
    if (provider.destination() == "ascend" or provider.which() == "ascend") and not opt_in and os.environ.get("DECK_STUDIO_PHOTOS", "0") != "1":
        return False
    return True


def _guard_host(url: str) -> None:
    from . import connectors as C
    u, host, port = C.parse_url(url, https_only=True)
    ips = C._resolve(host, port)
    if not ips or any(not C._ip(i).is_global or C._ip(i).is_multicast for i in ips):
        raise PhotoError(f"{host} is not a public address")


def _get(url: str, headers: dict | None = None, limit: int = MAX_BYTES) -> bytes:
    """Public https only (private addresses refused). Wikimedia needs this UA with a contact."""
    _guard_host(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            blob = r.read(limit + 1)
    except PhotoError:
        raise
    except Exception as e:  # network, DNS, HTTP errors: the studio works without photos
        raise PhotoError(f"photo search is offline ({type(e).__name__})") from None
    if len(blob) > limit:
        raise PhotoError("photo too large")
    return blob


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def _open_lic(raw: str) -> str | None:
    """CC0, public domain, or CC-BY (credit). Not NC, ND, SA, or unnamed stock."""
    s = re.sub(r"[_-]+", " ", (raw or "").strip())
    u = s.upper()
    if re.search(r"\bNC\b|NON.?COMMERCIAL|\bND\b|NO.?DERIV|\bSA\b", u):
        return None
    if re.match(r"^(CC0|PUBLIC DOMAIN|\bPD\b|PDM)\b", u) or s.lower() in ("cc0", "pdm", "pd", "publicdomain", "public domain"):
        return "CC0" if "CC0" in u or s.lower() == "cc0" else "Public domain"
    if re.match(r"^CC\s*BY\b", u) or s.lower() in ("by", "cc by", "ccby"):
        return "CC-BY"
    if s.lower() == "pexels":
        return "Pexels"
    return None


def _stock(it: dict) -> bool:
    """True for watermarked stock-agency previews (Shutterstock, Getty, Alamy, ...)."""
    blob = " ".join(str(it.get(k) or "") for k in ("full", "thumb", "page", "title", "credit", "provider"))
    return bool(STOCK.search(blob))


def _rank(items: list[dict]) -> list[dict]:
    """CC0 / public domain first, then CC-BY. Drops stock previews and closed licences."""
    out, seen = [], set()
    for it in items:
        if not isinstance(it, dict) or _stock(it):
            continue
        lic = _open_lic(it.get("licence") or "")
        if not lic:
            continue
        key = str(it.get("full") or it.get("id") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        it = {**it, "licence": lic}
        out.append(it)
    out.sort(key=lambda it: 0 if it["licence"] in ("CC0", "Public domain") else 1 if it["licence"] == "CC-BY" else 2)
    return out


def search(query: str, n: int = 8) -> list[dict]:
    """Landscape photos for `query`, openly licensed only: [{id, title, thumb, full, page, credit, licence, provider, w, h}]."""
    q = re.sub(r"[^\w\s-]", " ", query or "").strip()[:80]
    if not q:
        return []
    out: list[dict] = []
    try:
        out += _commons(q, n)
    except PhotoError:
        pass
    if len(out) < n:
        try:
            out += _openverse(q, n)
        except PhotoError:
            pass
    if len(out) < n and os.environ.get("PEXELS_API_KEY"):
        try:
            out += _pexels(q, n)
        except PhotoError:
            pass
    return _rank(out)[:n]


def pick(query: str, items: list[dict], ask=None) -> dict | None:
    """The photo the model says matches the query. None when none match, or when there is no model."""
    items = _rank(items)
    if not items or ask is None:
        return None
    lines = "\n".join(f"{i + 1}. {it.get('title') or ''} [{it.get('licence')}] ({it.get('page') or it.get('full')})"
                      for i, it in enumerate(items[:8]))
    try:
        got = ask("Pick the one photo that actually shows the query. JSON only. i=0 if none match.",
                  f"Query: {query}\nPhotos:\n{lines}\nJSON {{\"i\": 1}}  (0 = none of these)", "i")
        i = int(got.get("i") or 0)
    except Exception:
        return None
    if i < 1 or i > len(items):
        return None
    return items[i - 1]


def take(choice: dict) -> tuple[str, bytes, str]:
    """Download one search hit for a deck picture slot. Source URL stays in `about`."""
    if _stock(choice) or not _open_lic(choice.get("licence") or ""):
        raise PhotoError("not an openly licensed photo")
    url = choice.get("full") or ""
    if not str(url).startswith("https://"):
        raise PhotoError("photo host not allowed")
    blob = _get(url)
    page = str(choice.get("page") or url)
    credit = choice.get("credit") or choice.get("licence") or "CC0"
    about = f"{choice.get('title') or 'photo'}; {credit}; source {page}"
    return (choice.get("title") or "photo")[:80], blob, about


def _openverse(q: str, n: int) -> list[dict]:
    url = OPENVERSE + "?" + urllib.parse.urlencode({"q": q, "page_size": str(min(n * 3, 20)),
                                                     "license": "cc0,pdm,cc_by", "category": "photograph"})
    d = json.loads(_get(url, limit=4_000_000))
    out = []
    for it in d.get("results") or []:
        full = str(it.get("url") or "")
        if not full.startswith("https://"):
            continue
        lic = _open_lic(str(it.get("license") or it.get("license_url") or ""))
        if not lic:
            continue
        w, h = int(it.get("width") or 0), int(it.get("height") or 0)
        if w and h and w < h * 1.05:
            continue
        creator = str(it.get("creator") or "Openverse")[:60]
        title = str(it.get("title") or q)[:90]
        page = str(it.get("foreign_landing_url") or it.get("license_url") or full)
        hit = {"id": "ov-" + hashlib.sha1(full.encode()).hexdigest()[:12], "title": title,
               "thumb": str(it.get("thumbnail") or full), "full": full, "page": page,
               "credit": f"Photo: {creator}, {lic}", "licence": lic,
               "provider": "Openverse", "w": w, "h": h}
        if _stock(hit):
            continue
        out.append(hit)
        if len(out) >= n:
            break
    return out


def _commons(q: str, n: int) -> list[dict]:
    params = {"action": "query", "generator": "search", "gsrsearch": f"{q} filetype:bitmap", "gsrnamespace": "6",
              "gsrlimit": "50", "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": "480",
              "iiextmetadatafilter": "LicenseShortName|Artist", "format": "json"}
    d = json.loads(_get(COMMONS + "?" + urllib.parse.urlencode(params), limit=4_000_000))
    pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = _open_lic(_strip((md.get("LicenseShortName") or {}).get("value", "")))
        w, h = ii.get("width") or 0, ii.get("height") or 0
        if not lic or lic == "CC-BY" or w < 1200 or w < h * 1.05:
            continue
        if not ii.get("url", "").startswith("https://upload.wikimedia.org/"):
            continue
        artist = _strip((md.get("Artist") or {}).get("value", ""))[:60] or "Wikimedia Commons"
        title = re.sub(r"^File:|\.(jpe?g|png|tiff?)$", "", p.get("title", ""), flags=re.I)[:90]
        out.append({"id": "wm-" + hashlib.sha1(ii["url"].encode()).hexdigest()[:12], "title": title,
                    "thumb": ii.get("thumburl") or ii["url"], "full": _sized(ii["url"], ii.get("thumburl"), w, 1920),
                    "page": ii.get("descriptionurl", ""), "credit": f"Photo: {artist}, {lic}",
                    "licence": lic, "provider": "Wikimedia Commons",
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


def _host_ok(url: str) -> bool:
    u = urllib.parse.urlparse(url)
    return u.scheme == "https" and u.hostname in HOSTS


def save(url: str, out: Path, max_w: int = 2400) -> dict:
    """Download a photo from an allowed host, re-encode it as JPEG and say whether it is light or dark
    on its left half (where the cover text sits)."""
    if STOCK.search(url or "") or not _host_ok(url):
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
