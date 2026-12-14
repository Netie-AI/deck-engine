"""Line icons drawn for the engine (our own geometry, no third-party set): 24x24 viewBox, stroked.

`svg(name, size, color)` returns an inline <svg> marked data-x="pic", so PPTX places it as a picture
and lists it in pptx_fallbacks (law 4). `NAMES` is the catalog the skill pack publishes; an unknown
name draws a plain ring, never an error.

Drawing rules: a 24x24 grid, about 2 units of padding, stroke only (round caps and joins come from the
<svg> element), no fills except small dots (fill="currentColor" on that one element). Every shape here
was drawn for this file from circles, lines, arcs and curves; none is traced from another icon set.
"""
from __future__ import annotations

import re
from pathlib import Path

ICON_SETS = ("house", "lucide")
LUCIDE_VERSION = "0.460.0"
LUCIDE_DIR = Path(__file__).parent / "assets_icons" / "lucide"


def _dot(x: float, y: float, r: float = .5) -> str:
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="currentColor"/>'


# name -> SVG child elements in a 24x24 box, stroke only (fill="none" unless an element says otherwise)
PATHS: dict[str, str] = {
    # ---------------------------------------------------------------- data
    "chart-bar": '<path d="M3 20.5h18"/><path d="M5 20.5v-7h3.5v7M10.25 20.5V9h3.5v11.5M15.5 20.5v-16H19v16"/>',
    "chart-line": '<path d="M3.5 3.5v17h17"/><path d="M7 15.5l3.5-4.5 3.5 3 5.5-7"/>',
    "chart-area": '<path d="M3.5 3.5v17h17"/><path d="M7 17v-4.5l3.5-3.5 3.5 2.5L18 6.5V17z"/>',
    "chart-pie": '<path d="M10.75 5.25a8 8 0 1 0 8 8h-8z"/><path d="M13.25 2.75a8 8 0 0 1 8 8h-8z"/>',
    "trend-up": '<path d="M3.5 19.5h17"/><path d="M3.5 14 9 8.5l4 4 7.5-7.5"/><path d="M15 5h5.5v5.5"/>',
    "trend-down": '<path d="M3.5 19.5h17"/><path d="M3.5 4.5 9 10l4-4 7.5 7.5"/><path d="M15 13.5h5.5V8"/>',
    "gauge": '<path d="M4.55 18.3A8.6 8.6 0 1 1 19.45 18.3"/><circle cx="12" cy="14" r="1.8"/><path d="M13.16 12.62l2.83-3.37"/>',
    "dashboard": ('<rect x="2.5" y="3.5" width="19" height="14" rx="2"/><path d="M8.5 21h7M12 17.5V21"/>'
                  '<path d="M6.5 14v-2.5M9.5 14V8M12.5 14v-4"/><circle cx="17" cy="10.5" r="2.5"/>'),
    "database": ('<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12a8 3 0 0 0 16 0V6"/>'
                 '<path d="M4 12a8 3 0 0 0 16 0"/>'),
    "database-search": ('<ellipse cx="10.5" cy="5.5" rx="6.5" ry="2.5"/><path d="M4 5.5v11a6.5 2.5 0 0 0 8.5 2.38"/>'
                        '<path d="M4 11a6.5 2.5 0 0 0 7.5 2.47"/><path d="M17 5.5v4.5"/>'
                        '<circle cx="16.5" cy="16.5" r="3"/><path d="M18.7 18.7 21 21"/>'),
    "funnel": '<path d="M3 3.5h18l-6.5 8V19l-5 2v-9.5z"/><path d="M5.44 6.5h13.12"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3 20.5 20.5"/>',
    "target": ('<circle cx="11" cy="13" r="8"/><circle cx="11" cy="13" r="4.5"/>' + _dot(11, 13, 1)
               + '<path d="M11 13 20 4"/><path d="M17 4v3h3"/>'),
    # ---------------------------------------------------------------- people
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5v-.5a5.5 5.5 0 0 1 5.5-5.5h4a5.5 5.5 0 0 1 5.5 5.5v.5"/>',
    "users": ('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-.5a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v.5"/>'
              '<path d="M14.3 4.71a3.5 3.5 0 1 1 0 6.58"/><path d="M17.5 14.6a5 5 0 0 1 4 4.9v.5"/>'),
    "team": ('<circle cx="12" cy="7" r="2.8"/><path d="M7 20.5v-1a4.5 4.5 0 0 1 4.5-4.5h1a4.5 4.5 0 0 1 4.5 4.5v1"/>'
             '<circle cx="4.8" cy="10.5" r="2"/><path d="M2.5 19.5v-.5a3 3 0 0 1 3-3h.5"/>'
             '<circle cx="19.2" cy="10.5" r="2"/><path d="M21.5 19.5v-.5a3 3 0 0 0-3-3H18"/>'),
    "user-check": ('<circle cx="9.5" cy="8" r="3.8"/><path d="M3 20.5V20a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v.5"/>'
                   '<path d="M16 9.5l2 2 3.5-3.5"/>'),
    "org": ('<rect x="9" y="3.5" width="6" height="4.5" rx="1"/><rect x="2.5" y="16" width="5" height="4.5" rx="1"/>'
            '<rect x="9.5" y="16" width="5" height="4.5" rx="1"/><rect x="16.5" y="16" width="5" height="4.5" rx="1"/>'
            '<path d="M12 8v8M5 16v-4h14v4"/>'),
    "headset": ('<path d="M4.5 11.5a7.5 7.5 0 0 1 15 0"/><rect x="3" y="11.5" width="4" height="6.5" rx="1.5"/>'
                '<rect x="17" y="11.5" width="4" height="6.5" rx="1.5"/><path d="M19 18v.5a2 2 0 0 1-2 2h-3"/>'),
    "handshake": ('<path d="M2.5 7v8.5M21.5 7v8.5"/><path d="M2.5 8.5H6L10.5 6h3l1.5 1"/>'
                  '<path d="M21.5 8.5h-3L15 7l-3.5 2.5-2 2a1.3 1.3 0 0 0 1.9 1.9l2.6-2"/>'
                  '<path d="M21.5 14.5h-3l-5 3.5a1.3 1.3 0 0 1-1.9-1.9"/><path d="M11.6 16.1l-1 .7a1.3 1.3 0 0 1-1.9-1.9l1-.8"/>'
                  '<path d="M2.5 14.5H5l3 2.5"/>'),
    "graduation": ('<path d="M12 5 21.5 9.5 12 14 2.5 9.5z"/><path d="M6.5 11.5V16c0 1.5 2.5 3 5.5 3s5.5-1.5 5.5-3v-4.5"/>'
                   '<path d="M21.5 9.5V15"/>'),
    # ---------------------------------------------------------------- business
    "briefcase": ('<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7"/>'
                  '<path d="M3 12.5h7.5M13.5 12.5H21"/><rect x="10.5" y="11" width="3" height="3" rx=".5"/>'),
    "presentation": ('<path d="M2.5 4h19"/><path d="M4 4v10.5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V4"/>'
                     '<path d="M12 15.5V18M8.5 21l3.5-3 3.5 3"/><path d="M7.5 11.5l3-3 2 2 3.5-3.5"/>'),
    "contract": ('<path d="M14.5 3h-8A1.5 1.5 0 0 0 5 4.5v15A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-12z"/>'
                 '<path d="M14.5 3v4.5H19"/><path d="M8 9.5h4M8 13h8M8 18.5h8"/>'
                 '<path d="M8.5 16.5c1-2 2-2 2.5-.5s1.5 1.5 2.5 0"/>'),
    "scale": ('<circle cx="12" cy="4.5" r="1.5"/><path d="M12 6v14.5M8 20.5h8M4.5 7.5h15"/>'
              '<path d="M4.5 7.5l-2 6M4.5 7.5l2 6M2.5 13.5a2 2 0 0 0 4 0z"/>'
              '<path d="M19.5 7.5l-2 6M19.5 7.5l2 6M17.5 13.5a2 2 0 0 0 4 0z"/>'),
    "building": ('<path d="M4 21V4.5A1.5 1.5 0 0 1 5.5 3h7A1.5 1.5 0 0 1 14 4.5V21"/><path d="M14 9h4.5A1.5 1.5 0 0 1 20 10.5V21"/>'
                 '<path d="M2.5 21h19"/><path d="M7.5 7h3M7.5 10.5h3M7.5 14h3M16.5 13h1M16.5 16.5h1"/><path d="M8 21v-3h2v3"/>'),
    "trophy": ('<path d="M7.5 3.5h9V9a4.5 4.5 0 0 1-9 0z"/>'
               '<path d="M7.5 5.5H6.25a2.25 2.25 0 0 0 0 4.5h1.35M16.5 5.5h1.25a2.25 2.25 0 0 1 0 4.5h-1.35"/>'
               '<path d="M12 13.5V17M8.5 20.5h7"/><path d="M9.5 20.5c0-2 1-3.5 2.5-3.5s2.5 1.5 2.5 3.5"/>'),
    "medal": ('<circle cx="12" cy="15" r="5.5"/><circle cx="12" cy="15" r="2.2"/>'
              '<path d="M8.6 10.7 5.5 3.5h4l2.5 5.5M15.4 10.7l3.1-7.2h-4l-1.6 3.5"/>'),
    "flag": '<path d="M5 21.5V3"/><path d="M5 4h13l-3 4.5 3 4.5H5"/>',
    "milestone": '<path d="M2.5 10.5v3M21.5 10.5v3M2.5 12H7M17 12h4.5"/><path d="M12 7l5 5-5 5-5-5z"/>',
    "rocket": ('<path d="M12 3.25c2.9 2.3 4 5.6 4 9v5.5H8v-5.5c0-3.4 1.1-6.7 4-9z"/><circle cx="12" cy="10.25" r="1.75"/>'
               '<path d="M8 13.25l-3 3v3.5l3-2M16 13.25l3 3v3.5l-3-2"/><path d="M10.5 17.75v1.5a1.5 1.5 0 0 0 3 0v-1.5"/>'),
    "lightbulb": ('<path d="M9.5 17.5v-2L7.76 13.24A6 6 0 1 1 16.24 13.24L14.5 15.5v2z"/><path d="M10 20.5h4"/>'
                  '<path d="M12 6a3 3 0 0 0-3 3"/>'),
    "puzzle": '<path d="M3.5 6.5h5a2.2 2.2 0 1 1 4 0h5v5a2.2 2.2 0 1 1 0 4v5h-14v-5a2.2 2.2 0 1 0 0-4z"/>',
    "compass": ('<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5 13 13l-4.5 2.5L11 11z"/>'
                '<path d="M12 3v2M12 19v2M3 12h2M19 12h2"/>'),
    "megaphone": ('<path d="M3.5 9.5h4l8.5-5v15l-8.5-5h-4z"/><path d="M7.5 9.5v5"/><path d="M6 14.5l1.3 6h2.4l-1-6"/>'
                  '<path d="M19.5 9a4 4 0 0 1 0 6"/>'),
    "star": '<path d="M12 3.68 14.41 9.56 20.75 10.04 15.9 14.15 17.41 20.32 12 16.98 6.59 20.32 8.1 14.15 3.25 10.04 9.59 9.56z"/>',
    "layers": '<path d="M12 3l9 4.5-9 4.5-9-4.5z"/><path d="M3 12l9 4.5 9-4.5M3 16.5 12 21l9-4.5"/>',
    # ---------------------------------------------------------------- finance
    "money": ('<rect x="2.5" y="8" width="16" height="11" rx="1.5"/><circle cx="10.5" cy="13.5" r="2.5"/>'
              '<path d="M5.5 5H20a1.5 1.5 0 0 1 1.5 1.5V15"/><path d="M5.5 13.5h.01M15.5 13.5h.01"/>'),
    "coin": ('<path d="M15 9a6 6 0 1 0-6 6"/><path d="M9.24 11.79A2.8 2.8 0 1 1 11.79 9.24"/>'
             '<circle cx="15" cy="15" r="6"/><circle cx="15" cy="15" r="2.8"/>'),
    "wallet": ('<rect x="3" y="6" width="17.5" height="14" rx="2.5"/><path d="M20.5 10.5h-4a2.5 2.5 0 0 0 0 5h4"/>'
               '<path d="M6.5 6V4.5a1 1 0 0 1 1-1H17a1 1 0 0 1 1 1V6"/>' + _dot(16.5, 13)),
    "bank": ('<path d="M3 9.5 12 4l9 5.5z"/><path d="M5.5 12v5.5M10 12v5.5M14 12v5.5M18.5 12v5.5"/>'
             '<path d="M3.5 20.5h17M4.5 17.5h15"/>'),
    "receipt": ('<path d="M5.5 3h13v18l-2.17-1.5-2.16 1.5-2.17-1.5-2.17 1.5-2.16-1.5-2.17 1.5z"/>'
                '<path d="M8.5 7.5h7M8.5 11h7M8.5 14.5h4"/>'),
    "percent": ('<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-7 7"/>'
                '<circle cx="9" cy="9" r="1.4"/><circle cx="15" cy="15" r="1.4"/>'),
    "cart": ('<path d="M2.5 3.5h2.2l2.6 12h11.2l2-8.5H5.46"/><path d="M6.4 11.25h13.1"/>'
             '<circle cx="9" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>'),
    # ---------------------------------------------------------------- tech
    "cloud": '<path d="M6.75 19a4 4 0 0 1-.47-7.97 5 5 0 0 1 9.95-.99 4.5 4.5 0 0 1 .52 8.96z"/>',
    "server": ('<rect x="3" y="3.5" width="18" height="7" rx="2"/><rect x="3" y="13.5" width="18" height="7" rx="2"/>'
               '<path d="M11 7h6.5M11 17h6.5"/>' + _dot(7, 7) + _dot(7, 17)),
    "chip": ('<rect x="5.5" y="5.5" width="13" height="13" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/>'
             '<path d="M10 2.5v3M14 2.5v3M10 18.5v3M14 18.5v3M2.5 10h3M2.5 14h3M18.5 10h3M18.5 14h3"/>'),
    "network": ('<circle cx="12" cy="12" r="2.5"/><circle cx="4.5" cy="6" r="1.75"/><circle cx="19.5" cy="6" r="1.75"/>'
                '<circle cx="4.5" cy="18" r="1.75"/><circle cx="19.5" cy="18" r="1.75"/>'
                '<path d="M10.05 10.44 5.87 7.09M13.95 10.44l4.18-3.35M10.05 13.56l-4.18 3.35M13.95 13.56l4.18 3.35"/>'),
    "wifi": ('<path d="M9.17 15.67a4 4 0 0 1 5.66 0"/><path d="M5.99 12.49a8.5 8.5 0 0 1 12.02 0"/>'
             '<path d="M2.81 9.31a13 13 0 0 1 18.38 0"/>' + _dot(12, 18.5, .8)),
    "code": '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 5l-3 14"/>',
    "api": ('<path d="M8 4H7L5.5 5.5V10l-2 2 2 2v4.5L7 20h1M16 4h1l1.5 1.5V10l2 2-2 2v4.5L17 20h-1"/>'
            + _dot(8.75, 12, .4) + _dot(12, 12, .4) + _dot(15.25, 12, .4)),
    "brain": ('<path d="M11.5 5.2A3 3 0 0 0 6.2 5.8 3 3 0 0 0 3.8 10.5 3 3 0 0 0 4.5 15.6 3 3 0 0 0 8 19.2 3 3 0 0 0 11.5 19.5z"/>'
              '<path d="M12.5 5.2A3 3 0 0 1 17.8 5.8 3 3 0 0 1 20.2 10.5 3 3 0 0 1 19.5 15.6 3 3 0 0 1 16 19.2 3 3 0 0 1 12.5 19.5z"/>'
              '<path d="M8.5 9.5c1 .2 2 1 2 2.3M6.5 13.5c1.2-.3 2.4.2 3 1.2M15.5 9.5c-1 .2-2 1-2 2.3M17.5 13.5c-1.2-.3-2.4.2-3 1.2"/>'),
    "robot": ('<rect x="4.5" y="9" width="15" height="11" rx="2.5"/><path d="M12 9V6.5"/><circle cx="12" cy="5" r="1.5"/>'
              '<circle cx="9" cy="13.5" r="1.25"/><circle cx="15" cy="13.5" r="1.25"/><path d="M10 16.75h4"/>'
              '<path d="M4.5 12.5H3v4h1.5M19.5 12.5H21v4h-1.5"/>'),
    "agent": ('<circle cx="12" cy="12" r="4"/><circle cx="12" cy="4" r="1.5"/><circle cx="19.5" cy="16.5" r="1.5"/>'
              '<circle cx="4.5" cy="16.5" r="1.5"/><path d="M12 5.5V8M18.2 15.7 15.5 14M5.8 15.7 8.5 14"/>'
              + _dot(12, 12, .7)),
    "video": ('<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10l5-3v10l-5-3z"/>'),
    "sparkle": '<path d="M11 5.5Q11.8 12.2 18.5 13 11.8 13.8 11 20.5 10.2 13.8 3.5 13 10.2 12.2 11 5.5z"/><path d="M18 3v5M15.5 5.5h5"/>',
    "cube": '<rect x="3.5" y="8.5" width="12" height="12" rx=".5"/><path d="M3.5 8.5 8 4h12v12l-4.5 4.5M15.5 8.5 20 4"/>',
    "plug": '<path d="M7 8.5h10v4a5 5 0 0 1-10 0z"/><path d="M9.5 8.5v-5M14.5 8.5v-5M12 17.5v4"/>',
    "antenna": ('<circle cx="12" cy="7" r="1.5"/><path d="M12 8.5 8 21M12 8.5l4 12.5M9.6 16h4.8"/>'
                '<path d="M9.53 9.47a3.5 3.5 0 0 1 0-4.94M14.47 4.53a3.5 3.5 0 0 1 0 4.94"/>'
                '<path d="M7.02 11.18a6.5 6.5 0 0 1 0-8.36M16.98 2.82a6.5 6.5 0 0 1 0 8.36"/>'),
    "signal": '<path d="M4.5 20v-3M9.5 20v-7M14.5 20V9M19.5 20V4.5"/>',
    "laptop": '<rect x="4.5" y="4.5" width="15" height="11" rx="1.5"/><path d="M4.5 15.5l-2 3.5h19l-2-3.5"/>',
    "link": ('<path d="M4.5 14.98 8.18 11.3A3.2 3.2 0 0 1 8.88 10.77M11.86 10.7A3.2 3.2 0 0 1 12.7 15.82L9.02 19.5A3.2 3.2 0 0 1 '
             '4.5 14.98"/><path d="M11.3 8.18 14.98 4.5A3.2 3.2 0 0 1 19.5 9.02L15.82 12.7A3.2 3.2 0 0 1 15.12 13.23M12.14 13.3'
             'A3.2 3.2 0 0 1 11.3 8.18"/>'),
    # ---------------------------------------------------------------- security
    "shield": '<path d="M12 2.5l7.5 3V11c0 4.9-3.1 8.5-7.5 10.5C7.6 19.5 4.5 15.9 4.5 11V5.5z"/>',
    "shield-check": ('<path d="M12 2.5l7.5 3V11c0 4.9-3.1 8.5-7.5 10.5C7.6 19.5 4.5 15.9 4.5 11V5.5z"/>'
                     '<path d="M8.75 12l2.25 2.25 4.25-4.5"/>'),
    "lock": ('<rect x="4.5" y="10.5" width="15" height="10.5" rx="2"/><path d="M8 10.5v-3a4 4 0 0 1 8 0v3"/>'
             '<circle cx="12" cy="15" r="1.3"/><path d="M12 16.3V18"/>'),
    "key": '<circle cx="8" cy="16" r="4.5"/><path d="M11.2 12.8 20.5 3.5"/><path d="M17.5 6.5 20 9M15 9l1.8 1.8"/>' + _dot(7, 17),
    "eye": ('<path d="M2.5 12c2.2-4.3 5.6-6.5 9.5-6.5s7.3 2.2 9.5 6.5c-2.2 4.3-5.6 6.5-9.5 6.5S4.7 16.3 2.5 12z"/>'
            '<circle cx="12" cy="12" r="3"/>'),
    # ---------------------------------------------------------------- operations
    "gear": ('<path d="M10 5.19 10.55 2.71A9.4 9.4 0 0 1 13.45 2.71L14 5.19A7.1 7.1 0 0 1 15.4 5.77L17.54 4.41A9.4 9.4 0 0 1 '
             '19.59 6.46L18.23 8.6A7.1 7.1 0 0 1 18.81 10L21.29 10.55A9.4 9.4 0 0 1 21.29 13.45L18.81 14A7.1 7.1 0 0 1 '
             '18.23 15.4L19.59 17.54A9.4 9.4 0 0 1 17.54 19.59L15.4 18.23A7.1 7.1 0 0 1 14 18.81L13.45 21.29A9.4 9.4 0 0 1 '
             '10.55 21.29L10 18.81A7.1 7.1 0 0 1 8.6 18.23L6.46 19.59A9.4 9.4 0 0 1 4.41 17.54L5.77 15.4A7.1 7.1 0 0 1 '
             '5.19 14L2.71 13.45A9.4 9.4 0 0 1 2.71 10.55L5.19 10A7.1 7.1 0 0 1 5.77 8.6L4.41 6.46A9.4 9.4 0 0 1 6.46 '
             '4.41L8.6 5.77A7.1 7.1 0 0 1 10 5.19z"/><circle cx="12" cy="12" r="3"/>'),
    "wrench": ('<path d="M5.35 16.24 11.32 10.28A4.5 4.5 0 0 1 17.36 4.45L14.23 7.58 16.42 9.77 19.55 6.64A4.5 4.5 0 0 1 '
               '13.72 12.68L7.76 18.65A1.7 1.7 0 0 1 5.35 16.24z"/>'),
    "process": '<path d="M2.5 7h15l4 5-4 5h-15l4-5z"/><path d="M7.5 7l4 5-4 5M12.5 7l4 5-4 5"/>',
    "flow": ('<path d="M12 2.5l4 4-4 4-4-4z"/><path d="M8 6.5H5.5v9M16 6.5h2.5v9"/>'
             '<rect x="2.5" y="15.5" width="6" height="5" rx="1"/><rect x="15.5" y="15.5" width="6" height="5" rx="1"/>'),
    "branch": ('<circle cx="6.5" cy="5" r="2"/><circle cx="6.5" cy="19" r="2"/><circle cx="17.5" cy="7.5" r="2"/>'
               '<path d="M6.5 7v10"/><path d="M17.5 9.5c0 4.5-4 5.5-11 6.5"/>'),
    "sync": ('<path d="M4.27 9.93A8 8 0 0 1 19.25 8.62M20.07 6.36 19.25 8.62 17 7.8"/>'
             '<path d="M19.73 14.07A8 8 0 0 1 4.75 15.38M3.93 17.64 4.75 15.38 7 16.2"/>'),
    "cycle": ('<path d="M3.32 12.82A8 8 0 0 1 11.04 4.82M9.29 3.19 11.04 4.82 9.4 6.58"/>'
              '<path d="M15.32 5.89A8 8 0 0 1 18.38 16.58M20.68 15.87 18.38 16.58 17.68 14.28"/>'
              '<path d="M15.32 19.75A8 8 0 0 1 4.54 17.06M4 19.4 4.54 17.06 6.87 17.6"/>'),
    "upload": ('<path d="M3.5 14v4.5A1.5 1.5 0 0 0 5 20h14a1.5 1.5 0 0 0 1.5-1.5V14"/>'
               '<path d="M12 15.5V4M7.5 8.5 12 4l4.5 4.5"/>'),
    "download": ('<path d="M3.5 14v4.5A1.5 1.5 0 0 0 5 20h14a1.5 1.5 0 0 0 1.5-1.5V14"/>'
                 '<path d="M12 4v11.5M7.5 11l4.5 4.5 4.5-4.5"/>'),
    "sliders": ('<path d="M3.5 6h9.25M17.25 6h3.25M3.5 12h2.75M10.75 12h9.75M3.5 18h8.25M16.25 18h4.25"/>'
                '<circle cx="15" cy="6" r="2.25"/><circle cx="8.5" cy="12" r="2.25"/><circle cx="14" cy="18" r="2.25"/>'),
    "checklist": ('<path d="M3.5 6 5 7.5 8 4.5M3.5 12 5 13.5l3-3"/><rect x="3.5" y="16" width="4.5" height="4.5" rx="1"/>'
                  '<path d="M11 6h9.5M11 12h9.5M11 18.25h9.5"/>'),
    "kanban": ('<rect x="3.5" y="3.5" width="4.5" height="14" rx="1.2"/><rect x="9.75" y="3.5" width="4.5" height="9" rx="1.2"/>'
               '<rect x="16" y="3.5" width="4.5" height="17" rx="1.2"/>'),
    "clipboard": ('<path d="M8.5 4.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-13a2 2 0 0 0-2-2h-1.5"/>'
                  '<rect x="8.5" y="2.5" width="7" height="4" rx="1"/><path d="M8.5 11h7M8.5 14.5h7M8.5 18h4"/>'),
    "document": ('<path d="M14 3H6.5A1.5 1.5 0 0 0 5 4.5v15A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5V8z"/>'
                 '<path d="M14 3v5h5"/><path d="M8.5 9h3M8.5 12.5h7M8.5 16h7"/>'),
    "book": ('<path d="M12 6.5C10.5 5 8 4.5 3.5 4.5v14c4.5 0 7 .5 8.5 2 1.5-1.5 4-2 8.5-2v-14c-4.5 0-7 .5-8.5 2z"/>'
             '<path d="M12 6.5v14"/>'),
    "hourglass": ('<path d="M6.5 3.5h11M6.5 20.5h11"/>'
                  '<path d="M8 3.5V6c0 2.5 4 4 4 6s-4 3.5-4 6v2.5M16 3.5V6c0 2.5-4 4-4 6s4 3.5 4 6v2.5"/>'),
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 6.5V12l3.5 2.5"/>',
    "calendar": ('<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 9.5h18M8 3v4M16 3v4"/>'
                 + _dot(7.5, 13.5, .45) + _dot(12, 13.5, .45) + _dot(16.5, 13.5, .45) + _dot(7.5, 17, .45) + _dot(12, 17, .45)),
    "factory": '<path d="M2.5 21V9.5l5 3.5V9.5l5 3.5V9.5l5 3.5V3.5H21V21z"/><path d="M6 17h2.5M11.5 17H14"/>',
    # ---------------------------------------------------------------- logistics
    "truck": ('<path d="M4.5 17.5h-1a1 1 0 0 1-1-1v-10a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v11"/>'
              '<path d="M8.5 17.5H15M13.5 9h4l3.5 4.5v4h-2"/><circle cx="6.5" cy="17.5" r="2"/><circle cx="17" cy="17.5" r="2"/>'),
    "ship": ('<path d="M2.5 11.5h19l-3 5h-13z"/><rect x="6" y="7.5" width="4" height="4"/><rect x="10" y="7.5" width="4" height="4"/>'
             '<path d="M15.5 11.5v-7h3v7"/><path d="M3 19.5q1.5-1.2 3 0t3 0 3 0 3 0 3 0 3 0"/>'),
    "plane": ('<path d="M12 2.5c.9 0 1.5 1 1.5 2.3V9.5l7.5 4.5v1.8l-7.5-2.3v4.2l2.5 2v1.5l-4-1.2-4 1.2v-1.5l2.5-2v-4.2L3 15.8V14l7.5-4.5'
              'V4.8c0-1.3.6-2.3 1.5-2.3z"/>'),
    "warehouse": '<path d="M2.5 21V9L12 3.5 21.5 9v12M2.5 21h19"/><path d="M7 21v-8h10v8M7 16h10M7 18.5h10"/>',
    "box": ('<path d="M12 2.5l8.5 4.5v10L12 21.5 3.5 17V7z"/><path d="M3.5 7 12 11.5 20.5 7M12 11.5v10"/>'
            '<path d="M7.75 4.75l8.5 4.5"/>'),
    "route": ('<circle cx="5" cy="18.5" r="2"/><path d="M17.5 13.5l-2.98-3.33A4 4 0 1 1 20.48 10.17z"/>'
              '<circle cx="17.5" cy="7.5" r="1.2"/><path stroke-dasharray=".01 3" d="M8.5 18.5H15a2.5 2.5 0 0 0 2.5-2.5"/>'),
    "map-pin": '<path d="M12 21 6.64 13.17A6.5 6.5 0 1 1 17.36 13.17z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "map": '<path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20z"/><path d="M9 4v13.5M15 6.5V20"/>',
    "globe": ('<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/>'
              '<path d="M3 12h18M4.2 7.5h15.6M4.2 16.5h15.6"/>'),
    # ---------------------------------------------------------------- comms
    "phone": ('<path d="M4.5 3.5h3.2l1.6 4.3-2.2 1.6a11 11 0 0 0 7.5 7.5l1.6-2.2 4.3 1.6v3.2a2 2 0 0 1-2 2A16.5 16.5 0 0 1 '
              '2.5 5.5a2 2 0 0 1 2-2z"/>'),
    "mail": '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/>',
    "chat": ('<path d="M5 4.5h14A1.5 1.5 0 0 1 20.5 6v9a1.5 1.5 0 0 1-1.5 1.5h-8L6.5 20v-3.5H5A1.5 1.5 0 0 1 3.5 15V6A1.5 1.5 0 0 1 5 4.5z"/>'
             + _dot(8, 10.5) + _dot(12, 10.5) + _dot(16, 10.5)),
    "bell": ('<path d="M6 15.5V10a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/><path d="M12 2.5V4"/>'),
    # ---------------------------------------------------------------- nature and energy
    "leaf": '<path d="M5.5 18.5C5.5 10.5 11 4 20 4c0 9-6.5 14.5-14.5 14.5z"/><path d="M4 20 14.5 9.5"/>',
    "bolt": '<path d="M13.75 2.5 5.25 13.5h6l-1 8 8.5-11h-6z"/>',
    "solar": ('<path d="M5 4.5h14l2.5 9h-19z"/><path d="M3.75 9h16.5M9.67 4.5l-.84 9M14.33 4.5l.84 9"/>'
              '<path d="M12 13.5v6M8.5 19.5h7"/>'),
    "battery": ('<rect x="7" y="4.5" width="10" height="17" rx="2"/><path d="M10 4.5V3h4v1.5"/>'
                '<path d="M10 17.5h4M10 14h4M10 10.5h4"/>'),
    "drop": '<path d="M12 3 17.36 10.83A6.5 6.5 0 1 1 6.64 10.83z"/><path d="M9 15a3 3 0 0 0 3 3"/>',
    "recycle": ('<path d="M8.33 9.05 10.66 5.02A1.7 1.7 0 0 1 13.6 5.02L15.53 8.36M13.12 7.71 15.53 8.36 16.18 5.94"/>'
                '<path d="M17.34 11.49 19.66 15.52A1.7 1.7 0 0 1 18.19 18.07H14.34M16.1 16.3 14.34 18.07 16.1 19.84"/>'
                '<path d="M10.72 18.07H6.07A1.7 1.7 0 0 1 4.6 15.52L6.52 12.18M7.17 14.6 6.52 12.18 4.11 12.83"/>'),
    "home": '<path d="M3 11.5 12 3.5l9 8"/><path d="M5.5 9.3v11.2h13V9.3"/><path d="M10 20.5V15h4v5.5"/>',
    "heart": '<path d="M12 20C7.5 17 3.5 13 3.5 8.5a4.5 4.5 0 0 1 8.5-2.06A4.5 4.5 0 0 1 20.5 8.5c0 4.5-4 8.5-8.5 11.5z"/>',
    # ---------------------------------------------------------------- status
    "check": '<path d="M4.5 12.5l5 5L19.5 7"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.75 2.75L16 10"/>',
    "x-circle": '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "alert": '<path d="M12 3.5 21.5 20h-19z"/><path d="M12 9v4.5"/>' + _dot(12, 16.6),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/>' + _dot(12, 7.8),
    "question": ('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.7"/>'
                 + _dot(12, 17)),
    "plus": '<path d="M12 4.5v15M4.5 12h15"/>',
    "arrow-right": '<path d="M4 12h16M14 6l6 6-6 6"/>',
}

