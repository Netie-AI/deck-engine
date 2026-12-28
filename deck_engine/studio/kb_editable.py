"""Every KB page as an editable asset: native text, tables and charts with their real points, not a picture.

    python -m deck_engine.studio.kb_editable run    --bundle /kb [--work DIR] [--src-root DIR] [--map FROM=TO]
                                                    [--images claude|see|off] [--rounds 3] [--limit N] [--budget S]
    python -m deck_engine.studio.kb_editable status --bundle /kb
    python -m deck_engine.studio.kb_editable loop   --bundle /kb ... [--sleep 3600]
    python -m deck_engine.studio.kb_editable get    --bundle /kb REF -o page.pptx

For a page whose original is a PPTX the slide is read again from the original (learn.read_pptx). With
--layout canvas (the default) every element stays where it was (kb_canvas): text boxes with their size, colour
and alignment, native charts and tables at their place, large pictures as picture boxes, the page's text-free
art behind them. With --layout engine the slide is rebuilt with learn.rebuild_slide in EXACT mode and the
engine lays it out. Both keep every word, every table cell as written, every chart series and point (combo
plots and empty points kept). Pictures point at the bundle's own _assets files. Pages done on the other
layout are done again. The spec is checked
(schema.validate), rendered once to PPTX and PNG (the PPTX is opened again to count its native charts and
tables), and scored against the page JPG (learn.compare). `fidelity` is the look (layout, palette, density,
bands; the engine restyles the page, so a page can score low with every word and point kept); `words` is the
share of the original's words kept; `positions` (canvas) is how well each box's content sits where the page
has it; points and cells are kept exactly. PDF pages go through from_image (source image):
the model reads the picture and its chart values are marked as estimated.

The original is found, in this order: <work>/pptx/<item>.named.pptx that kb_extract keeps (its slides are the
originals with slot names; --work, <bundle>-work or /work), then the path inventory.csv records (/src/... when
the hub store is mounted at /src as in the kb-extract worker) (with --map FROM=TO when the store is mounted
somewhere else), then any .pptx under --src-root whose sha256 is the item's. The blank decks in _decks are never
used: their words are gone and their chart numbers are fake.

Everything stays in the bundle: <bundle>/editable.sqlite (table editable) and <bundle>/_editable/<set>/<item>/
pNNN.pptx. Nothing from a bundle goes into git. Resumable: a done page is not done again; a failed page is tried
again up to 3 times. Studio family (law 3): the only model call is from_image's.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

from . import learn

PICTURE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
TRIES = 3
COLS = ("ref", "item", "kb_set", "n", "source", "status", "spec", "kinds", "charts", "tables", "pictures", "points",
        "fidelity", "words", "fails", "estimated", "notes", "pptx", "tries", "error", "at")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ database
def db(bundle: Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(bundle / "editable.sqlite"), timeout=60)
    c.execute("create table if not exists editable(ref text primary key, item text, kb_set text, n int, source text,"
              " status text, spec text, kinds text, charts int, tables int, pictures int, points int, fidelity real,"
              " words real, fails int, estimated int, notes text, pptx text, tries int default 0, error text, at text)")
    c.execute("create table if not exists src_sha(path text primary key, size int, mtime int, sha text)")
    have = {r[1] for r in c.execute("pragma table_info(editable)")}
    for col, typ in (("layout", "text"), ("positions", "real")):    # bundles made before the canvas layout
        if col not in have:
            c.execute(f"alter table editable add column {col} {typ}")
    return c


def pages(bundle: Path) -> list[dict]:
    k = sqlite3.connect(f"file:{bundle / 'kb.sqlite'}?mode=ro", uri=True)
    k.row_factory = sqlite3.Row
    rows = [dict(r) for r in k.execute(
        "select p.ref, p.item, p.kb_set, p.n, p.kind, p.page_jpg, p.blank_jpg, i.sha256, i.type from pages p"
        " left join items i on i.item = p.item order by p.item, p.n")]
    k.close()
    return rows


def todo(c: sqlite3.Connection, rows: list[dict], only: str = "", layout: str = "canvas") -> list[dict]:
    """Pages not done yet, failed fewer than TRIES times, or done on another layout (they are done again)."""
    have = {r[0]: (r[1], r[2] or 0) for r in c.execute(
        "select ref, case when status = 'done' and coalesce(layout, 'engine') != ? then 'relayout' else status end, tries"
        " from editable", (layout,))}
    out = []
    for r in rows:
        kind = "pptx" if r["kind"] == "pptx" else "image"
        if only and only != kind:
            continue
        st, tries = have.get(r["ref"], (None, 0))
        if st in (None, "spec", "no_source", "no_model", "relayout") or (st == "error" and tries < TRIES):
            out.append(r)
    return out


def save(c: sqlite3.Connection, ref: str, **v):
    v["ref"] = ref
    v["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    for k in ("spec", "kinds", "notes"):
        if k in v and not isinstance(v[k], str) and v[k] is not None:
            v[k] = json.dumps(v[k], ensure_ascii=False)
    keys = list(v)
    c.execute(f"insert into editable({', '.join(keys)}) values({', '.join('?' * len(keys))})"
              f" on conflict(ref) do update set {', '.join(f'{k}=excluded.{k}' for k in keys if k != 'ref')}",
              [v[k] for k in keys])
    c.commit()


# ------------------------------------------------------------------ where the original PPTX is
class Sources:
    def __init__(self, bundle: Path, c: sqlite3.Connection, work: list[Path], roots: list[Path], maps: list[tuple[str, str]]):
        self.bundle, self.c, self.roots, self.maps = bundle, c, roots, maps
        self.work = [w for w in work + [bundle.parent / (bundle.name + "-work"), Path("/work")] if w and w.is_dir()]
        if os.environ.get("KB_EXTRACT_WORK"):
            self.work.append(Path(os.environ["KB_EXTRACT_WORK"]))
        self.inv: dict[str, list[str]] = {}
        f = bundle / "inventory.csv"
        if f.exists():
            with f.open(encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    self.inv.setdefault(r.get("sha256", ""), []).append(r.get("path", ""))
        self._by_sha: dict[str, Path] | None = None

    def sha(self, p: Path) -> str:
        from .kb_extract import file_sha
        st = p.stat()
        row = self.c.execute("select size, mtime, sha from src_sha where path = ?", (str(p),)).fetchone()
        if row and row[0] == st.st_size and row[1] == int(st.st_mtime):
            return row[2]
        h = file_sha(p)
        self.c.execute("insert or replace into src_sha values(?,?,?,?)", (str(p), st.st_size, int(st.st_mtime), h))
        self.c.commit()
        return h

    def find(self, item: str, sha: str | None) -> tuple[Path | None, str]:
        for w in self.work:
            for p in (w / "pptx" / f"{item}.named.pptx", w / f"{item}.named.pptx"):
                if p.is_file():
                    return p, "work"
        for where in self.inv.get(sha or "", []):
            inner = None
            if "!" in where:
                where, inner = where.split("!", 1)
            cands = [where] + [to + where[len(fr):] for fr, to in self.maps if where.startswith(fr)]
            for cand in cands:
                p = Path(cand)
                if inner:
                    hits = [q for w in self.work for q in w.glob(f"zip-*/{inner}")]
                    p = hits[0] if hits else Path("/nonexistent")
                if p.is_file() and self.sha(p) == sha:
                    return p, "inventory"
        if self.roots and sha:
            if self._by_sha is None:
                self._by_sha = {}
                for root in self.roots:
                    for p in root.rglob("*"):
                        if p.suffix.lower() in (".pptx", ".pptm") and p.is_file() and not p.name.startswith("~$"):
                            self._by_sha.setdefault(self.sha(p), p)
            if sha in self._by_sha:
                return self._by_sha[sha], "src-root"
        return None, ""


# ------------------------------------------------------------------ one PPTX page
def count(spec_slide: dict) -> dict:
    from .from_image import charts_of, images_of, tables_of
    blocks = [b for b in spec_slide.get("blocks") or [] if isinstance(b, dict)]
    charts = charts_of(spec_slide)
    points = 0
    for ch in charts:
        if ch.get("points"):
            points += len(ch["points"])
        else:
            points += sum(len(s.get("values") or []) for s in ch.get("series") or []) + len(ch.get("values") or [])
    kinds = {b.get("type") for b in blocks}
    for bx in spec_slide.get("boxes") or []:
        if isinstance(bx, dict):
            kinds.add("chart" if bx.get("chart") else "image" if bx.get("image") else "table" if bx.get("table") else
                      "shape" if bx.get("shape") else (bx["block"].get("type") if isinstance(bx.get("block"), dict) else "text"))
    kinds = sorted(k for k in kinds if k)
    return {"kinds": kinds or [spec_slide.get("layout", "")], "charts": len(charts), "tables": len(tables_of(spec_slide)),
            "pictures": len(images_of(spec_slide)), "points": points}


def words_kept(slide: dict, spec_slide: dict) -> float:
    ow = Counter(w.lower() for e in slide["elements"] if not learn.chrome(e) for w in learn.WORD.findall(e.get("text", "")))
    gw = Counter(w.lower() for w in learn.WORD.findall(learn._spec_text(spec_slide)))
    return round(100 * sum(min(n, gw[w]) for w, n in ow.items()) / sum(ow.values()), 1) if ow else 100.0


class Deck:
    """One original PPTX read once, its pages rebuilt one by one."""

    def __init__(self, path: Path, bundle: Path, assets: dict[str, str], layout: str = "canvas"):
        self.path, self.bundle, self.assets = path, bundle, assets
        self.deck = learn.read_pptx(path, page=layout == "canvas")     # canvas: the deck's own page size
        accent = learn.title_colour(self.deck)
        self.style = {"pack": learn.pick_pack(self.deck["lang"], accent), "density": "dense"}
        if accent:
            self.style["accent"] = accent

    def picture(self, e: dict) -> str | None:
        from .kb_extract import sha
        rel = self.assets.get(sha(e["blob"])[:16])
        return rel if rel and Path(rel).suffix.lower() in PICTURE_EXT else None

    def blank(self, n: int, bundle_blank: Path | None) -> Path | None:
        """The page's text-free art: kb_extract's blank, else the hub's <stem>.tpl/pNNN.blank.jpg beside the original."""
        for p in (bundle_blank, self.path.parent / f"{self.path.stem}.tpl" / f"p{n:03d}.blank.jpg"):
            if p and p.is_file():
                return p
        return None

    def spec(self, n: int, page_jpg: Path | None, crops: Path, layout: str = "canvas",
             blank: Path | None = None) -> tuple[dict, dict, list[str]]:
        slides = self.deck["slides"]
        if not 1 <= n <= len(slides):
            raise IndexError(f"slide {n} not in the original ({len(slides)} slides)")
        slide = slides[n - 1]
        if layout == "canvas":
            from . import kb_canvas
            sl, notes = kb_canvas.slide(slide, page_jpg, self.blank(n, blank), crops / f"p{n:03d}", self.bundle,
                                        self.picture, self.deck.get("theme"), self.deck.get("theme_fonts"),
                                        page_h=self.deck["page"][1])
            spec = {"kind": "deck", "meta": {"title": (slide["title"] or "")[:120], "lang": self.deck["lang"]},
                    "style": dict(self.style), "slides": [sl]}
            sw, sh = self.deck["size"]
            spec["meta"]["slide_size"] = {"w": int(sw), "h": int(sh)}
            return spec, slide, notes
        arche = learn.archetype(slide, n - 1, len(slides))

        def crop(box):
            if not page_jpg or not page_jpg.is_file():
                return None
            from PIL import Image
            im = Image.open(page_jpg).convert("RGB")
            k = im.width / learn.W
            x0, y0 = max(0, int((box[0] - 12) * k)), max(0, int((box[1] - 12) * k))
            x1, y1 = min(im.width, int((box[0] + box[2] + 12) * k)), min(im.height, int((box[1] + box[3] + 12) * k))
            if x1 - x0 < 40 or y1 - y0 < 40:
                return None
            crops.mkdir(parents=True, exist_ok=True)
            f = crops / f"p{n:03d}-drawing.png"
            im.crop((x0, y0, x1, y1)).save(f)
            return f.relative_to(self.bundle).as_posix()
        sl, notes = learn.rebuild_slide(slide, arche, crop, lim=learn.EXACT, picture=self.picture)
        big = [e for e in slide["elements"] if e["kind"] == "picture" and e.get("blob")
               and e["box"][2] * e["box"][3] / (learn.W * learn.HGT) >= learn.MIN_PICTURE]
        kept = sum(1 for b in sl.get("blocks") or [] if b.get("type") == "image")
        if len(big) > kept and arche != "drawing":
            notes.append(f"{len(big) - kept} picture(s) not carried (EMF/WMF or not in _assets)")
        spec = {"kind": "deck", "meta": {"title": (slide["title"] or "")[:120], "lang": self.deck["lang"]},
                "style": dict(self.style), "slides": [sl]}
        return spec, slide, notes + [f"archetype {arche}"]


