"""Pictures in the editor (docs/EDITORS.md, "Pictures"): the original stays, a version is the list of what was done to it.

    {"v": 1, "w", "h": size of the picture as it is meant to be seen, "flip", "turn" (quarters, clockwise), "angle" (straightened, degrees),
     "crop": [x, y, w, h], "long": longest side of the result (0: as it is), "adj": {...}, "look": "none", "layers": [...]}

Crop and layers stand in the frame of the picture after mirror, turn and straightening, in its pixels, so cutting never moves a layer.
image_draw.py draws the list, image_out.py writes files from it, image_ai.py turns a wish into steps, static/edit/image.js is the page."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import secrets
import warnings
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from fastapi import Body, HTTPException, Request
from fastapi.responses import FileResponse, Response
from PIL import Image, UnidentifiedImageError

from . import EditError, kind
from . import image_draw as D
from . import path as path_of

EXTS = ["png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff"]
READS = ["PNG", "JPEG", "WEBP", "BMP", "GIF", "TIFF"]            # nothing else is tried, whatever the ending says (no PSD, EPS, PDF); MPO of a phone comes in as JPEG
try:                                                                     # pictures of an iPhone
    import pillow_heif
    pillow_heif.register_heif_opener()
    EXTS += ["heic", "heif"]
    READS.append("HEIF")
except Exception:                                                        # not on this computer: that kind of file is then not offered
    pass
MOST_PIXELS, MOST_SIDE, MOST_BYTES, MOST_LAYERS, PIC_SIDE = 80_000_000, 20_000, 80 * 1024 * 1024, 200, 4000
SRC, LID = re.compile(r"^[0-9a-f]{20}\.(png|jpg)$"), re.compile(r"^[a-z0-9]{4,12}$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
RATIOS = {"16:9": 16 / 9, "4:3": 4 / 3, "1:1": 1.0, "3:4": 3 / 4, "9:16": 9 / 16, "A4": 210 / 297, "A4-wide": 297 / 210}
NAMES = {"text": ("文字", "text"), "box": ("方框", "a box"), "circle": ("圆圈", "a circle"), "arrow": ("箭头", "an arrow"), "line": ("直线", "a line"), "bracket": ("括号", "a bracket"),
         "num": ("序号", "a number"), "shine": ("荧光笔", "a highlight"), "hide": ("遮挡", "a cover"), "pic": ("图片", "a picture"), "tone": ("局部亮度", "light for one part")}
LOOK_NAMES = {"none": ("原样", "As it is"), "clear": ("清楚", "Clear"), "bright": ("明亮", "Bright"), "calm": ("柔和", "Soft"), "vivid": ("鲜明", "Vivid"), "warm": ("暖色", "Warm"),
              "cold": ("冷色", "Cool"), "grey": ("黑白", "Black and white"), "paper": ("文件变白", "White paper")}


# ---------------------------------------------------------------- reading a picture

def guard(blob: bytes | Path) -> Image.Image:
    """Look at the head of the file before anything is unpacked: a small file can hold a picture of billions of pixels."""
    if (len(blob) if isinstance(blob, bytes) else blob.stat().st_size) > MOST_BYTES:
        raise EditError("图片超过 80 MB，太大了，请先存成小一点的 | The picture is larger than 80 MB: save a smaller one first")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(blob) if isinstance(blob, bytes) else blob, formats=READS)
    except Image.DecompressionBombError:
        raise EditError("这张图的像素太多，打开会占满内存，所以没有打开 | This picture has too many pixels and would fill the memory, so it was not opened") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise EditError("这不是能读的图片，或者文件坏了 | This is not a picture that can be read, or the file is damaged") from None
    w, h = im.size
    if w * h > MOST_PIXELS or max(w, h) > MOST_SIDE:
        raise EditError(f"图片是 {w} × {h} 像素，最多能打开 8000 万像素、边长 {MOST_SIDE} | The picture has {w} x {h} pixels. The most is 80 million, {MOST_SIDE} on one side")
    return im


def load(blob: bytes | Path) -> Image.Image:
    with guard(blob) as im:
        try:
            return D.upright(im)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            raise EditError("图片只有一部分，文件可能没有传完 | Only a part of the picture is there. The file may be cut off") from None


def first(d: Path) -> Path:
    return next(f for f in sorted(d.glob("v0000.*")))


HELD: OrderedDict[str, Image.Image] = OrderedDict()                 # the last originals, unpacked: a second look or a second format does not read them again


def base(d: Path) -> Image.Image:
    with D.LOCK:
        if (k := str(d)) not in HELD:
            HELD[k] = load(first(d))
            while len(HELD) > 1 and (len(HELD) > 3 or sum(i.width * i.height for i in HELD.values()) > 40e6):
                HELD.popitem(last=False)
        HELD.move_to_end(k)
        return HELD[k]


def pics(d: Path):
    """The second pictures of an edit, read once per drawing."""
    seen: dict[str, Image.Image] = {}

    def get(src: str) -> Image.Image:
        if src not in seen:
            with Image.open(d / "pics" / src) as im:
                seen[src] = im.convert("RGBA")
        return seen[src]
    return get


def keep_pic(d: Path, blob: bytes) -> dict:
    """A second picture, stored without anything the camera wrote into it."""
    im = load(blob)
    if max(im.size) > PIC_SIDE:
        im.thumbnail((PIC_SIDE, PIC_SIDE), Image.Resampling.LANCZOS)
    b, ext = io.BytesIO(), "jpg" if im.mode == "RGB" and blob[:2] == b"\xff\xd8" else "png"
    im.save(b, "JPEG" if ext == "jpg" else "PNG", **({"quality": 94, "subsampling": 0} if ext == "jpg" else {"compress_level": 3}))
    name = f"{hashlib.sha256(b.getvalue()).hexdigest()[:20]}.{ext}"
    (d / "pics").mkdir(exist_ok=True)
    (d / "pics" / name).write_bytes(b.getvalue())
    return {"src": name, "w": im.width, "h": im.height}


# ---------------------------------------------------------------- the list

def fresh(w: int, h: int) -> dict:
    return {"v": 1, "w": w, "h": h, "flip": False, "turn": 0, "angle": 0, "crop": [0, 0, w, h], "long": 0, "adj": {}, "look": "none", "layers": []}


def read(path: Path) -> dict:
    """The list of a version; for the original an empty one."""
    if path.suffix == ".json":
        return json.loads(path.read_text("utf-8"))
    return fresh(*facts(path)["size"])


@lru_cache(64)
def facts(f: Path) -> dict:
    """Size, kind and what the camera wrote into an original (only whether, never where). Kept: a PNG has to be unpacked to its end for it."""
    with guard(f) as im:
        e, (w, h) = im.getexif(), im.size
        place, camera = bool(e.get_ifd(0x8825)), bool(e.get(271) or e.get(272) or e.get(306) or e.get_ifd(0x8769))
        return {"size": (h, w) if e.get(274) in (5, 6, 7, 8) else (w, h), "place": place, "camera": camera, "format": im.format, "bytes": f.stat().st_size,
                "noted": place or camera or bool({"exif", "xmp", "comment", "photoshop", "XML:com.adobe.xmp", "Comment"} & set(im.info))}


def _num(v, lo, hi, what="") -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise EditError(f"这个数字用不了：{what or v} | This number cannot be used: {what or v}")
    return round(min(hi, max(lo, float(v))), 3)


def _color(v, may_be_empty=False) -> str:
    if not v and may_be_empty:
        return ""
    if not isinstance(v, str) or not COLOR.match(v):
        raise EditError("颜色要写成 #RRGGBB | A colour is written as #RRGGBB")
    return v.upper()


def _adj(v) -> dict:
    return {k: x for k in D.ADJ if (x := round(_num((v or {}).get(k) or 0, -100, 100, k)))}


def _angle(v) -> float:
    return round((_num(v, -1e6, 1e6, "rot") + 180) % 360 - 180, 3)


def layer(q: dict, s: dict, d: Path | None = None) -> dict:
    """Any layer that comes from outside, made whole: known fields only, every number inside its range."""
    k, far, big = q.get("kind"), 4 * max(s["w"], s["h"]), 4 * max(s["w"], s["h"])
    if k not in NAMES:
        raise EditError("没有这种东西可以加 | There is no such thing to add")
    lid = q.get("id") if isinstance(q.get("id"), str) and LID.match(q["id"]) else secrets.token_hex(4)
    r = {"id": lid, "kind": k}
    place = lambda *n: r.update({a: _num(q.get(a), -far, far, a) for a in n})
    if k in ("arrow", "line"):
        place("x1", "y1", "x2", "y2")
    else:
        place("x", "y")
    if k in ("box", "circle", "bracket", "shine", "hide", "pic", "tone"):
        r |= {"w": _num(q.get("w"), 1, big, "w"), "h": _num(q.get("h"), 1, big, "h"), "rot": _angle(q.get("rot") or 0)}
    if k in ("box", "circle", "bracket", "arrow", "line"):
        r["width"] = _num(q.get("width") or 4, .5, big / 8, "width")
    if k in ("text", "box", "circle", "bracket", "arrow", "line", "num", "shine", "hide"):
        r["color"] = _color(q.get("color") or ("#FFE24A" if k == "shine" else "#1F1C18" if k == "hide" else "#C8102E"))
    if k in ("box", "circle"):
        r["fill"] = bool(q.get("fill"))
    if k == "bracket":
        r["side"] = q.get("side") if q.get("side") in ("left", "right", "top", "bottom") else "left"
    if k == "num":
        r |= {"n": int(_num(q.get("n") or 1, 0, 999, "n")), "r": _num(q.get("r") or 20, 3, big / 4, "r")}
    if k == "hide":
        r |= {"how": q.get("how") if q.get("how") in ("mosaic", "blur", "cover") else "mosaic", "seed": int(_num(q.get("seed") if q.get("seed") is not None else secrets.randbelow(100000), 0, 99999))}
    if k == "tone":
        r |= {"out": bool(q.get("out")), "adj": {a: v for a, v in _adj(q.get("adj")).items() if a != "sharp"}}
    if k == "pic":
        if not isinstance(q.get("src"), str) or not SRC.match(q["src"]) or d is not None and not (d / "pics" / q["src"]).is_file():
            raise EditError("这张图没有传上来，请再放一次 | That picture did not arrive. Please add it again")
        r |= {"src": q["src"], "share": _num(q.get("share") if q.get("share") is not None else 1, .05, 1, "share")}
    if k == "text":
        t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(q.get("text") or "").replace("\r\n", "\n").replace("\t", "  "))[:2000]
        if not t.strip():
            raise EditError("先写几个字 | Write something first")
        r |= {"text": t, "size": _num(q.get("size") or 32, 4, 4000, "size"), "w": _num(q.get("w") or 0, 0, big, "w"), "rot": _angle(q.get("rot") or 0), "font": q.get("font") if q.get("font") in D.FONTS else "hei",
              "bold": bool(q.get("bold")), "align": q.get("align") if q.get("align") in ("left", "center", "right") else "left", "back": _color(q.get("back"), True), "edge": _color(q.get("edge"), True)}
        if r["w"]:
            r["w"] = max(r["w"], r["size"] * 2)
    return r


def _held(s: dict, crop, slack: float = .5) -> bool:
    """Is every corner of the cut inside the picture?"""
    m = D.inv(D.frame_of(s["w"], s["h"], s["flip"], s["turn"], s["angle"]))
    x, y, w, h = crop
    return all(-slack <= a <= s["w"] + slack and -slack <= b <= s["h"] + slack for a, b in (D.at(m, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))))


def fit_crop(s: dict, crop) -> list[float]:
    """The cut, made smaller round its middle until no empty corner is left; whole pixels when the picture is not straightened."""
    x, y, w, h = crop
    W, H = D.stage_size(s["w"], s["h"], s["turn"])
    if not s["angle"]:
        w, h = min(W, max(1, round(w))), min(H, max(1, round(h)))
        return [min(W - w, max(0, round(x))), min(H - h, max(0, round(y))), w, h]
    if not _held(s, crop):
        cx, cy = x + w / 2, y + h / 2
        if not _held(s, (cx, cy, 0, 0)):
            cx, cy = W / 2, H / 2
        lo, hi = 0.0, 1.0
        for _ in range(24):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if _held(s, (cx - w * k / 2, cy - h * k / 2, w * k, h * k)) else (lo, k)
        x, y, w, h = cx - w * lo / 2, cy - h * lo / 2, w * lo, h * lo
    return [round(v, 2) for v in (x, y, max(1, w), max(1, h))]


def moved(q: dict, m) -> dict:
    """A layer after the frame changed by m (a turn, maybe mirrored): it stays on the thing it marks. Words, numbers and pictures stay upright."""
    r = dict(q)
    if q["kind"] in ("arrow", "line"):
        (r["x1"], r["y1"]), (r["x2"], r["y2"]) = D.at(m, q["x1"], q["y1"]), D.at(m, q["x2"], q["y2"])
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()}
    if q["kind"] == "num":
        r["x"], r["y"] = (round(v, 3) for v in D.at(m, q["x"], q["y"]))
        return r
    x, y, w, h = D.box_of(q)
    cx, cy = D.at(m, x + w / 2, y + h / 2)
    if q["kind"] not in ("text", "pic"):
        a = math.radians(q.get("rot") or 0)
        mirror = m[0] * m[4] - m[1] * m[3] < 0
        rot = math.degrees(math.atan2(m[3] * math.cos(a) + m[4] * math.sin(a), m[0] * math.cos(a) + m[1] * math.sin(a)))
        turns = round(rot / 90)
        rot -= 90 * turns
        if turns % 2:
            w, h = h, w
        if q["kind"] == "bracket":
            ring = ["top", "right", "bottom", "left"]                    # a mirrored frame keeps the direction of its x axis and turns its y axis round
            i = ring.index(q["side"])
            r["side"] = ring[((2 - i) % 4 if mirror and i % 2 == 0 else i) + turns & 3]
        r |= {"w": round(w, 3), "h": round(h, 3), "rot": round(rot, 3)}
    r["x"], r["y"] = round(cx - w / 2, 3), round(cy - h / 2, 3)
    return r


def _frame(s: dict, flip: bool, turn: int, angle: float, crop=None) -> None:
    """Another mirror, turn or angle: the cut and every layer go with the picture."""
    old = D.frame_of(s["w"], s["h"], s["flip"], s["turn"], s["angle"])
    was = s["crop"]
    s |= {"flip": bool(flip), "turn": int(turn) % 4, "angle": round(_num(angle, -45, 45, "angle"), 2)}
    m = D.mul(D.frame_of(s["w"], s["h"], s["flip"], s["turn"], s["angle"]), D.inv(old))
    if crop is None:
        x, y, w, h = was
        cx, cy = D.at(m, x + w / 2, y + h / 2)
        if abs(m[0]) < abs(m[1]):
            w, h = h, w
        crop = [cx - w / 2, cy - h / 2, w, h]
    s["crop"] = fit_crop(s, crop)
    if any(abs(a - b) > 1e-9 for a, b in zip(m, (1, 0, 0, 0, 1, 0))):
        s["layers"] = [moved(q, m) for q in s["layers"]]


def ratio_crop(s: dict, ratio: float) -> list[float]:
    """The largest cut of this shape inside the present one, round its middle."""
    x, y, w, h = s["crop"]
    a, b = (w, w / ratio) if w / h < ratio else (h * ratio, h)
    return [x + (w - a) / 2, y + (h - b) / 2, a, b]


def _pick(s: dict, ids) -> list[dict]:
    got = [q for q in s["layers"] if q["id"] in (ids or [])]
    if not got:
        raise EditError("这个东西已经不在图上了 | That is no longer on the picture")
    return got


def _named(qs: list[dict]) -> tuple[str, str]:
    kinds = list(dict.fromkeys(q["kind"] for q in qs))
    if len(qs) == 1 and kinds == ["text"]:
        t = qs[0]["text"].replace("\n", " ")
        t = t[:12] + ("..." if len(t) > 12 else "")
        return f"文字“{t}”", f'the text "{t}"'
    return NAMES[kinds[0]] if len(qs) == 1 else (f"{len(qs)} 个东西", f"{len(qs)} things")


def change(s: dict, x: dict, d: Path | None = None) -> str:
    """One step on the list s (changed in place). Returns the line for the history."""
    do = x.get("do")
    if do == "many":
        said = [change(s, y, d) for y in (x.get("steps") or [])[:100]]
        if not said:
            raise EditError("没有要改的 | Nothing to change")
        return str(x.get("say") or "")[:120] or (said[0] if len(said) == 1 else f"{said[0].split(' | ')[0]}等 {len(said)} 处 | {said[0].split(' | ')[1]} and {len(said) - 1} more")
    if do == "frame":
        crop = [_num(v, -1e6, 1e6, "crop") for v in x["crop"]] if isinstance(x.get("crop"), list) and len(x["crop"]) == 4 else None
        _frame(s, x.get("flip"), _num(x.get("turn") or 0, 0, 3, "turn"), x.get("angle") or 0, crop)
        w, h = D.out_size(s)
        return f"裁剪和旋转，现在 {w} × {h} | Cut and turned, now {w} x {h}"
    if do == "crop":
        box = [_num(v, -1e6, 1e6, "box") for v in x["box"]] if isinstance(x.get("box"), list) and len(x["box"]) == 4 else ratio_crop(s, RATIOS[x["ratio"]]) if x.get("ratio") in RATIOS else None
        if not box:
            raise EditError("不知道要裁成什么样 | It is not clear how to cut")
        s["crop"] = fit_crop(s, box)
        return f"裁成 {x['ratio']} | Cut to {x['ratio']}" if x.get("ratio") else "裁剪 | Cut"
    if do == "turn":
        n = round(_num(x.get("by") or 90, -270, 270, "by") / 90)
        _frame(s, s["flip"], s["turn"] + n, s["angle"])
        return {1: "向右转 90 度 | Turned right", 3: "向左转 90 度 | Turned left"}.get(n % 4, "转了 180 度 | Turned round")
    if do == "flip":
        _frame(s, not s["flip"], -s["turn"] + (2 if x.get("way") == "v" else 0), -s["angle"])
        return "上下翻转 | Flipped upside down" if x.get("way") == "v" else "左右翻转 | Mirrored"
    if do == "straighten":
        _frame(s, s["flip"], s["turn"], x.get("angle") or 0)
        return f"拉平 {s['angle']:g} 度 | Straightened by {s['angle']:g} degrees"
    if do == "size":
        long = round(_num(x.get("long") or 0, 0, 12000, "long"))
        box = max(round(s["crop"][2]), round(s["crop"][3]))
        if long and min(s["crop"][2:]) * long / max(s["crop"][2:]) * long > MOST_PIXELS:
            raise EditError("这么大会超过 8000 万像素 | That would be more than 80 million pixels")
        s["long"] = 0 if long == box else long
        w, h = D.out_size(s)
        return f"大小改成 {w} × {h} | Size {w} x {h}"
    if do == "adjust":
        s["adj"] = _adj({**s["adj"], **(x.get("set") if isinstance(x.get("set"), dict) else {})})
        return "调了亮度和颜色 | Light and colour" if s["adj"] else "亮度和颜色还原 | Light and colour as they were"
    if do == "look":
        s["look"] = x.get("look") if x.get("look") in D.LOOKS else "none"
        zh, en = LOOK_NAMES[s["look"]]
        return f"风格：{zh} | Look: {en}"
    if do == "add":
        if len(s["layers"]) >= MOST_LAYERS:
            raise EditError(f"图上最多放 {MOST_LAYERS} 个东西 | {MOST_LAYERS} things on one picture at most")
        q = layer(x.get("layer") or {}, s, d)
        if any(o["id"] == q["id"] for o in s["layers"]):
            q["id"] = secrets.token_hex(4)
        s["layers"].append(q)
        zh, en = _named([q])
        return f"加了{zh} | Added {en}"
    if do == "set":
        sets = x.get("sets") if isinstance(x.get("sets"), dict) else {}
        got = _pick(s, sets)
        s["layers"] = [layer({**q, **sets[q["id"]], "id": q["id"], "kind": q["kind"]}, s, d) if q["id"] in sets and isinstance(sets[q["id"]], dict) else q for q in s["layers"]]
        zh, en = _named(_pick(s, [q["id"] for q in got]))
        keys = {k for v in sets.values() if isinstance(v, dict) for k in v}
        if keys <= {"x", "y", "x1", "y1", "x2", "y2"}:
            return f"移动{zh} | Moved {en}"
        return f"改了{zh} | Changed {en}"
    if do == "del":
        zh, en = _named(got := _pick(s, x.get("ids")))
        gone = {q["id"] for q in got}
        s["layers"] = [q for q in s["layers"] if q["id"] not in gone]
        return f"删了{zh} | Deleted {en}"
    if do == "order":
        got = _pick(s, x.get("ids"))
        ids = {q["id"] for q in got}
        rest = [q for q in s["layers"] if q["id"] not in ids]
        i = min(len(rest), max(0, int(_num(x.get("to") or 0, 0, 1000, "to"))))
        s["layers"] = rest[:i] + got + rest[i:]
        zh, en = _named(got)
        return f"换了{zh}的上下次序 | Moved {en} in front or behind"
    raise EditError("不认识这一步 | This step is not known")


def apply(path: Path, x: dict) -> tuple[bytes, str]:
    s = read(path)
    said = change(s, x, path.parent)
    return json.dumps(s, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), said


def view(path: Path, q: dict) -> dict:
    if not (path.parent / "meta.json").exists():                  # being opened: unpack it once, so a damaged file is told now and not at the download
        base(path.parent)
    s = read(path)
    odd = {q["id"]: got for q in s["layers"] if q["kind"] == "text" and (got := D.missing(q))}
    return {"state": s, "out": D.out_size(s), "info": {k: v for k, v in facts(first(path.parent)).items() if k != "size"}, "fonts": D.fonts(), "odd": odd, "ratios": RATIOS, "looks": {k: [*v, D.LOOKS[k]] for k, v in LOOK_NAMES.items()}}


def result(path: Path, most: int = 0, only=None) -> Image.Image:
    d = path.parent
    return D.draw(read(path), base(d), pics(d), most, only)


def out(path: Path, m: dict) -> tuple[bytes, str, str]:
    """The plain download: the kind of file it was, or PNG when that kind is not written here."""
    from . import image_out
    fmt = {"jpeg": "jpg", "heic": "jpg", "heif": "jpg"}.get(m["ext"], m["ext"])
    fmt = fmt if fmt in ("png", "jpg", "webp") else "png"
    if m["now"] == 0 and fmt == m["ext"].replace("jpeg", "jpg") and not facts(path)["noted"]:
        return path.read_bytes(), m["name"], image_out.MIME[fmt]          # nothing was done and nothing has to be taken out: the same file
    return image_out.make(path, m, fmt, 92)


def routes(r, store, say) -> None:
    hold = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}

    @r.get("/api/edit-image/font/{name}")
    def font(name: str):
        f = {"hei": "NotoSansSC-gb2312.woff2", "song": "NotoSerifSC-gb2312.woff2"}.get(name)
        if not f:
            raise HTTPException(404, {"error": "没有这种字体 | No such font"})
        return FileResponse(D.SHIPPED / f, media_type="font/woff2", headers=hold)

    @r.get("/api/edit/{eid}/image/base")
    def original(eid: str):
        """The original for the page. What a browser reads as Pillow does goes as it is; the rest (iPhone, TIFF, print colours, animations) as a new picture."""
        def do():
            d = path_of(store(), eid)[0].parent
            f, small = first(d), d / "show.jpg"
            with guard(f) as im:
                form = "JPEG" if im.format == "MPO" else im.format                      # MPO: a photo of a phone with a small copy behind it
                same = form in ("PNG", "JPEG", "WEBP") and im.mode in ("RGB", "RGBA", "L", "P", "LA") and (im.format == "MPO" or getattr(im, "n_frames", 1) == 1) and D.srgb(im.info.get("icc_profile"))
            if same:
                return f, f"image/{form.lower()}"
            for g, t in ((small, "image/jpeg"), (small.with_suffix(".png"), "image/png")):
                if g.exists():
                    return g, t
            im = base(d)
            g = small if im.mode == "RGB" else small.with_suffix(".png")
            im.save(tmp := g.with_suffix(".part"), "JPEG" if im.mode == "RGB" else "PNG", **({"quality": 95, "subsampling": 0} if im.mode == "RGB" else {"compress_level": 1}))
            tmp.replace(g)
            return g, "image/jpeg" if im.mode == "RGB" else "image/png"
        f, t = say(do)
        return FileResponse(f, media_type=t, headers=hold)

    @r.post("/api/edit/{eid}/image/pic")
    async def add(eid: str, request: Request):
        """A second picture: the raw file."""
        blob = bytearray()
        async for chunk in request.stream():
            blob += chunk
            if len(blob) > MOST_BYTES:
                raise HTTPException(413, {"error": "图片超过 80 MB | The picture is larger than 80 MB"})
        return say(lambda: keep_pic(path_of(store(), eid)[0].parent, bytes(blob)))

    @r.get("/api/edit/{eid}/image/pic/{src}")
    def pic(eid: str, src: str):
        d = say(lambda: path_of(store(), eid)[0].parent)
        if not SRC.match(src) or not (d / "pics" / src).is_file():
            raise HTTPException(404, {"error": "没有这张图 | No such picture"})
        return FileResponse(d / "pics" / src, media_type="image/png" if src.endswith("png") else "image/jpeg", headers=hold)

    @r.get("/api/edit/{eid}/image/out.{fmt}")
    def made(eid: str, fmt: str, q: int = 90, most: int = 0):
        """The finished picture as png, jpg, webp, pdf or pptx."""
        from urllib.parse import quote

        from . import image_out
        if fmt not in image_out.MIME:
            raise HTTPException(404, {"error": "没有这种格式 | No such format"})
        blob, name, mime = say(lambda: image_out.make(*path_of(store(), eid), fmt, q, most))
        return Response(blob, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store"})

    @r.post("/api/edit/{eid}/image/slide")
    def slide(eid: str):
        """The picture as a slide, opened in the slide editor when there is one."""
        from . import KINDS, image_out, open_file

        def do():
            if "slides" not in KINDS:
                return {"id": None}
            blob, name, _ = image_out.make(*path_of(store(), eid), "pptx")
            return {"id": open_file(store(), name, blob)["id"]}
        return say(do)

    @r.post("/api/edit/{eid}/image/say")
    def wish(eid: str, x: dict = Body(...)):
        from . import image_ai
        return say(lambda: image_ai.say(path_of(store(), eid)[0], x))


kind("image", tuple(EXTS), view, apply, keep="json", out=out)
