"""Stand-ins for the model of a plan pack. They read the question they get and answer in the form it asks for; nothing here knows the plan.

Tidy answers well the first time: the rules of plan_floor for the plan and the words, and a layout, stages, a page by time and an editor's reading on top. Clumsy makes the
mistakes light models make: a wrong year, an unproved figure, a code for a name, one box far too long, a thing left out, a state its line does not give. It puts right what
it is told to and nothing else; `stubborn` keeps the long box long, whoever asks."""
from __future__ import annotations

import json
import re

from deck_engine.studio.plan_floor import Floor, cut

LONG = "这一行说得太长太长太长太长太长太长太长太长太长太长"


class Tidy(Floor):
    stubborn = False

    def __init__(self):
        self.asked: list[tuple[str, str]] = []
        self.last: dict[str, dict] = {}                    # words as they were last answered, by box

    def __call__(self, system, prompt, need, images=None):
        self.asked.append((need, prompt))
        if need == "sort":
            again = "have faults" in prompt or "used nowhere" in prompt or "wants no names" in prompt
            return self.spoil(self.sort(system, prompt), again)
        return {"slots": lambda: self.page(prompt), "layout": lambda: self.layout(system, prompt), "calls": lambda: self.edit(prompt), "questions": lambda: self.questions(prompt),
                "which": lambda: self.which(prompt), "stages": lambda: self.stages(system, prompt), "timepage": lambda: self.timepage(system, prompt)}[need]()

    def spoil(self, got: dict, again: bool) -> dict:
        return got

    def box(self, key: str, answer, prompt: str):
        self.last[key] = answer
        return answer

    def questions(self, prompt: str) -> dict:
        return {"questions": [{"q": "谁看这两页？", "options": ["主管", "人事"]}, {"q": "没有选项的问题", "options": ["只有一个"]}]}

    def names(self, prompt: str) -> list[str]:
        return re.findall(r"^- (.+?) \(.*?\): ", prompt.split("Things:")[1].split("Gaps:")[0], re.M)

    def layout(self, system: str, prompt: str) -> dict:
        names = self.names(prompt)
        one, many = re.search(r"one lane with exactly (\d+)", system), re.search(r"at most (\d+) cards in all", system)
        most = int((one or many)[1])
        cards = names[:most]
        n = 1 if one else min(4, max(2, len(cards) // 3))
        share = -(-len(cards) // n)
        rows = int((re.search(r"exactly (\d+) \(the sample says", system) or [0, 0])[1])
        room, lines = map(int, re.search(r"At most (\d+) rows, and (\d+) things", system).groups())
        placed = names[-lines:] if lines else []
        per = -(-len(placed) // max(1, room))
        return {"lanes": [{"name": f"第{'一二三四'[k]}类", "things": cards[k * share:(k + 1) * share]} for k in range(n)], "rows": [{"label": f"问{'甲乙丙丁'[k]}", "says": "已经做了什么"} for k in range(rows)],
                "boxes": [{"box": i, "about": "怎么做到"} for i in dict.fromkeys(re.findall(r"(t\d+) \((?:label|heading|page 2)", system))], "main": cards[:2], "columns": [],
                "table": [{"group": "工作", "rows": [{"kind": "跟进", "things": placed[k:k + per]}]} for k in range(0, len(placed), max(1, per))]}

    def edit(self, prompt: str) -> dict:
        return {"calls": [], "open": [], "done": True}

    def which(self, prompt: str) -> dict:
        """The longer version, wherever it stands."""
        a, b = prompt.split("Version A\n")[1].split("Version B\n")
        return {"differ": [], "better": "A" if len(a) >= len(b) else "B"}

    def stages(self, system: str, prompt: str) -> dict:
        a, b = re.search(r"\((\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)\)", system).groups()
        half = sorted(re.findall(r"\| (\d{4}-\d\d-\d\d) \|", prompt))
        mid = next(d for d in half[len(half) // 2:] if d > a)
        import datetime as dt
        before = (dt.date.fromisoformat(mid) - dt.timedelta(days=1)).isoformat()
        got = {"stages": [{"name": "阶段一", "about": "打基础", "from": a, "to": before}, {"name": "阶段二", "about": "独立做", "from": mid, "to": b}], "along": {"name": "贯穿全程", "about": "一直做", "things": []}, "undated": [], "rows": []}
        steps, name = {}, ""
        for ln in prompt.split("Things and their steps:")[1].split("JSON only")[0].split("Your last answer")[0].splitlines():
            if m := re.match(r"  - (.+) \| (.+?) \| (.*)$", ln):
                steps.setdefault(name, []).append((m[1], "" if not re.match(r"\d{4}-", m[2]) else "阶段二" if m[2] >= mid else "阶段一"))
            elif ln.strip():
                name = ln.strip()
        for name, mine in steps.items():
            last = max([at for _, at in mine if at] or ["阶段一"], key=["阶段一", "阶段二"].index)      # an open step goes on as long as its thing
            got["undated"] += [{"thing": name, "what": what, "stage": last} for what, at in mine if not at]
            got["rows"] += [{"stage": at, "thing": name, "does": "照计划做", "done": "有记录"} for at in dict.fromkeys(at or last for _, at in mine)]
        return got

    def timepage(self, system: str, prompt: str) -> dict:
        names = re.search(r"stands on the page: (.+)\.", system)[1].split("、")
        half = -(-len(names) // 2)
        return {"title": "两个阶段走完", "rows": [{"name": "工作", "cells": ["\n".join(names[k * half:(k + 1) * half][:20]) or "跟进" for k in range(2)]}, {"name": "怎么量", "cells": ["有记录", "有结果"]}]}


class Clumsy(Tidy):
    def __init__(self, stubborn: bool = False):
        super().__init__()
        self.stubborn, self.long, self.coded = stubborn, "", ""

    def spoil(self, got: dict, again: bool) -> dict:
        if again:
            return got
        t = got["things"]
        dated = [s for q in t for s in q["steps"] if s["date"] and s["status"] == "todo"]
        dated[0]["date"] = str(int(dated[0]["date"][:4]) + 1) + dated[0]["date"][4:]
        dated[1]["what"] += "，共 977 次"
        t[-1]["steps"][0]["status"] = "maybe"
        got["things"] = t[:2] + t[3:]                      # one thing of the plan is forgotten
        return got

    def box(self, key: str, answer, prompt: str):
        again = "Return ONLY" in prompt
        if "+" in key and not again and not self.long:
            self.long = key
        if key == self.long and (not again or self.stubborn):
            answer = {**answer, "lines": [LONG for _ in range(9)]}
        elif "+" in key and not again and not self.coded:
            self.coded = key
            answer = {**answer, "lines": ["P07 " + answer["lines"][0], *answer["lines"][1:]]}
        return super().box(key, answer, prompt)


__all__ = ["LONG", "Clumsy", "Tidy", "cut", "json"]