def _fallback_charts(spec: dict, errs: list[str], notes: list[str]) -> dict:
    """A chart kind the engine refuses for these data (a radar of 2 axes, a scatter of 60 points) becomes a line or
    column chart over the same points: the data stays, the look changes."""
    from .from_image import charts_of
    if not any(".chart" in e or "series[" in e or ".points" in e for e in errs):
        return spec
    for ch in charts_of(spec["slides"][0]):
        if ch.get("points"):
            pts = ch.pop("points")
            ch.update(chart="line", categories=[str(p["x"]) for p in pts], values=[p["y"] for p in pts])
            notes.append("a scatter chart is drawn as a line over its x values")
        elif ch.get("chart") not in ("column", "line", "combo"):
            notes.append(f"a {ch.get('chart')} chart is drawn as a column chart")
            ch["chart"] = "column"
    return spec


def render_check(spec: dict, bundle: Path) -> dict:
    """Render once to PPTX and PNG; open the PPTX again and count its native charts, tables and pictures."""
    from pptx import Presentation
    from .. import engine
    res = engine.render(spec, formats=("png", "pptx"), base_dir=bundle)
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    charts = tables = pics = 0
    points = []
    for sh in _shapes(prs.slides[0].shapes):
        if getattr(sh, "has_chart", False) and sh.has_chart:
            charts += 1
            points.append([[v for v in s.values] for p in sh.chart.plots for s in p.series])
        elif getattr(sh, "has_table", False) and sh.has_table:
            tables += 1
        elif sh.shape_type == 13:
            pics += 1
    rep = res["report"]
    return {"pptx": res["files"]["deck.pptx"], "png": res["files"]["slides/01.png"], "charts": charts, "tables": tables,
            "pictures": pics, "points": points, "fails": int(rep.get("fails") or 0),
            "fallbacks": rep.get("pptx_fallbacks") or [], "report": rep}