# every drawn icon, in catalog order (computed, so it never drifts from PATHS)
NAMES: list[str] = list(PATHS)

# synonyms a model or a spec may use; each points at a drawn name
ALIASES: dict[str, str] = {
    # data
    "bar-chart": "chart-bar", "chart": "chart-bar", "stats": "chart-bar", "statistics": "chart-bar",
    "line-chart": "chart-line", "area-chart": "chart-area", "pie": "chart-pie", "pie-chart": "chart-pie",
    "pie-slice": "chart-pie", "share-of": "chart-pie",
    "growth": "trend-up", "trending": "trend-up", "trend": "trend-up", "increase": "trend-up", "up": "trend-up",
    "decline": "trend-down", "decrease": "trend-down", "down": "trend-down", "drop-off": "trend-down",
    "kpi": "gauge", "speedometer": "gauge", "performance": "gauge", "meter": "gauge",
    "analytics": "dashboard", "monitor": "dashboard", "overview": "dashboard",
    "data": "database", "storage": "database", "db": "database",
    "filter": "funnel", "conversion": "funnel", "pipeline": "funnel",
    "find": "search", "research": "search", "discover": "search", "magnifier": "search",
    "goal": "target", "objective": "target", "aim": "target", "focus": "target",
    # people
    "person": "user", "customer": "user", "employee": "user", "profile": "user", "client": "user",
    "people": "users", "staff": "users", "employees": "users", "customers": "users", "users-round": "users",
    "roles": "users",
    "group": "team", "crew": "team", "community": "team",
    "person-check": "user-check", "verified-user": "user-check", "approved": "user-check",
    "fde": "user-check", "engineer": "user-check", "engineers": "user-check", "founder": "user-check",
    "org-chart": "org", "hierarchy": "org", "structure": "org", "sitemap": "org", "organisation": "org",
    "organization": "org",
    "support": "headset", "customer-service": "headset", "helpdesk": "headset", "call-center": "headset",
    "service-desk": "headset",
    "partnership": "handshake", "partner": "handshake", "deal": "handshake", "cooperation": "handshake",
    "agreement": "handshake",
    "education": "graduation", "training": "graduation", "school": "graduation", "learning": "graduation",
    "graduate": "graduation",
    # business
    "business": "briefcase", "work": "briefcase", "job": "briefcase", "portfolio": "briefcase",
    "meeting": "presentation", "pitch": "presentation", "slides": "presentation", "board": "presentation",
    "sign": "contract", "signature": "contract", "legal-document": "contract",
    "legal": "scale", "compliance": "scale", "balance": "scale", "justice": "scale", "gavel": "scale",
    "fairness": "scale",
    "office": "building", "company": "building", "hq": "building", "building-2": "building",
    "corporate": "building",
    "award": "trophy", "win": "trophy", "winner": "trophy", "champion": "trophy", "cup": "trophy",
    "ribbon": "medal", "badge": "medal", "prize": "medal",
    "finish": "flag", "goal-flag": "flag", "country": "flag",
    "timeline": "milestone", "phase": "milestone", "stage": "milestone",
    "launch": "rocket", "startup": "rocket", "go-live": "rocket", "boost": "rocket", "pilot": "rocket",
    "idea": "lightbulb", "insight": "lightbulb", "innovation": "lightbulb", "bulb": "lightbulb",
    "solution": "puzzle", "fit": "puzzle", "piece": "puzzle",
    "direction": "compass", "strategy": "compass", "navigation": "compass", "north-star": "compass",
    "announcement": "megaphone", "marketing": "megaphone", "campaign": "megaphone", "promotion": "megaphone",
    "broadcast": "megaphone",
    "favorite": "star", "favourite": "star", "rating": "star", "quality": "star",
    "stack": "layers", "platform": "layers", "tiers": "layers",
    # finance
    "cash": "money", "banknote": "money", "finance": "money", "revenue": "money", "salary": "money",
    "dollar": "money", "ringgit": "money", "rmb": "money", "yuan": "money", "budget": "money",
    "coins": "coin", "token": "coin", "savings": "coin", "cost": "coin",
    "payment": "wallet", "purse": "wallet", "spend": "wallet", "funding": "wallet", "investment": "wallet",
    "institution": "bank", "treasury": "bank",
    "invoice": "receipt", "bill": "receipt", "billing": "receipt", "expense": "receipt",
    "discount": "percent", "rate": "percent", "ratio": "percent", "margin": "percent",
    "shopping": "cart", "purchase": "cart", "order": "cart", "ecommerce": "cart", "retail": "cart",
    "shop": "cart", "store": "cart", "procurement": "cart",
    # tech
    "saas": "cloud", "hosting": "server", "infrastructure": "server", "infra": "server",
    "datacenter": "server", "data-center": "server",
    "cpu": "chip", "processor": "chip", "semiconductor": "chip", "hardware": "chip",
    "nodes": "network", "topology": "network", "mesh": "network", "connectivity": "network",
    "wireless": "wifi", "internet": "wifi",
    "developer": "code", "software": "code", "terminal": "code", "programming": "code", "dev": "code",
    "interface": "api", "endpoint": "api", "json": "api",
    "ai": "brain", "intelligence": "brain", "ml": "brain", "machine-learning": "brain", "mind": "brain",
    "thinking": "brain",
    "automation": "robot", "bot": "robot", "rpa": "robot", "agents": "agent",
    "film": "video", "demo": "video", "movie": "video", "reel": "video", "recording": "video",
    "ontology": "network", "query": "database-search", "sql": "database-search",
    "new": "sparkle", "magic": "sparkle", "genai": "sparkle", "highlight": "sparkle", "sparkles": "sparkle",
    "3d": "cube", "module": "cube", "product": "cube", "model": "cube",
    "integration": "plug", "connector": "plug", "plugin": "plug", "power-plug": "plug",
    "tower": "antenna", "telecom": "antenna", "radio": "antenna", "satellite": "antenna", "5g-tower": "antenna",
    "base-station": "antenna",
    "5g": "signal", "5g-signal": "signal", "coverage": "signal", "cellular": "signal", "reception": "signal",
    "computer": "laptop", "pc": "laptop", "device": "laptop", "notebook": "laptop", "desktop": "laptop",
    "chain": "link", "url": "link", "connect": "link", "hyperlink": "link",
    # security
    "security": "shield", "protect": "shield", "protection": "shield", "defence": "shield", "defense": "shield",
    "verified": "shield-check", "secure": "shield-check", "compliant": "shield-check", "safe": "shield-check",
    "safety": "shield-check",
    "locked": "lock", "privacy": "lock", "private": "lock",
    "access": "key", "credential": "key", "password": "key",
    "view": "eye", "visibility": "eye", "watch": "eye", "observe": "eye",
    # operations
    "settings": "gear", "config": "gear", "cog": "gear", "configure": "gear", "engine": "gear",
    "tools": "wrench", "maintenance": "wrench", "repair": "wrench", "fix": "wrench", "service": "wrench",
    "steps": "process", "workflow": "process", "next": "process",
    "flowchart": "flow", "decision": "flow",
    "git": "branch", "fork": "branch", "split": "branch",
    "refresh": "sync", "update": "sync", "reload": "sync", "synchronise": "sync", "synchronize": "sync",
    "loop": "cycle", "lifecycle": "cycle", "circular": "cycle", "iteration": "cycle", "repeat": "cycle",
    "pdca": "cycle",
    "export": "upload", "cloud-upload": "upload", "send-file": "upload",
    "import": "download", "save": "download",
    "controls": "sliders", "tuning": "sliders", "adjust": "sliders", "preferences": "sliders",
    "todo": "checklist", "tasks": "checklist", "list": "checklist", "list-check": "checklist",
    "board-tasks": "kanban", "agile": "kanban", "sprint": "kanban", "backlog": "kanban",
    "task": "clipboard", "audit": "clipboard", "inspection": "clipboard",
    "file": "document", "report": "document", "doc": "document", "page": "document", "policy": "document",
    "manual": "book", "guide": "book", "knowledge": "book", "playbook": "book",
    "wait": "hourglass", "pending": "hourglass", "waiting": "hourglass", "duration": "hourglass",
    "time": "clock", "hours": "clock", "stopwatch": "clock", "schedule-time": "clock", "deadline": "clock",
    "schedule": "calendar", "date": "calendar", "calendar-check": "calendar", "event": "calendar",
    "plan": "calendar",
    "manufacturing": "factory", "plant": "factory", "production": "factory", "industry": "factory",
    # logistics
    "delivery": "truck", "shipping": "truck", "logistics": "truck", "transport": "truck",
    "supply-chain": "truck", "freight": "truck",
    "port": "ship", "maritime": "ship", "sea-freight": "ship", "vessel": "ship", "container": "ship",
    "flight": "plane", "air": "plane", "travel": "plane", "airport": "plane", "air-freight": "plane",
    "depot": "warehouse", "distribution": "warehouse", "stock": "warehouse",
    "package": "box", "parcel": "box", "inventory": "box", "shipment": "box",
    "journey": "route", "roadmap": "route", "path": "route", "itinerary": "route",
    "location": "map-pin", "pin": "map-pin", "place": "map-pin", "site": "map-pin",
    "region": "map", "malaysia": "map", "territory": "map",
    "world": "globe", "earth": "globe", "global": "globe", "globe-grid": "globe", "international": "globe",
    "asean": "globe",
    # comms
    "call": "phone", "telephone": "phone", "hotline": "phone",
    "email": "mail", "envelope": "mail", "inbox": "mail", "letter": "mail",
    "message": "chat", "comment": "chat", "discussion": "chat", "conversation": "chat", "feedback": "chat",
    "notification": "bell", "alarm": "bell", "reminder": "bell", "alert-bell": "bell",
    # nature and energy
    "eco": "leaf", "green": "leaf", "esg": "leaf", "sustainability": "leaf", "sprout": "leaf",
    "energy": "bolt", "power": "bolt", "electricity": "bolt", "fast": "bolt", "lightning": "bolt",
    "solar-panel": "solar", "renewable": "solar", "pv": "solar",
    "capacity": "battery", "charge": "battery", "energy-storage": "battery",
    "water": "drop", "water-drop": "drop", "liquid": "drop", "droplet": "drop", "oil": "drop",
    "recycling": "recycle", "reuse": "recycle", "circular-economy": "recycle",
    "house": "home", "residential": "home",
    "health": "heart", "care": "heart", "like": "heart", "love": "heart", "wellbeing": "heart",
    "hospital": "heart",
    # status
    "tick": "check", "yes": "check", "ok": "check",
    "done": "check-circle", "success": "check-circle", "complete": "check-circle", "completed": "check-circle",
    "pass": "check-circle",
    "fail": "x-circle", "error": "x-circle", "reject": "x-circle", "cancel": "x-circle", "no": "x-circle",
    "blocked": "x-circle",
    "warning": "alert", "risk": "alert", "alert-triangle": "alert", "danger": "alert", "issue": "alert",
    "caution": "alert",
    "about": "info", "note": "info", "information": "info",
    "help": "question", "faq": "question", "unknown": "question", "ask": "question",
    "add": "plus", "more": "plus",
    "forward": "arrow-right", "go": "arrow-right", "arrow": "arrow-right",
}

