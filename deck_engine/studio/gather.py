"""Resources the studio gathers before a flash model writes. No model call.

Icons are the drawn set in icons.py. The match is a word list, so a short
instruction such as four selling points still gets icon names. Photo search
stays a tool (Wikimedia CC0 or Pexels). This module does not download.
"""
from __future__ import annotations

from ..icons import NAMES

# One drawn icon from each row whose words appear in the request, then fill.
CUES: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("全球", "亚太", "海外", "globe", "world", "交付"), ("globe", "ship", "plane")),
    (("ai", "人工智能", "工具", "e2e", "端到端"), ("chip", "robot", "sparkle", "api")),
    (("专家", "团队", "分包", "本地"), ("users", "team", "handshake")),
    (("供应", "物流", "仓储", "运输"), ("truck", "warehouse", "box", "route")),
    (("工勘", "勘测", "授权", "现场"), ("map-pin", "search", "shield-check", "building")),
    (("项目", "经验", "案例"), ("flag", "medal", "check-circle")),
]


def icon_names(text: str, n: int = 8) -> list[str]:
    """Drawn icon names that match `text`, one from each cue first, then extras. At most `n`."""
    low = (text or "").lower()
    if not low.strip():
        return []
    first: list[str] = []
    rest: list[str] = []
    known = set(NAMES)
    for keys, icons in CUES:
        if not any(k.lower() in low for k in keys):
            continue
        got = False
        for name in icons:
            if name not in known:
                continue
            if not got and name not in first:
                first.append(name)
                got = True
            elif name not in rest:
                rest.append(name)
    for name in NAMES:
        if name in low and name not in first and name not in rest:
            rest.append(name)
    out: list[str] = []
    for name in first + rest:
        if name not in out:
            out.append(name)
        if len(out) >= n:
            break
    return out


def note(text: str) -> str:
    """Prompt block. Empty when there is nothing to match."""
    names = icon_names(text)
    if not (text or "").strip():
        return ""
    lines = ["## Harness resources (on this PC; do not browse or invent a URL)"]
    if names:
        lines.append("Icons that match this request: " + ", ".join(names) + ". Use these names on cards, kpis or bullets.")
    else:
        lines.append("Icons: call list_icons with the subject words. Only those drawn names exist.")
    lines.append("A row of selling points is one cards block: each item has icon, title, and 2 short points. Do not invent a figure.")
    lines.append("Charts are a native chart block bound to a dataset, never a picture of a chart.")
    lines.append("A cover photo, only when the request asks for a picture: call search_photos with a short English query. "
                 "Do not put an image URL in the spec. The studio places the file.")
    lines.append("Change only the pages the request names. Keep the pack and the other slides.")
    return "\n".join(lines)
