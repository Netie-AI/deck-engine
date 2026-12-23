"""The playbook as one document: the Chinese half of every page on top, the English half below, made by the engine itself.
    python docs/guide/studio_shots.py ; python docs/guide/media_shots.py ; python docs/guide/play_pics.py     when a page has changed
    python docs/guide/playbook.py      -> deck_engine/studio/work/playbook/guide.pdf (the page "Examples and guide" opens it), Playbook.docx beside --out
Words and steps of the examples: playbook/cases.json. Names on the marks: pics/play/names.json, read from the running page."""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(HERE)]

import media_guide as MG  # noqa: E402
from deck_engine.studio.work import playbook as PB  # noqa: E402
from media_guide import BR, H, P, table  # noqa: E402

TITLE = "Deck Studio 示例和教程 / Playbook"
PLAY = HERE / "pics" / "play"
L = lambda xs: {"type": "bullets", "items": [x for x in xs if x]}                         # noqa: E731
C = lambda a, t: {"type": "callout", "label": a, "text": t}                              # noqa: E731


def pic(f: Path, tall: float, cap: str, most: float = 1) -> dict:
    """A picture no larger than print needs: about 200 dots per inch at the width it gets."""
    import base64
    import io

    from PIL import Image
    im = Image.open(f)
    w, h = im.size
    need = int(1400 * min(most, tall * w / h))
    if w > need * 1.15:
        b = io.BytesIO()
        im.convert("RGB").resize((need, round(h * need / w)), Image.LANCZOS).save(b, "JPEG", quality=76, optimize=True)
        f = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    return {"type": "image", "src": str(f), "licence": "own", "caption": cap, "ratio": h / w, "width": round(min(most, tall * w / h), 3)}


MG.pic = lambda name, tall, cap: pic(HERE / "pics" / "media" / f"{name}.jpg", tall, cap)