# icon families, so a model can pick by topic (a name may sit in more than one)
CATEGORIES: dict[str, list[str]] = {
    "data": ["chart-bar", "chart-line", "chart-area", "chart-pie", "trend-up", "trend-down", "gauge", "dashboard",
             "database", "database-search", "funnel", "search", "target"],
    "business": ["briefcase", "presentation", "handshake", "contract", "scale", "building", "trophy", "medal", "flag",
                 "milestone", "rocket", "lightbulb", "puzzle", "compass", "megaphone", "star", "target", "layers"],
    "people": ["user", "users", "team", "user-check", "org", "headset", "handshake", "graduation", "heart", "chat"],
    "finance": ["money", "coin", "wallet", "bank", "receipt", "percent", "cart", "chart-pie", "trend-up"],
    "tech": ["cloud", "server", "database", "database-search", "chip", "network", "wifi", "code", "api", "brain",
             "robot", "agent", "video", "sparkle", "cube", "plug", "antenna", "signal", "laptop", "link", "layers"],
    "security": ["shield", "shield-check", "lock", "key", "eye"],
    "operations": ["gear", "wrench", "process", "flow", "branch", "sync", "cycle", "upload", "download", "sliders",
                   "checklist", "kanban", "clipboard", "document", "book", "hourglass", "clock", "calendar", "factory"],
    "logistics": ["truck", "ship", "plane", "warehouse", "box", "route", "map-pin", "map", "globe", "cart", "compass"],
    "comms": ["phone", "mail", "chat", "bell", "megaphone", "wifi", "signal", "antenna", "video"],
    "nature": ["leaf", "bolt", "solar", "battery", "drop", "recycle", "globe", "heart"],
    "places": ["home", "building", "factory", "warehouse", "bank", "map"],
    "status": ["check", "check-circle", "x-circle", "alert", "info", "question", "plus", "arrow-right", "flag", "star"],
}

