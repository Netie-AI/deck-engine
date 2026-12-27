"""Map the user's tables and notes into a catalog spec. Specs are cells; empty stays empty.

No-key path: this file is the whole writer. With a model, prose (profile, taglines, look) may
come from the reply, then specs are written back from the tables so a model cannot invent a figure.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .plan import product_id
from .schema import FORMS, LOOKS, validate

NAME_H = re.compile(r"^(name|product|model|产品|名称)$", re.I)
ID_H = re.compile(r"^(id|sku|型号)$", re.I)
SERIES_H = re.compile(r"^(series|family|line|系列)$", re.I)
CAT_H = re.compile(r"^(category|group|class|类别|分类)$", re.I)
FORM_H = re.compile(r"^(form|形态)$", re.I)
EXAMPLE_MARK = re.compile(r"example data|not real|示例数据|非真实|虚构", re.I)
ITEM_H = re.compile(r"^(item|spec|parameter|param|规格|项目|参数)$", re.I)
UNIT_H = re.compile(r"^(unit|单位)$", re.I)
VALUE_H = re.compile(r"^(value|val|amount|规格值|数值)$", re.I)
USE_H = re.compile(r"^(use|tagline|desc|description|用途|说明)$", re.I)
SKIP_H = re.compile(r"^(image|photo|src|screenshot|pic|licence|license|views)$", re.I)
IMG_H = re.compile(r"^(image|photo|src|screenshot|pic)$", re.I)
DATA_IMG = re.compile(r"^data:image/(?:png|jpeg|jpg|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=\s]+$", re.I)
KV = re.compile(r"^([^\s:：|#*][^:：|]{0,24})[:：]\s*(\S.*)$")
SOFT = re.compile(r"app|software|saas|cloud|platform|suite|服务|软件|云")

SYSTEM_W = """You write a product catalog spec as one JSON object, "kind": "catalog". Not a Word document.

