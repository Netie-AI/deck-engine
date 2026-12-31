"""A bound deck spec rebuilt on real KB templates: every page full, like the template it came from.

    reuse > adapt > generate (docs/KB-ORCHESTRATION.md). For each slide:
    1. rich content: the slide's words plus groups read from its own table rows and chart points
       (header = category, kpi = its value, label and body = its other cells), so every figure is a cell
    2. pick: kb.candidates ranks local templates (the 49 cut by hand plus everything kb_extract wrote) for
       that content; a template is used once per deck; pages with a chart or table prefer templates with
       a chart or table slot, and the native block goes into that slot
    3. write: every text slot gets words in reading order, by role, cut to the slot's char budget
       (a model rewrites them when one is set up: one small JSON call per slide, numbers checked
       against the material, repaired once, rules if it still fails)
    4. compose: a canvas slide (blank art + native text boxes + native chart/table) that the engine
       renders and governs like any other slide; an editable template also gets the native slide
       (kb_extract.fill_native: the template's own shapes, fonts and colours) in native/

    python -m deck_engine.studio.kb_deck examples/hc-review-zh.json --store ~/.deck-studio -o out/hc-kb

Company templates stay in the store: the output folder is the user's, never the repo (law 2).
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
from pathlib import Path

from .. import textgate as TG
from . import kb, kb_label, restyle

NUM = re.compile(r"-?\d+(?:[.,]\d+)*%?")
PUNCT = "，。；;,、：:）) "


def _fmt(v, unit: str = "", decimals: int | None = None) -> str:
    if isinstance(v, (int, float)):
        d = 1 if decimals is None else decimals
        s = f"{v:,.{d}f}" if isinstance(v, float) or d else f"{v:,}"
        if "." in s:
            s = s.rstrip("0").rstrip(".") if decimals is None else s
        return f"{s}{unit}"
    return str(v)


def groups_of(slide: dict) -> list[dict]:
    """One group per table row or chart point: {header, kpi, label, body}, every number a cell."""
    out: list[dict] = []
    for b in slide.get("blocks") or []:
        if b.get("type") == "table" and b.get("rows"):
            cols = b.get("columns") or []
            keys = [c["key"] if isinstance(c, dict) else c for c in cols]
            labs = {(c["key"] if isinstance(c, dict) else c): (c.get("label", c["key"]) if isinstance(c, dict) else c) for c in cols}
            fmt = {c["key"]: c for c in cols if isinstance(c, dict)}
            for r in b["rows"][:8]:
                name_k = next((k for k in keys if isinstance(r.get(k), str)), keys[0] if keys else None)
                nums = [k for k in keys if isinstance(r.get(k), (int, float))]
                if not name_k or not nums:
                    continue
                def cell(k):
                    c = fmt.get(k, {})
                    unit = "%" if c.get("format") == "pct" else (c.get("unit") or "")
                    v = r[k]
                    s = _fmt(v, unit, c.get("decimals"))
                    return ("+" + s) if c.get("format") == "delta" and isinstance(v, (int, float)) and v > 0 else s
                kk = next((k for k in nums if fmt.get(k, {}).get("format") == "delta"), nums[0])
                rest = [k for k in nums if k != kk]
                out.append({"header": str(r[name_k]), "kpi": cell(kk), "kpi_label": re.sub(r"\(.*?\)|（.*?）", "", labs.get(kk, "")),
                            "label": f"{re.sub(r'[(（].*?[)）]', '', labs.get(rest[0], ''))} {cell(rest[0])}" if rest else "",
                            "body": "，".join(f"{re.sub(r'[(（].*?[)）]', '', labs.get(k, ''))}{cell(k)}" for k in rest[:3])})
            if out:
                return out
    for b in slide.get("blocks") or []:
        if b.get("type") == "chart" and b.get("categories") and (b.get("values") or b.get("series")):
            unit = b.get("unit") or ""
            series = b.get("series") or [{"name": b.get("title", ""), "values": b["values"]}]
            totals = set(b.get("totals") or [])
            for i, cat in enumerate(b["categories"][:8]):
                if i in totals:
                    continue
                vals = [(s.get("name", ""), s["values"][i]) for s in series if i < len(s.get("values") or [])]
                if not vals:
                    continue
                out.append({"header": str(cat), "kpi": _fmt(vals[0][1], unit, b.get("decimals")), "kpi_label": vals[0][0],
                            "label": f"{vals[1][0]} {_fmt(vals[1][1], unit, b.get('decimals'))}" if len(vals) > 1 else "",
                            "body": "，".join(f"{n}{_fmt(v, unit, b.get('decimals'))}" for n, v in vals[1:4])})
    return out


def rich(slide: dict) -> dict:
    c = restyle.content(slide)
    for it in slide.get("items") or []:          # agenda and closing items live on the slide, not in blocks
        if isinstance(it, dict):
            if it.get("title"):
                c["headers"].append(restyle._clean(it["title"]))
            if it.get("text"):
                c["bodies"].append(restyle._clean(it["text"]))
        elif isinstance(it, str):
            c["headers"].append(restyle._clean(it))
    g = groups_of(slide)
    c["groups"] = g
    extra_bodies = []
    for b in slide.get("blocks") or []:
        for k in ("takeaway",):
            if b.get(k):
                extra_bodies.append(restyle._clean(b[k]))
    c["bodies"] = list(dict.fromkeys([x for x in c["bodies"] + extra_bodies if x]))
    c["tables"] = [b for b in slide.get("blocks") or [] if b.get("type") == "table"]
    c["chart_blocks"] = [b for b in slide.get("blocks") or [] if b.get("type") == "chart"]
    return c


def need_of(c: dict) -> dict:
    g = c.get("groups") or []
    return {"title": 1 if c.get("title") else 0,
            "header": max(len(c.get("headers") or []), len(g)), "kpi": max(len(c.get("kpis") or []), len(g)),
            "label": len(c.get("labels") or []) + sum(1 for x in g if x.get("label")),
            "body": len(c.get("bodies") or []) + sum(1 for x in g if x.get("body")),
            "chart": len(c.get("chart_blocks") or []) + len(c.get("tables") or [])}


def reading_order(slots: list[dict]) -> list[dict]:
    """Rows top to bottom (centres within 3% of the slide height are one row), left to right in a row."""
    text = sorted(slots, key=lambda s: ((s["box"][1] + s["box"][3]) / 2, s["box"][0]))
    rows: list[list[dict]] = []
    for s in text:
        cy = (s["box"][1] + s["box"][3]) / 2
        if rows and abs(cy - rows[-1][0]["_cy"]) < 0.03:
            rows[-1].append(dict(s, _cy=cy))
        else:
            rows.append([dict(s, _cy=cy)])
    return [{k: v for k, v in s.items() if k != "_cy"} for r in rows for s in sorted(r, key=lambda s: s["box"][0])]


def fit_text(t: str, chars: float, slack: float = 1.25) -> str:
    """Cut to the slot's budget at a natural break; never mid-number."""
    t = re.sub(r"\s+", " ", (t or "").replace("==", "").replace("**", "")).strip()
    cap = max(2.0, chars * slack)
    if kb.cjk_len(t) <= cap:
        return t
    out, n = "", 0.0
    for ch in t:
        n += 1 if ord(ch) > 0x2E80 else 0.5
        if n > cap:
            break
        out += ch
    cut = max(out.rfind(p) for p in PUNCT)
    if cut >= len(out) * 0.5:
        out = out[:cut]
    while out and (out[-1].isdigit() or out[-1] in ".,"):   # no half numbers
        m = re.search(r"[\d.,]+$", out)
        out = out[: m.start()] if m else out[:-1]
    return out.rstrip(PUNCT) or t[: max(1, int(cap))]


