"""Deterministic checks for dense grids: padding, alignment, overlap, minimum text size.

Wraps studio.dense for overlap and alignment. Chip/matrix/flow pages need even gaps and no
colliding boxes. Failures are reported; they never invent a layout.
"""
from __future__ import annotations

from .. import dense as D

MIN_PAD = 8          # px between neighbouring chips on a 1920x1080 slide
MIN_FONT = 14        # px, same floor as critic / dense
ALIGN = 6            # px, same as dense._lines_up


def _gap(a: list, b: list) -> float:
    """Clearance between two boxes [x,y,w,h]. 0 if they touch or overlap, else the min axis gap."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    dx = max(0.0, max(ax, bx) - min(ax + aw, bx + bw))
    dy = max(0.0, max(ay, by) - min(ay + ah, by + bh))
    if D._overlap(a, b) > 0:
        return 0.0
    if dx == 0 and dy == 0:
        return 0.0
    if dx == 0:
        return dy
    if dy == 0:
        return dx
    return min(dx, dy) if (dx < aw + bw and dy < ah + bh) else max(dx, dy)


def chip_grid(n: int, area: tuple[float, float, float, float], *, cols: int | None = None,
              pad: float = MIN_PAD) -> list[list[float]]:
    """Even grid of n chips in area (x,y,w,h). Gaps are exactly `pad`."""
    if n <= 0:
        return []
    x, y, w, h = area
    cols = cols or max(1, min(n, round(n ** 0.5) if n > 4 else n))
    rows = max(1, -(-n // cols))
    cw = (w - pad * (cols + 1)) / cols
    ch = (h - pad * (rows + 1)) / rows
    if cw < 1 or ch < 1:
        raise ValueError("area too small for this many chips at this padding")
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        out.append([x + pad + c * (cw + pad), y + pad + r * (ch + pad), cw, ch])
    return out


def check(boxes: list, fonts: list | None = None, *, min_pad: float = MIN_PAD,
          min_font: float = MIN_FONT) -> list[dict]:
    """boxes: [x,y,w,h] in px. Returns failed checks {rule, a, b, msg}."""
    fails = []
    boxes = [list(map(float, b[:4])) for b in boxes if b and len(b) >= 4]
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[i + 1 :], i + 1):
            if D._overlap(a, b) > 0.02:
                fails.append({"rule": "overlap", "a": i, "b": j,
                              "msg": f"boxes {i} and {j} overlap"})
                continue
            g = _gap(a, b)
            near = (abs((a[0] + a[2]) - b[0]) < a[2] + b[2] and abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) < (a[3] + b[3]) / 2 + min_pad) \
                or (abs((a[1] + a[3]) - b[1]) < a[3] + b[3] and abs((a[0] + a[2] / 2) - (b[0] + b[2] / 2)) < (a[2] + b[2]) / 2 + min_pad)
            if near and 0 < g < min_pad:
                fails.append({"rule": "padding", "a": i, "b": j,
                              "msg": f"boxes {i} and {j} gap {g:.1f}px < {min_pad}px"})
    if not D._aligned(boxes):
        fails.append({"rule": "alignment", "a": None, "b": None,
                      "msg": "block edges are off the shared grid"})
    for i, px in enumerate(fonts or []):
        try:
            v = float(px)
        except (TypeError, ValueError):
            continue
        if 0 < v < min_font:
            fails.append({"rule": "min_font", "a": i, "b": None,
                          "msg": f"text {i} at {v}px under {min_font}px"})
    return fails


def correct(spec: dict) -> dict:
    """Set cols/gap/pad on card chips and flow nodes so html lays them on an even grid."""
    for sl in spec.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        for b in sl.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            items = b.get("items") if isinstance(b.get("items"), list) else None
            kind = str(b.get("type") or "")
            flow = kind in ("flow", "process") or (kind == "cards" and b.get("connect"))
            chips = kind == "cards" and items and len(items) >= 4
            if not (flow or chips):
                continue
            if chips and not b.get("cols"):
                n = len(items)
                b["cols"] = 6 if n >= 12 else (4 if n >= 8 else min(n, 4))
            b.setdefault("gap", 16)
            for it in items or []:
                if isinstance(it, dict):
                    it.setdefault("pad", MIN_PAD)
    return spec


def apply(spec: dict, report: dict) -> dict:
    """Correct chip/flow spacing, then add learnkit.fit from planned boxes when present."""
    correct(spec)
    boxes_by = report.get("boxes") or {}
    slides = spec.get("slides") or []
    rows = []
    nfail = 0
    for i, sl in enumerate(slides):
        raw = boxes_by.get(i) or boxes_by.get(str(i)) or []
        boxes = []
        if isinstance(raw, dict):
            boxes = [raw[k] for k in sorted(raw) if isinstance(raw[k], (list, tuple)) and len(raw[k]) >= 4]
        elif isinstance(raw, list):
            for b in raw:
                if isinstance(b, dict) and b.get("box"):
                    boxes.append(b["box"])
                elif isinstance(b, (list, tuple)) and len(b) >= 4:
                    boxes.append(b)
        fonts = []
        for b in sl.get("blocks") or []:
            if b.get("size"):
                fonts.append(b["size"])
        found = check(boxes, fonts) if boxes else []
        pad = [f for f in found if f["rule"] == "padding"]
        nfail += len(pad)
        rows.append({"i": i, "failed": [f["rule"] for f in found], "n": len(found)})
        if pad:
            slide = next((s for s in (report.get("slides") or []) if s.get("i") == i), None)
            if slide is not None:
                slide.setdefault("issues", [])
                for f in pad:
                    slide["issues"].append({"rule": "fit_padding", "severity": "fail", "msg": f["msg"]})
    report.setdefault("learnkit", {})
    report["learnkit"]["fit"] = {"slides": rows, "fails": nfail}
    if nfail:
        report["fails"] = int(report.get("fails") or 0) + nfail
        report["ok"] = False
    return report
