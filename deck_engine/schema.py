"""Spec validation with readable paths. Returns a list of 'path: problem' strings."""
from __future__ import annotations

import math
import re

from . import archetypes, art, blocks, charts, diagrams, icons, layouts, motion, presets, stage, story
from .style import list_packs
from .util import is_data_image

DOC_BLOCKS = ("heading", "paragraph", "bullets", "image", "table", "chart", "callout", "kpis", "quote", "pagebreak", "toc", "diagram")
IMAGE_KINDS = ("photo", "screenshot", "art", "ai")
FRAME_KINDS = ("browser", "rounded", "border", "none")


def non_finite(o, p: str = "spec", out: list | None = None) -> list[str]:
    """Paths of NaN or Infinity numbers (Python's json reads both tokens). They have no figure to
    show: charts and tables would print 'nan' or fail to lay out."""
    out = [] if out is None else out
    if isinstance(o, float) and not math.isfinite(o):
        out.append(f"{p}: {o} is not a number; write the figure, or leave the cell empty")
    elif isinstance(o, dict):
        for k, v in o.items():
            non_finite(v, f"{p}.{k}", out)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            non_finite(v, f"{p}[{i}]", out)
    return out


def validate(spec: dict) -> list[str]:
    errs = []
    if not isinstance(spec, dict):
        return ["spec: must be a JSON object"]
    bad = non_finite({k: v for k, v in spec.items() if k != "data"})
    if bad:
        return bad[:10]
    kind = spec.get("kind", "deck")
    ss = (spec.get("meta") or {}).get("slide_size") if isinstance(spec.get("meta"), dict) else None
    if ss is not None:
        if not (isinstance(ss, dict) and all(isinstance(ss.get(k), int) and 914400 <= ss[k] <= 51206400 for k in ("w", "h"))
                and 0.25 <= ss["h"] / ss["w"] <= 4):
            errs.append("meta.slide_size: {w, h} in EMU, each 1 to 56 in, height 0.25 to 4 times the width")
        elif any(isinstance(s_, dict) and s_.get("layout") != "canvas" for s_ in spec.get("slides") or []):
            errs.append("meta.slide_size: only for decks whose slides are all canvas slides")
    if kind not in ("deck", "doc"):
        errs.append(f"kind: '{kind}' must be 'deck' or 'doc'")
    st_spec = spec.get("style") or {}
    if not isinstance(st_spec, dict):
        return ["style: must be a JSON object"]
    preset_name = st_spec.get("preset")
    live_talk = bool(spec.get("live_talk") or st_spec.get("live_talk"))
    if preset_name is not None:
        pinfo = presets.get(preset_name) if isinstance(preset_name, str) else None
        if not pinfo:
            errs.append(f"style.preset: unknown '{preset_name}', known: {list(presets.PRIMARY_NAMES) + sorted(presets.VARIANTS)}")
        elif pinfo.get("requires_live_talk") and not live_talk:
            errs.append(f"style.preset: '{preset_name}' is text-only and requires live_talk: true")
    pack = st_spec.get("pack")
    if st_spec.get("title_align") not in (None, "left", "center"):
        errs.append(f"style.title_align: '{st_spec['title_align']}' is not left or center")
    names = {p["name"]: p["kind"] for p in list_packs()}
    if pack:
        p_as_preset = presets.get(pack) if isinstance(pack, str) and pack not in names else None
        if p_as_preset:
            if kind != "deck":
                errs.append(f"style.pack: '{pack}' is a deck preset, spec is a {kind}")
            elif p_as_preset.get("requires_live_talk") and not live_talk:
                errs.append(f"style.pack: '{pack}' is text-only and requires live_talk: true")
        elif pack not in names:
            errs.append(f"style.pack: unknown '{pack}', known: {sorted(names)}")
        elif names[pack] not in (kind, "both"):
            errs.append(f"style.pack: '{pack}' is a {names[pack]} pack, spec is a {kind}")
    if st_spec.get("icon_set") not in (None, *icons.ICON_SETS):
        errs.append(f"style.icon_set: must be one of {icons.ICON_SETS}")
    if st_spec.get("icon_style") not in (None, "soft", "badge", "bare"):
        errs.append("style.icon_style: must be one of ('soft', 'badge', 'bare')")
    if st_spec.get("visual_qc") not in (None, "warn", "strict", "off"):
        errs.append("style.visual_qc: must be one of ('warn', 'strict', 'off')")
    for sk_path, sk_val in (("story", spec.get("story")),
                            ("meta.story", (spec.get("meta") or {}).get("story") if isinstance(spec.get("meta"), dict) else None),
                            ("style.story", st_spec.get("story"))):
        if sk_val is not None and (not isinstance(sk_val, str) or sk_val.strip().lower() not in story._STORY_ALIAS):
            errs.append(f"{sk_path}: unknown '{sk_val}', known: {list(story.STORY_STRUCTURES)}")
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
                has_arch_data = lay in archetypes.ALL_ARCHETYPES and (s.get("items") or s.get("facts") or s.get("kpis"))
                if not bl and not (lay == "photo_kpi_overlay" and s.get("kpis")) and not has_arch_data:
                    errs.append(f"{p}.blocks: a content slide needs blocks")
                for j, b in enumerate(bl or []):
                    errs += _block(b, f"{p}.blocks[{j}]")
                lk = s.get("links")
                if lk is not None:
                    if not isinstance(lk, list):
                        errs.append(f"{p}.links: a list of {{from, to}}")
                    else:
                        for k, ln in enumerate(lk):
                            ok = isinstance(ln, dict) and all(isinstance(ln.get(e), int) and not isinstance(ln.get(e), bool)
                                                              and 0 <= ln[e] < len(bl or []) for e in ("from", "to"))
                            if not ok or ln["from"] == ln["to"]:
                                errs.append(f"{p}.links[{k}]: from and to are two different block indexes of this slide")
            elif s.get("blocks"):
                for j, b in enumerate(s.get("blocks") or []):
                    errs += _block(b, f"{p}.blocks[{j}]")
            if s.get("image"):
                errs += _image(s["image"], f"{p}.image")
            if lay == "canvas":
                errs += _canvas(s, p)
            errs += motion.check_transition(s.get("transition"), f"{p}.transition")
            errs += motion.check_animations(s.get("animations"), f"{p}.animations",
                                            len(s.get("blocks") or []), len(s.get("boxes") or []))
        errs += motion.check_transition(st_spec.get("transition"), "style.transition")
        errs += stage.check(st_spec.get("stage"), "style.stage")
        for i, s_ in enumerate(spec.get("slides") or []):
            errs += stage.check(s_.get("stage"), f"slides[{i}].stage") if isinstance(s_, dict) else []
    else:
        body = spec.get("body", [])
        if not isinstance(body, list):
            return errs + ["body: must be a list of blocks"]
        errs += _doc_cover(spec.get("cover"))
        for j, b in enumerate(body):
            if not isinstance(b, dict):
                errs.append(f"body[{j}]: must be an object with a type")
                continue
            t = b.get("type")
            if t not in DOC_BLOCKS:
                errs.append(f"body[{j}].type: '{t}' not in {DOC_BLOCKS}")
            elif t == "chart":
                errs += _chart(b, f"body[{j}]")
            elif t == "image":
                errs += _image(b, f"body[{j}]", marks=True)
            elif t == "table":
                errs += _table(b, f"body[{j}]")
            elif t == "diagram":
                errs += _block(b, f"body[{j}]")
    if len(spec.get("slides") or []) > MAX_SLIDES:
        errs.append(f"slides: {len(spec['slides'])} slides, the limit is {MAX_SLIDES}")
    if len(spec.get("body") or []) > MAX_BLOCKS:
        errs.append(f"body: {len(spec['body'])} blocks, the limit is {MAX_BLOCKS}")
    lang = (spec.get("meta") or {}).get("lang")
    if lang not in (None, "") and not (isinstance(lang, str) and LANG.match(lang)):
        errs.append(f"meta.lang: a language code (zh, en, zh-CN), not {str(lang)[:40]!r}")
    logo = (spec.get("meta") or {}).get("logo")
    if logo is not None:
        errs += _image(logo, "meta.logo") if isinstance(logo, dict) and logo.get("src") else ["meta.logo: {src (asset file or data: URI), licence (own, client)}"]
    _colors(spec, "", errs)
    _tokens(spec.get("slides"), "slides", errs)
    _tokens(spec.get("body"), "body", errs)
    from . import brand as BRAND
    errs += BRAND.validate(st_spec.get("brand"))
    return errs


