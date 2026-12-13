"""Round 2 Proof: 40s warm SEA small-business film ('Bunga Pagi Roasters', Jalan Bunga) in 4:5 and 16:9.

Runs the full Director Planner -> real stock footage search & consistency check -> beat detection &
beat-snapped cuts -> expressive per-character Kokoro VO with breaths -> multi-cue Mixkit music crossfade
-> Mixkit SFX track -> HyperFrames render -> strict QC gate -> edit.md.

All characters, orders and shop details are fictional ('Concept film, not affiliated',
'Dramatised story with sample data').
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vid_engine import footage, planner, render

HERE = Path(__file__).resolve().parent

BRIEF = (
    "Make a warm 40s dramatised Southeast Asian small-business film about Bunga Pagi Roasters on Jalan Bunga, "
    "where co-owner Lin ships thirty custom morning coffee roast bags with a team of two because closing-time "
    "orders reconcile automatically overnight."
)


def run_proof(out_root: Path, save_plan_in_repo: bool = False) -> dict:
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    # 1. Run 5-stage Director Planner
    plan = planner.plan_film(
        {
            "brief": BRIEF,
            "business": "Bunga Pagi Roasters",
            "tone": "warm",
            "structure": "S1",
            "target_s": 40.0,
            "vo_voice": "warm_narrator",
            "concept_film": True,
            "dramatised": True,
        },
        history_path=out_root / "_tone_history.json",
        allow_fetch=True,
    )
    # 2. Resolve real stock footage & run casting step once into shared `out_root`
    shutil.rmtree(out_root / "clips", ignore_errors=True)
    shutil.rmtree(out_root / "thumbs", ignore_errors=True)
    footage_map = footage.resolve_plan_footage(plan, out_root, aspect="16:9", allow_network=True)
    director_md = planner.render_director_md(plan)
    (out_root / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_root / "director.md").write_text(director_md, encoding="utf-8")

    results = {}
    for aspect, sub in (("4:5", "4x5"), ("16:9", "16x9")):
        adir = out_root / sub
        adir.mkdir(parents=True, exist_ok=True)
        for folder_name in ("clips", "thumbs"):
            if (out_root / folder_name).is_dir():
                shutil.copytree(out_root / folder_name, adir / folder_name, dirs_exist_ok=True)
        shutil.copy2(out_root / "plan.json", adir / "plan.json")
        shutil.copy2(out_root / "director.md", adir / "director.md")

        spec = planner.plan_to_film_spec(plan, aspect=aspect, footage_map=footage_map)
        res = render.render(
            spec, adir, aspect=aspect, strict=True, quality="looks",
            base_dir=adir, allow_music_fetch=True, snap_beats=True,
        )
        results[aspect] = res

    if save_plan_in_repo:
        (HERE / "brief.txt").write_text(BRIEF + "\n", encoding="utf-8")
        (HERE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (HERE / "director.md").write_text(director_md, encoding="utf-8")
        (HERE / "film-4x5.json").write_text(
            json.dumps(results["4:5"]["spec"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        (HERE / "film-16x9.json").write_text(
            json.dumps(results["16:9"]["spec"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )

    return {"plan": plan, "director_md": out_root / "director.md", "renders": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default=str(ROOT / "out" / "bunga-pagi-roasters"))
    ap.add_argument("--save-spec", action="store_true")
    a = ap.parse_args(argv)

    out = run_proof(Path(a.out), save_plan_in_repo=a.save_spec)
    for aspect, res in out["renders"].items():
        rep = res["report"]
        print(
            f"[{aspect}] {res['video']} ({rep['size_mb']:.2f} MB, {rep['duration_s']}s, "
            f"{rep['width']}x{rep['height']}, bpm={rep['detected_bpm']}, cues={rep['music_cues']}, "
            f"sfx={rep['sfx_events']}, ok={rep['ok']}, score={rep['score']}, fails={rep['fails']}, warns={rep['warns']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
