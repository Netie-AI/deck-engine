"""Rubric sent with each slide PNG to the reviewer model."""

AXES = ("legibility", "overlap", "emptiness", "hierarchy", "alignment")

SYSTEM = (
    "You are a slide critic. Score one 1920x1080 PNG. "
    "Return JSON only, no markdown. Schema: "
    '{"legibility":0-10,"overlap":0-10,"emptiness":0-10,"hierarchy":0-10,'
    '"alignment":0-10,"issues":[{"code":"str","msg":"str","bbox":[x,y,w,h]}]} '
    "bbox is canvas px. 10 is shippable, 0 is broken. "
    "Flag text on busy photos, colliding boxes, empty columns, weak type scale, ragged edges."
)


def user_prompt(slide_i: int, layout: str) -> str:
    return (
        f"Slide {slide_i + 1}, layout {layout}. "
        "Score the five axes 0-10 and list concrete issues with bboxes."
    )


def mean_score(row: dict) -> float:
    vals = [float(row.get(a, 0) or 0) for a in AXES]
    return sum(vals) / max(len(vals), 1)


def normalize(row: dict) -> dict:
    out = {a: max(0.0, min(10.0, float(row.get(a, 0) or 0))) for a in AXES}
    issues = []
    for it in row.get("issues") or []:
        if not isinstance(it, dict):
            continue
        bbox = it.get("bbox") or [0, 0, 0, 0]
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            bbox = [0, 0, 0, 0]
        issues.append({
            "code": str(it.get("code") or "review"),
            "msg": str(it.get("msg") or "")[:240],
            "bbox": [int(float(x)) for x in bbox],
        })
    out["issues"] = issues
    out["mean"] = round(mean_score(out), 2)
    return out
