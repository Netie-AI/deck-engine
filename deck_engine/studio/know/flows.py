"""What the pieces of a source mean: processes with their steps in order, who does them, what goes in and comes out, templates, reviews,
who to ask, what comes next. Rules only; a model adds what stands in free sentences (sharpen.py). Every fact is one of the project
index (deck_engine/project/store.py): kind, text, the quote it stands in and the unit it came from; links hang them together."""
from __future__ import annotations

import re

from .read import flat, tidy

F = {
    "process": r"流程(?:名称|名)?|所属流程|业务流程|(?:in |which )?process(?: name)?|flows?|workflow|procedure|processes",
    "steps": r"(?:流程|操作|主要|关键|工作)?步骤(?:说明|列表)?|steps?(?: in order)?|stages|activities|nodes|怎么做|how it (?:works|runs)|做法",
    "step": r"步骤(?:名称|名|内容)?|动作|活动|环节|节点|阶段|步|action|activity|step(?: name)?|stage|what(?: to do)?|做什么|工作内容|任务",
    "n": r"序号|编号|顺序|第几步|步骤号|no\.?|nr\.?|n|#|order|step (?:no\.?|number)|seq",
    "role": r"谁负责(?:什么)?|角色(?:和|与|及)?职责|职责(?:和|与)?分工|分工|(?:负责|主责|执行|处理|参与|参加)?(?:角色|人员|岗位)|负责人?|责任人|执行人|主责人?|经办人?|谁做|谁负责|主持人?|主持|roles?|owners?|who(?: does it)?|by|responsible|lead|done by|chair|参加人?",
    "in": r"输入(?:资料|文件|物)?|(?:需要|所需|准备|必备|要准备|需准备|要带|需提交|提交)的?(?:资料|文件|材料|文档|清单)|需要|inputs?|in|needs?|required(?: papers| documents| docs)?|papers needed|documents needed|what you need|prepare",
    "out": r"输出(?:资料|文件|物)?|交付(?:件|物)|产出(?:物)?|结果|成果|outputs?|out|deliverables?|results?|gives|produces",
    "paper": r"资料(?:名称|名)?|文件(?:名称|名)?|文档(?:名称|名)?|材料|papers?|documents?|docs?|document name|files?",
    "tmpl": r"模板|表单|(?:使用|对应)?模板(?:名称)?|templates?|forms?",
    "review": r"评审(?:会|会议|点)?|会议|把关|门|reviews?|gates?|meetings?|review meeting",
    "from": r"谁给|谁提供|提供(?:人|方|者|角色)?|来自|来源角色|given by|provided by|providers?|from|who gives it",
    "ask": r"找谁|问谁|不懂问谁|有问题找谁|咨询(?:人)?|联系人|接口人|contacts?|ask|who to ask|questions? to",
    "next": r"下一(?:个|步)?流程|后续(?:流程)?|下游(?:流程)?|接下来|相关流程|关联流程|next(?: process)?|then|related(?: processes)?|see(?: also)?|links?|downstream",
    "prev": r"上一(?:个)?流程|前置(?:流程)?|上游(?:流程)?|previous|prev|before|upstream",
    "when": r"时限|时间(?:要求)?|多久|期限|截止|频率|周期|when|deadlines?|due|time(?: limit)?|duration|frequency",
    "goal": r"目的|目标|说明|简介|概述|职责|描述|作用|备注|goal|purpose|about|description|desc|summary|duty|duties|note|notes|remark",
    "code": r"简称|代号|缩写|短码|代码|code|short(?: name| code)?|abbr(?:eviation)?|id|key",
    "en": r"英文(?:名|名称)?|english(?: name)?|en|name_en|name en|title_en",
    "name": r"名称|名字|标题|name|title|label|zh|cn|中文(?:名|名称)?|name_zh",
}
RX = {k: re.compile(rf"(?:{v})", re.I) for k, v in F.items()}
LISTS = {"processes": "process", "flows": "process", "流程": "process", "procedures": "process", "roles": "role", "角色": "role", "people": "role", "papers": "paper", "documents": "paper", "docs": "paper", "资料": "paper", "templates": "tmpl", "模板": "tmpl",
         "reviews": "review", "评审": "review", "gates": "review", "meetings": "review", "steps": "step", "步骤": "step", "stages": "step", "activities": "step", "nodes": "step", "环节": "step", "活动": "step", "inputs": "in", "input": "in", "in": "in",
         "outputs": "out", "output": "out", "out": "out", "输入": "in", "输出": "out"}
