"""Two makers with a studio of their own, called from a talk: posters (media_engine) and proven workbooks (doc_studio/workbook).

The talk keeps the result like any other file. The item also lives in its own studio, so "edit" opens it there with everything
that was typed. Nothing here spends money: a poster made from a talk uses free pictures or the engine's own art; a paid key is
only ever used in the poster studio, where the price stands next to the button."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import same
from .brief import SAME

Err = same.SameError
ANALYSE = re.compile(r"分析|看板|统计|汇总|月报|对比|排名|趋势|同比|环比|透视|analy|summar|trend|compare|rank|dashboard|by (?:region|month|team|product)", re.I)
SAID = {"plan": "想好写哪些字", "picture": "找图", "type": "排字，核对每个字", "film": "做成会动的"}


# ------------------------------------------------------------------ workbooks: every figure from SQL, formula and SQL compared

def tables(p: dict) -> list[dict]:
    return [f for f in same._papers(p) if f["kind"] == "table"]


def fits_book(p: dict, b: dict) -> bool:
    """Data to calculate with, and nothing else to read, or words that ask for a calculation. A list of risks out of minutes stays with the writer."""
    t = tables(p)
    return b["make"] == "sheet" and b.get("way") != "same" and bool(t) and (len(t) == len([f for f in same._papers(p) if f["kind"] != "picture"]) or bool(ANALYSE.search(b.get("said") or b["request"])))


def _book(d: Path, p: dict, want: str) -> str:
    from doc_studio.workbook import router as R
    wid = R.new()["id"]
    to = R._dir(wid) / "files"
    to.mkdir(exist_ok=True)
    files = []
    for f in tables(p)[:R.MAX_FILES]:
        src = next(x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower())
        if src.suffix.lower() in R.S.EXT:
            shutil.copyfile(src, to / f"{f['id']}{src.suffix.lower()}")
            files.append({"id": f"{f['id']}{src.suffix.lower()}", "name": f["name"], "size": f["size"]})
    R._save(wid, files=files, prompt=want[:6000], title=re.split(r"[\n。.!?！？]", want.strip())[0][:60])
    return wid


def ask_book(d: Path, p: dict, b: dict, log) -> None:
    """Reads the tables now, so the plan card can ask what the files cannot tell. A table it cannot read leaves the card as it was."""
    from doc_studio.workbook import plan, router as R
    log("看数据表有哪些列")
    wid = _book(d, p, b["request"])
    try:
        seen = plan.look(R._files(wid), b["request"], lang=b["lang"], root=R._dir(wid), log=lambda t: None)
    except Exception as e:
        b["book_no"] = str(e)[:200]
        return
    R._save(wid, seen=seen, result=None, answers={})
    b["book"] = wid
    b["questions"] = [{"id": q["id"], "q": q["ask"], "options": q["options"], "default": q["default"], "why": q["why"]} for q in seen["questions"] if q.get("options")][:6]


def make_book(store: Path, d: Path, p: dict, b: dict, want: str, log, asked: bool) -> dict:
    from doc_studio.workbook import plan, resolve, router as R, store as S
    wid = b.get("book") if asked else ""
    try:
        if not wid or not (R._root() / wid / "project.json").is_file():
            wid = _book(d, p, want)
            log("看数据表有哪些列")
            R._save(wid, seen=plan.look(R._files(wid), want, lang=b["lang"], root=R._dir(wid), log=lambda t: None))
        seen = R._p(wid)["seen"]
        said = {q["q"]: a.get("a") for q in b.get("questions") or [] for a in b.get("answers") or [] if a.get("q") == q["q"]}
        answers = {q["id"]: said[q["ask"]] for q in seen["questions"] if said.get(q["ask"])}
        R._save(wid, answers=answers)
        log("排表，核对每个数")
        r = plan.build(seen, R._dir(wid) / "out", answers, log=lambda t: None)
    except (resolve.BookError, S.StoreError) as e:
        raise Err("；".join((getattr(e, "errors", None) or [str(e)])[:3])) from None
    pub = R._public(r)
    R._save(wid, result={**pub, "xlsx": r["xlsx"], "html": r["html"], "spec": r["spec"]})
    rep = {"ok": bool(r["ok"]), "sheets": r["sheets"], "formulas": r["formulas"], "proved": r["proved"], "charts": r["charts"], "recalculated": pub["recalculated"], "open": r.get("left_out") or [],
           "edit": f"/doc/workbook/#{wid}", "more": [{"name": "看板", "en": "Dashboard", "url": f"/api/workbook/projects/{wid}/out/html"}]}
    return {"xlsx": Path(r["xlsx"]).read_bytes(), "report": rep}


# ------------------------------------------------------------------ posters

def photo(d: Path, p: dict, ids: list[str] | None = None) -> bytes | None:
    """The newest picture somebody put into the talk."""
    q = next((q for q in reversed(p["pictures"]) if q["use"] and (ids is None or q["file"] in ids) and q["ext"].lower() in (".png", ".jpg", ".jpeg", ".webp")), None)
    return (d / "pictures" / f"{q['id']}{q['ext']}").read_bytes() if q else None


def poster_title(text: str) -> str:
    from media_engine import plan
    try:
        return plan.by_rules(text)["text"]["title"][:28]
    except plan.PlanError:
        return ""


def poster(store: Path, rd: Path, brief: str, lang: str, log, item: str = "", spec: dict | None = None, moving: bool = False, pic: bytes | None = None) -> dict:
    """Makes or changes a poster and puts what was made into the result's folder. -> {ext, report, previews, title}"""
    from media_engine import film, plan, plaza, work as W
    from .. import model
    stage = lambda k, s="", t="", *a: log(SAID.get(k, "做海报")) if s == "running" else None          # noqa: E731
    try:
        look = None
        if pic and not item and SAME.search(brief):       # "照着这张做": the look of that poster, none of its words, and it is not the picture on ours
            from media_engine import refer
            look, pic = refer.look(pic)["look"], None
        if not item:
            item = W.new(store, "poster", brief[:6000])["id"]
        if moving:
            W.make_motion(store, item, stage=stage)
        else:
            if pic:                     # the person's own photo comes before anything that is searched or drawn
                it = W.load(store, item)
                W._keep(store, it, pic, {"from": "upload", "licence": "own"}, spec or plan.by_rules(it["brief"], {"lang": lang}), judge=False)
            W.make_poster(store, item, want=look and {**look, "lang": lang} or {"lang": lang, "layout": "split" if pic else None}, spec=spec, stage=stage, keep_picture=bool(spec) and not pic, route="upload" if pic else "auto")
        it = W.load(store, item)
    except (W.MediaError, plan.PlanError, plaza.PlazaError, film.FilmError, model.ModelError) as e:
        raise Err(str(e)) from None
    v = it["versions"][-1]
    src = W.root(store) / item / v["folder"]
    ext = "mp4" if moving else "png"
    from PIL import Image
    if moving:
        shutil.copyfile(src / "motion.mp4", rd / "out.mp4")
        pic = src / "thumb.jpg"
    else:
        shutil.copyfile(src / "poster.png", rd / "out.png")
        pic = src / "poster.png"
    n = 0
    if pic.is_file():
        im = Image.open(pic).convert("RGB")
        im.thumbnail((1500, 1900))
        im.save(rd / "p01.jpg", "JPEG", quality=86)
        n = 1
    url = lambda f: f"/api/media/items/{item}/files/{v['folder']}/{f}?download=1"          # noqa: E731
    more = [] if moving else [{"name": {"pdf": "PDF（打印）", "pptx": "PowerPoint（能改字）"}[x], "en": {"pdf": "PDF (print)", "pptx": "PowerPoint (editable)"}[x], "url": url(f)} for f in v["files"] for x in [f.rsplit(".", 1)[-1]] if x in ("pdf", "pptx")]
    rep = v["report"]
    return {"ext": ext, "previews": n, "title": it["title"], "report": {"ok": rep["ok"], "score": rep.get("score"), "look_at": sum(c["severity"] in ("fail", "warn") for c in rep["checks"]), "drawn": not moving and not v.get("picked") and bool(plan.LAYOUTS[v["spec"]["layout"]]["pic"]), "item": item, "edit": f"/media/#/i/{item}", "more": more}}


