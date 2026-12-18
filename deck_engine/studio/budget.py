"""Capacity budgets: how many characters a block can hold before the page overflows, from the layout geometry.

A dense deck fails by overflow when the writer fills every card to the brim. The writer gets the numbers up front
(`guide`, `slide_context`) and, in a repair, the exact budget of each box that overflowed (`prioritise`):
"card 4 body: 96 chars max, now 141".

How a budget is computed (all on the 1920x1080 slide):
- the font is the pack's type size for that role at fit 0.85 (the fitter warns "shrunk" below that), never under
  14px (the min_font rule), so a text that meets its budget needs no shrinking;
- a Latin character is 0.52 em wide, a Chinese character 1.0 em, a line holds box width / (font x em) of them, with
  8% off for the ragged right edge and the words that do not break;
- cards: the card's own padding (22px a side, 20 and 18 top and bottom), a title of at most two lines, a figure, the
  tag row and foot are taken off first; what is left is shared by the body and the points (half each when both exist);
- the numbers are the same CSS the renderer uses (html.py .cd-*, blocks.py card_grid), so a text inside its budget fits.
Priority in a repair (prioritise): a slide that overflows, shrinks or sets text under 14px is fixed first, by cutting
words to the budget or moving a block to a new slide, never by shrinking type and never by adding blocks. Only a
slide that fits may get a block, and only into a measured empty area, with that area's own budget.
"""
from __future__ import annotations

import re

FIT = 0.85
MIN_PX = 14
EM_LATIN, EM_CJK = 0.52, 1.0
SLACK = 0.92
CJK = re.compile(r"[぀-ヿ㐀-鿿＀-￯　-〿]")
BODY_W, BODY_H = 1740, 790          # the content area at the default margin: a dense slide minus title and footer
FIT_RULES = ("overflow", "shrunk", "min_font", "too_much", "squeezed_chart")
ADD_RULES = ("dense_fill", "dense_empty_quarter", "dense_blocks", "dense_chart_height", "coverage", "thin", "empty_area",
             "sparse", "information")
LINE = re.compile(r"^(fail|warn) slide (\d+) \((\w+)\)")


def is_cjk(text: str) -> bool:
    s = str(text or "")
    return bool(s) and len(CJK.findall(s)) >= 0.3 * len(s)


def px(st, role: str) -> float:
    """The font size a text of this role is drawn at when it fits: the pack's size at fit 0.85, at least 14px."""
    size = float(st.t.get(role) or st.t["body"])
    return max(MIN_PX, size * FIT)


def per_line(width: float, font: float, cjk: bool) -> int:
    return max(1, int(width / (font * (EM_CJK if cjk else EM_LATIN)) * SLACK))


def chars(width: float, font: float, lines: int, cjk: bool) -> int:
    return max(0, per_line(width, font, cjk) * max(0, lines))


def card(w: float, h: float, st, cjk: bool, fig: bool = False, tags: bool = False, foot: bool = False,
         points: bool = True, icon: bool = False) -> dict:
    """The budget of one card of w x h px: title chars (two lines), body chars, points (count x chars each)."""
    f = FIT
    inner_w = w - 44 - 2 - (58 if icon else 0)
    inner_h = h - (20 + 18) * f - 2
    t_px, b_px, s_px = px(st, "h3"), px(st, "body"), px(st, "small")
    title_h = 2 * t_px * 1.28
    used = title_h + 12 * f
    if fig:
        used += px(st, "kpi") * 0.9 * 1.1 + s_px * 1.35 + 24 * f
    if tags or foot:
        used += (34 if tags else 0) + (s_px * 1.35 if foot else 0) + 12 * f
    rest = max(0.0, inner_h - used)
    share = 0.5 if points else 1.0
    body_lines = int((rest * share) / (b_px * 1.5)) if rest * share >= b_px * 1.5 else 0
    out = {"title": chars(inner_w, t_px, 2, cjk), "body": chars(inner_w, b_px, body_lines, cjk), "body_lines": body_lines}
    if points:
        two = 2 * s_px * 1.45 + 7 * f
        n = int((rest * (1 - share) + 7 * f) / two) if rest * (1 - share) >= two - 7 * f else 0
        n_one = int((rest * (1 - share) + 7 * f) / (s_px * 1.45 + 7 * f))
        if n == 0 and n_one:
            out.update(points=min(n_one, 4), point_chars=chars(inner_w - 16, s_px, 1, cjk))
        else:
            out.update(points=min(n, 4), point_chars=chars(inner_w - 16, s_px, 2, cjk))
    else:
        out.update(points=0, point_chars=0)
    return out


