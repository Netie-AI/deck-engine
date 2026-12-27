"""Catalog pages as HTML. One .page per CSS page; Chrome prints them at the catalog's paper size."""
from __future__ import annotations

import re

from deck_engine import art, icons
from deck_engine.util import esc, mix, on_color, plain

from . import draw
from .plan import categories, plan, product_id, products
from .schema import FORMS

MISSING = None  # filled from labels at build
TABLE_PT = 7.5


def _cell_html(txt) -> str:
    """Same wrap as deck_engine.docs._cell_html: long tokens get <wbr> so a table stays in the page."""
    def soft(m):
        t = m.group(0)
        cut = re.sub(r"(?<=[/_\-.?&=@:])(?=\w)", "\x00", t)
        return "\x00".join("\x00".join(re.findall(r".{1,16}", p)) for p in cut.split("\x00"))
    return esc(re.sub(r"[\x21-\x7e]{25,}", soft, str(txt or "").replace("\x00", ""))).replace("\x00", "<wbr>")


def build(data: dict, planned: dict | None = None) -> str:
    planned = planned or plan(data)
    lab = planned["labels"]
    global MISSING
    MISSING = lab["missing"]
    w, h = planned["size_mm"]
    look = planned["look"]
    brand = data.get("brand") or {}
    ink = brand.get("ink") or "#1A1A1C"
    paper = brand.get("paper") or "#FFFFFF"
    accent = brand.get("accent") or "#1F5FBF"
    accent2 = brand.get("accent2") or mix(accent, "#111418", 0.25)
    muted = brand.get("muted") or mix(ink, paper, 0.45)
    soft = mix(paper, accent, 0.08)
    by_id = {product_id(p): p for p in products(data)}
    cats = {c["id"]: c for c in categories(data)}
    parts = [p_html(data, pg, planned, by_id, cats, lab, look) for pg in planned["pages"]]
    css = _css(w, h, ink, paper, accent, accent2, muted, soft, look)
    title = plain(data.get("title") or "Catalog")
    lang = data.get("lang") or "en"
    return (
        f'<!doctype html><html lang="{esc(lang)}"><head><meta charset="utf-8">'
        f"<title>{esc(title)}</title><style>{css}</style></head>"
        f'<body class="cat look-{esc(look)}" data-look="{esc(look)}">'
        f"{''.join(parts)}</body></html>"
    )


def p_html(data, pg, planned, by_id, cats, lab, look) -> str:
    fn = {
        "cover": _cover, "theme": _theme, "contents": _contents, "profile": _profile,
        "family": _family, "spread": _spread, "grid": _grid, "feature": _feature,
        "spec": _spec_page, "options": _options, "overview": _overview, "back": _back,
    }[pg["type"]]
    inner = fn(data, pg, planned, by_id, cats, lab)
    acc = _page_accent(data, pg, by_id, cats)
    cover = " cover" if pg["type"] in ("cover", "back") else ""
    return (
        f'<section class="page t-{esc(pg["type"])}{cover}" data-n="{pg["n"]}" data-type="{esc(pg["type"])}" '
        f'data-accent="{acc}" style="--page-accent:{acc}">'
        f"{inner}</section>"
    )


def _page_accent(data, pg, by_id, cats) -> str:
    brand = (data.get("brand") or {}).get("accent") or "#1F5FBF"
    if pg.get("category") and pg["category"] in cats and cats[pg["category"]].get("accent"):
        return cats[pg["category"]]["accent"]
    for pid in pg.get("products") or []:
        p = by_id.get(pid)
        if not p:
            continue
        cid = str(p.get("category") or "")
        if cid in cats and cats[cid].get("accent"):
            return cats[cid]["accent"]
    return brand


def _header(data, pg, lab, inner=True) -> str:
    if pg["type"] in ("cover",):
        return ""
    brand = (data.get("brand") or {}).get("name") or ""
    title = data.get("title") or ""
    return (
        f'<header class="run">'
        f'<span class="run-brand">{esc(brand)}</span>'
        f'<span class="run-title">{esc(title)}</span>'
        f"</header>"
    )


def _footer(data, pg, planned, lab) -> str:
    n, total = pg["n"], len(planned["pages"])
    brand = (data.get("brand") or {}).get("name") or ""
    ed = data.get("edition") or ""
    wave = '<svg class="wave bleed" viewBox="0 0 210 24" preserveAspectRatio="none" aria-hidden="true">'
    wave += '<path d="M0 14 Q 40 0 80 12 T 160 10 T 210 16 V24 H0z" fill="var(--page-accent)" opacity=".18"/>'
    wave += "</svg>"
    return (
        f'<footer class="foot">'
        f"{wave if planned['look'] == 'family' and pg['type'] not in ('cover',) else ''}"
        f'<span class="foot-meta">{esc(brand)}{" · " + esc(ed) if ed else ""}</span>'
        f'<span class="pno" data-page="{n}">{n:02d}</span>'
        f'<span class="foot-total">{n}/{total}</span>'
        f"</footer>"
    )


def _thumbs(data, cats, accent, paper, n=8) -> str:
    cards = "".join(
        f'<div class="thumb"><div class="thumb-pic">{_shot(p, (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or accent, paper, 280, 180)}</div>'
        f'<div class="cap">{esc(p["name"])}</div></div>'
        for p in products(data)[:n]
    )
    return f'<div class="thumbs">{cards}</div>' if cards else ""


def _cat_label(name) -> str:
    """Do not print the generic 'products' bucket or an empty category."""
    s = str(name or "").strip()
    if not s or s.lower() == "products":
        return ""
    return s