# Every house icon mapped to a vendored Lucide 0.460.0 SVG name so specs stay 100% portable across icon_set.
HOUSE_TO_LUCIDE: dict[str, str] = {
    "chart-bar": "chart-column", "chart-line": "chart-line", "chart-area": "chart-area", "chart-pie": "chart-pie",
    "trend-up": "trending-up", "trend-down": "trending-down", "gauge": "gauge", "dashboard": "layout-dashboard",
    "database": "database", "database-search": "database-zap", "funnel": "filter", "search": "search",
    "target": "target", "user": "user", "users": "users", "team": "users-round", "user-check": "user-check",
    "org": "network", "headset": "headset", "handshake": "handshake", "graduation": "graduation-cap",
    "briefcase": "briefcase", "presentation": "presentation", "contract": "file-pen-line", "scale": "scale",
    "building": "building-2", "trophy": "trophy", "medal": "medal", "flag": "flag", "milestone": "milestone",
    "rocket": "rocket", "lightbulb": "lightbulb", "puzzle": "puzzle", "compass": "compass", "megaphone": "megaphone",
    "star": "star", "layers": "layers", "money": "banknote", "coin": "coins", "wallet": "wallet", "bank": "landmark",
    "receipt": "receipt", "percent": "percent", "cart": "shopping-cart", "cloud": "cloud", "server": "server",
    "chip": "cpu", "network": "share-2", "wifi": "wifi", "code": "code", "api": "braces", "brain": "brain",
    "robot": "bot", "agent": "bot-message-square", "sparkle": "sparkles", "cube": "box", "plug": "plug",
    "antenna": "radio-tower", "signal": "signal", "laptop": "laptop", "link": "link", "video": "clapperboard",
    "shield": "shield", "shield-check": "shield-check", "lock": "lock", "key": "key-round", "eye": "eye",
    "gear": "settings", "wrench": "wrench", "process": "workflow", "flow": "git-fork", "branch": "git-branch",
    "sync": "refresh-cw", "cycle": "repeat", "upload": "upload", "download": "download",
    "sliders": "sliders-horizontal", "checklist": "list-checks", "kanban": "square-kanban",
    "clipboard": "clipboard-list", "document": "file-text", "book": "book-open", "hourglass": "hourglass",
    "clock": "clock", "calendar": "calendar", "factory": "factory", "truck": "truck", "ship": "ship",
    "plane": "plane", "warehouse": "warehouse", "box": "package", "route": "route", "map-pin": "map-pin",
    "map": "map", "globe": "globe", "phone": "phone", "mail": "mail", "chat": "message-square", "bell": "bell",
    "leaf": "leaf", "bolt": "zap", "solar": "sun", "battery": "battery-charging", "drop": "droplet",
    "recycle": "recycle", "home": "house", "heart": "heart", "check": "check", "check-circle": "circle-check",
    "x-circle": "circle-x", "alert": "triangle-alert", "info": "info", "question": "circle-help", "plus": "plus",
    "arrow-right": "arrow-right",
}