def grid(n: int, w: float, h: float, st) -> tuple[int, int, float, float]:
    from ..blocks import card_grid
    return card_grid(n, w, h, st)


def cards_block(items: list, w: float, h: float, st, cjk: bool) -> dict:
    """Budget of every card of a cards block in a w x h box: {cols, rows, card_w, card_h, per_card: [budget...]}."""
    n = max(len(items), 1)
    cols, rows, cw, ch = grid(n, w, h, st)
    per = []
    for it in items:
        it = it if isinstance(it, dict) else {"title": str(it)}
        per.append(card(cw, ch, st, cjk, fig=it.get("value") not in (None, ""), tags=bool(it.get("tags")), foot=bool(it.get("foot")),
                        points=bool(it.get("points")), icon=bool(it.get("icon"))))
    return {"cols": cols, "rows": rows, "card_w": round(cw), "card_h": round(ch), "per_card": per}


def bullets(w: float, h: float, st, cjk: bool) -> dict:
    b_px = px(st, "body")
    lh = b_px * 1.45 + 10
    n = max(1, int(h / (2 * b_px * 1.45 + 10)))
    return {"items": n, "item_chars": chars(w - 40, b_px, 2, cjk), "one_line_chars": per_line(w - 40, b_px, cjk), "max_items_one_line": max(1, int(h / lh))}


def text_box(w: float, h: float, st, cjk: bool, role: str = "body") -> dict:
    f = px(st, role)
    lines = max(1, int((h - 20) / (f * 1.5)))
    return {"chars": chars(w - 40, f, lines, cjk), "lines": lines}


def table(w: float, h: float, st, cjk: bool, cols: int) -> dict:
    s_px = px(st, "small")
    row_h = s_px * 1.5 + 18
    rows = max(1, int((h - row_h) / row_h))
    return {"rows": rows, "cell_chars": chars(w / max(cols, 1) - 28, s_px, 1, cjk), "cols": cols}


def kpis(w: float, st, cjk: bool, n: int) -> dict:
    cw = (w - st.gap * (n - 1)) / max(n, 1)
    return {"label_chars": chars(cw - 40, px(st, "small"), 2, cjk), "value_chars": max(3, int((cw - 40) / (px(st, "kpi") * 0.62)))}


def style_for(opts: dict):
    from .. import style
    return style.resolve({"pack": opts.get("pack") or "consult", "density": opts.get("density") or "dense", "seed": opts.get("seed") or 1})


# ---------------------------------------------------------------- up front (before the writer runs)

CARD_LAYOUTS = {"dashboard", "columns", "grid", "icon_grid", "kpi_icons", "process_icons", "bento", "framework", "spotlight", "panels",
                "four-column-pillars", "vs-comparison"}


def kinds_for(plan: dict | None) -> set[str]:
    """The block kinds the storyline's layouts call for (auto and unknown layouts: all the plain ones)."""
    lays = {str(s.get("layout") or "auto") for s in (plan or {}).get("slides") or []}
    out = {"cards", "bullets", "table", "kpis", "text", "chart"}
    if lays and not (lays & {"auto"}):
        out = {"kpis", "text", "chart"}
        if lays & CARD_LAYOUTS:
            out.add("cards")
        if lays & {"table", "exhibits", "dashboard"}:
            out.add("table")
        if lays & {"stack", "split", "columns"}:
            out.add("bullets")
    return out


