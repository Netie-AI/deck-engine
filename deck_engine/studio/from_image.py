"""A picture of a slide in, an editable PPTX out: text boxes, native tables, native charts with read-off values.

    python -m deck_engine.studio.from_image IMG -o OUT [--rounds 3] [--via claude|see] [--model sonnet]

Writes OUT.pptx, OUT.json (the spec), OUT.png (the render) and OUT.report.json (score per round, every
chart with its points, what is estimated). Pictures inside the slide (photos, logos) are cut from the image
into OUT.parts/ and placed as pictures.

The loop: the model looks at the picture and writes a deck-engine spec from the /skills pack (director.md,
field names, catalog), by default on the canvas layout with each box where the element is (--layout engine
lets the engine lay it out); schema.validate checks it; the engine renders it; learn.compare scores the look
and kb_canvas.positions checks every box against where its content is in the picture; schema errors,
governance fails, boxes to move and the measured differences go back to the model for up to `rounds`
rounds; the best round is kept.

Law 8: values read off a picture are estimates, not rows. Every chart is marked (a note on the chart, the
slide's speaker notes, the report), and table cells are listed as transcribed.

Model paths (studio family, law 3): `claude` runs the Claude Code CLI through kb_cards.claude (it reads the
picture and the skill pack itself); `see` uses model.see with the studio provider's vision model.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import shutil
import sys
import time
from pathlib import Path

ESTIMATED = "estimated from the picture"
CROP = re.compile(r"^crop:\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*$")
TARGET = 92          # a round at or above this score with no governance fail ends the loop
FAIL_COST = 4        # score points one governance fail costs when rounds are ranked

CANVAS_HELP = (
    'Layout "canvas" (preferred here: every element sits where it is in the picture): slide {"layout": "canvas", '
    '"title": "<the slide title, also as a box>", "boxes": [...]}. A box is {"x", "y", "w", "h"} as fractions of the '
    'slide (0 to 1, from the top left) plus ONE of: "text" (a string; \\n breaks a line) with "size" (px on the '
    '1920x1080 slide, 8 to 400), "bold", "color" "#RRGGBB", "align" left|center|right, "role" title|header|body|label|kpi; '
    '"chart" {chart, categories, values | series, unit, title} (a native chart); "block" {any block: a table, bullets, '
    'kpis}; "image" {"src": "crop:x0,y0,x1,y1", "licence": "own"} (a photo, logo or icon cut from the picture: '
    'fractions of the picture); "shape" {kind rect|round|ellipse, fill, line, line_w, radius} for a filled box behind '
    'text; "table" {cols [relative widths], rows [{h, cells [{t, fill, color, size, bold, align, span [rows, cols], '
    'borders {t|r|b|l: [px, #RRGGBB]}}]}]} for a table in its own colours. A text box also takes "font" (the Office '
    'font it looks like). A chart takes "look" {gridlines, grid_color, y_min, y_max, number_format, markers, labels, '
    'legend top|bottom|left|right|none, gap, font_size} to look like the picture. '
    'Optional "backing" "#RRGGBB" puts a plain card under a box.')

RULES = (
    "Rules:\n"
    "- Copy every word on the slide as written, in its own place. Never summarise, translate or invent words.\n"
    "- A table is a table block: every row and every cell as written; cell values are strings.\n"
    "- A chart is a native chart block (column, hbar, stacked, line, area, combo, waterfall, donut, scatter). Read the "
    "categories and the values off the axis and the data labels; when a value has a label, use the label. "
    "Values you read are estimates: never round them to look exact, and add no series that is not drawn.\n"
    "- Pictures (photos, product shots, logos, icons) become image boxes with a crop of the picture. Never crop "
    "text, tables or charts: those must stay editable.\n"
    "- Shapes that only frame or colour an area: use a box \"backing\" colour, or leave them out.\n"
    "- Use the colours you see for text (#RRGGBB). Pick the style pack closest to the look.\n")


class FromImageError(RuntimeError):
    pass


# ------------------------------------------------------------------ the skill pack the model reads
def skill_text(full: bool = True) -> str:
    """The /skills deck pack as text for the prompt: director, field names, catalog, rules, output, example."""
    from .. import skills
    p = skills.pack("deck")
    parts = [f"# deck-engine skill pack {p['version']}", p["director"] if full else "",
             "## Field names", json.dumps(p["fields"], ensure_ascii=False, indent=0),
             "## Canvas layout", CANVAS_HELP,
             "## Catalog", json.dumps({k: p["catalog"][k] for k in ("layouts", "blocks", "charts", "diagrams")},
                                      ensure_ascii=False),
             "## Packs", ", ".join(x["name"] for x in p["catalog"]["packs"]),
             "## Checks", "\n".join(f"- {r['rule']}: {r['fix']}" for r in p["rules"][:14]),
             "## Output", p["output"], "## Example", json.dumps(p["example"], ensure_ascii=False)]
    return "\n\n".join(x for x in parts if x)


ENGINE_HELP = ("Use the engine's own layouts (auto, split, columns, panels, table, cover, section ...), not canvas: "
               "the engine places the blocks; keep every word, cell and point.")


def prompt(img: Path, pack_file: Path | None, prev_file: Path | None, feedback: list[str], inline_pack: str = "",
           layout: str = "canvas", local: str = "") -> str:
    lines = ["You rebuild ONE slide from a picture as an editable deck-engine slide: real text, native tables, native "
             "charts with their data points. The result becomes a PPTX someone will edit."]
    if local:
        lines += ["Local tools already read the picture (places, palette, charts, tables, alignment). Use this, then the picture:", local]
    if pack_file:
        lines += [f"1. Read the picture: {img}", f"2. Read the deck-engine skill pack (field names, layouts, chart kinds): {pack_file}"]
    else:
        lines += ["The picture is attached.", inline_pack]
    lines += [CANVAS_HELP + " Use the canvas layout: read each box's x, y, w, h off the picture (where the element's "
              "edges are), and its text size from the height of its letters." if layout == "canvas" else ENGINE_HELP, RULES,
              'Reply with one JSON object only, no fence: {"kind": "deck", "meta": {"title", "lang" zh|en}, '
              '"style": {"pack"}, "slides": [exactly one slide]}.']
    if feedback:
        if prev_file:
            lines.append(f"Your last spec is in {prev_file} (Read it). Fix these and keep everything that was right:")
        else:
            lines.append("Your last spec had these problems. Fix them and keep everything that was right:")
        lines += [f"- {f}" for f in feedback[:16]]
    return "\n".join(lines)


# ------------------------------------------------------------------ model runners
def claude_runner(model: str = "sonnet", timeout: int = 900):
    from . import kb_cards

    def ask(text: str, img: Path) -> str:
        return kb_cards.claude(text, model, timeout)
    ask.reads_files = True
    ask.label = f"claude-{model}"
    return ask


def see_runner(max_tokens: int = 16000):
    from . import model as M

    def ask(text: str, img: Path) -> str:
        return M.see(text, [data_uri(img)], max_tokens=max_tokens)[0]
    ask.reads_files = False
    ask.label = "see"
    return ask


def data_uri(img: Path, max_w: int = 1920) -> str:
    from PIL import Image
    im = Image.open(img).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def runner(via: str | None, model: str = "sonnet"):
    via = via or ("claude" if shutil.which("claude") else "see")
    if via == "claude":
        return claude_runner(model)
    if via == "see":
        return see_runner()
    raise FromImageError(f"--via {via}: claude or see")


# ------------------------------------------------------------------ the spec the model wrote
def parse(text: str) -> dict:
    from . import jsonfix
    try:
        obj = jsonfix.json_from(text)
    except Exception as e:  # noqa: BLE001
        raise FromImageError(f"not one JSON object: {str(e)[:160]}") from None
    if not isinstance(obj, dict):
        raise FromImageError("the reply is not a JSON object")
    return obj


def charts_of(slide: dict) -> list[dict]:
    """Every chart on a slide: chart blocks, canvas chart boxes and chart blocks inside boxes."""
    out = []
    for b in slide.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") == "chart":
            out.append(b)
    for bx in slide.get("boxes") or []:
        if not isinstance(bx, dict):
            continue
        if isinstance(bx.get("chart"), dict):
            out.append(bx["chart"])
        if isinstance(bx.get("block"), dict) and bx["block"].get("type") == "chart":
            out.append(bx["block"])
    return out


def tables_of(slide: dict) -> list[dict]:
    out = [b for b in slide.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "table"]
    out += [bx["block"] for bx in slide.get("boxes") or [] if isinstance(bx, dict) and isinstance(bx.get("block"), dict)
            and bx["block"].get("type") == "table"]
    out += [bx["table"] for bx in slide.get("boxes") or [] if isinstance(bx, dict) and isinstance(bx.get("table"), dict)]
    return out


def table_cells(t: dict) -> list[list[str]]:
    """The text of a table, row by row, from a table block or a styled canvas table (merged cells left out)."""
    if "columns" in t:
        keys = [c["key"] for c in t["columns"]]
        return [[c.get("label", "") for c in t["columns"]]] + [[str(r.get(k, "")) for k in keys] for r in t.get("rows") or []]
    return [[str(c.get("t", "")) for c in r.get("cells") or [] if not c.get("spanned")] for r in t.get("rows") or []]


def _image_slots(slide: dict) -> list[tuple[dict, str | None]]:
    out = [(b, None) for b in slide.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "image"]
    out += [(bx, "image") for bx in slide.get("boxes") or [] if isinstance(bx, dict) and isinstance(bx.get("image"), dict)]
    return out


def images_of(slide: dict) -> list[dict]:
    out = [b for b in slide.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "image"]
    out += [bx["image"] for bx in slide.get("boxes") or [] if isinstance(bx, dict) and isinstance(bx.get("image"), dict)]
    return out


def normalise(obj: dict, img: Path, parts: Path, base: Path, lang: str | None = None) -> tuple[dict, list[str]]:
    """One deck spec with one slide; crops cut from the picture; every chart marked as estimated."""
    notes = []
    if "slides" not in obj and ("layout" in obj or "blocks" in obj or "boxes" in obj):
        obj = {"kind": "deck", "slides": [obj]}
    slides = [s for s in obj.get("slides") or [] if isinstance(s, dict)]
    if not slides:
        raise FromImageError("the spec has no slide")
    if len(slides) > 1:
        notes.append(f"the model wrote {len(slides)} slides: the first is kept")
    slide = slides[0]
    meta = obj.get("meta") if isinstance(obj.get("meta"), dict) else {}
    meta = {**meta, "source": f"Read from a picture; chart values {ESTIMATED}"}
    if lang:
        meta["lang"] = lang
    style = obj.get("style") if isinstance(obj.get("style"), dict) else {}
    spec = {"kind": "deck", "meta": meta, "style": style or {"pack": "consult"}, "slides": [slide]}
    k = 0
    for holder, key in _image_slots(slide):
        im = holder[key] if key is not None else holder
        m = CROP.match(str(im.get("src") or ""))
        rel = None
        if m:
            k += 1
            rel = _crop(img, [float(v) for v in m.groups()], parts / f"crop-{k}.png")
        if rel is None:
            if not str(im.get("src") or "").startswith("data:image/"):
                im["_drop"] = True
                notes.append("an image that is not a crop of the picture was left out")
            continue
        im["src"] = rel.relative_to(base).as_posix()
        im["licence"] = "own"
    if isinstance(slide.get("blocks"), list):
        slide["blocks"] = [b for b in slide["blocks"] if not (isinstance(b, dict) and b.get("_drop"))]
    if isinstance(slide.get("boxes"), list):
        slide["boxes"] = [bx for bx in slide["boxes"] if not (isinstance(bx, dict) and isinstance(bx.get("image"), dict)
                                                               and bx["image"].get("_drop"))]
    charts = charts_of(slide)
    for c in charts:
        c.pop("estimated", None)
        c["note"] = ESTIMATED
    if charts:
        line = f"{len(charts)} chart(s): values {ESTIMATED}, not from data rows. Check them before you use them."
        sn = str(slide.get("notes") or "").strip()
        slide["notes"] = sn if line in sn else (sn + "\n" + line).strip()
    return spec, notes


def _crop(img: Path, box: list[float], dest: Path) -> Path | None:
    from PIL import Image
    im = Image.open(img).convert("RGB")
    x0, y0, x1, y1 = (max(0.0, min(1.0, v)) for v in box)
    if x1 - x0 < 0.01 or y1 - y0 < 0.01:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height))).save(dest)
    return dest


# ------------------------------------------------------------------ report pieces
def chart_report(spec: dict) -> list[dict]:
    out = []
    for c in charts_of(spec["slides"][0]):
        row = {"kind": c.get("chart"), "title": c.get("title", ""), "estimated": True}
        if c.get("points"):
            row["points"] = [{"label": p.get("label", ""), "x": p.get("x"), "y": p.get("y")} for p in c["points"]]
        else:
            row["categories"] = c.get("categories") or []
            row["series"] = c.get("series") or [{"name": c.get("name", ""), "values": c.get("values") or []}]
        out.append(row)
    return out


def governance(report: dict) -> list[str]:
    from .. import skills
    out = []
    for s in report.get("slides") or []:
        for x in s.get("issues") or []:
            if x.get("severity") == "fail":
                out.append(f"{x['rule']}: {x.get('msg', '')[:160]} Fix: {skills.FIX.get(x['rule'], '')}")
    return out


def score(img: Path, png: bytes) -> dict:
    """learn.compare of a page and a render at the same shape: the page is fitted (padded, never stretched) to the
    render's aspect, which is the page's own when the rebuild keeps the deck's slide size. pixels: 100 minus the
    share of pixels that differ (the gate uses this, not the coarse layout/palette score)."""
    from PIL import Image
    from .. import learn as L
    from .kb_canvas import fit_aspect, pixel_mismatch
    r = Image.open(io.BytesIO(png))
    out = L.compare(L.measure(fit_aspect(Image.open(img), r.size[1] / r.size[0])), L.measure(r))
    try:
        out["pixels"] = round(100 * (1 - pixel_mismatch(img, r)), 1)
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------ the loop
def convert(img, out, rounds: int = 3, ask=None, lang: str | None = None, log=None, layout: str = "canvas") -> dict:
    """Picture -> spec -> validate -> render -> compare, repaired for up to `rounds` rounds; the best round is
    written as OUT.pptx, OUT.json, OUT.png and OUT.report.json. Returns the report. Raises FromImageError when no
    round produced a slide that validates and renders (the report is still written)."""
    from .. import engine, schema
    img = Path(img).resolve()
    out = Path(out)
    if out.suffix.lower() in (".pptx", ".json", ".png"):
        out = out.with_suffix("")
    out.parent.mkdir(parents=True, exist_ok=True)
    base = out.parent.resolve()
    parts = base / (out.name + ".parts")
    log = log or (lambda *a: None)
    ask = ask or runner(None)
    from PIL import Image
    from .kb_canvas import pad169
    with Image.open(img) as im0:
        if abs(im0.width / im0.height - 16 / 9) >= 0.01:      # a 4:3 or portrait picture: letterboxed, never stretched
            parts.mkdir(parents=True, exist_ok=True)
            boxed = parts / "picture-16x9.png"
            pad169(im0).save(boxed)
            img = boxed
    reads = getattr(ask, "reads_files", False)
    pack_file = prev_file = None
    if reads:
        parts.mkdir(parents=True, exist_ok=True)
        pack_file = parts / "skill-pack.md"
        pack_file.write_text(skill_text(), encoding="utf-8")
    inline = "" if reads else skill_text(full=False)
    local = ""
    try:
        from . import same_see as V
        local = V.prompt_of(V.page(img.read_bytes()))
    except Exception:
        local = ""
    if reads and local:
        parts.mkdir(parents=True, exist_ok=True)
        locf = parts / "local-read.md"
        locf.write_text(local, encoding="utf-8")
        local = f"Also Read {locf} (local tools already read places, palette, charts, tables, alignment)."
    elif len(local) > 1800:
        local = local[:1800] + "\n..."
    history, best, feedback = [], None, []
    for r in range(1, max(1, rounds) + 1):
        row = {"round": r}
        t0 = time.time()
        try:
            text = ask(prompt(img, pack_file, prev_file if feedback else None, feedback, inline, layout, local), img)
            spec, notes = normalise(parse(text), img, parts, base, lang)
        except Exception as e:  # noqa: BLE001  (a failed call or a broken reply is one round; the next one tries again)
            row["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            history.append(row)
            log(f"round {r}: {row['error']}")
            feedback = [f"The last reply could not be used ({row['error'][:120]}). Reply with one JSON object only."]
            continue
        if reads:
            prev_file = parts / f"round-{r}.json"
            prev_file.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
        errs = schema.validate(spec)
        row["notes"] = notes
        if errs:
            row["schema_errors"] = errs[:12]
            history.append(row)
            log(f"round {r}: {len(errs)} schema error(s)")
            feedback = [f"schema: {e}" for e in errs[:12]]
            continue
        try:
            res = engine.render(spec, formats=("png", "pptx"), base_dir=base)
        except Exception as e:  # noqa: BLE001
            row["error"] = f"render {type(e).__name__}: {str(e)[:200]}"
            history.append(row)
            feedback = [f"The engine could not render the spec: {str(e)[:200]}"]
            continue
        rep = res["report"]
        png = res["files"]["slides/01.png"]
        cmp = score(img, png)
        from . import same_fidelity as SF
        try:
            fid = SF.score(img.read_bytes(), png)
        except Exception:
            fid = {"score": cmp["score"], "differences": cmp.get("differences") or [], "notes": []}
        fails = governance(rep)
        from PIL import Image
        from . import kb_canvas
        sl = spec["slides"][0]
        pos = kb_canvas.positions(img, Image.open(io.BytesIO(png)), sl.get("boxes") or []) \
            if sl.get("layout") == "canvas" else {"score": None, "moves": []}
        row.update(score=cmp["score"], fidelity=fid.get("score"), positions=pos["score"], parts=cmp["parts"],
                   differences=cmp["differences"], moves=pos["moves"], fails=len(fails), governance=fails[:8],
                   seconds=round(time.time() - t0, 1))
        history.append(row)
        log(f"round {r}: score {cmp['score']}, positions {pos['score']}, {len(fails)} governance fail(s)")
        rank = (cmp["score"] if pos["score"] is None else 0.6 * cmp["score"] + 0.4 * pos["score"]) - FAIL_COST * len(fails)
        if best is None or rank > best["rank"]:
            best = {"rank": rank, "round": r, "spec": spec, "files": res["files"], "report": rep, "score": cmp["score"],
                    "positions": pos["score"], "fails": len(fails)}
        if cmp["score"] >= TARGET and not fails and not pos["moves"]:
            break
        feedback = fails + [f"position: {m}" for m in pos["moves"]] + \
            [f"look against the picture: {d}" for d in cmp["differences"]] + \
            SF.repair_notes(fid) + \
            [f"similarity to the picture is {cmp['score']} of 100" + (f", box positions {pos['score']} of 100" if pos["score"] is not None else "")]
        if layout == "canvas" and sl.get("layout") != "canvas":
            feedback.insert(0, 'use layout "canvas" with boxes at the places read off the picture')
    report = {"image": img.name, "rounds": history, "via": getattr(ask, "label", "model"),
              "estimated": {"charts": ESTIMATED, "tables": "cells transcribed from the picture: check them",
                            "text": "words read from the picture: check names and numbers"}}
    if best is None:
        report["status"] = "failed"
        Path(str(out) + ".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        raise FromImageError(f"no round produced a slide that validates and renders ({len(history)} round(s))")
    spec = best["spec"]
    slide = spec["slides"][0]
    Path(str(out) + ".pptx").write_bytes(best["files"]["deck.pptx"])
    Path(str(out) + ".png").write_bytes(best["files"]["slides/01.png"])
    Path(str(out) + ".json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    report.update(status="ok", best_round=best["round"], score=best["score"], positions=best["positions"], fails=best["fails"],
                  charts=chart_report(spec), tables=len(tables_of(slide)), pictures=len(images_of(slide)),
                  pptx_fallbacks=best["report"].get("pptx_fallbacks") or [],
                  files={k: Path(str(out) + k).name for k in (".pptx", ".json", ".png", ".report.json")})
    Path(str(out) + ".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    report["spec"] = spec
    report["engine_report"] = best["report"]
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="from_image", description=__doc__.split("\n")[0])
    ap.add_argument("image")
    ap.add_argument("-o", "--out", required=True, help="output path without extension (OUT.pptx, OUT.json ...)")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--via", choices=["claude", "see"], default=None, help="default: claude when the CLI is on PATH")
    ap.add_argument("--model", default="sonnet", help="claude model (claude path)")
    ap.add_argument("--lang", choices=["zh", "en"], default=None)
    ap.add_argument("--layout", choices=["canvas", "engine"], default="canvas",
                    help="canvas: boxes at the places read off the picture (default); engine: the engine lays it out")
    a = ap.parse_args(argv)
    try:
        rep = convert(a.image, a.out, a.rounds, runner(a.via, a.model), a.lang,
                      log=lambda *x: print(time.strftime("%H:%M:%S"), *x, file=sys.stderr, flush=True), layout=a.layout)
    except FromImageError as e:
        print(json.dumps({"status": "failed", "error": str(e)}))
        return 1
    rep.pop("spec", None)
    print(json.dumps({k: rep[k] for k in ("status", "score", "positions", "best_round", "fails", "tables", "pictures", "files")}
                     | {"charts": [{"kind": c["kind"], "estimated": True} for c in rep["charts"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