Rules
- Products and every spec value come from the tables. Copy cells exactly. An empty cell stays empty.
- Do not invent a figure, a product, a seat count or a measurement the tables lack.
- Prose (company.profile, product.use, tagline, bullets) only from the files, in their words.
- look is one of family, spread, lineup, brochure. Software and screenshots usually spread.
- brand.name from the files. Colours if the files name them, else omit.
- Images: keep src/art/licence the tables or files already have. Do not invent a photo.
- example: true and a note when the files say the data is an example.
Reply with the JSON object only."""

SCHEMA_W = {
    "type": "object",
    "required": ["kind", "title", "brand", "products"],
    "properties": {
        "kind": {"type": "string", "enum": ["catalog"]},
        "title": {"type": "string"},
        "brand": {"type": "object"},
        "products": {"type": "array"},
        "company": {"type": "object"},
        "look": {"type": "string"},
        "page": {"type": "object"},
        "cover": {"type": "object"},
        "studio_gaps": {"type": "array", "items": {"type": "string"}},
    },
}


def _col_key(c) -> str:
    """Studio datasets store columns as {key, type, ...} dicts from D.parse, not strings."""
    if isinstance(c, dict):
        return str(c.get("key") or c.get("name") or c.get("label") or "").strip()
    return str(c).strip()


def _cols(ds: dict) -> list[str]:
    if ds.get("columns"):
        return [k for k in (_col_key(c) for c in ds["columns"]) if k]
    rows = ds.get("rows") or []
    if rows and isinstance(rows[0], dict):
        return [str(k) for k in rows[0].keys()]
    return []


def example_from(prompt: str = "", files=None, answers: str = "", flag: bool = False) -> bool:
    """Fictional only when the caller says so, or the notes/prompt use the disclaimer phrase.

    A product or company whose name happens to contain 'example' is not an example catalog.
    """
    if flag:
        return True
    blob = "\n".join([prompt or "", answers or ""] + [t for _, t in (files or [])])
    return bool(EXAMPLE_MARK.search(blob))


def _row_dict(row, cols: list[str], text: dict | None = None) -> dict:
    if isinstance(row, dict):
        d = {str(k): row.get(k) for k in cols} if cols else {str(k): v for k, v in row.items()}
    elif isinstance(row, (list, tuple)):
        d = {cols[i]: row[i] if i < len(row) else "" for i in range(len(cols))}
    else:
        d = {}
    if isinstance(text, dict):
        for k in cols or text:
            src = text.get(k)
            if src not in (None, ""):
                d[k] = src
    return d


def _cell(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def _pick(headers: list[str], rx: re.Pattern) -> str | None:
    for h in headers:
        if rx.match(h.strip()):
            return h
    return None


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "product"


def _look_of(prompt: str, answers: str, products: list[dict]) -> str:
    blob = f"{prompt} {answers}".lower()
    for look in LOOKS:
        if look in blob:
            return look
    if any(w in blob for w in ("landscape", "横版", "一页一款")):
        return "spread"
    if any(w in blob for w in ("grid", "一览", "lineup")):
        return "lineup"
    forms = " ".join(str(p.get("form") or p.get("use") or p.get("name") or "") for p in products)
    if SOFT.search(blob) or SOFT.search(forms):
        return "spread"
    return "family"


FILE_EXT = re.compile(r"\.(csv|xlsx|xlsm|tsv|json|txt)$", re.I)


def _is_file_name(ds: dict, s: str) -> bool:
    """True when s is the upload's filename or its stem, not a product category."""
    t = (s or "").strip()
    if not t:
        return True
    if FILE_EXT.search(t):
        return True
    f = str(ds.get("file") or "")
    if not f:
        return False
    stem = Path(f).stem.lower()
    t_norm = re.sub(r"[^a-z0-9]+", "", t.lower())
    f_norm = re.sub(r"[^a-z0-9]+", "", stem)
    if t_norm and t_norm == f_norm:
        return True
    if t.lower() == f.lower() or t.lower().startswith(f.lower() + " /") or t.lower().startswith(f.lower() + "/"):
        return True
    return False


def _table_group(ds: dict) -> str:
    """A real grouping name: a category column's table is not this; a sheet title can be.

    The upload filename (tableware.csv, tableware.xlsx / Sheet1) is never a category.
    """
    sheet = str(ds.get("sheet") or "").strip()
    if sheet and sheet.lower() not in ("sheet1", "sheet", "data"):
        return sheet
    for cand in (ds.get("label"), ds.get("about")):
        s = str(cand or "").strip()
        if s and not _is_file_name(ds, s):
            return s
    return ""


def _spec(item, unit, value, group="") -> dict:
    sp = {"item": item, "unit": unit or "", "value": value if value not in (None, "") else ""}
    if group:
        sp["group"] = group
    return sp


def _from_wide(ds: dict) -> list[dict]:
    cols = _cols(ds)
    name_h = _pick(cols, NAME_H) or _pick(cols, ID_H) or (cols[0] if cols else None)
    if not name_h:
        return []
    series_h, cat_h = _pick(cols, SERIES_H), _pick(cols, CAT_H)
    form_h, use_h = _pick(cols, FORM_H), _pick(cols, USE_H)
    id_h = _pick(cols, ID_H)
    skip = {name_h, series_h, cat_h, form_h, use_h, id_h}
    group = _table_group(ds)
    out = []
    rows = ds.get("rows") or []
    texts = ds.get("texts") or []
    for i, row in enumerate(rows):
        d = _row_dict(row, cols, texts[i] if i < len(texts) else None)
        name = _cell(d.get(name_h))
        if not name:
            continue
        specs = []
        for h in cols:
            if h in skip or not h or SKIP_H.match(h):
                continue
            item = re.sub(r"[_-]+", " ", h).strip()
            specs.append(_spec(item, "", _cell(d.get(h)), group=group))
        cat = _cell(d.get(cat_h)) if cat_h else group
        p = {
            "id": _cell(d.get(id_h)) or _slug(name),
            "name": name,
            "series": _cell(d.get(series_h)) if series_h else "",
            "category": cat,
            "use": _cell(d.get(use_h)) if use_h else "",
            "specs": specs,
        }
        form = _cell(d.get(form_h)) if form_h else ""
        if form:
            fl = form.lower()
            if fl in FORMS:
                p["form"] = fl
            else:
                p["specs"].insert(0, _spec(re.sub(r"[_-]+", " ", form_h).strip() or "form", "", form, group=group))
        img_h = _pick(cols, IMG_H)
        img = _cell(d.get(img_h)) if img_h else ""
        if DATA_IMG.match(img.replace("\n", "")):
            p["image"] = {"src": re.sub(r"\s+", "", img), "licence": "own"}
        out.append(p)
    return out