# name of the picture: (Chinese title, English title, Chinese lines, English lines). [[n]] is the name on mark n of that picture.
TOUR = [
    ("home", "首页：说一句，放资料", "The front page: one line and your papers",
     ["在 [[1]] 写要什么，不用写长提示词；点 [[2]] 放资料，再按 [[3]]", "第一次来，点 [[5]] 试一遍；全部例子在 [[6]]"],
     ["Write what you need in the [[1]]; add papers with [[2]]; press [[3]]", "First time? Click [[5]]. Every example is under [[6]]"]),
    ("play", "示例和教程页", "Examples and guide",
     ["[[2]] 把要打的话复制走；[[4]] 会放好资料，由你按发送", "[[5]] 不用模型，几秒出整份文件；[[6]] 里有资料、提示词和成品"],
     ["[[2]] takes the line; [[4]] puts the papers in and leaves the sending to you", "[[5]] needs no model; [[6]] holds papers, prompts and finished files"]),
    ("plan", "做之前先确认", "Check before it starts",
     ["先看 [[2]] 对不对；有问题就答，不答也能做", "按 [[4]]；要定页数或标题，先点 [[5]]"],
     ["Look at [[2]] first; answer the questions or leave them", "Press [[4]]; for pages or a title open [[5]] first"]),
    ("wait", "正在做的时候", "While it works",
     ["[[1]] 和 [[2]] 是量出来的：第一次做还没有时间，第二次起按这台电脑之前几次算", "可以关掉浏览器去做别的：程序在右下角时钟旁边的图标里继续，做好了会提醒；在图标的菜单里才能退出"],
     ["[[1]] and [[2]] are measured: the very first run has no time yet, from the second on it uses the earlier runs of this computer", "Close the browser if you like: the program goes on behind its icon next to the clock and tells you when it is ready. Only the menu of that icon quits it"]),
    ("result", "拿到结果", "The result",
     ["[[1]] 一页一页看；[[2]] 换一套图形和配色；[[3]] 是 PowerPoint 文件", "在 [[5]] 说「第 4 页太满，拆成两页」，会出新版本，旧的还在"],
     ["[[1]] goes page by page; [[2]] changes forms and colours; [[3]] is the PowerPoint file", "In the [[5]] say: page 4 is too full, split it. The old version stays"]),
    ("swap", "点图换画法", "Click a chart, pick another form",
     ["点一页，再点要换的图；[[3]] 里是同一组数能用的画法", "只改这一页的话写在下面，按 [[5]]"],
     ["Pick a page, click the chart; [[3]] lists the forms these figures can take", "Words for this page go below, then press [[5]]"]),
    ("mark", "给照片和截图做标注", "Mark a photo or a screenshot",
     ["[[1]] 后选形状，在图上拖；每个标注都要写准确的名字，没有名字不能下载", "[[5]] 里的框和字都能再改；[[6]] 直接发消息"],
     ["After [[1]] pick a shape and drag; every mark needs its exact name or there is no download", "In [[5]] every frame and word can be edited; [[6]] is ready for a message"]),
    ("book", "做表格：放文件，说清楚", "Workbooks: files and one request",
     ["[[1]] 写给谁看、看哪几个数、怎么算；[[2]] 一次可以放很多份", "[[4]] 会先读文件，看不出来的才问你"],
     ["The [[1]] says who reads it, which figures and how they are worked out; [[2]] takes many files", "[[4]] reads first and asks only what it cannot see"]),
    ("dash", "表格的结果", "The finished workbook",
     ["[[1]] 里是活公式，每个都和 SQL 对过；[[2]] 是一个网页文件", "下个月用同一份 [[3]]，换文件就能再出一版"],
     ["[[1]] has live formulas, each compared with SQL; [[2]] is one web file", "Next month keep the [[3]] and change the files"]),
    ("apps", "现成应用：十四套", "Fourteen ready-made apps",
     ["[[2]] 先看效果；[[3]] 直接用自己的数", "[[4]] 是空表，照列名填好再导入"],
     ["[[2]] shows how it works; [[3]] is for your own data", "[[4]] are blank tables: fill in the columns and import"]),
    ("erp", "ERP：每天先看总览", "ERP: start with the overview",
     ["[[2]] 按今天的数据算；[[3]] 一次搜客户、订单、发票", "先点 [[4]]，以后谁改的都查得到，也能撤销"],
     ["[[2]] are worked out from today's rows; [[3]] looks through everything", "Press [[4]] first: every change then carries a name and can be undone"]),
    ("order", "ERP：从订单到发票", "ERP: from order to invoice",
     ["[[1]] 会写一笔出库；[[2]] 会带上每一行明细", "[[3]] 出一张 A4 单据；备注里打 @ 可以连到别的记录"],
     ["[[1]] writes a stock move; [[2]] takes over every line", "[[3]] gives one A4 page; type @ in a note to link another record"]),
    ("room", "机房 3D 布局", "The data room in 3D",
     ["在 [[1]] 里拖动转视角，颜色是每个机柜的负荷", "改机柜的位置或设备功率，图和 [[3]] 一起变"],
     ["Drag the [[1]] to turn it; the colour is the load of each rack", "Change a position or a device and both the picture and [[3]] follow"]),
    ("part", "3D 零件和打印", "3D parts and printing",
     ["用长方体和圆柱拼，改一个数图就跟着变", "[[2]] 下载后用切片软件打开；[[4]] 算材料和时间"],
     ["Build from boxes and cylinders; change a number and it follows", "[[2]] opens in any slicer; [[4]] adds up material and time"]),
    ("skills", "技能：教它你们的做法", "Skills: teach it your way",
     ["写一句，按 [[2]]，看过再存；也能用 [[3]] 装别人给的", "自带十二个技能都能打开改，改坏了可以恢复"],
     ["Write a line, press [[2]], read it, save it; or install one with [[3]]", "All twelve built-in skills can be changed and reset"]),
    ("connect", "连接模型和资料", "Connect a model and your papers",
     ["填自己的 key，按 [[3]]。没有 key 也能用：海报、表格、现成应用、看成品", "[[4]] 只读，每次拿什么都由你点"],
     ["Paste your own key, press [[3]]. Without one you still have posters, workbooks, ready-made apps and finished files", "[[4]] is read only; you pick every file"]),
    ("cases", "用团队自己的模板", "Your team's own template",
     ["点 [[2]]，放一份历史胶片和当时的资料；教一次就行", "以后点胶片类型，放新项目的资料。这一页现在只有中文"],
     ["Press [[2]] and add one past deck with its papers; once is enough", "Later pick the type and add the new papers. This page is in Chinese for now"]),
]
GOOD = {"zh": [("box", [.02, .035, .45, .13], "标题：一句结论，带数字", "只看标题就知道这一页说什么。"), ("bracket", [.02, .18, .96, .16], "数字卡：四个最重要的数", "每个数下面写它和什么比。"), ("box", [.02, .355, .63, .515], "要点卡：为什么", "一张卡说一件事，数字在前。"),
               ("box", [.665, .355, .315, .515], "请定的事", "红框只用一次，留给要对方决定的事。"), ("arrow", [.12, .958], "资料来源", "每个数都能找到出处。")],
        "en": [("box", [.02, .035, .45, .13], "Title: the result, with a figure", "The titles alone tell the story."), ("bracket", [.02, .18, .96, .16], "Key figures: four at most", "Under each: what it is compared with."), ("box", [.02, .355, .63, .515], "Cards: the reasons", "One card, one point, figure first."),
               ("box", [.665, .355, .315, .515], "The decision", "One red frame on a page, for what they must decide."), ("arrow", [.12, .958], "Source line", "Every figure can be traced.")]}