MAX_SLIDES, MAX_BLOCKS = 80, 600
# Caps inside a slide or doc block, for specs that come in over HTTP (api.py calls sizes()). Render time of a
# deck table grows faster than its rows, and a render holds one of DECK_ENGINE_WORKERS slots, so a spec past
# these is refused before Chrome starts. The studio and the CLI render the user's own files on the user's own
# computer: they are not capped here.
MAX_DECK_TABLE_ROWS, MAX_DOC_TABLE_ROWS, MAX_LIST, MAX_POINTS, MAX_TEXT = 60, 500, 200, 400, 20_000
POINT_LISTS = ("categories", "values")      # a chart line may hold a year of days
OWN_CAP = ("slides", "body", "boxes")       # validate() caps these lists itself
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


def _doc_cover(cover) -> list[str]:
    """The picture on a report's cover: {image: {art, seed, palette} or {src, licence}}, or none (the pack's own)."""
    if not cover:
        return []
    if not isinstance(cover, dict):
        return ["cover: must be an object {image}"]
    return _image(cover["image"], "cover.image") if cover.get("image") else []


def _image(img, p, marks=False):
    if not isinstance(img, dict):
        return [f"{p}: must be an object"]
    errs = []
    if img.get("marks") is not None:
        from . import marks as MK
        errs += MK.check(img["marks"], f"{p}.marks") if marks else [f"{p}.marks: only a picture block of its own can be marked (type 'image'), so the marks would be lost here"]
    if not img.get("src") and not img.get("art"):
        return [f"{p}: needs 'src' (file/URL) or 'art' (one of {art.KINDS})"]
    if str(img.get("src") or "")[:5].lower() == "data:" and not is_data_image(img["src"]):
        errs.append(f"{p}.src: a data: URI has to be a base64 PNG, JPEG, GIF, WebP, BMP or SVG and nothing else")
    if img.get("art") and img["art"] not in art.KINDS:
        errs.append(f"{p}.art: '{img['art']}' not in {art.KINDS}")
    ikind = img.get("kind")
    if ikind is not None and ikind not in IMAGE_KINDS:
        errs.append(f"{p}.kind: '{ikind}' not in {IMAGE_KINDS}")
    fr = img.get("frame")
    if fr is not None and not isinstance(fr, bool) and fr not in FRAME_KINDS:
        errs.append(f"{p}.frame: '{fr}' must be bool or one of {FRAME_KINDS}")
    lic = img.get("licence")
    if img.get("src") and not (isinstance(lic, str) and lic.strip()):
        errs.append(f"{p}.licence: images need a licence (CC0, Pexels, own, ai, client) so LICENCES can be audited")
    is_ai = ikind == "ai" or (isinstance(lic, str) and lic.strip().lower() == "ai")
    if is_ai:
        if img.get("src") and (not isinstance(lic, str) or lic.strip().lower() != "ai"):
            errs.append(f"{p}.licence: AI-generated images must set licence 'ai'")
        gen = img.get("generator")
        if not (isinstance(gen, str) and gen.strip()):
            errs.append(f"{p}.generator: AI-generated images need 'generator' (for example 'Gemini Imagen 3')")
    return errs


