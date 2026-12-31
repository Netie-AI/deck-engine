"""The user guide and the demo script in Chinese and English, made by deck-engine itself from this file and pics/.
    python docs/guide/build.py [--out DIR]     -> Deck-Studio-Guide-zh, -en and Demo-Script-zh, -en as .docx and .pdf
Every company, person and number in it is invented. The pictures are the real pages with the examples that come with the app
(deck_engine/studio/work/demos), so anybody can repeat each of them."""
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
    return {"type": "image", "src": str(f), "licence": "own", "caption": caption, "ratio": round(h / w, 4), "width": width}


def table(caption, cols, rows, widths=None):
    ks = "abcdefgh"
    return {"type": "table", "caption": caption, "columns": [{"key": ks[i], "label": c, "width": (widths or [1] * len(cols))[i]} for i, c in enumerate(cols)], "rows": [dict(zip(ks, r)) for r in rows]}


def case_zh(n, title, files, say, answers, then, name, note, width=1.0):
    return [H2(f"例 {n}：{title}"), table(f"例 {n} 照着做", ["步骤", "做什么"], [["放资料", files], ["打字", f"「{say}」"], ["回答问题", answers], ["做好后接着说", then]], [.8, 4]), P(note), pic(name, f"例 {n} 做出来的文件", width)]


def case_en(n, title, files, say, answers, then, name, note, width=1.0):
    return [H2(f"Example {n}: {title}"), table(f"Example {n} step by step", ["Step", "What to do"], [["Drop the papers", files], ["Type", f'"{say}"'], ["Answer", answers], ["Then say", then]], [.8, 4]), P(note), pic(name, f"The file of example {n}", width)]


