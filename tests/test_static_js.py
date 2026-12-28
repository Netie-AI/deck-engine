"""Every static JS file must parse. work.js at e5c3b72 shipped a missing ')' on the picks row."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _static_js() -> list[Path]:
    skip = {"node_modules", ".venv", "out", "dist"}
    return sorted(
        p for p in ROOT.rglob("static/*.js")
        if p.is_file() and not skip.intersection(p.parts)
    )


def test_every_static_js_file_parses():
    node = shutil.which("node")
    assert node, "node is required so CI catches a SyntaxError in static JS"
    files = _static_js()
    assert files, "no static/*.js files found"
    bad = []
    for p in files:
        r = subprocess.run([node, "--check", str(p)], capture_output=True, text=True)
        if r.returncode:
            bad.append(f"{p.relative_to(ROOT).as_posix()}: {(r.stderr or r.stdout).strip()}")
    assert not bad, "static JS failed to parse:\n" + "\n".join(bad)


def test_static_js_parses():
    test_every_static_js_file_parses()
