"""Three makers with a studio of their own, called from a talk: posters (media_engine), films (vid_engine) and proven workbooks
(doc_studio/workbook).

The talk keeps the result like any other file. The item also lives in its own studio, so "edit" opens it there with everything
that was typed. Nothing here spends money: a poster made from a talk uses free pictures or the engine's own art; a paid key is
only ever used in the poster studio, where the price stands next to the button."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import provider, same
from . import brief as B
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
    from ..learnkit import variety
    try:
        t = plan.by_rules(text)["text"]["title"][:28]
    except plan.PlanError:
        t = ""
    if variety.style_only(t) or not variety.drop_style(t):
        return variety.poster_title(text)
    return variety.drop_style(t)[:28]


def poster_words(text: str) -> str:
    """What was typed, or "" when it is only the order ("做个海报"): then the card asks for the words."""
    from media_engine import plan
    return "" if "\n" not in text.strip() and not plan.POSTER.sub("", plan.SIZE_WORD.sub("", plan.ASK.sub("", text.strip(" 。.！!")))).strip(" ，,：:的") else text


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
            from ..learnkit import variety
            want = look and {**look, "lang": lang} or {"lang": lang, "layout": "split" if pic else None}
            want = variety.poster_want(brief, want)
            route = "upload" if pic else want.get("route") or "auto"
            if pic:                     # the person's own photo comes before anything that is searched or drawn
                it = W.load(store, item)
                W._keep(store, it, pic, {"from": "upload", "licence": "own"}, spec or plan.by_rules(it["brief"], {"lang": lang}), judge=False)
            try:
                W.make_poster(store, item, want=want, spec=spec, stage=stage, keep_picture=bool(spec) and not pic, route=route)
            except (W.MediaError, plaza.PlazaError):
                if route == "generate":
                    W.make_poster(store, item, want=want, spec=spec, stage=stage, keep_picture=bool(spec) and not pic, route="own")
                else:
                    raise
        it = W.load(store, item)
    except (W.MediaError, plan.PlanError, plaza.PlazaError, film.FilmError, model.ModelError) as e:
        raise Err(provider.words(e)) from None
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


# ------------------------------------------------------------------ films: one line is one shot

FILM_SAID = {"write": "分镜头", "render": "出画面、声音和字幕"}
LOOKS = (("light", r"浅色|亮色|白底|light"), ("dark", r"深色|暗色|黑底|dark"), ("warm", r"暖色|温暖|warm"), ("bold", r"醒目|大胆|bold"))
TUNES = (("none", r"(?:不要|去掉|没有)音乐|静音|no music"), ("warm-piano", r"钢琴|piano"), ("upbeat-pluck", r"欢快|轻快|upbeat"), ("clean-pulse", r"节奏|科技|pulse"), ("calm-ambient", r"安静|舒缓|calm"))
SIZES = (("9:16", r"竖版|竖屏|手机|9\s*[:：]\s*16|vertical|phone"), ("4:5", r"4\s*[:：]\s*5|朋友圈"), ("16:9", r"横版|横屏|16\s*[:：]\s*9|wide"))


def film_lines(text: str) -> list[str]:
    """The shots in what was typed: the asking words are taken off, every line is a shot."""
    from vid_engine import plain
    text = re.sub(r"^\s*(?:宣传片|短视频|小视频|视频|短片|film|video)\s*[:：]\s*", "", text, flags=re.I)
    text = re.sub(r"[，,;；\s]*(?:做成|as)\s*(?:一?[个条段]|an?)?\s*(?:短片|短视频|视频|宣传片|film|video)[。.]?\s*$", "", text, flags=re.I)
    one = text.strip().rstrip("。.!！：: ")
    if "\n" not in one and not plain.KIND.sub("", plain.ABOUT.sub("", plain.ASK.sub("", one, count=1), count=1).strip()).strip(" 的").removesuffix("宣传"):
        return []                       # "做个短片": the order alone, no words for the screen yet
    try:
        return [x["show"] + (f" | {x['say']}" if x["say"] and x["say"] != x["show"] else "") for x in plain.read(text)["shots"]]
    except plain.PlainError:
        return []


def film(rd: Path, script: str, log, pid: str = "", papers: str = "", aspect: str | None = None, look: str = "light", music: str = "calm-ambient", write: bool = False) -> dict:
    """A film of the person's own lines. Captions and free music; a voice is added on the film page, where its price stands."""
    from vid_engine import plain, router as F, spec as fs
    from .. import app as deck, model

    def stage(k, s="", detail="", *a):
        n = re.search(r"(\d+) of (\d+)", str(detail))
        if s == "running":
            log(f"取短片工具 {n[1]} / {n[2]} MB" if n and "MB" in detail else f"画第 {n[1]} / {n[2]} 帧" if n else FILM_SAID.get(k, "做短片"))
    text = script.strip() + (f"\n\n{papers}" if write and papers else "")
    try:
        if not write:
            plain.build(plain.read(text), aspect=aspect, look=look)
        pid = pid or F.create_project()["id"]
        vid = F._do_script(stage, pid, F.ScriptReq(brief=text[:8000], aspect=aspect, look=look, music=music, write=write))["version"]
    except (plain.PlainError, fs.SpecError, model.ModelError, F.render_mod.QualityError) as e:
        raise Err(provider.words(e)) from None
    vd = F._pdir(pid) / "versions" / vid
    if not (vd / "film.mp4").is_file():
        raise Err("这台电脑没有短片工具（ffmpeg），也没取到，所以出不了 MP4。分镜和动态预览已经放在「海报和视频」的「短片」里")
    shutil.copyfile(vd / "film.mp4", rd / "out.mp4")
    v = F._version_summary(pid, vid)
    from PIL import Image
    n = 0
    for sc in v["spec"]["scenes"]:
        f = vd / "thumbs" / f"{sc['id']}.jpg"
        if f.is_file():
            n += 1
            Image.open(f).convert("RGB").save(rd / f"p{n:02d}.jpg", "JPEG", quality=86)
    kept = [f"{s['headline']} | {s['vo_line']}" if s.get("vo_line") and s.get("vo_line") != s.get("headline") else s.get("headline") or s.get("vo_line") or "" for s in v["spec"]["scenes"]]
    return {"previews": n, "title": v["spec"]["meta"]["title"], "report": {"ok": bool(v["ok"]), "score": v["score"], "seconds": round(v["duration_s"]), "shots": len(kept), "film": pid, "edit": f"/video/#/p/{pid}",
            "script": kept, "aspect": v["aspect"], "look": look, "music": music, "look_at": v["fails"]}}


