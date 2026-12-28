"""Private KB pack: auto-load, relative assets, logos and chrome kept on reuse.

Layout (laptop only, never in git):

    <pack>/
      catalog.jsonl
      cases/templates/templates.sqlite
      assets/...

Discover DECK_STUDIO_KB_PACK, <store>/kb-pack, ~/.deck-engine/kb-pack, then beside
the program. Open the sqlite read-only. Resolve assets/ against that pack root,
not the engine assets folder. One bad picture does not drop the design.
"""
from __future__ import annotations

import copy
import os
import sqlite3
from pathlib import Path

from ... import util

CHROME_ROLES = {"logo", "chrome", "footer", "header", "tab", "rule", "frame",
                "watermark", "background"}
CONTENT_ROLES = {"photo", "screenshot", "diagram", "content", "hero"}


def data_dir() -> Path:
    return Path(os.environ.get("DECK_ENGINE_HOME") or Path.home() / ".deck-engine")


def program_dir() -> Path:
    """Folder beside the program: the repo root when running from source."""
    return Path(__file__).resolve().parents[3]


def pack_roots(store: Path | None = None) -> list[Path]:
    """Pack folders that actually hold cases/templates/templates.sqlite."""
    seen: set[str] = set()
    out: list[Path] = []
    raw = [
        os.environ.get("DECK_STUDIO_KB_PACK") or "",
        str(Path(store) / "kb-pack") if store is not None else "",
        str(data_dir() / "kb-pack"),
        str(program_dir() / "kb-pack"),
    ]
    for s in raw:
        if not s.strip() or s.strip().lower() in ("0", "1", "true", "false", "yes", "no"):
            continue
        root = Path(s).expanduser()
        key = str(root.resolve()) if root.exists() else str(root)
        if key in seen:
            continue
        seen.add(key)
        if (root / "cases" / "templates" / "templates.sqlite").is_file():
            out.append(root)
    return out


def pack_root_of(templates: Path) -> Path | None:
    """cases/templates -> pack root, else None."""
    p = Path(templates)
    if p.name == "templates" and p.parent.name == "cases":
        return p.parent.parent
    return None


def template_dirs(store: Path) -> list[Path]:
    """Where designs() looks: today's KB_STATE or store templates, then each pack."""
    out: list[Path] = []
    env = os.environ.get("DECK_STUDIO_KB_STATE")
    if env:
        out.append(Path(env))
    else:
        out.append(Path(store) / "cases" / "templates")
    for root in pack_roots(store):
        t = root / "cases" / "templates"
        if t not in out:
            out.append(t)
    return out


def catalog_files(store: Path | None = None) -> list[Path]:
    return [r / "catalog.jsonl" for r in pack_roots(store) if (r / "catalog.jsonl").is_file()]


def open_sqlite(path: Path) -> sqlite3.Connection:
    """Read-only. Path.as_uri so spaces, # and ? in the folder still open."""
    f = Path(path).resolve()
    uri = f.as_uri()
    uri += ("&" if "?" in uri else "?") + "mode=ro"
    return sqlite3.connect(uri, uri=True)


def allow_root(root: Path | str) -> None:
    """Let image_ref accept files under this pack when confine is on."""
    r = str(Path(root).resolve())
    extra = list(util.IMAGE_POLICY.get("pack_roots") or [])
    if r not in extra:
        extra.append(r)
    util.IMAGE_POLICY["pack_roots"] = extra


def resolve_src(src: str, pack_root: Path | str) -> str:
    """Join a relative pack path to pack_root. Rejects escape. Absolute and data: stay."""
    src = str(src or "")
    if not src or src.startswith(("data:", "http://", "https://")):
        return src
    p = Path(src)
    if p.is_absolute():
        return src
    root = Path(pack_root).resolve()
    cand = (root / src).resolve()
    if cand != root and root not in cand.parents:
        raise ValueError("image path is outside the pack")
    return str(cand)


def resolve_slide(slide: dict, pack_root: Path | str | None) -> dict:
    """Rewrite relative image srcs in place. One bad path is skipped, not a dropped design."""
    if not pack_root or not isinstance(slide, dict):
        return slide

    def walk(o):
        if isinstance(o, dict):
            src = o.get("src")
            if isinstance(src, str) and src and not src.startswith(("data:", "http://", "https://")):
                parts = src.replace("\\", "/").split("/")
                if ".." in parts:
                    o["src"] = ""
                    o["broken"] = True
                elif not Path(src).is_absolute():
                    try:
                        o["src"] = resolve_src(src, pack_root)
                    except (ValueError, OSError):
                        o["src"] = ""
                        o["broken"] = True
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(slide)
    return slide


