"""No model is connected: a plan is still laid out, by rules, and says so. It answers the same questions a model gets, so every check is the same one.

It takes the words of the plan as they stand, row by row, and cuts what does not fit. It groups nothing cleverly and finds no message: a draft to see the
format with, not the work of a writer."""
from __future__ import annotations

import json
import re

from .deck_like import width

DONE = re.compile(r"已完成|已经完成|已通过|\bdone\b|\bpassed\b|completed", re.I)
OPEN = re.compile(r"未完成|待完成|部分完成|完成后|通过后|计划中")
ABILITY = ("能力", "起止", "ability", "capability")


def cut(t: str, n: float) -> str:
    while t and width(t, 1) > n:
        t = t[:-1]
    return t.rstrip("，、：（(；")


def _cells(line: str) -> dict:
    return dict(p.split(": ", 1) if ": " in p else (str(k), p) for k, p in enumerate(q.strip() for q in line.lstrip("|").split(" | ") if q.strip()))


class Floor:
    """Called like a model: (system, prompt, need) -> the object asked for."""

    def __call__(self, system, prompt, need, images=None):
        if need == "sort":
            return self.sort(system, prompt)
        if need == "slots":
            return self.page(prompt)
        raise RuntimeError("no model is connected")

    # ---- sorting
    def date(self, text: str, span: tuple[str, str]) -> str:
        m = re.search(r"(20\d\d)\D(\d{1,2})\D(\d{1,2})", text)
        if m:
            return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
        m = re.search(r"(?<!\d)(\d{1,2})[-/月](\d{1,2})(?!\d)", text)
        if not m:
            return ""
        md, a, b = f"{int(m[1]):02d}-{int(m[2]):02d}", int(span[0][:4]), int(span[1][:4])
        return next((f"{y}-{md}" for y in (a, b, a - 1) if span[0] <= f"{y}-{md}" <= span[1] or y < a), "")

    def group(self, prompt: str, n: int) -> str:
        m = re.search(r"The groups are (.+?): these words", prompt)
        return m[1].split(", ")[n % (m[1].count(", ") + 1)] if m else ""

    def sort(self, system: str, prompt: str) -> dict:
        m = re.search(r"runs from (\d{4}-\S+) to (\d{4}-\S+?):", system)
        span, zh = m.groups() if m else ("0000-01-01", "0000-12-31"), "Simplified Chinese" in system
        room = float(re.search(r"at most (\d+) Chinese", system)[1])
        lines = dict(re.findall(r"^(L\d+) (.+)$", prompt, re.M))
        head, things, gaps, goal = "", {}, [], {"text": "", "src": []}
        for i, t in lines.items():
            if t.startswith("#"):
                head = t[2:]
            if not goal["text"] and not t.startswith("|") and re.search(r"目标|goal", t, re.I) and len(t) > 12:
                goal = {"text": t[:120], "src": [i]}
            if not t.startswith("|"):
                continue
            c = _cells(t)
            vals = list(c.values())
            if any(k.lower() in c for k in ABILITY):
                gaps.append({"about": vals[0], "now": vals[1] if len(vals) > 1 else "", "wanted": vals[-1], "src": [i]})
                continue
            due = next((v for v in vals[1:] + vals[:1] if self.date(v, span)), "")
            name = cut(next((v for v in vals if v != due and not re.fullmatch(r"[\d.]+", v)), vals[0]), room)
            what = "，".join(v for v in vals if v != due and not re.fullmatch(r"\d+", v))[:60]
            done = bool(DONE.search(t + head)) and not OPEN.search(t)
            group = c.get("步骤") or self.group(system, len(things)) or (("已经做的" if done else "接下来") if zh else "done" if done else "ahead")
            things.setdefault(name, {"name": name, "group": group, "steps": []})["steps"].append({"what": what, "due": due, "date": self.date(due, span), "status": "done" if done else "todo", "proof": "", "src": [i]})
        title = cut(lines["L1"][2:], 20) if lines.get("L1", "").startswith("# ") else "计划" if zh else "Plan"
        got = {"title": title, "goal": goal, "people": [{"name": n, "role": ""} for n in dict.fromkeys(re.findall(r"(?:新人|姓名|导师|主管)[:：]\s*([^\s，]+)", prompt))], "gaps": gaps, "things": list(things.values()), "skip": []}
        for who in set(re.findall(r"- (\S+) is a person's name", prompt)) | set(re.findall(r"\"goal\" name (.+?) and the request", prompt)):      # told that the request wants no names
            for n in who.split(", "):
                got["title"], got["goal"]["text"] = got["title"].replace(n, "").strip(), got["goal"]["text"].replace(n, "")
                for q in [q for t in got["things"] for q in t["steps"]]:
                    q["what"] = q["what"].replace("，" + n, "").replace(n, "同事" if zh else "colleague")
        if "have faults" in prompt or "used nowhere" in prompt:
            named = set(re.findall(r'^\{"name": "([^"]*)"', prompt, re.M))
            free = set(re.findall(r"^(L\d+) ", prompt.split("used nowhere", 1)[1].split("All things")[0], re.M)) if "used nowhere" in prompt else set()
            got["things"] = [t for t in got["things"] if t["name"] in named or free & {i for s in t["steps"] for i in s["src"]}]
        return got

    # ---- pages
    def page(self, prompt: str) -> dict:
        slots = {q["id"]: q for q in (json.loads(ln) for ln in re.findall(r'^\{"id": .+$', prompt, re.M))}
        cards = [json.loads(ln) for ln in re.findall(r'^\{"card": .+$', prompt, re.M)]
        found = re.findall(r"^(H\d+) \[\w+\] (?:\S+ )?【(.+?)】(.*)$", prompt, re.M)
        kind = {n: t.split("：", 1)[0] for _, n, t in found}
        facts = [(i, n, t.split("：", 1)[-1]) for i, n, t in found]
        only = set(re.findall(r"^([tg]\d+(?:\+t\d+)?)$", prompt.split("Return ONLY", 1)[1], re.M)) if "Return ONLY" in prompt else None
        title = (re.search(r"^This page: \d+\. (.+)$", prompt, re.M) or [0, "-"])[1]
        out, k = {"slots": {}, "cards": {}}, 0
        for c in cards:
            i, name, said = facts[k % len(facts)]
            k += 1
            if only is None or c["card"] in only:
                lines = [cut(q, c["chars_per_line"]) for q in dict.fromkeys(re.split(r"[（）；，]", said)) if len(q) > 1 and q != name]
                out["cards"][c["card"]] = self.box(c["card"], {"name": name, "lines": lines[:c["lines_max"]] or [name], "src": [i]}, prompt)
        for n, q in enumerate(slots.values()):
            if only is not None and q["id"] not in only:
                continue
            i, name, said = facts[(k + n) % len(facts)]
            if q["kind"] == "table":
                out["slots"][q["id"]] = self.table(q, facts, kind)
            else:
                out["slots"][q["id"]] = self.box(q["id"], [{"look": "a", "text": cut(title, q["max_chars"]) if q.get("title") else cut(f"{name}：{said.split('（')[0]}", q["max_chars"]), "src": [i]}], prompt)
        return out

    def table(self, q: dict, facts: list, kind: dict) -> list[dict]:
        cols, body = len(q["rows"][0]["c"]), q["rows"][1:]
        rows, share = [{"like": 0, "keep": True}], max(1, -(-len(facts) // len(body)))
        for r, b in enumerate(body):
            mine = facts[r * share:(r + 1) * share] or [facts[r % len(facts)]]
            text = "\n".join(m[1] for m in mine)
            days = "\n".join((re.search(r"（([^，）]*\d[^，）]*)", m[2]) or [0, "未定"])[1] for m in mine)
            cells = [None if b["c"][c] is None else self.label(kind, mine) if c == 0 else text if c == 1 else days if c == cols - 1 else mine[0][2].split("（")[0][:16] or text for c in range(cols)]
            rows.append({"like": b["row"], "c": cells, "src": [m[0] for m in mine]})
        return rows

    def label(self, kind: dict, mine: list) -> str:
        return "、".join(dict.fromkeys(kind[m[1]] for m in mine))

    def box(self, key: str, answer, prompt: str):
        return answer