ZH = [
    H1("一分钟上手"),
    L("打开 Deck Studio。第一次先把昇腾模型广场的 key 粘进首页的「连接昇腾模型」，等到「已连上」。", "把资料拖进输入框。Word、Excel、PPT、PDF、照片、邮件、压缩包都可以，一次放多少份都行。", "用自己的话打一句要做什么，按发送。写得随便也没关系。", "看一眼它理解得对不对，点「开始做」。问题可以不答。", "做好后点「看和改」，点图形换样式，或者打字说哪里要改，然后下载。"),
    pic("play/home-zh.jpg", "首页。只有一个输入框，下面的示例点一下就能试"),
    C("不会写要求也没关系", "先点一个示例，按发送，走一遍就会了。示例里的公司、人和数字都是编的。"),
    H1("一句话怎么说"),
    P("不用写长提示词。说清一件事就够：要做什么。给谁看、讲多久、重点是什么，它缺了会问你。"),
    table("随便说也能听懂", ["你打的字", "它会怎么做"], [
        ["帮我做dtrb", "用「交付技术评审」技能做胶片，问你评审阶段，并问要不要放进一个项目"],
        ["这个月人力分析，给领导看", "先用数据库算清楚表格，再做结论先行的胶片"],
        ["三家比一下 给个推荐 word就行", "把报价换到同一口径，写一份 Word，开头就是推荐"],
        ["把聊天整成 excel action list，谁做什么几时", "做一张行动表，没有人负责的留空，不会替你编"],
        ["照着这个样例，做我的", "借样例的格式，内容全部换成你的。Office、WPS、PDF、截图、网页都能当样例"],
        ["照着这个 PDF 做一份水泵的，上网查资料", "没有资料也行：上网查，每个网页都列出来。只发出你打的字"],
        ["用这些数据做个看板", "做一个能筛选、能导出的小应用"]], [1.6, 2.6]),
    C("想更准一点", "多说半句：给谁看、多长时间、最想让他决定什么。例如「给交付主管看，10 分钟，要他批夜班岗位」。"),
    H1("五步，每一步看什么"),
    H2("第 1 步：放资料，打一句话"),
    pic("ask.jpg", "资料已经放好，话也写好了，按发送", .85),
    H2("第 2 步：确认"),
    P("它先说自己的理解：做成什么、什么样子、用哪几份资料、用哪个技能。不对就点一下改掉。最多问三个问题，点选项或者自己写，不答也能做。"),
    pic("play/plan-zh.jpg", "确认卡。做成什么、样子、资料都可以点着改", .85),
    H2("第 3 步：开始做"),
    P("下面会一直显示做到哪一步。可以去做别的事，也可以开新对话同时做另一份。"),
    H2("第 4 步：看结果"),
    pic("play/result-zh.jpg", "结果卡。能看、能改、能下载，还没改好的会列出来", .85),
    L("「检查通过」：没有字放不下、没有看不清，数字都能在资料里找到。", "「去掉了」：资料里没有依据的内容，已经拿掉，点开能看到是哪几条。", "「只有你知道」：回一句话，它会补进去。"),
    H2("第 5 步：改"),
    P("==点图形换样式==：打开「看和改」，点页面上任何一个图、表或流程，右边会列出同一类的其他画法，点一下就换，数字和文字不变。"),
    pic("play/swap-zh.jpg", "点了柱状图，右边给出折线图、面积图、表格等", .9),
    pic("swapped.jpg", "换成折线图以后，几秒钟就好", .9),
    P("==打字改==：说第几页、怎么改。每次修改都会留一个新版本，旧的还在。"),
    table("常用的修改说法", ["说法", "结果"], [
        ["第 3 页换成折线图", "只换画法，数字不变"], ["第 4 页太满，拆成两页", "分成两页，各有自己的标题"], ["第 2 页加上值班漏看告警的教训", "从资料里找到这件事，写进第 2 页"],
        ["删掉第 5 页", "直接删掉"], ["换个样子", "内容不变，图形、排版、配色换一套"], ["再写一份 Word 自评报告", "用同样的资料另做一份文件"]], [1.6, 2.2]),
    H1("八个完整例子"),
    C("更多例子", "左边菜单的「示例和教程」里有 33 个，带要打的话、资料和做好的成品，还有一本每页都有标注的教程。"),
    P("每个例子的资料都在演示包的「示例资料」里，也可以在首页直接点。下面写了放什么、打什么字、怎么回答、接着说什么。"),
    *case_zh(1, "表格变汇报胶片", "工时明细 2026.csv、例会要点.md", "这个月人力分析，给领导看", "给谁看：交付主管，只有 10 分钟", "「第 3 页换成折线图」「换个样子」「用这些数据做个看板应用」", "result-a.jpg", "表格会先放进本机数据库，用 SQL 算总数、趋势、占比和差额，再画成图。怎么算的，在结果卡的「过程」里能看到。"),
    pic("app.jpg", "同样的资料做成的看板应用", .8),
    *case_zh(2, "流程文件变培训胶片", "变更管理办法 V2.3.md", "帮我做个培训ppt，给新人讲这个流程", "给谁听：第一次提变更的新同事", "「第 4 页太满，拆成两页」「写一份一页的 Word 操作卡」", "result-b.jpg", "资料里没有什么数字，也不会全是箭头和图标：判断流程、泳道图、鱼骨图、对照表按内容选，同一种画法不会连着出现。"),
    pic("card.jpg", "接着做的一页操作卡", .5),
    *case_zh(3, "项目资料变评审胶片（DTRb）", "合同、BOQ、SOW、工勘表、SRB 纪要、风险清单等 12 份，一起拖进来", "帮我做dtrb", "评审阶段：首次评审。提示「放进一个项目」时点新建项目", "「这个项目最大的风险是什么？」「把风险和责任人做成 Excel 台账」", "result-c.jpg", "几份资料说法不一样时会摆出来，例如 SOW 写 9x5、标书答 7x24。没有的资料会标出来，不会补一个数。"),
    pic("register.jpg", "接着做的风险台账", .8),
    *case_zh(4, "周报变转正答辩", "林示例 周报合集.md", "转正答辩胶片", "给谁看：主管和导师，讲 15 分钟", "「第 2 页加上线上值班漏看告警的教训」「再写一份 Word 自评报告」", "result-d.jpg", "没达标的事会照实写，例如压测 1.8 秒没到 1.5 秒的目标，并写清原因和什么时候复测。"),
    *case_zh(5, "照着别人的样例做", "述职胶片 样例.pptx、我的周报.md", "照着这个样例，做我的", "不用回答", "「第 3 页：标题写短一点」", "result-e.jpg", "说「照着」「一样的格式」「同款」都行。样例可以是 PDF、截图、WPS、旧 Office 或网页，会先重做成能编辑的文件。样例里别人的名字、数字、照片不会留在你的文件里。样例用过一次就存在「成果和模板」，下次直接选。"),
    *case_zh(6, "录音文字变纪要", "周会录音转写.txt", "写个纪要", "不用回答", "「待办再做一张 Excel 表」", "result-f.jpg", "决定、待办、还没定的事分开写。没有人认领的待办不会替你安排人。", .8),
    *case_zh(7, "明细变分析表和看板", "工时明细 2026.csv", "按部门分析这一年的工时，看哪里在涨，做成表格", "已经替你选好：看实际工时、先按部门、涨 20% 标红。不对再改", "「看板」打开网页版，「细调」改问题的答案", "book.jpg", "每个数从数据库算一遍，再和 Excel 里的公式逐格对。对不上就不给你文件。没有模型也能做。"),
    pic("dash.jpg", "同一份数的看板，一个网页文件，断网也能看", .85),
    *case_zh(8, "一句话变海报", "不用资料，有照片可以放一张", "做张海报「十分钟写好周报」，换行写时间、地点", "不用回答", "「换成蓝色」「手机尺寸」「做成会动的」", "poster.jpg", "海报上只写你说的字，做完再从图上读回来核对。能下载图片、PDF 和能改字的 PowerPoint。没有模型也能做。"),
    H1("整份换风格、密排、存成做法"),
    P("内容定了再选样子。结果卡下面有几个风格，封面和内页画的都是你自己的内容；点一个，整份一起换，字和数字不变，这个项目以后都用它。"),
    pic("play/styles.jpg", "同一份胶片的四个风格：一行是一个，字和数字一样", .95),
    P("==密排==：在确认卡「排法」一行点「密排」，资料的每一节、每张表都会有位置，适合作业页和专项汇报，比普通多等几分钟。"),
    P("==存成做法==：每个月都要交的胶片，做好后点「存成做法」。下个月放新资料，选这个做法，页和风格都一样。导出给同事的小文件里没有标题、文件名和数字。"),
    P("==数据多一项也不怕==：原来画五步，这次有六步，就画六步，下面的说明也跟着变成六张。放不下会告诉你，不会偷偷删掉。"),
    pic("play/grow.jpg", "左边五步，右边六步：图和说明一起长", .95),
    H1("想自己动手细调"),
    P("平时不用管左边的「精细编辑」。结果卡上点「细调」，会直接打开对应的编辑页，内容都在。胶片、文档、表格、应用、海报和视频各有一页，左边的菜单每页都一样。"),
    H1("项目、对话和记忆"),
    P("一个项目放一件事的全部资料。一个项目里可以有很多对话：一个做胶片，一个写纪要，一个做台账。它们共用资料、样子和记忆。"),
    pic("project-ask.jpg", "说「帮我做dtrb」，它会问要不要放进项目里做", .85),
    pic("project.jpg", "项目页：对话、资料、成果、记忆都在一起", .85),
    table("记忆分两层", ["放在哪里", "记什么", "谁能用到"], [["记忆（左边「技能、记忆、连接」里）", "关于你的：岗位、写法习惯，例如「标题写结论」", "所有对话和项目"], ["项目里的记忆", "这件事的：范围、决定、分工、还没定的事", "只有这个项目，不会串到别的项目"]], [1.2, 2.2, 1.5]),
    pic("memory.jpg", "项目的记忆。做完一件事会自动记几条，说「记住……」也行，每条都能删", .85),
    H1("技能和连接"),
    P("技能说明一类文件怎么做：讲哪几页、要问什么、有哪些规矩。自带十九个，可以改成你们团队的做法，也可以用一句话教一个新的，或者从文件、网址装一个。"),
    pic("play/skills-zh.jpg", "技能页。都是文字，看得懂，改得了", .85),
    P("连接用来拿资料：本机文件夹、内部接口、网页、公司提供的 MCP 服务。只读取，不会往里面写，每次拿什么都由你点。"),
    pic("play/connect-zh.jpg", "连接页。上面粘贴 key，下面「更多」里是拿资料的地方", .85),
    H1("哪些事它不会做"),
    L("==不编数字==。每个数字要在资料里找得到，或者由系统用资料里的数字算出来并写明算式。找不到就去掉，并告诉你。", "==不替你拍板==。说法不一致、没有定的事会列出来，等你回一句。", "==不发到外面==。资料、文件和记忆都在你自己的电脑上，只有写内容时会把需要的文字发给你选的模型。"),
    C("公司内容只用昇腾模型", "连接页里还有其他模型，那是给非公司内容用的。key 每人用自己的，不要发给别人，也不要写进资料里。"),
    H1("常见问题"),
    table("遇到问题先看这里", ["现象", "怎么办"], [
        ["左下角显示没有连上模型", "点左下角那一行，再粘一次 key。不通多半是没有连公司网络，卡片上会写原因"],
        ["页面太空或太满", "说「第几页太空，加上……」或「第几页太满，拆成两页」"],
        ["图形不喜欢", "点那个图，右边选一种；想整份都换就说「换个样子」"],
        ["数字不对", "点开结果卡的「过程」看它从哪里来的。资料里就是错的，改资料再做一次"],
        ["内容漏了", "看「去掉了」那一栏，或者直接说「加上……」"],
        ["想在 PowerPoint 里改", "可以。文字、表格和大部分图表都是原生的，直接双击改"]], [1.2, 2.6]),
]

