"""Stand-in model for CI. A live run sets DECK_SCENARIO_LIVE=1 and does not use this."""
from __future__ import annotations

import json
import re


def live() -> bool:
    import os
    return os.environ.get("DECK_SCENARIO_LIVE", "").strip() == "1"


def ask(system, prompt, _n, need, images=None):
    """JSON answers keyed by `need`, enough to make a deck and to drive a follow-up."""
    if need == "make":
        return {"make": "deck", "title": "青石港务周报", "about": "青石港务本周作业", "request": "做一份青石港务作业汇报胶片",
                "kind": "", "way": "new", "sample": "", "project": "", "why": "", "lang": "zh",
                "questions": [{"q": "给谁看？", "options": ["主管"]}]}
    if need == "items":
        ln = [x.split(" ")[0] for x in prompt.splitlines() if x.startswith("L")]
        if "facts a presentation" in system and ln:
            return {"items": [{"type": "info", "text": x.split(" ", 1)[1], "when": "", "src": [x.split(" ")[0]]} for x in prompt.splitlines() if x.startswith("L")]}
        return {"items": []}
    if need == "pages" and "content pages" in system:
        return {"title": "青石港务本周", "subtitle": "虚构", "meta": [], "asks": [],
                "pages": [{"chapter": "结论", "title": "本周完成 151 单，还差 9 单到目标", "point": "先补西泊位",
                           "facts": ["H2", "H3", "H4", "H5", "H6", "H7"], "shows": ["process"], "pics": []}]}
    if need == "blocks":
        src = ["H2", "H3", "H4", "H5", "H6", "H7"]
        extra = "再加一点" in prompt or "add one more" in prompt.lower()
        cards = [{"title": "北泊位", "text": "完成 62 单，三个泊位里最高"},
                 {"title": "东泊位", "text": "完成 48 单，按计划推进"},
                 {"title": "西泊位", "text": "完成 41 单，三个泊位里最低，先补这里"}]
        if extra:
            cards.append({"title": "夜班交接", "text": "下周三前把夜班交接表放到调度室"})
        return {"title": "本周完成 151 单，还差 9 单到目标", "subtitle": "虚构", "message": "先补西泊位",
                "takeaway": "夜班交接表下周三前放到调度室", "notes": "",
                "blocks": [
                    {"type": "kpis", "src": src, "items": [{"label": "完成", "value": "151", "unit": "单"}, {"label": "目标", "value": "160", "unit": "单"}, {"label": "完好率", "value": "96.8", "unit": "%"}]},
                    {"type": "cards", "title": "三个泊位", "src": src, "items": cards[:4]},
                    {"type": "table", "title": "谁负责", "src": src, "columns": [{"key": "a", "label": "谁"}, {"key": "b", "label": "做什么"}],
                     "rows": [{"a": "周示例", "b": "排班"}, {"a": "吴示例", "b": "巡检"}]}]}
    if need == "do":
        pages = [2]
        if re.search(r"好看点|改一下|make it nicer|prettier", prompt, re.I):
            return {"do": "all", "pages": [], "say": "整份重写"}
        if re.search(r"再加一点|add one more", prompt, re.I):
            return {"do": "pages", "pages": [2], "say": "第 2 页再加一点"}
        return {"do": "pages", "pages": pages, "say": "改第 2 页"}
    if need == "calls":
        wish = ""
        m = re.search(r"The person says: (.+)", prompt)
        if m:
            wish = m.group(1)
        if re.search(r"invent|编一个|写成 99", wish):
            return {"calls": [{"tool": "words", "args": {"page": 2, "title": "完成率提升到 99.9%"}}], "say": "改了标题", "done": True}
        if re.search(r"再加一点|add one more", wish, re.I):
            return {"calls": [{"tool": "parts", "args": {"page": 2, "block": 1, "do": "add",
                    "part": {"title": "夜班交接", "text": "下周三前把夜班交接表放到调度室"}}}],
                    "say": "加上夜班交接", "done": True}
        if re.search(r"好看点|改一下", wish):
            return {"calls": [{"tool": "design", "args": {"pack": "consult"}}], "say": "整份换了风格", "done": True}
        return {"calls": [], "say": "没有改", "done": True}
    if need == "answer":
        return {"answer": "本周完成 151 单。", "src": ["H2"]}
    if need in ("blocks", "page"):
        return {need: []}
    # same_hand / wish tools
    if "JSON" in system or need:
        try:
            return json.loads("{}")
        except json.JSONDecodeError:
            return {}
    return {need: []}
