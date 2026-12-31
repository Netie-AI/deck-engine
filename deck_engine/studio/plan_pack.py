"""SAME MODE for one case: a Word plan spread over several tables, and a finished 2-page deck as the sample. Two pages in its look and one linked workbook.

plan_sort (what the plan says), plan_pages (what stands where, the words, the editor), plan_stage (told by time), plan_book (the workbook),
plan_floor (no model). Here they are put together. docs/SAME-FORMAT.md is the contract."""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import tempfile
from pathlib import Path

from .provider import NobodyAnswers

PLAN_HEAD = re.compile(
    r"目标|阶段|截止|期限|完成标准|验收|课程|培训|考试|考核|已完成|衡量|证据|负责人|步骤|"
    r"goal|phase|deadline|due|criteria|course|exam|owner|evidence|step", re.I)


class PlanPackError(ValueError):
    pass


def _model_name() -> str:
    try:
        from . import provider
        return provider.direct_model() or "studio"
    except Exception:
        return "studio"


MOST = 60                                                   # questions in one run, far above what a run needs


def _track_ask(ask, calls: list):
    """The same ask, with a record of every question. Once nobody answers (every key and model was tried), the rest of the run asks nobody again."""
    gone: list[NobodyAnswers] = []

    def wrapped(system, prompt, need, images=None):
        if gone:
            raise gone[0]
        if len(calls) >= MOST:
            raise PlanPackError("too many questions in one run")
        rec = {"n": len(calls) + 1, "need": need, "model": _model_name(), "error": "", "raw": ""}
        calls.append(rec)
        try:
            got = ask(system, prompt, need, images) if images else ask(system, prompt, need)
            rec["raw"] = got if isinstance(got, str) else json.dumps(got, ensure_ascii=False)
            return got
        except Exception as e:
            rec["error"] = str(e)
            if isinstance(e, NobodyAnswers):
                gone.append(e)
            raise
    return wrapped


# ------------------------------------------------------------------ is this the case

def looks_like_plan(lines: dict[str, dict]) -> bool:
    """Tables that speak of goals, dates or courses, with a day in them."""
    from .plan_sort import FULL, MD
    rows = [x for x in lines.values() if x["row"]]
    return len(rows) >= 3 and any(PLAN_HEAD.search(x["text"] + x["head"]) for x in rows) and any(FULL.search(x["text"]) or MD.search(x["text"]) for x in rows)


def slide_count(blob: bytes) -> int:
    from pptx import Presentation
    try:
        return len(Presentation(io.BytesIO(blob)).slides)
    except Exception:
        return 0


def fits(sample_blob: bytes, papers: list[tuple[str, bytes]], request: str = "", kind: str = "deck") -> bool:
    """True when SAME MODE should build a plan pack rather than fill the sample slot by slot."""
    if kind != "deck" or slide_count(sample_blob) != 2:
        return False
    return _plan(papers) is not None


def _plan(papers: list[tuple[str, bytes]]) -> bytes | None:
    """The Word plan among the papers."""
    from .plan_sort import lines_of
    for name, blob in papers:
        if name.lower().endswith(".docx"):
            try:
                if looks_like_plan(lines_of(blob)):
                    return blob
            except Exception:                               # a damaged file is no plan
                continue
    return None


def paper_files(folder: Path, project: dict) -> list[tuple[str, bytes]]:
    out = []
    for f in project.get("files") or []:
        if f.get("role") == "sample":
            continue
        ext = Path(f["name"]).suffix.lower()
        path = folder / "files" / f"{f['id']}{ext if ext != '.txt' else '.orig'}"
        if path.is_file():
            out.append((f["name"], path.read_bytes()))
    return out


def questions(papers: list[tuple[str, bytes]], request: str, ask=None, lang: str = "zh") -> list[dict]:
    """Up to three questions with likely answers for the card the person sees before anything is written."""
    from . import plan_sort
    plan, ask = _plan(papers), ask or default_ask()
    if plan is None or ask is None:
        return []
    try:
        return plan_sort.questions(plan_sort.lines_of(plan), request, ask, lang)
    except Exception:                                       # no question is no reason to stop
        return []


