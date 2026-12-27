"""Turn catalog data into a list of pages. Page numbers are known before render: each catalog
page is one CSS page, so the contents list is filled here and checked against the PDF later.
"""
from __future__ import annotations

from .schema import LOOKS, SIZES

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
TOC_ROW_MM = 22       # one contents entry (shot + wrapping name)
MIN_GRID_COL_MM = 80
GRID_ROW_MM = 72
FAMILY_MODEL_MM = 52
SPEC_COL_MM = 22
SPEC_ITEM_UNIT_MM = 55


def chunked(xs, n):
    n = max(1, int(n))
    return [xs[i:i + n] for i in range(0, len(xs), n)] if xs else []


def toc_capacity(size_mm, look, host=False):
    """How many contents columns and entries fit on this paper.

    host=True is leftover space on a theme/profile page (copy already occupies the top).
    """
    w, h = size_mm
    wide = look in ("spread", "lineup")
    pad_x, pad_y = (20, 20) if wide else (24, 24)
    inner_w = max(MIN_TOC_COL_MM, w - pad_x)
    inner_h = h - pad_y - 22  # header + footer
    if host:
        inner_h -= 110 if look == "lineup" else 92
        inner_h -= 12  # "Contents" heading on a host page
    else:
        inner_h -= 16  # page title
    cols = max(1, min(3, int(inner_w // MIN_TOC_COL_MM)))
    rows = max(1, int(max(inner_h, TOC_ROW_MM) // TOC_ROW_MM))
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


def family_capacity(size_mm):
    _w, h = size_mm
    inner_h = h - 24 - 22
    return max(2, min(4, int(max(inner_h - 40, FAMILY_MODEL_MM) // FAMILY_MODEL_MM)))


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
        for rchunk in chunked(srows, SPEC_ROWS):
            add("spec", series=series, products=ids, rows=rchunk)


def _place_contents(pages, entries, size_mm, look):
    """Put every product on contents. Attach to theme/profile only when the leftover
    space holds all of them; otherwise dedicated contents pages, paginated."""
    if not entries:
        return
    cols, host_cap = toc_capacity(size_mm, look, host=True)
    page_cols, page_cap = toc_capacity(size_mm, look, host=False)
    host = next((p for p in pages if p["type"] in ("theme", "profile")), None)
    if host and len(entries) <= host_cap:
        host["entries"] = entries
        host["toc_cols"] = cols
        return
    for i, chunk in enumerate(chunked(entries, page_cap)):
        pages.insert(1 + i, {"type": "contents", "entries": chunk, "toc_cols": page_cols})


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
        gcols, gcap = grid_capacity(size_mm, look)
        for cat in categories(data):
            ps = [p for p in products(data) if str(p.get("category") or "products") == cat["id"]]
            for chunk in chunked(ps, gcap):
                add("grid", category=cat["id"], products=[product_id(p) for p in chunk],
                    grid_cols=gcols)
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
        fcap = family_capacity(size_mm)
        for series, models in series_groups(data):
            for mchunk in chunked(models, fcap):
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
        entries.append({
            "id": pid,
            "name": p["name"],
            "series": str(p.get("series") or ""),
            "desc": str(p.get("use") or p.get("tagline") or ""),
            "page": None,
            "tags": ([str(p["series"])] if p.get("series") else []) + [
                f'{f.get("value")} {f.get("label")}' for f in (p.get("facts") or [])[:2]
                if isinstance(f, dict) and f.get("value")
            ],
        })
    _place_contents(pages, entries, size_mm, look)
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