def _canvas(s, p):
    errs = []
    boxes = s.get("boxes")
    if not isinstance(boxes, list) or not boxes:
        return [f"{p}.boxes: a canvas slide needs boxes [{{x, y, w, h, text | image | chart | block}}]"]
    if s.get("original") is not None and not isinstance(s["original"], bool):
        errs.append(f"{p}.original: true or false")
    cap = 400 if s.get("original") is True else 120     # a page rebuilt from a real deck may be dense; a model's is not
    if len(boxes) > cap:
        errs.append(f"{p}.boxes: {len(boxes)} boxes, the limit is {cap}")
    for k, bx in enumerate(boxes):
        q = f"{p}.boxes[{k}]"
        if not isinstance(bx, dict):
            errs.append(f"{q}: must be an object")
            continue
        spill = .6 if bx.get("shape") and not (bx.get("text") or bx.get("paras")) else .05      # a shape without words may run off the sheet: a circle cut by the edge
        for key in ("x", "y", "w", "h"):
            v = bx.get(key)
            if not _num(v) or not -spill <= float(v) <= 1 + spill:
                errs.append(f"{q}.{key}: a fraction of the slide, 0 to 1")
        if bx.get("image"):
            errs += _image(bx["image"], f"{q}.image")
        elif bx.get("chart"):
            errs += _chart({"type": "chart", **bx["chart"]}, f"{q}.chart")
        elif bx.get("block"):
            errs += _block(bx["block"], f"{q}.block")
        elif isinstance(bx.get("shape"), dict):
            errs += _canvas_shape(bx["shape"], f"{q}.shape")
        elif bx.get("table"):
            errs += _canvas_table(bx["table"], f"{q}.table")
        elif "text" not in bx and not bx.get("shape"):
            errs.append(f"{q}: needs text, image, chart, block, shape or table")
        if isinstance(bx.get("shape"), str) and bx["shape"] not in layouts.BOX_SHAPES:
            errs.append(f"{q}.shape: one of {layouts.BOX_SHAPES}, or a shape object {{kind, fill, line, line_w, radius}}")
        elif bx.get("shape") is not None and not isinstance(bx["shape"], (str, dict)):
            errs.append(f"{q}.shape: one of {layouts.BOX_SHAPES}, or a shape object {{kind, fill, line, line_w, radius}}")
        for key in ("fill", "line_color", "ground"):
            if bx.get(key) is not None and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(bx[key])):
                errs.append(f"{q}.{key}: a colour #RRGGBB")
        for key, lo, hi in (("line_w", 0, 40), ("radius", 0, 540), ("opacity", 0, 1), ("line", 0.8, 3)):
            if bx.get(key) is not None and (not _num(bx[key]) or not lo <= float(bx[key]) <= hi):
                errs.append(f"{q}.{key}: {lo} to {hi}")
        if bx.get("paras") is not None:
            ps = bx["paras"]
            if not isinstance(ps, list) or not all(isinstance(x, dict) and isinstance(x.get("t", ""), str) for x in ps):
                errs.append(f"{q}.paras: a list of {{t, bullet, num, level}}")
            elif any(not isinstance(x.get("level", 0), int) or not 0 <= x.get("level", 0) <= 8 for x in ps):
                errs.append(f"{q}.paras: level 0 to 8")
            elif any(x.get(k) is not None and (not _num(x[k]) or not lo <= x[k] <= hi) for x in ps
                     for k, lo, hi in (("space_before", 0, 400), ("space_after", 0, 400), ("line", 0.5, 5), ("line_px", 4, 600))):
                errs.append(f"{q}.paras: space_before and space_after px 0 to 400, line 0.5 to 5 (times single), line_px 4 to 600")
            elif any(x.get("bullet_color") is not None and not _hexc(x["bullet_color"]) for x in ps):
                errs.append(f"{q}.paras: bullet_color is a colour #RRGGBB")
            elif any(x.get("bullet_size") is not None and (not _num(x["bullet_size"]) or not 0.25 <= x["bullet_size"] <= 4) for x in ps):
                errs.append(f"{q}.paras: bullet_size is a share of the text size, 0.25 to 4")
        if bx.get("font") is not None and not (isinstance(bx["font"], str) and 0 < len(bx["font"]) <= 60):
            errs.append(f"{q}.font: one of {tuple(layouts.BOX_FONTS)} or an Office font name")
        if bx.get("fit_min") is not None and (not _num(bx["fit_min"]) or not 0.5 <= float(bx["fit_min"]) <= 1):
            errs.append(f"{q}.fit_min: 0.5 to 1 (how far the text may shrink)")
        if bx.get("color") is not None and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(bx["color"])):
            errs.append(f"{q}.color: a colour #RRGGBB")
        if bx.get("size") is not None and (not _num(bx["size"]) or not 8 <= float(bx["size"]) <= 400):
            errs.append(f"{q}.size: px on the 1920 wide slide, 8 to 400")
        if bx.get("backing") is not None and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(bx["backing"])):
            errs.append(f"{q}.backing: a colour #RRGGBB")
    return errs