ROLE = re.compile(r"(?:经理|工程师|专员|主管|队长|总监|代表|会计|出纳|班长|组长|负责人|接口人|秘书|顾问|专家|调度|客服|采购员|库管员?|安全员|资料员|司机|法务|财务|[\u3400-\u9fff]{1,6}(?:员|师|长)|[^\s的]{2,8}(?:部|组|团队))$"
                  r"|\b(?:manager|engineer|officer|specialist|lead|leader|owner|team|supervisor|director|coordinator|planner|buyer|accountant|expert|architect|controller|foreman)s?$", re.I)
SUBJECT = re.compile(r"^((?:[\u3400-\u9fff]{0,6}?)(?:经理|工程师|专员|主管|队长|总监|代表|组长|班长|负责人|申请人|审批人|经办人|值班员|安全员|资料员|管理员|检查员|操作员))(?:在|要|应|须|需要|负责|会|先|再|来)?(?=[\u3400-\u9fff])")       # "变更经理判断类别": who does it opens the sentence
BYWHOM = re.compile(r"由([\u3400-\u9fff]{0,6}?(?:经理|工程师|专员|主管|队长|总监|代表|组长|班长|负责人|申请人|审批人|经办人|值班员|安全员|资料员|管理员))")
PLAIN = re.compile(r"^(?:sheet|工作表)\s*\d*$|^raci\b.*|^(?:责任|分工|职责)(?:矩阵|表)$|^(?:流程|步骤|任务|活动)?(?:清单|列表|总表)$", re.I)        # a sheet name that names nothing
NUMBERED = re.compile(r"^(?:步骤|第|step)?\s*[（(]?(\d{1,2}|[一二三四五六七八九十]{1,2})\s*(?:步|[.、)）:：]|$)\s*[：:、.]?\s*(.+)$", re.I | re.S)
BULLET = re.compile(r"^\s*[-*•·●▪■◆✓√]\s*")
PROC = re.compile(r"(?:流程|工作流)(?:说明|图|介绍)?$|\b(?:process|procedure|workflow)$", re.I)
NUMHEAD = re.compile(r"^\s*(?:第[一二三四五六七八九十\d]+[章节部分]*\s*|\d{1,2}(?:\.\d{1,2})*[.、]?\s+|\d{1,2}[.、]\s*|[一二三四五六七八九十]{1,3}、\s*|[（(]\d+[)）]\s*)")
CUT = re.compile(r"\s*(?:[、；;\n]|，|,\s)\s*")
NONE = re.compile(r"^(?:无|没有|不需要|不涉及|-+|/|—+|n/?a|none|nil)$", re.I)
PAIR = re.compile(r"^(.*[\u3400-\u9fff）)])\s*(?:[（(/]\s*)?([A-Za-z][A-Za-z0-9 &'’/.-]{2,60}?)\s*[)）]?$")
PAIR2 = re.compile(r"^([A-Za-z][A-Za-z0-9 &'’.-]{2,60}?)\s*[（(/]\s*([^（()）]*[\u3400-\u9fff][^（()）]*)[)）]?$")
GIVER = re.compile(r"[（(]\s*(?:由|来自|from|by|provided by)?\s*([^（()）]{2,40}?)\s*(?:提供|给|出具|准备)?\s*[)）]$", re.I)


def field(label: str) -> str:
    """What a column head, a key or a label means; "" when it is none of ours."""
    t = re.sub(r"[_\s]+", " ", NUMHEAD.sub("", str(label or "")).strip(" ：:*（）()[]【】")).strip().lower()
    if not t or len(t) > 30:
        return ""
    return next((k for k in ("process", "n", "step", "steps", "role", "in", "out", "tmpl", "review", "from", "ask", "next", "prev", "when", "goal", "code", "en", "name", "paper") if RX[k].fullmatch(t)), "")