def guide(opts: dict, lang: str | None = None, kinds: set[str] | None = None) -> str:
    """The text budgets the writer gets in the prompt, for the pack and density of the deck and the language of its words.
    With `kinds` only the block kinds the storyline uses, and for cards the common counts (3 to 5) in two heights."""
    st = style_for(opts)
    cjk = (lang or opts.get("lang") or "en").lower().startswith("zh")
    w = 1920 - 2 * st.margin
    kinds = kinds or {"cards", "bullets", "table", "kpis", "text", "chart"}
    unit = "Chinese characters" if cjk else "characters"
    lines = [f"## Text budgets ({unit}; the page fits only inside these)",
             f"Computed from the layout at the smallest size the page keeps ({FIT:.0%} fit, never under {MIN_PX}px). A text over its "
             "budget overflows or shrinks; cut words or split the slide, never write past a budget.",
             f"- body width {round(w)}px; type body {st.t['body']}px, card title {st.t['h3']}px, small {st.t['small']}px"]
    if "cards" in kinds:
        for n in ((2, 3, 4, 5, 6) if len(kinds) <= 1 else (3, 4, 5)):
            for label, h in (("a full-height row", 560), ("half the body", 330)):
                if n >= 5 and h > 330:
                    continue
                cols, rows, cw, ch = grid(n, w, h, st)
                c = card(cw, ch, st, cjk)
                lines.append(f"- cards, {n} in {label} ({cols} across x {rows} row(s), each {round(cw)}x{round(ch)}px): title <= {c['title']}, "
                             f"body <= {c['body']}" + (f", <= {c['points']} points of <= {c['point_chars']}" if c["points"] else ", no points fit"))
    if "bullets" in kinds:
        full, half = bullets(w, 560, st, cjk), bullets(w / 2, 330, st, cjk)
        lines.append(f"- bullets, full width and height: <= {full['items']} items of <= {full['item_chars']} (two lines), or {full['max_items_one_line']} of <= {full['one_line_chars']} (one line)")
        lines.append(f"- bullets, half width, half height: <= {half['items']} items of <= {half['item_chars']}")
    if "table" in kinds:
        for cols in (3, 5):
            t = table(w, 330, st, cjk, cols)
            lines.append(f"- table, {cols} columns, half the body: <= {t['rows']} rows, <= {t['cell_chars']} per cell (one line)")
    if "kpis" in kinds:
        k = kpis(w, st, cjk, 4)
        lines.append(f"- KPI strip of 4: label <= {k['label_chars']}, value <= {k['value_chars']} characters")
    if "text" in kinds:
        tx = text_box(w, 100, st, cjk)
        lines.append(f"- callout or text band 100px high, full width: <= {tx['chars']}")
    if "chart" in kinds:
        lines.append(f"- chart: <= {max(3, int(w / 2 / 78))} categories across half the width, <= {max(4, int(330 / 36))} bars in a horizontal chart half the body high")
    lines.append("- more than a slide holds: move the last block to a new slide after it (same kicker, its own claim as the title).")
    return "\n".join(lines)


def slide_context(plan: dict | None, opts: dict) -> str:
    """One line per content slide of the storyline: its layout, the space it has, and the budget of its likeliest blocks."""
    st = style_for(opts)
    cjk = (opts.get("lang") or "en").lower().startswith("zh")
    w = 1920 - 2 * st.margin
    rows = (plan or {}).get("slides") or []
    out = []
    for n, s in enumerate(rows, 1):
        lay = s.get("layout") or "auto"
        if lay in ("cover", "section", "agenda", "statement", "quote", "closing", "hero_image"):
            continue
        cols, nrows, cw, ch = grid(3, w, 330, st)
        c = card(cw, ch, st, cjk)
        out.append(f"- slide {n} ({lay}): body {round(w)}x{BODY_H}px; with a KPI strip on top, 3 cards across in the middle: "
                   f"title <= {c['title']}, body <= {c['body']}; table or chart beside or below: rows <= {table(w, 330, st, cjk, 4)['rows']}")
    if not out:
        return ""
    return "## Capacity per slide (the numbers in the text budgets above, applied to each slide)\n" + "\n".join(out)


# ---------------------------------------------------------------- in a repair (measured boxes)