def _shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6 and hasattr(sh, "shapes"):
            yield from _shapes(sh.shapes)
        else:
            yield sh


def fidelity(page_jpg: Path | None, png: bytes) -> float | None:
    if not page_jpg or not page_jpg.is_file():
        return None
    from .from_image import score
    return score(page_jpg, png)["score"]


def out_path(bundle: Path, r: dict) -> Path:
    return bundle / "_editable" / (r["kb_set"] or "set") / r["item"] / f"p{int(r['n']):03d}.pptx"


def do_pptx(bundle: Path, r: dict, deck: Deck, render: bool, layout: str = "canvas") -> dict:
    jpg = bundle / r["page_jpg"] if r.get("page_jpg") else None
    blank = bundle / r["blank_jpg"] if r.get("blank_jpg") else None
    dest = out_path(bundle, r)
    spec, slide, notes = deck.spec(int(r["n"]), jpg, dest.parent / "crops", layout, blank)
    from .. import schema
    errs = schema.validate(spec)
    if errs:
        spec = _fallback_charts(spec, errs, notes)
        errs = schema.validate(spec)
        if errs:
            raise ValueError("schema: " + "; ".join(errs[:4]))
    c = count(spec["slides"][0])
    row = {"source": "pptx", "layout": layout, "spec": spec, **c, "words": words_kept(slide, spec["slides"][0]), "estimated": 0,
           "notes": notes, "status": "spec", "error": None}
    if render:
        chk = render_check(spec, bundle)
        if chk["charts"] < c["charts"] or chk["tables"] < c["tables"]:
            notes.append(f"PPTX has {chk['charts']} native chart(s) and {chk['tables']} table(s) of {c['charts']} and {c['tables']}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(chk["pptx"])
        sl0 = spec["slides"][0]
        from PIL import Image
        from . import kb_canvas
        png_im = Image.open(io.BytesIO(chk["png"]))
        pos = None
        if layout == "canvas" and jpg and jpg.is_file():
            pos = kb_canvas.positions(jpg, png_im, sl0.get("boxes") or [])["score"]
        cleaned = bundle / sl0["image"]["src"] if isinstance(sl0.get("image"), dict) and sl0["image"].get("src") else None
        why = kb_canvas.gate(jpg, png_im, sl0.get("boxes") or [], chk.get("report"), blank, cleaned)
        status = "rejected" if why else "done"
        if why:
            notes = list(notes) + [f"rejected: {r}" for r in why]
        row.update(status=status, fails=chk["fails"], fidelity=fidelity(jpg, chk["png"]),
                   pptx=dest.relative_to(bundle).as_posix(), error="; ".join(why) if why else None)
        if pos is not None:
            row["positions"] = pos
    return row


def do_image(bundle: Path, r: dict, ask, rounds: int, layout: str = "canvas") -> dict:
    from . import from_image
    jpg = bundle / r["page_jpg"] if r.get("page_jpg") else None
    if not jpg or not jpg.is_file():
        raise FileNotFoundError("no page picture for this page")
    dest = out_path(bundle, r)
    rep = from_image.convert(jpg, dest.with_suffix(""), rounds, ask, layout=layout)
    spec = rep["spec"]
    for im in from_image.images_of(spec["slides"][0]):      # crops are written next to the page: name them from the bundle, as every KB spec does
        f = dest.parent / str(im.get("src") or "")
        if im.get("src") and not str(im["src"]).startswith("data:") and f.is_file():
            im["src"] = f.resolve().relative_to(bundle.resolve()).as_posix()
    c = count(spec["slides"][0])
    notes = [n for x in rep["rounds"] for n in x.get("notes") or []] + [f"best of {len(rep['rounds'])} round(s): {rep['best_round']}"]
    from PIL import Image
    from . import kb_canvas
    png_path = dest.with_suffix(".png")
    png_im = Image.open(png_path) if png_path.is_file() else None
    why = kb_canvas.gate(jpg, png_im, spec["slides"][0].get("boxes") or [],
                         rep.get("engine_report"), None, None) if png_im else []
    status = "rejected" if why else "done"
    if why:
        notes = notes + [f"rejected: {r}" for r in why]
    return {"source": "image", "spec": spec, **c, "words": None, "estimated": 1 if c["charts"] or c["tables"] else 0,
            "notes": notes, "status": status, "error": "; ".join(why) if why else None, "fails": rep["fails"],
            "fidelity": rep["score"], "pptx": dest.relative_to(bundle).as_posix(), "layout": layout,
            "positions": rep.get("positions")}


def image_runner(images: str, model: str):
    """The model for picture pages. KB pages are company content: Claude per the owner's 15 Dec 2026 decision
    (kb_cards), or the studio's vision model only when it is the intranet provider (docs/LANES.md)."""
    if images == "off":
        return None
    from . import from_image
    if images == "auto":
        images = "claude" if shutil.which("claude") else "off"
        if images == "off":
            return None
    if images == "see":
        from . import provider
        base = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or "").strip()
        own_claude = (provider.which() == "shim" or os.environ.get("KB_LOCAL_MODEL") == "1") and re.match(r"http://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", base)
        # the cli shim on this machine is the same `claude` command the owner's decision names, only over HTTP;
        # KB_LOCAL_MODEL=1 is set by the company server's installer, whose model runs on that machine and sends nothing out
        if provider.destination() != "ascend" and not own_claude:
            raise SystemExit(f"--images see sends KB pages to {provider.destination()}: only ascend may read company content")
    return from_image.runner(images, model)