def key(name: str) -> str:
    """Two spellings of one name meet here: no spaces, marks, case, and no "流程" or "process" at the end."""
    t = re.sub(r"[\W_]+", "", str(name or "")).lower()
    t2 = re.sub(r"(?:业务|工作)?流程$|process$|procedure$", "", t)
    return t2 if len(t2) >= 2 else t


def names(text: str) -> list[str]:
    """"交付评审（Delivery review）" has two names."""
    t = tidy(NUMHEAD.sub("", text)).strip(" ：:。.;；")
    m = PAIR.match(t)
    if m and not re.search(r"[A-Za-z]$", m[1]):
        a, b = m[1].strip(" （(/"), m[2].strip()
        if len(a) >= 2 and (re.search(r"[（(/]", t) or len(b) > 5):
            return [a, b]
    m = PAIR2.match(t)
    if m:
        return [m[2].strip(), m[1].strip()]
    return [t] if t else []


def items(v) -> list[dict]:
    """A field to its things: [{"name", "from", "tmpl", "more": [other names]}]."""
    out = []
    for x in v if isinstance(v, list) else [v]:
        if isinstance(x, dict):
            got = {field(k): y for k, y in x.items() if field(k)}
            n = flat(got.get("name") or got.get("paper") or got.get("role") or got.get("in") or got.get("out") or got.get("process") or got.get("step") or got.get("tmpl") or next(iter(x.values()), ""))
            if n and not NONE.match(n):
                ns = names(n) + ([flat(got["en"])] if got.get("en") else [])
                out.append({"name": ns[0], "more": ns[1:], "from": flat(got.get("from") or (got.get("role") if got.get("name") or got.get("paper") else "") or ""), "tmpl": flat(got.get("tmpl")) if got.get("name") or got.get("paper") else ""})
            continue
        for part in CUT.split(re.sub(r"[（(][^（()）]*[)）]", lambda m: re.sub(r"[、，,；;]", " ", m[0]), flat(x))):
            part = BULLET.sub("", part).strip(" 。.")
            if not part or NONE.match(part) or len(part) > 80:
                continue
            giver, m = "", GIVER.search(part)
            if m and (ROLE.search(m[1]) or re.search(r"提供|给|出具|准备|from|by", m[0], re.I)):
                giver, part = m[1].strip(), part[:m.start()].strip()
            ns = names(part)
            if ns:
                out.append({"name": ns[0], "more": ns[1:], "from": giver, "tmpl": ""})
    return out