EN = [
    H1("Start in one minute"),
    L("Open Deck Studio. The first time, paste your Ascend model plaza key into Connect the Ascend models on the home page and wait for Connected.", "Drop your papers into the box: Word, Excel, PowerPoint, PDF, photos, mails or a zip, as many as you have.", "Type one line in your own words and press send. Clumsy is fine.", "Check what it understood and press Make it. You may skip the questions.", "Open View and change, click a visual to swap it or type what to change, then download."),
    pic("play/home-en.jpg", "The front page: one box, and examples ready to try"),
    C("No idea what to type?", "Click an example and press send. Every company, person and figure in the examples is invented."),
    H1("What to type"),
    P("There is no prompt to learn. Say what you need. If the reader, the length or the point is missing, it asks."),
    table("Loose words are enough", ["You type", "What happens"], [
        ["need slides for tobias on the roll out, where are we and what does he need to decide", "A short deck that ends with the decisions"],
        ["compare the three quotes and recommend, word is fine", "Offers on the same basis, a Word note that opens with the recommendation"],
        ["same format as this PDF, about pumps, search online", "No papers needed: it searches, lists every page, and sends only the words you typed"],
        ["turn this chat into an excel action list", "A table with owner and date; what nobody took stays empty"],
        ["same format as this sample, my content", "The look of the sample, all content yours"],
        ["make a dashboard from this data", "A small app with filters and exports"]], [1.8, 2.4]),
    H1("The five steps"),
    H2("Steps 1 and 2: send, then check the card"),
    P("The card says what will be made, in which look, from which papers and with which skill. Click to change any of it. At most three questions; answers are optional."),
    pic("play/plan-en.jpg", "The plan card", .85),
    H2("Steps 3 and 4: make, then read the result"),
    pic("play/result-en.jpg", "The result card", .85),
    L("Checked: nothing overflows, everything is readable, every figure stands in your papers.", "Left out: lines without a source in the papers. Open it to see which.", "Only you know: reply in one line and it is added."),
    H2("Step 5: change it"),
    P("==Click a visual== and pick another form of the same content: the figures and words stay."),
    pic("play/swap-en.jpg", "A column chart is selected; line, area and table are offered", .9),
    P("==Or type it.== Every change is a new version, the old one stays."),
    table("Changes people ask for", ["You type", "Result"], [["page 3 as a line chart", "Only the form changes"], ["page 4 is too full, split it into two", "Two pages, each with its own title"], ["remove page 5", "Gone"], ["another look", "Same content, other visuals, layout and colours"], ["write a one page Word note with the three decisions", "A second file from the same papers"]], [1.8, 2.2]),
    H1("Complete examples"),
    C("More", "Examples and guide, in the menu on the left, has 33 of them with the words, the papers and the finished files, and a guide with marked pictures."),
    P("The papers are in the demo pack and on the front page. The first example is in English; the others use Chinese papers and work in the same way."),
    *case_en(1, "Rollout status for a sponsor", "Quillboard_rollout_plan.docx, readiness_tracker.xlsx, email_thread.txt", "need slides for tobias on the quillboard roll out, 6 offices, where are we and what does he need to decide. keep it short pls", "Both dates stay open", '"another look", "write a one page Word note with the three decisions"', "result-r.jpg", "The plan and the mails disagree on one go-live date. The deck shows both and asks for the decision instead of picking one."),
    *case_en(2, "Timesheet to a report deck", "工时明细 2026.csv, 例会要点.md", "这个月人力分析，给领导看", "The delivery head, ten minutes", '"第 3 页换成折线图" (page 3 as a line chart)', "result-a.jpg", "The table goes into a local database first. Totals, trends, shares and gaps are calculated there, then drawn."),
    *case_en(3, "Project papers to a delivery review", "12 papers: contract, BOQ, SOW, survey, minutes, risks", "帮我做dtrb", "First review; accept the new project it offers", '"把风险和责任人做成 Excel 台账" (risks and owners as a workbook)', "result-c.jpg", "Where papers contradict each other, the page shows both. What is missing is marked, never filled in."),
    *case_en(4, "Process rules to a training deck", "变更管理办法 V2.3.md", "帮我做个培训ppt，给新人讲这个流程", "People who raise a change for the first time", '"第 4 页太满，拆成两页" (split page 4)', "result-b.jpg", "Few figures in the papers do not mean arrows on every page: decision flow, swimlane, fishbone and tables are chosen by content."),
    *case_en(5, "Same format as a sample", "述职胶片 样例.pptx, 我的周报.md", "照着这个样例，做我的", "None", '"第 3 页：标题写短一点" (shorter title on page 3)', "result-e.jpg", "A PDF, a screenshot, a WPS or old Office file or a web page works too: it is rebuilt as an editable file first. No name, figure or photo of the sample stays. The sample is kept under Results and templates for next time."),
    *case_en(6, "A list of hours to a workbook and dashboard", "工时明细 2026.csv", "按部门分析这一年的工时，看哪里在涨，做成表格", "Already picked for you: actual hours, by team first, red from 20 percent", "Dashboard opens the web page, Fine-tune changes an answer", "book.jpg", "Every figure is worked out in a database and compared with its Excel formula. One difference and there is no file. Works without a model."),
    *case_en(7, "A line to a poster", "None; one photo if you have it", "做张海报「十分钟写好周报」 and a line each for time and place", "None", '"make it blue", "phone size", "make it move"', "poster.jpg", "Only your words are on it, and they are read back from the finished picture. Picture, PDF and an editable PowerPoint. Works without a model."),
    H1("Another design, dense pages, recipes"),
    P("Settle the content, then the look. Under the result are several designs drawn on your own cover and pages. Click one: the whole deck changes, words and figures stay, and the project keeps it."),
    pic("play/styles.jpg", "One deck in four designs, one per row: same words, same figures", .95),
    P("==Dense==: on the plan card, in the row Layout, choose Dense. Every section and table of your papers gets a place. It takes a few minutes more."),
    P("==Save as a recipe==: for a deck you owe every month. Next month add the new papers and choose the recipe: same pages, same design. The file for a colleague holds no title, file name or figure."),
    P("==One item more is fine==: drawn for five steps, six this time, so six are drawn, with six notes under them. What does not fit is said, never dropped."),
    pic("play/grow.jpg", "Five steps on the left, six on the right: the drawing and the notes grow together", .95),
    H1("Working by hand"),
    P("You do not need the Editors on the left for everyday work. Fine-tune on a result opens the right one with everything in it. The menu on the left is the same on every page."),
    H1("Projects, chats and memory"),
    P("A project holds all papers of one matter. It can have many chats, and they share papers, look and memory. Your own memory (role, habits) is used everywhere; a project's memory (scope, decisions, owners, open points) stays in that project."),
    pic("project.jpg", "A project: chats, papers, results and memory in one place", .85),
    H1("Skills and connections"),
    P("A skill says how one kind of file is made: pages, questions, rules. Nineteen are built in. Change them, teach a new one in a line, or add one from a file or a link. Connections fetch papers from folders, internal interfaces, web pages and MCP services. They only read."),
    H1("What it will not do"),
    L("==Invent figures.== Each one stands in your papers, or was worked out from them with the sum shown.", "==Decide for you.== Contradictions and open points are listed for you to settle.", "==Send your files around.== Papers, results and memory stay on your computer; only the text needed for writing goes to the model you chose."),
    C("Company content: Ascend models only", "Other providers under Connections are for other content. Everybody uses their own key."),
]

