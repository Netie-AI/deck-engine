"""Catalog input: company, categories, products, specs. Colours are #RRGGBB. Every picture
names a licence. Specs are cells the caller gave; empty becomes missing at render, never a guess.
"""
from __future__ import annotations

import re

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
LOOKS = ("family", "spread", "lineup", "brochure")
SIZES = ("A4", "A3")
ORIENTS = ("portrait", "landscape")
FORMS = ("device", "panel", "module", "app", "station", "pack")
IMAGE_LICENCE = ("CC0", "Pexels", "own", "ai")
LANGS = ("en", "zh")


def product_field_tokens(p: dict, *, category_name: str | None = None) -> list[tuple[str, str]]:
    """(field, token) for every provided product value that must appear on that product's pages."""
    out = []

    def add(field, val):
        s = str(val if val is not None else "").strip()
        if s:
            out.append((field, s))

    add("name", p.get("name"))
    add("series", p.get("series"))
    add("tagline", p.get("tagline"))
    add("use", p.get("use"))
    cat = str(p.get("category") or "").strip()
    if cat and cat.lower() != "products":
        add("category", category_name or cat)
    for f in p.get("facts") or []:
        if isinstance(f, dict):
            add("facts", f.get("value"))
            add("facts", f.get("label"))
    for sp in p.get("specs") or []:
        if isinstance(sp, dict):
            add("specs", sp.get("item"))
            if sp.get("value") not in (None, ""):
                add("specs", sp.get("value"))
            add("specs", sp.get("unit"))
    for key in ("standard", "optional", "bullets"):
        for x in p.get(key) or []:
            add(key, x)
    for n in p.get("features") or []:
        add("features", n)
    return out


def validate(data) -> list[str]:
    """'path: problem' lines, same shape as deck_engine.schema.validate."""
    if not isinstance(data, dict):
        return ["catalog: must be a JSON object"]
    err = []
    if data.get("kind") not in (None, "catalog"):
        err.append(f"kind: '{data.get('kind')}' must be catalog")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        err.append("title: a non-empty string")
    lang = data.get("lang", "en")
    if lang not in LANGS:
        err.append(f"lang: '{lang}' is not en or zh")
    look = data.get("look", "family")
    if look not in LOOKS:
        err.append(f"look: '{look}' is not one of {LOOKS}")
    page = data.get("page") or {}
    if not isinstance(page, dict):
        err.append("page: an object {size, orient}")
        page = {}
    size = page.get("size", "A4")
    orient = page.get("orient", "portrait")
    if size not in SIZES:
        err.append(f"page.size: '{size}' is not A4 or A3")
    if orient not in ORIENTS:
        err.append(f"page.orient: '{orient}' is not portrait or landscape")
    brand = data.get("brand") or {}
    if not isinstance(brand, dict) or not str(brand.get("name") or "").strip():
        err.append("brand.name: a non-empty string")
    else:
        for k in ("accent", "accent2", "ink", "paper"):
            if k in brand and not HEX.match(str(brand[k])):
                err.append(f"brand.{k}: #RRGGBB")
    products = data.get("products")
    if not isinstance(products, list) or not products:
        err.append("products: need at least one product")
        return err
    ids = []
    for i, p in enumerate(products):
        pre = f"products[{i}]"
        if not isinstance(p, dict):
            err.append(f"{pre}: an object")
            continue
        if not str(p.get("name") or "").strip():
            err.append(f"{pre}.name: a non-empty string")
        pid = str(p.get("id") or p.get("name") or "").strip()
        if not pid:
            err.append(f"{pre}.id: a non-empty string")
        elif pid in ids:
            err.append(f"{pre}.id: duplicate '{pid}'")
        else:
            ids.append(pid)
        err += _image(p.get("image"), f"{pre}.image")
        for j, v in enumerate(p.get("views") or []):
            err += _image(v, f"{pre}.views[{j}]")
        for j, sp in enumerate(p.get("specs") or []):
            if not isinstance(sp, dict) or not str(sp.get("item") or "").strip():
                err.append(f"{pre}.specs[{j}].item: a non-empty string")
            elif sp.get("value") not in (None, "") and not isinstance(sp.get("value"), (str, int, float)):
                err.append(f"{pre}.specs[{j}].value: a string or number, or empty")
        for key in ("standard", "optional", "bullets", "features"):
            v = p.get(key)
            if v is not None and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                err.append(f"{pre}.{key}: a list of strings")
        facts = p.get("facts")
        if facts is not None:
            if not isinstance(facts, list):
                err.append(f"{pre}.facts: a list of {{label, value}}")
            else:
                for j, f in enumerate(facts):
                    if not isinstance(f, dict) or not str(f.get("label") or "").strip():
                        err.append(f"{pre}.facts[{j}]: {{label, value}}")
    for i, c in enumerate(data.get("categories") or []):
        pre = f"categories[{i}]"
        if not isinstance(c, dict) or not str(c.get("id") or c.get("name") or "").strip():
            err.append(f"{pre}: {{id, name}}")
        elif c.get("accent") and not HEX.match(str(c["accent"])):
            err.append(f"{pre}.accent: #RRGGBB")
    company = data.get("company") or {}
    if company and not isinstance(company, dict):
        err.append("company: an object")
    elif isinstance(company, dict):
        err += _image(company.get("image"), "company.image")
        err += _image((data.get("cover") or {}).get("image") if isinstance(data.get("cover"), dict) else None,
                      "cover.image")
    return err


def _image(img, path: str) -> list[str]:
    if img is None:
        return []
    if not isinstance(img, dict):
        return [f"{path}: an object with licence"]
    lic = img.get("licence")
    if lic not in IMAGE_LICENCE:
        return [f"{path}.licence: one of {IMAGE_LICENCE} (law 2 / LICENCES.md)"]
    if img.get("art") and img.get("src"):
        return [f"{path}: art or src, not both"]
    if lic == "ai" and not img.get("generator"):
        return [f"{path}: licence ai needs generator"]
    src = img.get("src")
    if src not in (None, ""):
        s = str(src).strip()
        if not s.startswith("data:image/"):
            return [f"{path}.src: a data: URI from the input, not a file path or URL"]
    return []
