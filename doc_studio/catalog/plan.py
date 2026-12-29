"""Turn catalog data into a list of pages. Page numbers are known before render: each catalog
page is one CSS page, so the contents list is filled here and checked against the PDF later.
"""
from __future__ import annotations

from .schema import LOOKS, SIZES  # noqa: F401  (SIZES is part of this module's face)

# mm. A look picks a default; page.size / page.orient win.
SIZE_MM = {
    ("A4", "portrait"): (210, 297),
    ("A4", "landscape"): (297, 210),
    ("A3", "portrait"): (297, 420),
    ("A3", "landscape"): (420, 297),
}
LOOK_PAGE = {
    "family": ("A4", "portrait"),
    "brochure": ("A4", "portrait"),
    "spread": ("A4", "landscape"),
    "lineup": ("A3", "landscape"),
}
SPEC_ON_FAMILY = 12   # more rows than this and the comparison table moves to its own page
SPEC_ROWS = 22        # more spec rows than this and the table continues on the next page
MIN_TOC_COL_MM = 72   # a contents column needs this width so a name + PAGE nn wrap inside it
TOC_SHOT_MM = 16
TOC_PAGE_MM = 16      # "PAGE 12" nowrap
TOC_PAD_MM = 5        # card padding + fudge
TOC_GAP_MM = 2
MIN_GRID_COL_MM = 80
GRID_ROW_MM = 72
FAMILY_MODEL_MM = 52
SPEC_COL_MM = 22
SPEC_ITEM_UNIT_MM = 55


def chunked(xs, n):
    n = max(1, int(n))
    return [xs[i:i + n] for i in range(0, len(xs), n)] if xs else []


def _ch_mm(ch, pt=10):
    """Advance width of one character at `pt`. CJK/kana/hangul/fullwidth count as 1em."""
    em = pt * 25.4 / 72.0
    o = ord(ch)
    if ch in "\n\r":
        return 0
    if (0x1100 <= o <= 0x11FF or 0x2E80 <= o <= 0xA4CF or 0xAC00 <= o <= 0xD7AF
            or 0xF900 <= o <= 0xFAFF or 0xFE10 <= o <= 0xFE1F or 0xFE30 <= o <= 0xFE4F
            or 0xFF00 <= o <= 0xFF60 or 0xFFE0 <= o <= 0xFFE6):
        return em
    if ch == " ":
        return em * 0.33
    return em * 0.56


def text_h_mm(text, width_mm, pt=10, leading=1.3):
    """Wrapped height of `text` in a column `width_mm` wide. Over-estimate is safer."""
    line = pt * leading * 25.4 / 72.0
    s = str(text or "")
    if width_mm <= 1 or not s:
        return line
    lines, cur = 1, 0.0
    for ch in s:
        w = _ch_mm(ch, pt)
        if ch == "\n" or cur + w > width_mm:
            lines += 1
            cur = 0.0 if ch in " \n" else w
        else:
            cur += w
    return lines * line


