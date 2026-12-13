"""Vendored OFL faces for pitch-light (docs/DESIGN-CRAFT.md section 3).

The headless browser blocks file: and http:, so faces are embedded as data URIs.
Licence texts sit next to the files in assets/fonts/OFL-*.txt.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

FONT_DIR = Path(__file__).parent / "assets" / "fonts"

# CSS family, file, weight, unicode-range (empty = whole file)
_FACES = (
    ("Inter", "InterVariable.woff2", "100 900", ""),
    ("Noto Serif SC", "NotoSerifSC-latin.woff2", "200 900",
     "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"),
    ("Noto Serif SC", "NotoSerifSC-latin-ext.woff2", "200 900",
     "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,U+2113,U+2C60-2C7F,U+A720-A7FF"),
    ("Barlow", "Barlow-700.woff2", "700", ""),
    ("Barlow", "Barlow-800.woff2", "800", ""),
    ("Barlow Condensed", "BarlowCondensed-600.woff2", "600", ""),
)

# What a pitch-light render must have loaded. Check strings match shipped weights.
DECLARED = (
    ("Inter", '800 56px "Inter"'),
    ("Noto Serif SC", '800 72px "Noto Serif SC"'),
    ("Barlow", '800 48px "Barlow"'),
    ("Barlow Condensed", '600 48px "Barlow Condensed"'),
)


@lru_cache(maxsize=1)
def face_css() -> str:
    parts = []
    for fam, fn, weight, urange in _FACES:
        b64 = base64.b64encode((FONT_DIR / fn).read_bytes()).decode("ascii")
        extra = f"unicode-range:{urange};" if urange else ""
        parts.append(
            f'@font-face{{font-family:"{fam}";src:url(data:font/woff2;base64,{b64}) format("woff2");'
            f"font-weight:{weight};font-style:normal;font-display:block;{extra}}}"
        )
    return "".join(parts)


def missing_faces_js() -> str:
    """Page function: load each shipped face, then return specs that still fail check()."""
    checks = [spec for _, spec in DECLARED]
    return (
        "async () => { const specs = " + __import__("json").dumps(checks) + ";"
        "await Promise.all(specs.map(s => document.fonts.load(s).catch(() => [])));"
        "await document.fonts.ready;"
        "return specs.filter(s => !document.fonts.check(s)); }"
    )
