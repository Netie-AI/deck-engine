"""May company content go to the model right now? Only when a model is set up AND its provider is on
the intranet list. The Ascend Model Plaza (provider `ascend`) is the colleague default and the only
provider for company content (CLAUDE.md law 3, docs/LANES.md security line). INTAKE_PROVIDERS (a comma
list of provider names) widens it, for example to a local vLLM set up as `custom`; public providers
(deepseek, qwen) are for public content and tests and should not be added for company files.
"""
from __future__ import annotations

import os

from deck_engine.studio import model, provider

DEFAULT = ("ascend",)


def allowed() -> tuple[str, ...]:
    v = os.environ.get("INTAKE_PROVIDERS")
    if v is None:
        return DEFAULT
    return tuple(p.strip().lower() for p in v.split(",") if p.strip())


def check() -> tuple[bool, str]:
    """(ok, reason). The reason is safe to show and never names a key."""
    if not model.available():
        return False, "no model set up (ASCEND_API_KEY for the Ascend Model Plaza)"
    p = provider.destination()     # an overridden base URL is `custom`, whatever key names the provider
    if p not in allowed():
        return False, (f"provider '{p}' is not on the intranet list (INTAKE_PROVIDERS={','.join(allowed()) or 'none'}); "
                       "company content stays on this laptop")
    return True, p
