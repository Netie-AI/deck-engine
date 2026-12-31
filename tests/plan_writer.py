"""Two stand-ins for the model of a plan pack. They read the question they get and answer in the form it asks for; nothing here knows the plan.

Tidy answers well the first time. Clumsy makes the mistakes light models make: a wrong year, an unproved figure, a code for a name, one box far too long,
rows left out, a state its line does not give. It puts right what it is told to and nothing else; `stubborn` keeps the long box long."""
from __future__ import annotations

import json
import re

from deck_engine.studio.deck_like import width


def _cut(t: str, n: float) -> str:
    while t and width(t, 1) > n:
        t = t[:-1]
    return t.rstrip("，、：（(；")


def _cells(line: str) -> dict:
    return dict(p.split(": ", 1) if ": " in p else (str(k), p) for k, p in enumerate(q.strip() for q in line.lstrip("|").split(" | ") if q.strip()))


class Tidy:
    clumsy = False
    stubborn = False

    def __init__(self):
        self.asked: list[tuple[str, str]] = []
        self.last: dict[str, dict] = {}                    # words as they were last answered, by box

    def __call__(self, system, prompt, need, images=None):
        self.asked.append((need, prompt))
        return self.sort(system, prompt) if need == "sort" else self.page(prompt)

    # ---- sorting
    def date(self, text: str, span: tuple[str, str]) -> str:
        m = re.search(r"(20\d\d)\D(\d{1,2})\D(\d{1,2})", text)
        if m:
            return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
        m = re.search(r"(?<!\d)(\d{1,2})[-/月](\d{1,2})(?!\d)", text)
        if not m:
            return ""
        md = f"{int(m[1]):02d}-{int(m[2]):02d}"
        return next((f"{y}-{md}" for y in (int(span[0][:4]), int(span[1][:4]), int(span[0][:4]) - 1) if span[0] <= f"{y}-{md}" <= span[1] or y < int(span[0][:4])), "")

    def group(self, prompt: str, n: int) -> str:
        m = re.search(r"([^\s、，按]+(?:/[^\s/，、]+)+) [三四]步", prompt)
        return m[1].split("/")[n % (m[1].count("/") + 1)] if m else ""

    def sort(self, system: str, prompt: str) -> dict:
        span = re.search(r"runs from (\S+) to (\S+?):", system).groups()
        room = float(re.search(r"at most (\d+) Chinese", system)[1])
        lines = dict(re.findall(r"^(L\d+) (.+)$", prompt, re.M))
        again = "have faults" in prompt or "used nowhere" in prompt
        head, things, gaps, skip = "", {}, [], []
        for i, t in lines.items():
            if t.startswith("#"):
                head = t[2:]
            if not t.startswith("|"):
                continue
            c = _cells(t)
            vals = list(c.values())
            if "能力" in c or "起止" in c:
                gaps.append({"about": vals[0], "now": vals[1], "wanted": vals[-1], "src": [i]})
                continue
            when = next((v for v in vals[1:] + vals[:1] if self.date(v, span)), "")
            name = _cut(next((v for v in vals if v != when and not re.fullmatch(r"[\d.]+", v)), vals[0]), room)
            what = "，".join(v for v in vals if v not in (when,) and not re.fullmatch(r"\d+", v))[:60]
            done = "已完成" in t + head or "已通过" in t
            step = {"what": what, "due": when, "date": self.date(when, span), "status": "done" if done else "todo", "proof": "", "src": [i]}
            things.setdefault(name, {"name": name, "group": c.get("步骤") or self.group(system + prompt, len(things)) or ("已经做的" if done else "接下来"), "steps": []})["steps"].append(step)
        got = {"title": "培养计划", "goal": {"text": "独立承担工作", "src": []}, "people": [{"name": n, "role": "新人"} for n in re.findall(r"(?:新人|导师)[:：]\s*([^\s，]+)", prompt)][:2],
               "gaps": gaps, "things": list(things.values()), "skip": skip}
        if again:
            named = set(re.findall(r'^\{"name": "([^"]*)"', prompt, re.M))
            free = set(re.findall(r"^(L\d+) ", prompt.split("used nowhere", 1)[1].split("All things")[0], re.M)) if "used nowhere" in prompt else set()
            got["things"] = [t for t in got["things"] if t["name"] in named or free & {i for s in t["steps"] for i in s["src"]} or "P01" in named]
        for name in set(re.findall(r"- (\S+) is a person's name", prompt)):      # told that the request wants no names, it says the thing without
            for q in [q for t in got["things"] for q in t["steps"]]:
                q["what"] = q["what"].replace("，" + name, "").replace(name, "同事")
        return self.spoil(got, again)

    def spoil(self, got: dict, again: bool) -> dict:
        return got

    # ---- pages
    def page(self, prompt: str) -> dict:
        slots = {q["id"]: q for q in (json.loads(ln) for ln in re.findall(r'^\{"id": .+$', prompt, re.M))}
        cards = [json.loads(ln) for ln in re.findall(r'^\{"card": .+$', prompt, re.M)]
        kind = {n: t.split("：", 1)[0] for _, n, t in re.findall(r"^(H\d+) \[\w+\] (?:\S+ )?【(.+?)】(.*)$", prompt, re.M)}
        facts = [(i, n, t.split("：", 1)[-1]) for i, n, t in re.findall(r"^(H\d+) \[\w+\] (?:\S+ )?【(.+?)】(.*)$", prompt, re.M)]
        only = set(re.findall(r"^([tg]\d+(?:\+t\d+)?)$", prompt.split("Return ONLY", 1)[1], re.M)) if "Return ONLY" in prompt else None
        out, k = {"slots": {}, "cards": {}}, 0
        for c in cards:
            i, name, said = facts[k % len(facts)]
            k += 1
            if only is None or c["card"] in only:
                first = re.split(r"[（；，]", said)
                out["cards"][c["card"]] = self.box(c["card"], {"name": name, "lines": [_cut(q, c["chars_per_line"]) for q in first if len(q) > 1][:c["lines_max"]] or [name], "src": [i]}, prompt)
        for n, q in enumerate(slots.values()):
            if only is not None and q["id"] not in only:
                continue
            i, name, said = facts[(k + n) % len(facts)]
            if q["kind"] == "table":
                cols = len(q["rows"][0]["c"])
                body = q["rows"][1:]
                miss = re.search(r"stand on neither page: (.+?)\. Give", prompt)
                rows, share = [{"like": 0, "keep": True}], max(1, -(-len(facts) // len(body)))
                for r, b in enumerate(body):
                    mine = facts[r * share:(r + 1) * share] or [facts[r % len(facts)]]
                    text = "\n".join(m[1] for m in mine)
                    cells = [None if b["c"][c] is None else self.label(kind, mine) if c == 0 else text if c == 1 else "负责跟进" for c in range(cols)]
                    rows.append({"like": b["row"], "c": cells, "src": [m[0] for m in mine]})
                self.missed = bool(miss)
                out["slots"][q["id"]] = rows
            else:
                text = "培养计划全景" if q.get("title") else _cut(f"{name}接着做", q["max_chars"])
                out["slots"][q["id"]] = self.box(q["id"], [{"look": "a", "text": text, "src": [i]}], prompt)
        return out

    def label(self, kind: dict, mine: list) -> str:
        return "、".join(dict.fromkeys(kind[m[1]] for m in mine))

    def box(self, key: str, answer, prompt: str):
        self.last[key] = answer
        return answer


class Clumsy(Tidy):
    clumsy = True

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
            answer = {**answer, "lines": ["这一行说得太长太长太长太长太长太长太长太长太长太长" for _ in range(6)]}
        elif "+" in key and not again and not self.coded:
            self.coded = key
            answer = {**answer, "lines": ["P07 " + answer["lines"][0], *answer["lines"][1:]]}
        return super().box(key, answer, prompt)
