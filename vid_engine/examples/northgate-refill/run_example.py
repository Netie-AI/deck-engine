"""End-to-end 24s example: brief -> conversational intake questions -> storyboard -> HyperFrames MP4 -> QC gate.

All names, claims and figures are fictional ("Northgate Pharmacy", "Example data, not real").
Usage:
    python vid_engine/examples/northgate-refill/run_example.py [-o out/northgate-refill]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vid_engine import intake, render

HERE = Path(__file__).resolve().parent

BRIEF = (
    "We want a promo video for Northgate Pharmacy about how morning repeat prescriptions work "
    "(fictional example data, not real)."
)

USER_REPLY = (
    "Audience: busy families and seniors on mobile social. "
    "Story: Twist S1 misdirection reveal where an empty morning counter turns out to be pre-checked care. "
    "Style: apple-reveal. Length: 24s in 16:9. "
    "Assets: phone chat with captions only, live product stage, Kokoro bf_emma voiceover, and Mixkit warm-piano music. "
    "Approved claims: Ready in 3 minutes | Every refill checked by a pharmacist | "
    "Real status on one screen | Still waiting in the morning queue?"
)


def run_end_to_end(out_dir: Path, write_example_files: bool = False) -> dict:
    # Turn 1: User gives short brief; engine asks back for audience, story, style, length, assets and claims
    state = intake.start_or_turn(message=BRIEF)
    turn1_questions = list(state["questions"])
    assert not state["ready"] and len(turn1_questions) == 6, f"expected 6 intake questions, got {len(turn1_questions)}"

    # Turn 2: User answers the intake questions in conversation; engine settles all 6 slots & builds storyboard
    state = intake.start_or_turn(state, message=USER_REPLY)
    assert state["ready"] and state.get("storyboard"), f"intake still missing: {state.get('missing')}"

    from vid_engine import floor
    spec = floor.build_spec(state["normalised"])

    if write_example_files:
        (HERE / "brief.txt").write_text(BRIEF + "\n", encoding="utf-8")
        (HERE / "conversation.json").write_text(
            json.dumps({
                "turn_1_brief": BRIEF,
                "turn_1_questions": turn1_questions,
                "turn_2_reply": USER_REPLY,
                "settled_slots": state["normalised"],
                "storyboard": state["storyboard"],
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (HERE / "film.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    res = render.render(spec, out_dir, strict=True, quality="looks", allow_music_fetch=True)
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default=str(ROOT / "out" / "northgate-refill"))
    ap.add_argument("--save-spec", action="store_true", help="Refresh brief.txt, conversation.json and film.json")
    a = ap.parse_args(argv)

    res = run_end_to_end(Path(a.out), write_example_files=a.save_spec)
    rep = res["report"]
    size_mb = res["video"].stat().st_size / 1_000_000.0
    print(f"Rendered: {res['video']} ({size_mb:.2f} MB, {rep['duration_s']}s, {rep['width']}x{rep['height']})")
    print(f"Pipeline: renderer={rep['renderer']} vo={rep['vo_method']} music={rep['music_origin']}")
    print(f"QC Gate:  ok={rep['ok']} score={rep['score']} fails={rep['fails']} warns={rep['warns']}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