def _len(s) -> int:
    return len(re.sub(r"<[^>]+>", "", str(s or "")))


def block_lines(si: int, j: int, block: dict, box: list, st, cjk_default: bool) -> list[str]:
    """What is over budget in one block (a fail line each, with the exact budget), from its measured box."""
    out = []
    t = block.get("type")
    w, h = box[2], box[3]
    where = f"slide {si + 1} blocks[{j}] {t}"
    if t == "cards":
        items = [it for it in block.get("items") or []]
        if block.get("rows"):
            items = [it for r in block["rows"] if isinstance(r, dict) for it in r.get("items") or []]
            nrows = max(len(block["rows"]), 1)
            ncols = max((len(r.get("items") or []) for r in block["rows"] if isinstance(r, dict)), default=1)
            cw = (w - max(120, w * block.get("label_width", 0.11)) - st.gap * ncols) / max(ncols, 1)
            geo = {"per_card": [card(cw, (h - st.gap * (nrows - 1)) / nrows, st, cjk_default) for _ in items]}
        else:
            geo = cards_block(items, w, h, st, cjk_default)
        for k, it in enumerate(items):
            it = it if isinstance(it, dict) else {"title": str(it)}
            cjk = is_cjk(f"{it.get('title', '')}{it.get('text', '')}") or cjk_default
            b = geo["per_card"][k] if not cjk == cjk_default else geo["per_card"][k]
            if cjk != cjk_default:
                b = card(geo.get("card_w", w), geo.get("card_h", h), st, cjk, fig=it.get("value") not in (None, ""),
                         tags=bool(it.get("tags")), foot=bool(it.get("foot")), points=bool(it.get("points")), icon=bool(it.get("icon")))
            for key, field in (("title", "title"), ("body", "text")):
                now = _len(it.get(field))
                if now > b[key]:
                    out.append(f"fail {where}: card {k + 1} {key}: {b[key]} chars max, now {now}")
            pts = it.get("points") or []
            if len(pts) > b["points"] and pts:
                out.append(f"fail {where}: card {k + 1} points: {b['points']} max, now {len(pts)}")
            for q, p in enumerate(pts[:max(b["points"], 1)]):
                if b["point_chars"] and _len(p) > b["point_chars"]:
                    out.append(f"fail {where}: card {k + 1} point {q + 1}: {b['point_chars']} chars max, now {_len(p)}")
        cap = geo.get("cols", 1) * geo.get("rows", 1)
    elif t in ("bullets", "events", "timeline"):
        items = block.get("items") or block.get("steps") or []
        b = bullets(w, h, st, cjk_default)
        if len(items) > b["items"]:
            out.append(f"fail {where}: {b['items']} items max (two lines each), now {len(items)}")
        for k, it in enumerate(items):
            txt = it if isinstance(it, str) else " ".join(str(it.get(x, "")) for x in ("title", "text", "label") if isinstance(it, dict))
            if _len(txt) > b["item_chars"]:
                out.append(f"fail {where}: item {k + 1}: {b['item_chars']} chars max, now {_len(txt)}")
    elif t in ("text", "callout"):
        b = text_box(w, h, st, is_cjk(block.get("text")) or cjk_default, "body")
        if _len(block.get("text")) > b["chars"]:
            out.append(f"fail {where}: text: {b['chars']} chars max, now {_len(block.get('text'))}")
    elif t == "table":
        cols, rows = block.get("columns") or [], block.get("rows") or []
        b = table(w, h, st, cjk_default, max(len(cols), 1))
        if len(rows) > b["rows"]:
            out.append(f"fail {where}: {b['rows']} rows max, now {len(rows)}")
        longest = max((_len(c) for r in rows[:b["rows"]] if isinstance(r, (list, dict)) for c in (r.values() if isinstance(r, dict) else r)), default=0)
        if longest > b["cell_chars"]:
            out.append(f"fail {where}: cells: {b['cell_chars']} chars max, longest {longest}")
    elif t == "kpis":
        items = block.get("items") or []
        b = kpis(w, st, cjk_default, max(len(items), 1))
        for k, it in enumerate(items):
            if isinstance(it, dict) and _len(it.get("label")) > b["label_chars"]:
                out.append(f"fail {where}: kpi {k + 1} label: {b['label_chars']} chars max, now {_len(it.get('label'))}")
    return out


