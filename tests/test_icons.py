"""The line-icon set (deck_engine/icons.py): every icon is valid, stroke-only SVG inside its 24x24 box."""
import math
import re
import xml.etree.ElementTree as ET

import pytest

from deck_engine import icons

NS = "{http://www.w3.org/2000/svg}"
SHAPES = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}

# the names the engine promised before the set was drawn; they must all stay drawn
PROMISED = [
    "target", "chart-bar", "chart-line", "chart-pie", "trend-up", "trend-down", "users", "user", "handshake",
    "building", "factory", "warehouse", "truck", "ship", "plane", "globe", "map-pin", "cloud", "server",
    "database", "chip", "network", "wifi", "shield", "lock", "key", "gear", "wrench", "lightbulb", "rocket",
    "flag", "trophy", "star", "check-circle", "alert", "clock", "calendar", "money", "coin", "wallet", "cart",
    "document", "clipboard", "book", "graduation", "search", "link", "layers", "puzzle", "leaf", "bolt",
    "phone", "mail", "chat", "eye", "heart", "home", "route", "cycle", "funnel",
]

_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _arc_points(x1, y1, rx, ry, phi, fa, fs, x2, y2, n=32):
    """Points along an SVG elliptical arc (endpoint to centre parameterisation, SVG 1.1 F.6.5)."""
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    k = math.sqrt(max(0.0, num / den)) * (-1 if fa == fs else 1)
    cxp, cyp = k * rx * y1p / ry, -k * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    out = []
    for i in range(1, n + 1):
        t = t1 + dt * i / n
        out.append((cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp))
    return out


def path_points(d):
    """Every end point and control point of a path, with arcs sampled (curves stay inside their control hull)."""
    toks = _TOK.findall(d)
    pts, i, cmd = [], 0, None
    x = y = sx = sy = 0.0
    last_ctrl = None
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                x, y = sx, sy
                pts.append((x, y))
                last_ctrl = None
                continue
        assert cmd, f"path starts without a command: {d}"
        n = _ARGS[cmd.upper()]
        a = [float(v) for v in toks[i:i + n]]
        assert len(a) == n, f"short argument list for {cmd} in {d}"
        i += n
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "M":
            x, y = ox + a[0], oy + a[1]
            sx, sy = x, y
            pts.append((x, y))
            cmd = "l" if rel else "L"
            last_ctrl = None
        elif c == "L" or c == "T":
            nx, ny = ox + a[0], oy + a[1]
            if c == "T":
                cx_, cy_ = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl else (x, y)
                pts.append((cx_, cy_))
                last_ctrl = (cx_, cy_)
            else:
                last_ctrl = None
            x, y = nx, ny
            pts.append((x, y))
        elif c == "H":
            x = (x if rel else 0.0) + a[0]
            pts.append((x, y))
            last_ctrl = None
        elif c == "V":
            y = (y if rel else 0.0) + a[0]
            pts.append((x, y))
            last_ctrl = None
        elif c == "C":
            p1, p2 = (ox + a[0], oy + a[1]), (ox + a[2], oy + a[3])
            x, y = ox + a[4], oy + a[5]
            pts += [p1, p2, (x, y)]
            last_ctrl = p2
        elif c == "S":
            p1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_ctrl else (x, y)
            p2 = (ox + a[0], oy + a[1])
            x, y = ox + a[2], oy + a[3]
            pts += [p1, p2, (x, y)]
            last_ctrl = p2
        elif c == "Q":
            p1 = (ox + a[0], oy + a[1])
            x, y = ox + a[2], oy + a[3]
            pts += [p1, (x, y)]
            last_ctrl = p1
        elif c == "A":
            nx, ny = ox + a[5], oy + a[6]
            pts += _arc_points(x, y, a[0], a[1], a[2], int(a[3]), int(a[4]), nx, ny)
            x, y = nx, ny
            last_ctrl = None
    return pts


def element_points(el):
    tag = el.tag.replace(NS, "")
    g = lambda k: float(el.get(k, 0))  # noqa: E731
    if tag == "path":
        return path_points(el.get("d", ""))
    if tag == "circle":
        return [(g("cx") - g("r"), g("cy") - g("r")), (g("cx") + g("r"), g("cy") + g("r"))]
    if tag == "ellipse":
        return [(g("cx") - g("rx"), g("cy") - g("ry")), (g("cx") + g("rx"), g("cy") + g("ry"))]
    if tag == "rect":
        return [(g("x"), g("y")), (g("x") + g("width"), g("y") + g("height"))]
    if tag == "line":
        return [(g("x1"), g("y1")), (g("x2"), g("y2"))]
    nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
    return list(zip(nums[::2], nums[1::2]))


