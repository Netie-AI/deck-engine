"""The kinds of small app App Studio makes. A kind decides the first screen and what the app is for; the
data contract is the same for all of them (data.js, written by the studio from the user's files)."""
from __future__ import annotations

KINDS: dict[str, dict] = {
    "dashboard": {"label": {"en": "Dashboard", "zh": "数据看板"},
                  "about": {"en": "Figures, a chart and the tables, searchable and sortable.", "zh": "关键数字、图表和可搜索、可排序的表格。"},
                  "guide": "A dashboard: the first screen answers the main question with a few figures computed from the rows and one or two charts; the tables are searchable, sortable and filterable below."},
    "tracker": {"label": {"en": "Tracker", "zh": "事项跟踪"},
                "about": {"en": "Items with a status: filter, add, export. Kept in the browser.", "zh": "带状态的事项：筛选、新增、导出，保存在浏览器里。"},
                "guide": "A tracker: the first screen is the list of items with their status, owner and due date; filter by status, search, add an item (kept in localStorage, wrapped in try/catch), export CSV."},
    "knowledge": {"label": {"en": "Handbook", "zh": "知识手册"},
                  "about": {"en": "Your documents as searchable sections with contents.", "zh": "把文档变成带目录、可搜索的章节。"},
                  "guide": "A handbook: the first screen is a contents list and a search box over the sections of the user's documents; a section opens in place with its text and lists."},
    "quiz": {"label": {"en": "Quiz and flashcards", "zh": "测验与抽认卡"},
             "about": {"en": "Questions from your files: flip, score, shuffle.", "zh": "从文件中提取问答：翻面、计分、打乱。"},
             "guide": "A quiz: flashcards from the question and answer pairs in data.js, with flip, 'knew it' and 'not yet' counts kept in localStorage, shuffle, and a short review list of the misses."},
}
ORDER = ["dashboard", "tracker", "knowledge", "quiz"]


def label(kind: str, lang: str) -> str:
    return KINDS.get(kind, KINDS["dashboard"])["label"]["zh" if lang == "zh" else "en"]


def guess(text: str, has_tables: bool, has_qa: bool) -> str:
    t = (text or "").lower()
    if any(w in t for w in ("quiz", "flashcard", "flash card", "exam", "test me", "题库", "测验", "考试", "抽认卡", "刷题")) or (has_qa and not has_tables):
        return "quiz"
    if any(w in t for w in ("track", "todo", "to-do", "task", "status", "跟踪", "待办", "任务", "进度")):
        return "tracker"
    if any(w in t for w in ("handbook", "guide", "wiki", "knowledge", "search", "手册", "指南", "知识", "查询")) or not has_tables:
        return "knowledge"
    return "dashboard"


def public() -> list[dict]:
    return [{"key": k, "label": KINDS[k]["label"], "about": KINDS[k]["about"]} for k in ORDER]