def title_slot(tpl: dict) -> str | None:
    """The one slot that carries the page title: the largest type in the top quarter (a template can mark
    several big words as title; only one gets the slide's claim, the others are headers)."""
    top = [s for s in tpl["slots"] if s["role"] in TEXT_ROLES and s["box"][1] < 0.25 and (s["box"][2] - s["box"][0]) > 0.2]
    if not top:
        top = [s for s in tpl["slots"] if s["role"] == "title"]
    if not top:
        return None
    return max(top, key=lambda s: (float(s.get("size_pt") or 0) + (6 if s["role"] == "title" else 0), -s["box"][1]))["id"]


def write_rules(tpl: dict, c: dict) -> dict:
    """Slot id -> text with no model. Groups go card by card; every slot that can take words gets some."""
    g = c.get("groups") or []
    pools = {
        "title": [c.get("title")] if c.get("title") else [],
        "header": [x["header"] for x in g] + list(c.get("headers") or []),
        "kpi": [x["kpi"] for x in g] + list(c.get("kpis") or []),
        "label": [x["kpi_label"] for x in g if x.get("kpi_label")] + [x["label"] for x in g if x.get("label")] + list(c.get("labels") or []),
        "body": list(c.get("bodies") or []) + [x["body"] for x in g if x.get("body")],
    }
    spill = {"header": ["label", "body"], "label": ["header", "body"], "kpi": [], "body": ["label", "header"], "title": []}
    out = {}
    tid = title_slot(tpl)
    for s in reading_order([s for s in tpl["slots"] if s["role"] in pools]):
        role = "title" if s["id"] == tid else ("header" if s["role"] == "title" else s["role"])
        if role == "title":
            out[s["id"]] = pools["title"].pop(0) if pools["title"] else ""
            continue
        t = ""
        for r in [role] + spill.get(role, []):
            if pools.get(r):
                t = pools[r].pop(0)
                break
        out[s["id"]] = fit_text(t, float(s.get("chars") or 6)) if t else ""
    return out


