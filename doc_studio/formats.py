"""The document formats the Doc Engine writes, in Chinese or English.

A format decides what the document is: its sections in order, how long each runs, what each must hold
(figures, dates, owners) and the look (doc pack) it defaults to. The section list does two jobs. The
write model gets it as the outline to follow; the no-key path (compose.py) sorts the lines of the
user's files into it by keyword, so a document is never an empty shell.

Structure and styling were learned from the user's own reports at design time (headings, callout
boxes, two- and three-column tables, header bands, page numbers); none of their content is here.
Example documents are in doc_studio/examples/ with fictional data.
"""
from __future__ import annotations

# Each section: key, English heading, Chinese heading, keyword pattern (matched on a heading first, then
# on a line), and what the section must hold. Sections are tried in "order" when sorting lines; the
# document prints them in the order listed.
FORMATS: dict[str, dict] = {
    "learning": {
        "label": {"en": "Learning summary report", "zh": "学习总结报告"},
        "about": {"en": "After a course, camp or training: what was learned, how it applies, results, next steps.",
                  "zh": "培训、训练营或课程之后：学到了什么、怎么用、考核结果、下一步。"},
        "pack": "report-blue", "pages": "4 to 8",
        "sections": [
            ("overview", "Overview", "总体情况",
             r"总体|概况|概述|写在前面|前言|背景|简介|overview|at a glance|foreword|introduction|background", "the training in one paragraph: what, when, how long, how many modules, the result; a KPI strip when the files give counts"),
            ("content", "What I learned", "主要学习内容与体会",
             r"学习内容|课程|模块|专题|知识|内容|learn|course|module|topic|session|lecture|curriculum", "one level-2 heading per topic; under each, the point in plain words and a callout that explains it simply (label: In plain words / 通俗地说)"),
            ("practice", "Practice and use at work", "实操与应用",
             r"实操|实践|上机|实训|演练|场景|应用|落地|practice|hands[- ]on|\blab\b|scenario|apply|application|on site|at work", "what was practised and where it will be used on the job"),
            ("assessment", "Assessments", "考核情况",
             r"考核|考试|测试|测验|成绩|分数|通过|认证|exam|test|quiz|assessment|score|grade|passed|certif", "each assessment with its form and result, as a table; an honest line on any retake"),
            ("reflection", "Reflections", "个人心得与体会",
             r"心得|体会|收获|感悟|思考|反思|启示|洞察|insight|reflection|takeaway|lesson|thought|realis|realiz", "two to four insights in the writer's own words"),
            ("next", "Next steps", "下一步计划",
             r"下一步|后续|计划|打算|next step|next|plan|follow[- ]up|going forward|to do|todo", "actions with a date or week each, as a table (action, when, output)"),
        ],
        "order": ["assessment", "practice", "reflection", "next", "overview", "content"],
        "default": "content",
        "guide": ("A learning summary report after a training. Open with the overview (what the training was, how long, "
                  "modules, overall result) and a KPI strip when the files give counts. Then one level-2 heading per topic "
                  "learned, each with the point in plain words and a callout that explains it simply. Then practice and use "
                  "at work, assessments as a table with results (own a failed attempt honestly), reflections in the "
                  "writer's own words, and next steps as a table with dates. Concrete, first person, no slogans."),
    },
    "weekly": {
        "label": {"en": "Weekly report", "zh": "周报"},
        "about": {"en": "Done this week with status, last week's plan checked, issues and asks, next week's plan with dates.",
                  "zh": "本周完成情况与进展、上周计划完成情况、问题与需要的支持、下周计划与截止时间。"},
        "pack": "memo", "pages": "1 to 2",
        "sections": [
            ("summary", "This week: work and learning", "本周工作与学习总结",
             r"本周|完成|进展|工作|已做|done|completed|this week|progress|achiev|summary|worked on", "each item with a status (done, in progress, blocked) and the evidence, as a table when there are three or more"),
            ("review", "Last week's plan: done or not", "上周计划完成情况",
             r"上周计划|上周|计划完成|last week|review of|planned last", "each planned item marked done or not, with the reason for a miss"),
            ("issues", "Issues and support needed", "问题与需要的支持",
             r"问题|风险|困难|阻碍|卡点|支持|帮助|协调|issue|risk|block|problem|concern|support|help|need", "each issue with its impact and the ask"),
            ("reflection", "Reflections and improvements", "个人思考与改进",
             r"思考|收获|反思|改进|体会|心得|感悟|reflect|lesson|improv|learned|insight|takeaway", "one to three lines, own words"),
            ("plan", "Next week's plan", "下周工作计划",
             r"下周|下一周|计划|next week|plan|upcoming|to do|todo", "each item with a due date and a measure, as a table (item, due, measure)"),
        ],
        "order": ["review", "plan", "issues", "reflection", "summary"],
        "default": "summary",
        "guide": ("A weekly report to a supervisor. Short: one to two pages. This week's work and learning first, each "
                  "item with a status and its evidence (a table when there are three or more). Then last week's plan "
                  "checked item by item, issues with the support asked for, a few lines of reflection, and next week's "
                  "plan as a table with a due date and a measure for every item. No padding."),
    },
    "minutes": {
        "label": {"en": "Meeting minutes", "zh": "会议纪要"},
        "about": {"en": "When, where, who; what was discussed; decisions; actions with owner and due date.",
                  "zh": "时间、地点、参会人；讨论要点；会议决定；后续行动（负责人与截止时间）。"},
        "pack": "memo", "pages": "1 to 3",
        "sections": [
            ("info", "Meeting details", "会议基本信息",
             r"时间|日期|地点|会议室|参会|出席|列席|主持|记录|议题|date|time|venue|place|location|room|attendees|participants|present|chair|minutes by|recorder|agenda", "a two-column table: date and time, place, chair, attendees, recorder, topic"),
            ("discussion", "Discussion", "讨论要点",
             r"讨论|议题|汇报|发言|意见|观点|建议|反馈|discuss|topic|point|update|presentation|feedback|raised|said", "one level-2 heading per topic; the points made, who made them when the notes say"),
            ("decisions", "Decisions", "会议决定",
             r"决定|决议|结论|同意|确定|批准|一致|decid|decision|agreed|conclu|approv|resolved", "numbered decisions, each one sentence"),
            ("actions", "Action items", "后续行动",
             r"行动|待办|负责|跟进|截止|落实|action|owner|follow[- ]up|due|deadline|to do|todo", "a table: action, owner, due date, output"),
            ("summary", "In one paragraph", "一段话总结",
             r"总结|小结|一句话|in short|summary|recap|bottom line", "the meeting in one paragraph"),
        ],
        "order": ["actions", "decisions", "info", "summary", "discussion"],
        "default": "discussion",
        "guide": ("Meeting minutes. Start with a two-column table of the meeting details (date and time, place, chair, "
                  "attendees, recorder, topic) from the notes only. Then the discussion by topic, the decisions numbered, "
                  "and the action items as a table (action, owner, due date, output). End with the meeting in one "
                  "paragraph. Record what was said; never add a decision, owner or date the notes do not have."),
    },
    "probation": {
        "label": {"en": "Probation self-review", "zh": "转正自评报告"},
        "about": {"en": "Results first, where the time went, growth, gaps owned, the next 90 days, the support asked for.",
                  "zh": "先讲结果，再讲时间投入、学习成长、不足与改进、下一阶段计划和需要的支持。"},
        "pack": "memo", "pages": "3 to 6",
        "sections": [
            ("summary", "Summary", "总体评价",
             r"总体|概述|总结|自我评价|自评|summary|overview|self[- ]assess|in short", "the verdict the writer asks for and the three strongest results, with numbers"),
            ("results", "Key results", "主要工作成果",
             r"成果|成绩|业绩|达成|交付|贡献|获奖|荣誉|result|achiev|deliver|outcome|impact|award|kpi", "each result with its number, the writer's own part and the evidence (file or date)"),
            ("work", "Work and where the time went", "工作内容与时间投入",
             r"工作|项目|任务|职责|投入|时间|work|project|task|responsib|time|hours|duty", "what the time went to, by type of work, and what it produced"),
            ("growth", "Learning and growth", "学习与成长",
             r"学习|培训|认证|课程|成长|提升|能力|learn|training|course|certif|growth|skill|capabilit", "what was learned and what changed in the work because of it"),
            ("gaps", "Gaps and what I changed", "不足与改进",
             r"不足|差距|短板|问题|改进|教训|反思|失误|gap|weak|miss|fail|late|improv|lesson|feedback|mistake", "gaps owned, the cause, and the fix already started"),
            ("plan", "The next 90 days", "下一阶段计划",
             r"下一阶段|下一步|计划|目标|未来|plan|next|goal|target|90|three months|coming", "a table: goal, measure, date"),
            ("support", "Support I need", "需要的支持",
             r"支持|帮助|资源|需要|请求|support|help|resource|need|ask", "the specific asks"),
        ],
        "order": ["gaps", "support", "plan", "growth", "results", "summary", "work"],
        "default": "work",
        "guide": ("A probation self-review read by the line manager, the mentor and HR. Results first: the summary states "
                  "the verdict asked for and the strongest results with numbers. Then each result with the writer's own "
                  "part and its evidence, where the time went by type of work, learning and what changed because of it, "
                  "gaps owned with cause and fix, the next 90 days as a table (goal, measure, date), and the support asked "
                  "for. Every claim carries a figure, a date or a named file."),
    },
}
FORMATS["report"] = {
    "label": {"en": "Work document", "zh": "工作文档"},
    "about": {"en": "A comparison with a recommendation, a process description, a proposal, a note for a decision.",
              "zh": "比较与推荐、流程说明、方案、决策说明等其他工作文档。"},
    "pack": "memo", "pages": "2 to 5",
    "sections": [
        ("answer", "Conclusion", "结论与建议",
         r"结论|建议|推荐|决定|conclusion|recommend|decision|answer", "what the reader came for, in three to five lines: the recommendation or the rule, the figure that carries it, what it depends on"),
        ("compare", "Comparison", "对比",
         r"对比|比较|报价|选项|方案|compare|option|quote|versus", "only when there are options: one table on the same basis (same tax, same scope), then what separates them"),
        ("steps", "How it works", "做法与步骤",
         r"流程|步骤|做法|怎么|提交|审核|办理|process|step|how to|procedure", "only when it is about a process: a drawn flow first, then a table with who, what, where, and what happens when it fails"),
        ("detail", "Details", "具体情况",
         r"情况|说明|背景|数据|详情|detail|background|data|situation", "the facts behind the conclusion, a level-2 heading per topic"),
        ("open", "Open points and risks", "待确认与风险",
         r"风险|待|未|确认|问题|risk|open|unclear|pending", "what is not settled, who settles it, what it changes"),
        ("next", "Next steps", "下一步",
         r"下一步|计划|后续|行动|next|plan|action|follow", "a table: action, owner, date; only what the files say"),
    ],
    "order": ["compare", "steps", "open", "next", "answer", "detail"],
    "default": "detail",
    "guide": ("A document somebody decides or works by. It opens with the conclusion: when a recommendation is asked for, name one and give the reason and "
              "the condition, marked as a proposal; never answer that it cannot be decided. Choose the sections the subject needs and leave the others out; "
              "reword a heading so that it names the subject (分包商入场七步, not 做法与步骤). A new reader understands it without the files: explain a term once. "
              "A process, a chain of approvals or a decision is drawn: a body block "
              '{"type":"diagram","diagram":"process","caption":"","steps":[{"label":"","items":[""]}]} for 3 to 6 steps, or '
              '{"type":"diagram","diagram":"swimlane","caption":"","lanes":["who"],"steps":[{"label":"","text":"","lane":0,"check":false}]} when several people take part. '
              "No callouts that say the paragraph again. What is a rumour, an estimate or not agreed is said to be so. Figures marked as worked out are used as they stand."),
}
FORMATS["catalog"] = {
    "label": {"en": "Product catalog", "zh": "产品目录"},
    "about": {"en": "A print catalog from product tables: family pages, one-product spreads, or a lineup grid.",
              "zh": "从产品表生成印刷目录：系列对照、一页一款或产品一览。"},
    "pack": "memo", "pages": "6 to 16",
    "sections": [
        ("company", "Company", "公司",
         r"company|about|profile|contact|公司|简介|联系", "name, profile and contacts from the files"),
        ("products", "Products", "产品",
         r"product|model|sku|series|lineup|产品|型号|系列", "one product per row or heading; names from the table"),
        ("specs", "Specifications", "规格",
         r"spec|parameter|规格|参数|item", "item, unit, value from the table; an empty cell stays empty"),
    ],
    "order": ["company", "products", "specs"],
    "default": "products",
    "guide": ("A print product catalog, not a flowing Word document. Reply with JSON kind catalog. "
              "Every spec value is a cell from the tables; an empty cell stays empty and prints as missing. "
              "look: family (series comparison, A4 portrait), spread (one product per A4 landscape page), "
              "lineup (A3 grid), brochure. Images keep the licence the files already have. "
              "Do not invent a figure or a photo."),
}
ORDER = ["learning", "weekly", "minutes", "probation", "report", "catalog"]
PACKS = ["memo", "report-blue", "gov-official"]
LANGS = ("zh", "en")


