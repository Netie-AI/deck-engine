"""Approve the current renders as goldens. Run only after looking at the slides and agreeing they are right:

    python tests/approve_goldens.py            # all example decks
    python tests/approve_goldens.py hw-business-review
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from deck_engine import engine  # noqa: E402

DECKS = ["retail-board", "hw-business-review", "portfolio-matrix", "before-after"]

for name in sys.argv[1:] or DECKS:
    spec = json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    res = engine.render(spec, formats=("png",), base_dir=str(ROOT / "examples"))
    if not res["report"]["ok"]:
        sys.exit(f"{name}: governance failures, not approving")
    # Per platform, as tests/test_render.py reads them: Linux renders go to tests/golden/linux.
    out = ROOT / "tests" / "golden" / ("linux" if sys.platform.startswith("linux") else "") / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for k, v in res["files"].items():
        if k.startswith("slides/"):
            (out / k.split("/")[1]).write_bytes(v)
    print(f"approved {name}: {len(list(out.glob('*.png')))} slides, score {res['report']['score']}")