# ------------------------------------------------------------------ the run
def assets_index(bundle: Path) -> dict[str, str]:
    d = bundle / "_assets"
    return {f.stem: f.relative_to(bundle).as_posix() for f in d.glob("*.*")} if d.is_dir() else {}


def picture_pages(bundle: Path, c: sqlite3.Connection, ask, rounds: int = 3, workers: int = 3, min_quality: int = 3, limit: int = 0,
                  budget: float = 0, skip: tuple = ("screenshot",), layout: str = "canvas") -> dict:
    """The good picture and PDF pages (by their card's quality, best first) turned into native slides, several at a time."""
    import concurrent.futures as cf
    t0 = time.time()
    k = sqlite3.connect(f"file:{bundle / 'cards.sqlite'}?mode=ro", uri=True)
    q = {i.split("/", 1)[1] if i.startswith("local/") else i: (n or 0, kind) for i, n, kind in k.execute("select id, quality, kind from cards where level = 'page'")}
    k.close()
    card = lambda r: q.get(r["ref"], q.get(r["ref"].split("/", 1)[-1], (0, "")))
    rows = [r for r in todo(c, pages(bundle), "image", layout) if card(r)[0] >= min_quality and card(r)[1] not in skip]
    rows = sorted(rows, key=lambda r: (-card(r)[0], r["ref"]))[:limit or None]
    done = Counter()

    def one(r):
        if budget and time.time() - t0 > budget:
            return r, None, None
        try:
            return r, do_image(bundle, r, ask, rounds, layout), None
        except Exception as e:  # noqa: BLE001  (one page never stops the run)
            return r, None, f"{type(e).__name__}: {str(e)[:300]}"
    with cf.ThreadPoolExecutor(max(1, workers)) as ex:
        for f in cf.as_completed([ex.submit(one, r) for r in rows]):
            r, row, err = f.result()
            if row is None and err is None:
                done["stopped_budget"] += 1
                continue
            base = {"item": r["item"], "kb_set": r["kb_set"], "n": r["n"]}
            if err:
                tries = (c.execute("select tries from editable where ref=?", (r["ref"],)).fetchone() or [0])[0] or 0
                save(c, r["ref"], **base, source="image", status="error", tries=tries + 1, error=err)
            else:
                save(c, r["ref"], **base, **row)
            done["error" if err else row["status"]] += 1
            log(f"{r['ref']}: " + (f"error {err[:160]}" if err else f"picture done, charts {row['charts']} tables {row['tables']} fidelity {row.get('fidelity')}"))
    return {"todo": len(rows), **done, "seconds": round(time.time() - t0)}