def _safe_src(src) -> str | None:
    """Only a data: image the user (or generated art) already supplied. No file paths or URLs."""
    s = str(src or "").strip()
    if s.startswith("data:image/") and "file:" not in s.lower():
        return s
    return None


def _shot(p: dict, accent: str, paper: str, w=640, h=420, img=None) -> str:
    img = img if img is not None else (p.get("image") or {})
    src = _safe_src(img.get("src"))
    if src:
        pass
    elif img.get("art"):
        pal = {"paper": paper, "accent": accent, "deep": mix(accent, "#111418", 0.4),
               "glow": mix(accent, "#ffffff", 0.35), "line": mix(accent, paper, 0.4)}
        pal.update(img.get("palette") or {})
        src = art.data_uri(img["art"], w, h, pal, img.get("seed") or product_id(p))
    elif (p.get("form") or "") in FORMS:
        src = draw.silhouette(p.get("form"), accent, paper, product_id(p), w, h)
    else:
        src = draw.placeholder(p.get("name") or "", accent, paper, w, h)
    lic = esc(img.get("licence") or "CC0")
    return f'<img class="shot" src="{esc(src)}" alt="{esc(p.get("name") or "")}" data-licence="{lic}">'


def _views(p: dict, accent: str, paper: str) -> str:
    """Extra pictures the product actually has. Never repeats the hero as fake thumbnails."""
    hero = p.get("image") or {}
    hero_key = (hero.get("src") or "") + "|" + (hero.get("art") or "") + "|" + str(hero.get("seed") or "")
    cards = []
    for v in p.get("views") or []:
        if not isinstance(v, dict) or not (v.get("src") or v.get("art")):
            continue
        key = (v.get("src") or "") + "|" + (v.get("art") or "") + "|" + str(v.get("seed") or "")
        if key == hero_key:
            continue
        cards.append(f'<div class="detail">{_shot(p, accent, paper, 280, 180, img=v)}</div>')
    return f'<div class="details">{"".join(cards)}</div>' if cards else ""


def _cover(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    name = brand.get("name") or ""
    accent, paper, ink = brand.get("accent") or "#1F5FBF", brand.get("paper") or "#FFFFFF", brand.get("ink") or "#1A1A1C"
    cover = data.get("cover") or {}
    default_art = "ui-agents" if planned["look"] in ("spread", "brochure") else "horizon"
    img = cover.get("image") or {"art": default_art, "licence": "CC0", "seed": "cover"}
    pal = {"paper": paper, "accent": accent, "deep": mix(accent, "#111418", 0.45),
           "glow": mix(accent, "#ffffff", 0.3), "line": mix(ink, paper, 0.5)}
    hero = _safe_src(img.get("src"))
    if hero:
        lic = img.get("licence") or "own"
    else:
        hero, lic = art.data_uri(img.get("art") or default_art, 1600, 1100, pal, img.get("seed") or "cover"), img.get("licence") or "CC0"
    kicker = cover.get("kicker") or lab["cover_kicker"]
    sub = cover.get("subtitle") or data.get("subtitle") or ""
    ed = data.get("edition") or ""
    mark = draw.wordmark(name, accent, ink)
    example = f'<div class="example-tag">{esc(lab["example"])}</div>' if data.get("example") else ""
    lineup = "".join(
        f'<div class="cover-chip">{_shot(p, (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or accent, paper, 240, 160)}'
        f'<span>{esc(p["name"])}</span></div>'
        for p in products(data)[:6]
    )
    return (
        f'<div class="cover-split">'
        f'<div class="cover-copy">'
        f'<img class="mark" src="{esc(mark)}" alt="{esc(name)}">{example}'
        f'<div class="kicker">{esc(kicker)}</div>'
        f'<h1 class="pg-title">{esc(data.get("title") or "")}</h1>'
        f'{f"<p class=lede>{esc(sub)}</p>" if sub else ""}'
        f'{f"<div class=edition>{esc(ed)}</div>" if ed else ""}'
        f'<div class="cover-chips">{lineup}</div>'
        f"</div>"
        f'<div class="cover-hero"><img src="{esc(hero)}" alt="" data-licence="{esc(lic)}"></div>'
        f"</div>"
        f"{_footer(data, pg, planned, lab)}"
    )


def _theme(data, pg, planned, by_id, cats, lab):
    company = data.get("company") or {}
    brand = data.get("brand") or {}
    accent, paper = brand.get("accent") or "#1F5FBF", brand.get("paper") or "#FFFFFF"
    benefits = company.get("benefits") or []
    points = "".join(
        f'<li>{icons.svg(b.get("icon") or "check", 18, accent) if isinstance(b, dict) else icons.svg("check", 18, accent)}'
        f'<span>{esc(b["text"] if isinstance(b, dict) else b)}</span></li>'
        for b in benefits[:6]
    )
    feats = []
    for f in (company.get("features") or [])[:4]:
        if not isinstance(f, dict):
            continue
        call = f'<span class="callout-inline" style="background:{accent};color:{on_color(accent)}">{esc(f.get("callout"))}</span>' if f.get("callout") else ""
        feats.append(f'<section class="feat"><h2 class="sec-title">{esc(f.get("title") or "")}{call}</h2>'
                     f'<p class="body">{esc(f.get("text") or "")}</p></section>')
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(company.get("headline") or lab["theme"])}</h1>'
        f'<p class="lede">{esc(company.get("profile") or "")}</p>'
        f'{f"<ul class=benefits>{points}</ul>" if points else ""}'
        f'{f"<div class=feat-list>{"".join(feats)}</div>" if feats else ""}'
        f"{_stats(company)}"
        f"{_toc(data, pg, by_id, cats, lab)}"
        f"{_footer(data, pg, planned, lab)}"
    )