def _from_long(ds: dict) -> list[dict]:
    cols = _cols(ds)
    name_h, item_h = _pick(cols, NAME_H) or _pick(cols, ID_H), _pick(cols, ITEM_H)
    if not name_h or not item_h:
        return []
    unit_h, value_h = _pick(cols, UNIT_H), _pick(cols, VALUE_H)
    series_h, cat_h = _pick(cols, SERIES_H), _pick(cols, CAT_H)
    group = _table_group(ds)
    by, order = {}, []
    rows = ds.get("rows") or []
    texts = ds.get("texts") or []
    for i, row in enumerate(rows):
        d = _row_dict(row, cols, texts[i] if i < len(texts) else None)
        name = _cell(d.get(name_h))
        item = _cell(d.get(item_h))
        if not name or not item:
            continue
        if name not in by:
            by[name] = {
                "id": _slug(name), "name": name,
                "series": _cell(d.get(series_h)) if series_h else "",
                "category": _cell(d.get(cat_h)) if cat_h else group,
                "specs": [],
            }
            order.append(name)
        unit = _cell(d.get(unit_h)) if unit_h else ""
        val = _cell(d.get(value_h)) if value_h else ""
        by[name]["specs"].append(_spec(item, unit, val, group=group))
    return [by[n] for n in order]


def _company_from_files(files: list[tuple[str, str]], prompt: str) -> dict:
    company: dict = {"contacts": [], "facts": [], "certs": []}
    blob = "\n".join(t for _, t in files) + "\n" + (prompt or "")
    for raw in blob.splitlines():
        m = KV.match(raw.strip())
        if not m:
            continue
        lab, val = m.group(1).strip(), m.group(2).strip()
        key = lab.lower()
        if key in ("company", "brand", "厂商", "公司"):
            company["name"] = val
        elif key in ("profile", "about", "简介"):
            company["profile"] = val
        elif key in ("email", "mail", "邮箱"):
            company["contacts"].append({"label": "Email", "value": val})
        elif key in ("phone", "tel", "电话"):
            company["contacts"].append({"label": "Phone", "value": val})
        elif key in ("web", "url", "website", "网站"):
            company["contacts"].append({"label": "Web", "value": val})
        elif key in ("post", "address", "addr", "地址"):
            company["contacts"].append({"label": "Post", "value": val})
        elif key in ("cert", "certs", "认证"):
            company["certs"].append(val)
        elif key in ("headline", "标题"):
            company["headline"] = val
    if not company.get("name"):
        for n, t in files:
            first = next((ln.strip() for ln in t.splitlines() if ln.strip()), "")
            if first and len(first) <= 60 and not first.endswith((".", "。")):
                company["name"] = first[:80]
                break
    return company


