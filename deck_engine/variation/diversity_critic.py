"""Reject or auto-repair repetitive, unbalanced, or non-finite variation plans."""
from __future__ import annotations

from .catalogue import LAYOUT_IDS, LAYOUTS, TEXT_HEAVY, VISUAL
from .provenance import nonfinite_paths

MIN_UNIQUE_RATIO = 0.70
MIN_SLIDES_FOR_RATIO = 5
MAX_TEXT_STREAK = 2


def _ids(plan: dict) -> list[str]:
    out = []
    for s in (plan or {}).get("slides") or []:
        if not isinstance(s, dict):
            out.append("")
            continue
        out.append(str(s.get("layout") or ""))
    return out


def unique_ratio(ids: list[str]) -> float:
    if not ids:
        return 1.0
    return len(set(ids)) / len(ids)


def review(plan: dict, repair: bool = False) -> dict:
    """Return {ok, fails, warns, unique_ratio, plan} optionally with an auto-repaired plan."""
    working = plan if not repair else _copy_plan(plan)
    fails, warns = [], []
    ids = _ids(working)
    n = len(ids)

    for i, lid in enumerate(ids):
        if lid not in LAYOUTS:
            fails.append({"rule": "unknown_layout", "slide": i, "layout": lid,
                          "msg": f"layout '{lid}' is not in the 16-layout catalogue"})

    for i in range(1, n):
        if ids[i] and ids[i] == ids[i - 1]:
            fails.append({"rule": "consecutive_layout", "slide": i, "layout": ids[i],
                          "msg": f"slides {i} and {i + 1} share layout {ids[i]}"})

    ratio = unique_ratio(ids)
    if n >= MIN_SLIDES_FOR_RATIO and ratio < MIN_UNIQUE_RATIO:
        fails.append({"rule": "unique_ratio", "slide": None, "layout": None,
                      "msg": f"unique-layout ratio {ratio:.2f} < {MIN_UNIQUE_RATIO:.2f} for {n} slides"})

    streak, start = 0, 0
    for i, lid in enumerate(ids):
        if lid in TEXT_HEAVY:
            if streak == 0:
                start = i
            streak += 1
            if streak > MAX_TEXT_STREAK:
                fails.append({"rule": "text_streak", "slide": i, "layout": lid,
                              "msg": f"more than {MAX_TEXT_STREAK} text-heavy slides in a row starting at {start + 1}"})
        else:
            streak = 0

    for p in nonfinite_paths(working):
        fails.append({"rule": "nonfinite", "slide": None, "layout": None, "msg": f"non-finite value at {p}"})

    for i, s in enumerate((working or {}).get("slides") or []):
        if not isinstance(s, dict):
            fails.append({"rule": "empty_slide", "slide": i, "layout": None, "msg": "slide is not an object"})
            continue
        if not (s.get("title") or s.get("thesis") or s.get("kpis") or s.get("series")
                or s.get("table") or s.get("drivers") or s.get("funnel") or s.get("milestones")):
            warns.append({"rule": "thin_slide", "slide": i, "layout": s.get("layout"),
                          "msg": "slide has no title or evidence payload"})

    if repair and fails:
        working = diversify(working)
        return review(working, repair=False) | {"repaired": True, "plan": working,
                                                "pre_repair_fails": fails}

    return {
        "ok": not fails,
        "fails": fails,
        "warns": warns,
        "unique_ratio": round(ratio, 4),
        "slides": n,
        "layouts": ids,
        "repaired": False,
        "plan": working,
    }


def _copy_plan(plan: dict) -> dict:
    import copy
    return copy.deepcopy(plan or {})


def _features_of(slide: dict) -> set[str]:
    feats = set()
    if not isinstance(slide, dict):
        return feats
    if slide.get("kpis"):
        feats.add("kpis")
    if slide.get("thesis") or slide.get("claim"):
        feats.add("thesis")
    if slide.get("drivers"):
        feats.add("drivers")
    if slide.get("p10") and slide.get("p50") and slide.get("p90"):
        feats.add("bands")
    if slide.get("series") or slide.get("categories"):
        feats.add("series")
    if slide.get("takeaways"):
        feats.add("takeaways")
    if slide.get("points"):
        feats.add("xy")
    if slide.get("table"):
        feats.add("table")
    if slide.get("heatmap"):
        feats.add("heatmap")
    if slide.get("funnel"):
        feats.add("stages")
    if slide.get("milestones"):
        feats.add("milestones")
    if slide.get("sparklines"):
        feats.add("multiples")
    if slide.get("dumbbell"):
        feats.add("pair")
    if slide.get("risks"):
        feats.add("risks")
    if slide.get("options"):
        feats.add("options")
    if slide.get("lineage"):
        feats.add("lineage")
    return feats


def _score(layout_id: str, feats: set[str]) -> float:
    needs = set(LAYOUTS[layout_id].needs)
    if not needs:
        return 0.1
    return len(needs & feats) / len(needs)


def _choose(feats: set[str], prev: str | None, used: list[str], force_visual: bool = False) -> str:
    taken = set(used)
    unused = [lid for lid in LAYOUT_IDS if lid not in taken and lid != prev]
    pool = unused or [lid for lid in LAYOUT_IDS if lid != prev] or list(LAYOUT_IDS)
    if force_visual:
        vis = [lid for lid in pool if lid in VISUAL]
        if vis:
            pool = vis
    return max(pool, key=lambda lid: (_score(lid, feats), -LAYOUT_IDS.index(lid)))


def diversify(plan: dict) -> dict:
    """Rewrite layouts so consecutive duplicates, low unique-ratio, and text streaks go away.

    Payloads stay put: only `layout` changes. Renderers map whatever fields they have.
    """
    out = _copy_plan(plan)
    slides = out.setdefault("slides", [])
    n = len(slides)
    used: list[str] = []
    for s in slides:
        if not isinstance(s, dict):
            used.append("")
            continue
        feats = _features_of(s)
        prev = used[-1] if used else None
        streak = 0
        for lid in reversed(used):
            if lid in TEXT_HEAVY:
                streak += 1
            else:
                break
        force_visual = streak >= MAX_TEXT_STREAK
        pick = _choose(feats, prev, used, force_visual)
        s["layout"] = pick
        used.append(pick)

    if n >= MIN_SLIDES_FOR_RATIO:
        guard = 0
        while unique_ratio(used) < MIN_UNIQUE_RATIO and guard < n * 4:
            guard += 1
            counts: dict[str, list[int]] = {}
            for i, lid in enumerate(used):
                counts.setdefault(lid, []).append(i)
            dup_i = next((idxs[-1] for idxs in counts.values() if len(idxs) > 1), None)
            if dup_i is None:
                break
            s = slides[dup_i]
            prev = used[dup_i - 1] if dup_i else None
            nxt = used[dup_i + 1] if dup_i + 1 < n else None
            pick = _choose(_features_of(s), prev, [u for j, u in enumerate(used) if j != dup_i], True)
            if pick == nxt:
                pick = _choose(_features_of(s), pick, used, True)
            s["layout"] = pick
            used[dup_i] = pick
        for i in range(2, n):
            if used[i - 2] in TEXT_HEAVY and used[i - 1] in TEXT_HEAVY and used[i] in TEXT_HEAVY:
                s = slides[i]
                pick = _choose(_features_of(s), used[i - 1], used[:i], True)
                s["layout"] = pick
                used[i] = pick

    out["slides"] = slides
    return out
