"""The user guide in Chinese and English, made by deck-engine itself from this file and pics/.
    python docs/guide/build.py [--out DIR]          -> Deck-Engine-Guide-zh.docx/.pdf, Deck-Engine-Guide-en.docx/.pdf
Every company, person and number in it is invented. Pictures are the real pages with the invented project of the guide."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent))

H1 = lambda t: {"type": "heading", "level": 1, "text": t}                       # noqa: E731
H2 = lambda t: {"type": "heading", "level": 2, "text": t}                       # noqa: E731
P = lambda t: {"type": "paragraph", "text": t}                                  # noqa: E731
L = lambda *t: {"type": "bullets", "items": list(t)}                            # noqa: E731
C = lambda a, t: {"type": "callout", "label": a, "text": t}                     # noqa: E731


def pic(name, caption, width=1.0):
    from PIL import Image
    f = HERE / "pics" / name
    w, h = Image.open(f).size
    return {"type": "image", "src": str(f), "licence": "own", "caption": caption, "ratio": h / w, "width": width}


def table(caption, cols, rows, widths=None):
    ks = "abcdefgh"
    return {"type": "table", "caption": caption, "columns": [{"key": ks[i], "label": c, "width": (widths or [1] * len(cols))[i]} for i, c in enumerate(cols)], "rows": [dict(zip(ks, r)) for r in rows]}


ZH = [
    H1("一分钟看懂"),
    P("deck-engine 在你自己的电脑上把资料变成文件。你给三样东西：==资料==（写什么）、==样例==（什么样子）、==一句要求==（给谁看）。"),
    table("要做什么，去哪一页", ["你手上有什么", "想要什么", "用哪一页"], [
        ["周报、简历、照片，加一份别人做好的胶片", "同样格式的胶片，内容是自己的", "Same 照着做"],
        ["一张很大的 Excel 或 CSV", "先算清楚，再出胶片", "Same 照着做（会用 SQL 算）"],
        ["一份做好的 Excel 计划表", "同样格式的计划表", "Same 照着做"],
        ["录音文字或会议要点", "照公司模板写的纪要、报告", "Doc，或 Same"],
        ["PO、BOQ、SOW、工勘表", "DTRb 等评审胶片", "Project"],
        ["只有一个主题，没有样例", "从通用模板开始的胶片", "Deck"]], [1.5, 1.3, 1.1]),
    C("最重要的一句", "资料给内容，样例给格式。样例里别人的名字、数字、照片不会出现在你的文件里。"),
    H1("第一次打开"),
    L("打开 NetieDeck.exe（或在仓库里运行 `studio.cmd`）。浏览器会出现 `http://127.0.0.1:8795`，只有这台电脑能打开。",
      "点左下角的模型按钮，填昇腾模型广场的地址和自己的 key，点 Connect。它会自己找模型、逐个测试、分配工作。",
      "没有网也能打开。Project 页不用模型也能做完；Same、Doc、Deck 写字时要模型。"),
    pic("connect.png", "填一次地址和 key，模型自动找好并测试（图里是示例地址）", .8),
    C("key 是自己的", "每个人用自己的 key，不要发给别人，也不要写进资料里。程序不会把 key 写进文件或过程记录。"),
    H1("照着做：五步"),
    H2("第 1 步：说清楚写的是谁、什么事"),
    P("点左边的 Same，新建项目。这句话决定从资料里挑哪些内容，所以要写人、岗位、时间范围和重点。"),
    pic("01-new.png", "新项目。一个项目放一个人或一件事的资料", .85),
    H2("第 2 步：放资料"),
    P("Word、Excel、PPT、PDF、图片、邮件、压缩包都可以直接拖进来。旧格式（doc、xls、ppt）会用本机的 Office 转换。文件里的图片会自动取出来，请把图片说明改清楚，放的位置才准。"),
    P("超过 60 行的数据表会放进本机数据库，页面上标着「数据表，用 SQL 算」。模型只看列名、范围和几个例子，写出问题，由数据库算出答案。文件可以到 3 GB。"),
    pic("03-papers.png", "资料放好以后。绿色标签的是数据表"),
    H2("第 3 步：看它读到了什么（可以跳过）"),
    P("点「先读资料」，再点「看读到的内容」。每个数据库问题都能打开看 SQL 和结果。数字不对，就在这里先发现。"),
    pic("04-facts.png", "问数据库的问题，每一条都能看到 SQL 和答案"),
    H2("第 4 步：放样例，写要求"),
    P("样例是一份做好的 PowerPoint、Excel 或 Word。放一次就会记住，以后的项目直接选。要求写一到三句：是什么文件、给谁看、讲多久、重点是什么。"),
    pic("02-ready.png", "样例选好、要求写好，就可以点「照着做」"),
    H2("第 5 步：看结果，补上只有你知道的"),
    P("做完会显示每一页的图和检查结果。先看「要你放的照片」和「只有你知道，请补上」，再下载。"),
    pic("05-result.png", "结果和检查。点图可以放大"),
    H1("真实跑过的例子"),
    P("下面都是示例数据，公司和人名是虚构的。原始文件和要求可以照着再做一遍。"),
    "EXAMPLE",
    H1("要求怎么写"),
    P("好的要求说四件事：文件是什么、听众是谁、多长、重点和底线。下面的句子可以直接复制，改掉括号里的内容。"),
    table("可以直接用的要求", ["场景", "要放的资料", "要求（复制后改）"], [
        ["转正答辩", "日报、周报、个人信息、项目照片；样例用公司答辩模板", "（姓名）的转正答辩胶片，讲 15 分钟，听众是主管、导师和 HRBP。按模板填写，结论先行，用数字和项目说话，不足要诚实。"],
        ["新员工宣传", "周报、荣誉、照片；样例用同事做过的宣传", "给（部门）同事看的优秀新员工宣传，主角是（姓名）。讲清楚他是谁、学了什么、做了哪些项目、带给团队什么、下一步去哪里。"],
        ["培训计划和月报", "日报、周报；样例用同事的 Excel 计划表", "（姓名）的入职培训计划与月度报告，第 1、2 个月。照这个工作簿的格式做我自己的一份。"],
        ["数据分析胶片", "一张明细表和会议要点；样例用上个月的胶片", "（主题）月度分析胶片，给（主管）看，讲 10 分钟。结论先行，指出最高和最低，最后给出要批的决定。"],
        ["流程培训", "流程文件、操作指导；样例用部门胶片", "给新同事的培训胶片，8 到 10 页：（流程）是什么、怎么走、每一步谁负责、材料要准备什么。"],
        ["会议纪要", "录音文字；样例用部门的纪要", "整理成纪要。没有说清楚的责任人和时间写「待确认」。"]], [.7, 1.3, 2.2]),
    C("改一次，记住", "看过结果后，在样例下面写一句「每次都要注意」，例如：不要写同事的工号；每页标题写结论。以后用这个样例都会照做。"),
    H1("怎么看检查结果"),
    table("每一栏的意思", ["显示的字", "意思", "你要做什么"], [
        ["检查通过", "没有丢内容，样例的内容没有留下", "看一遍图，下载"],
        ["要你放的照片", "文件里有虚线框，写着要什么照片", "在 PowerPoint 里换成照片"],
        ["只有你知道，请补上", "资料里没有，也没有猜", "补在资料里再做一次，或直接改文件"],
        ["去掉了：资料里没有依据", "模型写了一个数，但在资料里找不到", "数是对的就把来源放进资料"],
        ["放不下，没有画出来的", "这一页没有空位了", "在要求里说少几件事，或允许加页"]], [1.1, 1.6, 1.5]),
    H1("模型看到的提示词"),
    P("每次做完都可以下载「过程记录」：用了哪些文件、每一次提问的完整提示词、模型的回答、用时和检查结果。主要有五种提问。"),
    table("五种提问", ["顺序", "问什么", "守住的规则"], [
        ["1 查数据", "看列名和范围，写 8 到 14 条 SELECT", "只能读；比例要按数量加权；说明排除了什么"],
        ["2 收集事实", "逐行读资料，记下事实和它在第几行", "数字和日期照抄；计划就写计划，估算就写估算"],
        ["3 定页面", "样例的每一页放什么，哪些页不要", "一页一个结论；照片、日期等只有本人知道的列出来问"],
        ["4 写每一页", "每个文字框、表格、图表写什么", "不超过能放下的字数；每一句说明依据哪条事实"],
        ["5 改正", "没有依据的数字、放不下的句子，退回一次", "改不好就去掉，并写在结果里"]], [.7, 1.5, 1.9]),
    H1("常见问题"),
    table("遇到问题先看这里", ["情况", "怎么办"], [
        ["页面说没有连上模型", "回到 Deck 页左下角重新 Connect。公司网络要连 VPN"],
        ["样例放不进去", "ppt、xls、doc 先另存为 pptx、xlsx、docx；有密码的先去掉"],
        ["没有页面预览图", "电脑上要有 PowerPoint 或 LibreOffice。文件本身是完整的，可以先下载"],
        ["字太小", "这一页内容多。在要求里写「每页最多 3 点」，再做一次"],
        ["图片放错地方", "把图片说明写清楚，例如「11 月 5 日，机房冷却管路」"]], [1, 2]),
    H1("资料安全"),
    L("资料、样例和结果都存在这台电脑上，页面只在本机打开。", "公司资料只发给昇腾模型。换成其他模型时，这一页会停下来说明原因。",
      "数据库只能读，不能改；模型看不到整张表。", "给别人样例以前，先看里面有没有客户名字。"),
]

EN = [
    H1("One minute"),
    P("deck-engine turns your papers into finished files on your own computer. You give three things: ==papers== (what to say), a ==sample== (what it looks like) and ==one request== (who it is for)."),
    table("What you want and where to go", ["What you have", "What you want", "Page"], [
        ["Weekly reports, a CV, photos and a deck somebody else finished", "A deck in the same format with your content", "Same"],
        ["One very large Excel or CSV", "The numbers worked out, then slides", "Same (it asks the table with SQL)"],
        ["A finished Excel plan", "Your own plan in that format", "Same"],
        ["A transcript or meeting notes", "Minutes or a report in the company form", "Doc, or Same"],
        ["PO, BOQ, SOW, survey forms", "A review deck such as DTRb", "Project"],
        ["Only a topic and no sample", "A deck from the general templates", "Deck"]], [1.5, 1.3, 1.1]),
    C("The one rule", "Papers give the content, the sample gives the format. Names, numbers and photos of the sample never appear in your file."),
    H1("First start"),
    L("Open NetieDeck.exe (or run `studio.cmd` in the repository). The browser shows `http://127.0.0.1:8795`. Only this computer can open it.",
      "Press the model button at the bottom left, fill in the address of the Ascend Model Plaza and your own key, press Connect. It finds the models, tests each one and gives them jobs.",
      "It opens without a network. Project works to the end without a model. Same, Doc and Deck need one to write."),
    pic("connect.png", "Address and key once; the models are found and tested (example address)", .8),
    C("Your key is yours", "Everybody uses their own key. Do not send it to anyone or put it in the papers. The program never writes it into a file or a record."),
    H1("Same format in five steps"),
    H2("Step 1: say who or what it is about"),
    P("Press Same on the left and start a project. This sentence decides what is picked from the papers, so name the person, the job, the period and the point."),
    pic("01-new.png", "A new project. One project holds the papers of one person or one matter", .85),
    H2("Step 2: drop the papers"),
    P("Word, Excel, PowerPoint, PDF, pictures, mail and zip files can all be dropped. Old formats (doc, xls, ppt) are converted by the Office on your computer. Pictures inside the files are taken out by themselves. Write a clear line for each picture, so it lands in the right place."),
    P("A table with more than 60 rows goes into a database on this computer and gets the green label. The model sees only the column names, the ranges and a few values. It writes the questions and the database gives the answers. Files can be up to 3 GB."),
    pic("03-papers.png", "Papers in place. The green label marks a data table"),
    H2("Step 3: look at what was read (optional)"),
    P("Press Read, then look at the content. Every question to the database opens with its SQL and its result. A wrong number is best found here."),
    pic("04-facts.png", "Questions to the database, each with SQL and answer"),
    H2("Step 4: choose the sample, write the request"),
    P("A sample is a finished PowerPoint, Excel or Word file. Drop it once and it is remembered for every project. The request takes one to three sentences: what the file is, who will see it, how long, what matters most."),
    pic("02-ready.png", "Sample chosen, request written, ready to press Make"),
    H2("Step 5: check the result and add what only you know"),
    P("You see every page and the result of the checks. Look first at the photos you should add and the things only you know, then download."),
    pic("05-result.png", "The result and its checks. Click a page to enlarge it"),
    H1("Examples that were really run"),
    P("Example data only; companies and people are invented. You can repeat them with the same files and requests."),
    "EXAMPLE",
    H1("How to write the request"),
    P("A good request says four things: what the file is, who sees it, how long, and what matters. Copy a line and change the words in brackets."),
    table("Requests you can copy", ["Case", "Papers and sample", "Request (copy and change)"], [
        ["Probation defence", "Daily and weekly reports, personal details, project photos; sample: the company template", "Probation defence of (name), 15 minutes, for the manager, the mentor and HR. Follow the template, conclusion first, use figures and projects, be honest about weaknesses."],
        ["New colleague poster", "Weekly reports, awards, photos; sample: a poster a colleague made", "Poster of an excellent new colleague for (department). Who (name) is, what was learned, which projects, what the team gained, what comes next."],
        ["Training plan and report", "Daily and weekly reports; sample: a colleague's Excel plan", "Onboarding plan and monthly report of (name), months 1 and 2. Make my own version in the format of this workbook."],
        ["Data analysis deck", "One detail table and meeting notes; sample: last month's deck", "Monthly analysis of (topic) for (manager), 10 minutes. Conclusion first, name the highest and the lowest, end with the decisions to approve."],
        ["Process training", "Process documents; sample: a department deck", "Training deck for new colleagues, 8 to 10 pages: what (process) is, how it runs, who does each step, what to prepare."],
        ["Minutes", "Transcript; sample: the department's minutes", "Write the minutes. Where nobody named an owner or a date, write to be confirmed."]], [.7, 1.3, 2.2]),
    C("Say it once", "After you see a result, write one line under the sample, for example: no staff numbers; every title states the conclusion. Every later file from this sample follows it."),
    H1("How to read the checks"),
    table("What each line means", ["On the page", "Meaning", "What to do"], [
        ["Check passed", "Nothing was lost and nothing of the sample is left", "Look through the pages and download"],
        ["Photos to add", "The file has a dashed frame that says which photo", "Put the photo there in PowerPoint"],
        ["Only you know", "Not in the papers and not guessed", "Add it to the papers and run again, or edit the file"],
        ["Taken off: no evidence", "The model wrote a number that the papers do not have", "If it is right, add its source to the papers"],
        ["No room", "The page had no space left", "Ask for fewer points or allow more pages"]], [1.1, 1.6, 1.5]),
    H1("The prompts the model sees"),
    P("After every run you can download the record: the files used, the complete prompt of every question, the answers, the time and the checks. There are five kinds of question."),
    table("Five kinds of question", ["Order", "What is asked", "Rules that hold"], [
        ["1 Data", "Look at columns and ranges, write 8 to 14 SELECT statements", "Read only; rates are weighted; what was left out is said"],
        ["2 Facts", "Read the papers line by line, note facts and their lines", "Figures and dates copied exactly; a plan is a plan, an estimate is an estimate"],
        ["3 Pages", "What each page of the sample carries, which pages go", "One message per page; what only the person knows becomes a question"],
        ["4 Writing", "Words, rows and numbers for every box, table and chart", "Not longer than the box holds; each line names its facts"],
        ["5 Repair", "Numbers without evidence and lines that do not fit go back once", "What is still wrong is left out and reported"]], [.7, 1.5, 1.9]),
    H1("Common problems"),
    table("Look here first", ["What you see", "What to do"], [
        ["The page says no model is connected", "Go to Deck, bottom left, and Connect again. The company network needs VPN"],
        ["A sample is refused", "Save ppt, xls or doc as pptx, xlsx or docx; take off the password"],
        ["No preview pictures", "The computer needs PowerPoint or LibreOffice. The file itself is complete"],
        ["Text is too small", "The page carries much. Add: at most 3 points a page, and run again"],
        ["A picture is in the wrong place", "Write a clear line for it, for example: cooling pipes in the hall, 5 November"]], [1, 2]),
    H1("Safety"),
    L("Papers, samples and results stay on this computer. The page opens only here.", "Company papers go only to Ascend models. With another model this page stops and says why.",
      "The database can only be read. The model never sees a whole table.", "Before you share a sample, check it for customer names."),
]


def example(zh: bool):
    import json
    runs = json.loads((HERE / "runs.json").read_text("utf-8"))
    out = []
    for r in runs:
        t = r["zh" if zh else "en"]
        out += [H2(t["title"]), table(t["title"], ["项目" if zh else "Item", "内容" if zh else "Content"], t["rows"], [.6, 2.6])]
        out += [pic(p["file"], p["zh" if zh else "en"], p.get("width", 1)) for p in r["pics"]]
    return out


def spec(zh: bool) -> dict:
    body = [y for x in (ZH if zh else EN) for y in (example(zh) if x == "EXAMPLE" else [x])]
    return {"kind": "doc", "meta": {"lang": "zh" if zh else "en", "title": "deck-engine 使用指南" if zh else "deck-engine user guide", "short_title": "deck-engine 使用指南" if zh else "deck-engine user guide",
                                    "subtitle": "资料、样例、一句要求" if zh else "Papers, a sample, one request", "org": "NetieDeck", "date": "2026年12月" if zh else "December 2026",
                                    "source": "示例数据，非真实数据" if zh else "Example data, not real"},
            "style": {"pack": "memo"}, "body": body}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--out", default=str(HERE))
    o = Path(a.parse_args().out)
    o.mkdir(parents=True, exist_ok=True)
    from deck_engine import engine
    for zh in (True, False):
        r = engine.render(spec(zh), formats=("pdf", "docx"))
        for k, v in r["files"].items():
            if k.endswith((".pdf", ".docx")):
                (o / f"Deck-Engine-Guide-{'zh' if zh else 'en'}{Path(k).suffix}").write_bytes(v)
        print("zh" if zh else "en", {k: len(v) for k, v in r["files"].items()}, [f for f in r["report"].get("findings", []) if f.get("level") == "fail"][:5])