def from_sources(prompt: str, files: list[tuple[str, str]], sets: list[dict],
                 lang="en", look=None, answers="", example=False) -> dict:
    """Catalog spec from tables and notes. Spec values are cells; a blank cell stays blank."""
    products, seen = [], set()
    for ds in sets or []:
        if not isinstance(ds, dict):
            continue
        cols = _cols(ds)
        rows = _from_long(ds) if _pick(cols, ITEM_H) and _pick(cols, NAME_H) else _from_wide(ds)
        for p in rows:
            pid = product_id(p)
            if pid in seen:
                # same product in a second table: append specs
                old = next(x for x in products if product_id(x) == pid)
                have = {(s["item"], s.get("unit") or "") for s in old.get("specs") or []}
                for s in p.get("specs") or []:
                    if (s["item"], s.get("unit") or "") not in have:
                        old.setdefault("specs", []).append(s)
                continue
            seen.add(pid)
            products.append(p)
    if not products:
        raise ValueError("no products in the tables: need a name column, or name + item rows")
    company = _company_from_files(files or [], prompt or "")
    brand_name = company.pop("name", None) or "Catalog"
    look = look if look in LOOKS else _look_of(prompt or "", answers or "", products)
    title = (prompt or "").strip().split("\n")[0][:80] or f"{brand_name} catalog"
    if len(title) > 70:
        title = f"{brand_name} catalog"
    data = {
        "kind": "catalog",
        "title": title,
        "lang": lang if lang in ("en", "zh") else "en",
        "look": look,
        "brand": {"name": brand_name},
        "company": {k: v for k, v in company.items() if v},
        "products": products,
    }
    if example_from(prompt, files, answers, example):
        data["example"] = True
        data["note"] = "Example data, not real" if data["lang"] == "en" else "示例数据，非真实产品"
    _attach_pictures(data, files or [])
    errs = validate(data)
    if errs:
        raise ValueError("; ".join(errs[:6]))
    return data


def _stem(name: str) -> str:
    base = re.sub(r"\.(png|jpe?g|webp|gif|svg)$", "", (name or "").split("/")[-1], flags=re.I)
    return _slug(base)


def _data_uri(text: str) -> str | None:
    t = re.sub(r"\s+", "", (text or "").strip())
    if DATA_IMG.match(t) or t.startswith("data:image/"):
        return t[:1_500_000]
    return None


def _attach_pictures(data: dict, files: list[tuple[str, str]]) -> None:
    """Use photos and screenshots the user gave. Never copy one image onto other products as fake thumbs."""
    named: dict[str, str] = {}
    cover = None
    for n, t in files:
        src = _data_uri(t)
        if not src:
            continue
        stem = _stem(n)
        if stem in ("cover", "hero", "banner", "front"):
            cover = src
        else:
            named[stem] = src
    for p in data.get("products") or []:
        if (p.get("image") or {}).get("src"):
            continue
        for key in (_slug(p.get("id") or ""), _slug(p.get("name") or "")):
            if key and key in named:
                p["image"] = {"src": named[key], "licence": "own"}
                break
    used = {(p.get("image") or {}).get("src") for p in data.get("products") or []}
    extras = [(stem, src) for stem, src in named.items() if src not in used]
    for p in data.get("products") or []:
        pid, name = _slug(p.get("id") or ""), _slug(p.get("name") or "")
        hero = (p.get("image") or {}).get("src")
        views = list(p.get("views") or [])
        for stem, src in extras:
            if src == hero:
                continue
            if stem.startswith(pid + "-") or stem.startswith(name + "-"):
                views.append({"src": src, "licence": "own"})
        # drop a view that is the same picture as the hero
        seen, kept = {hero}, []
        for v in views:
            if not isinstance(v, dict):
                continue
            key = v.get("src") or v.get("art")
            if key and key not in seen:
                seen.add(key)
                kept.append(v)
        if kept:
            p["views"] = kept[:6]
    if cover and not ((data.get("cover") or {}).get("image") or {}).get("src"):
        data.setdefault("cover", {})["image"] = {"src": cover, "licence": "own"}


