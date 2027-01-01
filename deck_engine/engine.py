"""One entry point: spec -> files + report. Used by the CLI and the HTTP API."""
from __future__ import annotations

import copy
import io
import json
from pathlib import Path

from PIL import Image

from . import browser as BR
from . import critic, schema, sources
from .budget import check as budget_check
from . import html as H


class SpecError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors

    def __reduce__(self):       # it crosses a process border in kb_fill's render pool
        return type(self), (self.errors,)


class QualityError(RuntimeError):
    def __init__(self, report):
        super().__init__(f"{report['fails']} governance failure(s)")
        self.report = report

    def __reduce__(self):
        return type(self), (self.report,)


FORMATS_DECK = ("html", "png", "pptx", "pdf")
FORMATS_DOC = ("html", "pdf", "docx", "png")


def _png_1x(png: bytes, width=1920) -> bytes:
    im = Image.open(io.BytesIO(png))
    if im.width != width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "PNG", compress_level=6)  # optimize=True cost 0.25s a slide (30s on a 40-slide deck) for ~10% smaller files
    return b.getvalue()


def contact_sheet(pngs: list[bytes], cols=4, w=480) -> bytes:
    ims = [Image.open(io.BytesIO(p)).convert("RGB") for p in pngs]
    h = round(w * ims[0].height / ims[0].width) if ims else 270
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * 16, rows * h + (rows + 1) * 16), (59, 63, 69))
    for k, im in enumerate(ims):
        r, c = divmod(k, cols)
        sheet.paste(im.resize((w, h), Image.LANCZOS), (16 + c * (w + 16), 16 + r * (h + 16)))
    b = io.BytesIO()
    sheet.save(b, "PNG", compress_level=6)
    return b.getvalue()


def render(spec: dict, formats=("html", "png", "pptx"), out_dir=None, base_dir=None, strict=False, data=None) -> dict:
    """data: provenance of datasets the caller already bound (the API binds once before best-of).
    A spec that still names datasets is bound here (CLI)."""
    if sources.wants(spec):
        spec, data = sources.resolve(spec, base_dir=base_dir)
    res = _render(spec, formats, out_dir, base_dir, strict)
    if data:
        res["report"]["data"] = data
        res["files"]["report.json"] = json.dumps(res["report"], ensure_ascii=False, indent=2).encode("utf-8")
        if out_dir:
            (Path(out_dir) / "report.json").write_bytes(res["files"]["report.json"])
    return res


def _render(spec: dict, formats, out_dir, base_dir, strict) -> dict:
    errs = schema.validate(spec)
    if errs:
        raise SpecError(errs)
    budget_check("start")
    if spec.get("kind") == "doc":
        from . import docs
        return docs.render(spec, formats=formats, out_dir=out_dir, base_dir=base_dir, strict=strict)
    doc, info = H.build(spec, base_dir=base_dir)
    st = info.pop("_style")
    eff_spec = info.pop("_adapted_spec", spec)
    from . import pitch as PITCH
    if PITCH.of_spec(spec) or PITCH.of_spec(eff_spec):
        checkable = {k: v for k, v in eff_spec.items() if not str(k).startswith("_")}
        post = schema.validate(checkable)
        if post:
            raise SpecError(post)
    files: dict[str, bytes] = {}
    need_hi = "pptx" in formats or "png" in formats
    need_empty_png = "png" in formats or info.get("ink_free_max") is not None or bool(info.get("craft"))
    with BR.session(scale=2 if need_hi else 1) as page:
        BR.load(page, doc)
        from . import fonts as FONTS
        info["unloaded_faces"] = FONTS.missing_on_page(page, info.get("declared_faces") or ())
        fits = BR.fit(page)
        budget_check("fit")
        measured = BR.measure(page)
        pngs: list[bytes] = []
        if need_empty_png:
            from . import aesthetic as AE
            for i in range(len(eff_spec["slides"])):
                budget_check(f"slide {i + 1} png", i + 1, len(eff_spec["slides"]))
                p = _png_1x(BR.slide_png(page, i))
                pngs.append(p)
                er = AE.empty_report(p)
                measured[i]["metrics"]["empty_report"] = er
                measured[i]["metrics"]["ink_free_share"] = er["ink_free_share"]
                measured[i]["metrics"]["largest_empty_rect"] = er["largest_empty_rect"]
        craft_doms = None
        if info.get("craft"):
            from . import craft_critic as CC
            craft_doms = CC.measure_page(page, len(eff_spec["slides"]), declared_faces=info.get("declared_faces") or ())
        report = critic.review(info, measured, fits, eff_spec, craft_doms=craft_doms, pngs=pngs)
        report["style"] = info["style"]
        if info.get("auto_icons_enabled") or info.get("auto_icons"):
            report["auto_icons"] = info.get("auto_icons", [])
        if info.get("images"):
            report["images"] = info["images"]
        if info.get("private_assets"):
            report["private_assets"] = info["private_assets"]
            if any(x.get("do_not_publish") for x in info["private_assets"]):
                report["do_not_publish"] = True
        if getattr(st, "private_flags", None):
            report.update(st.private_flags)
        if getattr(st, "private_warn", None):
            report.setdefault("warnings", []).append(st.private_warn)
        if info.get("live_talk"):
            report["live_talk"] = True
        report["page_text"] = BR.page_text(page)
        budget_check("governance")
        if strict and not report["ok"]:
            raise QualityError(report)
        if "html" in formats:
            files["deck.html"] = doc.encode("utf-8")
        if "png" in formats:
            for i, p in enumerate(pngs):
                files[f"slides/{i + 1:02d}.png"] = p
            files["contact.png"] = contact_sheet(pngs)
        if "pptx" in formats:
            from . import pptx_out
            data, fallbacks = pptx_out.export(page, eff_spec, info, st)
            files["deck.pptx"] = data
            report["pptx_fallbacks"] = fallbacks
            if craft_doms is not None:
                from . import craft_critic as CC
                c25 = CC.check_pptx_parity(data, craft_doms, fallbacks)
                if c25:
                    report["deck_issues"].extend(c25)
                    report["warns"] += len(c25)
        if "pdf" in formats:
            budget_check("pdf")
            files["deck.pdf"] = BR.pdf(page, info.get("page_h") or 1080)
    files["report.json"] = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    if out_dir:
        out = Path(out_dir)
        for name, data in files.items():
            p = out / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    return {"report": report, "files": files}


