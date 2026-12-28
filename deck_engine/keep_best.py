"""Pick the best repair round. A later round that scores worse must not be what the person gets.

Repair loops write a file each turn. The last turn is not the answer: keep the highest score,
and on a tie keep the earlier round (it already passed). Call pick() before you write the
file the download route serves.
"""
from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")


def pick(rounds: list[tuple[float, T]]) -> T:
    """rounds is (score, artifact) in the order they ran. Highest score wins; ties keep the earlier round."""
    if not rounds:
        raise ValueError("keep_best.pick needs at least one round")
    best_i = max(range(len(rounds)), key=lambda i: (rounds[i][0], -i))
    return rounds[best_i][1]