def picture_kind(box: dict) -> str:
    """logo/chrome vs content. Stored role wins; else geometry."""
    role = str(box.get("role") or "").lower()
    img = box.get("image") if isinstance(box.get("image"), dict) else {}
    role = role or str(img.get("role") or "").lower()
    if role in CHROME_ROLES:
        return "chrome"
    if role in CONTENT_ROLES:
        return "content"
    x, y = float(box.get("x") or 0), float(box.get("y") or 0)
    w, h = float(box.get("w") or 0), float(box.get("h") or 0)
    area = max(0.0, w) * max(0.0, h)
    edge = y <= 0.12 or (y + h) >= 0.88 or x <= 0.08 or (x + w) >= 0.92
    if area <= 0.04 and edge:
        return "chrome"
    if area >= 0.10:
        return "content"
    if area <= 0.02:
        return "chrome"
    return "content"


def restore_chrome(out: dict, old: dict) -> dict:
    """Keep logo and chrome boxes (and the slide image) from the stored design."""
    if not isinstance(out, dict) or not isinstance(old, dict):
        return out
    if isinstance(old.get("image"), dict) and old["image"]:
        out["image"] = copy.deepcopy(old["image"])
    kept = [copy.deepcopy(b) for b in (old.get("boxes") or [])
            if isinstance(b, dict) and picture_kind(b) == "chrome"]
    if kept:
        rest = [b for b in (out.get("boxes") or [])
                if isinstance(b, dict) and picture_kind(b) != "chrome"]
        out["boxes"] = kept + rest
    return out


def reuse_pictures(slide: dict, user_images: list | None = None) -> dict:
    """Keep logos and chrome. Content photos: user file, or empty marked box. Never drop the box."""
    user = list(user_images or [])
    boxes = []
    for bx in slide.get("boxes") or []:
        if not isinstance(bx, dict) or not bx.get("image"):
            boxes.append(bx)
            continue
        b = copy.deepcopy(bx)
        kind = picture_kind(b)
        b["pic"] = kind
        if kind == "chrome":
            boxes.append(b)
            continue
        img = dict(b["image"]) if isinstance(b["image"], dict) else {}
        if user:
            nxt = user.pop(0)
            img["src"] = nxt
            img.pop("empty", None)
            b["image"] = img
        else:
            img = {k: v for k, v in img.items() if k != "src"}
            img["empty"] = True
            b["image"] = img
            b["mark"] = "content picture"
        boxes.append(b)
    slide["boxes"] = boxes
    return slide


def reuse_slide(design: dict, user_slide: dict | None = None,
                user_images: list | None = None) -> dict:
    """Output page from a stored design. The stored native is not written."""
    native = design.get("native") or {}
    out = copy.deepcopy(native)
    root = design.get("pack_root")
    resolve_slide(out, root)
    reuse_pictures(out, user_images)
    user_slide = user_slide or {}
    for k in ("title", "subtitle", "message", "takeaway", "source"):
        if user_slide.get(k):
            out[k] = user_slide[k]
    return out


def attach_pack(designs: list[dict], templates: Path) -> list[dict]:
    """Stamp pack_root and resolve relative srcs in memory. Sqlite is not rewritten."""
    root = pack_root_of(templates)
    if root is not None:
        allow_root(root)
    for t in designs:
        if root is not None:
            t["pack_root"] = str(root)
            t["native"] = resolve_slide(copy.deepcopy(t.get("native") or {}), root)
    return designs


def finish_own(out: dict, pg: dict) -> dict:
    """own_slide hook: resolve pack pictures and keep every picture box."""
    root = pg.get("pack_root") or (pg.get("own") or {}).get("pack_root")
    if root:
        resolve_slide(out, root)
    return out


def boxes_for(pg: dict, source: str = "") -> list[dict]:
    """Picture boxes stay (logo, chrome, content). Text roles take live page words.

    The gen-branch bind_boxes skips a box that is not a text role, a linked block,
    or a panel/shape/fill. Call this instead (or after) so a pack page keeps its
    logos and the blank chrome picture.
    """
    own = pg.get("own") or {}
    boxes = []
    for bx in own.get("boxes") or []:
        if not isinstance(bx, dict):
            continue
        b = copy.deepcopy(bx)
        role = str(b.get("role") or "")
        if role == "title":
            b["text"] = pg.get("title") or b.get("text") or ""
        elif role == "subtitle":
            b["text"] = pg.get("subtitle") or b.get("text") or ""
        elif role == "message":
            b["text"] = pg.get("message") or b.get("text") or ""
        elif role == "source":
            b["text"] = source or b.get("text") or ""
        if b.get("image"):
            b["pic"] = picture_kind(b)
        boxes.append(b)
    root = pg.get("pack_root") or own.get("pack_root")
    slide = {"boxes": boxes, "image": own.get("image")}
    if root:
        resolve_slide(slide, root)
    return slide["boxes"]