# ------------------------------------------------------------------ run

TOKENS = {"sort": 28000, "slots": 20000, "stages": 16000}


def default_ask():
    """The connected model, or None."""
    from .cases import ai
    if not ai.ready()[0]:
        return None

    def ask(system, prompt, need, images=None):
        from . import ask_schema, kb_fill
        return ask_schema.unwrap(kb_fill.ask(system, prompt, TOKENS.get(need, 10000), need, images), need)
    return ask


BOX = (("is empty in", "这一列有一半以上是空的"), ("too long", "字太多"), ("lines, there is room", "字放不下"), ("one line of", "字比框宽"), ("lines too many", "表格太高"), ("past the page", "表格超出页面"), ("printed over", "字压着字"), (" needs ", "字比框高"), ("pt wide", "字比框宽"),
       ("is a code", "写了编号，没写名字"), ("the request wants quarters", "写了日期，没写季度"), ("is not in the facts", "有个数字在计划里找不到"), ("empty", "有空框"), ("says the same", "和另一张卡片说的一样"),
       ("same name as card", "两张卡片同名"), ("not about", "内容和标题对不上"), ("does not say so", "没写是哪件事"), ("wants none", "出现了人名"), ("of the sample", "还留着样例的字"),
       ("is printed as words", "写出了排版符号"), ("cannot be read", "字和底色分不开"), ("pulled together", "字挤在一起"), ("pt apart", "行挤在一起"), ("closer than", "行挤在一起"))


OPEN = (("left out, not proved", "有一步在计划里找不到依据，没有写进去"), ("its lines say", "状态和计划里写的对不上"), ("used nowhere", "计划里这一行没有用上"), ("named steps", "不在你说的步骤里"),
        ("in no stage", "有一步没有归到阶段"), ("nothing said for", "有的阶段没有写这件事做什么"), ("does not stand", "有个数字或日期在计划里找不到"), ("wants none", "出现了人名"), ("characters wide", "名字太长"))


def told(line: str, lang: str) -> str:
    """What stayed open, in the words of the person: the thing first, then what is the matter with it."""
    hit = next((zh for key, zh in OPEN if key in line), "") if lang == "zh" else ""
    head, _, rest = line.partition(": ")
    return line if not hit else f"{hit}：{rest[:60]}" if head.startswith(("row of", "rows")) else f"「{head[:20]}」{hit}" + (f"：{rest.split(': ', 1)[1][:60]}" if "not proved: " in rest else "")


def plainly(page: int, words: str, why: str, lang: str) -> str:
    """A fault in the words of the person who opens the file: which page, which box, what is wrong."""
    at = (f"第 {page} 页" + (f"「{words[:14]}」" if words else "的表格")) if lang == "zh" else f"page {page}, " + (f"\"{words[:24]}\"" if words else "the table")
    return f"{at}：{next((zh for key, zh in BOX if key in why), why)}" if lang == "zh" else f"{at}: {why}"


def run(docx: bytes, template: bytes, request: str = "", ask=None, lang: str = "zh", log=lambda t: None, known: str = "", pages: int | None = None, see=None) -> dict:
    """{"pptx", "xlsx", "plan", "report", "pngs"}. ask None: the rules lay a draft out and the report says so. A model that fails is a run that fails: its work is
    never replaced in silence. known: what the project and the person's memory say; the request goes before it. see: a model that reads pictures."""
    from . import plan_floor, plan_sort
    lines = plan_sort.lines_of(docx)
    if not looks_like_plan(lines):
        raise PlanPackError("this document does not look like a scattered plan")
    if slide_count(template) != 2:
        raise PlanPackError("the template needs 2 slides")
    calls: list[dict] = []
    try:
        return _run(lines, template, request, _track_ask(ask or plan_floor.Floor(), calls), ask is not None, lang, log, known, pages, see, calls)
    except (PlanPackError, NobodyAnswers):                  # nobody answers is not "a bad answer": the desk says why and offers to try again
        raise
    except (RuntimeError, ValueError) as e:
        raise PlanPackError(f"the model gave no usable answer: {e}") from e