DEMO_ZH = [
    H1("演示前 30 分钟"),
    L("连好公司网络，打开 Deck Studio，在「连接」里点「再找一次」，看到「已连上」。", "把例 3（帮我做dtrb）从头到尾走一遍，留在页面上备用。", "把演示包里「成品」文件夹打开放在旁边。网络或模型出问题时直接打开成品讲。", "关掉其他窗口和通知，浏览器放大到 110%。"),
    C("时间要先量一次", "截图里的用时是用测试模型量的（一份 5 到 12 页的胶片大约 1 到 2 分钟）。昇腾模型要多久，请在彩排时记下来，再决定现场做几份。"),
    H1("十分钟怎么讲"),
    table("演示流程", ["时间", "做什么", "打的字", "说什么"], [
        ["0:00", "打开首页", "", "写胶片最花时间的是整理资料和排版。这个工具在自己电脑上做这两件事，人只做判断。"],
        ["1:00", "点「项目资料变评审胶片」，按发送", "帮我做dtrb", "十二份资料一起放进去，只打了五个字。它自己认出是评审，问我要不要放进项目。"],
        ["2:00", "选「首次评审」，新建项目，点「开始做」", "", "等的时候开第二个对话，两件事同时做。"],
        ["2:30", "新对话，点「表格变汇报胶片」，按发送，开始做", "这个月人力分析，给领导看", "这是一张一千多行的明细表，它先用数据库算，再画图。"],
        ["4:30", "回到第一份，看结果，点开服务级别那一页", "", "SOW 和标书说法不一样，它没有替我选，而是摆出来让我定。"],
        ["6:00", "点「看和改」，点一个图，换一种画法", "", "数字不变，几秒钟换好。下载以后在 PowerPoint 里也能改。"],
        ["7:00", "问一个问题", "这个项目最大的风险是什么？", "同一份资料还能直接问，回答下面有依据。"],
        ["8:00", "再要一份文件", "把风险和责任人做成 Excel 台账", "同一个项目，胶片、台账、纪要用的是同一份资料，说法不会打架。"],
        ["9:00", "打开「过程」和「去掉了」", "", "每个数字从哪里来都查得到，没有依据的已经去掉。"],
        ["9:40", "收尾", "", "想请您定两件事：先在哪个团队试用，谁来确认各团队的模板。"]], [.5, 1.7, 1.3, 2.6]),
    H1("领导可能会问"),
    table("问答准备", ["问题", "回答"], [
        ["公司资料会不会传出去？", "资料和文件都在本机。写内容时只把需要的文字发给昇腾模型广场，用自己的 key。"],
        ["数字会不会编？", "每个数字要在资料里找得到，或者由系统算出来并写明算式，找不到就去掉并列出来。但资料本身错了，它看不出来，还要人核对。"],
        ["各团队格式不一样怎么办？", "放一份做好的样例，说「照着这个做」。团队的规矩写成技能，大家共用。"],
        ["能省多少时间？", "现在只有示例的用时，没有真实项目的对比数据。建议先选两三份真实胶片，记下原来要多久、用它要多久。"],
        ["还有什么没验证？", "昇腾模型上的用时和质量要在公司网络里再跑一轮；下载的文件要在公司电脑的 PowerPoint 里打开看一遍。"]], [1.3, 3]),
    H1("出问题时"),
    table("备用办法", ["现象", "怎么接"], [
        ["模型很慢或不通", "切到提前做好的那个对话，或者打开「成品」里的文件继续讲"],
        ["某一页不好看", "正好演示怎么改：点图形换一种，或说「这页太满，拆成两页」"],
        ["问到没做过的文件", "请他说一句要求，当场试一次；说明第一次做的类型要人多看一眼"]], [1.2, 3]),
]

