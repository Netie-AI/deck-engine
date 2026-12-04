"""Spec validation with readable paths. Returns a list of 'path: problem' strings."""
from __future__ import annotations

import re

from . import art, blocks, charts, diagrams, layouts
from .style import list_packs

DOC_BLOCKS = ("heading", "paragraph", "bullets", "image", "table", "chart", "callout", "kpis", "quote", "pagebreak", "toc")


def validate(spec: dict) -> list[str]:
    errs = []
    if not isinstance(spec, dict):
        return ["spec: must be a JSON object"]
    kind = spec.get("kind", "deck")
    if kind not in ("deck", "doc"):
        errs.append(f"kind: '{kind}' must be 'deck' or 'doc'")
    pack = (spec.get("style") or {}).get("pack")
    names = {p["name"]: p["kind"] for p in list_packs()}
    if pack and pack not in names:
        errs.append(f"style.pack: unknown '{pack}', known: {sorted(names)}")
    elif pack and names[pack] not in (kind, "both"):
        errs.append(f"style.pack: '{pack}' is a {names[pack]} pack, spec is a {kind}")
    if kind == "deck":
        slides = spec.get("slides")
        if not isinstance(slides, list) or not slides:
            errs.append("slides: need at least one slide")
            return errs
        for i, s in enumerate(slides):
            p = f"slides[{i}]"
            lay = s.get("layout", "auto")
            if lay not in layouts.ARCHETYPES:
                errs.append(f"{p}.layout: '{lay}' not in {layouts.ARCHETYPES}")
            if lay in layouts.CONTENT:
                bl = s.get("blocks")
                if not bl:
                    errs.append(f"{p}.blocks: a content slide needs blocks")
                for j, b in enumerate(bl or []):
                    errs += _block(b, f"{p}.blocks[{j}]")
            if s.get("image"):
                errs += _image(s["image"], f"{p}.image")
    else:
        for j, b in enumerate(spec.get("body", [])):
            t = b.get("type")
            if t not in DOC_BLOCKS:
                errs.append(f"body[{j}].type: '{t}' not in {DOC_BLOCKS}")
            elif t == "chart":
                errs += _chart(b, f"body[{j}]")
            elif t == "image":
                errs += _image(b, f"body[{j}]")
    if len(spec.get("slides") or []) > MAX_SLIDES:
        errs.append(f"slides: {len(spec['slides'])} slides, the limit is {MAX_SLIDES}")
    if len(spec.get("body") or []) > MAX_BLOCKS:
        errs.append(f"body: {len(spec['body'])} blocks, the limit is {MAX_BLOCKS}")
    logo = (spec.get("meta") or {}).get("logo")
    if logo is not None:
        errs += _image(logo, "meta.logo") if isinstance(logo, dict) and logo.get("src") else ["meta.logo: {src (asset file or data: URI), licence (own, client)}"]
    _colors(spec, "", errs)
    _tokens(spec.get("slides"), "slides", errs)
    _tokens(spec.get("body"), "body", errs)
    _sizes(spec, errs)
    from . import brand as BRAND
    errs += BRAND.validate((spec.get("style") or {}).get("brand"))
    return errs


