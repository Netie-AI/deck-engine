"""Nothing that looks like a key, a password or an ID number is kept."""
from __future__ import annotations

import re

SECRET = re.compile(
    r"(?:api[ _-]?key|token|password|passwd|密码|口令|密钥|secret)\s*(?:是|为|is|[:：=])?\s*\S{4,}"
    r"|\bsk-[A-Za-z0-9_-]{8,}"
    r"|\b[A-Za-z0-9+/_-]{32,}\b"
    r"|(?<!\d)\d{17}[\dXx](?!\d)"
    r"|(?<!\d)(?:\d[ -]?){15,18}\d(?!\d)"
    r"|\b[STFGM]\d{7}[A-Z]\b",
    re.I,
)


def blocked(text: str) -> bool:
    return bool(SECRET.search(str(text or "")))
