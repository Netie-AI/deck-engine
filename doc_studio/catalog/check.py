"""Deterministic catalog checks. Specs come from the input; missing stays missing; contents
page numbers match; tables stay legible; nothing overflows. No model.
"""
from __future__ import annotations

import json
import re
from html import unescape

from .plan import categories, plan, product_id, products
from .html import TABLE_PT
from .schema import product_field_tokens

MUSTACHE = re.compile(r"\{\{[^}]+\}\}")
NUM = re.compile(r"(?<![A-Za-z0-9_#])[-+]?\d[\d,]*(?:\.\d+)?%?")
PT = 96 / 72  # px per pt at 96 dpi


def check(data: dict, *, html: str | None = None, pdf: bytes | None = None,
          layout: list | None = None, planned: dict | None = None) -> dict:
    planned = planned or plan(data)
    issues = []
    if html is not None:
        issues += check_html(data, html, planned)
    if pdf is not None:
        issues += check_pdf(data, pdf, planned)
    if layout is not None:
        issues += check_layout(layout)
    fails = sum(1 for x in issues if x["severity"] == "fail")
    warns = sum(1 for x in issues if x["severity"] == "warn")
    return {
        "ok": fails == 0,
        "score": max(0, 100 - 25 * fails - 6 * warns),
        "fails": fails,
        "warns": warns,
        "issues": issues,
        "pages": len(planned["pages"]),
        "look": planned["look"],
        "size_mm": list(planned["size_mm"]),
    }


def check_html(data: dict, html: str, planned: dict) -> list[dict]:
    issues = []
    text = visible(html)
    if MUSTACHE.search(html):
        issues.append({"rule": "placeholder", "severity": "fail", "msg": "leftover {{...}} in the catalog HTML"})
    lab = planned["labels"]
    missing_word = lab["missing"]
    # every product once in contents and on a product page
    seen_toc, seen_prod = [], []
    for e in planned["contents"]:
        if not e.get("page"):
            issues.append({"rule": "contents", "severity": "fail", "msg": f"{e['name']} has no contents page number"})
        seen_toc.append(e["id"])
    for pg in planned["pages"]:
        if pg["type"] in ("family", "spread", "grid", "spec", "overview"):
            seen_prod.extend(pg.get("products") or [])
    for pid in planned["products"]:
        if seen_toc.count(pid) != 1:
            issues.append({"rule": "contents", "severity": "fail",
                           "msg": f"product {pid} appears {seen_toc.count(pid)} times in contents (want 1)"})
        if pid not in seen_prod:
            issues.append({"rule": "contents", "severity": "fail",
                           "msg": f"product {pid} has no product page"})
    if html and "toc-e" in html:
        for e in planned["contents"]:
            needle = f'data-id="{e["id"]}"'
            if needle not in html:
                issues.append({"rule": "contents", "severity": "fail", "msg": f"contents HTML missing {e['id']}"})
            elif f'data-to="{e["page"]}"' not in html:
                issues.append({"rule": "contents", "severity": "fail",
                               "msg": f"contents page for {e['id']} is not {e['page']}"})
    # spec completeness: every spec cell is a value or the missing word
    for pg in planned["pages"]:
        for row in pg.get("rows") or []:
            for pid, val in (row.get("values") or {}).items():
                if val is None or val == "":
                    if missing_word not in text:
                        issues.append({"rule": "spec_missing", "severity": "fail",
                                       "msg": f"{row['item']} for {pid} is empty and '{missing_word}' was not drawn"})
                        break
    # grounding: every figure in visible HTML is in the input (or a page number / missing)
    allowed = _allowed_numbers(data, planned)
    for tok in NUM.findall(text):
        if not _ok_number(tok, allowed, planned):
            issues.append({"rule": "untraced", "severity": "fail",
                           "msg": f"figure {tok} is not in the input data"})
    if data.get("example"):
        blob = text.lower() + json.dumps(data, ensure_ascii=False).lower()
        if "example" not in blob and "示例" not in blob and "fictional" not in blob:
            issues.append({"rule": "example", "severity": "fail",
                           "msg": "example catalog does not say it is example / fictional data"})
    issues += check_coverage(data, html, planned)
    return issues


