"""Motion backends. Linux CI uses the numpy/PIL renderer. After Effects is a documented future plug-in.

Linux cannot run After Effects. `aerender` / `nexrender` need a licensed Windows (or macOS) box
with AE installed. This module exposes a stable `render_clip` interface so an AE backend can be
dropped in later without rewriting recipes.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from . import primitives


class BackendError(RuntimeError):
    pass


def available_backends() -> list[dict]:
    return [
        {
            "id": "numpy",
            "label": "NumPy + Pillow primitives (default)",
            "os": ["linux", "darwin", "win32"],
            "licence": "BSD-3 / MIT-CMU (numpy, Pillow)",
            "headless": True,
            "ready": True,
        },
        {
            "id": "hyperframes",
            "label": "HyperFrames + GSAP (HTML kinetic type, 2D)",
            "os": ["linux", "darwin", "win32"],
            "licence": "Apache-2.0 (hyperframes) + GSAP Standard No Charge",
            "headless": True,
            "ready": True,
            "notes": "Used by the existing film compile path. 2D kinetic type stays here.",
        },
        {
            "id": "webgl",
            "label": "Three.js in headless Chromium (SwiftShader WebGL)",
            "os": ["linux", "darwin", "win32"],
            "licence": "MIT (three.js r128)",
            "headless": True,
            "ready": True,
            "notes": "Explode/implode: 30-60 UI planes, subframe motion blur, DoF. Numpy is the <=640px preview.",
        },
        {
            "id": "after-effects",
            "label": "Adobe After Effects via aerender / nexrender",
            "os": ["win32", "darwin"],
            "licence": "Adobe commercial licence required",
            "headless": False,
            "ready": False,
            "notes": (
                "Not possible on this Linux CI. To plug in later: run nexrender-worker on a Windows "
                "box with a licensed After Effects install, map each primitive id to an .aep "
                "comp, and implement AfterEffectsBackend.render_clip to POST the job and fetch the MP4."
            ),
        },
    ]


class NumpyBackend:
    id = "numpy"

    def render_frame(self, name: str, t: float, dur: float, width: int, height: int,
                     seed: int = 7, **params) -> Image.Image:
        return primitives.render_frame(name, t, dur, width, height, seed=seed, **params)


class AfterEffectsBackend:
    id = "after-effects"

    def render_frame(self, *args, **kwargs) -> Image.Image:
        raise BackendError(
            "After Effects backend is not available on Linux. Use numpy, or plug aerender/nexrender "
            "on a licensed Windows worker. See vid_engine/docs/motion-tools.md."
        )

    def render_clip(self, *args, **kwargs) -> Path:
        raise BackendError(
            "After Effects backend is not available on Linux. Use numpy, or plug aerender/nexrender "
            "on a licensed Windows worker. See vid_engine/docs/motion-tools.md."
        )


def get_backend(name: str | None = None):
    n = (name or "numpy").strip().lower()
    if n in ("ae", "after-effects", "aftereffects", "nexrender"):
        return AfterEffectsBackend()
    return NumpyBackend()