def preview(spec: dict, shots=None, width: int = 960, base_dir=None) -> dict:
    """What an editor needs after every change: the deck is built, fitted and governed as a whole
    (so rhythm, storyline and page numbers stay right), but only the slides asked for are shot,
    as JPEG at `width` px. shots None = every slide."""
    if sources.wants(spec):
        spec, _ = sources.resolve(spec, base_dir=base_dir)
    errs = schema.validate(spec)
    if errs:
        raise SpecError(errs)
    if spec.get("kind", "deck") != "deck":
        raise SpecError(["kind: preview is for decks; render a doc with /render"])
    n = len(spec["slides"])
    want = sorted({i for i in (range(n) if shots is None else shots) if 0 <= i < n})
    width = max(240, min(int(width), 3840))   # over 1920: a finer device scale, so a crop stays sharp
    doc, info = H.build(spec, base_dir=base_dir)
    info.pop("_style")
    eff_spec = info.pop("_adapted_spec", spec)
    images = {}
    boxes = {r["i"]: [{"j": b.get("j"), "type": b["type"], "box": b["box"]} for b in r["blocks"]] for r in info["slides"]}
    with BR.session(scale=width / 1920) as page:
        BR.load(page, doc)
        from . import fonts as FONTS
        info["unloaded_faces"] = FONTS.missing_on_page(page, info.get("declared_faces") or ())
        budget_check("fit")
        fits = BR.fit(page)
        measured = BR.measure(page)
        pngs: list[bytes] = []
        if info.get("ink_free_max") is not None or info.get("craft"):
            from . import aesthetic as AE
            for i in range(len(eff_spec["slides"])):
                budget_check(f"slide {i + 1} preview png", i + 1, len(eff_spec["slides"]))
                p = _png_1x(BR.slide_png(page, i))
                pngs.append(p)
                er = AE.empty_report(p)
                measured[i]["metrics"]["empty_report"] = er
                measured[i]["metrics"]["ink_free_share"] = er["ink_free_share"]
                measured[i]["metrics"]["largest_empty_rect"] = er["largest_empty_rect"]
        craft_doms = None
        if info.get("craft"):
            from . import craft_critic as CC
            craft_doms = CC.measure_page(page, len(eff_spec["slides"]), declared_faces=info.get("declared_faces") or ())
        report = critic.review(info, measured, fits, eff_spec, craft_doms=craft_doms, pngs=pngs or None)
        report["style"] = info["style"]
        if info.get("auto_icons_enabled") or info.get("auto_icons"):
            report["auto_icons"] = info.get("auto_icons", [])
        if info.get("images"):
            report["images"] = info["images"]
        if info.get("live_talk"):
            report["live_talk"] = True
        report["boxes"] = boxes
        report["page_text"] = BR.page_text(page)
        for k, i in enumerate(want):
            budget_check(f"slide {i + 1} preview", k + 1, len(want))
            images[i] = BR.slide_jpeg(page, i)
    return {"report": report, "images": images, "width": width}


def best_of(spec: dict, k: int = 4, base_dir=None) -> tuple[dict, dict]:
    """Imagine k compositions of every slide (different seeds), govern each, keep the best per slide.
    Deck-level choices (title treatment, card style) stay with the deck seed so the deck stays coherent.
    A spec that names datasets is bound first; the chosen spec carries the numbers, not the references."""
    if sources.wants(spec):
        spec, _ = sources.resolve(spec, base_dir=base_dir)
    errs = schema.validate(spec)
    if errs:
        raise SpecError(errs)
    base = int((spec.get("style") or {}).get("seed", 1))
    scores = {}
    with BR.session(scale=1) as page:
        for n in range(k):
            budget_check(f"best-of trial {n + 1}")
            trial = copy.deepcopy(spec)
            for s in trial["slides"]:
                s["seed"] = f"{base}-{n}"
            doc, info = H.build(trial, base_dir=base_dir)
            info.pop("_style")
            BR.load(page, doc)
            fits = BR.fit(page)
            rep = critic.review(info, BR.measure(page), fits, trial)
            for s in rep["slides"]:
                cov = s["metrics"].get("coverage") or 0
                scores.setdefault(s["i"], []).append((s["score"], cov, f"{base}-{n}"))
    chosen = copy.deepcopy(spec)
    picks = {}
    for i, opts in scores.items():
        best = max(opts, key=lambda t: (t[0], t[1]))
        chosen["slides"][i]["seed"] = best[2]
        picks[i] = {"seed": best[2], "score": best[0], "tried": [o[0] for o in opts]}
    return chosen, picks