PAGE_HTML = re.compile(
    r'<section class="page\b[^>]*data-n="(\d+)"[^>]*>([\s\S]*?)</section>', re.I)
PRODUCT_PAGES = ("family", "spread", "grid", "spec", "overview")


def check_coverage(data: dict, html: str, planned: dict) -> list[dict]:
    """Every provided product field must appear on that product's pages."""
    issues = []
    by_n = {int(n): body for n, body in PAGE_HTML.findall(html or "")}
    cats = {c["id"]: c for c in categories(data)}
    for p in products(data):
        pid = product_id(p)
        blob = []
        for pg in planned["pages"]:
            if pg["type"] in PRODUCT_PAGES and pid in (pg.get("products") or []):
                blob.append(by_n.get(pg["n"]) or "")
        hay = unescape(" ".join(blob))
        vis = visible(hay)
        cat = cats.get(str(p.get("category") or ""), {})
        cat_name = cat.get("name") if cat else None
        for field, tok in product_field_tokens(p, category_name=cat_name):
            if field == "features":
                ok = f'data-feature="{tok}"' in hay or tok in vis
            else:
                ok = tok in vis or tok in hay
            if not ok:
                issues.append({"rule": "coverage", "severity": "fail",
                               "msg": f"{p.get('name') or pid}: {field} '{tok}' is not on the product pages"})
    return issues


def check_pdf(data: dict, pdf: bytes, planned: dict) -> list[dict]:
    from deck_engine import pdfread
    issues = []
    with pdfread.open_pdf(pdf) as d:
        n = len(d)
        texts = [pdfread.page_text(d[i]) for i in range(n)]
        sizes = [pdfread.page_size(d[i]) for i in range(n)]
    want = len(planned["pages"])
    if n != want:
        issues.append({"rule": "pages", "severity": "fail",
                       "msg": f"PDF has {n} pages, plan has {want}"})
    w_mm, h_mm = planned["size_mm"]
    # PDF points: 1 mm = 72/25.4 pt. Allow 2 pt of rounding.
    want_w, want_h = w_mm * 72 / 25.4, h_mm * 72 / 25.4
    for i, (pw, ph) in enumerate(sizes):
        if abs(pw - want_w) > 3 or abs(ph - want_h) > 3:
            issues.append({"rule": "page_size", "severity": "fail",
                           "msg": f"page {i + 1} is {pw:.0f}x{ph:.0f} pt, want {want_w:.0f}x{want_h:.0f}"})
            break
    by_id = {product_id(p): p for p in products(data)}
    for pg in planned["pages"]:
        if pg["n"] > len(texts):
            continue
        body = texts[pg["n"] - 1]
        listed = pg.get("entries")
        if listed is not None:
            for e in listed:
                if e["name"] not in body and e["name"].replace(" ", "") not in re.sub(r"\s+", "", body):
                    issues.append({"rule": "contents", "severity": "fail",
                                   "msg": f"contents page does not show {e['name']}"})
                mark = f"{e['page']:02d}" if e.get("page") else ""
                if mark and mark not in body and str(e["page"]) not in body:
                    issues.append({"rule": "contents", "severity": "fail",
                                   "msg": f"contents page does not show page {e['page']} for {e['name']}"})
        body_c = re.sub(r"\s+", "", body)
        for pid in pg.get("products") or []:
            name = (by_id.get(pid) or {}).get("name") or pid
            if pg["type"] in ("family", "spread", "grid", "overview", "spec"):
                if name not in body and name.replace(" ", "") not in body_c:
                    issues.append({"rule": "product_page", "severity": "fail",
                                   "msg": f"page {pg['n']} ({pg['type']}) does not show {name}"})
        # inner pages carry a page number
        if pg["type"] not in ("cover",) and f"{pg['n']:02d}" not in body and str(pg["n"]) not in body:
            issues.append({"rule": "page_number", "severity": "fail",
                           "msg": f"page {pg['n']} has no page number in the PDF text"})
    allowed = _allowed_numbers(data, planned)
    for i, body in enumerate(texts):
        for tok in NUM.findall(body):
            if not _ok_number(tok, allowed, planned):
                issues.append({"rule": "untraced", "severity": "fail",
                               "msg": f"page {i + 1}: figure {tok} is not in the input data"})
    return issues