def change_film(rd: Path, r: dict, text: str, log) -> dict:
    """"第 2 句改成「…」", "加一句：…", "删掉第 3 句", "竖版", "深色", "换成钢琴": by rules, on the lines the film was made of."""
    R = r["report"]
    rows, look, music, aspect, did = list(R["script"]), R["look"], R["music"], R["aspect"], False
    said = re.sub(r"^\s*(?:第\s*[\d一二三四五六七八九十]+\s*页|page\s*\d+)\s*[:：]\s*", "", text, flags=re.I)
    line = re.search(r"(?:第\s*(\d{1,2}|[一二三四五六七八九十])\s*(?:句|行|个?镜头|条|页)|(?:line|shot|page)\s*(\d{1,2}))", text, re.I)
    n = int(line[1] or line[2]) if line and (line[1] or line[2]).isdigit() else B.CN.get(line[1], 0) if line else 0
    if n > len(rows):
        raise Err(f"这条短片只有 {len(rows)} 句")
    new = re.search(r"(?:改成|换成|改为|\bto\b)\s*[:：]?\s*[「“\"]?\s*(.+?)\s*[」”\"]?\s*[。.]?$", said, re.I)
    add = re.search(r"(?:加(?:上)?一?[句行个](?:镜头)?|add(?: an?)? (?:line|shot))[^:：「“\"]*[:：「“\"]\s*(.+?)\s*[」”\"]?\s*$", said, re.I)
    names = re.search(r"句|行|镜头|标题|line|shot|title|[「“\"]", said, re.I)          # the words of a line are meant, not a setting
    if add:
        rows.insert(n if n else max(len(rows) - 1, 1), add[1])          # the last line is the close: a new one goes before it
        did = True
    elif n and re.search(r"删|去掉|不要|remove|delete", said, re.I):
        rows.pop(n - 1)
        did = True
    elif new and names and (n or re.search(r"标题|title", said, re.I)):
        rows[(n or 1) - 1] = new[1]
        did = True
    else:
        for name, table in (("look", LOOKS), ("music", TUNES), ("aspect", SIZES)):
            hit = next((k for k, p in table if re.search(p, said, re.I)), None)
            if hit:
                look, music, aspect, did = hit if name == "look" else look, hit if name == "music" else music, hit if name == "aspect" else aspect, True
        if not did and new and n:                   # "第 2 页：改成…" from the viewer
            rows[n - 1], did = new[1], True
    if not did:
        raise Err("没听懂要改哪里。可以这样说：第 2 句改成「…」；加一句：…；删掉第 3 句；竖版；深色；换成钢琴。也可以点「细调」自己改")
    if not rows:
        raise Err("至少留一句")
    return film(rd, "\n".join(rows), log, R["film"], aspect=aspect, look=look, music=music)