def get(key: str | None) -> dict | None:
    return FORMATS.get(key or "")


def label(key: str, lang: str) -> str:
    return FORMATS[key]["label"]["zh" if lang == "zh" else "en"]


def heading(fmt: str, section: str, lang: str) -> str:
    for k, en, zh, _rx, _need in FORMATS[fmt]["sections"]:
        if k == section:
            return zh if lang == "zh" else en
    return section


def outline_text(fmt: str, lang: str) -> str:
    """The section outline as the write model reads it."""
    f = FORMATS[fmt]
    lines = [f"- {zh if lang == 'zh' else en}: {need}" for _k, en, zh, _rx, need in f["sections"]]
    from . import like
    more = "\n" + like.skill(fmt) if fmt == "minutes" else ""
    return f"{f['guide']}{more}\nLength: {f['pages']} pages.\nSections, in this order:\n" + "\n".join(lines)


def guess(text: str) -> str:
    """The closest format to a request or a file name. Existing formats keep winning."""
    t = (text or "").lower()
    if any(w in t for w in ("周报", "weekly", "week report", "this week", "本周", "下周")):
        return "weekly"
    if any(w in t for w in ("纪要", "minutes", "meeting", "会议")):
        return "minutes"
    if any(w in t for w in ("转正", "试用期", "probation", "self-review", "self review", "述职", "答辩")):
        return "probation"
    if any(w in t for w in ("catalog", "catalogue", "产品目录", "产品手册", "产品样本")):
        return "catalog"
    return "learning"


def public() -> list[dict]:
    return [{"key": k, "label": FORMATS[k]["label"], "about": FORMATS[k]["about"], "pack": FORMATS[k]["pack"],
             "pages": FORMATS[k]["pages"],
             "sections": [{"key": s[0], "en": s[1], "zh": s[2]} for s in FORMATS[k]["sections"]]} for k in ORDER]