def check_layout(layout: list) -> list[dict]:
    issues = []
    min_px = TABLE_PT * PT * 0.93   # 7pt floor with a little rounding
    for hit in layout or []:
        n = hit.get("n")
        rule = hit.get("rule")
        if rule == "overflow":
            issues.append({"rule": "overflow", "severity": "fail",
                           "msg": f"page {n}: {hit.get('dx', 0):.0f}x{hit.get('dy', 0):.0f}px past the page "
                                  f"({hit.get('el', '')}: \"{hit.get('text', '')}\")"})
        elif rule == "clip":
            issues.append({"rule": "table_clip", "severity": "fail",
                           "msg": f"page {n}: table cell clips \"{hit.get('text', '')}\" by {hit.get('px', 0)}px"})
        elif rule == "table_pt":
            if hit.get("px", 99) < min_px:
                issues.append({"rule": "table_pt", "severity": "fail",
                               "msg": f"page {n}: table text {hit.get('px'):.1f}px is under 7pt"})
        elif rule == "hierarchy":
            issues.append({"rule": "hierarchy", "severity": "warn", "msg": hit.get("msg", "type scale")})
        elif rule == "empty":
            issues.append({"rule": "empty", "severity": "warn",
                           "msg": f"page {n} ({hit.get('type')}): ink covers {hit.get('ink', 0):.0%} of the page"})
        elif rule == "toc_clip":
            issues.append({"rule": "toc_clip", "severity": "fail",
                           "msg": f"page {n}: contents card clips \"{hit.get('text', '')}\""})
        elif rule == "toc_footer":
            issues.append({"rule": "toc_footer", "severity": "fail",
                           "msg": f"page {n}: contents overlaps the footer by {hit.get('dy', 0):.0f}px "
                                  f"(\"{hit.get('text', '')}\")"})
    return issues


