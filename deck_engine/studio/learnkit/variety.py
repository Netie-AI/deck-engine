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
    r"illustrated|illustration|expressive|vibrant|(?:colour|color)ful|"
    r"彩页|海报|折页|宣传册|活动通知|标注.*路|百花齐放|色彩丰富|插画",
    re.I,
)
ILLUSTRATION = re.compile(
    r"百花齐放|色彩丰富|插画|illustrated|illustration|expressive|(?:colour|color)ful",
    re.I,
)
STYLE_BIT = re.compile(
    r"百花齐放|色彩丰富(?:的)?(?:插画)?(?:风格)?|插画风格|插画|"
    r"illustrated(?:\s+style)?|illustration(?:\s+style)?|expressive|"
    r"(?:colour|color)ful(?:\s+illustration(?:\s+style)?)?|vibrant",
    re.I,
)
MEDIA_WANT = re.compile(
    r"\b(?:opt[- ]?in|generate\s+(?:an?\s+)?(?:image|picture|video|film)|draw\s+a\s+picture|"
    r"image\s+model|video\s+model)\b|生成图|配视频|用模型画|百花齐放|插画",
    re.I,
)
EXPRESSIVE_PACK = "editorial"
DEFAULT_HINT = "work-report family is the default for reviews; expressive requests keep their own pack"
ILLUSTRATION_ART = "forest-canopy"
ILLUSTRATION_SCENE = (
    "百花齐放的花园，各色花朵铺满画面，明亮插画，晨光从左上方来，广角，花瓣质感",
    "a garden in full bloom, many colours of flowers filling the frame, bright illustration, "
    "morning light from the upper left, wide view, petal texture",
)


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


def wants_illustration(request: str) -> bool:
    return bool(ILLUSTRATION.search(request or ""))


def style_only(text: str) -> bool:
    rest = STYLE_BIT.sub("", text or "")
    rest = re.sub(r"[\s,，、。；;的风格style]+", "", rest, flags=re.I)
    return bool(STYLE_BIT.search(text or "")) and len(rest) < 2


def drop_style(text: str) -> str:
    s = STYLE_BIT.sub(" ", text or "")
    return re.sub(r"[\s,，、]{2,}", " ", s).strip(" ，,、的")


def poster_title(brief: str, lang: str = "") -> str:
    """A title from the brief with style phrases stripped. Never the style itself."""
    zh = (lang == "zh") or bool(re.search(r"[\u4e00-\u9fff]", brief or ""))
    for raw in re.split(r"[\n；;]+", brief or ""):
        c = drop_style(raw.strip())
        if c and not style_only(c) and not re.fullmatch(r"(?:做|请)?(?:一)?[张个份幅]?(?:海报|图片)", c):
            return c[:28]
    return "活动" if zh else "Event"


def pack_for(request: str, style: dict | None = None) -> dict:
    """An expressive request (poster, brochure, event notice) keeps its own pack, not the review default."""
    style = dict(style or {})
    if is_expressive(request):
        style["pack"] = EXPRESSIVE_PACK
        style.setdefault("density", "airy")
        style["expressive"] = True
    return style


def media_plan(request: str = "", opted_in: bool = False, paid: bool = False) -> dict:
    """Name plaza models when opted in or the request asks for a generated picture. Text stays type."""
    from media_engine import plaza
    use = bool(opted_in) or bool(MEDIA_WANT.search(request or "")) or wants_illustration(request)
    return {
        "use": use,
        "image": plaza.IMAGE_MODEL if use else "",
        "video": plaza.VIDEO_MODEL if use else "",
        "paid": bool(paid) if use else False,
        "text": "editable",
        "art": ILLUSTRATION_ART if wants_illustration(request) else "",
        "note": "pictures from a model sit behind real type; words stay native text" if use else "",
    }


def plaza_ready(paid: bool = False) -> bool:
    from media_engine import plaza
    mid = plaza.model_id("image")
    return bool(plaza.keys(mid, paid=False) or (paid and plaza.keys(mid, paid=True)))


def try_image(scene: str, style: str = "flat", paid: bool = False) -> dict | None:
    """Ask qwen-image-2.1 through media_engine.plaza. None when no key or the plaza refuses."""
    from media_engine import plaza, prompts
    mid = plaza.model_id("image")
    free = plaza.keys(mid, paid=False)
    if not free and not (paid and plaza.keys(mid, paid=True)):
        return None
    body = {"model": mid, "prompt": prompts.picture(scene, style if style in prompts.STYLES else "flat"),
            "size": "1024x1024", "n": 1}
    try:
        task = plaza.submit(body, paid=not bool(free))
        return {"model": task.model, "id": task.id, "key": plaza.slot(task.key)}
    except plaza.PlazaError:
        return None


def poster_want(brief: str, want: dict | None = None) -> dict:
    """Want dict for make_poster: illustration scene, plaza generate, never style-as-title."""
    want = dict(want or {})
    if not (is_expressive(brief) or wants_illustration(brief)):
        return want
    zh = bool(re.search(r"[\u4e00-\u9fff]", brief or ""))
    if wants_illustration(brief):
        want["style"] = "flat"
        want["art"] = ILLUSTRATION_ART
        want["palette"] = want.get("palette") or "festive"
        want["scene"] = want.get("scene") or ILLUSTRATION_SCENE[0 if zh else 1]
        want["query"] = "colorful flowers illustration"
        want["route"] = "generate" if plaza_ready() else "own"
    return want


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