RING = '<circle cx="12" cy="12" r="8"/>'

# #RRGGBB (or #RGB), currentColor, or a CSS variable with an optional hex fallback; anything else is dropped
_COLOR = re.compile(r"#(?:[0-9A-Fa-f]{3}){1,2}|currentColor|var\(--[A-Za-z0-9_-]+(?:\s*,\s*#(?:[0-9A-Fa-f]{3}){1,2})?\)")
_LUCIDE_BODIES: dict[str, str] | None = None
_SVG_INNER = re.compile(r"<svg\b[^>]*>(.*)</svg>", re.S)


def _lucide_bodies() -> dict[str, str]:
    global _LUCIDE_BODIES
    if _LUCIDE_BODIES is None:
        out: dict[str, str] = {}
        if LUCIDE_DIR.is_dir():
            for p in sorted(LUCIDE_DIR.glob("*.svg")):
                m = _SVG_INNER.search(p.read_text(encoding="utf-8"))
                if m:
                    out[p.stem] = re.sub(r"\s+", " ", m.group(1)).strip()
        _LUCIDE_BODIES = out
    return _LUCIDE_BODIES


def lucide_names() -> list[str]:
    return list(_lucide_bodies())


def resolve(name: str, icon_set: str = "house") -> str | None:
    """The drawn name for `name` in `icon_set` (itself or through an alias), or None."""
    key = str(name or "").strip().lower()
    if not key:
        return None
    if icon_set == "lucide":
        bodies = _lucide_bodies()
        if key in bodies:
            return key
        h = ALIASES.get(key, key)
        luc = HOUSE_TO_LUCIDE.get(h, h)
        return luc if luc in bodies else None
    key = ALIASES.get(key, key)
    return key if key in PATHS else None


def has(name: str, icon_set: str = "house") -> bool:
    return resolve(name, icon_set=icon_set) is not None


def _num(v, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if x == x and 0 < x < 10000 else default


def svg(name: str, size: float = 32, color: str = "currentColor", stroke: float = 1.75, icon_set: str = "house") -> str:
    iset = "lucide" if icon_set == "lucide" else "house"
    key = resolve(name, icon_set=iset)
    if iset == "lucide":
        body = _lucide_bodies()[key] if key else RING
    else:
        body = PATHS[key] if key else RING
    color = color if isinstance(color, str) and _COLOR.fullmatch(color.strip()) else "currentColor"
    size, stroke = _num(size, 32), _num(stroke, 1.75)
    return (f'<svg data-x="pic" class="ico" width="{size:.0f}" height="{size:.0f}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color.strip()}" stroke-width="{stroke:g}" stroke-linecap="round" stroke-linejoin="round" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')