def _run(lines: dict, template: bytes, request: str, ask, model: bool, lang: str, log, known: str, pages: int | None, see, calls: list[dict]) -> dict:
    from . import deck_like as DL
    from . import page_flaws, plan_book, plan_stage
    from . import plan_pages as G
    from . import require as RQ
    from .plan_sort import CODE, sort_plan, wide
    need = RQ.parse(request)
    need["quarters"] = need["quarters"] or bool(re.search(r"(?:用|按|写|写成|改成)季度|\buse quarters\b", known, re.I))
    staged, one_more = plan_stage.ask_for(request, pages)
    if known.strip():
        request = f"{request}\n\nKnown about the person and the project (the request goes first):\n{known.strip()}"
    zh, s = lang == "zh", DL.Sample(template)
    own, style = {f["at"]: f["by"] for f in G.spills(template)}, page_flaws.own_of(template)
    caps = [s.slots[a].cap for p in s.pages if p.get("map") for a, _ in p["map"]["cards"]]
    room = max(4, sorted(caps)[len(caps) // 2]) if caps else 12
    got, open_ = sort_plan(lines, request, ask, room, len(caps), lang, log, need["named"], need["no_names"])
    names, people = [t["name"] for t in got["things"]], [q["name"] for q in got["people"] if len(q["name"]) > 1]
    whole = "\n".join(x["text"] for x in lines.values()) + "\n" + request
    was = [t for p in s.pages for x in p["slots"] for t in ([c for r in x.was for c in r["c"]] if x.kind == "table" else x.was)]
    theirs = {w for t in was for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+./-]*[A-Za-z0-9]", t) if len(w) > 2 and w.lower() not in whole.lower() and not re.fullmatch(r"x+|20\d\d", w, re.I)}
    bare = lambda t: re.sub(r"[\s*]+", "", str(t))      # noqa: E731
    heads = {q for t in was if len(q := bare(re.split(r"[（(：:，,]", t)[0])) >= (3 if re.search(r"\d", t) else 7) and q not in bare(whole)}      # a general word ("goals") may stay, a heading about their matter may not

    bans = [lambda t: next((f"\"{q}\" is a heading of the sample, not of this plan: say what stands here in this plan" for q in heads if q in bare(t)), ""),
            lambda t: f"{m[0]} is a code: use the name" if (m := CODE.search(t)) and m[0] not in whole else "",
            lambda t: next((f"{w} is a word of the sample, not of this plan" for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+./-]*[A-Za-z0-9]", t) if w in theirs), "")]
    if need["no_names"]:
        bans.append(lambda t: next((f"{n} is a person's name and the request wants none" for n in people if n in t), ""))
    if need["quarters"]:
        bans.append(lambda t: f"{m[0]} is a day: the request wants quarters, for example 2027 Q1" if (m := RQ.DATE.search(t)) else "")
    shape, lay, blob = G.shape_of(template, max(wide(n) for n in names)), None, template
    if model and (lay := G.lay_out(got, shape, request, ask, lang, log, bans)):
        try:
            blob, lay, shape = G.reshape(template, lay, shape)
        except ValueError as e:
            log(f"the sample keeps its lanes: {e}")
            lay = None
    facts = G.facts_of(got, need["quarters"], lang)
    deck = G.Pages(blob, got, facts, lines, request, ask, lang, bans, log, need["named"], lay, shape)
    pptx, _ = deck.write()
    s2 = deck.s
    kept = [t for p in deck.val for i, v in p["slots"].items() if v == {"keep": True} for t in s2.slots[i].was] + [c for p in deck.val for i, v in p["slots"].items() if isinstance(v, list) for r in v if r.get("keep") for c in s2.slots[i].was[r["like"]]["c"]]
    texts = {i: x["text"] for i, x in lines.items()}
    lost = DL.check(was, kept, deck.val, pptx, texts, list(s2.frame.values()))["lost"]
    main = [n for n in (lay or {}).get("main", []) if n in names][:2]
    ed = {"steps": [], "open": [], "rounds": 0}
    if any(not f["words"] for f in G.spills(pptx, own)):
        pptx = G.settle(pptx)
    if model:
        ed = G.edit(pptx, [n for n in names if n not in deck.missing()], main, facts, request, whole + "\n" + "\n".join(f["text"] for f in facts), ask, lang, bans, log, G.seen_by(see, raster_pptx), own, style)
        pptx = ed["pptx"]
    pptx, cut = G.trim(pptx, own)
    pptx = G.stand_out(pptx, main)
    stages = None
    if staged and model:
        why = ""
        try:                                                # the two pages are done: what fails here is told, it does not take them away
            stages, bad = plan_stage.sort_stages(got, lines, request, ask, lang, log)
            open_ += bad
            if stages and one_more:
                pptx, why = plan_stage.add_page(pptx, stages, got, names, whole, request, ask, lang, log)
        except (RuntimeError, ValueError) as e:
            why = str(e)[:120]
        if why and one_more and slide_count(pptx) > len(deck.val):      # the page is there, something was taken off it
            open_.append(why)
        elif why:
            open_.append(f"按阶段的部分没有做完：{why}" if zh else f"the part by stages is not finished: {why}")
    elif staged:
        open_.append("按阶段需要先连上模型" if zh else "stages need a model")
    spots = G.where(pptx, names, lang)
    off = [n for n, w in spots.items() if not any(w)]
    xlsx = plan_book.build(got, spots, lines, lang, need["xlsx_cols"], need["quarters"], people if need["no_names"] else [], stages)
    # ---- the finished files, read once more
    done, book = DL.Sample(pptx), RQ.xlsx_text(xlsx)
    fails = [plainly(f["page"], f["words"], f["why"], lang) for f in G.spills(pptx, own) + page_flaws.flaws(pptx, style)]
    seen = {}
    for n, page in enumerate(done.pages, 1):
        for x in page["slots"]:
            t = "\n".join(c for r in x.was for c in r["c"]) if x.kind == "table" else "\n".join(x.was)
            seen[n] = seen.get(n, "") + t + "\n"
            fails += [plainly(n, "" if x.kind == "table" else x.was[0], w, lang) for ban in bans if (w := ban(t))]
    fails += [f"样例的字还在：{t[:30]}" if zh else f"words of the sample left: {t[:40]}" for t in DL.check(was, kept, deck.val, pptx, texts, list(s2.frame.values()))["left"]]
    if not ed["steps"]:
        fails += [f"少了一句：{t[:30]}" if zh else f"words lost: {t[:40]}" for t in lost if not any(t in c for c in cut)]
    fails += plan_book.check(xlsx, got)
    text = "\n".join(seen.values())
    if need["no_names"]:
        fails += [f"name {n} is still there" for n in people if n in text + "\n" + book]
    fails += [f"页面上没有写「{n}」" if zh else f"step {n} stands on no page" for n in need["named"] if G.same(n) not in G.same(text)]
    fails += [f"Excel 里没有「{c}」这一列" if zh else f"column {c} missing" for c in need["xlsx_cols"] if c not in book]
    only = "只在 Excel 里" if zh else "in the workbook only"      # what a reader of the pages does not see is said in the answer, thing by thing
    skipped = [f"{n}（{only}{'：' + deck.left_out[n] if deck.left_out.get(n) else ''}）" for n in off] + [f"{c}（页面放不下，拿掉了这一行）" if zh else f"{c} (no room on the page, this line was taken off)" for c in cut]
    skipped += [f"{lines[i]['text'].lstrip('| ')[:50]}{'（' + q['why'] + '）' if q['why'] else ''}" for q in got["skip"] for i in q["src"] if i in lines]
    fails = list(dict.fromkeys(fails))
    plan = {**got, "items": [{"name": t["name"], "group": t["group"], **q} for t in got["things"] for q in t["steps"]], "where": spots}
    errors = [c["error"] for c in calls if c.get("error")]
    report = {"ok": not fails, "fails": fails, "open": [told(q, lang) for q in open_] + ed["open"], "off_pages": off, "skipped": skipped, "cut": cut, "kind": "plan-pack", "request": request, "formats": ["pptx", "xlsx"], "pages": len(done.pages),
              "items": len(plan["items"]), "things": len(names), "main": main, "lanes": [[q["name"], len(q["things"])] for q in (lay or {}).get("lanes", [])], "stages": [q["name"] for q in stages["stages"]] if stages else [],
              "edited": ed["steps"], "rounds": ed["rounds"], "calls": calls, "model": {"name": _model_name() if model else "", "model": "model" if model else "none", "calls": len(calls) if model else 0, "errors": errors},
              "raw": [{"need": c.get("need"), "raw": c.get("raw"), "ok": not c.get("error"), "error": c.get("error") or ""} for c in calls]}
    return {"pptx": pptx, "xlsx": xlsx, "plan": plan, "report": report, "pngs": raster_pptx(pptx)}


def raster_pptx(blob: bytes) -> list[bytes]:
    """A PNG of every page, when Office or LibreOffice is there. LibreOffice draws each page as a picture itself: in the PDF that LibreOffice 24 writes, letters of clean Chinese
    text stand on top of each other here and there, while its own picture of the same page is right."""
    import subprocess
    import sys

    from . import refs
    n, exe = slide_count(blob), refs.soffice()
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        if sys.platform == "win32" or not exe:
            (t / "d.pptx").write_bytes(blob)
            try:
                refs.render_pptx(t / "d.pptx", t, 8)
            except Exception:
                return []
            return [(t / f"{i:02d}.png").read_bytes() for i in range(1, n + 1) if (t / f"{i:02d}.png").is_file()]
        if os.environ.get("DECK_STUDIO_PPT_RENDER", "1") == "0":
            return []
        files = [t / f"p{i}.pptx" for i in range(min(n, 8))]
        for i, f in enumerate(files):
            f.write_bytes(_alone(blob, i))
        try:                                                # the picture filter draws the first page of a file, so every page is a file
            subprocess.run([exe, f"-env:UserInstallation={(t / 'profile').resolve().as_uri()}", "--headless", "--norestore", "--convert-to", "png", "--outdir", str(t), *map(str, files)], capture_output=True, timeout=300, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return []
        out = [f.with_suffix(".png") for f in files]
        return [f.read_bytes() for f in out] if all(f.is_file() for f in out) else []


def _alone(blob: bytes, page: int) -> bytes:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    ids = prs.slides._sldIdLst
    for i, x in list(enumerate(ids)):
        if i != page:
            prs.part.drop_rel(x.rId)
            ids.remove(x)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _under_9pt(blob: bytes) -> list[str]:
    from pptx import Presentation

    from .deck_like import _all
    fails = []
    for i, sl in enumerate(Presentation(io.BytesIO(blob)).slides, 1):
        for sh, _ in _all(sl.shapes):
            frames = []
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                frames.append(sh.text_frame)
            if getattr(sh, "has_table", False) and sh.has_table:
                frames.extend(c.text_frame for row in sh.table.rows for c in row.cells)
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        if r.font.size and r.font.size.pt < 9 and (r.text or "").strip():
                            fails.append(f"slide {i}: text under 9pt")
                            return fails
    return fails


def into_same(store, pid, x, d, sd, s, p, blob, papers, t0, log, known, more) -> dict:
    """Write a SAME MODE run: 2-page pptx plus the workbook as the companion table."""
    import secrets
    import time

    from . import any_sample
    from . import same as S

    plan = _plan(papers)
    if plan is None:
        raise S.SameError("计划整理需要一份 Word 计划")
    ask = default_ask()
    lang = getattr(x, "lang", "zh") or "zh"
    rules = "\n".join(f"- {r}" for r in s.get("rules") or [])      # what the person wants in every file of this format
    try:
        got = run(plan, blob, x.request, ask, lang, log, "\n".join(q for q in (known, rules) if q.strip()), x.pages, any_sample._see() if ask else None)
    except PlanPackError as e:
        raise S.SameError(f"模型没有把这份计划整理出来，所以没有做文件。请再试一次，或换一个模型。（{str(e)[:160]}）") from e
    rd = d / "runs" / secrets.token_hex(6)
    rd.mkdir(parents=True)
    (rd / "out.pptx").write_bytes(got["pptx"])
    (rd / "out.xlsx").write_bytes(got["xlsx"])
    raw_dir = rd / "model"
    raw_dir.mkdir(exist_ok=True)
    for i, rec in enumerate(got["report"].get("raw") or [], 1):
        (raw_dir / f"{i:02d}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), "utf-8")
    n = S._previews(rd, "pptx", got["pptx"])
    if not n:
        for i, png in enumerate(got.get("pngs") or [], 1):
            from PIL import Image
            im = Image.open(io.BytesIO(png)).convert("RGB")
            im.save(rd / f"p{i:02d}.jpg", "JPEG", quality=82)
            n = i
    report = {**{k: v for k, v in got["report"].items() if k not in ("raw", "request")},
              "more": [{"name": "Excel（计划与跟踪）", "en": "Excel (plan and track)", "url": f"/api/same/projects/{pid}/runs/{rd.name}/table?download=1"}]}
    run_meta = {"at": time.time(), "sample": s.get("name"), "kind": "deck", "ext": "pptx", "request": x.request,
                "seconds": round(time.time() - t0), "calls": len(got["report"].get("calls") or []),
                "previews": n, "report": report, "how": "same", "sample_id": x.sample, "lang": lang, **(more or {})}
    S._write(rd / "run.json", run_meta)
    S._write(rd / "plan.json", {"items": got["plan"]["items"], "where": got["plan"]["where"]})
    (rd / "record.md").write_text(
        f"# plan pack\n\nrequest: {x.request}\nitems: {report['items']}\nok: {report['ok']}\nfails: {report['fails']}\n",
        "utf-8")
    s["requests"] = [x.request, *[q for q in s.get("requests") or [] if q != x.request]][:5]
    s["used"] = time.time()
    S._write(sd / "sample.json", s)
    if any("still there" in str(f) for f in report["fails"]):       # a name the person did not want in it: this file is not handed over
        raise S.SameError("你说了不要人名，但文件里还有，所以没有交出来。请再试一次。")
    return {**run_meta, "id": rd.name}      # any other fault: the file is there, "ok" is false and the answer says what to look at


def demo_files(folder: Path) -> tuple[Path, Path]:
    """Write the invented fixture into folder."""
    import sys
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from tests.plan_pack_fixture import plan_docx, template_pptx
    folder.mkdir(parents=True, exist_ok=True)
    docx, pptx = folder / "plan.docx", folder / "template.pptx"
    docx.write_bytes(plan_docx())
    pptx.write_bytes(template_pptx())
    return docx, pptx


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scattered plan docx + 2-slide template -> pptx and xlsx")
    ap.add_argument("docx", nargs="?", help="scattered plan .docx")
    ap.add_argument("pptx", nargs="?", help="2-slide template .pptx")
    ap.add_argument("-o", "--out", default="out/plan-pack")
    ap.add_argument("--demo", action="store_true", help="build the invented fixture, then run")
    ap.add_argument("--ask", default="整理这份试用期计划", help="the request, in the person's words")
    ap.add_argument("--lang", default="zh")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if not a.demo and not (a.docx and a.pptx):
        ap.error("give plan.docx and template.pptx, or --demo")
    docx, pptx = demo_files(out) if a.demo else (Path(a.docx), Path(a.pptx))
    got = run(docx.read_bytes(), pptx.read_bytes(), a.ask, default_ask(), a.lang, print)
    (out / "out.pptx").write_bytes(got["pptx"])
    (out / "out.xlsx").write_bytes(got["xlsx"])
    for i, png in enumerate(got["pngs"], 1):
        (out / f"p{i:02d}.png").write_bytes(png)
    if not got["pngs"]:
        print("no page pictures: there is no Office and no LibreOffice on this computer. The files are complete.")
    (out / "report.json").write_text(json.dumps(got["report"], ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({"ok": got["report"]["ok"], "fails": got["report"]["fails"], "out": str(out)}, ensure_ascii=False))
    return 0 if got["report"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
