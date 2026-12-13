"""Merge critic report + vision scores into one report.md."""
from __future__ import annotations

from . import rubric as R


def report_md(critic: dict, vision: dict | None) -> str:
    lines = ["# Deck review", ""]
    lines.append(
        f"Critic: ok={critic.get('ok')} score={critic.get('score')} "
        f"fails={critic.get('fails')} warns={critic.get('warns')}"
    )
    if not vision or vision.get("skipped"):
        why = (vision or {}).get("reason") or "REVIEW_API_KEY unset"
        lines += ["", f"Vision reviewer: skipped ({why}).", ""]
    else:
        lines += ["", f"Vision mean: {vision.get('mean')}", ""]
    lines += ["## Slides", ""]
    crit_slides = critic.get("slides") or []
    vis_slides = (vision or {}).get("slides") or []
    n = max(len(crit_slides), len(vis_slides))
    for i in range(n):
        cs = crit_slides[i] if i < len(crit_slides) else {}
        vs = vis_slides[i] if i < len(vis_slides) else {}
        lines.append(f"### Slide {i + 1} `{cs.get('layout') or vs.get('layout') or ''}`")
        lines.append(f"- critic score {cs.get('score')} fails "
                     f"{sum(1 for x in cs.get('issues') or [] if x.get('severity')=='fail')}")
        if vs:
            bits = " ".join(f"{a}={vs.get(a)}" for a in R.AXES)
            lines.append(f"- vision mean {vs.get('mean')} ({bits})")
            for it in vs.get("issues") or []:
                bbox = it.get("bbox") or []
                lines.append(f"  - {it.get('code')}: {it.get('msg')} bbox={bbox}")
        for x in cs.get("issues") or []:
            if x.get("severity") == "fail":
                lines.append(f"  - critic {x.get('check') or x.get('rule')}: {x.get('msg')}")
        lines.append("")
    return "\n".join(lines)