def _toc(data, pg, by_id, cats, lab) -> str:
    brand = data.get("brand") or {}
    paper = brand.get("paper") or "#FFFFFF"
    accent = brand.get("accent") or "#1F5FBF"
    rows = []
    for e in pg.get("entries") or []:
        p = by_id.get(e["id"]) or {"name": e["name"]}
        acc = (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or accent
        n = e.get("page") or ""
        rows.append(
            f'<div class="toc-e" data-id="{esc(e["id"])}" data-to="{n}">'
            f'<div class="toc-shot">{_shot(p, acc, paper, 240, 150)}</div>'
            f'<div class="toc-main">'
            f'<div class="toc-row"><span class="toc-name">{_cell_html(e["name"])}</span>'
            f'<span class="toc-pg">{lab["page"]} {int(n):02d}</span></div></div></div>'
        )
    if not rows:
        return ""
    cols = max(1, min(3, int(pg.get("toc_cols") or 1)))
    title = f'<h2 class="sec-title">{esc(lab["contents"])}</h2>' if pg["type"] != "contents" else ""
    return f'{title}<div class="toc toc-{cols}">{"".join(rows)}</div>'


def _contents(data, pg, planned, by_id, cats, lab):
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(lab["contents"])}</h1>'
        f"{_toc(data, pg, by_id, cats, lab)}"
        f"{_footer(data, pg, planned, lab)}"
    )


def _profile(data, pg, planned, by_id, cats, lab):
    company = data.get("company") or {}
    facts = company.get("facts") or []
    fact_rows = "".join(
        f'<tr><th>{esc(f.get("label") if isinstance(f, dict) else f)}</th>'
        f'<td>{esc(f.get("value") if isinstance(f, dict) else "")}</td></tr>'
        for f in facts
    )
    brand = data.get("brand") or {}
    accent, paper = brand.get("accent") or "#1F5FBF", brand.get("paper") or "#FFFFFF"
    cert_h = "".join(f'<span class="cert">{esc(x)}</span>' for x in (company.get("certs") or []))
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(lab["profile"])}</h1>'
        f'<p class="lede">{esc(company.get("profile") or "")}</p>'
        f'<div class="profile-grid">'
        f'{f"<table class=kv>{fact_rows}</table>" if fact_rows else ""}'
        f"{_stats(company)}"
        f"</div>"
        f'{f"<div class=certs>{cert_h}</div>" if cert_h else ""}'
        f"{_toc(data, pg, by_id, cats, lab)}"
        f"{_footer(data, pg, planned, lab)}"
    )


def _stats(company: dict) -> str:
    tiles = "".join(
        f'<div class="stat"><div class="stat-v">{esc(s.get("value") if isinstance(s, dict) else s)}</div>'
        f'<div class="stat-l">{esc(s.get("label") if isinstance(s, dict) else "")}</div></div>'
        for s in (company.get("stats") or [])[:8]
    )
    return f'<div class="stats">{tiles}</div>' if tiles else ""


def _facts_span(p) -> str:
    bits = []
    for f in (p.get("facts") or [])[:4]:
        if isinstance(f, dict) and (f.get("value") not in (None, "") or f.get("label")):
            bits.append(f'<span class="fact"><b>{esc(f.get("value"))}</b> {esc(f.get("label"))}</span>')
    return f'<div class="facts">{"".join(bits)}</div>' if bits else ""


def _facts_tiles(p) -> str:
    bits = []
    for f in (p.get("facts") or [])[:4]:
        if isinstance(f, dict) and (f.get("value") not in (None, "") or f.get("label")):
            bits.append(
                f'<div class="fact-tile"><div class="stat-v">{esc(f.get("value"))}</div>'
                f'<div class="stat-l">{esc(f.get("label"))}</div></div>'
            )
    return f'<div class="facts-row">{"".join(bits)}</div>' if bits else ""


def _feat_row(p, accent) -> str:
    bits = []
    for n in (p.get("features") or [])[:5]:
        if not n:
            continue
        ico = icons.svg(n, 16, on_color(accent)) if icons.has(n) else f'<span>{esc(n)}</span>'
        bits.append(f'<span class="feat-ico" data-feature="{esc(n)}" title="{esc(n)}">{ico}</span>')
    return f'<div class="feats">{"".join(bits)}</div>' if bits else ""


def _tagline_use(p) -> str:
    tag, use = str(p.get("tagline") or "").strip(), str(p.get("use") or "").strip()
    parts = []
    if tag:
        parts.append(f'<p class="tagline">{esc(tag)}</p>')
    if use:
        parts.append(f'<p class="use">{esc(use)}</p>')
    return "".join(parts)


def _series_kicker(p, cats) -> str:
    series = str(p.get("series") or "").strip()
    if series:
        return f'<div class="kicker">{esc(series)}</div>'
    cat = cats.get(str(p.get("category") or ""), {}) or {}
    lab = _cat_label(cat.get("name") or p.get("category"))
    return f'<div class="kicker">{esc(lab)}</div>' if lab else ""


def _pills(p, cats, accent) -> str:
    series = str(p.get("series") or "").strip()
    cat = cats.get(str(p.get("category") or ""), {}) or {}
    cat_lab = _cat_label(cat.get("name") or p.get("category"))
    bits = []
    if series:
        bits.append(f'<div class="pill" style="background:{accent};color:{on_color(accent)}">{esc(series)}</div>')
    if cat_lab and cat_lab != series:
        bits.append(f'<div class="pill pill-cat">{esc(cat_lab)}</div>')
    return "".join(bits)


