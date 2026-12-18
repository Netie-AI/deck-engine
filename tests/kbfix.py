"""Small fictional KB templates, drawn here with PIL: no company page is ever in the repo (law 2).

A template is <kb>/<collection>/<item>/pNNN.json + pNNN.blank.jpg, as the hub's .tpl folders are laid out.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1280, 720


def blank(kind: str) -> Image.Image:
    im = Image.new("RGB", (W, H), (244, 246, 249))
    d = ImageDraw.Draw(im)
    for x0 in (0.06, 0.37, 0.68):                       # three flat cards
        d.rectangle([x0 * W, 0.24 * H, (x0 + 0.26) * W, 0.6 * H], fill=(255, 255, 255), outline=(215, 220, 228))
    if kind == "glyph":                                  # a big dark glyph left behind under the title and card one
        d.rectangle([0.04 * W, 0.04 * H, 0.2 * W, 0.5 * H], fill=(40, 52, 80))
        d.rectangle([0.09 * W, 0.04 * H, 0.15 * W, 0.5 * H], fill=(190, 60, 60))
        d.ellipse([0.02 * W, 0.24 * H, 0.3 * W, 0.6 * H], outline=(30, 30, 30), width=18)
    return im


def slot(i, role, box, chars=8, size_pt=16):
    return {"id": f"s{i}", "role": role, "box": box, "chars": chars, "size_pt": size_pt, "color": "#222222", "lines": 1}


def slots_clean():
    out = [slot(0, "title", [0.06, 0.06, 0.94, 0.2], 24, 28)]
    for k, x0 in enumerate((0.06, 0.37, 0.68)):
        out += [slot(1 + k * 3, "header", [x0 + 0.02, 0.26, x0 + 0.24, 0.33], 8, 20),
                slot(2 + k * 3, "kpi", [x0 + 0.02, 0.35, x0 + 0.24, 0.46], 6, 32),
                slot(3 + k * 3, "body", [x0 + 0.02, 0.47, x0 + 0.24, 0.59], 24, 14)]
    out.append({"id": "t1", "role": "table", "box": [0.06, 0.64, 0.94, 0.92], "chars": 0, "size_pt": 14, "color": "#222222"})
    return out


def slots_overlap():
    """Six callouts stacked on each other: three pairs sit on the same place."""
    out = [slot(0, "title", [0.06, 0.06, 0.94, 0.2], 24, 28)]
    for k, x0 in enumerate((0.06, 0.37, 0.68)):
        out += [slot(1 + k * 2, "kpi", [x0 + 0.02, 0.4, x0 + 0.24, 0.6], 6, 28),
                slot(2 + k * 2, "header", [x0 + 0.03, 0.42, x0 + 0.25, 0.62], 12, 18)]
    out.append({"id": "t1", "role": "table", "box": [0.06, 0.64, 0.94, 0.92], "chars": 0, "size_pt": 14, "color": "#222222"})
    return out


def counts(slots):
    c = {}
    for s in slots:
        c[s["role"]] = c.get(s["role"], 0) + 1
    return c


def write(root: Path, item: str, kind: str, residue=0.03, n=1, collection="all", quality=80) -> str:
    d = root / collection / item
    d.mkdir(parents=True, exist_ok=True)
    slots = slots_overlap() if kind == "overlap" else slots_clean()
    spec = {"id": f"{item}-p{n:03d}", "version": 1, "size": [W, H], "style": "dense", "tone": "fictional",
            "counts": counts(slots), "residue": residue, "art": [], "free": [], "removed_brand": [], "slots": slots,
            "fill_rules": [], "labels": {}, "score": {"total": quality}, "origin": {"owner": "fictional"}}
    (d / f"p{n:03d}.json").write_text(json.dumps(spec), "utf-8")
    blank("glyph" if kind == "glyph" else "clean").save(d / f"p{n:03d}.blank.jpg", quality=92)
    return f"local/{collection}/{item}/p{n:03d}"


CONTENT = {"layout": "auto", "title": "Fictional depots shipped 12% more parcels in Q3",
           "blocks": [{"type": "table", "columns": [{"key": "name", "label": "Depot"}, {"key": "a", "label": "Parcels"}, {"key": "b", "label": "On time"}],
                       "rows": [{"name": "North", "a": 120, "b": 91}, {"name": "South", "a": 98, "b": 88}, {"name": "East", "a": 143, "b": 94}]}]}
