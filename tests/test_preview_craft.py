"""engine.preview runs the craft critic, the same as engine.render."""
import json
from pathlib import Path

from deck_engine import engine

ROOT = Path(__file__).resolve().parents[1]


def test_preview_runs_the_craft_critic_when_the_pack_asks_for_it():
    spec = json.loads((ROOT / "examples" / "retail-board.json").read_text(encoding="utf-8"))
    spec = {**spec, "style": {**(spec.get("style") or {}), "pack": "huawei-dense", "craft": "dense"},
            "slides": spec["slides"][:2]}
    prev = engine.preview(spec, shots=[])["report"]
    rend = engine.render(spec, formats=("html",))["report"]
    prev_craft = {(x.get("check"), x["rule"]) for s in prev["slides"] for x in s["issues"] if x.get("check")}
    rend_craft = {(x.get("check"), x["rule"]) for s in rend["slides"] for x in s["issues"] if x.get("check")}
    assert rend_craft, "render found no craft checks on a craft pack"
    assert prev_craft == rend_craft, (sorted(prev_craft), sorted(rend_craft))
