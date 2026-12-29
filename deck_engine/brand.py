"""Company brand on top of a pack: logo, colours, fonts.

A pack is the visual language (density, title treatment, cards). A brand is whose deck it is:
`style.brand = {name, logo, logo_place, accent, accent2, font, font_ea}`. The brand recolours
the pack wherever the pack used its own accent, so a red house style becomes a blue house style
with the same structure. The logo is a real picture in the PPTX, and the brand colours and fonts
go into the PowerPoint theme, so PowerPoint's colour picker, Designer and Copilot stay on brand.

`extract(pptx_bytes)` reads a company template (.pptx/.potx) back into a brand: theme colours,
theme fonts and logo candidates from the master and layouts. Spec-side, nothing in the repo
carries a company logo (law 2); a logo arrives in the request.
"""
from __future__ import annotations

import base64
import io
import re
import zipfile
from pathlib import Path, PurePosixPath

from lxml import etree
from PIL import Image

from .util import contrast, image_ref, mix

PLACES = ("top-right", "footer", "none")
LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_MAX_SIDE = 4000
LOGO_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif", "WEBP": "image/webp", "BMP": "image/bmp"}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def validate(brand, path="style.brand") -> list[str]:
    if brand is None:
        return []
    if not isinstance(brand, dict):
        return [f"{path}: an object {{name, logo, logo_place, accent, accent2, font, font_ea}}"]
    errs = []
    for k in ("accent", "accent2"):
        v = brand.get(k)
        if v is not None and (not isinstance(v, str) or not HEX.match(v)):
            errs.append(f"{path}.{k}: colour must be #RRGGBB")
    if brand.get("logo_place") not in (None, *PLACES):
        errs.append(f"{path}.logo_place: one of {PLACES}")
    for k in ("name", "font", "font_ea"):
        v = brand.get(k)
        if v is not None and (not isinstance(v, str) or len(v) > 80 or re.search(r"[<>{};\"\\]", v)):
            errs.append(f"{path}.{k}: plain text, at most 80 characters")
    logo = brand.get("logo")
    if logo is not None and (not isinstance(logo, str) or not logo):
        errs.append(f"{path}.logo: a data:image/... URI or an asset file name")
    return errs


def load_logo(src: str, base_dir=None) -> dict:
    """Decode and check a logo. Returns {bytes, mime, w, h, data_uri}. Raises ValueError."""
    ref = image_ref(src, base_dir)
    if isinstance(ref, str):
        if not ref.startswith("data:image/"):
            raise ValueError("brand logo: send a data:image/... URI or an asset file name, not a URL")
        m = re.match(r"data:image/[\w.+-]+;base64,(.*)$", ref, re.S)
        if not m:
            raise ValueError("brand logo: the data URI must be base64")
        raw = base64.b64decode(m.group(1), validate=False)
    else:
        raw = ref.read_bytes()
    if len(raw) > LOGO_MAX_BYTES:
        raise ValueError(f"brand logo: {len(raw) // 1024} KB, the limit is {LOGO_MAX_BYTES // 1024} KB")
    try:
        im = Image.open(io.BytesIO(raw))
        im.verify()
        im = Image.open(io.BytesIO(raw))
    except Exception:
        raise ValueError("brand logo: not a readable image (PNG, JPEG, WebP, GIF or BMP)")
    if im.format not in LOGO_TYPES:
        raise ValueError(f"brand logo: {im.format} is not supported; use PNG or JPEG")
    w, h = im.size
    if not (0 < w <= LOGO_MAX_SIDE and 0 < h <= LOGO_MAX_SIDE):
        raise ValueError(f"brand logo: {w}x{h} px, at most {LOGO_MAX_SIDE} px a side")
    if im.format not in ("PNG", "JPEG"):  # PowerPoint takes PNG and JPEG everywhere; convert the rest once
        b = io.BytesIO()
        im.convert("RGBA").save(b, "PNG")
        raw, mime = b.getvalue(), "image/png"
    else:
        mime = LOGO_TYPES[im.format]
    return {"bytes": raw, "mime": mime, "w": w, "h": h,
            "data_uri": f"data:{mime};base64," + base64.b64encode(raw).decode()}


def logo_box(logo: dict, max_w: float, max_h: float) -> tuple[float, float]:
    """Width and height of the logo inside max_w x max_h, aspect kept."""
    k = min(max_w / logo["w"], max_h / logo["h"])
    return logo["w"] * k, logo["h"] * k