def _source_blob(files: list[tuple[str, str]], sets: list[dict], prompt: str) -> str:
    parts = [prompt or ""]
    for n, t in files or []:
        parts.append(t)
    for ds in sets or []:
        parts.append(json.dumps(ds, ensure_ascii=False))
    return "\n".join(parts)


NUM = re.compile(r"(?<![A-Za-z0-9_#])[-+]?\d[\d,]*(?:\.\d+)?%?")


def _allowed(blob: str) -> set[str]:
    return {t.replace(",", "") for t in NUM.findall(blob or "")}


def _ok(tok: str, allowed: set[str]) -> bool:
    raw = tok.replace(",", "")
    return raw in allowed or tok in allowed or (raw.endswith("%") and raw[:-1] in allowed)


def _ground_text(text: str, allowed: set[str]) -> str:
    if not text:
        return text
    keep = []
    for sent in re.split(r"(?<=[。．.!?])\s+", text):
        if all(_ok(t, allowed) for t in NUM.findall(sent)):
            keep.append(sent)
    return " ".join(keep).strip()


def merge_model(floor: dict, raw: dict) -> dict:
    """Specs, products and facts stay the floor (the tables). Prose and look may come from the model."""
    if not isinstance(raw, dict):
        return floor
    out = json.loads(json.dumps(floor))
    look = raw.get("look")
    if look in LOOKS:
        out["look"] = look
    if isinstance(raw.get("title"), str) and raw["title"].strip():
        out["title"] = raw["title"].strip()[:120]
    brand = raw.get("brand") if isinstance(raw.get("brand"), dict) else {}
    if str(brand.get("name") or "").strip():
        out.setdefault("brand", {})["name"] = str(brand["name"]).strip()[:80]
    for k in ("accent", "accent2", "ink", "paper"):
        v = brand.get(k)
        if isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            out.setdefault("brand", {})[k] = v
    src = json.dumps(floor, ensure_ascii=False)
    allowed = _allowed(src)
    co_in, co = raw.get("company") if isinstance(raw.get("company"), dict) else {}, out.setdefault("company", {})
    for k in ("profile", "headline"):
        if isinstance(co_in.get(k), str):
            t = _ground_text(co_in[k], allowed)
            if t:
                co[k] = t[:800]
    if isinstance(co_in.get("benefits"), list):
        co["benefits"] = [b for b in co_in["benefits"][:6]
                          if isinstance(b, dict) and _ground_text(str(b.get("text") or ""), allowed)]
    by = {product_id(p): p for p in out.get("products") or []}
    for p in raw.get("products") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or p.get("name") or "").strip()
        dst = by.get(pid) or by.get(_slug(str(p.get("name") or "")))
        if not dst:
            continue
        for k in ("use", "tagline"):
            if isinstance(p.get(k), str):
                t = _ground_text(p[k], allowed)
                if t:
                    dst[k] = t[:400]
        if isinstance(p.get("bullets"), list):
            dst["bullets"] = [str(b)[:200] for b in p["bullets"][:8]
                              if isinstance(b, str) and _ground_text(b, allowed)]
        # images and spec values stay on the floor: a model must not invent a photo or a figure
    return out


