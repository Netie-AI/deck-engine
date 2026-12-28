"""Measure how alike pages and designs are, and leave room for expressive work.

Reuse variation.diversity_critic for layout uniqueness. A poster, brochure, event notice or
annotated photo route is not forced into the default work-report pack. media_engine plaza models
(qwen-image-2.1, minimax-h3) are named only when the person opts in; slide text stays editable type.
"""
from __future__ import annotations

import re

from ...variation import diversity_critic as DC

EXPRESSIVE = re.compile(
    r"poster|brochure|leaflet|flyer|event\s*notice|annotated\s*photo|photo\s*route|"
    r"彩页|海报|折页|宣传册|活动通知|标注.*路",
    re.I,
)
MEDIA_WANT = re.compile(
    r"\b(?:opt[- ]?in|generate\s+(?:an?\s+)?(?:image|picture|video|film)|draw\s+a\s+picture|"
    r"image\s+model|video\s+model)\b|生成图|配视频|用模型画",
    re.I,
)
EXPRESSIVE_PACK = "editorial"
DEFAULT_HINT = "work-report family is the default for reviews; expressive requests keep their own pack"


def unique_ratio(ids: list[str]) -> float:
    return DC.unique_ratio(ids)


def measure(pages: list[dict]) -> dict:
    """How alike the pages are: layout ids, block forms, uniqueness. Low unique_ratio -> push variety."""
    ids, forms = [], []
    for p in pages or []:
        if not isinstance(p, dict):
            ids.append("")
            forms.append("")
            continue
        ids.append(str(p.get("layout") or p.get("ref") or p.get("k") or ""))
        forms.append("|".join(str(b.get("type") or b.get("chart") or "") for b in (p.get("blocks") or [])[:6]))
    ratio = unique_ratio([x for x in ids if x])
    form_ratio = unique_ratio([x for x in forms if x])
    alike = ratio < DC.MIN_UNIQUE_RATIO if len(ids) >= DC.MIN_SLIDES_FOR_RATIO else False
    return {
        "n": len(ids),
        "unique_ratio": round(ratio, 3),
        "form_ratio": round(form_ratio, 3),
        "alike": alike,
        "push": alike or (len(forms) >= 5 and form_ratio < 0.5),
        "ids": ids,
    }


def push_plan(plan: dict) -> dict:
    """Reuse the variation critic's diversify when a plan is too samey."""
    got = DC.review(plan, repair=True)
    return got.get("plan") or plan


def is_expressive(request: str) -> bool:
    return bool(EXPRESSIVE.search(request or ""))


def pack_for(request: str, style: dict | None = None) -> dict:
    """An expressive request (poster, brochure, event notice) keeps its own pack, not the review default."""
    style = dict(style or {})
    if is_expressive(request):
        style["pack"] = EXPRESSIVE_PACK
        style.setdefault("density", "airy")
        style["expressive"] = True
    return style


def media_plan(request: str = "", opted_in: bool = False, paid: bool = False) -> dict:
    """Name plaza image/video models when the person opts in. Never call the plaza from here."""
    from media_engine import plaza
    use = bool(opted_in) or bool(MEDIA_WANT.search(request or ""))
    return {
        "use": use,
        "image": plaza.IMAGE_MODEL if use else "",
        "video": plaza.VIDEO_MODEL if use else "",
        "paid": bool(paid) if use else False,
        "text": "editable",
        "note": "pictures from a model sit behind real type; words stay native text" if use else "",
    }


def apply_to_brief(brief: dict) -> dict:
    req = str(brief.get("request") or brief.get("said") or brief.get("title") or "")
    brief["style"] = pack_for(req, brief.get("style") if isinstance(brief.get("style"), dict) else None)
    opted = bool(brief.get("media") or brief.get("opt_in_media"))
    brief["media"] = media_plan(req, opted_in=opted, paid=bool(brief.get("paid")))
    return brief


def annotate(spec: dict, report: dict) -> dict:
    """Measure likeness on an engine spec. Do not run the variation-engine diversify (different layout ids)."""
    m = measure(spec.get("slides") or [])
    report.setdefault("learnkit", {})
    report["learnkit"]["variety"] = m
    if (spec.get("meta") or {}).get("media_opt_in") or (spec.get("style") or {}).get("media"):
        report["learnkit"]["media"] = media_plan("", opted_in=True)
    return report