MAX_SLIDES, MAX_BLOCKS = 80, 600
# Caps inside a slide or doc block. Render time of a deck table grows faster than its rows (200 rows
# 7 s, 1,000 rows over 5 min on one slide), and a render holds one of DECK_ENGINE_WORKERS slots, so a
# spec past these is refused before Chrome starts. Shipped specs stay far below (tables 12 rows).
MAX_DECK_TABLE_ROWS, MAX_DOC_TABLE_ROWS, MAX_LIST, MAX_TEXT = 60, 500, 200, 20_000
COLOR_KEYS = {"accent", "color", "total_color", "up_color", "down_color"}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _colors(obj, path, errs):
    """Colours reach CSS, so only #RRGGBB is accepted (no url(), no expressions)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            q = f"{path}.{k}" if path else str(k)
            if (k in COLOR_KEYS or path.endswith("palette")) and isinstance(v, str):
                if not HEX.match(v):
                    errs.append(f"{q}: colour must be #RRGGBB, got '{v[:20]}'")
            else:
                _colors(v, q, errs)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _colors(v, f"{path}[{i}]", errs)


def _image(img, p):
    if not isinstance(img, dict):
        return [f"{p}: must be an object"]
    if not img.get("src") and not img.get("art"):
        return [f"{p}: needs 'src' (file/URL) or 'art' (one of {art.KINDS})"]
    if img.get("art") and img["art"] not in art.KINDS:
        return [f"{p}.art: '{img['art']}' not in {art.KINDS}"]
    if img.get("src") and not img.get("licence"):
        return [f"{p}.licence: photos need a licence (CC0, Pexels, own, client) so LICENCES can be audited"]
    return []


def _chart(b, p):
    errs = []
    k = b.get("chart")
    if k not in charts.KINDS:
        return [f"{p}.chart: '{k}' not in {charts.KINDS}"]
    if k in charts.POINT_KINDS:
        return _points(b, p, bubble=k == "bubble")
    cats = b.get("categories", [])
    series = b.get("series") or ([{"values": b["values"]}] if "values" in b else [])
    if not series:
        errs.append(f"{p}: needs 'values' or 'series'")
    for si, s in enumerate(series):
        if len(s.get("values", [])) != len(cats):
            errs.append(f"{p}.series[{si}]: {len(s.get('values', []))} values for {len(cats)} categories")
    if k == "dumbbell" and series:
        if len(series) != 2:
            errs.append(f"{p}.series: a dumbbell needs exactly 2 series (before, after), got {len(series)}")
        elif not any(_num(a) and _num(b) for a, b in zip(series[0].get("values", []), series[1].get("values", []))):
            errs.append(f"{p}.series: a dumbbell needs at least one category with both values")
    return errs


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _points(b, p, *, bubble):
    pts = b.get("points")
    if not isinstance(pts, list) or not 2 <= len(pts) <= 40:
        return [f"{p}.points: a {b.get('chart')} needs 2 to 40 points [{{label, x, y{', size' if bubble else ''}}}]"]
    errs = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, dict) or not (_num(pt.get("x")) and _num(pt.get("y"))):
            errs.append(f"{p}.points[{i}]: needs numeric x and y")
        elif bubble and not (_num(pt.get("size")) and pt["size"] > 0):
            errs.append(f"{p}.points[{i}]: a bubble needs a positive numeric size")
    q = b.get("quadrants")
    if q is not None and not isinstance(q, (bool, dict)):
        errs.append(f"{p}.quadrants: true, or {{x, y, names: [top-left, top-right, bottom-left, bottom-right]}}")
    if isinstance(q, dict):
        for key in ("x", "y"):
            if key in q and not _num(q[key]):
                errs.append(f"{p}.quadrants.{key}: must be a number")
        names = q.get("names", [])
        if not isinstance(names, list) or len(names) > 4:
            errs.append(f"{p}.quadrants.names: up to 4 labels, top-left first")
    return errs


def _block(b, p):
    t = b.get("type")
    if t not in blocks.TYPES:
        return [f"{p}.type: '{t}' not in {blocks.TYPES}"]
    if t == "chart":
        return _chart(b, p)
    if t == "diagram" and b.get("diagram") not in diagrams.KINDS:
        return [f"{p}.diagram: '{b.get('diagram')}' not in {diagrams.KINDS}"]
    if t == "image":
        return _image(b, p)
    if t == "image_cards":
        return [e for k, it in enumerate(b.get("items", [])) if it.get("image") for e in _image(it["image"], f"{p}.items[{k}].image")]
    if t == "table":
        keys = {c.get("key") for c in b.get("columns", [])}
        if not keys:
            return [f"{p}.columns: table needs columns"]
    return []


# Fields that name a style token (a card style, a tone, an alignment). They are written into HTML
# class and style attributes, and the PPTX builder reads the HTML back, so they are plain words only.
TOKEN_KEYS = ("style", "tone", "align", "panel")
TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")


def _tokens(o, p: str, errs: list) -> None:
    if isinstance(o, list):
        for i, v in enumerate(o):
            _tokens(v, f"{p}[{i}]", errs)
        return
    if not isinstance(o, dict):
        return
    for k, v in o.items():
        q = f"{p}.{k}"
        if k in TOKEN_KEYS and not (v is None or isinstance(v, bool) or (isinstance(v, str) and TOKEN.match(v))):
            errs.append(f"{q}: must be a plain word (letters, digits, - or _), not {str(v)[:40]!r}")
        elif k == "tones" and isinstance(v, dict):
            for name, t in v.items():
                if not (isinstance(t, str) and TOKEN.match(t)):
                    errs.append(f"{q}.{name}: must be a tone name (a plain word), not {str(t)[:40]!r}")
        else:
            _tokens(v, q, errs)


def _sizes(spec: dict, errs: list) -> None:
    deck = spec.get("kind", "deck") == "deck"
    rows_cap = MAX_DECK_TABLE_ROWS if deck else MAX_DOC_TABLE_ROWS

    def walk(o, p):
        if isinstance(o, dict):
            table = o.get("type") == "table" and isinstance(o.get("rows"), list)
            if table and len(o["rows"]) > rows_cap:
                errs.append(f"{p}.rows: {len(o['rows'])} rows, the limit for a {'deck' if deck else 'doc'} table is {rows_cap}"
                            + (" (show the top rows, or split the table)" if deck else ""))
            for k, v in o.items():
                if table and k == "rows":
                    for i, r in enumerate(v[:rows_cap]):
                        walk(r, f"{p}.rows[{i}]")
                else:
                    walk(v, f"{p}.{k}")
        elif isinstance(o, list):
            if len(o) > MAX_LIST:
                errs.append(f"{p}: {len(o)} items, the limit is {MAX_LIST}")
            for i, v in enumerate(o[:MAX_LIST]):
                walk(v, f"{p}[{i}]")
        elif isinstance(o, str) and len(o) > MAX_TEXT and not o.startswith("data:"):
            errs.append(f"{p}: {len(o)} characters, the limit is {MAX_TEXT}")

    for key in ("meta", "slides", "body"):
        if key in spec:
            walk(spec[key], key)