def toc_cols(size_mm, look):
    w, _h = size_mm
    wide = look in ("spread", "lineup")
    pad_x = 20 if wide else 24
    inner_w = max(MIN_TOC_COL_MM, w - pad_x)
    return max(1, min(3, int(inner_w // MIN_TOC_COL_MM)))


def toc_col_w_mm(size_mm, look, cols):
    w, _h = size_mm
    wide = look in ("spread", "lineup")
    pad_x = 20 if wide else 24
    inner_w = max(MIN_TOC_COL_MM, w - pad_x)
    return max(MIN_TOC_COL_MM, (inner_w - TOC_GAP_MM * max(0, cols - 1)) / max(1, cols))


def toc_entry_h_mm(name, col_w_mm):
    """One compact contents row: shot + wrapping name + PAGE nn."""
    name_w = max(20, col_w_mm - TOC_SHOT_MM - TOC_GAP_MM - TOC_PAGE_MM - TOC_PAD_MM)
    name_h = text_h_mm(name, name_w, pt=10, leading=1.3)
    return max(12, name_h) + TOC_PAD_MM


def toc_host_reserve_mm(data, look, size_mm):
    """Theme/profile copy above contents. Over-estimate so a long profile does not steal the list."""
    company = (data or {}).get("company") or {}
    w, _h = size_mm
    wide = look in ("spread", "lineup")
    pad_x = 20 if wide else 24
    inner_w = max(40, w - pad_x)
    used = 14  # page title
    used += text_h_mm(company.get("profile") or "", inner_w, pt=10) + 4
    if look in ("spread", "lineup"):
        facts = company.get("facts") or []
        fh = 6.5 * min(10, len(facts)) if facts else 0
        sh = 28 if company.get("stats") else 0
        used += max(fh, sh)
        if company.get("certs"):
            used += 10
    else:
        bens = company.get("benefits") or []
        if bens:
            used += 14 * ((min(6, len(bens)) + 1) // 2)
        feats = company.get("features") or []
        if feats:
            used += 18 * ((min(4, len(feats)) + 1) // 2)
        if company.get("stats"):
            used += 22
    return used + 14  # Contents heading + margin


def toc_area_h_mm(size_mm, look, host=False, data=None):
    w, h = size_mm
    wide = look in ("spread", "lineup")
    pad_y = 20 if wide else 24
    inner_h = h - pad_y - 22
    if host:
        inner_h -= toc_host_reserve_mm(data, look, size_mm)
    else:
        inner_h -= 16
    return max(18, inner_h)


def pack_toc(entries, size_mm, look, inner_h=None, cols=None):
    """Row-major chunks of contents entries that fit in `inner_h` mm."""
    cols = cols or toc_cols(size_mm, look)
    inner_h = toc_area_h_mm(size_mm, look) if inner_h is None else inner_h
    col_w = toc_col_w_mm(size_mm, look, cols)
    chunks, cur, used = [], [], 0.0
    i = 0
    while i < len(entries):
        row = entries[i:i + cols]
        rh = max(toc_entry_h_mm(e.get("name") or "", col_w) for e in row) + TOC_GAP_MM
        if cur and used + rh > inner_h:
            chunks.append(cur)
            cur, used = [], 0.0
        cur.extend(row)
        used += rh
        i += len(row)
    if cur:
        chunks.append(cur)
    return chunks


def toc_capacity(size_mm, look, host=False, data=None):
    """How many contents columns and a short-name count fit on this paper.

    host=True is leftover space on a theme/profile page. Real catalogs pack with
    pack_toc from wrapped name height; this count is a short-name floor.
    """
    cols = toc_cols(size_mm, look)
    inner_h = toc_area_h_mm(size_mm, look, host=host, data=data)
    col_w = toc_col_w_mm(size_mm, look, cols)
    row_h = toc_entry_h_mm("Unit 01", col_w) + TOC_GAP_MM
    rows = max(1, int(inner_h // max(row_h, 1)))
    return cols, max(1, cols * rows)


def grid_capacity(size_mm, look):
    w, h = size_mm
    wide = look in ("spread", "lineup")
    pad_x, pad_y = (20, 20) if wide else (24, 24)
    inner_w = max(MIN_GRID_COL_MM, w - pad_x)
    inner_h = h - pad_y - 22 - 16
    cols = max(1, min(3, int(inner_w // MIN_GRID_COL_MM)))
    rows = max(1, int(max(inner_h, GRID_ROW_MM) // GRID_ROW_MM))
    return cols, cols * rows


def grid_card_h_mm(p, col_w_mm):
    """Lineup card height from the fields that card actually draws."""
    inner = max(24, col_w_mm - 8)
    h = 36 + 10
    if p.get("series") or p.get("category"):
        h += 6
    h += text_h_mm(p.get("name") or "", inner, pt=12)
    if p.get("tagline"):
        h += text_h_mm(p["tagline"], inner, pt=9)
    if p.get("use"):
        h += text_h_mm(p["use"], inner, pt=9)
    if p.get("facts"):
        h += 8
    if p.get("features"):
        h += 7
    h += 5 * min(2, len(p.get("bullets") or []))
    return h + 4


def pack_grid(ps, size_mm, look):
    """Row-major grid chunks; card height includes facts, tagline and bullets."""
    cols, _cap = grid_capacity(size_mm, look)
    w, h = size_mm
    wide = look in ("spread", "lineup")
    pad_x, pad_y = (20, 20) if wide else (24, 24)
    inner_h = h - pad_y - 22 - 16
    col_w = max(40, (w - pad_x - TOC_GAP_MM * max(0, cols - 1)) / cols)
    chunks, cur, used = [], [], 0.0
    i = 0
    while i < len(ps):
        row = ps[i:i + cols]
        rh = max(grid_card_h_mm(p, col_w) for p in row) + TOC_GAP_MM
        if cur and used + rh > inner_h:
            chunks.append(cur)
            cur, used = [], 0.0
        cur.extend(row)
        used += rh
        i += len(row)
    if cur:
        chunks.append(cur)
    return cols, chunks


def family_capacity(size_mm):
    _w, h = size_mm
    inner_h = h - 24 - 22
    return max(2, min(4, int(max(inner_h - 40, FAMILY_MODEL_MM) // FAMILY_MODEL_MM)))


def family_model_h_mm(p):
    h = FAMILY_MODEL_MM
    if p.get("tagline"):
        h += 8
    if p.get("use"):
        h += 8
    if p.get("facts"):
        h += 8
    if p.get("bullets"):
        h += 10
    if p.get("features"):
        h += 6
    return h


def pack_family(models, size_mm):
    cap = family_capacity(size_mm)
    _w, h = size_mm
    inner_h = h - 24 - 22 - 50
    chunks, cur, used = [], [], 0.0
    for p in models:
        mh = family_model_h_mm(p)
        if cur and (used + mh > inner_h or len(cur) >= cap):
            chunks.append(cur)
            cur, used = [], 0.0
        cur.append(p)
        used += mh
    if cur:
        chunks.append(cur)
    return chunks


def spec_model_capacity(size_mm):
    w, _h = size_mm
    inner_w = max(SPEC_ITEM_UNIT_MM + SPEC_COL_MM, w - 24)
    return max(2, min(8, int((inner_w - SPEC_ITEM_UNIT_MM) // SPEC_COL_MM)))


def labels(lang: str) -> dict[str, str]:
    zh = lang == "zh"
    return {
        "contents": "目录" if zh else "Contents",
        "missing": "缺" if zh else "missing",
        "item": "项目" if zh else "Item",
        "unit": "单位" if zh else "Unit",
        "specs": "规格" if zh else "Specifications",
        "standard": "标准配置" if zh else "Standard",
        "optional": "选配" if zh else "Optional",
        "page": "页" if zh else "PAGE",
        "contact": "联系" if zh else "Contact",
        "profile": "公司简介" if zh else "Company profile",
        "lineup": "产品一览" if zh else "Product lineup",
        "features": "特点" if zh else "Features",
        "example": "示例数据，非真实产品" if zh else "Example data, not real",
        "cover_kicker": "产品目录" if zh else "Product catalog",
        "back": "封底" if zh else "Back",
        "theme": "概述" if zh else "Overview",
        "facts": "要点" if zh else "Key facts",
        "use": "用途" if zh else "Use",
    }


def page_mm(data: dict) -> tuple[int, int]:
    look = data.get("look") or "family"
    default = LOOK_PAGE.get(look, ("A4", "portrait"))
    page = data.get("page") or {}
    size = page.get("size") or default[0]
    orient = page.get("orient") or default[1]
    return SIZE_MM[(size, orient)]


def product_id(p: dict) -> str:
    return str(p.get("id") or p["name"]).strip()


def category_id(c: dict) -> str:
    return str(c.get("id") or c.get("name") or "").strip()


def products(data: dict) -> list[dict]:
    return [p for p in (data.get("products") or []) if isinstance(p, dict) and p.get("name")]


def categories(data: dict) -> list[dict]:
    given = [c for c in (data.get("categories") or []) if isinstance(c, dict)]
    by_id = {category_id(c): c for c in given if category_id(c)}
    order, seen = [], set()
    for p in products(data):
        cid = str(p.get("category") or "products").strip() or "products"
        if cid not in seen:
            seen.add(cid)
            order.append(cid)
    out = []
    for cid in order:
        base = by_id.get(cid) or {"id": cid, "name": cid}
        out.append({**base, "id": cid, "name": base.get("name") or cid})
    return out


def series_groups(data: dict) -> list[tuple[str, list[dict]]]:
    """Products grouped by series (or by name when there is no series). Order is first seen."""
    groups, index = [], {}
    for p in products(data):
        key = str(p.get("series") or p["name"]).strip()
        if key not in index:
            index[key] = len(groups)
            groups.append((key, []))
        groups[index[key]][1].append(p)
    return groups


def spec_union(models: list[dict]) -> list[dict]:
    """Rows of {item, unit, group, values: {product_id: value_or_None}}. Order is first seen."""
    rows, index = [], {}
    for p in models:
        pid = product_id(p)
        for sp in p.get("specs") or []:
            if not isinstance(sp, dict) or not str(sp.get("item") or "").strip():
                continue
            item = str(sp["item"]).strip()
            unit = str(sp.get("unit") or "").strip()
            group = str(sp.get("group") or "").strip()
            key = (item, unit)
            if key not in index:
                index[key] = len(rows)
                rows.append({"item": item, "unit": unit, "group": group, "values": {}})
            val = sp.get("value")
            if val is None or val == "":
                rows[index[key]]["values"][pid] = None
            else:
                rows[index[key]]["values"][pid] = val
            if group and not rows[index[key]]["group"]:
                rows[index[key]]["group"] = group
    for row in rows:
        for p in models:
            pid = product_id(p)
            row["values"].setdefault(pid, None)
    return rows


def _add_spec_pages(add, series, models, size_mm):
    """Comparison tables: chunk product columns to the page width and rows to the page height."""
    scap = spec_model_capacity(size_mm)
    for schunk in chunked(models, scap):
        srows = spec_union(schunk)
        ids = [product_id(p) for p in schunk]
        has_lists = any((p.get("standard") or p.get("optional")) for p in schunk)
        if not srows and not has_lists:
            continue
        if not srows:
            add("spec", series=series, products=ids, rows=[])
            continue
        for rchunk in chunked(srows, SPEC_ROWS):
            add("spec", series=series, products=ids, rows=rchunk)


def _place_contents(pages, entries, size_mm, look, data=None):
    """Put every product on contents. Attach to theme/profile only when leftover
    height holds every wrapped name; otherwise dedicated pages, packed by height."""
    if not entries:
        return
    cols = toc_cols(size_mm, look)
    host = next((p for p in pages if p["type"] in ("theme", "profile")), None)
    if host:
        leftover = toc_area_h_mm(size_mm, look, host=True, data=data)
        packed = pack_toc(entries, size_mm, look, leftover, cols)
        if len(packed) == 1:
            host["entries"] = packed[0]
            host["toc_cols"] = cols
            return
    page_h = toc_area_h_mm(size_mm, look, host=False)
    packed = pack_toc(entries, size_mm, look, page_h, cols)
    for i, chunk in enumerate(packed):
        pages.insert(1 + i, {"type": "contents", "entries": chunk, "toc_cols": cols})


def plan(data: dict) -> dict:
    """{look, size_mm, labels, pages, contents, products}. pages[*].n is 1-based."""
    look = data.get("look") or "family"
    if look not in LOOKS:
        look = "family"
    lab = labels(data.get("lang") or "en")
    w, h = page_mm(data)
    size_mm = (w, h)
    pages = []

    def add(kind, **extra):
        pages.append({"type": kind, **extra})

    add("cover", title=data.get("title"))
    if look == "brochure":
        feats = (data.get("company") or {}).get("features") or []
        for p in products(data):
            pid = product_id(p)
            add("overview", products=[pid])
            add("spec", products=[pid], rows=spec_union([p]))
        if feats:
            add("feature", products=[product_id(p) for p in products(data)])
    elif look == "lineup":
        company = data.get("company") or {}
        if company.get("profile") or company.get("facts") or company.get("stats") or company.get("certs"):
            add("profile")
        for cat in categories(data):
            ps = [p for p in products(data) if str(p.get("category") or "products") == cat["id"]]
            gcols, chunks = pack_grid(ps, size_mm, look)
            for chunk in chunks:
                add("grid", category=cat["id"], products=[product_id(p) for p in chunk],
                    grid_cols=gcols)
                _add_spec_pages(add, cat.get("name") or cat["id"], chunk, size_mm)
    elif look == "spread":
        company = data.get("company") or {}
        if company.get("profile") or company.get("facts") or company.get("stats"):
            add("profile")
        for p in products(data):
            add("spread", products=[product_id(p)], rows=spec_union([p]))
    else:  # family
        company = data.get("company") or {}
        if company.get("benefits") or company.get("profile"):
            add("theme")
        for series, models in series_groups(data):
            for mchunk in pack_family(models, size_mm):
                ids = [product_id(p) for p in mchunk]
                rows = spec_union(mchunk)
                if len(rows) > SPEC_ON_FAMILY:
                    add("family", series=series, products=ids, rows=[], table_on="next")
                    _add_spec_pages(add, series, mchunk, size_mm)
                else:
                    add("family", series=series, products=ids, rows=rows)
    extras = sorted({x for p in products(data) for x in (p.get("optional") or []) if x})
    add("back", items=extras)

    entries = []
    for p in products(data):
        pid = product_id(p)
        # Compact row: name + page. Use and tags live on the product page.
        entries.append({"id": pid, "name": p["name"], "page": None})
    _place_contents(pages, entries, size_mm, look, data)
    for i, pg in enumerate(pages, 1):
        pg["n"] = i
    where = {}
    for pg in pages:
        for pid in pg.get("products") or []:
            where.setdefault(pid, pg["n"])
    for e in entries:
        e["page"] = where.get(e["id"])

    return {
        "look": look,
        "size_mm": size_mm,
        "labels": lab,
        "pages": pages,
        "contents": entries,
        "products": [product_id(p) for p in products(data)],
        "where": where,
    }