def change_poster(store: Path, rd: Path, r: dict, text: str, log, pic: bytes | None = None) -> dict:
    """"标题改成 X", "换成蓝色", "手机尺寸", "做成会动的": by rules. Anything else is added to the words and planned again."""
    from media_engine import plan, work as W
    text = re.sub(r"^(?:第 ?1 ?页|Page 1)\s*[:：]\s*", "", text)
    item = r["report"]["item"]
    try:
        it = W.load(store, item)
        if re.search(r"会动|动起来|动态|视频|短片|moving|animate|video|clip", text, re.I):
            return poster(store, rd, "", it["spec"]["lang"], log, item, moving=True)
        if pic:
            spec, _ = plan.change(it["spec"], text)
            if not plan.LAYOUTS[spec["layout"]]["pic"]:
                spec["layout"] = "split"
            return poster(store, rd, "", spec["lang"], log, item, spec=spec, pic=pic)
        spec, did = plan.change(it["spec"], text)
    except (W.MediaError, plan.PlanError) as e:
        raise Err(str(e)) from None
    if did:
        return poster(store, rd, "", it["spec"]["lang"], log, item, spec=spec)
    from . import desk
    if not desk.ready():
        raise Err("没听懂要改哪里。可以这样说：标题改成「…」；时间改成周五 14:00；换成蓝色；手机尺寸；去掉副标题；做成会动的。也可以点「编辑」自己改")
    return poster(store, rd, it["brief"] + "\n" + text, it["spec"]["lang"], log)