class Reader:
    """Goes over the units of one file once and keeps the facts and links it finds."""

    def __init__(self, units: list[dict], title: str = "", fallback: str = ""):
        self.u, self.title, self.fallback = units, title, fallback
        self.facts, self.links, self.parts = [], [], []
        self.proc: dict[str, int] = {}          # key -> fact
        self.steps: dict[int, list[int]] = {}
        self.cur: int | None = None             # the process we are in
        self.last: int | None = None            # the step we are in
        self.heads: list[tuple[int, str, int]] = []
        self.under = ""                         # the field a heading or a lone label opened: "需要的资料"
        self.wait: list[tuple[int, str]] = []   # "目的：...", read before it was clear that this heading is a process

    # -------- keeping
    def fact(self, kind: str, text: str, i: int) -> int:
        self.facts.append({"kind": kind, "text": tidy(text).replace("\n", " ")[:300], "u": i})
        return len(self.facts) - 1

    def link(self, a: int, b: int, kind: str, why: str = "") -> None:
        self.links.append((a, b, kind, why))

    def named(self, kind: str, it: dict, i: int) -> int:
        f = self.fact(kind, it["name"], i)
        for m in it.get("more") or []:
            self.link(f, self.fact("alias", m, i), "alias")
        return f

    def process(self, name: str, i: int) -> int:
        name = re.sub(r"\s*\bV\d+(?:\.\d+)*\b", "", name, flags=re.I)                       # the version and "（试行）" are not the name
        name = re.sub(r"\s*[（(][^（()）A-Za-z]*[)）]\s*$", "", name) or name
        ns = names(name) or [tidy(name)]
        k = key(ns[0])
        if k in self.proc:
            self.cur = self.proc[k]
        else:
            self.cur = self.named("process", {"name": ns[0], "more": ns[1:]}, i)
            for n in ns:
                self.proc[key(n)] = self.cur
            self.steps[self.cur] = []
        self.last = None
        if self.wait and self.heads and key((names(self.heads[-1][1]) or [""])[0]) == k:
            todo, self.wait = self.wait, []
            for at, t in todo:
                self.fields(self.cur, t, at)
        return self.cur

    def step(self, name: str, i: int, n: str = "") -> int:
        if self.cur is None:
            raise ValueError("a step without a process")
        s = self.fact("step", names(name)[0] if names(name) else name, i)
        self.steps[self.cur].append(s)
        self.link(s, self.cur, "step", str(len(self.steps[self.cur])))
        for m in names(name)[1:]:
            self.link(s, self.fact("alias", m, i), "alias")
        self.last = s
        return s

    def give(self, to: int, what: str, v, i: int) -> None:
        """A field of a process, a step, a role, a paper."""
        if what in ("goal", "when", "code"):
            t = flat(v)
            if t and not NONE.match(t):
                self.link(to, self.fact(what, t, i), what)
            return
        if what == "en":
            if flat(v):
                self.link(to, self.fact("alias", flat(v), i), "alias")
            return
        for it in items(v):
            kind = {"tmpl": "template", "from": "role", "ask": "ask", "paper": "in"}.get(what, what)
            if kind == "role" and (len(it["name"]) > 40):
                continue
            f = self.named({"in": "paper", "out": "paper", "ask": "ask"}.get(kind, kind), it, i)
            self.link(to, f, "from" if what == "from" else kind)
            if it["from"]:
                self.link(f, self.named("role", {"name": names(it["from"])[0], "more": names(it["from"])[1:]}, i), "from")
            if it["tmpl"]:
                self.link(f, self.fact("template", it["tmpl"], i), "template")

    # -------- the walk
    def run(self) -> "Reader":
        kids: dict[int, set[str]] = {}
        for u in self.u:
            if u["up"] is not None and u["rec"]:
                kids.setdefault(u["up"], set()).add(str(u["rec"].get("_key") or ""))
        self.is_proc = {}
        for i, u in enumerate(self.u):
            part_name = None
            if u["head"] and (u["head"] <= 3 or u["loc"].startswith("page ")):
                part_name = None if not u["rec"] and u["head"] > 1 and field((names(u["text"]) or [""])[0]) and self.parts else u["text"] if not u["rec"] else self._name(u["rec"]) or u["text"][:60]
            if u["rec"]:
                self.record(i, u, kids.get(i) or set())
                if self.newpart:
                    part_name = self.newpart
            elif u["head"]:
                self.heading(i, u)
            else:
                self.line(i, u)
            if part_name is not None or not self.parts:
                self.parts.append({"name": tidy(part_name or self.title or self.fallback or u["text"][:40])[:120], "at": i})
        return self

    newpart = ""

    def _name(self, rec: dict) -> str:
        got = {field(k): v for k, v in rec.items() if not str(k).startswith("_")}
        return next((flat(got[k]) for k in ("name", "process", "step", "paper", "role", "review", "tmpl") if flat(got.get(k))), "")

    def heading(self, i: int, u: dict) -> None:
        if u["loc"].startswith("page ") and u["head"] == 4:
            return
        self.heads = [h for h in self.heads if h[0] < u["head"]]
        f = field(names(u["text"])[0] if names(u["text"]) else "")
        self.under = "" if f in ("name", "code", "n") else f
        if f:                                       # "步骤", "需要的资料": a label, the process stays
            if self.cur is None and f in ("steps", "step", "in", "out", "role", "review"):
                self.open(i)
            return
        m = NUMBERED.match(u["text"])
        if u["head"] == 4 and self.cur is not None and m and self.under != "steps" and self.steps[self.cur] is not None and re.match(r"步骤|第.+步|step", u["text"], re.I):
            self.step(m[2], i)
            return
        if re.search(r"步骤|\bsteps\b", u["text"], re.I) and sum(bool(NUMBERED.match(BULLET.sub("", x["text"]))) for x in self.u[i + 1:i + 6] if not x["head"]) >= 2 and self.heads:
            self.under = "steps"                    # "九个步骤，谁来做": the chapter above it is the process
            self.cur = self.last = None
            self.open(i)
            return
        self.heads.append((u["head"], u["text"], i))
        self.cur = self.last = None
        self.wait = []
        if any(PROC.search(n) for n in names(u["text"])):
            self.process(u["text"], i)

    def open(self, i: int) -> bool:
        """The nearest heading that is a name becomes the process."""
        if self.cur is not None:
            return True
        for _, t, at in reversed(self.heads):
            t = re.sub(r"\s*(?:\d+\s*个?步骤?|steps?)$", "", t, flags=re.I)
            if not field(t) and not PLAIN.match(t) and 2 <= len(t) <= 60:
                self.process(t, at)
                return True
        t = self.title or self.fallback
        if t and not field(t) and not PLAIN.match(t) and self.heads:
            self.process(t[:60], self.heads[0][2])
            return True
        return False

    def line(self, i: int, u: dict) -> None:
        t = u["text"]
        bare = BULLET.sub("", t)
        m = NUMBERED.match(bare)
        lab = re.match(r"^(.{1,24}?)\s*[：:]\s*(.*)$", bare, re.S)
        f = field(lab[1]) if lab else ""
        if f and not lab[2].strip():                    # "需要的资料：" alone opens a list
            self.under = f
            return
        if f in ("in", "out", "role", "tmpl", "review", "from", "ask", "next", "prev", "when", "goal", "paper", "code") and not (m and f == "step"):
            if self.cur is None and (f in ("in", "out", "role") or self.under == "steps") and self._procish(i):
                self.open(i)
            if self.cur is None:
                self.wait.append((i, f"{lab[1]}：{lab[2]}"))
            else:
                to = self.last if self.last is not None and f in ("in", "out", "role", "tmpl", "when", "paper", "goal", "from") else self.cur
                self.fields(to, f"{lab[1]}：{lab[2]}", i)
            return
        if self.under == "role" and lab and BULLET.match(t) and 2 <= len(lab[1]) <= 12 and lab[2].strip():         # "- 变更经理：对分类、排期和关闭负责"
            self.give(self.named("role", {"name": lab[1].strip()}, i), "goal", lab[2], i)
            return
        if m and (self.under in ("steps", "step") or self.cur is not None and self.under in ("", "process") or self._procish(i)) and self.open(i):
            self.free_step(m[2], i)
            return
        if self.cur is not None and self.under in ("steps", "step") and (BULLET.match(t) or "→" in t or "->" in t):
            for x in re.split(r"\s*(?:→|->|=>)\s*", bare):
                if x.strip():
                    self.free_step(x, i)
            return
        if self.cur is not None and ("→" in t or "->" in t) and not self.steps[self.cur]:       # "勘察 → 评审 → 安装" is the flow in one line
            for x in re.split(r"\s*(?:→|->|=>)\s*", bare):
                if x.strip() and len(x) < 60:
                    self.free_step(x, i)
            return
        if self.cur is not None and self.under in ("in", "out", "paper", "role", "review", "tmpl", "next", "ask") and (BULLET.match(t) or m) and len(bare) < 120:
            self.give(self.cur, self.under, m[2] if m else bare, i)

    def _procish(self, i: int) -> bool:
        """A numbered line under a heading that is not called a process counts only when its neighbours name people or papers too."""
        near = [self.u[j]["text"] for j in range(i, min(len(self.u), i + 8)) if not self.u[j]["head"]]
        hits = sum(bool(NUMBERED.match(BULLET.sub("", t)) and re.search(r"负责人?[：:]|输出[：:]|输入[：:]|\b(?:owner|output|input|by)[:：]", t, re.I) or re.search(r"[（(][^（()）]{2,20}(?:经理|工程师|专员|主管|队长|manager|engineer|officer|lead)[)）]", t, re.I)) for t in near)
        return hits >= 2

    def free_step(self, t: str, i: int) -> None:
        """"做出厂检查（质检工程师）。输入：检查记录表；输出：检查报告"."""
        cuts = re.split(r"\s*[。；;|\n]\s*|\s{2,}|(?<=[^\s：:])[，,]\s*(?=[^，,：:]{1,8}[：:])", t)
        name = cuts[0].strip(" 。.")
        lab = re.match(r"^(.{2,30}?)\s*[：:]\s*(.+)$", name)
        role = ""
        if lab and ROLE.search(lab[1].strip()):
            role, name = lab[1].strip(), lab[2].strip()
        elif lab and field(lab[1]) in ("step", "name"):
            name = lab[2].strip()
        m = re.search(r"\s*[（(]\s*(?:负责人?|owner|by)?\s*[：:]?\s*([^（()）]{2,40})[)）]$", name, re.I)
        if m and (ROLE.search(m[1].strip()) or re.search(r"负责|owner|by", m[0], re.I)):
            role, name = m[1].strip(), name[:m.start()].strip()
        if not role and (m := SUBJECT.match(name)) and len(name) - m.end() >= 2:
            role, name = m[1], name[m.end():]
        elif not role and (m := BYWHOM.search(name)):
            role = m[1]
        if len(name) < 2:
            return
        s = self.step(name[:120], i)
        if role:
            self.give(s, "role", role, i)
        for c in cuts[1:]:
            self.fields(s, c, i)

    def fields(self, to: int, text: str, i: int) -> None:
        """"负责人：李 | 输入：A、B": every label it knows goes to the step or the process."""
        for c in re.split(r"\s*[；;|\n]\s*|。\s*", text):
            m = re.match(r"^\s*(.{1,24}?)\s*[：:]\s*(.+)$", c, re.S)
            f = field(m[1]) if m else ""
            if f and f not in ("n", "name", "step", "steps", "process"):
                self.give(to, "in" if f == "paper" else f, m[2], i)

    def record(self, i: int, u: dict, kids: set[str]) -> None:
        self.newpart = ""
        rec = u["rec"]
        kind = LISTS.get(str(rec.get("_key") or "").lower(), "")
        got: dict = {}
        for k, v in rec.items():
            if not str(k).startswith("_") and (f := field(k)):
                got.setdefault(f, v)
        up = self.is_proc.get(u["up"])
        name = flat(got.get("name"))
        steps_below = bool({"step"} & {LISTS.get(k.lower(), "") for k in kids})
        if "step" not in got and "steps" in got and not isinstance(got["steps"], list):       # a column named "步骤"
            got["step"] = got.pop("steps")
        if u["up"] is None and not u["head"] and "_key" not in rec and not kids and not kind:
            return self.row(i, got)
        if kind == "step" and (up is not None or got.get("process")):
            if got.get("process"):
                self.process(flat(got.pop("process")), i)
            else:
                self.cur = up
            s = self.step(flat(got.get("step")) or name or u["text"][:60], i, flat(got.get("n")))
            self.rest(s, got, i, ("step", "name", "n", "process"))
            self.is_proc[i] = self.cur                  # activities inside a stage are steps of the same process, right after it
            return None
        if steps_below or kind == "process" or isinstance(got.get("steps"), list):
            title = flat(got.get("process")) if not name else name
            if not title:
                return None
            self.newpart = title if u["head"] or steps_below or kind == "process" else ""
            p = self.is_proc[i] = self.process(title, i)
            self.rest(p, got, i, ("name", "process", "steps", "n"))
            for x in got.get("steps") or [] if isinstance(got.get("steps"), list) else []:
                if isinstance(x, dict):
                    g = {field(k): v for k, v in x.items() if field(k)}
                    s = self.step(flat(g.get("step") or g.get("name") or next(iter(x.values()), "")), i)
                    self.rest(s, g, i, ("step", "name", "n", "process"))
                elif flat(x):
                    self.free_step(NUMBERED.sub(r"\2", flat(x)), i)
            return None
        if kind in ("role", "paper", "tmpl", "review", "in", "out"):
            got = {**({"paper" if kind in ("in", "out") else kind: name} if name else {}), **{k: v for k, v in got.items() if k != "name"}}
            if up is not None and kind in ("in", "out", "paper", "review", "tmpl", "role"):
                self.cur = up
                v = {("name" if k == kind or k == "paper" else k): x for k, x in got.items()}
                self.give(up, "in" if kind == "paper" else kind, [v], i)
                return None
            return self.row(i, got)
        if up is not None:
            self.is_proc[i] = up
        elif u["head"] and name:                        # a page with a name and its text below it
            self.heads, self.cur, self.last, self.under, self.wait = [(1, name, i)], None, None, "", []
            if PROC.search(name):
                self.process(name, i)
        return None

    def rest(self, to: int, got: dict, i: int, but: tuple) -> None:
        for k, v in got.items():
            if k and k not in but:
                self.give(to, "in" if k == "paper" else k, v, i)

    def row(self, i: int, got: dict) -> None:
        """One row of a table that says what its columns are."""
        proc = flat(got.get("process"))
        if proc and names(proc):
            before = self.cur
            if self.process(proc.split("\n")[0], i) != before:
                self.newpart = names(proc)[0]
        if got.get("step"):
            if self.cur is None and not self.open(i):
                return
            s = self.step(NUMBERED.sub(r"\2", flat(got["step"])) if NUMBERED.match(flat(got["step"])) else flat(got["step"]), i, flat(got.get("n")))
            self.rest(s, got, i, ("step", "steps", "n", "process", "name"))
            if not got.get("role"):                     # a RACI table: R under a role means this role does it
                for k, v in (self.u[i]["rec"] or {}).items():
                    if re.fullmatch(r"(?:[AR]\s*[/,、]?\s*)*R(?:\s*[/,、]?\s*[ACI])*", flat(v)) and not field(k):
                        self.give(s, "role", k, i)
            return
        if got.get("review") and (got.get("role") or proc or got.get("in") or got.get("paper") or got.get("when")):
            for it in items(got["review"])[:1]:
                f = self.named("review", it, i)
                if proc:
                    self.link(self.cur, f, "review")
                self.rest(f, got, i, ("review", "process", "n", "name"))
            return
        thing = got.get("paper") or got.get("in") or (got.get("name") if got.get("from") or got.get("tmpl") else None)
        if thing and (got.get("from") or got.get("tmpl") or proc or got.get("role")):
            for it in items(thing):
                f = self.named("paper", it, i)
                if self.cur is not None and proc:
                    self.link(self.cur, f, "in")
                if it["from"]:
                    self.give(f, "from", it["from"], i)
                for k in ("from", "tmpl", "when", "goal", "ask", "en"):
                    if got.get(k):
                        self.give(f, k, got[k], i)
                if not got.get("from") and got.get("role"):
                    self.give(f, "from", got["role"], i)
            return
        if got.get("role") and not proc and (got.get("goal") or got.get("ask") or got.get("en")):
            for it in items(got["role"])[:1]:
                f = self.named("role", it, i)
                self.rest(f, got, i, ("role", "n", "name", "process"))
            return
        if proc:
            self.rest(self.cur, got, i, ("process", "n", "name", "step", "steps"))


def understand(units: list[dict], title: str = "", fallback: str = "") -> dict:
    """{"facts": [{"kind", "text", "u"}], "links": [(a, b, kind, why)], "parts": [{"name", "at"}]}. A process without a step and without a
    paper, a role or a next one is only a heading: it goes."""
    r = Reader(units, title, fallback).run()
    busy = {a for a, _, k, _ in r.links if k != "alias"} | {b for _, b, k, _ in r.links if k == "step"}
    drop = {n for n, f in enumerate(r.facts) if f["kind"] == "process" and n not in busy}
    if drop:
        gone = drop | {b for a, b, _, _ in r.links if a in drop}
        new, facts = {}, []
        for n, f in enumerate(r.facts):
            if n not in gone:
                new[n] = len(facts)
                facts.append(f)
        r.facts, r.links = facts, [(new[a], new[b], k, w) for a, b, k, w in r.links if a in new and b in new]
    return {"facts": r.facts, "links": r.links, "parts": r.parts}
