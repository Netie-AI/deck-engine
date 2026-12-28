"""Load a private house-style profile from the local studio store at generation time.

The profile lives on this computer only (`<DECK_STUDIO_STORE>/style/private_style.json`, or
`DECK_ENGINE_PRIVATE_STYLE`). It never enters the repo, exported skills, shared zips or logs.
Any read error returns None; generation continues as it does today.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "deck-engine.private-style-profile/1"
ENV = "DECK_ENGINE_PRIVATE_STYLE"
JSON_NAME = "private_style.json"
MD_NAME = "private_style.md"
JSON_MAX = 256 * 1024
GUIDE_MAX = 32 * 1024
PROMPT_CAP = 6000
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
HEAD = "Private house style (local profile)"
SAMPLE_WINS = (
    "When the uploaded sample defines a look, follow the sample for that part. "
    "Use this profile for missing parts (fonts, table header colour, footer and logo zone, "
    "closing pattern) and for every part the sample does not set."
)
CREATIVITY = (
    "## Creativity\n"
    "Fixed (must follow): colour roles, fonts, title conventions, table header colour, "
    "footer and logo zone, cover / agenda / closing patterns, section tabs.\n"
    "Free (choose per page): archetype, diagram form, chart type, column splits, icons, "
    "highlight placement."
)
SECTIONS = (
    "palette", "fonts", "type_scale_pt", "titles", "density", "margins_and_grid",
    "tables", "charts", "diagrams", "cover", "agenda", "section_divider", "closing",
    "section_tabs", "header_footer_logo", "archetypes", "documents_profile", "creativity",
)
PACK_KEYS = (
    "colors", "fonts", "type_px", "type", "margin_px", "margin", "density", "chrome",
    "title_styles", "cards",
)
TOP = frozenset(("schema", "private", "do_not_publish", "engine_mapping", *SECTIONS))


@dataclass
class PrivateStyle:
    private: bool = False
    do_not_publish: bool = False
    pack_overrides: dict = field(default_factory=dict)
    sections: dict = field(default_factory=dict)
    guide: str = ""


_CACHE: dict[tuple, tuple[PrivateStyle | None, str]] = {}
_WARN = ""


def _safe_child(base: Path, rel: str | Path) -> Path | None:
    cand = (base / rel).resolve()
    if cand == base or base not in cand.parents:
        return None
    return cand


def profile_dir() -> Path | None:
    raw = os.environ.get(ENV, "").strip()
    if raw:
        p = Path(raw).expanduser().resolve()
        return p if p.is_dir() else None
    store = Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
    d = (store / "style").expanduser().resolve()
    return d if d.is_dir() else None


def clear_cache() -> None:
    _CACHE.clear()
    global _WARN
    _WARN = ""


def warning() -> str:
    return _WARN


def _set_warn(msg: str) -> None:
    global _WARN
    _WARN = msg


def _bad_colour(obj: Any) -> bool:
    """True when a pack_overrides colour is not #RRGGBB. Notes outside overrides are ignored."""
    if isinstance(obj, str):
        return not HEX.match(obj)
    if isinstance(obj, dict):
        return any(_bad_colour(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_bad_colour(v) for v in obj)
    return False


def _clean_overrides(raw: Any) -> dict:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k in PACK_KEYS:
        if k not in raw:
            continue
        v = raw[k]
        if k in ("colors", "fonts", "chrome", "type_px", "type") and not isinstance(v, dict):
            continue
        if k in ("title_styles", "cards") and not isinstance(v, list):
            continue
        if k in ("margin_px", "margin") and not isinstance(v, (int, float)):
            continue
        if k == "density" and not isinstance(v, str):
            continue
        out[k] = v
    return out


def _build_guide(sections: dict, kind: str) -> str:
    if kind in ("doc", "document"):
        doc = sections.get("documents_profile")
        if not doc:
            return ""
        blob = json.dumps(doc, ensure_ascii=False, separators=(",", ":")) if isinstance(doc, (dict, list)) else str(doc)
        return f"{HEAD}\n\n## documents profile\n{blob}"
    parts = [HEAD, CREATIVITY]
    for k in SECTIONS:
        if k == "creativity":
            continue
        v = sections.get(k)
        if not v:
            continue
        blob = json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (dict, list)) else str(v)
        parts.append(f"## {k.replace('_', ' ')}\n{blob}")
    return _cap(parts)


def _cap(parts: list[str], limit: int = PROMPT_CAP) -> str:
    out, n = [], 0
    for p in parts:
        extra = (2 if out else 0) + len(p)
        if n + extra > limit:
            break
        out.append(p)
        n += extra
    return "\n\n".join(out)


def _from_md(text: str, kind: str) -> str:
    body = text.strip()
    if not body:
        return ""
    if kind in ("doc", "document"):
        return _cap([HEAD, body])
    parts = _sections_of(body)
    if not parts or HEAD not in parts[0]:
        parts = [HEAD] + parts
    if "Fixed (must follow)" not in body:
        parts.insert(1, CREATIVITY)
    return _cap(parts)


def _sections_of(text: str) -> list[str]:
    if "\n## " not in text:
        return [text]
    head, *rest = text.split("\n## ")
    parts = [head.strip()] if head.strip() else []
    parts += [f"## {p.strip()}" for p in rest if p.strip()]
    return parts