def named(t: str, names: dict, zh: bool) -> str:
    q = "「{}」" if zh else '"{}"'
    return re.sub(r"\[\[(\d)\]\]", lambda m: f"=={m[1]}== " + q.format(names[m[1]]), t)


def tour() -> list:
    names, out = json.loads((PLAY / "names.json").read_text("utf-8")), []
    for n, zt, et, zs, es in TOUR:
        f, t = PLAY / f"{n}-zh.jpg", .55 if out else .48                # the first page also holds the chapter title
        out += [BR, H(f"{zt} / {et}", 2), pic(f, t, "中文界面"), L([named(x, names[f"{n}-zh"], True) for x in zs]), pic(PLAY / f"{n}-en.jpg", t, "The page in English"), L([named(x, names[f"{n}-en"], False) for x in es])]
    return out


def good(tmp: Path) -> list:
    """A finished page with named marks on it: what every page should carry."""
    from deck_engine import engine
    d = ROOT / "deck_engine/studio/work/demos/a-analysis"
    got = engine.render(json.loads((d / "golden.json").read_text("utf-8")), formats=("png",), base_dir=d)["files"]
    f = tmp / "good.png"
    f.write_bytes(got["slides/02.png"])
    im = lambda k: {"type": "image", "src": str(f), "licence": "own", "caption": {"zh": "示例「表格变汇报胶片」的第 2 页", "en": "Page 2 of the example Timesheet to a report deck"}[k],          # noqa: E731
                    "marks": [{"shape": s, "at": at, "label": lab, "text": t} for s, at, lab, t in GOOD[k]]}
    return [BR, H("一页好胶片有什么 / What a good page carries", 2), im("zh"), P("不用自己记：它按这个样子做，缺了会自己补，数字没有出处会去掉。"), im("en"), P("You need not remember this: pages are made this way, gaps are filled, and a figure without a source is taken out.")]


def case(c: dict) -> list:
    z, e = c["zh"], c["en"]
    q = lambda t, zh: PB.NAME.sub(r"==\1==", t)                                         # noqa: E731
    p = (c.get("pic") or f"{c['id']}.jpg").replace("LANG", "zh")
    f = ROOT / "app_studio/static/ready" / Path(p).name if p.startswith("/app/") else PB.HERE / "pics" / p.replace("/", "-")
    say = lambda x, a: [C(a, x["say"].replace("\n", " / "))] if x["say"] else []           # noqa: E731
    then = lambda x, a, s, b: [a + s.join(b.format(t) for t in x["then"])] if x["then"] else []   # noqa: E731
    papers = [x.name for x in PB.papers(c)]
    few = "、".join(papers[:4]) + (f" 等 {len(papers)} 份" if len(papers) > 4 else "")
    few_en = ", ".join(papers[:4]) + (f" and {len(papers) - 4} more" if len(papers) > 4 else "")
    out = [BR, H(f"{z['title']} / {e['title']}", 2), P(z["use"] + "。" + (f"资料：{few}。" if papers else "")), *say(z, "要打的话"), L([q(s, True) for s in z["steps"]] + then(z, "接着说：", "", "「{}」"))]
    if f.is_file():
        out.append(pic(f, .5 if len(z["steps"]) + len(z["then"]) + bool(z["say"]) < 6 else .44, "做出来的样子 / The result", .9))
    return out + [P(e["use"] + ". " + (f"Papers: {few_en}." if papers else "")), *say(e, "Type"), L([q(s, False) for s in e["steps"]] + then(e, "Then say: ", ", ", '"{}"'))]