# Playwright: each .page is one catalog page. Overflow, clipped cells, table pt, a coarse ink share.
MEASURE_JS = r"""
() => {
  const out = [];
  const pages = Array.from(document.querySelectorAll('.page'));
  for (const page of pages) {
    const n = +page.dataset.n, type = page.dataset.type;
    const pr = page.getBoundingClientRect();
    for (const el of page.querySelectorAll('*')) {
      if (el.classList.contains('bleed') || el.closest('.bleed') || el.classList.contains('wave')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const dx = Math.max(0, r.right - (pr.right + 1), pr.left - 1 - r.left);
      const dy = Math.max(0, r.bottom - (pr.bottom + 1), pr.top - 1 - r.top);
      if (dx > 3 || dy > 3) {
        out.push({rule: 'overflow', n, dx, dy, el: (el.className || el.tagName).toString().slice(0, 40),
                  text: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40)});
        break;
      }
    }
    const foot = page.querySelector('.foot');
    const fr = foot ? foot.getBoundingClientRect() : null;
    for (const card of page.querySelectorAll('.toc-e')) {
      const cr = card.getBoundingClientRect();
      const clipTxt = (el) => (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 48);
      if (card.scrollHeight > card.clientHeight + 2 || card.scrollWidth > card.clientWidth + 2) {
        out.push({rule: 'toc_clip', n, text: clipTxt(card)});
      }
      for (const el of card.querySelectorAll('.toc-name, .toc-pg, .toc-row, .toc-main')) {
        const r = el.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) continue;
        const dx = Math.max(0, r.right - (cr.right + 1), cr.left - 1 - r.left);
        const dy = Math.max(0, r.bottom - (cr.bottom + 1), cr.top - 1 - r.top);
        if (dx > 2 || dy > 2) {
          out.push({rule: 'toc_clip', n, dx, dy, text: clipTxt(el)});
          break;
        }
      }
      if (fr && cr.bottom > fr.top + 1) {
        out.push({rule: 'toc_footer', n, dy: cr.bottom - fr.top, text: clipTxt(card)});
      }
    }
    for (const c of page.querySelectorAll('td, th')) {
      const cut = c.scrollWidth - c.clientWidth;
      if (cut > 2) out.push({rule: 'clip', n, px: cut, text: (c.textContent || '').trim().slice(0, 40)});
      const px = parseFloat(getComputedStyle(c).fontSize);
      if (c.closest('.spec-tbl') && px && px < 9.2) out.push({rule: 'table_pt', n, px});
    }
    const title = page.querySelector('.pg-title');
    const body = page.querySelector('.lede, .body, .use');
    const cap = page.querySelector('.cap, .toc-desc, .stat-l');
    const tbl = page.querySelector('.spec-tbl td');
    const sz = el => el ? parseFloat(getComputedStyle(el).fontSize) : 0;
    if (title && body && sz(title) <= sz(body) + 0.5)
      out.push({rule: 'hierarchy', n, msg: 'title is not larger than body'});
    if (tbl && cap && sz(tbl) > sz(cap) + 1)
      out.push({rule: 'hierarchy', n, msg: 'table text larger than caption'});
    let ink = 0, tot = 0;
    const m = 24, cols = Math.max(1, Math.floor(pr.width / m)), rows = Math.max(1, Math.floor(pr.height / m));
    const grid = new Uint8Array(cols * rows);
    const mark = r => {
      const x0 = Math.max(0, Math.floor((r.left - pr.left) / m));
      const x1 = Math.min(cols - 1, Math.floor((r.right - pr.left - 1) / m));
      const y0 = Math.max(0, Math.floor((r.top - pr.top) / m));
      const y1 = Math.min(rows - 1, Math.floor((r.bottom - pr.top - 1) / m));
      for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) grid[y * cols + x] = 1;
    };
    for (const el of page.querySelectorAll('img, svg, table, canvas'))
      mark(el.getBoundingClientRect());
    for (const el of page.querySelectorAll('h1, h2, h3, p, li, td, th, .namebar, .stat-v, .prod-name, .toc-name, .pill, .cert, .kicker')) {
      if ((el.textContent || '').trim()) mark(el.getBoundingClientRect());
    }
    for (let i = 0; i < grid.length; i++) { tot++; if (grid[i]) ink++; }
    let maxBand = 0, run = 0;
    for (let y = 0; y < rows; y++) {
      let filled = 0;
      for (let x = 0; x < cols; x++) if (grid[y * cols + x]) filled++;
      if (filled < cols * 0.08) { run++; if (run > maxBand) maxBand = run; }
      else run = 0;
    }
    const share = tot ? ink / tot : 0;
    const band = rows ? maxBand / rows : 0;
    if (type !== 'cover' && type !== 'back' && (share < 0.18 || band > 0.42))
      out.push({rule: 'empty', n, type, ink: share, band});
  }
  return out;
}
"""


def visible(html: str) -> str:
    t = re.sub(r"data:[^\"'\s]+", " ", html)
    t = re.sub(r"<style[\s\S]*?</style>", " ", t, flags=re.I)
    t = re.sub(r"<script[\s\S]*?</script>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return unescape(re.sub(r"\s+", " ", t))


def _allowed_numbers(data: dict, planned: dict) -> set[str]:
    blob = json.dumps({k: v for k, v in data.items() if k != "kind"}, ensure_ascii=False)
    blob = re.sub(r"data:[^\"']+", " ", blob)
    blob = re.sub(r"#[0-9A-Fa-f]{6}", " ", blob)
    got = {t.replace(",", "") for t in NUM.findall(blob)}
    for pg in planned["pages"]:
        got.add(str(pg["n"]))
        got.add(f"{pg['n']:02d}")
        got.add(str(len(pg.get("products") or [])))
        got.add(str(len(pg.get("rows") or [])))
        got.add(str(len(pg.get("entries") or [])))
        got.add(str(len(pg.get("items") or [])))
    got.add(str(len(planned["pages"])))
    got.add(f"{len(planned['pages']):02d}")
    got.add(str(len(planned["products"])))
    return got


def _ok_number(tok: str, allowed: set[str], planned: dict) -> bool:
    raw = tok.replace(",", "")
    if raw in allowed or tok in allowed:
        return True
    if raw.endswith("%") and raw[:-1] in allowed:
        return True
    return False
