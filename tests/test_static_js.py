"""Every studio static JS file must parse. A SyntaxError on the front page is a ship fail.

Past mistake: work.js on PR 143 failed `node --check` (missing paren) so the front page did not load.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "deck_engine" / "studio" / "static"


def test_static_js_parses():
    node = shutil.which("node")
    if not node:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("node is not installed on CI (needed to parse studio static JS)")
        pytest.skip("node is not installed")
    files = sorted(STATIC.glob("*.js"))
    assert files, "no static JS files"
    for f in files:
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name} failed node --check\n{r.stderr or r.stdout}"