def run(bundle: Path, work: list[Path] | None = None, roots: list[Path] | None = None, maps=None, images: str = "auto",
        model: str = "sonnet", rounds: int = 3, limit: int = 0, budget: float = 0, render: bool = True,
        only: str = "", image_fallback: bool = False, layout: str = "canvas") -> dict:
    t0 = time.time()
    c = db(bundle)
    rows = todo(c, pages(bundle), only, layout)[:limit or None]
    src = Sources(bundle, c, work or [], roots or [], maps or [])
    ask = image_runner(images, model)
    assets = assets_index(bundle)
    done = Counter()
    deck, deck_item = None, None
    for r in rows:
        if budget and time.time() - t0 > budget:
            done["stopped_budget"] += 1
            break
        ref = r["ref"]
        base = {"item": r["item"], "kb_set": r["kb_set"], "n": r["n"]}
        tries = (c.execute("select tries from editable where ref=?", (ref,)).fetchone() or [0])[0] or 0
        try:
            row = None
            if r["kind"] == "pptx":
                if deck_item != r["item"]:
                    deck, deck_item = None, r["item"]
                    p, how = src.find(r["item"], r.get("sha256"))
                    if p:
                        deck = Deck(p, bundle, assets, layout)
                        log(f"{r['item']}: original from {how}")
                if deck is not None:
                    row = do_pptx(bundle, r, deck, render, layout)
                elif not (image_fallback and ask):
                    save(c, ref, **base, source="pptx", status="no_source",
                         error="original PPTX not found: pass --work (kb_extract work folder), --src-root or --map")
                    done["no_source"] += 1
                    continue
            if row is None:
                if ask is None:
                    save(c, ref, **base, source="image", status="no_model",
                         error="picture page: needs --images claude (or see with the ascend provider)")
                    done["no_model"] += 1
                    continue
                if not render:
                    continue
                row = do_image(bundle, r, ask, rounds, layout)
            save(c, ref, **base, **row)
            done[row["status"]] += 1
            log(f"{ref}: {row['source']} {row['status']} charts {row['charts']} tables {row['tables']} fidelity {row.get('fidelity')}")
        except Exception as e:  # noqa: BLE001  (one page never stops the loop)
            save(c, ref, **base, source="pptx" if r["kind"] == "pptx" else "image", status="error", tries=tries + 1,
                 error=f"{type(e).__name__}: {str(e)[:300]}")
            done["error"] += 1
            log(f"{ref}: error {type(e).__name__}: {str(e)[:160]}")
    out = {"todo": len(rows), **done, "seconds": round(time.time() - t0)}
    (bundle / "editable-status.json").write_text(json.dumps({**out, **status_of(c)}, indent=1), encoding="utf-8")
    c.close()
    return out