DEMO_EN = [
    H1("Thirty minutes before"),
    L("Join the company network, open Deck Studio, press Look again under Connections, wait for Connected.", "Run example 3 (帮我做dtrb) once from start to end and keep the page open.", "Open the folder with finished files next to it. If the network or the model fails, present from there."),
    C("Measure once", "The times in the pictures were taken with a test model (1 to 2 minutes for 5 to 12 pages). Note the Ascend time in your rehearsal and decide how many files to make live."),
    H1("Ten minutes"),
    table("Run sheet", ["Time", "Do", "Type", "Say"], [
        ["0:00", "Front page", "", "Most time goes into sorting papers and layout. This does both on my own computer; I keep the judgement."],
        ["1:00", "Project papers example, send", "帮我做dtrb", "Twelve papers, a few words. It saw a review and offers a project."],
        ["2:30", "Second chat, timesheet example", "这个月人力分析，给领导看", "A table of about a thousand rows: calculated in a database first, then drawn."],
        ["4:30", "Back to the first result", "", "SOW and tender answer disagree. It shows both and leaves the choice to me."],
        ["6:00", "Click a chart, pick another form", "", "The figures stay. It is also editable in PowerPoint."],
        ["7:00", "Ask", "这个项目最大的风险是什么？", "Answers come with their source."],
        ["8:00", "One more file", "把风险和责任人做成 Excel 台账", "Deck, register and minutes use the same papers."],
        ["9:30", "Close", "", "Two decisions: which team tries it first, and who confirms each team's template."]], [.5, 1.6, 1.4, 2.6]),
    H1("Likely questions"),
    table("Answers", ["Question", "Answer"], [
        ["Does company content leave?", "Papers and results stay on the computer. The text needed for writing goes to the Ascend Model Plaza with the person's own key."],
        ["Does it invent figures?", "Each figure is found in the papers or worked out with the sum shown; the rest is removed and listed. Wrong papers still need a human eye."],
        ["How much time does it save?", "There is no comparison on real projects yet. Measure two or three real decks before and after."],
        ["What is not proven?", "Time and quality on Ascend models, and a check of the files in PowerPoint on a company computer."]], [1.3, 3]),
]