def material_numbers(c: dict) -> set[str]:
    blob = json.dumps(c, ensure_ascii=False)
    return {m.group(0).rstrip("%").replace(",", "") for m in NUM.finditer(blob)}


def check_texts(tpl: dict, texts: dict, c: dict) -> list[str]:
    """Repair lines: unknown slot ids, numbers not in the material, text over budget."""
    ids = {s["id"] for s in tpl["slots"]}
    nums = material_numbers(c) | {str(i) for i in range(0, 13)}
    bad = [f"{k}: not a slot of this template" for k in texts if k not in ids]
    for k, v in texts.items():
        for m in NUM.finditer(str(v)):
            if m.group(0).rstrip("%").replace(",", "") not in nums:
                bad.append(f"{k}: number {m.group(0)} is not in the material; use only numbers given")
    bad += [r["repair"] for r in kb.budget_report(tpl, {k: str(v) for k, v in texts.items()}, slack=0.3)]
    return bad


def write_model(tpl: dict, c: dict, ask) -> tuple[dict, list[str]]:
    """One JSON call per slide; a weak model is fine because the job is small and checked.
    ask(prompt) -> str. Returns (texts, issues left)."""
    slots = [{"id": s["id"], "role": s["role"], "chars": round(float(s.get("chars") or 6))}
             for s in reading_order([s for s in tpl["slots"] if s["role"] in ("title", "header", "kpi", "label", "body")])][:60]
    material = {k: c.get(k) for k in ("title", "headers", "kpis", "labels", "bodies", "groups") if c.get(k)}
    draft = write_rules(tpl, c)
    prompt = ("你在往一页现成的PPT模板里填字。只输出一个JSON对象: 键是槽位id, 值是要填的文字。\n"
              "规则: 1) 每个槽位都要填, 字数不超过chars; 2) 只用材料里出现过的数字, 不编数字; "
              "3) title写结论; header写短名词; kpi只写数字加单位; label写2到6字; body写一句话。\n"
              f"槽位(按阅读顺序): {json.dumps(slots, ensure_ascii=False)}\n"
              f"材料: {json.dumps(material, ensure_ascii=False)}\n"
              f"参考草稿(可以改得更好): {json.dumps(draft, ensure_ascii=False)}\n只输出JSON。")
    issues: list[str] = []
    for attempt in range(2):
        try:
            raw = ask(prompt if attempt == 0 else prompt + "\n上一次的问题, 这次改掉:\n" + "\n".join(issues[:20]))
            m = re.search(r"\{.*\}", raw, re.S)
            texts = json.loads(m.group(0)) if m else {}
        except Exception as e:
            issues = [f"reply was not JSON ({type(e).__name__})"]
            if not getattr(e, "again", True):
                break
            continue
        texts = {k: str(v) for k, v in texts.items() if isinstance(v, (str, int, float))}
        issues = check_texts(tpl, texts, c)
        if not issues:
            return {s["id"]: texts.get(s["id"], draft.get(s["id"], "")) for s in tpl["slots"] if s["role"] in draft or s["id"] in texts}, []
    return draft, issues