HEXC = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _hexc(v) -> bool:
    return isinstance(v, str) and bool(HEXC.match(v))


def _canvas_shape(sp, p):
    if not isinstance(sp, dict):
        return [f"{p}: an object {{kind, fill, line, line_w, radius}}"]
    errs = []
    if sp.get("kind", "rect") not in ("rect", "round", "ellipse"):
        errs.append(f"{p}.kind: rect, round or ellipse")
    for k in ("fill", "line"):
        if sp.get(k) is not None and not _hexc(sp[k]):
            errs.append(f"{p}.{k}: a colour #RRGGBB")
    if sp.get("line_w") is not None and (not _num(sp["line_w"]) or not 0 <= float(sp["line_w"]) <= 40):
        errs.append(f"{p}.line_w: px, 0 to 40")
    if sp.get("radius") is not None and (not _num(sp["radius"]) or not 0 <= float(sp["radius"]) <= 0.5):
        errs.append(f"{p}.radius: 0 to 0.5 of the shorter side")
    return errs


def _canvas_table(t, p):
    if not isinstance(t, dict) or not isinstance(t.get("rows"), list) or not t["rows"]:
        return [f"{p}: needs rows [{{h, cells: [{{t, fill, color, size, bold, font, align, span, borders}}]}}]"]
    errs = []
    cols = t.get("cols")
    if cols is not None and (not isinstance(cols, list) or not all(_num(c) and c > 0 for c in cols)):
        errs.append(f"{p}.cols: positive widths")
    if len(t["rows"]) > 60:
        errs.append(f"{p}.rows: at most 60")
    for i, r in enumerate(t["rows"]):
        cells = r.get("cells") if isinstance(r, dict) else None
        if not isinstance(cells, list):
            errs.append(f"{p}.rows[{i}].cells: a list")
            continue
        for j, c in enumerate(cells):
            q = f"{p}.rows[{i}].cells[{j}]"
            if not isinstance(c, dict):
                errs.append(f"{q}: an object")
                continue
            for k in ("fill", "color"):
                if c.get(k) is not None and not _hexc(c[k]):
                    errs.append(f"{q}.{k}: a colour #RRGGBB")
            if c.get("size") is not None and (not _num(c["size"]) or not 6 <= float(c["size"]) <= 200):
                errs.append(f"{q}.size: px, 6 to 200")
            if c.get("align") not in (None, "left", "center", "right"):
                errs.append(f"{q}.align: left, center or right")
            sp = c.get("span")
            if sp is not None and not (isinstance(sp, list) and len(sp) == 2 and all(isinstance(v, int) and v >= 1 for v in sp)):
                errs.append(f"{q}.span: [rows, columns], each 1 or more")
            for side, bd in (c.get("borders") or {}).items():
                if side not in ("t", "r", "b", "l") or not isinstance(bd, list) or len(bd) != 2 or not _num(bd[0]) \
                        or (bd[1] is not None and not _hexc(bd[1])):
                    errs.append(f"{q}.borders.{side}: [width px, #RRGGBB]")
    return errs