def parse(name):
    return ET.fromstring(icons.svg(name))


# ---------------------------------------------------------------- catalog

def test_catalog_size_and_no_duplicates():
    assert len(icons.NAMES) >= 90
    assert len(set(icons.NAMES)) == len(icons.NAMES)
    assert icons.NAMES == list(icons.PATHS)


def test_promised_names_are_drawn():
    missing = [n for n in PROMISED if n not in icons.PATHS]
    assert not missing, missing


# ---------------------------------------------------------------- every icon

@pytest.mark.parametrize("name", icons.NAMES)
def test_icon_is_valid_stroke_only_svg_in_the_box(name):
    root = parse(name)
    assert root.tag == NS + "svg"
    assert root.get("data-x") == "pic" and root.get("class") == "ico"
    assert root.get("viewBox") == "0 0 24 24" and root.get("fill") == "none"
    kids = list(root.iter())[1:]
    assert kids, f"{name} draws nothing"
    for el in kids:
        tag = el.tag.replace(NS, "")
        assert tag in SHAPES, f"{name}: unexpected <{tag}>"
        assert el.get("transform") is None, f"{name}: transforms are not allowed"
        fill = el.get("fill")
        assert fill in (None, "none", "currentColor"), f"{name}: fill={fill}"
        if fill == "currentColor":   # only small dots may be filled
            assert tag == "circle" and float(el.get("r")) <= 1.0, f"{name}: filled {tag} is not a small dot"
        for px, py in element_points(el):
            assert -1e-6 <= px <= 24 + 1e-6 and -1e-6 <= py <= 24 + 1e-6, f"{name}: point ({px:.2f},{py:.2f}) off the grid"


def test_path_parser_reads_relative_arcs_and_curves():
    # a unit check on the helper the box test relies on
    pts = path_points("M4 12a8 8 0 0 1 16 0")
    assert min(p[1] for p in pts) == pytest.approx(4, abs=0.05)
    pts = path_points("M2 2c1 0 2 1 2 2s1 2 2 2")
    assert pts[-1] == (6.0, 6.0) and (5.0, 4.0) not in pts and (4.0, 5.0) in pts


# ---------------------------------------------------------------- aliases, categories, fallback

def test_aliases_resolve_to_drawn_icons():
    for alias, target in icons.ALIASES.items():
        assert target in icons.PATHS, f"{alias} -> {target} is not drawn"
        assert alias not in icons.PATHS, f"alias {alias} shadows a drawn icon"
        assert icons.has(alias)
        assert icons.svg(alias) == icons.svg(target)
    assert icons.ALIASES["growth"] == "trend-up" and icons.ALIASES["ai"] == "brain"
    assert icons.ALIASES["people"] == "users" and icons.resolve("cash") == "money"


def test_categories_cover_every_icon():
    seen = set()
    for cat, names in icons.CATEGORIES.items():
        assert names and len(set(names)) == len(names), cat
        for n in names:
            assert n in icons.PATHS, f"{cat}: {n} is not drawn"
        seen.update(names)
    assert set(icons.NAMES) <= seen, sorted(set(icons.NAMES) - seen)


@pytest.mark.parametrize("name", ["no-such-icon", "", "  ", None])
def test_unknown_name_draws_the_ring(name):
    out = icons.svg(name)
    assert icons.RING in out
    assert not icons.has(name)
    ET.fromstring(out)


def test_names_are_case_and_space_tolerant():
    assert icons.has(" Gear ") and icons.svg("GEAR") == icons.svg("gear")


# ---------------------------------------------------------------- svg() arguments

@pytest.mark.parametrize("color,expect", [
    ("#B5333B", "#B5333B"), ("#1a1a1c", "#1a1a1c"), ("currentColor", "currentColor"),
    ("var(--accent)", "var(--accent)"), ("var(--ink, #1A1A1C)", "var(--ink, #1A1A1C)"),
    ("red", "currentColor"), ("#12345", "currentColor"), ("var(--x, #1234)", "currentColor"),
    ('"/><script>alert(1)</script>', "currentColor"),
    ("url(http://x)", "currentColor"), (None, "currentColor"),
])
def test_color_is_checked(color, expect):
    out = icons.svg("star", 32, color)
    assert ET.fromstring(out).get("stroke") == expect


def test_size_and_stroke():
    root = ET.fromstring(icons.svg("gear", 17.92, "#000000", 2))
    assert root.get("width") == "18" and root.get("height") == "18" and root.get("stroke-width") == "2"
    root = ET.fromstring(icons.svg("gear", "big", "#000000", "thick"))
    assert root.get("width") == "32" and root.get("stroke-width") == "1.75"