def write(o: dict, stage=None, progress=None) -> dict:
    """Doc Studio writer for format catalog. Same return shape as work.write."""
    from deck_engine.studio import jsonfix, model, provider

    stage = stage or (lambda *a, **k: None)
    files = list(o.get("files") or []) + list(o.get("pictures") or [])
    example = bool(o.get("example")) or example_from(o.get("prompt") or "", files, o.get("answers") or "")
    stage("write", "running", "no model key: mapping tables into a catalog" if not model.available()
          else "writing a catalog spec")
    floor = from_sources(o.get("prompt") or "", files, o.get("sets") or [],
                         lang=o.get("lang") or "en", answers=o.get("answers") or "", example=example)
    usage: list = []
    gaps: list[str] = []
    spec = floor
    if model.available():
        role = (o.get("roles") or {}).get("write") or {"model": "write", "effort": "high"}
        user = (o.get("answers") or "") + "\n\n" + (o.get("tables") or "") + "\n\n" + (o.get("files_text") or "")
        user = (f"## Request\n{o.get('prompt') or '(read the tables)'}\n\n{user}\n\n"
                "Reply with the catalog JSON. Spec values must match the tables.")
        text, u = model.ask(SYSTEM_W, user, model=role["model"], effort=role["effort"], max_tokens=16000,
                            progress=progress, schema=SCHEMA_W if provider.is_direct() else None)
        usage = [u]
        raw = jsonfix.json_from(text)
        gaps = [str(g)[:200] for g in (raw.pop("studio_gaps", None) or [])][:8]
        spec = merge_model(floor, raw)
    stage("write", "done", f"{len(spec.get('products') or [])} product(s)")
    stage("check", "running")
    errs = validate(spec)
    if errs:
        spec = floor
        errs = validate(spec)
    if errs:
        from deck_engine.studio import build
        raise build.BuildError("the catalog does not validate: " + "; ".join(errs[:4]))
    stage("check", "done", "specs from the tables, empty cells left empty")
    return {"spec": spec, "gaps": gaps, "usage": usage, "rounds": 0, "untraced": [], "leaks": [],
            "placeholder": False}


def revise(o: dict, spec: dict, instruction: str, stage=None, progress=None) -> dict:
    """Keep a catalog a catalog. Specs stay table cells; the model may change prose."""
    from deck_engine.studio import jsonfix, model, provider, build as B

    stage = stage or (lambda *a, **k: None)
    if not model.available():
        from doc_studio.work import NEEDS_A_MODEL
        raise B.BuildError("changes in words " + NEEDS_A_MODEL)
    files = list(o.get("files") or []) + list(o.get("pictures") or [])
    look = spec.get("look") if isinstance(spec, dict) else None
    try:
        floor = from_sources(o.get("prompt") or "", files, o.get("sets") or [],
                             lang=o.get("lang") or (spec.get("lang") if isinstance(spec, dict) else None) or "en",
                             look=look, answers=o.get("answers") or "",
                             example=bool(isinstance(spec, dict) and spec.get("example")))
    except ValueError:
        floor = spec if isinstance(spec, dict) and spec.get("kind") == "catalog" else spec
    role = (o.get("roles") or {}).get("write") or {"model": "write", "effort": "high"}
    user = (f"## Request\n{o.get('prompt') or '(read the tables)'}\n\n"
            f"{o.get('answers') or ''}\n\n{o.get('tables') or ''}\n\n"
            f"## Current catalog spec\n{json.dumps(spec, ensure_ascii=False)}\n\n"
            f"## Change requested\n{instruction.strip()}\n\n"
            "Reply with the catalog JSON, kind catalog. Spec values must match the tables.")
    stage("write", "running", "revising the catalog spec")
    text, u = model.ask(SYSTEM_W, user, model=role["model"], effort=role["effort"], max_tokens=16000,
                        progress=progress, schema=SCHEMA_W if provider.is_direct() else None)
    raw = jsonfix.json_from(text)
    gaps = [str(g)[:200] for g in (raw.pop("studio_gaps", None) or [])][:8]
    new = merge_model(floor, raw)
    stage("write", "done", f"{len(new.get('products') or [])} product(s)")
    stage("check", "running")
    errs = validate(new)
    if errs:
        new = floor
        errs = validate(new)
    if errs:
        raise B.BuildError("the catalog does not validate: " + "; ".join(errs[:4]))
    stage("check", "done", "specs from the tables, empty cells left empty")
    return {"spec": new, "gaps": gaps, "usage": [u], "rounds": 0, "untraced": [], "leaks": [],
            "placeholder": False}