def _chart(b, p):
    errs = []
    if b.get("look") is not None:
        from . import office
        errs += office.check(b["look"], f"{p}.look")
    k = b.get("chart")
    if k not in charts.KINDS:
        return [f"{p}.chart: '{k}' not in {charts.KINDS}"]
    if k in charts.POINT_KINDS:
        return _points(b, p, bubble=k == "bubble")
    from . import charts_more
    if k in charts_more.NEW_KINDS:
        return charts_more.check(b, p) or _gaps(b, p)
    cats = b.get("categories", [])
    series = b.get("series") or ([{"values": b["values"]}] if "values" in b else [])
    if not series:
        errs.append(f"{p}: needs 'values' or 'series'")
    for si, s in enumerate(series):
        if len(s.get("values", [])) != len(cats):
            errs.append(f"{p}.series[{si}]: {len(s.get('values', []))} values for {len(cats)} categories")
    if k == "combo" and "stacked" in b and not isinstance(b["stacked"], bool):
        errs.append(f"{p}.stacked: true or false (true stacks the bar series under the line)")
    if k == "payback":
        if len(series) != 1:
            errs.append(f"{p}.values: a payback takes one series, the net cash flow per period (the cumulative line is computed)")
        elif not 2 <= len(cats) <= 24:
            errs.append(f"{p}.categories: a payback needs 2 to 24 periods, period 0 first")
        elif not all(_num(v) for v in series[0].get("values", [])):
            errs.append(f"{p}.values: every period needs a number (0 for a period with no cash flow)")
    if k == "dumbbell" and series:
        if len(series) != 2:
            errs.append(f"{p}.series: a dumbbell needs exactly 2 series (before, after), got {len(series)}")
        elif not any(_num(a) and _num(b) for a, b in zip(series[0].get("values", []), series[1].get("values", []))):
            errs.append(f"{p}.series: a dumbbell needs at least one category with both values")
    return errs or _gaps(b, p)


