"""The kinds of app App Studio makes, as the studio page and the understand step see them. The kinds, their
guides and their templates live in pack.py and kinds/<kind>/; this module adds the labels, the guess from the
user's words and the old names (dashboard is insights, knowledge is handbook) so earlier projects still open."""
from __future__ import annotations

from . import pack

KINDS: dict[str, dict] = pack.KINDS
ORDER = pack.ORDER
OLD = {"dashboard": "insights", "knowledge": "handbook"}


def norm(kind: str | None) -> str | None:
    return OLD.get(kind or "", kind) if kind else kind


def label(kind: str, lang: str) -> str:
    return KINDS.get(norm(kind) or "", KINDS["insights"])["label"]["zh" if lang == "zh" else "en"]


def guess(text: str, has_tables: bool, has_qa: bool) -> str:
    t = (text or "").lower()
    if any(w in t for w in ("quiz", "flashcard", "flash card", "exam", "test me", "题库", "测验", "考试", "抽认卡", "刷题")) or (has_qa and not has_tables):
        return "quiz"
    if any(w in t for w in ("crm", "pipeline", "deal", "lead", "customer", "client", "account", "sales team", "客户", "商机", "线索", "销售漏斗")):
        return "crm"
    if any(w in t for w in ("research", "compare", "competitor", "market scan", "sources", "调研", "对比", "竞品", "市场")):
        return "research"
    if any(w in t for w in ("track", "todo", "to-do", "task", "status", "issue", "跟踪", "待办", "任务", "进度")):
        return "tracker"
    if any(w in t for w in ("handbook", "guide", "wiki", "knowledge", "manual", "policy", "手册", "指南", "知识", "查询", "制度")) or not has_tables:
        return "handbook"
    return "insights"


def public() -> list[dict]:
    return [{"key": k, "label": KINDS[k]["label"], "about": KINDS[k]["about"]} for k in ORDER]