BOOKS = [("Deck-Studio-Guide-zh", "zh", "Deck Studio 使用指南", "一句话加资料，做出胶片、文档、表格和小应用", ZH), ("Deck-Studio-Guide-en", "en", "Deck Studio user guide", "One line and your papers become slides, documents, workbooks and small apps", EN),
         ("Demo-Script-zh", "zh", "十分钟演示脚本", "给领导演示用：先做什么、打什么字、说什么、被问到怎么答", DEMO_ZH), ("Demo-Script-en", "en", "Ten minute demo script", "What to do, type and say, and how to answer", DEMO_EN)]


def main():
    from deck_engine import engine
    a = argparse.ArgumentParser()
    a.add_argument("--out", default="out/guide")
    out = Path(a.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for name, lang, title, sub, body in BOOKS:
        spec = {"kind": "doc", "meta": {"title": title, "subtitle": sub, "short_title": title, "lang": lang, "date": "2026-12-29", "org": ""}, "style": {"pack": "memo-red"}, "body": body}
        res = engine.render(spec, formats=("docx", "pdf", "png"))
        for k, v in res["files"].items():
            if k.endswith((".docx", ".pdf")):
                (out / f"{name}{Path(k).suffix}").write_bytes(v)
        pages = sorted(k for k in res["files"] if k.endswith(".png"))
        (out / "png").mkdir(exist_ok=True)
        for k in pages:
            (out / "png" / f"{name}-{Path(k).name}").write_bytes(res["files"][k])
        print(name, len(pages), "pages")


if __name__ == "__main__":
    main()
