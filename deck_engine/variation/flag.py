"""Default-off gate for the variation engine. Unset, 0, and false keep every route inert."""
from __future__ import annotations

import os

FLAG = "DECK_VARIATION_ENGINE"
_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"", "0", "false", "no", "off"})


def raw() -> str:
    return (os.environ.get(FLAG) or "").strip()


def enabled() -> bool:
    v = raw().lower()
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    return False


def disabled_payload() -> dict:
    return {"error": "disabled", "flag": FLAG, "enabled": False}