def _gaps(b, p) -> list[str]:
    """A null value is an empty place in the chart; not in a kind that works its figures out from all of them, and not a whole series."""
    cats, k = b.get("categories") or [], b["chart"]
    for si, s in enumerate(b.get("series") or [{"values": b.get("values") or []}]):
        vals = s.get("values") or []
        if vals and all(v is None for v in vals):
            return [f"{p}.series[{si}]: no numbers to draw"]
        if k in charts.WHOLE_KINDS and None in vals:
            return [f"{p}.series[{si}]: '{cats[vals.index(None)]}' has no value and a {k} is worked out from all of them; "
                    "give the figure, leave the category out, or use a column chart"]
    return []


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


def _tree(b, p):
    """An org tree: root {label, sub, accent, children [...]}, two levels under it, 1-8 boxes per level."""
    root = b.get("root")
    if not isinstance(root, dict) or not str(root.get("label", "")).strip():
        return [f"{p}.root: an org tree needs root {{label, sub, children}}"]
    errs = []
    kids = root.get("children") or []
    if not isinstance(kids, list) or len(kids) > 8:
        errs.append(f"{p}.root.children: a list of at most 8 boxes")
        return errs
    for i, c in enumerate(kids):
        q = f"{p}.root.children[{i}]"
        if not isinstance(c, dict) or not str(c.get("label", "")).strip():
            errs.append(f"{q}: each box needs a label")
            continue
        grand = c.get("children") or []
        if not isinstance(grand, list) or len(grand) > 8:
            errs.append(f"{q}.children: a list of at most 8 boxes")
            continue
        for k, g in enumerate(grand):
            if not isinstance(g, dict) or not str(g.get("label", "")).strip():
                errs.append(f"{q}.children[{k}]: each box needs a label")
            elif g.get("children"):
                errs.append(f"{q}.children[{k}].children: the tree draws two levels under the root; split a deeper chart over slides")
    return errs


# the list each drawing is made of (the kinds of diagrams_more check their own)
NEEDS = {"cycle": ("nodes",), "pyramid": ("levels",), "funnel": ("levels",), "process": ("steps",), "matrix": ("cells", "items"), "treemap": ("items",), "house": ("rows",), "layers": ("layers",)}


