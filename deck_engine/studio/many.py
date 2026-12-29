"""N decks from one spec: same style with a new seed, or one pack per deck.

    python -m deck_engine.studio.many spec.json -n 4 --mode reseed -o out/many
    python -m deck_engine.studio.many spec.json -n 4 --mode styles -o out/many

Same-style reseed keeps pack, density and look. Only the seed (and variety, when
the spec already opted in) changes, so details move and the story stays.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

MODES = ("reseed", "styles")
# Packs a person can tell apart. Names already in the catalog; no new look is invented here.
STYLE_PACKS = ("consult", "research", "editorial", "cn-dashboard", "dark-ops", "cinematic-blue",
               "hw-report", "hw-vivid")
MAX_N = 8


class ManyError(ValueError):
    pass


def clamp_n(n) -> int:
    try:
        k = int(n)
    except (TypeError, ValueError):
        raise ManyError("n must be a number of decks") from None
    if k < 1 or k > MAX_N:
        raise ManyError(f"n must be 1 to {MAX_N}")
    return k


def deal(spec: dict, n: int = 3, mode: str = "reseed", seed=1) -> list[dict]:
    """N copies of spec. mode reseed: same pack, new seeds. mode styles: one pack per deck."""
    if not isinstance(spec, dict) or not spec.get("slides"):
        raise ManyError("spec must be a deck with slides")
    mode = str(mode or "reseed").strip().lower()
    if mode not in MODES:
        raise ManyError("mode: reseed or styles")
    n = clamp_n(n)
    base_seed = seed if seed is not None else (spec.get("style") or {}).get("seed", 1)
    out = []
    for i in range(n):
        sp = copy.deepcopy(spec)
        st = sp.setdefault("style", {})
        if mode == "styles":
            st["pack"] = STYLE_PACKS[i % len(STYLE_PACKS)]
            st.pop("preset", None)
            st["seed"] = f"{base_seed}-s{i}"
        else:
            # same style: pack stays; seed and variety details change
            if "pack" not in st and spec.get("style", {}).get("pack"):
                st["pack"] = spec["style"]["pack"]
            st["seed"] = f"{base_seed}-r{i}"
            if st.get("variety") or (spec.get("style") or {}).get("variety"):
                st["variety"] = True
        out.append(sp)
    return out


def render_many(spec: dict, n: int = 3, mode: str = "reseed", out: str | Path = "out/many",
                seed=1, formats: tuple[str, ...] = ("pptx",)) -> dict:
    """Deal N specs and render each. Returns paths, packs, seeds. No model."""
    from deck_engine import engine, schema
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    recs = []
    for i, sp in enumerate(deal(spec, n, mode, seed)):
        errs = schema.validate(sp)
        if errs:
            recs.append({"i": i, "ok": False, "errors": errs[:6], "pack": (sp.get("style") or {}).get("pack"),
                         "seed": (sp.get("style") or {}).get("seed")})
            continue
        folder = dest / f"d{i}"
        res = engine.render(sp, formats=formats, out_dir=folder)
        pptx = next(folder.glob("*.pptx"), None)
        fails = int((res.get("report") or {}).get("fails") or 0)
        recs.append({
            "i": i, "ok": fails == 0 and pptx is not None, "pack": (sp.get("style") or {}).get("pack"),
            "seed": (sp.get("style") or {}).get("seed"),
            "path": str(pptx) if pptx else "",
            "score": (res.get("report") or {}).get("score"),
            "fails": fails,
        })
    summary = {"ok": all(r.get("ok") for r in recs), "n": len(recs), "mode": mode, "decks": recs}
    (dest / "many.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="N decks from one spec: same-style reseed, or different packs")
    ap.add_argument("spec")
    ap.add_argument("-n", type=int, default=3)
    ap.add_argument("--mode", default="reseed", choices=MODES)
    ap.add_argument("--seed", default=None)
    ap.add_argument("-o", "--out", default="out/many")
    ap.add_argument("--deal-only", action="store_true", help="write the N specs, do not render")
    a = ap.parse_args(argv)
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    if a.deal_only:
        dest = Path(a.out)
        dest.mkdir(parents=True, exist_ok=True)
        specs = deal(spec, a.n, a.mode, a.seed if a.seed is not None else 1)
        for i, sp in enumerate(specs):
            (dest / f"d{i}.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"n": len(specs), "mode": a.mode, "out": str(dest)}, ensure_ascii=False))
        return 0
    rec = render_many(spec, a.n, a.mode, a.out, a.seed if a.seed is not None else 1)
    print(json.dumps(rec, ensure_ascii=False))
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