def ink_on(bg: str, light="#FFFFFF", dark="#1A1A1C") -> str:
    return light if contrast(light, bg) >= 4.5 or contrast(light, bg) >= contrast(dark, bg) else dark


def recolor(c: dict, hero: dict, brand: dict) -> None:
    """Swap the pack's accent (and second accent) for the brand's, everywhere the pack used them."""
    swaps = {}
    if brand.get("accent"):
        swaps[c["accent"].lower()] = brand["accent"]
    if brand.get("accent2") and isinstance(c.get("accent2"), str) and c["accent2"].startswith("#"):
        swaps[c["accent2"].lower()] = brand["accent2"]
    if not swaps:
        return
    soft_old = c.get("accent_soft")
    for k, v in list(c.items()):
        if isinstance(v, str) and v.lower() in swaps:
            c[k] = swaps[v.lower()]
    c["series"] = [swaps.get(x.lower(), x) for x in c.get("series", [])]  # fills keep the exact brand colours
    # roles drawn as text (title highlight, good/bad figures, labels) must read on the page: a light brand
    # colour such as a yellow keeps its hue and gets darker until it passes 4.5:1 against the paper
    for k in ("accent", "accent2", "good", "bad"):
        v = c.get(k)
        if isinstance(v, str) and v.startswith("#") and v.lower() in {x.lower() for x in swaps.values()}:
            c[k] = readable(v, c["paper"], c["ink"])
    if brand.get("accent"):
        a = brand["accent"]
        if brand.get("accent") not in c["series"]:
            c["series"] = [a] + c["series"]
        c["accent_soft"] = mix(a, c["paper"], 0.88)
        t = c.get("title_ink")            # titles set in a deep shade of the old accent follow the new one
        if isinstance(t, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", t) and max(rgb := [int(t[i:i + 2], 16) for i in (1, 3, 5)]) - min(rgb) > 60:
            c["title_ink"] = readable(mix(a, "#000000", 0.3), c["paper"], c["ink"], 7)
        c["accent_ink"] = ink_on(a)
        if hero.get("accent", "").lower() in swaps:
            hero["accent"] = swaps[hero["accent"].lower()]
        # a light hero gradient tinted with the old accent's soft colour takes the new one
        bg = hero.get("bg", "")
        if soft_old and isinstance(bg, str):
            tint = mix(a, "#FFFFFF", 0.86)
            hero["bg"] = re.sub(r"#F7E3E4|#FDF0F1", tint, bg, flags=re.I)


def readable(col: str, bg: str, ink: str, need: float = 4.5) -> str:
    """The same hue, darkened toward the ink colour just enough to read as text on bg."""
    if contrast(col, bg) >= need:
        return col
    for k in range(1, 21):
        c2 = mix(col, ink, k * 0.05)
        if contrast(c2, bg) >= need:
            return c2
    return ink


def apply_fonts(fonts: dict, brand: dict) -> dict:
    f = dict(fonts)
    latin, ea = brand.get("font"), brand.get("font_ea")
    for role in ("display", "body", "num"):
        stack = list(f.get(role) or f.get("body") or [])
        head = [x for x in (latin, ea) if x]
        if role == "num" and latin:
            head = [latin]
        f[role] = head + [x for x in stack if x not in head]
    if latin:
        f["office_latin"] = latin
        f.pop("office_display_latin", None)
    if ea:
        f["office_ea"] = ea
        f.pop("office_display_ea", None)
    return f


# ---------------------------------------------------------------- import a brand from a PowerPoint template

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, load_dtd=False)
MAX_PART = 8 * 1024 * 1024
MAX_TOTAL = 200 * 1024 * 1024


