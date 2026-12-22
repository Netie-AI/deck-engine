"""Voice-First Multi-Mode Proof Film: 'Pelita Maths Studio - Eight PM Ledger' (48-52s, 4:5 and 16:9).

Demonstrates all four Voice-First cinema modes in one warm Southeast Asian story (NOT coffee, NOT pharmacy):
1. Two-person on-camera dialogue (`dialogue` mode: shot + reverse-shot OTS + wide two-shot between Cikgu Harun
   and his nephew/junior tutor Danish, with face-tracked acoustic-viseme lip-sync and varied turn-taking gaps).
2. Natural-sound breathing moment (`ambient` mode: turning a heavy textbook page under the warm swing-arm lamp,
   zero speech, letting the room breathe).
3. Silent UI chat beat (`chat` mode: 3.5 words/s + 0.85s beat, zero VO).
4. Multi-shot back-script narration (`vo` mode: one complete two-sentence paragraph spanning squared-paper
   hands B-roll and a 4-corner planar-tracked laptop running live Netie UI, cutting inside the natural pause).
5. Three-beat calm ending: slow-motion golden canopy wide reveal -> 'Do more. Hire less.' alone on a clean frame
   -> quiet closing label frame ('Dramatised story with sample data . Concept film, not affiliated').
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
    "Make a warm 48s dialogue-led Southeast Asian short film about Pelita Maths Studio in Petaling Jaya, "
    "where founder Cikgu Harun and his nephew Danish finish reviewing the last Form 5 graph at 8:00 PM "
    "and actually walk out for supper because Netie matched all thirty-eight parent fee receipts, booked "
    "Saturday's make-up seat, and queued tomorrow's worksheets automatically."
)


def run_proof(out_root: Path, save_plan_in_repo: bool = False) -> dict:
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    plan = planner.plan_film(
        {
            "brief": BRIEF,
            "business": "Pelita Maths Studio",
            "tone": "warm",
            "structure": "S1",
            "target_s": 48.0,
            "vo_voice": "warm_narrator",
            "concept_film": True,
            "dramatised": True,
        },
        history_path=out_root / "_tone_history.json",
        allow_fetch=True,
    )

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
    ap.add_argument("-o", "--out", default=str(ROOT / "out" / "pelita-maths-studio"))
    ap.add_argument("--save-spec", action="store_true")
    a = ap.parse_args(argv)

    out = run_proof(Path(a.out), save_plan_in_repo=a.save_spec)
    for aspect, res in out["renders"].items():
        rep = res["report"]
        print(
            f"[{aspect}] {res['video']} ({rep['size_mb']:.2f} MB, {rep['duration_s']}s, "
            f"{rep['width']}x{rep['height']}, aligner={rep.get('vo_aligner')}, duck={rep.get('music_duck_db')}dB, "
            f"lipsync={rep.get('lipsync_shots')}, ok={rep['ok']}, score={rep['score']}, fails={rep['fails']}, warns={rep['warns']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