def _block(b, p):
    if not isinstance(b, dict):
        return [f"{p}: must be an object with a type"]
    t = b.get("type")
    if t not in blocks.TYPES:
        return [f"{p}.type: '{t}' not in {blocks.TYPES}"]
    if t == "chart":
        return _chart(b, p)
    if t == "diagram" and b.get("diagram") not in diagrams.KINDS:
        return [f"{p}.diagram: '{b.get('diagram')}' not in {diagrams.KINDS}"]
    if t == "diagram" and b.get("diagram") == "tree":
        return _tree(b, p)
    if t == "diagram" and b.get("diagram") == "panorama":
        from . import panorama
        return panorama.check(b, p)
    if t == "diagram" and b["diagram"] in NEEDS and not any(isinstance(b.get(k), list) and b[k] for k in NEEDS[b["diagram"]]):
        there = [k for k, v in b.items() if isinstance(v, list) and v]        # drawn anyway it would be one empty arrow with nothing to say so
        return [f"{p}: a {b['diagram']} is drawn from '{NEEDS[b['diagram']][0]}' and that list is empty" + (f"; found '{there[0]}'" if there else "")]
    if t == "diagram":
        from . import diagrams_more
        return diagrams_more.check(b, p)
    if t == "image":
        return _image(b, p, marks=True)
    if t == "image_cards":
        errs = []
        if b.get("frame") is not None and not isinstance(b["frame"], bool) and b["frame"] not in FRAME_KINDS:
            errs.append(f"{p}.frame: '{b['frame']}' must be bool or one of {FRAME_KINDS}")
        errs += [e for k, it in enumerate(b.get("items", [])) if isinstance(it, dict) and it.get("image")
                 for e in _image(it["image"], f"{p}.items[{k}].image")]
        return errs
    if t == "table":
        return _table(b, p)
    return []


def _table(b, p) -> list[str]:
    """columns: [{key, label, ...}], rows: [{key: value}], total: {key: value}. A model often writes
    columns as strings and rows as lists; say so instead of failing inside the renderer."""
    cols = b.get("columns")
    if not isinstance(cols, list) or not cols:
        return [f"{p}.columns: table needs columns, a list of {{key, label}} objects"]
    errs = [f"{p}.columns[{k}]: must be an object {{key, label}}, got {type(c).__name__} {str(c)[:30]!r}"
            for k, c in enumerate(cols) if not isinstance(c, dict) or not isinstance(c.get("key"), str)]
    rows = b.get("rows", [])
    if not isinstance(rows, list):
        errs.append(f"{p}.rows: must be a list of objects keyed by column key")
    else:
        errs += [f"{p}.rows[{k}]: must be an object keyed by column key, got {type(r).__name__}"
                 for k, r in enumerate(rows) if not isinstance(r, dict)][:5]
    if b.get("total") is not None and not isinstance(b["total"], dict):
        errs.append(f"{p}.total: must be an object keyed by column key")
    return errs


# Fields that name a style token (a card style, a tone, an alignment). They are written into HTML
# class and style attributes, and the PPTX builder reads the HTML back, so they are plain words only.
TOKEN_KEYS = ("style", "tone", "align", "panel", "frame", "icon_tone", "surface")
TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
LANG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}\Z")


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


def sizes(spec: dict) -> list[str]:
    """What server mode refuses on size alone, checked after data binding and before Chrome."""
    errs = []
    deck = spec.get("kind", "deck") == "deck"
    rows_cap = MAX_DECK_TABLE_ROWS if deck else MAX_DOC_TABLE_ROWS

    def walk(o, p, key=""):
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
                    walk(v, f"{p}.{k}", k)
        elif isinstance(o, list):
            cap = MAX_BLOCKS if key in OWN_CAP else MAX_POINTS if key in POINT_LISTS else MAX_LIST
            if len(o) > cap and key not in OWN_CAP:
                errs.append(f"{p}: {len(o)} items, the limit is {cap}")
            for i, v in enumerate(o[:cap]):
                walk(v, f"{p}[{i}]")
        elif isinstance(o, str) and len(o) > MAX_TEXT and not o.startswith("data:"):
            errs.append(f"{p}: {len(o)} characters, the limit is {MAX_TEXT}")

    for key in ("meta", "slides", "body"):
        if key in spec:
            walk(spec[key], key, key)
    return errs
