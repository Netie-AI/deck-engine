"""Past mistake: fidelity loop wrote every round to out.pptx and left the last, worse, file (PR 145)."""
from pathlib import Path


def repair_loop(rd: Path, rounds):
    last = None
    for score, blob in rounds:
        (rd / "out.pptx").write_bytes(blob)
        last = score
    return last
