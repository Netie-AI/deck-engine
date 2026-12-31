"""Private KB pack: auto-load, relative assets, logos and chrome kept on reuse.

Layout (laptop only, never in git):

    <pack>/
      catalog.jsonl
      cases/templates/templates.sqlite
      assets/...

Discover DECK_STUDIO_KB_PACK, <store>/kb-pack, ~/.deck-engine/kb-pack, then beside
the program. Also find an installed shared pack or a local release zip and
convert it with install_local. Open the sqlite read-only. Resolve assets/
against that pack root, not the engine assets folder. One bad picture does not
drop the design.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import sqlite3
import zipfile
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


def studio_home() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def _has_templates(root: Path) -> bool:
    return (root / "cases" / "templates" / "templates.sqlite").is_file() or (root / "templates.sqlite").is_file()


def _as_pack_root(path: Path) -> Path | None:
    """A folder the designs() reader can open: pack layout, or a templates.sqlite beside assets."""
    p = Path(path)
    if not p.exists():
        return None
    if p.is_file() and p.name == "templates.sqlite":
        return p.parent.parent.parent if p.parent.name == "templates" and p.parent.parent.name == "cases" else p.parent
    if _has_templates(p):
        return p
    nested = p / "cases" / "templates" / "templates.sqlite"
    if nested.is_file():
        return p
    return None


def _search_homes(store: Path | None) -> list[Path]:
    homes: list[Path] = []
    # Tests isolate DECK_STUDIO_STORE, so studio_home is that folder and the real laptop is not walked.
    roots = (store, studio_home(), data_dir(), program_dir())
    for p in roots:
        if p is None:
            continue
        q = Path(p).expanduser()
        if q not in homes:
            homes.append(q)
    return homes


def _discover_sources(store: Path | None) -> list[Path]:
    """Local packs, shared installs and release zips. Never walks the repo for company files."""
    found: list[Path] = []
    env = os.environ.get("DECK_STUDIO_KB_PACK") or ""
    if env.strip() and env.strip().lower() not in ("0", "1", "true", "false", "yes", "no"):
        found.append(Path(env).expanduser())
    for home in _search_homes(store):
        found.extend([
            home / "kb-pack",
            home,
            home / "kb" / "shared",
            home / "kb-pack-state",
        ])
        rel = home / "kb-releases"
        if rel.is_dir():
            found.extend(sorted(rel.iterdir()))
            found.extend(sorted(rel.glob("*/kb-pack-*-full.zip")))
            found.extend(sorted(rel.glob("kb-pack-*-full.zip")))
        found.extend(sorted(home.glob("kb-pack-*-full.zip")))
        for sub in ("kb-pack", "kb", "kb-releases", "cases"):
            folder = home / sub
            if folder.is_dir():
                found.extend(sorted(folder.glob("**/templates.sqlite")))
                found.extend(sorted(folder.glob("**/kb-pack-*-full.zip")))
    out, seen = [], set()
    for p in found:
        try:
            key = str(p.resolve()) if p.exists() else str(p)
        except OSError:
            key = str(p)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def pack_roots(store: Path | None = None) -> list[Path]:
    """Pack folders that hold templates.sqlite, including a local shared install or release."""
    try:
        install_local(store)
    except Exception:
        pass
    seen: set[str] = set()
    out: list[Path] = []
    raw = [
        os.environ.get("DECK_STUDIO_KB_PACK") or "",
        str(Path(store) / "kb-pack") if store is not None else "",
        str(studio_home() / "kb-pack"),
        str(data_dir() / "kb-pack"),
        str(program_dir() / "kb-pack"),
    ]
    for src in _discover_sources(store):
        raw.append(str(src))
    for s in raw:
        if not str(s).strip() or str(s).strip().lower() in ("0", "1", "true", "false", "yes", "no"):
            continue
        root = _as_pack_root(Path(s).expanduser())
        if root is None:
            continue
        key = str(root.resolve()) if root.exists() else str(root)
        if key in seen:
            continue
        seen.add(key)
        if _has_templates(root):
            out.append(root)
    return out


def _slide_from_shared(spec: dict) -> dict:
    """A native page from a de-identified shared spec. Geometry and slot kinds stay; words do not."""
    if isinstance(spec.get("slide"), dict) and (spec["slide"].get("blocks") or spec["slide"].get("boxes")):
        return spec["slide"]
    if isinstance(spec.get("native"), dict) and (spec["native"].get("blocks") or spec["native"].get("boxes")):
        return spec["native"]
    slots = [s for s in (spec.get("slots") or []) if isinstance(s, dict)]
    kpis = [s for s in slots if str(s.get("role") or "") in ("kpi", "figure", "number", "metric")]
    tables = [s for s in slots if s.get("rows") or str(s.get("role") or "") == "table"]
    charts = [s for s in slots if s.get("chart") or str(s.get("role") or "") == "chart"]
    bodies = [s for s in slots if str(s.get("role") or "") in ("body", "text", "bullet", "card", "point")]
    blocks: list[dict] = []
    if kpis:
        blocks.append({"type": "kpis", "items": [{"label": "指标", "value": str(i + 1), "unit": ""} for i in range(min(4, len(kpis)))]})
    if charts:
        kind = ((charts[0].get("chart") or {}) if isinstance(charts[0].get("chart"), dict) else {}).get("kind") or "column"
        n = max(3, int(charts[0].get("chart", {}).get("points") or 3) if isinstance(charts[0].get("chart"), dict) else 3)
        blocks.append({"type": "chart", "chart": kind if kind in ("column", "line", "hbar", "donut") else "column",
                       "categories": [f"C{i}" for i in range(1, min(n, 6) + 1)],
                       "values": [10 + i for i in range(min(n, 6))]})
    if tables:
        rows_n = max(2, min(6, int(tables[0].get("rows") or 3)))
        cols_n = max(2, min(4, int(tables[0].get("cols") or 2)))
        keys = [chr(ord("a") + i) for i in range(cols_n)]
        blocks.append({"type": "table",
                       "columns": [{"key": k, "label": k.upper()} for k in keys],
                       "rows": [{k: (f"R{r}" if i == 0 else r + i) for i, k in enumerate(keys)} for r in range(1, rows_n + 1)]})
    if bodies or not blocks:
        n = max(2, min(4, len(bodies) or 3))
        blocks.append({"type": "cards", "items": [{"title": f"要点{i}", "text": "按资料说明这一项。"} for i in range(1, n + 1)]})
    layout = "panels" if len(blocks) > 1 else "auto"
    return {"layout": layout, "title": "资料库页", "blocks": blocks}


def _write_templates(root: Path, slides: list[tuple[str, dict, str]]) -> Path:
    tpl = root / "cases" / "templates"
    tpl.mkdir(parents=True, exist_ok=True)
    dbp = tpl / "templates.sqlite"
    d = sqlite3.connect(dbp)
    d.execute("CREATE TABLE IF NOT EXISTS polished(ref TEXT PRIMARY KEY, status TEXT, slide TEXT, moment TEXT, "
              "doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT, pattern TEXT, keywords TEXT)")
    for ref, slide, moment in slides:
        d.execute("INSERT OR REPLACE INTO polished(ref, status, slide, moment, doc_types, when_to_use, relation, needs, pattern, keywords) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (ref, "done", json.dumps(slide, ensure_ascii=False), moment, "[]",
                   "when this page design fits the content", "page", "[]", slide.get("layout") or "auto",
                   " ".join(str(b.get("type") or "") for b in slide.get("blocks") or [])))
    d.commit()
    d.close()
    return dbp


def _slides_from_shared(folder: Path) -> list[tuple[str, dict, str]]:
    out = []
    for f in sorted(folder.glob("*/p*.json")):
        if f.name.endswith(".text.json"):
            continue
        try:
            spec = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        slide = _slide_from_shared(spec if isinstance(spec, dict) else {})
        if not (slide.get("blocks") or slide.get("boxes")):
            continue
        ref = f"shared/{f.parent.name}/{f.stem}"
        moment = str(spec.get("archetype") or spec.get("kind") or "business_insight")
        out.append((ref, slide, moment))
    return out


def _slides_from_sqlite(path: Path) -> list[tuple[str, dict, str]]:
    d = sqlite3.connect(path)
    d.row_factory = sqlite3.Row
    try:
        rows = d.execute("SELECT ref, slide, moment FROM polished WHERE status = 'done'").fetchall()
    except sqlite3.OperationalError:
        rows = []
    d.close()
    out = []
    for r in rows:
        try:
            slide = json.loads(r["slide"])
        except (TypeError, ValueError):
            continue
        out.append((str(r["ref"]), slide, str(r["moment"] or "business_insight")))
    return out


def _copy_pack(src: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    sqlite = src / "cases" / "templates" / "templates.sqlite"
    if not sqlite.is_file() and (src / "templates.sqlite").is_file():
        sqlite = src / "templates.sqlite"
    target = dest / "cases" / "templates"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sqlite, target / "templates.sqlite")
    assets = src / "assets"
    if assets.is_dir():
        shutil.copytree(assets, dest / "assets", dirs_exist_ok=True)
    cat = src / "catalog.jsonl"
    if cat.is_file():
        shutil.copy2(cat, dest / "catalog.jsonl")
    return dest


def install_local(store: Path | None = None, src: Path | str | None = None) -> dict:
    """One command: find a local pack, shared install or release zip and put designs where the studio reads them.

    Writes only under the studio store. Never copies KB contents into the repo.
    """
    store = Path(store) if store is not None else studio_home()
    dest = store / "kb-pack"
    if _has_templates(dest) and src is None:
        n = 0
        try:
            n = len(_slides_from_sqlite(dest / "cases" / "templates" / "templates.sqlite"))
        except Exception:
            n = 0
        return {"ok": True, "root": str(dest), "pages": n, "how": "already"}
    sources = [Path(src).expanduser()] if src else _discover_sources(store)
    for cand in sources:
        if not cand.exists():
            continue
        if cand.is_file() and cand.suffix.lower() == ".zip":
            work = store / "kb-pack-unpack"
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(cand) as z:
                names = z.namelist()
                hit = next((n for n in names if n.endswith("templates.sqlite")), None)
                if hit:
                    z.extract(hit, work)
                    extracted = work / hit
                    slides = _slides_from_sqlite(extracted)
                    if slides:
                        _write_templates(dest, slides)
                        return {"ok": True, "root": str(dest), "pages": len(slides), "how": "zip-sqlite", "from": str(cand)}
                # Shared release zip: page specs live as content-addressed objects named in the manifest.
                if "manifest.json" in names:
                    man = json.loads(z.read("manifest.json"))
                    slides = []
                    for e in man.get("pages") or []:
                        spec_id = e.get("spec")
                        blob = None
                        for name in (f"objects/{str(spec_id)[:2]}/{spec_id}", str(spec_id)):
                            if name in names:
                                blob = z.read(name)
                                break
                        if not blob:
                            continue
                        try:
                            spec = json.loads(blob)
                        except ValueError:
                            continue
                        slide = _slide_from_shared(spec if isinstance(spec, dict) else {})
                        slides.append((f"shared/{e.get('id') or hashlib.sha1(blob).hexdigest()[:12]}", slide,
                                       str(spec.get("archetype") or "business_insight")))
                    if slides:
                        _write_templates(dest, slides)
                        return {"ok": True, "root": str(dest), "pages": len(slides), "how": "zip-shared", "from": str(cand)}
            continue
        root = _as_pack_root(cand)
        if root is not None:
            sqlite = root / "cases" / "templates" / "templates.sqlite"
            if not sqlite.is_file():
                sqlite = root / "templates.sqlite"
            slides = _slides_from_sqlite(sqlite)
            if slides:
                if root.resolve() != dest.resolve():
                    _copy_pack(root if (root / "cases").is_dir() else sqlite.parent, dest)
                    if not _has_templates(dest):
                        _write_templates(dest, slides)
                return {"ok": True, "root": str(dest if _has_templates(dest) else root), "pages": len(slides), "how": "pack", "from": str(cand)}
        shared = cand if cand.name == "shared" else (cand / "shared" if (cand / "shared").is_dir() else None)
        if shared is None and (cand / "kb" / "shared").is_dir():
            shared = cand / "kb" / "shared"
        if shared and shared.is_dir():
            slides = _slides_from_shared(shared)
            if slides:
                _write_templates(dest, slides)
                return {"ok": True, "root": str(dest), "pages": len(slides), "how": "shared", "from": str(shared)}
    return {"ok": False, "root": "", "pages": 0, "how": "none"}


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
        if not (t / "templates.sqlite").is_file() and (root / "templates.sqlite").is_file():
            t = root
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