def empty_room(m: dict, st, cjk: bool) -> str:
    """The budget of a block that goes into a measured blank rectangle."""
    er = (m or {}).get("empty_rect") or {}
    w, h = er.get("w") or 0, er.get("h") or 0
    if w < 260 or h < 120:
        return ""
    c = card(min(w, 760), h, st, cjk)
    base = f"a {round(w)}x{round(h)}px blank area at x={er.get('x')}, y={er.get('y')}"
    return f"{base}; one block there holds a card of title <= {c['title']}, body <= {c['body']}" + \
           (f", <= {c['points']} points of <= {c['point_chars']}" if c["points"] else "")


def planned(bound: dict) -> dict:
    from .. import html as H
    try:
        _doc, info = H.build(bound)
        return {r["i"]: r for r in info["slides"]}
    except Exception:  # noqa: BLE001
        return {}


def prioritise(lines: list[str], res: dict, opts: dict) -> list[str]:
    """Reorder and rewrite the repair lines of a dense deck: a slide that does not fit is fixed first (cut to a budget or
    split), its fill lines are held back, and a slide that fits gets the budget of the blank area a block may go into."""
    if res.get("stage") != "checked":
        return lines
    rep, bound = res.get("report") or {}, res.get("bound") or {}
    st = style_for(opts)
    cjk = str(opts.get("lang") or (bound.get("meta") or {}).get("lang") or "en").lower().startswith("zh")
    slides = {s.get("i"): s for s in rep.get("slides") or []}
    bad: dict[int, set] = {}
    for i, s in slides.items():
        rules = {x.get("rule") for x in s.get("issues") or [] if x.get("rule") in FIT_RULES}
        if rules:
            bad[i] = rules
    boxes = planned(bound) if (bad or slides) else {}
    fit_lines, kept = [], []
    for ln in lines:
        m = LINE.match(ln)
        if m and int(m.group(2)) - 1 in bad and m.group(3) in ADD_RULES:
            continue                                  # held back: this slide does not fit yet
        kept.append(ln)
    for i in sorted(bad):
        spec = (bound.get("slides") or [{}] * (i + 1))[i] if i < len(bound.get("slides") or []) else {}
        blocks = [b for b in spec.get("blocks") or [] if isinstance(b, dict)]
        over = set()
        for x in slides[i].get("issues") or []:
            if x.get("rule") in FIT_RULES:
                over |= {int(k) for k in re.findall(r"blocks\[(\d+)\]", x.get("msg", ""))}
        targets = sorted(over) or list(range(len(blocks)))
        mine = []
        recs = {b["j"]: b for b in (boxes.get(i) or {}).get("blocks") or [] if b.get("j") is not None}
        for j in targets:
            if j < len(blocks) and j in recs:
                mine += block_lines(i, j, blocks[j], recs[j]["box"], st, cjk)
        head = (f"fail slide {i + 1} (fit_first): this slide does not fit ({', '.join(sorted(bad[i]))}). Fix it before anything else: cut words "
                "to the budgets below, or move a block to a new slide after it. Do not shrink type, do not add blocks to this slide.")
        fit_lines += [head] + (mine or [f"fail slide {i + 1} (budget): no single field is over its budget; the blocks together hold too much: "
                                       "move the last block to a new slide or drop one"])
    room = []
    for ln in kept:
        m = LINE.match(ln)
        if m and m.group(3) in ADD_RULES and (int(m.group(2)) - 1) in slides:
            i = int(m.group(2)) - 1
            r = empty_room((slides[i].get("metrics") or {}), st, cjk)
            if r:
                room.append(f"{m.group(1)} slide {i + 1} (room): this slide fits; a block may go into {r}. Stay inside that budget.")
    seen, out = set(), []
    for ln in fit_lines + kept + room:
        if ln not in seen:
            seen.add(ln)
            out.append(ln)
    return out