def _xml(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_PART:
        raise ValueError(f"template part {name} is too large")
    return etree.fromstring(z.read(name), PARSER)


def _rels(z, part):
    p = PurePosixPath(part)   # zip member names use "/" on every OS
    rel = (p.parent / "_rels" / (p.name + ".rels")).as_posix()
    if rel not in z.namelist():
        return {}
    out = {}
    for r in _xml(z, rel).findall("rel:Relationship", NS):
        if r.get("TargetMode") == "External":
            continue
        tgt = str((p.parent / r.get("Target")).as_posix())
        parts = []
        for seg in tgt.split("/"):  # normalise ../
            if seg == "..":
                if parts:
                    parts.pop()
            elif seg and seg != ".":
                parts.append(seg)
        out[r.get("Id")] = "/".join(parts)
    return out


def _color(el):
    if el is None:
        return None
    s = el.find("a:srgbClr", NS)
    if s is not None:
        return "#" + s.get("val", "").upper()
    s = el.find("a:sysClr", NS)
    if s is not None and s.get("lastClr"):
        return "#" + s.get("lastClr").upper()
    return None


def extract(data: bytes) -> dict:
    """Brand from a .pptx/.potx: theme colours, fonts, and logo candidates (pictures on the master
    and layouts, smallest-area first, as the logo is usually the small picture in a corner)."""
    if len(data) > 60 * 1024 * 1024:
        raise ValueError("template is larger than 60 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("not a PowerPoint file (.pptx or .potx)")
    with z:
        names = set(z.namelist())
        if sum(i.file_size for i in z.infolist()) > MAX_TOTAL:
            raise ValueError("template unpacks to more than 200 MB")
        themes = sorted(n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n))
        masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
        if not themes or not masters:
            raise ValueError("no slide master or theme found; is this a PowerPoint file?")
        mrels = _rels(z, masters[0])
        theme = next((t for t in mrels.values() if t.startswith("ppt/theme/")), themes[0])
        root = _xml(z, theme)
        scheme = root.find(".//a:clrScheme", NS)
        colors = {}
        if scheme is not None:
            for k in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"):
                v = _color(scheme.find(f"a:{k}", NS))
                if v:
                    colors[k] = v
        fonts = {}
        for role, tag in (("major", "a:majorFont"), ("minor", "a:minorFont")):
            f = root.find(f".//{tag}", NS)
            if f is not None:
                lat, ea = f.find("a:latin", NS), f.find("a:ea", NS)
                fonts[role] = {"latin": lat.get("typeface") if lat is not None else "", "ea": ea.get("typeface") if ea is not None else ""}
        # logo candidates: pictures placed on the master and its layouts
        cands, seen = [], set()
        parts = [masters[0]] + sorted(t for t in mrels.values() if t.startswith("ppt/slideLayouts/"))
        sw, sh = 12192000, 6858000
        pres = "ppt/presentation.xml"
        if pres in names:
            sz = _xml(z, pres).find("p:sldSz", NS)
            if sz is not None:
                sw, sh = int(sz.get("cx", sw)), int(sz.get("cy", sh))
        for part in parts[:30]:
            rels = _rels(z, part)
            for pic in _xml(z, part).iter("{%s}pic" % NS["p"]):
                blip = pic.find(".//a:blip", NS)
                off, ext = pic.find(".//a:xfrm/a:off", NS), pic.find(".//a:xfrm/a:ext", NS)
                if blip is None or off is None or ext is None:
                    continue
                media = rels.get(blip.get("{%s}embed" % NS["r"]))
                if not media or media in seen or media not in names:
                    continue
                w, h = int(ext.get("cx", 0)), int(ext.get("cy", 0))
                x, y = int(off.get("x", 0)), int(off.get("y", 0))
                area = (w * h) / (sw * sh) if sw and sh else 1
                if not (0 < area < 0.12):  # a full-bleed background is not a logo
                    continue
                corner = (x < sw * 0.25 or x + w > sw * 0.75) and (y < sh * 0.2 or y + h > sh * 0.8)
                try:
                    logo = load_logo("data:image/png;base64," + base64.b64encode(z.read(media)).decode())
                except ValueError:
                    continue
                seen.add(media)
                cands.append({"logo": logo["data_uri"], "w": logo["w"], "h": logo["h"], "where": part.split("/")[-1],
                              "corner": corner, "area": round(area, 4)})
        cands.sort(key=lambda c: (not c["corner"], c["area"]))
    accents = [colors[k] for k in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6") if k in colors]
    brand = {}
    if accents:
        brand["accent"] = accents[0]
    if len(accents) > 1:
        brand["accent2"] = accents[1]
    latin = (fonts.get("minor") or {}).get("latin") or (fonts.get("major") or {}).get("latin")
    ea = (fonts.get("minor") or {}).get("ea") or (fonts.get("major") or {}).get("ea")
    if latin and not latin.startswith("+"):
        brand["font"] = latin
    if ea and not ea.startswith("+"):
        brand["font_ea"] = ea
    if cands:
        brand["logo"] = cands[0]["logo"]
    notes = []
    if not cands:
        notes.append("no picture on the master or layouts looks like a logo; upload the logo file")
    if not accents:
        notes.append("the theme has no accent colours; pick them by hand")
    return {"brand": brand, "colors": colors, "fonts": fonts, "logos": cands[:6], "notes": notes}