def load() -> PrivateStyle | None:
    """Read and validate the profile. Never raises. Unknown or broken files return None."""
    _set_warn("")
    d = profile_dir()
    if d is None:
        return None
    jp = _safe_child(d, JSON_NAME)
    if jp is None or not jp.is_file():
        return None
    mp = _safe_child(d, MD_NAME)
    md_mtime = mp.stat().st_mtime if mp and mp.is_file() else 0.0
    key = (str(jp), jp.stat().st_mtime, md_mtime)
    if key in _CACHE:
        ps, w = _CACHE[key]
        _set_warn(w)
        return ps
    try:
        if jp.stat().st_size > JSON_MAX:
            _set_warn("private_style: file too large")
            _CACHE[key] = (None, _WARN)
            return None
        data = json.loads(jp.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError, UnicodeError):
        _set_warn("private_style: invalid json")
        _CACHE[key] = (None, _WARN)
        return None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        _set_warn("private_style: unknown schema")
        _CACHE[key] = (None, _WARN)
        return None
    mapping = data.get("engine_mapping") if isinstance(data.get("engine_mapping"), dict) else {}
    ov_raw = mapping.get("pack_overrides") if isinstance(mapping.get("pack_overrides"), dict) else {}
    if isinstance(ov_raw.get("colors"), (dict, list)) and _bad_colour(ov_raw["colors"]):
        _set_warn("private_style: bad colour")
        _CACHE[key] = (None, _WARN)
        return None
    data = {k: data[k] for k in TOP if k in data}
    ov = _clean_overrides(ov_raw)
    sections = {k: data[k] for k in SECTIONS if k in data}
    guide = ""
    if mp and mp.is_file():
        try:
            if mp.stat().st_size > GUIDE_MAX:
                _set_warn("private_style: file too large")
                _CACHE[key] = (None, _WARN)
                return None
            guide = mp.read_text(encoding="utf-8")[:GUIDE_MAX]
        except (OSError, UnicodeError):
            guide = ""
    ps = PrivateStyle(
        private=bool(data.get("private")),
        do_not_publish=bool(data.get("do_not_publish")),
        pack_overrides=ov,
        sections=sections,
        guide=guide,
    )
    _CACHE[key] = (ps, "")
    return ps


def pack_overrides(ps: PrivateStyle | None) -> dict:
    if not ps:
        return {}
    ov = dict(ps.pack_overrides)
    out: dict[str, Any] = {}
    if "colors" in ov and isinstance(ov["colors"], dict):
        out["colors"] = dict(ov["colors"])
    if "fonts" in ov and isinstance(ov["fonts"], dict):
        out["fonts"] = _fonts_onto_pack(ov["fonts"], {})
    if "type_px" in ov and isinstance(ov["type_px"], dict):
        out["type"] = dict(ov["type_px"])
    elif "type" in ov and isinstance(ov["type"], dict):
        out["type"] = dict(ov["type"])
    if "margin_px" in ov and isinstance(ov["margin_px"], (int, float)):
        out["margin"] = int(ov["margin_px"])
    elif "margin" in ov and isinstance(ov["margin"], (int, float)):
        out["margin"] = int(ov["margin"])
    if "density" in ov:
        out["density"] = ov["density"]
    if "chrome" in ov and isinstance(ov["chrome"], dict):
        out["chrome"] = dict(ov["chrome"])
    if "title_styles" in ov:
        out["title_styles"] = list(ov["title_styles"])
    if "cards" in ov:
        out["cards"] = list(ov["cards"])
    return out


def _deep_merge(dst: dict, src: dict) -> dict:
    out = dict(dst)
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _fonts_onto_pack(ov: dict, pack_fonts: dict) -> dict:
    """Map profile fonts onto pack keys (display, body list, office_latin)."""
    out = dict(pack_fonts or {})

    def as_list(v) -> list[str]:
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        if isinstance(v, list):
            return [str(x) for x in v if x]
        return []

    for key in ("display", "body", "num"):
        lst = as_list(ov.get(key))
        if lst:
            out[key] = lst
    for key in ("office_latin", "office_ea"):
        v = ov.get(key)
        if isinstance(v, str) and v.strip():
            out[key] = v.strip()
        elif isinstance(v, list) and v:
            out[key] = str(v[0])
    return out


def apply_pack(pack: dict, ps: PrivateStyle | None) -> dict:
    """Deep-merge pack_overrides into a loaded pack. Caller copies if the pack is shared."""
    ov = pack_overrides(ps)
    if not ov:
        return pack
    fonts = ov.pop("fonts", None)
    out = _deep_merge(pack, ov)
    if fonts:
        out["fonts"] = _fonts_onto_pack(fonts if isinstance(fonts, dict) else {}, pack.get("fonts"))
    return out


def apply_report(report: dict | None) -> dict:
    """Stamp private_style / do_not_publish onto a same-mode or render report."""
    report = report or {}
    ps = load()
    if ps:
        report.update(report_flags(ps))
    return report


def prompt_text(ps: PrivateStyle | None, kind: str, lang: str, sample_wins: bool = False) -> str:
    """English house-style section. Output language still follows the content (`lang` names it)."""
    _ = lang
    if not ps:
        return ""
    if kind in ("doc", "document"):
        return _build_guide(ps.sections, kind)
    if ps.guide.strip():
        body = _from_md(ps.guide, kind)
    else:
        body = _build_guide(ps.sections, kind)
    if not body:
        return ""
    if sample_wins and SAMPLE_WINS not in body:
        parts = _sections_of(body)
        if parts:
            parts.insert(1, SAMPLE_WINS)
            body = _cap(parts)
        else:
            body = _cap([HEAD, SAMPLE_WINS])
    if HEAD not in body.split("\n", 1)[0]:
        body = _cap([HEAD, body])
    return body[:PROMPT_CAP] if len(body) <= PROMPT_CAP else _cap(_sections_of(body))


def report_flags(ps: PrivateStyle | None) -> dict:
    if not ps:
        return {}
    flags = {"private_style": True}
    if ps.private or ps.do_not_publish:
        flags["do_not_publish"] = True
    return flags