def _bullets(p, n=6) -> str:
    lis = "".join(f"<li>{esc(b)}</li>" for b in (p.get("bullets") or [])[:n])
    return f'<ul class="bl">{lis}</ul>' if lis else ""


def _models(data, ids, by_id, cats, accent, paper, lab, zigzag=True):
    out = []
    for i, pid in enumerate(ids):
        p = by_id.get(pid)
        if not p:
            continue
        acc = (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or accent
        bar_ink = on_color(acc)
        out.append(
            f'<article class="model" data-id="{esc(pid)}">'
            f'<div class="model-shot">{_shot(p, acc, paper)}</div>'
            f'<div class="model-meta">'
            f"{_pills(p, cats, acc)}"
            f'<div class="namebar" style="background:{acc};color:{bar_ink}">{esc(p["name"])}</div>'
            f"{_tagline_use(p)}"
            f"{_facts_span(p)}"
            f"{_feat_row(p, acc)}"
            f"{_bullets(p, 3)}"
            f"</div></article>"
        )
    return f'<div class="models">{"".join(out)}</div>'


def _spec_table(rows, models, lab, accent) -> str:
    if not rows:
        return ""
    ink = on_color(accent)
    heads = f'<th>{esc(lab["item"])}</th><th>{esc(lab["unit"])}</th>' + "".join(
        f'<th>{esc(m["name"])}</th>' for m in models
    )
    body, last_g = [], None
    n = 2 + len(models)
    for row in rows:
        g = row.get("group") or ""
        if g and g != last_g:
            body.append(f'<tr class="group"><td colspan="{n}">{esc(g)}</td></tr>')
            last_g = g
        cells = [f'<td>{_cell_html(row["item"])}</td>', f'<td>{_cell_html(row["unit"])}</td>']
        for m in models:
            pid = product_id(m)
            val = row["values"].get(pid)
            if val is None or val == "":
                cells.append(f'<td class="missing">{esc(lab["missing"])}</td>')
            else:
                cls = "num" if _looks_num(val) else ""
                cells.append(f'<td class="{cls}">{_cell_html(val)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="spec-wrap"><div class="spec-label" style="background:{accent};color:{ink}">{esc(lab["specs"])}</div>'
        f'<table class="tbl spec-tbl"><thead><tr style="background:{accent};color:{ink}">{heads}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def _looks_num(v) -> bool:
    s = str(v).strip().replace(",", "")
    if s.endswith("%"):
        s = s[:-1]
    try:
        float(s)
        return True
    except ValueError:
        return False


def _family(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    accent, paper = _page_accent(data, pg, by_id, cats), brand.get("paper") or "#FFFFFF"
    models = [by_id[i] for i in pg.get("products") or [] if i in by_id]
    series = pg.get("series") or (models[0].get("series") if models else "")
    line = (models[0].get("tagline") if models else "") or ""
    ink_on = on_color(accent)
    rail = (
        f'<aside class="rail" style="background:{accent};color:{ink_on}">'
        f'<div class="rail-line">{esc(line)}</div>'
        f'<h2 class="sec-title" style="color:{ink_on}">{esc(series)}</h2>'
        f'<div class="rail-n">{len(models)}</div>'
        f"</aside>"
    )
    table = _spec_table(pg.get("rows") or [], models, lab, accent)
    std, opt = [], []
    for m in models:
        std.extend(m.get("standard") or [])
        opt.extend(m.get("optional") or [])
    lists = (
        f'<div class="acc-row">{_list_block(lab["standard"], list(dict.fromkeys(std)))}'
        f"{_list_block(lab["optional"], list(dict.fromkeys(opt)))}</div>"
        if std or opt else ""
    )
    return (
        f"{_header(data, pg, lab)}"
        f'<div class="family-grid">{rail}<div class="main">'
        f"{_models(data, pg.get("products") or [], by_id, cats, accent, paper, lab)}"
        f"{table}{lists}</div></div>"
        f"{_footer(data, pg, planned, lab)}"
    )


def _spread(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    paper = brand.get("paper") or "#FFFFFF"
    pid = (pg.get("products") or [None])[0]
    p = by_id.get(pid) or {}
    accent = _page_accent(data, pg, by_id, cats)
    std = _list_block(lab["standard"], p.get("standard") or [])
    opt = _list_block(lab["optional"], p.get("optional") or [])
    return (
        f"{_header(data, pg, lab)}"
        f'<div class="spread-grid">'
        f'<div class="spread-left">'
        f"{_series_kicker(p, cats)}"
        f"{_pills(p, cats, accent)}"
        f'<h1 class="pg-title">{esc(p.get("name") or "")}</h1>'
        f"{_tagline_use(p)}"
        f'<div class="hero">{_shot(p, accent, paper, 900, 560)}</div>'
        f"{_views(p, accent, paper)}"
        f"{_facts_tiles(p)}"
        f"{_feat_row(p, accent)}"
        f"{_bullets(p, 6)}"
        f"</div>"
        f'<div class="spread-right">{_spec_table(pg.get("rows") or [], [p], lab, accent)}{std}{opt}</div>'
        f"</div>"
        f"{_footer(data, pg, planned, lab)}"
    )


def _list_block(title, items) -> str:
    if not items:
        return ""
    lis = "".join(f"<li>{esc(x)}</li>" for x in items[:12])
    return f'<div class="acc-block"><h3 class="h-small">{esc(title)}</h3><ul class="bl two">{lis}</ul></div>'


def _grid(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    paper = brand.get("paper") or "#FFFFFF"
    accent = _page_accent(data, pg, by_id, cats)
    cat = next((c for c in categories(data) if c["id"] == pg.get("category")), None)
    cards = []
    for pid in pg.get("products") or []:
        p = by_id.get(pid)
        if not p:
            continue
        acc = (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or accent
        cards.append(
            f'<article class="gcard" data-id="{esc(pid)}">'
            f'<div class="gshot">{_shot(p, acc, paper, 320, 200)}</div>'
            f"{_pills(p, cats, acc)}"
            f'<h3 class="prod-name">{esc(p["name"])}</h3>'
            f"{_tagline_use(p)}"
            f"{_facts_span(p)}"
            f"{_feat_row(p, acc)}"
            f"{_bullets(p, 2)}"
            f"</article>"
        )
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(_cat_label((cat or {}).get("name")) or lab["lineup"])}</h1>'
        f'<div class="ggrid" style="grid-template-columns:repeat({max(1, int(pg.get("grid_cols") or 3))},minmax(0,1fr))">{"".join(cards)}</div>'
        f"{_footer(data, pg, planned, lab)}"
    )


def _feature(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    accent = brand.get("accent") or "#1F5FBF"
    feats = (data.get("company") or {}).get("features") or []
    blocks = []
    for f in feats[:6]:
        if not isinstance(f, dict):
            continue
        call = f.get("callout")
        call_h = (
            f'<div class="callout-num" style="background:{accent};color:{on_color(accent)}">{esc(call)}</div>'
            if call else ""
        )
        blocks.append(
            f'<section class="feat">'
            f'<h2 class="sec-title">{esc(f.get("title") or "")}</h2>'
            f'<p class="body">{esc(f.get("text") or "")}</p>{call_h}</section>'
        )
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(lab["features"])}</h1>'
        f'<div class="feat-list">{"".join(blocks)}</div>'
        f"{_footer(data, pg, planned, lab)}"
    )


def _spec_page(data, pg, planned, by_id, cats, lab):
    models = [by_id[i] for i in pg.get("products") or [] if i in by_id]
    accent = _page_accent(data, pg, by_id, cats)
    series = pg.get("series") or (models[0].get("series") if models else "")
    name = (models[0]["name"] if models else lab["specs"])
    title = f"{series} · {name}" if series else name
    std, opt = [], []
    facts = "".join(_facts_span(m) for m in models)
    for m in models:
        std.extend(m.get("standard") or [])
        opt.extend(m.get("optional") or [])
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(title)} · {esc(lab["specs"])}</h1>'
        f"{facts}"
        f"{_spec_table(pg.get("rows") or [], models, lab, accent)}"
        f'<div class="acc-row">{_list_block(lab["standard"], list(dict.fromkeys(std)))}'
        f"{_list_block(lab["optional"], list(dict.fromkeys(opt)))}</div>"
        f"{_footer(data, pg, planned, lab)}"
    )


def _options(data, pg, planned, by_id, cats, lab):
    brand = data.get("brand") or {}
    accent = brand.get("accent") or "#1F5FBF"
    items = pg.get("items") or []
    cards = "".join(
        f'<div class="opt">{icons.svg("box", 22, accent)}<span>{esc(x)}</span></div>'
        for x in items[:12]
    )
    return (
        f"{_header(data, pg, lab)}"
        f'<h1 class="pg-title">{esc(lab["optional"])}</h1>'
        f'<div class="opt-grid">{cards}</div>'
        f"{_footer(data, pg, planned, lab)}"
    )


def _overview(data, pg, planned, by_id, cats, lab):
    models = [by_id[i] for i in pg.get("products") or [] if i in by_id]
    brand = data.get("brand") or {}
    paper = brand.get("paper") or "#FFFFFF"
    chunks = []
    for p in models:
        accent = (cats.get(str(p.get("category") or ""), {}) or {}).get("accent") or brand.get("accent") or "#1F5FBF"
        chunks.append(
            f"{_series_kicker(p, cats)}"
            f"{_pills(p, cats, accent)}"
            f'<h1 class="pg-title">{_cell_html(p.get("name") or "")}</h1>'
            f"{_tagline_use(p)}"
            f"{_facts_tiles(p)}"
            f'<div class="hero">{_shot(p, accent, paper, 1100, 480)}</div>'
            f"{_views(p, accent, paper)}"
            f"{_feat_row(p, accent)}"
            f"{_bullets(p, 8)}"
        )
    return (
        f"{_header(data, pg, lab)}"
        f"{''.join(chunks)}"
        f"{_footer(data, pg, planned, lab)}"
    )


def _back(data, pg, planned, by_id, cats, lab):
    company = data.get("company") or {}
    brand = data.get("brand") or {}
    name = brand.get("name") or ""
    accent, ink = brand.get("accent") or "#1F5FBF", brand.get("ink") or "#1A1A1C"
    contacts = company.get("contacts") or []
    lines = "".join(
        f'<div class="contact"><b>{esc(c.get("label") if isinstance(c, dict) else "")}</b> '
        f'{esc(c.get("value") if isinstance(c, dict) else c)}</div>'
        for c in contacts
    )
    certs = company.get("certs") or []
    cert_h = "".join(f'<span class="cert">{esc(x)}</span>' for x in certs)
    example = f'<p class="example-tag">{esc(lab["example"])}</p>' if data.get("example") else ""
    pal = {"paper": brand.get("paper") or "#FFFFFF", "accent": accent,
           "deep": mix(accent, "#111418", 0.4), "glow": mix(accent, "#ffffff", 0.3), "line": mix(ink, "#fff", 0.5)}
    band = art.data_uri("horizon" if planned["look"] == "spread" else "aisles", 1600, 420, pal, "back")
    return (
        f'<div class="back-band"><img src="{esc(band)}" alt="" data-licence="CC0"></div>'
        f"{_header(data, pg, lab)}"
        f'<img class="mark" src="{esc(draw.wordmark(name, accent, ink))}" alt="{esc(name)}">'
        f'<h1 class="pg-title">{esc(name)}</h1>'
        f'<p class="lede">{esc(company.get("profile") or "")}</p>'
        f'<div class="back-grid">'
        f'<div class="panel"><h2 class="sec-title">{esc(lab["contact"])}</h2>'
        f'<div class="contacts">{lines}</div>'
        f'<div class="qr"><img src="{esc(draw.qr_placeholder(accent))}" alt="QR"></div>'
        f'{f"<div class=certs>{cert_h}</div>" if cert_h else ""}</div>'
        f'<div class="panel">{_list_block(lab["optional"], pg.get("items") or [])}</div>'
        f"</div>"
        f"{example}"
        f"{_thumbs(data, cats, accent, brand.get('paper') or '#FFFFFF', n=6 if planned['look'] == 'spread' else 8)}"
        f"{_footer(data, pg, planned, lab)}"
    )


def _css(w, h, ink, paper, accent, accent2, muted, soft, look) -> str:
    # 7.5pt table text is ~10px; the check refuses anything under 7pt (9.3px).
    spread = look == "spread"
    lineup = look == "lineup"
    px, py, pb = (10, 8, 12) if (spread or lineup) else (12, 10, 14)
    pad = f"{py}mm {px}mm {pb}mm {px}mm"
    bleed_x = f"-{px}mm"
    cover_m = f"-{py}mm -{px}mm 0 -{px}mm"
    back_m = f"-{py}mm -{px}mm 4mm -{px}mm"
    wave_w = f"calc(100% + {2 * px}mm)"
    return f"""
@page{{size:{w}mm {h}mm;margin:0}}
html,body{{margin:0;background:#fff}}
*{{box-sizing:border-box}}
.cat{{color:{ink};font-family:"Segoe UI","Noto Sans","Noto Sans CJK SC","Noto Sans SC",sans-serif;
  font-size:10pt;line-height:1.35}}
.page{{width:{w}mm;height:{h}mm;background:{paper};color:{ink};padding:{pad};
  position:relative;overflow:hidden;break-after:page;page-break-after:always;display:flex;flex-direction:column;
  -webkit-print-color-adjust:exact;print-color-adjust:exact}}
.page.cover{{padding-bottom:12mm}}
.page:last-of-type,.page:last-child{{break-after:auto;page-break-after:auto}}
.sr-only{{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}}
.run{{display:flex;justify-content:space-between;font-size:8pt;color:{muted};border-bottom:0.4pt solid {mix(muted, paper, 0.5)};
  padding-bottom:2mm;margin-bottom:4mm;letter-spacing:.04em;text-transform:uppercase}}
.foot{{margin-top:auto;display:flex;align-items:flex-end;justify-content:space-between;padding-top:3mm;
  font-size:8pt;color:{muted};position:relative;min-height:8mm;flex:none;background:{paper};z-index:1}}
.pno{{font-weight:700;color:{paper};background:var(--page-accent,{accent});border-radius:3mm;
  min-width:10mm;text-align:center;padding:1mm 2.5mm;font-size:9pt}}
.foot-total{{display:none}}
.wave{{position:absolute;left:{bleed_x};right:{bleed_x};bottom:-2mm;width:{wave_w};height:10mm;pointer-events:none}}
.pg-title{{font-size:{'22pt' if spread else '20pt'};line-height:1.15;margin:0 0 3mm 0;color:{ink};font-weight:600;
  overflow-wrap:anywhere;word-break:break-word;min-width:0}}
.sec-title{{font-size:13pt;font-weight:600;margin:0 0 2mm 0;color:var(--page-accent,{accent})}}
.prod-name{{font-size:12pt;font-weight:700;margin:1mm 0;overflow-wrap:anywhere;word-break:break-word;min-width:0}}
.lede,.body,.use,.tagline{{font-size:10pt;color:{ink};margin:0 0 3mm 0}}
.tagline{{color:{muted}}}
.cap,.toc-desc{{font-size:8pt;color:{muted}}}
.h-small{{font-size:9pt;font-weight:700;margin:2mm 0 1mm 0;color:{accent}}}
.kicker{{font-size:8pt;letter-spacing:.16em;text-transform:uppercase;color:{accent};font-weight:700;margin-bottom:2mm}}
.example-tag{{display:inline-block;font-size:8pt;color:{muted};border:0.4pt solid {muted};padding:1mm 2mm;margin:2mm 0}}
.cover-split{{display:grid;grid-template-columns:42% 1fr;flex:1;min-height:0;height:100%;margin:{cover_m}}}
.cover-copy{{padding:14mm 12mm 10mm 12mm;display:flex;flex-direction:column;min-width:0;min-height:0;background:{paper}}}
.cover-hero{{min-height:0;height:100%;overflow:hidden}}
.cover-hero img{{width:100%;height:100%;object-fit:cover;display:block}}
.cover-chips{{display:grid;grid-template-columns:1fr 1fr;gap:2.5mm;margin-top:auto;padding-top:4mm}}
.cover-chip{{background:{soft};border-radius:1.5mm;padding:1.5mm;font-size:8pt}}
.cover-chip img{{width:100%;height:22mm;object-fit:cover;display:block;border-radius:1mm}}
.cover-chip span{{display:block;margin-top:1mm;font-weight:600;overflow-wrap:anywhere;word-break:break-word}}
.back-band{{margin:{back_m};height:42mm;overflow:hidden}}
.look-spread .back-band,.look-lineup .back-band{{height:36mm}}
.back-band img{{width:100%;height:100%;object-fit:cover;display:block}}
.mark{{height:12mm;max-width:100%;width:auto;display:block;margin-bottom:4mm;object-fit:contain;object-position:left}}
.edition{{margin-top:3mm;font-size:11pt;color:{muted}}}
.benefits{{list-style:none;margin:0 0 4mm 0;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:2mm 6mm}}
.benefits li{{display:flex;gap:2mm;align-items:flex-start;background:{soft};padding:2.5mm 3mm;border-radius:1.5mm}}
.benefits svg{{flex:none;margin-top:1pt}}
.thumbs{{display:flex;gap:3mm;margin-top:2mm;flex:none}}
.thumb{{flex:1;min-width:0}}
.thumb-pic img,.shot{{width:100%;height:auto;display:block;object-fit:contain}}
.thumb-pic{{background:{soft};border-radius:2mm;padding:2mm}}
.toc{{display:grid;gap:2mm;align-content:start;align-items:start;flex:none;min-width:0;margin-top:3mm;
  grid-auto-rows:min-content}}
.toc-1{{grid-template-columns:1fr}}
.toc-2{{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.toc-3{{grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,1fr)}}
.t-profile:has(.toc) .profile-grid,.t-theme:has(.toc) .benefits,.t-theme:has(.toc) .feat-list,.t-theme:has(.toc) .stats{{flex:none}}
.toc-e{{display:flex;align-items:flex-start;gap:2mm;background:{soft};padding:2mm 2.5mm;border-radius:2mm;
  min-width:0;min-height:min-content;height:auto;overflow:visible;flex-shrink:0}}
.toc-shot{{width:16mm;flex:none}}
.toc-shot img{{width:100%;height:12mm;object-fit:cover;display:block}}
.toc-main{{flex:1;min-width:0;min-height:min-content}}
.toc-row{{display:flex;align-items:flex-start;gap:2mm;font-size:10pt;min-width:0}}
.toc-name{{font-weight:700;flex:1;min-width:0;white-space:normal;overflow-wrap:anywhere;word-break:break-word}}
.toc-pg{{font-weight:700;color:{accent};white-space:nowrap;flex:none}}
.look-spread .toc-e{{padding:2.5mm 3mm}}
.look-spread .toc-shot{{width:16mm}}
.look-spread .toc-shot img{{height:12mm}}
.tags{{margin-top:1mm}}
.tag{{font-size:7.5pt;font-style:normal;background:{paper};padding:0 1.5mm;margin-right:1mm;border-radius:1mm}}
.callout-inline{{display:inline-block;font-size:8pt;padding:.4mm 1.6mm;border-radius:3mm;margin-left:2mm;vertical-align:middle}}
.profile-grid{{display:grid;grid-template-columns:1.2fr .8fr;gap:6mm;flex:1;align-content:start;min-height:0}}
.kv{{width:100%;border-collapse:collapse;font-size:9.5pt}}
.kv th{{text-align:left;padding:1.6mm 2mm;color:{muted};font-weight:600;width:42%}}
.kv td{{padding:1.6mm 2mm;border-bottom:0.4pt solid {mix(muted, paper, 0.6)}}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin-top:3mm;flex:none}}
.profile-grid .stats{{grid-template-columns:1fr 1fr;margin-top:0;height:100%;align-content:stretch}}
.stat,.fact-tile{{background:{soft};padding:3mm;border-radius:2mm}}
.profile-grid .stat{{display:flex;flex-direction:column;justify-content:center;min-height:22mm}}
.panel{{background:{soft};padding:4mm;border-radius:2mm}}
.stat-v{{font-size:16pt;font-weight:700;color:{accent}}}
.stat-l{{font-size:8pt;color:{muted}}}
.family-grid{{display:grid;grid-template-columns:18% 1fr;gap:5mm;flex:1;min-height:0}}
.family-grid .main{{display:flex;flex-direction:column;min-height:0;height:100%}}
.rail{{padding:5mm 4mm;border-radius:0 2mm 2mm 0;margin-left:-12mm;padding-left:12mm;display:flex;flex-direction:column;justify-content:center}}
.rail-line{{font-size:8.5pt;opacity:.85;margin-bottom:3mm}}
.rail-n{{font-size:28pt;font-weight:200;opacity:.35;margin-top:4mm}}
.models{{display:flex;flex-direction:column;gap:4mm;flex:1;min-height:0;justify-content:space-between}}
.model{{display:flex;gap:4mm;align-items:center;min-height:0;flex:1;background:{soft};border-radius:2mm;padding:3mm}}
.model:nth-child(even){{flex-direction:row-reverse}}
.model-shot{{width:42%;flex:none;align-self:stretch}}
.model-shot img{{width:100%;height:100%;max-height:52mm;object-fit:cover;border-radius:1.5mm;background:{paper}}}
.models:has(.model:nth-child(3)) .model-shot img{{max-height:36mm}}
.models:has(.model:nth-child(3)) .model{{flex:1;padding:2mm}}
.model-meta{{flex:1;min-width:0}}
.namebar{{font-size:12pt;font-style:italic;font-weight:700;padding:1.5mm 3mm;border-radius:1mm;
  overflow-wrap:anywhere;word-break:break-word;min-width:0}}
.models:has(.model:nth-child(4)) .model-shot img{{max-height:28mm}}
.facts{{display:flex;flex-wrap:wrap;gap:2mm;margin:2mm 0}}
.fact b{{color:var(--page-accent,{accent})}}
.feats{{display:flex;gap:1.5mm;margin:1mm 0}}
.spec-wrap{{margin-top:3mm;flex:none}}
.feat-list{{display:grid;grid-template-columns:1fr 1fr;gap:3mm;margin-top:4mm}}
.feat{{border-top:0.6pt solid {mix(accent, paper, 0.5)};padding-top:2.5mm}}
.back-grid{{display:grid;grid-template-columns:1fr 1fr;gap:6mm;align-items:start;flex:none}}
.t-back .thumbs{{display:grid;grid-template-columns:repeat(3,1fr);flex:1;align-content:stretch;gap:3mm;min-height:0;margin-top:3mm}}
.t-back .example-tag{{flex:none;margin:2mm 0}}
.t-back .thumb{{display:flex;flex-direction:column;min-width:0;min-height:0}}
.t-back .thumb-pic{{flex:1;min-height:24mm;padding:0;overflow:hidden}}
.t-back .thumb-pic img{{width:100%;height:100%;max-height:42mm;object-fit:cover;display:block;object-position:center}}
.t-back .cap{{flex:none}}
.look-spread .t-back .thumbs{{flex:none;max-height:40mm}}
.look-spread .t-back .thumb-pic{{height:18mm;flex:none}}
.look-spread .t-back .thumb-pic img{{height:18mm;max-height:18mm}}
.t-back .lede{{overflow:hidden;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical}}
.spec-label{{display:inline-block;font-size:8pt;font-weight:700;padding:1mm 3mm;border-radius:1mm 1mm 0 0}}
.spec-tbl{{width:100%;border-collapse:collapse;table-layout:fixed;font-size:{TABLE_PT}pt;line-height:1.25}}
.spec-tbl th,.spec-tbl td{{padding:1.1mm 1.6mm;border-bottom:0.35pt solid {mix(muted, paper, 0.55)};
  overflow-wrap:anywhere;word-break:break-word}}
.spec-tbl th{{font-weight:700;text-align:center}}
.spec-tbl td:first-child,.spec-tbl th:first-child{{text-align:left}}
.spec-tbl tr:nth-child(even) td{{background:{soft}}}
.spec-tbl .group td{{background:{mix(accent, paper, 0.18)};font-weight:700;text-align:left}}
.spec-tbl .num{{text-align:right;font-variant-numeric:tabular-nums}}
.spec-tbl .missing{{text-align:center;color:{muted};font-style:italic}}
.spread-grid{{display:grid;grid-template-columns:1.05fr .95fr;gap:6mm;flex:1;min-height:0}}
.spread-left,.spread-right{{min-width:0;display:flex;flex-direction:column;min-height:0}}
.spread-right .spec-wrap{{flex:1}}
.hero img{{width:100%;height:auto;max-height:48mm;object-fit:cover;background:{soft};border-radius:2mm}}
.details{{display:flex;gap:2mm;margin:1.5mm 0;flex:none}}
.detail{{flex:1;background:{soft};border-radius:1.5mm;padding:1mm;min-width:0}}
.detail img{{height:22mm;width:100%;object-fit:cover;display:block}}
.facts-row{{display:flex;gap:2mm;margin:2mm 0}}
.facts-row .fact-tile{{flex:1}}
.bl{{margin:1mm 0 2mm 1.1em;padding:0;font-size:9.5pt}}
.bl.two{{columns:2;column-gap:4mm}}
.ggrid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4mm;flex:1;align-content:start;min-height:0}}
.gcard{{background:{paper};border:0.4pt solid {mix(muted, paper, 0.5)};border-radius:2mm;padding:2.5mm;min-width:0;overflow:visible}}
.gshot img,.gshot svg{{width:100%;height:36mm;object-fit:cover;display:block}}
.gcard .use,.gcard .tagline{{margin:0 0 1mm 0;font-size:9pt}}
.gcard .facts{{font-size:8pt;margin:1mm 0;gap:1.5mm}}
.gcard .feats{{margin:1mm 0}}
.gcard .bl{{margin:0 0 0 1.1em;font-size:8.5pt}}
.pill-cat{{background:{soft};color:{ink};margin-left:1mm}}
.gshot{{background:{soft};border-radius:1.5mm;margin-bottom:2mm;padding:2mm}}
.pill{{display:inline-block;font-size:7.5pt;padding:.6mm 2mm;border-radius:3mm;margin-bottom:1mm}}
.feat{{position:relative}}
.callout-num{{position:absolute;right:0;top:3mm;width:16mm;height:16mm;border-radius:50%;
  display:flex;align-items:center;justify-content:center;font-size:11pt;font-weight:700}}
.opt-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:3mm}}
.opt{{display:flex;gap:2mm;align-items:center;background:{soft};padding:3mm;border-radius:2mm}}
.acc-row{{display:grid;grid-template-columns:1fr 1fr;gap:6mm;margin-top:3mm}}
.contacts{{font-size:10pt;margin:2mm 0 4mm 0}}
.contact{{margin:1mm 0}}
.certs{{display:flex;gap:2mm;flex-wrap:wrap;margin:3mm 0}}
.cert{{border:0.5pt solid {accent};color:{accent};padding:1mm 2.5mm;font-size:8pt;border-radius:1mm}}
.qr{{margin:3mm 0}}
.qr img{{width:18mm;height:18mm}}
""".replace("\n", "")