def status_of(c: sqlite3.Connection) -> dict:
    q = lambda s: c.execute(s).fetchall()  # noqa: E731
    return {"by_status": dict(q("select status, count(*) from editable group by status")),
            "by_source": dict(q("select source, count(*) from editable where status='done' group by source")),
            "charts": q("select coalesce(sum(charts),0) from editable where status='done'")[0][0],
            "points": q("select coalesce(sum(points),0) from editable where status='done'")[0][0],
            "tables": q("select coalesce(sum(tables),0) from editable where status='done'")[0][0],
            "estimated_pages": q("select count(*) from editable where estimated=1")[0][0],
            "fidelity_avg": q("select round(avg(fidelity),1) from editable where fidelity is not null")[0][0],
            "positions_avg": q("select round(avg(positions),1) from editable where positions is not null")[0][0],
            "by_layout": dict(q("select coalesce(layout, 'engine'), count(*) from editable where status='done' group by 1")),
            "words_kept_avg": q("select round(avg(words),1) from editable where words is not null")[0][0],
            "errors": [e for e, in q("select distinct substr(error,1,120) from editable where status='error' limit 5")]}


def get(bundle: Path, ref: str, dest: Path) -> Path:
    """Render one page's editable spec to a PPTX (after an edit of the spec, or to take a copy)."""
    c = db(bundle)
    row = c.execute("select spec from editable where ref=? and spec is not null", (ref,)).fetchone()
    if not row:
        raise SystemExit(f"{ref}: no editable spec yet")
    from .. import engine
    res = engine.render(json.loads(row[0]), formats=("pptx",), base_dir=bundle)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(res["files"]["deck.pptx"])
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb_editable", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["run", "pictures", "status", "loop", "get"])
    ap.add_argument("ref", nargs="?")
    ap.add_argument("--bundle", default=os.environ.get("KB_BUNDLE", "/kb"))
    ap.add_argument("--work", action="append", default=[], help="kb_extract work folder (holds pptx/<item>.named.pptx)")
    ap.add_argument("--src-root", action="append", default=[], help="folder of original decks, matched by sha256")
    ap.add_argument("--map", action="append", default=[], help="FROM=TO: inventory.csv paths start FROM here, TO in this container")
    ap.add_argument("--images", choices=["auto", "claude", "see", "off"], default="auto")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget", type=float, default=0, help="seconds, then stop cleanly")
    ap.add_argument("--only", choices=["", "pptx", "image"], default="")
    ap.add_argument("--image-fallback", action="store_true", help="a PPTX page whose original is missing goes through from_image")
    ap.add_argument("--no-render", action="store_true", help="specs only (no Chrome here); a later run renders them")
    ap.add_argument("--layout", choices=["canvas", "engine"], default="canvas",
                    help="canvas: every element at its original place (default); engine: the engine's own layout")
    ap.add_argument("--sleep", type=float, default=3600)
    ap.add_argument("--workers", type=int, default=3, help="pictures: pages at a time")
    ap.add_argument("--min-quality", type=int, default=3, help="pictures: lowest card quality worth rebuilding")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    b = Path(a.bundle)
    kw = dict(work=[Path(w) for w in a.work], roots=[Path(s) for s in a.src_root],
              maps=[tuple(m.split("=", 1)) for m in a.map if "=" in m], images=a.images, model=a.model, rounds=a.rounds,
              limit=a.limit, budget=a.budget, render=not a.no_render, only=a.only, image_fallback=a.image_fallback,
              layout=a.layout)
    if a.cmd == "run":
        print(json.dumps(run(b, **kw)))
    elif a.cmd == "pictures":
        print(json.dumps(picture_pages(b, db(b), image_runner(a.images, a.model), a.rounds, a.workers, a.min_quality, a.limit, a.budget, layout=a.layout)))
    elif a.cmd == "status":
        print(json.dumps(status_of(db(b)), ensure_ascii=False, indent=1))
    elif a.cmd == "get":
        if not a.ref or not a.out:
            ap.error("get needs REF and -o OUT.pptx")
        print(get(b, a.ref, Path(a.out)))
    else:
        while True:
            try:
                print(json.dumps(run(b, **kw)), flush=True)
            except Exception as e:  # noqa: BLE001  (one bad round never stops the service)
                log(f"round failed: {type(e).__name__}: {e}")
            time.sleep(a.sleep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
