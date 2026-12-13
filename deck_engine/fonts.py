"""Vendored OFL woff2 faces for pitch-light (and any pack that names them).

Chrome matches families exactly; a stack of 'Noto Serif SC, Source Serif 4, Liberation Serif'
falls through to Times when none of the first two are loaded. We ship Inter, Noto Sans SC,
Noto Serif SC, Barlow and Barlow Condensed as woff2, declare them with @font-face, wait
for document.fonts.ready, and fail the render if a requested family is not loaded.
"""
from __future__ import annotations

import base64
from pathlib import Path

FONT_DIR = Path(__file__).parent / "assets" / "fonts"

# CSS family, file, font-weight descriptor, check probe (size + weight)
FACES: list[tuple[str, str, str, str]] = [
    ("DE Sans CJK", "NotoSansSC-gb2312.woff2", "100 900", "900 56px"),
    ("DE Serif CJK", "NotoSerifSC-gb2312.woff2", "200 900", "800 72px"),
    ("DE Sans", "Inter-var.woff2", "100 900", "800 56px"),
    ("DE Num", "Barlow-700.woff2", "700", "700 32px"),
    ("DE Num", "Barlow-800.woff2", "800", "800 64px"),
    ("DE Num Cond", "BarlowCondensed-600.woff2", "600", "600 96px"),
    ("Inter", "Inter-var.woff2", "100 900", "800 56px"),
    ("Noto Sans SC", "NotoSansSC-gb2312.woff2", "100 900", "700 32px"),
    ("Noto Serif SC", "NotoSerifSC-gb2312.woff2", "200 900", "800 72px"),
    ("Barlow", "Barlow-700.woff2", "700", "700 32px"),
    ("Barlow", "Barlow-800.woff2", "800", "800 64px"),
    ("Barlow Condensed", "BarlowCondensed-600.woff2", "600", "600 96px"),
]

CHECK_PROBES = {
    "DE Sans CJK": "900 56px",
    "DE Serif CJK": "800 72px",
    "DE Sans": "800 56px",
    "DE Num": "700 32px",
    "DE Num Cond": "600 96px",
    "Inter": "800 56px",
    "Noto Sans SC": "700 32px",
    "Noto Serif SC": "800 72px",
    "Barlow": "700 32px",
    "Barlow Condensed": "600 96px",
}

PITCH_FACES = (
    "DE Sans", "DE Sans CJK", "DE Serif CJK", "DE Num", "DE Num Cond",
    "Inter", "Noto Sans SC", "Noto Serif SC", "Barlow", "Barlow Condensed",
)


def css_faces(wanted: list[str] | tuple[str, ...] | None = None) -> str:
    """@font-face rules as data: URIs so the HTML stays self-contained."""
    want = set(wanted) if wanted else None
    rules: list[str] = []
    seen: set[tuple[str, str]] = set()
    for family, fname, weight, _probe in FACES:
        if want is not None and family not in want:
            continue
        key = (family, fname)
        if key in seen:
            continue
        seen.add(key)
        path = FONT_DIR / fname
        if not path.is_file():
            continue
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f'@font-face{{font-family:"{family}";src:url(data:font/woff2;base64,{b64}) '
            f'format("woff2");font-weight:{weight};font-style:normal;font-display:block}}'
        )
    return "".join(rules)


def missing_on_page(page, faces: list[str] | tuple[str, ...]) -> list[str]:
    """Force-load declared faces, then return any family document.fonts.check still rejects."""
    if not faces:
        return []
    probes = {f: CHECK_PROBES.get(f, "700 32px") for f in faces}
    return page.evaluate(
        """async (probes) => {
          const loads = [];
          for (const [fam, probe] of Object.entries(probes)) {
            const spec = probe + ' "' + fam + '"';
            if (document.fonts && document.fonts.load) loads.push(document.fonts.load(spec));
          }
          try { await Promise.all(loads); } catch (e) {}
          if (document.fonts && document.fonts.ready) await document.fonts.ready;
          const miss = [];
          for (const [fam, probe] of Object.entries(probes)) {
            const spec = probe + ' "' + fam + '"';
            if (!(document.fonts && document.fonts.check(spec))) miss.push(fam);
          }
          return miss;
        }""",
        probes,
    )