def body(tmp: Path) -> list:
    got = PB.cases()
    n = {p: sum(c["part"] == p for c in got["cases"]) for p, *_ in got["parts"]}
    out = [H("怎么用这本书 / How to use this book"),
           P("每一页上半页是中文，下半页是英文。图上的红色标签写着编号、控件在屏幕上的准确名字、和要做什么；正文里的编号就是图上的编号。例子里的公司、人和数字都是编的。"),
           P("Chinese is on the top half of a page, English on the bottom half. A red label carries a number, the exact name on the screen and what to do; the numbers in the text are the numbers in the picture. Every company, person and figure is invented."),
           table("想做什么，翻到哪里", ["想做 / I want", "例子 / Examples", "不用模型也能做 / Without a model"], [
               ["胶片 / Slides", f"{n['slides']}", "看成品、换画法 / finished files, other forms"], ["文档 / Documents", f"{n['docs']}", "看成品 / finished files"], ["表格 / Workbooks", f"{n['sheets']}", "全部 / all"],
               ["应用 / Apps", f"{n['apps']}", "全部 / all"], ["图片、海报、视频 / Media", f"{n['media']}", "海报、短片、标注 / posters, films, marks"], ["项目评审 / Reviews", f"{n['projects']}", "全部 / all"]], [1.4, 1, 2]),
           C("做一样的东西 / Make the same thing", "照着打字，结构和数字一样，用词每次会有一点不同。要一模一样，按「看成品」。 Type the same line: structure and figures stay, wording differs a little. For exactly the same file press \"See it finished\"."),
           BR, H("认路 / Find your way")]
    out += tour()[1:] + good(tmp)
    for p, zh, en in got["parts"]:
        cs = [c for c in got["cases"] if c["part"] == p]
        first = case(cs[0])
        out += [BR, H(f"例子：{zh} / Examples: {en}"), *first[1:]]
        for c in cs[1:]:
            out += case(c)
    out += [BR, H("海报、图片、视频，一步一步 / Media, step by step"), *_lower(MG.body())]
    return out


def _lower(bs: list) -> list:
    return [{**b, "level": 2} if b["type"] == "heading" else b for b in bs]


def spec(tmp: Path) -> dict:
    return {"kind": "doc", "meta": {"lang": "zh", "title": TITLE, "short_title": TITLE, "subtitle": "照着做就能做出一样的胶片、文档、表格、应用和海报 / Follow the steps and get the same slides, documents, workbooks, apps and posters", "org": "NetieDeck", "date": "2026-12",
                                    "source": "图中内容为虚构示例 / Invented examples"}, "style": {"pack": "memo"}, "toc": True, "body": body(tmp)}


if __name__ == "__main__":
    import tempfile
    a = argparse.ArgumentParser()
    a.add_argument("--out", default=str(ROOT / "out" / "guide"))
    o = Path(a.parse_args().out)
    o.mkdir(parents=True, exist_ok=True)
    from deck_engine import engine
    with tempfile.TemporaryDirectory() as t:
        r = engine.render(spec(Path(t)), formats=("pdf", "docx", "png"))
    for k, v in r["files"].items():
        f = o / ("Playbook" + Path(k).suffix if k.endswith((".pdf", ".docx")) else k)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(v)
    print(r["report"].get("pages"), "pages", {k: len(v) for k, v in r["files"].items() if k.endswith((".pdf", ".docx"))}, "fails", r["report"]["fails"])
    for f in r["report"].get("issues") or r["report"].get("findings") or []:
        print(f.get("level") or f.get("severity"), f.get("rule"), str(f.get("msg") or f)[:200])
    heads = sum(b["type"] == "pagebreak" for b in spec(Path("/tmp"))["body"]) + 1
    if r["report"]["fails"] or r["report"]["pages"] > heads + 3:            # one topic, one page; the contents take two or three
        raise SystemExit(f"{r['report']['pages']} pages for {heads} topics: a topic runs over its page, make its picture smaller or its steps shorter")
    (PB.HERE / "guide.pdf").write_bytes((o / "Playbook.pdf").read_bytes())
