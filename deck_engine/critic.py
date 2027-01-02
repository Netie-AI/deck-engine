"""Governance. Browser measurements + spec facts -> issues, a score, and pass/fail.

fail = the deck must not ship (overflow, text off the slide, unreadable text, missing title,
placeholder left in). warn = a designer would fix it (empty areas, no source, weak title,
same layout three times in a row)."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import aesthetic as AE
from . import archetypes as ARCH
from . import craft_critic as CC
from . import story
from . import textgate as TG
from .grounding import missing_result_ids
from .marks import nameless
from .util import plain

BANNED = ["赋能", "极致", "重磅", "行业领先", "颠覆", "打造", "助力", "抓手", "全方位", "world-class", "best-in-class", "cutting-edge", "synergy",
          "revolutionary", "game-changing", "leverage synergies"]
# Template guidance never ships either (measured on real review decks: "click to add" prompts and
# fill-in instructions left on the page).
PLACEHOLDER = re.compile(r"\b(TODO|TBD|XXX|lorem ipsum)\b|\?\?\?|【待补】|待填写|待补充|\{\{[^{}]*\}\}"
                         r"|\bclick to (add|edit|enter)\b|单击此处|点击此处(添加|输入|编辑)|此处(输入|填写|添加)|请在此(输入|填写)", re.I)
# **bold** and ==highlight== are real marks; a leftover pair-half prints as words (page_flaws.mark).
_MARK_PAIR = ((re.compile(r"\*\*(.+?)\*\*"), r"\1"), (re.compile(r"==(.+?)=="), r"\1"), (re.compile(r"\{\{[^{}]*\}\}"), "x"))
_MARK_LEFT = re.compile(r"\*\*|==|\{\{|\}\}")
EMPTY_BLOCKS = {"cards", "kpis", "bullets", "events", "image_cards"}


def leftover_mark(s: str) -> str:
    """The mark a reader would see. Paired **bold** / ==highlight== / {{name}} are not leftovers."""
    t = s or ""
    for rx, rep in _MARK_PAIR:
        t = rx.sub(rep, t)
    m = _MARK_LEFT.search(t)
    return m.group(0) if m else ""


def empty_block(b: dict) -> bool:
    """A block that claims to hold items but holds none. A dropped section, not a sparse page."""
    t = b.get("type")
    if t in EMPTY_BLOCKS:
        rows = b.get("rows") or []
        items = [x for r in rows if isinstance(r, dict) for x in (r.get("items") or [])] if rows else (b.get("items") or [])
        return not items
    return t == "table" and not (b.get("rows") or b.get("body"))
# Patterns that mark generated text in Chinese and English work reports (web study of de-AI guides and
# real 周报/复盘 decks): staged openers, formula endings, contrast frames, list lead-ins, vague sizes.
AI_TELLS = [(re.compile(p), why) for p, why in (
    (r"随着.{1,16}的(快速|不断|持续|深入)发展", "a staged opener"),
    (r"未来可期|任重道远|砥砺前行|再创佳绩|扬帆起航", "a formula ending"),
    (r"不是.{1,14}而是", "a not-X-but-Y frame"),
    (r"以下几点|如下几个方面", "a list lead-in"),
    (r"进行(了)?(优化|分析|部署|推进|处理|调整)", "a padded verb (write the verb itself)"),
    (r"充分体现|有力支撑|显著提升|大幅提升|全面提升|深度融合", "a size word with no number"),
    (r"\bnot (just|only) .{1,30}\bbut\b", "a not-X-but-Y frame"),
    (r"\b(in today's|in the ever-evolving|it's worth noting|delve into)\b", "a staged phrase"),
)]
QUESTION = re.compile(r"[?？]\s*$")
DATA_BLOCKS = {"chart", "kpis", "table"}
# plot height floors (px on the 1920 canvas) for charts whose value axis runs up the page; the shipped
# decks' smallest is a 115px column chart in a dense panel
SQUEEZED_WARN, SQUEEZED_FAIL = 110, 90
CONTENT_FAMILIES = {"dashboard", "evidence", "table", "image", "diagram", "grid", "split", "panels"}
VISUAL_FULL_LAYOUTS = {"cover", "hero_image", "section", "quote", "statement"}


def _spec_visuals(slide: dict) -> dict:
    """Fallback visual count from the spec when critic.review is called without a browser measurement."""
    icons = images = charts = diagrams = tables = kpis = image_cards = steps = 0
    if isinstance(slide.get("image"), dict) and (slide["image"].get("src") or slide["image"].get("art")):
        images += 1
    if slide.get("layout") in ("cover", "hero_image") and not images:
        images += 1  # cover always renders pack hero art when no image is given
    if slide.get("big"):
        kpis += 1
    for f in slide.get("facts") or []:
        kpis += 1
        if isinstance(f, dict) and f.get("icon"):
            icons += 1
    for k in slide.get("kpis") or []:
        kpis += 1
        if isinstance(k, dict) and k.get("icon"):
            icons += 1
    for it in slide.get("items") or []:
        if isinstance(it, dict) and it.get("icon"):
            icons += 1
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "chart":
            charts += 1
        elif t == "diagram":
            diagrams += 1
            for stp in (b.get("steps") or b.get("layers") or []):
                if isinstance(stp, dict) and stp.get("icon"):
                    icons += 1
        elif t == "table":
            tables += 1
        elif t == "kpis":
            its = b.get("items") or []
            kpis += max(len(its), 1)
            icons += sum(1 for x in its if isinstance(x, dict) and x.get("icon"))
        elif t == "big_number":
            kpis += 1
        elif t == "image":
            images += 1
        elif t == "image_cards":
            its = b.get("items") or []
            image_cards += len(its)
            images += len(its)
            icons += sum(1 for x in its if isinstance(x, dict) and x.get("icon"))
        elif t == "timeline":
            steps += len(b.get("items") or [])
        elif t in ("cards", "bullets", "events"):
            rows = b.get("rows") or []
            its = [x for r in rows if isinstance(r, dict) for x in (r.get("items") or [])] if rows else (b.get("items") or [])
            icons += sum(1 for x in its if isinstance(x, dict) and x.get("icon"))
            if t == "cards":
                charts += sum(1 for x in its if isinstance(x, dict) and isinstance(x.get("chart"), dict))
    tot = icons + images + charts + diagrams + tables + kpis + image_cards + steps
    return {"icons": icons, "images": images, "charts": charts, "diagrams": diagrams, "tables": tables,
            "kpis": kpis, "image_cards": image_cards, "steps": steps, "total": tot,
            "rich": icons + images + image_cards}


def _visual_exempt(slide: dict) -> bool:
    ex = slide.get("visual_exempt")
    if isinstance(ex, str) and ex.strip():
        return True
    if ex is True and isinstance(slide.get("visual_exempt_reason"), str) and slide["visual_exempt_reason"].strip():
        return True
    return False


def _visual_hint(slide: dict, content: bool) -> str:
    btypes = {b.get("type") for b in (slide.get("blocks") or []) if isinstance(b, dict)}
    if btypes & {"cards", "bullets", "events"}:
        return "slide has 0 visuals; add an icon to each card or item (or set auto_icons: true), or add a chart or image"
    if not content:
        return "slide has 0 visuals; add an image or generated art, a big number, or set visual_exempt with visual_exempt_reason"
    return "slide has 0 visuals; add an icon, image, chart, diagram or KPI tile"


def png_empty_report(png_bytes: bytes) -> dict:
    """Measure ink-free 20px cells (luminance range < 30 at 640x360) and largest empty rectangle (check C16)."""
    return AE.empty_report(png_bytes)


def _is_claim(title: str) -> bool:
    t = plain(title).strip()
    if not t:
        return False
    if re.search(r"\d", t):
        return True
    cjk = sum(1 for ch in t if "一" <= ch <= "鿿")
    if cjk > len(t) * 0.5:
        return len(t) >= 10 or "：" in t or ":" in t
    return len(t.split()) >= 6



_UNIT_FAMILIES = (
    ("percent", re.compile(r"%|百分|占比|比率|rate|ratio|margin|share|pct", re.I)),
    ("currency", re.compile(r"\$|¥|€|£|\bUSD\b|\bRMB\b|\bSGD\b|\bRM\b|万元|亿元|元|营收|收入|金额|revenue|cost|price|arr|mrr", re.I)),
    ("time", re.compile(r"\b(ms|sec|secs|min|mins|hours?|days?|weeks?|months?)\b|天|小时|分钟|周期", re.I)),
    ("distance", re.compile(r"\b(km|m|mm|cm|miles?)\b|公里|千米", re.I)),
)


def _unit_family(text: str) -> str:
    t = str(text or "").strip()
    if not t:
        return ""
    for fam, rx in _UNIT_FAMILIES:
        if rx.search(t):
            return fam
    return ""


def _chart_mixed_units(block: dict) -> str:
    """Return an explanation if a single chart axis mixes incompatible unit families (e.g. % and $)."""
    if not isinstance(block, dict) or block.get("type") != "chart":
        return ""
    if block.get("dual_axis") or block.get("y2_label") or block.get("secondary_axis"):
        return ""
    series = block.get("series") or []
    cats = block.get("categories") or block.get("labels") or []
    axis_fams: dict[str, set[str]] = {}
    for s in series:
        if not isinstance(s, dict):
            continue
        ax = str(s.get("axis") or s.get("y_axis") or "left")
        label = " ".join(str(s.get(k) or "") for k in ("unit", "format", "name", "label"))
        fam = _unit_family(label)
        if fam:
            axis_fams.setdefault(ax, set()).add(fam)
        for v in s.get("values") or s.get("data") or []:
            if isinstance(v, str):
                vf = _unit_family(v)
                if vf:
                    axis_fams.setdefault(ax, set()).add(vf)
    for ax, fams in axis_fams.items():
        if len(fams) >= 2:
            return f"chart axis '{ax}' mixes units ({', '.join(sorted(fams))}); use one unit per axis or split into two charts"
    # Single-series or multi-series chart whose category labels themselves encode different units (e.g. 'Margin (%)' vs 'Revenue ($k)')
    if cats:
        cat_fams = {_unit_family(c) for c in cats if isinstance(c, str)} - {""}
        if len(cat_fams) >= 2 and ("percent" in cat_fams and "currency" in cat_fams):
            return f"chart categories mix incompatible units ({', '.join(sorted(cat_fams))}) on one axis"
    return ""


def _canvas_box_issues(slide: dict) -> list[dict]:
    """Fail gates on canvas boxes: overlapping text/KPI/title/badge boxes and squished narrow columns."""
    out: list[dict] = []
    boxes = [b for b in (slide.get("boxes") or []) if isinstance(b, dict)]
    if not boxes:
        return out
    text_boxes = []
    for b in boxes:
        role = str(b.get("role") or "").lower()
        if role in ("picture", "image", "bg", "background", "decor", "decoration", "accent", "line", "divider"):
            continue
        if b.get("image") and not b.get("text") and not b.get("block"):
            continue
        try:
            x, y, w, h = float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"])
            opacity = b.get("opacity", 1)
            opacity = 1.0 if opacity is None or opacity == "" else float(opacity)
            size = b.get("size")
            size = 0.0 if size is None or size == "" else float(size)
        except (KeyError, TypeError, ValueError):
            continue
        if w <= 0 or h <= 0 or (w * h) > 0.72:
            continue
        if opacity < 0.85 or size >= 100:
            continue
        txt = plain(" ".join(_strings(b.get("text") or b.get("block") or b.get("title") or ""))).strip()
        if not txt:
            continue
        # Minimum column width gate (~86px on 1920px canvas) for prose/body columns, allowing short chart/timeline ticks
        if w < 0.045 and len(txt) >= 10:
            out.append({
                "rule": "narrow_column",
                "severity": "fail",
                "msg": f"box '{b.get('id') or role or 'text'}' width {w:.3f} is below 0.045 floor for '{txt[:24]}'",
            })
        text_boxes.append((b, x, y, w, h, txt))
    for idx, (ba, ax, ay, aw, ah, ta) in enumerate(text_boxes):
        for bb, bx, by, bw, bh, tb in text_boxes[idx + 1:]:
            iw = min(ax + aw, bx + bw) - max(ax, bx)
            ih = min(ay + ah, by + bh) - max(ay, by)
            if iw > 0 and ih > 0:
                area_a, area_b = aw * ah, bw * bh
                share = (iw * ih) / max(1e-9, min(area_a, area_b))
                # Both boxes carry text, so one inside the other is text on text.
                tiny_badge_pair = max(len(ta), len(tb)) <= 6 and min(area_a, area_b) < 0.015
                if share > 0.08 and not tiny_badge_pair:
                    out.append({
                        "rule": "box_overlap",
                        "severity": "fail",
                        "msg": f"boxes '{ba.get('id') or ta[:18]}' and '{bb.get('id') or tb[:18]}' overlap by {share:.0%}",
                    })
                    if len(out) >= 6:
                        return out
    return out



def _truncated_repeat(title: str, text: str) -> bool:
    """True when a card title is a cut-off copy of the sentence printed under it."""
    a = " ".join(str(title or "").split())
    b = " ".join(str(text or "").split())
    if len(a) < 8 or len(b) < len(a) + 4 or not b.startswith(a):
        return False
    if a[-1] in "。.!！?？;；:：" and not (a[-1] == "." and len(a) > 1 and a[-2].isdigit()):
        return False
    return True


def _repeat_card_issues(slide: dict) -> list[dict]:
    out: list[dict] = []
    blocks = list(slide.get("blocks") or [])
    for box in slide.get("boxes") or []:
        if isinstance(box, dict) and isinstance(box.get("block"), dict):
            blocks.append(box["block"])
    for b in blocks:
        if not isinstance(b, dict):
            continue
        for it in b.get("items") or []:
            if isinstance(it, dict) and _truncated_repeat(it.get("title") or "", it.get("text") or ""):
                out.append({
                    "rule": "repeated_card_text",
                    "severity": "fail",
                    "msg": f"card title '{str(it.get('title') or '')[:28]}' is a truncated copy of the text under it",
                })
    return out


def _review_inner(info: dict, measured: list[dict], fits: list[dict], spec: dict, craft_doms: list[dict] | None = None, pngs: list[bytes] | None = None) -> dict:
    spec = info.get("_adapted_spec") or spec
    slides = spec.get("slides") or []
    target = info["coverage_target"]
    out = []
    fams = [s["family"] for s in info["slides"]]
    plot = story.check(spec)
    live_talk = bool(info.get("live_talk") or spec.get("live_talk") or (spec.get("style") or {}).get("live_talk"))
    vqc = spec.get("visual_qc") or (spec.get("style") or {}).get("visual_qc") or info.get("visual_qc", "warn")
    if live_talk:
        vqc = "off"
    craft_kind = None if vqc == "off" else info.get("craft")
    vmin = 0 if vqc == "off" else int(info.get("visual_min", 1))
    vtarget = None if vqc == "off" else info.get("visual_target")
    vfail = None if vqc == "off" else info.get("visual_fail")
    ifmax = None if vqc == "off" else info.get("ink_free_max")
    lermax = None if vqc == "off" else info.get("ler_max")
    vshare_target = 0.0 if vqc == "off" else float(
        spec.get("visual_share") if spec.get("visual_share") is not None
        else (spec.get("style") or {}).get("visual_share", info.get("visual_share", 0.80))
    )
    word_limit = info.get("word_limit")
    slide_visuals: list[dict] = []
    ungrounded: dict[int, list[dict]] = {}
    if (spec.get("meta") or {}).get("require_result_id"):
        for miss in missing_result_ids(spec):
            ungrounded.setdefault(int(miss["slide"]), []).append(miss)
    for rec, m in zip(info["slides"], measured):
        i = rec["i"]
        s = slides[i]
        issues = list(m["issues"]) + plot["slides"].get(i, []) + (rec.get("pre_issues") or [])
        if rec.get("invented"):   # never invent words: a layout shows only what the spec gave it
            ex = "; ".join(f'"{t[:40]}"' for t in rec["invented"][:3])
            zh = str((spec.get("meta") or {}).get("lang", "")).startswith("zh")
            issues.append({"rule": "invented_text", "severity": "fail" if zh else "warn",   # English sample copy on a Chinese deck always fails
                           "msg": f"layout '{rec['layout']}' shows {len(rec['invented'])} text(s) the spec never gave it ({ex}); "
                                  f"give it enough items of your own, or pick another layout"})
        met = m["metrics"]
        vis = met.get("visuals") or _spec_visuals(s)
        met["visuals"] = vis
        slide_visuals.append(vis)
        content = rec["family"] in CONTENT_FAMILIES
        is_arch = rec["layout"] in ARCH.ALL_ARCHETYPES
        # visual_min: block dull text-only content slides (and bare full-bleed slides unless exempted with a reason)
        needs_visual = content or rec["layout"] in VISUAL_FULL_LAYOUTS or is_arch
        if vmin > 0 and needs_visual and vis["total"] < vmin and not _visual_exempt(s):
            sev = "fail" if vqc == "strict" else "warn"
            issues.append({"rule": "visual_min", "severity": sev, "msg": _visual_hint(s, content)})
        # visual_target: preset-level visual density floor (e.g. >= 12 on huawei-dense, >= 6 on pitch-light)
        check_target = (content or rec["layout"] in ARCH.SET_A) and rec["layout"] not in ("cover", "hero_image", "sky-banner-cover", "section")
        if vtarget and check_target and vis["total"] < vtarget and not _visual_exempt(s):
            sev = "fail" if (vqc == "strict" and vfail and vis["total"] < vfail) else "warn"
            issues.append({"rule": "visual_target", "severity": sev,
                           "msg": f"slide carries {vis['total']} visual elements; preset '{info['style'].get('preset')}' targets >= {vtarget} (icons, badges, chips, rings, charts or images)"})
        # empty_area (C16): ink-free 20px cells (luminance range < 30 at 640x360) and largest empty rectangle
        er = met.get("empty_report")
        if not craft_kind and er is not None and (ifmax is not None or lermax is not None) and check_target and rec["layout"] not in ("closing", "glass-card-agenda") and not _visual_exempt(s):
            ifs, ler = er["ink_free_share"], er["largest_empty_rect"]
            over_ifs = ifmax is not None and ifs > ifmax
            over_ler = lermax is not None and ler > lermax
            if over_ifs or over_ler:
                sev = "fail" if (vqc == "strict" and ((ifmax is not None and ifs > ifmax + 0.10) or (lermax is not None and ler > lermax + 0.05))) else "warn"
                issues.append({"check": "C16", "rule": "empty_area", "severity": sev,
                               "msg": f"ink-free share {ifs:.2f} (max {ifmax}) / largest empty rect {ler:.3f} (max {lermax}); add structured rows, viz bands, charts or imagery"})
        if craft_kind and craft_doms and i < len(craft_doms) and not _visual_exempt(s):
            png_i = pngs[i] if (pngs and i < len(pngs)) else None
            issues.extend(CC.evaluate_slide(
                craft_kind, s, rec, craft_doms[i], vis["total"], er, png_i,
                palette_hexes=info.get("palette_hexes") or (),
            ))
        if word_limit and content and not live_talk:
            wc = story.word_count(s)
            met["words"] = wc
            if wc > round(word_limit * 1.45):
                issues.append({"rule": "word_density", "severity": "warn",
                               "msg": f"slide carries about {wc} words (preset target <= {word_limit}); cut prose or move detail into structured tiles"})
        # fonts
        if met["min_font"] is not None and met["min_font"] < 13.5:
            issues.append({"rule": "min_font", "severity": "fail", "msg": f"text at {met['min_font']}px; floor is 14px on a 1920 canvas"})
        if met["min_prose"] is not None and met["min_prose"] < 15.5:
            issues.append({"rule": "min_prose", "severity": "warn", "msg": f"running text at {met['min_prose']}px; prose reads best at 16px or more"})
        # two texts on each other, or text on busy art
        rects = met.get("text_rects") or []
        for a, b, share in TG.overlaps(rects)[:3]:
            issues.append({"rule": "text_overlap", "severity": "fail",
                           "msg": f"text \"{a['t']}\" and \"{b['t']}\" overlap by {share:.0%} of the smaller; move or drop one"})
        art = TG.on_art(s)
        for r in art[:3]:
            issues.append({"rule": "text_on_art", "severity": "fail",
                           "msg": f"text \"{r['t']}\" sits on busy art (spread {r['std']}, edges {r['edges']:.0%}); "
                                  f"put it on a flat area or give it a card"})
        met.pop("text_rects", None)
        # titles
        if content:
            if not s.get("title"):
                issues.append({"rule": "title", "severity": "fail", "msg": "content slide has no title"})
            elif met["title_lines"] > 2:
                issues.append({"rule": "title", "severity": "fail", "msg": f"title runs {met['title_lines']} lines; cap is 2"})
            elif not _is_claim(s["title"]):
                issues.append({"rule": "action_title", "severity": "warn", "msg": "title reads like a topic label; state the finding (a claim with a number or verb)"})
            # data must cite
            if any(b["type"] in DATA_BLOCKS for b in (rec.get("blocks") or [])) and not s.get("source"):
                issues.append({"rule": "source", "severity": "warn", "msg": "numbers on this slide have no source line"})
            # emptiness (standard block layouts; Set A/B archetypes use PNG flat_area + visual_target directly)
            if not is_arch:
                if met["coverage"] is not None and met["coverage"] < target:
                    issues.append({"rule": "coverage", "severity": "warn", "msg": f"content covers {met['coverage']:.0%} of the body; target for this density is {target:.0%}"})
                hole = met.get("empty_rect")
                if hole and hole["share"] >= 0.10 and hole["w"] >= 240 and hole["h"] >= 160:
                    where = _where(hole)
                    issues.append({"rule": "empty_area", "severity": "fail" if hole["share"] >= 0.30 and info["style"]["density"] == "packed" else "warn",
                                   "msg": f"a blank {hole['w']}x{hole['h']}px area ({hole['share']:.0%} of the body) at the {where}; "
                                          f"put evidence there (a chart, a table column, numbers with one-line reasons) or give the space to a neighbour"})
                elif met["empty_square_px"] >= 400:
                    issues.append({"rule": "empty_area", "severity": "warn", "msg": f"an empty square of {met['empty_square_px']}px; fill it or tighten the layout"})
                floor = story.PACKED.get(info["style"]["density"])
                if floor:
                    d = story.density(s)
                    met["density"] = d
                    if d["zones"] < floor["zones"] or d["units"] < floor["units"]:
                        issues.append({"rule": "thin", "severity": "warn",
                                       "msg": f"{d['zones']} zones, {d['numbers']} numbers, {d['chars']} characters of text "
                                              f"({d['units']} units); a {info['style']['density']} page carries {floor['zones']}+ zones and "
                                              f"{floor['units']}+ units"})
        # a chart squeezed into a strip (under a table, beside a tall list): its steps are too small to read
        for p in met.get("chart_plots") or []:
            if p["h"] < SQUEEZED_WARN:
                issues.append({"rule": "squeezed_chart", "severity": "fail" if p["h"] < SQUEEZED_FAIL else "warn",
                               "msg": f"the {p['chart']} chart's plot is {p['h']}px tall (floor {SQUEEZED_WARN}px); give it room: "
                                      f"put it beside the table instead of under it, cut table rows or the chart's note, or drop a block"})
        # fit shrink
        for f in fits:
            if f["slide"] == i and (f["fit"] < 0.85 or not f.get("ok", True)):
                issues.append({"rule": "shrunk", "severity": "warn" if f["ok"] else "fail",
                               "msg": f"text in {f.get('where') or f['cls'].split(' ')[0]} shrunk to {f['fit']:.0%}" + ("" if f["ok"] else " and still overflows")})
        # words
        text = " ".join(plain(x) for x in _strings(s))
        raw = " ".join(x for x in _strings(s) if isinstance(x, str))
        if hit := leftover_mark(raw):
            issues.append({"rule": "mark", "severity": "fail",
                           "msg": f"\"{hit}\" is printed as words; wrap the words as **bold** or ==highlight==, or drop the marks"})
        if PLACEHOLDER.search(text):
            issues.append({"rule": "placeholder", "severity": "fail", "msg": f"placeholder text left in: '{PLACEHOLDER.search(text).group(0)}'"})
        for b in s.get("blocks") or []:
            if isinstance(b, dict) and empty_block(b):
                issues.append({"rule": "empty_block", "severity": "fail",
                               "msg": f"the {b.get('type')} block has no items; fill it or drop it"})
            if isinstance(b, dict):
                if mixed := _chart_mixed_units(b):
                    issues.append({"rule": "mixed_chart_units", "severity": "fail", "msg": mixed})
                if b.get("type") == "table":
                    cols = b.get("headers") or b.get("columns") or ((b.get("rows") or [[]])[0] if isinstance((b.get("rows") or [None])[0], (list, dict)) else [])
                    if isinstance(cols, (list, dict)) and len(cols) > 10:
                        issues.append({"rule": "narrow_column", "severity": "fail",
                                       "msg": f"table has {len(cols)} columns; split or trim to avoid squished columns"})
        for box in s.get("boxes") or []:
            if isinstance(box, dict) and isinstance(box.get("block"), dict):
                if mixed := _chart_mixed_units(box["block"]):
                    issues.append({"rule": "mixed_chart_units", "severity": "fail", "msg": mixed})
        issues.extend(_canvas_box_issues(s))
        issues.extend(_repeat_card_issues(s))
        for miss in ungrounded.get(i, []):
            issues.append({"rule": "ungrounded", "severity": "fail",
                           "msg": miss.get("text") or "data slide has no SQL result id"})
        issues += [{"rule": rule, "severity": "warn", "msg": msg} for rule, msg in nameless(s)]
        for w in BANNED:
            if w.lower() in text.lower():
                issues.append({"rule": "banned_word", "severity": "warn", "msg": f"marketing word '{w}'; say what was done instead"})
        for rx, why in AI_TELLS:
            m = rx.search(text)
            if m:
                issues.append({"rule": "ai_tell", "severity": "warn",
                               "msg": f"'{m.group(0)}' is {why}; state the fact, the number and who did it"})
        blocks = s.get("blocks") or []
        heads = [s.get("title", "")] + [b.get("title", "") for b in blocks if isinstance(b, dict)]
        heads += [it.get("title", "") for b in blocks if isinstance(b, dict)
                  for it in (b.get("items") or []) if isinstance(it, dict)]
        q = next((plain(h) for h in heads if isinstance(h, str) and QUESTION.search(plain(h))), None)
        if q:
            issues.append({"rule": "question_head", "severity": "warn",
                           "msg": f"heading '{q[:30]}' is a question; a report states the answer as the heading"})
        rep = _repeats(s)
        if rep:
            issues.append({"rule": "repeat", "severity": "warn",
                           "msg": f"{rep} appears in {_repeats(s, True)} blocks; show each figure once, in the graphic that proves it"})
        # rhythm
        if i >= 2 and fams[i] == fams[i - 1] == fams[i - 2] and fams[i] in CONTENT_FAMILIES and fams[i] != "panels":
            issues.append({"rule": "rhythm", "severity": "warn", "msg": f"third '{fams[i]}' slide in a row; vary the layout"})
        fails = sum(1 for x in issues if x["severity"] == "fail")
        warns = sum(1 for x in issues if x["severity"] == "warn")
        out.append({"i": i, "layout": rec["layout"], "family": rec["family"], "title": plain(rec.get("title", ""))[:90],
                    "score": max(0, 100 - 25 * fails - 6 * warns), "issues": issues, "metrics": met})
    deck_issues = list(plot["deck"])
    unloaded = [str(x) for x in (info.get("unloaded_faces") or [])]
    if unloaded:
        deck_issues.append({"check": "C1", "rule": "font_fallback", "severity": "fail",
                            "msg": f"requested font family not loaded: {', '.join(unloaded)}"})
    if craft_kind and craft_doms:
        repo_root = Path(__file__).resolve().parent.parent
        deck_issues.extend(CC.evaluate_deck(craft_kind, [r["layout"] for r in info["slides"]], craft_doms, repo_root=repo_root))
    n_slides = len(slides)
    rich_slides = sum(1 for v in slide_visuals if v.get("rich", 0) > 0)
    visual_share = round(rich_slides / max(n_slides, 1), 3)
    is_exemplar_lib = any(isinstance(s, dict) and s.get("exemplar") for s in slides)
    if (vshare_target > 0 and n_slides >= 2 and not live_talk and not spec.get("visual_exempt")
            and not is_exemplar_lib and visual_share + 1e-6 < vshare_target):
        deck_issues.append({
            "rule": "visual_share",
            "severity": "warn",
            "msg": (f"only {rich_slides} of {n_slides} slides ({visual_share:.0%}) carry an icon or image "
                    f"(target {vshare_target:.0%}); add icons to cards/KPIs (or set auto_icons: true) or add an image"),
        })
    total_fail = sum(1 for s in out for x in s["issues"] if x["severity"] == "fail") + sum(1 for x in deck_issues if x["severity"] == "fail")
    deck_warns = sum(1 for x in deck_issues if x["severity"] == "warn")
    score = round(max(0, sum(s["score"] for s in out) / max(len(out), 1) - 3 * deck_warns - 25 * sum(1 for x in deck_issues if x["severity"] == "fail")), 1)
    return {"ok": total_fail == 0, "score": score, "fails": total_fail,
            "warns": sum(1 for s in out for x in s["issues"] if x["severity"] == "warn") + deck_warns,
            "deck_issues": deck_issues, "ghost_deck": plot["ghost"], "story_structure": plot.get("structure"),
            "visual_share": visual_share, "slides": out}


def _repeats(slide, count=False):
    """A figure (3+ digits, or with % or a decimal point) shown in three or more blocks."""
    seen = {}
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict) or b.get("type") == "table":   # a table is the lookup detail, not a repeat
            continue
        toks = set(re.findall(r"\d[\d,]*\.\d+%?|\d[\d,]*%|\d{3,}(?:,\d{3})*", " ".join(plain(x) for x in _strings(b))))
        for t in toks:
            if re.fullmatch(r"(19|20)\d\d", t):      # years label things; they are not claims
                continue
            seen[t] = seen.get(t, 0) + 1
    hit = max(seen.items(), key=lambda kv: kv[1], default=(None, 0))
    if hit[1] >= 3:
        return hit[1] if count else hit[0]
    return 0 if count else None


def _where(r):
    cx, cy = r["x"] + r["w"] / 2, r["y"] + r["h"] / 2
    v = "top" if cy < 420 else "bottom" if cy > 700 else "middle"
    h = "left" if cx < 700 else "right" if cx > 1220 else "centre"
    return f"{v} {h}" if (v, h) != ("middle", "centre") else "centre"


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("src", "art", "image", "pack", "layout", "type", "chart", "diagram", "key", "format", "style"):
                continue
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


_LOG = logging.getLogger(__name__)


def _fallback_report(info: dict, spec: dict, exc: Exception) -> dict:
    slides_in = (info or {}).get("slides") or (spec or {}).get("slides") or []
    out = [{
        "i": i,
        "layout": r.get("layout", "unknown") if isinstance(r, dict) else "unknown",
        "family": r.get("family", "") if isinstance(r, dict) else "",
        "title": plain(r.get("title", ""))[:90] if isinstance(r, dict) else "",
        "score": 0,
        "issues": [],
        "metrics": {},
    } for i, r in enumerate(slides_in)]
    msg = f"critic skipped after internal error: {type(exc).__name__}: {exc}"
    _LOG.warning(msg)
    fails = 1
    return {
        "ok": False,
        "score": 0.0,
        "fails": fails,
        "warns": 0,
        "unreviewed": True,
        "deck_issues": [{"rule": "critic_error", "severity": "fail", "msg": msg}],
        "ghost_deck": [],
        "story_structure": None,
        "visual_share": 0.0,
        "slides": out,
    }


def review(info: dict, measured: list[dict], fits: list[dict], spec: dict, craft_doms: list[dict] | None = None, pngs: list[bytes] | None = None) -> dict:
    """Run governance review, logging a warning instead of aborting a finished deck on an internal critic error."""
    try:
        return _review_inner(info, measured, fits, spec, craft_doms=craft_doms, pngs=pngs)
    except Exception as exc:
        return _fallback_report(info, spec, exc)