def fit_size(text: str, w_px: float, h_px: float, size: float, wrap: bool, floor: float = 14.0) -> tuple[float, str]:
    """The largest size (<= the template's) at which the text fits its box; cut the text when even the floor
    size does not fit. Chinese glyphs are 1 em wide, Latin and digits about 0.55 em."""
    def need(sz):
        width = sum((1.0 if ord(ch) > 0x2E80 else 0.56) for ch in text) * sz
        if not wrap:
            return width <= w_px * 0.98 and sz * 1.2 <= h_px * 1.05
        lines = max(1, -(-int(width) // max(1, int(w_px * 0.98))))
        return lines * sz * 1.25 <= h_px * 1.05
    sz = size
    while sz > floor and not need(sz):
        sz = round(sz * 0.92, 1)
    sz = max(floor, sz)
    for _ in range(60):
        if not text or need(sz):
            break
        shorter = fit_text(text, max(1.0, kb.cjk_len(text) * 0.85), slack=1.0)
        text = shorter if len(shorter) < len(text) else text[: max(0, len(text) - 2)]
    return sz, text


class CannotHold(Exception):
    """The page cannot carry this slide's content: build tries the next page, then the engine's own layout."""


def compose(slide: dict, tpl: dict, bg: Path, texts: dict, c: dict) -> dict:
    """Canvas slide: blank art + every filled slot as a native text box sized to fit + native chart/table
    blocks in the template's own chart and table slots (else free ground). Chart and table slots the
    content does not use are covered with their own ground colour, so no empty placeholder chart shows."""
    cv = restyle.to_canvas(dict(slide, blocks=[]), dict(tpl, slots=[s for s in tpl["slots"] if s["role"] not in ("chart", "table")]),
                           bg, keep_chart=False)
    boxes = []
    tid = title_slot(tpl)
    for s in reading_order([s for s in tpl["slots"] if s["role"] in TEXT_ROLES]):
        s = dict(s, role="title" if s["id"] == tid else ("header" if s["role"] == "title" else s["role"]))
        t = texts.get(s["id"], "")
        a, b, cc, d = s["box"]
        w_px, h_px = (cc - a) * 1920, (d - b) * 1080
        if not t or h_px < 15 or w_px < 20:
            continue
        size = float(s.get("size_pt") or 0) * 2 or restyle._px(s)
        wrap = s["role"] in ("body", "title") or (s.get("lines") or 1) > 1 or h_px > size * 2.2
        if s["role"] == "title":
            h_px = max(h_px, min(size * 2.6, 140))   # a title may take a second line, never lose words
        size, t = fit_size(t, w_px, h_px, min(size, 96.0), wrap)
        if not t:
            continue
        boxes.append({"x": round(a, 4), "y": round(b, 4), "w": round(cc - a, 4), "h": round(d - b, 4), "text": t,
                      "role": s["role"], "size": size, "color": s.get("color", "#333333").upper(),
                      "bold": s["role"] in ("title", "header", "kpi") or bool(s.get("bold")), "wrap": wrap, "slot": s["id"]})
    grounds = restyle._grounds(bg, [[x["x"], x["y"], x["x"] + x["w"], x["y"] + x["h"]] for x in boxes])
    for bx, g in zip(boxes, grounds):
        bx["color"] = restyle.readable(bx["color"], g)
    blocks = list(c.get("chart_blocks") or []) + list(c.get("tables") or [])
    holes = [s for s in tpl["slots"] if s["role"] in ("chart", "table")]
    area = lambda s: (s["box"][2] - s["box"][0]) * (s["box"][3] - s["box"][1])  # noqa: E731
    holes.sort(key=lambda s: -area(s))

    def ground(box):
        g = restyle._grounds(bg, [box])[0]
        return "#%02X%02X%02X" % tuple(g) if g else "#FFFFFF"
    for blk in blocks:
        same = [h for h in holes if h["role"] == blk.get("type") and area(h) >= 0.05] or [h for h in holes if area(h) >= 0.05]
        if same:
            h = same[0]
            holes.remove(h)
            a, b, cc, d = h["box"]
            boxes.append({"x": a + 0.006, "y": b + 0.01, "w": cc - a - 0.012, "h": d - b - 0.02, "block": blk,
                          "role": blk.get("type", "chart"), "backing": ground(h["box"])})
        else:
            boxes.append({**restyle.chart_area([], boxes, tpl), "block": blk, "role": blk.get("type", "chart")})
    for h in holes:      # unused chart and table slots: covered, not left as empty placeholders
        a, b, cc, d = h["box"]
        boxes.insert(0, {"x": a, "y": b, "w": cc - a, "h": d - b, "text": "", "role": "cover", "backing": ground(h["box"])})
    # a native chart or table that landed on words (a fallback place, not the template's own hole): the words go
    blocks_at = [[b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]] for b in boxes if b.get("block")]
    gone = []
    for bx in [b for b in boxes if b.get("slot")]:
        if any(_share([bx["x"], bx["y"], bx["x"] + bx["w"], bx["y"] + bx["h"]], k) > TG.OVERLAP_SHARE for k in blocks_at):
            boxes.remove(bx)
            gone.append(bx["slot"])
    if gone and texts.get(title_slot(tpl)) and title_slot(tpl) in gone:
        raise CannotHold("the title slot sits where the chart or table must go")
    cv["boxes"] = boxes
    cv["_dropped"] = gone
    cv["template"] = {"id": tpl.get("id"), "archetype": tpl.get("archetype"), "ref": tpl.get("_ref")}
    return cv


def _ask_from_env():
    """The studio model when one is set up (ascend first for company work), else None (rules only)."""
    try:
        from . import provider
        if not provider.available():
            return None
    except Exception:
        return None

    def ask(prompt: str) -> str:
        r = provider.complete("deck_writer", [{"role": "user", "content": prompt}], max_tokens=3000)
        return r[0] if isinstance(r, tuple) else (r.get("text") if isinstance(r, dict) else str(r))
    return ask


def kind_of(slide: dict) -> str:
    lay = slide.get("layout", "auto")
    return lay if lay in ("cover", "agenda", "closing", "section") else "content"


WANT = {"cover": "cover 封面", "agenda": "agenda 目录", "closing": "closing 结束 ask", "section": "divider 过渡"}


TEXT_ROLES = ("title", "header", "kpi", "label", "body")
KIND_WORDS = {"cover": ("cover", "封面"), "agenda": ("agenda", "contents", "目录"), "closing": ("closing", "ending", "thank", "结束"),
              "section": ("divider", "section", "过渡")}


FUNCTION = {"cover": ("cover",), "agenda": ("agenda", "contents"), "closing": ("closing",), "section": ("section divider", "divider")}
BUSY = ("architecture", "topology", "flow", "org", "infographic", "diagram", "timeline", "funnel", "matrix")


# Pages with more residue than this are refused. The hub .tpl pages write residue as the share of the page that
# is still picture after the words were lifted; kb_extract writes the same number as picture_area, and kb_pack
# already refuses a share above 0.25 for sharing, so the picker uses the same line. A few leftover glyphs are a
# small share and pass here: plan_slots and the text_on_art gate catch those where text would land on them.
# Tune on the NAS: `python -m deck_engine.studio.kb stats --dir <kb>` shows how many pages each value drops.
RESIDUE_MAX = float(os.environ.get("DECK_STUDIO_KB_RESIDUE", "0.25"))
MIN_QUALITY = 55
LOST_MAX = 0.35        # a page that loses more than this share of its text slots to art or overlap cannot hold the slide


def why_not(x: dict) -> str | None:
    """The name of the rule that refuses a page, or None. One name per page, in this order."""
    lab = x.get("labels") or {}
    if str(lab.get("origin", "")).startswith("made by") or x.get("collection") == "engine":
        return "engine_page"
    a = ((x.get("archetype") or "") + " " + str(lab.get("function", ""))).lower()
    if any(w in a for w in ("picture", "screen", "contact sheet", "board of", "document page")):
        return "picture_page"
    if max(x.get("residue") or 0, x.get("pic_area") or 0) > RESIDUE_MAX:
        return "residue"
    if (x.get("quality") or 70) < MIN_QUALITY:
        return "quality"
    return None


def usable(x: dict, stats: dict | None = None) -> bool:
    """Templates worth filling: words not baked into pictures, little art left in the blank, not a photo or
    screen page, not the engine's own. stats (a dict) counts the pages each rule drops."""
    w = why_not(x)
    if w and stats is not None:
        stats[w] = stats.get(w, 0) + 1
    return w is None


def room_for(x: dict, need: dict) -> bool:
    """A slide with a chart or table needs a chart or table slot, or a free area (no art, no card edge) the size
    chart_area would take: 22% of the width and 20% of the height, in a plausible shape."""
    if not need.get("chart"):
        return True
    counts = x.get("counts") or {}
    if counts.get("chart", 0) + counts.get("table", 0):
        return True
    for r in x.get("free") or []:
        a, b, c, d = r["box"]
        w, h = c - a, d - b
        if w >= 0.22 and h >= 0.2 and 0.7 <= (w * 16) / (h * 9) <= 3.2:
            return True
    return False


PRIORITY = {"title": 0, "kpi": 1, "header": 2, "body": 3, "label": 4}


def _share(a: list, b: list) -> float:
    """Intersection of two [x0, y0, x1, y1] boxes over the smaller one."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def plan_slots(tpl: dict, bg) -> dict:
    """Which text slots may take words on this blank: a slot over art is dropped, one on top of another is
    dropped or merged (same role, union still flat and clear of the rest), and one on the template's own
    chart or table area is dropped. -> {"slots": the slots left (all roles), "dropped": {id: reason}, "merged": {id: id}}.
    Uses the same flatness as the text_on_art gate, so what is refused here is what the gate would fail."""
    try:
        from PIL import Image
        im = Image.open(bg).convert("L")
    except Exception:
        im = None

    def flat(box):
        return True if im is None else TG.flatness(im, box)["flat"]

    def why(box):
        f = TG.flatness(im, box)
        return f"on_art (spread {f['std']}, edges {f['edges']})"
    dropped: dict[str, str] = {}
    merged: dict[str, str] = {}
    text = [s for s in tpl["slots"] if s["role"] in TEXT_ROLES]
    holes = [s for s in tpl["slots"] if s["role"] in ("chart", "table") and
             (s["box"][2] - s["box"][0]) * (s["box"][3] - s["box"][1]) >= 0.05]
    for s in text:
        if not flat(s["box"]):
            dropped[s["id"]] = why(s["box"])
        elif any(_share(s["box"], h["box"]) > TG.OVERLAP_SHARE for h in holes):
            dropped[s["id"]] = "on_chart_area"
    kept: list[dict] = []
    order = sorted((s for s in text if s["id"] not in dropped),
                   key=lambda s: (PRIORITY.get(s["role"], 5), -(s["box"][2] - s["box"][0]) * (s["box"][3] - s["box"][1])))
    for s in order:
        s = dict(s)
        hit = next((k for k in kept if _share(s["box"], k["box"]) > TG.OVERLAP_SHARE), None)
        if hit is None:
            kept.append(s)
            continue
        u = [min(s["box"][0], hit["box"][0]), min(s["box"][1], hit["box"][1]), max(s["box"][2], hit["box"][2]), max(s["box"][3], hit["box"][3])]
        clear = not any(_share(u, k["box"]) > TG.OVERLAP_SHARE for k in kept if k is not hit)
        if s["role"] == hit["role"] and s["role"] in ("body", "label", "header") and clear and flat(u) \
                and not any(_share(u, h["box"]) > TG.OVERLAP_SHARE for h in holes):
            hit["box"] = u
            hit["chars"] = float(hit.get("chars") or 6) + float(s.get("chars") or 6)
            merged[s["id"]] = hit["id"]
            dropped[s["id"]] = f"merged into {hit['id']}"
        else:
            dropped[s["id"]] = f"overlap:{hit['id']}"
    keep_ids = {k["id"] for k in kept}
    by_id = {k["id"]: k for k in kept}
    slots = [by_id.get(s["id"], s) for s in tpl["slots"] if s["role"] not in TEXT_ROLES or s["id"] in keep_ids]
    return {"slots": slots, "dropped": dropped, "merged": merged}


def holds(tpl: dict, plan: dict, c: dict) -> str | None:
    """None when the page can still carry this slide after plan_slots, else why not."""
    text = [s for s in tpl["slots"] if s["role"] in TEXT_ROLES]
    lost = [k for k, v in plan["dropped"].items() if k not in plan["merged"]]
    tid = title_slot(tpl)
    if c.get("title") and tid in lost:
        return f"slots lost: the title slot is {plan['dropped'][tid]}"
    if text and len(lost) / len(text) > LOST_MAX:
        why = sorted({v.split(" ")[0].split(":")[0] for k, v in plan["dropped"].items() if k in lost})
        return f"slots lost to art or overlap: {len(lost)} of {len(text)} ({', '.join(why)})"
    return None


BLOCK_ARCH = {"kpis": "kpi-dashboard", "kpi": "kpi-dashboard", "cards": "cards", "flow": "process", "process": "process",
              "timeline": "timeline", "arch": "arch", "layers": "arch", "delta": "delta", "stairs": "stairs", "hub": "hub",
              "matrix": "matrix", "chart": "chart", "table": "table", "statement": "statement", "big_number": "big-number"}


def want_arch(slide: dict, c: dict) -> set:
    """The archetypes that say what this slide says: its native blocks and layout, then its figures."""
    want = set()
    for b in slide.get("blocks") or []:
        w = BLOCK_ARCH.get(str(b.get("type", "")).lower().replace("-", "_"))
        if w:
            want.add(w)
    lay = kb_label.canon(str(slide.get("layout", "")))
    if lay and lay not in ("text",):
        want.add(lay)
    g = c.get("groups") or []
    if not want and len(c.get("kpis") or []) + len(g) >= 3:
        want |= {"kpi-dashboard", "cards"}
    if not want and len(c.get("kpis") or []) == 1 and len(c.get("bodies") or []) <= 2:
        want.add("big-number")
    return want


def pick_score(x: dict, kind: str, need: dict, pack: str | None, want: set | None = None) -> float:
    """Slot fit counts most and spare slots cost more than in kb.rank: a page with 90 slots for 12 items
    would be filled thin. Pages for a cover, agenda or closing must say so; chart and table pages need a
    chart or table slot to take the native block."""
    counts = x.get("counts") or {}
    text_need = sum(need.get(r, 0) for r in TEXT_ROLES)
    text_have = sum(counts.get(r, 0) for r in TEXT_ROLES)
    if kind == "content" and text_have < 3:
        return -1
    miss = sum(max(0, need.get(r, 0) - counts.get(r, 0)) for r in TEXT_ROLES)
    spare = max(0, text_have - text_need)
    fit = 1 - miss / max(1, text_need) - 0.6 * spare / max(1, text_have)
    words = " ".join(str(x.get(k2, "")) for k2 in ("archetype", "purpose", "use_for", "name")).lower()
    words += " " + " ".join(str(v) for v in (x.get("labels") or {}).values()).lower()
    func = str((x.get("labels") or {}).get("function", "")).lower()
    pics = (x.get("pics") or 0) * 0.1
    arch = x.get("arch") or ""
    if kind != "content":
        hit = 1.2 if any(func.startswith(w) for w in FUNCTION[kind]) else (0.9 if arch == kind else (0.4 if not func and any(w in words for w in KIND_WORDS[kind]) else -0.5))
        items = need.get("body", 0) + need.get("header", 0)
        if kind == "agenda" and text_have < items + 1:
            return -1          # an agenda page with fewer slots than items: the engine's own agenda is better
        return hit + 0.2 * fit - pics - 2 * (x.get("pic_area") or 0) + (x.get("quality") or 70) / 500
    if any(w in words for ws in KIND_WORDS.values() for w in ws) or any(func.startswith(w) for ws in FUNCTION.values() for w in ws) \
            or arch in ("cover", "agenda", "closing", "section"):
        return -1
    busy = 0.4 if any(w in words for w in BUSY) else 0
    if counts.get("label", 0) > 0.5 * max(1, text_have) and text_have > 12:
        busy += 0.3          # mostly short labels: a diagram, not a page that reads
    curated = 0.3 if func.startswith(("table page", "chart page", "cards", "text page")) else (-0.15 if not func else 0)
    blocks = need.get("chart", 0)
    holes = counts.get("chart", 0) + counts.get("table", 0)
    hole = 0.0 if not blocks else (0.35 * min(1, holes / blocks) - (0.25 if holes == 0 else 0))
    origin = 0.08 if (x.get("labels") or {}).get("origin") == "uploaded" else 0
    style = 0.05 if x.get("style") in (kb.prefer_style(pack), "dense", "huawei-dense") else 0
    says = 0.0
    if want and arch:
        says = 0.3 if arch in want else (-0.1 if arch in ("chart", "table", "photo-split", "statement", "big-number") else 0)
    return says + fit + hole + origin + style + curated - busy - pics + (x.get("quality") or 70) / 400


TRIES = 8      # pages tried per slide before the engine's own layout is used


def build(spec: dict, store: Path, out: Path, ask=None, native: bool = True, log=print) -> dict:
    """picks.json holds, per slide, the page used (with why) or the reason the engine's own layout was kept, and
    every page tried and refused. The return has `filter`: how many pages each rule dropped, to tune on the NAS."""
    out.mkdir(parents=True, exist_ok=True)
    used, slides, picks = set(), [], []
    pack = (spec.get("style") or {}).get("pack")
    everything = kb.local_catalog(store)
    fstats: dict = {}
    catalog = [x for x in everything if usable(x, fstats)]
    log(f"kb: {len(everything)} pages, {len(catalog)} usable; dropped " + (", ".join(f"{k} {v}" for k, v in sorted(fstats.items())) or "none")
        + f" (residue over {RESIDUE_MAX})")
    for i, sl in enumerate(spec["slides"]):
        c = rich(sl)
        k = kind_of(sl)
        need = need_of(c)
        want = want_arch(sl, c)
        pool = [x for x in catalog if x["ref"] not in used and x.get("layout_fp", x["ref"]) not in used]
        room = [x for x in pool if room_for(x, need)]
        no_room = len(pool) - len(room)
        cands = sorted(room, key=lambda x: -pick_score(x, k, need, pack, want))
        rejected: list[dict] = []
        chosen = None
        for x in cands[:TRIES]:
            sc = pick_score(x, k, need, pack, want)
            if sc < 0.25:
                break          # generate > a template that does not fit (docs/KB-ORCHESTRATION.md)
            bg, tpl = kb.local_files(store, x["ref"])
            tpl = dict(tpl, _ref=x["ref"])
            plan = plan_slots(tpl, bg)
            why = holds(tpl, plan, c)
            if why is None and plan["dropped"]:
                counts: dict = {}
                for s_ in plan["slots"]:
                    counts[s_["role"]] = counts.get(s_["role"], 0) + 1
                sc2 = pick_score(dict(x, counts=counts), k, need, pack, want)
                if sc2 < 0.25:
                    why = f"after dropping {len(plan['dropped'])} slots the page fits too little (score {sc2:.2f})"
            if why:
                rejected.append({"ref": x["ref"], "reason": why})
                continue
            tpl2 = dict(tpl, slots=plan["slots"])
            texts, issues = (write_model(tpl2, c, ask) if ask else (write_rules(tpl2, c), []))
            try:
                cv = compose(sl, tpl2, bg, texts, c)
            except CannotHold as e:
                rejected.append({"ref": x["ref"], "reason": f"slots lost: {e}"})
                continue
            chosen = (x, sc, tpl2, plan, texts, issues, cv)
            break
        if not chosen:
            slides.append(sl)
            why = ("no template left or none fits" if not rejected else
                   f"this slide's content cannot be held by the {len(rejected)} best pages ({'; '.join(r_['reason'] for r_ in rejected[:2])}): the engine's own layout is kept")
            picks.append({"slide": i + 1, "template": None, "why": why, "rejected": rejected[:TRIES], "no_room_for_block": no_room})
            log(f"slide {i + 1}: engine layout ({why})" + (f"; {no_room} pages had no room for the chart or table" if no_room else ""))
            continue
        best, sc, tpl, plan, texts, issues, cv = chosen
        best = dict(best, score=round(sc, 3), fit=kb.fit_score(best["counts"], need))
        used.add(best["ref"])
        if best.get("layout_fp"):
            used.add(best["layout_fp"])
        if sl.get("source"):
            cv["source"] = sl["source"]
        slides.append(cv)
        filled = sum(1 for v in texts.values() if v)
        textual = sum(1 for s_ in tpl["slots"] if s_["role"] in ("title", "header", "kpi", "label", "body"))
        reason = (f"score {best['score']}, fit {best['fit']}, archetype {best.get('arch') or '-'}"
                  + (f" (wanted {'/'.join(sorted(want))})" if want else "") + f", residue {best.get('residue', 0):.2f}"
                  + (f", {len(plan['dropped'])} slots dropped ({len(plan['merged'])} merged)" if plan["dropped"] else ""))
        picks.append({"slide": i + 1, "template": best["ref"], "archetype": best.get("archetype"), "arch": best.get("arch"),
                      "score": best["score"], "fit": best["fit"], "slots_filled": filled, "slots_text": textual,
                      "why": reason, "dropped_slots": plan["dropped"], "rejected": rejected, "no_room_for_block": no_room,
                      "issues": issues[:5]})
        log(f"slide {i + 1}: {best['ref']} ({best.get('arch') or best.get('archetype')}) filled {filled}/{textual}; {reason}"
            + (f"; refused {len(rejected)} before it" if rejected else "")
            + (f"; {no_room} pages had no room for the chart or table" if no_room else ""))
        if native and (tpl.get("editable") or {}).get("deck"):
            try:
                from .kb_extract import fill_native
                root = kb.local_root(store)
                tables = {s["id"]: _table_rows(c["tables"][0]) for s in tpl["slots"] if s["role"] == "table" and c["tables"]}
                fill_native(root, tpl, texts, out / "native" / f"slide{i + 1:02d}.pptx", tables=tables)
            except Exception as e:
                picks[-1]["native"] = f"failed {type(e).__name__}"
    new = copy.deepcopy(spec)
    new["slides"] = slides
    (out / "kb-spec.json").write_text(json.dumps(new, ensure_ascii=False, indent=1), "utf-8")
    (out / "picks.json").write_text(json.dumps({"filter": fstats, "pages": len(everything), "usable": len(catalog), "picks": picks},
                                               ensure_ascii=False, indent=1), "utf-8")
    return {"spec": new, "picks": picks, "filter": fstats}


def _table_rows(t: dict) -> list[list[str]]:
    cols = t.get("columns") or []
    keys = [c["key"] if isinstance(c, dict) else c for c in cols]
    head = [c.get("label", c["key"]) if isinstance(c, dict) else c for c in cols]
    return [head] + [[_fmt(r.get(k, ""), "", None) for k in keys] for r in t.get("rows") or []]


def _render(spec_path: Path, out: Path) -> tuple[int, str]:
    """The engine's CLI render. 0 ok, 1 files written but governance has fails, 2 or more: nothing usable."""
    import subprocess
    r = subprocess.run([sys.executable, "-m", "deck_engine", "render", str(spec_path), "-o", str(out)], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def main(argv=None) -> int:
    """Exit 0 when a deck was rendered (governance fails are printed, not an error: the files are there to read),
    3 when the render itself failed (no pptx), 2 when the build could not start."""
    import argparse
    ap = argparse.ArgumentParser(prog="kb_deck")
    ap.add_argument("spec")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--store", default=os.environ.get("DECK_STUDIO_STORE") or str(Path.home() / ".deck-studio"))
    ap.add_argument("--no-model", action="store_true")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--no-native", action="store_true", help="skip the editable native slides (native/)")
    ap.add_argument("--residue", type=float, default=None, help="refuse pages with more residue than this (default 0.25)")
    a = ap.parse_args(argv)
    global RESIDUE_MAX
    if a.residue is not None:
        RESIDUE_MAX = a.residue
    try:
        spec = json.loads(Path(a.spec).read_text("utf-8"))
        out = Path(a.out)
        ask = None if a.no_model else _ask_from_env()
        r = build(spec, Path(a.store), out, ask=ask, native=not a.no_native)
    except Exception as e:
        print(f"kb_deck: could not build ({type(e).__name__}: {e})", file=sys.stderr)
        return 2
    rc = 0
    if not a.no_render:
        code, text = _render(out / "kb-spec.json", out)
        made = (out / "deck.pptx").is_file()
        print(text.splitlines()[0] if text else "", flush=True)
        if code >= 2 or not made:
            print(f"render failed (exit {code}): {text[-800:]}", file=sys.stderr)
            rc = 3
        elif code == 1:
            print("render done; governance has fails, read report.json (exit stays 0)", file=sys.stderr)
    print("picks:")
    for p in r["picks"]:
        print(f"  slide {p['slide']}: {p['template'] or 'engine layout'}  {p.get('why', '')}")
        for x in p.get("rejected") or []:
            print(f"      refused {x['ref']}: {x['reason']}")
    print(json.dumps({"filter": r["filter"]}, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
