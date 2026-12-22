"""The deck of a project from its settled facts. No model: the same papers give the same deck, and every figure is a cell of a paper.

A page that lacks its paper is still made when the reviewer expects it: it says what is missing and who has to bring it. Words from
the papers go on the slides as they are written there; the engine's own words are only labels and the sentence in the title.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from . import compose as CP
from . import exhibits as X
from . import papers as P

LOOKS = [{"pack": "hw-report", "density": "dense", "seed": 3}, {"pack": "hw-vivid", "density": "dense", "seed": 7}, {"pack": "huawei-red", "density": "dense", "seed": 5},
         {"pack": "hw-report", "density": "dense", "seed": 19}, {"pack": "hw-vivid", "density": "dense", "seed": 23}, {"pack": "huawei-red", "density": "dense", "seed": 31}]
RED = re.compile(r"高|high|severe|critical|严重", re.I)
MID = re.compile(r"中|med", re.I)
LAYERS = [("计算", r"服务器|计算|gpu|npu|训练|推理|server|compute|node(?!.*storage)", "server"), ("存储", r"存储|硬盘|storage|disk|flash", "database"),
          ("网络", r"交换|网络|网卡|光模块|路由|switch|network|optic|module|router|cable|线缆", "network"), ("机房设施", r"机柜|液冷|冷却|电源|配电|ups|rack|cool|power|cdu", "layers"),
          ("服务", r"服务|维保|培训|管理|迁移|安装|service|support|maintenance|training|install|migration|management", "users")]


def style_of(name: str) -> dict:
    return dict(LOOKS[int(hashlib.sha1(name.encode()).hexdigest(), 16) % len(LOOKS)], variety=True)


def cut(s: str, n: int) -> str:
    """Shorten for a narrow slot at a natural break. Only labels are shortened; a table cell keeps its words."""
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    m = max((i for i, c in enumerate(s[:n]) if c in "，,；;。 （("), default=0)
    return s[:m if m > n * .5 else n - 1].rstrip("，,；;。 （(") + ("" if m > n * .5 else "…")


def wide(s: str) -> int:
    return sum(2 if ord(c) > 0x2e80 else 1 for c in str(s or ""))


class Deck:
    def __init__(self, k: dict, s: dict, placed: dict[str, list[dict]] | None = None, wording: dict | None = None, made: dict | None = None):
        self.k, self.s, self.placed = k, s, placed or {}           # {page id: graphs, pictures and drawings of the papers} (assets.place)
        self.made = made or {"pages": {}, "book": None, "assets": {}}
        self.names = {f["id"]: f for f in k["fields"]}
        self.word = wording or {}
        self.gaps: list[str] = []

    # ---- facts
    def show(self, fid: str, default: str = "") -> str:
        g = self.s["fields"].get(fid)
        if not g:
            return default
        f = self.names.get(fid, {})
        v = g["value"]
        if f.get("type") == "money":
            return f"{v['cur']} {v['n']:,.0f}".strip()
        if f.get("type") == "number":
            return f"{v:g}"
        return str(g["show"])

    def val(self, fid: str):
        return (self.s["fields"].get(fid) or {}).get("value")

    def rows(self, tid: str) -> list[dict]:
        return (self.s["tables"].get(tid) or {}).get("rows") or []

    def items(self, lid: str) -> list[str]:
        return (self.s["lists"].get(lid) or {}).get("items") or []

    def check(self, cid: str) -> dict:
        return next((c for c in self.s["checks"] if c["id"] == cid), {"state": "unknown", "detail": ""})

    def src(self, *ids: str) -> str:
        seen = []
        for i in ids:
            g = self.s["fields"].get(i) or self.s["tables"].get(i) or self.s["lists"].get(i)
            if not g:
                continue
            t = "项目组确认" if g.get("role") == "you" else f"{g['paper']}（{g['loc']}）" if g.get("loc") else g.get("paper") or ""
            if t and all(t.split("（")[0] != x.split("（")[0] for x in seen):
                seen.append(t)
        return "；".join(seen[:3])

    def day(self, fid: str) -> str:
        v = self.val(fid)
        return f"{int(v[5:7])}月{int(v[8:10])}日" if v else ""

    def table(self, tid: str, cols: list[tuple], rows: list[dict] | None = None, status: str | None = None, **k) -> dict:
        """A native table with only the columns that hold something. cols: (key, label, width)."""
        rows = self.rows(tid) if rows is None else rows
        have = [(c, l, w) for c, l, w in cols if any((r.get(c) or "") for r in rows)]
        out = []
        for r in rows:
            rec = {c: str(r.get(c) or "—").strip() for c, _, _ in have}
            out.append({c: (P.date_of(v) if P.DATE.fullmatch(v) else None) or v for c, v in rec.items()})
        columns = []
        for c, l, w in have:
            num = all(re.fullmatch(r"[\d,.% ]+", x[c]) or x[c] == "—" for x in out)
            longest = max(wide(x[c]) for x in out)
            columns.append({"key": c, "label": l, "width": round(max(.45, min(3.2, w * (.6 + min(longest, 60) / 40))), 2), **({"align": "right"} if num and any(x[c] != "—" for x in out) else {})})
        if status and any(c == status for c, _, _ in have):
            next(c for c in columns if c["key"] == status)["format"] = "status"
        return {"type": "table", "style": "lines", "columns": columns, "rows": out, **k}

    def missing(self, page: dict, *_) -> dict:
        """The reviewer expects this page and no paper holds it: the slide says what to bring and who has it."""
        self.gaps.append(page["id"])
        rows = [{"a": a, "b": b, "c": c} for a, b, c in page.get("bring") or [[page["zh"], "项目经理", "评审人会问到"]]]
        return {"layout": "table", "title": f"{page['zh']}：==还差 {len(rows)} 份资料==", "source": "项目资料清单",
                "blocks": [{"type": "table", "style": "lines", "columns": [{"key": "a", "label": "要什么", "width": 1.1}, {"key": "b", "label": "谁能给", "width": .8}, {"key": "c", "label": "为什么要", "width": 1.8}], "rows": rows},
                           {"type": "callout", "tone": "accent", "label": "怎么补", "text": "把资料放进这个项目再生成一次，这一页会自动填好。"}]}

    # ---- pages
    def build(self, size: dict | None = None) -> dict:
        """{"spec", "pages": [page id per slide], "gaps"}. `size` holds a smaller row cap for pages that did not fit."""
        size = size or {}
        slides, ids = [], []
        self.gaps, self.team_shown = [], False
        self.shown: dict[int, list[dict]] = {}          # slide index -> the assets on it
        self.over: list[dict] = []
        tight = {i[2:] for i, v in size.items() if i.startswith("x:") and v}
        room = X.MOST
        order = self.word.get("order") or [p["id"] for p in self.k["pages"]]
        by = {p["id"]: p for p in self.k["pages"]}
        secs, mate = [], None
        for pid in order:
            p = by.get(pid)
            if not p:
                continue
            p = dict(p, zh=(self.word.get("names") or {}).get(pid) or p["zh"], section=(self.word.get("sections") or {}).get(pid) or p["section"])
            if pid in self.made["pages"]:           # written by a model and proved line by line (compose.py)
                got = CP.slide(self.made["pages"][pid], self.made["book"], self.made["assets"], size.get("m:" + pid, 0))
                got = [got]
            else:
                got = (getattr(self, "p_" + pid, None) or self.page)(p, max(0, size.get(pid, 0)))
            if size.get(pid, 0) < 0 and got:
                got = [plain(x) for x in got] if isinstance(got, list) else plain(got)
            # two short tables of one chapter share a page: a page with three lines on it looks unfinished
            if got and p.get("table") and not p.get("words") and slides and mate and isinstance(got, list) and len(got) == 1 and len(self.rows(p["table"])) <= 4 and mate[1] == p["section"]:
                prev, tb = slides[-1], got[0]["blocks"][0]
                prev["blocks"][0].setdefault("title", mate[0])
                prev.update(layout="stack", title=prev["title"].replace("==", "") + "；" + got[0]["title"], source="；".join(x for x in (prev.get("source"), got[0].get("source")) if x))
                prev["blocks"].append(dict(tb, title=p["zh"]))
                mate = None
                continue
            mate = (p["zh"], p["section"]) if got and p.get("table") and not p.get("words") and isinstance(got, list) and len(got) == 1 and len(self.rows(p["table"])) <= 4 else None
            got = got if isinstance(got, list) else [got] if got else []
            mine = [a for a in self.placed.get(pid) or [] if a.get("blob") or a["kind"] == "chart"]
            if pid == order[-1]:                        # what fits no page stands before the last one
                extra = X.slides([a for a in self.placed.get("more") or [] if a.get("blob") or a["kind"] == "chart"], tight)
                room = self._add(extra, slides, ids, secs, "资料里的图", room)
            on = [a for sl in got for a in sl.pop("_assets", [])]
            for sl in got:
                if p["section"] and p["section"] not in secs:
                    secs.append(p["section"])
                if sl["layout"] not in ("cover", "closing"):
                    sl.setdefault("kicker", p["section"])
                    sl["tab"] = secs.index(p["section"]) if p["section"] in secs else 0
                slides.append(sl)
                ids.append(pid)
            if on:
                self.shown[len(slides) - len(got)] = on
            if mine and pid != "cover":
                before = len(slides)
                room = self._add(X.slides([a for a in mine if all(a["id"] != b["id"] for b in on)], tight), slides, ids, secs, p["section"], room)
                mate = mate if len(slides) == before else None          # the page behind it is a picture now, not the short table
        slides, ids = self._fill(slides, ids, size)
        name = self.show("project") or self.k["zh"]
        spec = {"kind": "deck", "meta": {"title": f"{cut(name, 40)} {self.k['zh']}", "lang": "zh", "tabs": secs, "date": dt.date.today().strftime("%Y年%m月")}, "style": self.word.get("style") or style_of(name), "slides": slides}
        return {"spec": spec, "pages": ids, "gaps": list(self.gaps), "shown": self.shown, "over": self.over}

    def _fill(self, slides: list, ids: list, size: dict) -> tuple[list, list]:
        """No page with two or three lines on it: two short tables of one chapter share a page, a short table takes the chapter's lone
        picture beside it, and what is still alone becomes cards across the page. `size["split:<page>"]` undoes it where it did not fit."""
        def thin(i):
            sl, b = slides[i], slides[i].get("blocks") or []
            return sl.get("layout") == "table" and len(b) == 1 and b[0].get("type") == "table" and 0 < len(b[0]["rows"]) <= 4 and ids[i] not in self.gaps and not size.get("split:" + ids[i])

        def lone(i):
            b = slides[i].get("blocks") or []
            return ids[i].startswith("x:") and slides[i]["layout"] == "stack" and b[0].get("type") == "image" and self.shown[i][0]["kind"] != "drawing"
        zh = {p["id"]: (self.word.get("names") or {}).get(p["id"]) or p["zh"] for p in self.k["pages"]}
        gone: set[int] = set()
        for i in range(len(slides)):
            if i in gone or not thin(i):
                continue
            sec = slides[i].get("kicker")
            j = next((j for j in range(i + 1, len(slides)) if j not in gone and slides[j].get("kicker") == sec and thin(j)), None)
            if j is not None:
                a, b = slides[i], slides[j]
                a["blocks"] = [dict(a["blocks"][0], title=a["blocks"][0].get("title") or zh.get(ids[i], "")), dict(b["blocks"][0], title=b["blocks"][0].get("title") or zh.get(ids[j], ""))]
                a.update(layout="stack", title=a["title"].replace("==", "") + "；" + b["title"], source="；".join(dict.fromkeys(x for t in (a, b) for x in (t.get("source") or "").split("；") if x)))
                gone.add(j)
                continue
            j = i + 1                       # only the picture placed on this very page: it stands right behind it
            if j < len(slides) and j not in gone and slides[j].get("kicker") == sec and lone(j):
                b = slides[j]
                note = [x for x in b["blocks"] if x["type"] != "image"]
                slides[i].update(layout="panels", source="；".join(x for x in (slides[i].get("source"), b.get("source")) if x),
                                 blocks=[dict(slides[i]["blocks"][0], col=0, col_weight=1.5), dict(b["blocks"][0], col=1, caption=X.cut(self.shown[j][0]["title"], 30))] + note)
                self.shown[i] = self.shown.pop(j)
                gone.add(j)
                continue
            t = slides[i]["blocks"][0]
            if len(t["rows"]) >= 2 and len(t["columns"]) >= 3:
                c0, *cs = [c for c in t["columns"]]
                slides[i].update(layout="stack", blocks=[{"type": "cards", "cols": len(t["rows"]), "style": "top", "numbered": True, "items": [{"title": r[c0["key"]], "points": [f"{c['label']}：{r[c['key']]}" for c in cs if r.get(c["key"]) not in ("—", "", None)]} for r in t["rows"]]}])
        keep = [i for i in range(len(slides)) if i not in gone]
        self.shown = {n: self.shown[i] for n, i in enumerate(keep) if i in self.shown}
        return [slides[i] for i in keep], [ids[i] for i in keep]

    def _add(self, got: list, slides: list, ids: list, secs: list, section: str, room: int) -> int:
        for sl, on in got:
            if room <= 0:
                self.over += on
                continue
            if section and section not in secs:
                secs.append(section)
            head = ((self.made or {}).get("heads") or {}).get(on[0]["id"]) if len(on) == 1 else None
            if head:
                sl["title"] = head
            sl.update(kicker=section, tab=secs.index(section) if section in secs else 0)
            self.shown[len(slides)] = on
            slides.append(sl)
            ids.append("x:" + on[0]["id"])
            room -= 1
        return room

    def page(self, p: dict, n: int):
        """A page the kind describes with a table and a sentence: enough for the pages a team adds itself."""
        got = self._page(p, n)
        words = p.get("words") or []        # what the team wrote itself stays on the page, in its own words
        if not words:
            return got
        bl = {"type": "bullets", "items": words[:9]}
        first = got[0] if isinstance(got, list) and got else got
        if first:
            first["layout"] = "stack"
            first["blocks"].append(dict(bl, title="说明"))
            return got
        return {"layout": "stack", "title": p["zh"], "source": "沿用原来的文字", "blocks": [bl]}

    def _page(self, p: dict, n: int):
        if p.get("table"):
            rows = self.rows(p["table"])
            if not rows:
                return None if p.get("optional") else self.missing(p)
            cap = n or 10
            say = p.get("say", "{n} 条").format(n=len(rows))
            if p.get("bad"):
                col, rx, words = p["bad"]
                b = [r for r in rows if re.search(rx, r.get(col) or "", re.I)]
                say += "，" + (f"=={words.format(b=len(b))}==" if b else f"=={p.get('good', '没有问题')}==")
            parts = [rows[i:i + cap] for i in range(0, len(rows), cap)]
            return [{"layout": "table", "title": say + (f"（{i + 1}/{len(parts)}）" if len(parts) > 1 else ""), "source": self.src(p["table"]), "blocks": [self.table(p["table"], [tuple(c) for c in p["cols"]], x)]} for i, x in enumerate(parts)]
        if p.get("facts"):
            rows = [{"a": self.names[i]["zh"], "b": self.show(i) + (f" {self.names[i]['unit']}" if self.names[i].get("unit") else ""), "c": self.src(i).split("（")[0]} for i in p["facts"] if self.val(i) is not None and i in self.names]
            if not rows:
                return None
            return {"layout": "table", "title": f"{p['zh']}：{rows[0]['a']}=={cut(rows[0]['b'], 30)}==", "source": self.src(*p["facts"]), "blocks": [{"type": "table", "style": "lines", "columns": [{"key": "a", "label": "项目", "width": .7}, {"key": "b", "label": "内容", "width": 1.8}, {"key": "c", "label": "出处", "width": 1}], "rows": rows[:n or 12]}]}
        return None

    def p_cover(self, p, n):
        c = self.k.get("cover")
        if c:                                   # a kind that is not about an order says itself what stands on its cover
            zh = {f["id"]: f["zh"] for f in self.k["fields"]}
            return {"layout": "cover", "kicker": self.k["en"], "title": self.show("project") or c["title"], "subtitle": "，".join(x for x in map(self.show, c.get("sub") or []) if x) or self.k["zh"],
                    "meta": [{"value": cut(self.show(i), 40), "label": zh.get(i, "")} for i in c.get("meta") or [] if self.show(i)] or [{"value": dt.date.today().isoformat(), "label": "日期"}], "image": {"art": "skyline-line", "hero": True}}
        meta = [{"value": x, "label": l} for l, x in (("客户", self.show("customer")), ("订单号", self.show("po_no")), ("订单总额" if self.show("po_no") else "项目金额", self.show("amount"))) if x]
        return {"layout": "cover", "kicker": self.k["zh"], "title": self.show("project") or "项目名称待补充",
                "subtitle": "，".join(x for x in (self.day("arrival") and f"{self.day('arrival')}到货", self.day("accept_date") and f"{self.day('accept_date')}初验", self.show("ma_years") and f"维保 {self.show('ma_years')} 年") if x) or self.k["zh"],
                "meta": meta or [{"value": dt.date.today().isoformat(), "label": "日期"}], "image": {"src": "photos/datacenter.jpg", "licence": "CC0"} if False else {"art": "skyline-line", "hero": True}}

    def p_summary(self, p, n):
        ks = []
        for fid, ic, foot in (("amount", "money", self.show("po_no") and f"订单 {self.show('po_no')}"), ("arrival", "truck", self.src("arrival")), ("accept_date", "check-circle", self.src("accept_date")), ("rack_kw", "gauge", self.show("rack_limit") and f"现场上限 {self.show('rack_limit')} kW")):
            if self.val(fid) is not None:
                f = self.names[fid]
                ks.append({"icon": ic if ic != "truck" else "calendar", "label": f["zh"], "value": self.show(fid), **({"unit": f["unit"]} if f.get("unit") else {}), "foot": cut(foot or "", 26)})
        bad = [c for c in self.s["checks"] if c["state"] == "fail" and not c["soft"]]
        good = [c for c in self.s["checks"] if c["state"] == "pass"]
        hi = [r for r in self.rows("risks") if RED.search(r.get("level") or "")]
        cards = [{"icon": "check-circle", "title": "已经具备", "value": str(len(good)), "unit": "项", "label": "评审要点有资料支持", "points": [c["zh"] for c in good[:6]] or ["暂无"]},
                 {"icon": "alert", "title": "会前要补", "value": str(len(bad)), "unit": "项", "label": "评审人会问到", "highlight": bool(bad), "points": [c["fix"] for c in bad[:5]] or ["没有"]},
                 {"icon": "shield", "title": "重点风险", "value": str(len(hi) or len(self.rows("risks"))), "unit": "条", "label": "等级高" if hi else "风险清单内", "points": [cut(r["risk"], 26) for r in (hi or self.rows("risks"))[:5]] or ["还没有风险清单"]}]
        say = "可以提交评审" if not bad else f"还有=={len(bad)} 项==要在会前补齐"
        when = f"{self.day('arrival')}到货、{self.day('accept_date')}初验，" if self.val("arrival") and self.val("accept_date") else ""
        bl = ([{"type": "kpis", "style": "card", "weight": .3, "items": ks}] if ks else []) + [{"type": "cards", "cols": 3, "style": "top", "items": cards}]
        say2 = [f"{c['fix']}（{cut(c['detail'], 40)}）" if c["detail"] and c["detail"] != "资料里没有找到" else c["fix"] for c in bad[:3]]
        if bad:
            bl.append({"type": "callout", "tone": "soft", "label": "先补", "text": "；".join(say2)})
        return {"layout": "stack", "title": f"{when}{say}", "subtitle": self.show("project"), "source": self.src("amount", "arrival", "risks") or "项目资料", "blocks": bl}

    def p_overview(self, p, n):
        ids = ("customer", "project", "po_no", "po_date", "amount", "payment_terms", "ma_years", "ma_start", "decision")
        rows = [{"a": self.names[i]["zh"], "b": self.show(i) + (f" {self.names[i]['unit']}" if self.names[i].get("unit") else ""), "c": self.src(i).split("（")[0]} for i in ids if self.val(i) is not None]
        needs = self.items("needs")
        if not rows and not needs:
            return self.missing(p, p["section"], "请提供 PO 或 SOW", ["客户", "项目名称", "订单号"])
        bl = []
        if rows:
            bl.append({"type": "table", "style": "lines", "col": 0, "col_weight": 1.5, "title": "基本信息", "columns": [{"key": "a", "label": "项目", "width": .7}, {"key": "b", "label": "内容", "width": 1.7}, {"key": "c", "label": "出处", "width": 1.2}], "rows": rows})
        if needs:
            bl.append({"type": "cards", "col": 1, "cols": 1, "style": "outline", "title": "客户需求", "items": [{"icon": ic, "title": x} for ic, x in zip(("target", "clock", "shield", "calendar", "flag"), needs[:5])]})
        cust = self.show("customer")
        t = f"{cust}：" if cust else ""
        return {"layout": "panels" if len(bl) > 1 else "stack", "title": f"{t}{len(needs)} 项需求，订单总额=={self.show('amount')}==" if needs and self.val("amount") else f"{t}项目基本信息", "source": self.src("customer", "needs"), "blocks": bl}

    def p_scope(self, p, n):
        a, b = self.items("scope_in"), self.items("scope_out")
        if not a and not b:
            return self.missing(p, p["section"], "请提供 SOW，或写出交付什么、不交付什么", ["交付范围内", "不在范围", "假设与前提"])
        c = self.items("assume")
        cols = [("范围内", a, "check-circle", False, "需要客户确认交付内容"), ("不在范围", b, "alert", True, "SOW 里没有写，评审前必须补上")] + ([("前提", c, "info", False, "")] if c else [])
        rows = [{"label": t, "sub": f"{len(x)} 项" if x else "没有写", "icon": ic, "tone": "accent" if hi else "ink", "items": [{"title": y} for y in x[:6]] or [{"title": note, "tag": "要补"}]} for t, x, ic, hi, note in cols]
        out = {"layout": "stack", "title": f"交付 {len(a)} 项，明确不交付=={len(b)} 项==" if b else f"交付 {len(a)} 项；==不交付什么还没有写明==", "source": self.src("scope_in", "scope_out"), "blocks": [{"type": "cards", "style": "outline", "rows": rows}]}
        poc = self.check("poc")
        if poc["state"] == "pass":
            out["blocks"].append({"type": "callout", "tone": "soft", "label": "约定", "text": "POC 结果不作为验收用例。"})
        elif not b:
            self.gaps.append(p["id"])
        return out

    def p_conditions(self, p, n):
        rows = self.rows("conditions")
        if not rows:
            return None
        dec = self.show("decision")
        mark = {"pass": "通过", "fail": "要补", "unknown": "未核对"}
        ck = [{"a": c["zh"], "b": mark[c["state"]], "c": cut(c["detail"], 50) or "—"} for c in sorted(self.s["checks"], key=lambda c: ("fail", "unknown", "pass").index(c["state"]))[:max(4, 9 - len(rows))]]
        more = [{"type": "table", "style": "lines", "title": "评审要点自查", "columns": [{"key": "a", "label": "要点", "width": 1.4}, {"key": "b", "label": "结果", "width": .5}, {"key": "c", "label": "说明", "width": 1.8}], "rows": ck}]
        return {"layout": "stack", "title": f"前期评审{'：' + dec if dec else '还没有结论'}，{len(rows)} 个条件都要跟到关闭", "source": self.src("conditions") + "；自查由程序核对资料得出",
                "blocks": more[:0] + [self.table("conditions", [("cond", "条件", 1.8), ("owner", "责任人", .8), ("due", "完成日期", .8), ("status", "状态", .7), ("ticket", "单号", .8)], rows[:n or 12], title="评审条件")] + more}

    def p_solution(self, p, n):
        rows = self.rows("boq")
        if not rows:
            return self.missing(p, p["section"], "请提供配置清单（BOQ）", ["硬件配置", "服务配置", "型号与数量"])
        if rows[0].get("unit_of") is not None:          # pasted from a quoting tool: every screw is a line, no picture of a solution
            if any(a["kind"] == "drawing" for a in self.placed.get("solution") or []):
                return None
            by: dict[str, list] = {}
            for r in rows:
                by.setdefault(r.get("unit_of") or r.get("group") or "", []).append(r)
            rows = [dict(v[0], name=u or v[0]["name"], model="") for u, v in by.items()]
        left = list(rows)
        bands = []
        for label, rx, _ in LAYERS:
            hit = [r for r in left if re.search(rx, r.get("name") or "", re.I) and (label != "服务" or True)]
            if label != "服务":
                hit = [r for r in hit if not re.search(LAYERS[-1][1], (r.get("name") or "") + " " + (r.get("group") or ""), re.I) or re.search(r"硬件|hardware", r.get("group") or "", re.I)]
            left = [r for r in left if all(r is not h for h in hit)]
            if hit:
                bands.append({"label": label, "style": "tint" if len(bands) % 2 else "dashed", "groups": [{"title": cut(r["name"], 22), "chips": [x for x in (f"{r.get('qty')} {r.get('unit') or ''}".strip(), r.get("model")) if x]} for r in hit[:5]]})
        if left:
            bands.append({"label": "其他", "style": "plain", "groups": [{"title": cut(r["name"], 22), "chips": [x for x in (f"{r.get('qty')} {r.get('unit') or ''}".strip(), r.get("model")) if x]} for r in left[:5]]})
        side = [{"icon": ic, "title": self.names[i]["zh"], "text": self.show(i)} for i, ic in (("network", "network"), ("os", "laptop"), ("software", "gear"), ("cooling", "gauge")) if self.val(i)]
        side += [{"icon": "server", "title": "机柜", "value": self.show("racks"), "unit": "个", "label": f"单柜 {self.show('rack_kw')} kW" if self.val("rack_kw") else ""}] if self.val("racks") is not None else []
        bl = [{"type": "diagram", "diagram": "arch", "bands": bands, **({"col": 0, "col_weight": 2.3} if side else {})}]
        if side:
            bl.append({"type": "cards", "col": 1, "cols": 1, "style": "outline", "items": side[:5]})
        main = max(rows, key=lambda r: P.money_of(r.get("amount") or "0")[0] if P.money_of(r.get("amount") or "0") else 0)
        return {"layout": "panels" if side else "stack", "title": f"方案共 {len(bands)} 层，主设备是{cut(main['name'], 24)} =={main.get('qty')} {main.get('unit') or '台'}==", "source": self.src("boq", "network", "os"), "blocks": bl}

    def p_boq(self, p, n):
        rows = self.rows("boq")
        if not rows:
            return None if "solution" in self.gaps else self.missing(p, p["section"], "请提供配置清单（BOQ）", ["硬件配置", "服务配置"])
        cap = n or 11
        t = self.s["tables"]["boq"]
        parts = [rows[i:i + cap] for i in range(0, len(rows), cap)]
        qty, tot = self.check("qty"), self.check("boq_sum")
        note = [c["detail"] for c in (qty, tot) if c["state"] == "fail"]
        amt = f"{t.get('cur', '')} {t['sum']:,.0f}".strip() if t.get("sum") else ""
        out = []
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            tb = self.table("boq", [("group", "类别", .6), ("name", "名称", 1.6), ("model", "型号", .9), ("qty", "数量", .5), ("unit", "单位", .4), ("price", "单价", .8), ("amount", "金额", .9)], part)
            for r in tb["rows"]:
                for c in ("price", "amount"):
                    v = P.number_of(r.get(c, "")) if c in r else None
                    if v is not None and re.fullmatch(r"[\d.,]+", r[c]):
                        r[c] = f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
            if last and amt and any(c["key"] == "amount" for c in tb["columns"]):
                tb["total"] = {tb["columns"][0]["key"]: "合计", "amount": f"{t['sum']:,.0f}"}
            bl = [tb]
            if last and note:
                bl.append({"type": "callout", "tone": "accent", "label": "要核对", "text": "；".join(note)})
            head = f"共 {len(rows)} 行，清单合计=={amt}==" if amt else f"共 {len(rows)} 行"
            if note:
                head = f"清单和订单对不上：{cut(note[0], 44)}"
            out.append({"layout": "table", "title": head + (f"（{i + 1}/{len(parts)}）" if len(parts) > 1 else ""), "source": self.src("boq"), "blocks": bl})
        return out

    def p_power(self, p, n):
        rows = [(a, b, self.val(a), self.val(b)) for a, b in (("rack_kw", "rack_limit"), ("total_kw", "total_limit"), ("racks", "rack_free"), ("weight", "floor"))]
        rows = [r for r in rows if r[2] is not None and r[3] is not None]
        if not any(r[0] == "rack_kw" for r in rows):
            miss = [self.names[i]["zh"] for i in ("rack_kw", "rack_limit", "total_kw", "total_limit") if self.val(i) is None]
            return self.missing(p, p["section"], "请提供单柜功耗和现场供电上限（工勘表里有）", miss[:4])
        items, over = [], []
        for a, b, x, y in rows:
            ok = x <= y
            if not ok:
                over.append(self.names[a]["zh"])
            u = self.names[a].get("unit") or ""
            items.append({"icon": "check-circle" if ok else "alert", "title": self.names[a]["zh"], "value": f"{x:g}", "unit": u, "label": f"现场 {y:g} {self.names[b].get('unit') or u}", "highlight": not ok, "tag": "满足" if ok else "超出"})
        x, y = self.val("rack_kw"), self.val("rack_limit")
        chart = {"type": "chart", "chart": "hbar", "title": "占现场能力的比例（%）", "categories": [self.names[a]["zh"] for a, _, _, _ in rows if a != "weight"], "values": [round(q / r * 100) for a, _, q, r in rows if a != "weight" and r], "unit": "%", "col": 1, "value_labels": "all"}
        if x > y:
            title = f"单柜 {x:g} kW 超过现场 {y:g} kW 上限，==方案必须先改=="
        else:
            title = f"单柜 {x:g} kW，在现场 {y:g} kW 上限内，==余量 {round((1 - x / y) * 100)}%=="
        ks = [{"icon": i["icon"], "label": i["title"], "value": i["value"], "unit": i["unit"], "delta": i["tag"], "foot": i["label"]} for i in items]
        chart.pop("col")
        side = [{"icon": "gauge", "title": "制冷", "text": self.show("cooling")}] if self.val("cooling") else []
        side += [{"icon": "server", "title": "机位", "text": f"需要 {self.show('racks')} 个，现场空 {self.show('rack_free')} 个"}] if self.val("racks") is not None and self.val("rack_free") is not None else []
        side += [{"icon": "scale", "title": "承重", "text": f"单柜 {self.show('weight')} kg，楼面上限 {self.show('floor')} kg/m2"}] if self.val("weight") is not None and self.val("floor") is not None else []
        bl = [{"type": "kpis", "style": "card", "weight": .3, "items": ks}, dict(chart, weight=.42)] + ([{"type": "cards", "cols": len(side), "style": "outline", "weight": .28, "items": side}] if side else [])
        return {"layout": "stack", "title": title, "source": self.src("rack_kw", "rack_limit", "total_limit"), "blocks": bl}

    def p_site(self, p, n):
        rows = self.rows("site")
        if not rows:
            return self.missing(p, p["section"], "请提供工勘表", ["供电", "机柜位", "制冷", "承重", "网络端口"])
        no = [r for r in rows if re.search(r"不|not|no\b|fail|超", r.get("result") or "", re.I)]
        tb = self.table("site", [("item", "检查项", 1), ("need", "要求", 1), ("actual", "现场情况", 1.2), ("result", "结论", .5)], rows[:n or 12])
        pic = [a for a in self.placed.get("site") or [] if a["kind"] == "photo" and a.get("blob")]
        pic = pic if len(pic) <= 2 else []               # more than two get pages of their own
        if pic:
            return {"layout": "panels", "title": f"工勘 {len(rows)} 项，" + (f"=={len(no)} 项不满足==：{cut('、'.join(r['item'] for r in no), 24)}" if no else "==全部满足=="), "source": self.src("site") + "；" + "、".join(dict.fromkeys(x["paper"] for x in pic)), "_assets": pic,
                    "blocks": [dict(tb, col=0, col_weight=1.7)] + [{"type": "image", "col": 1, **X._src(x), "caption": x["title"] or x["head"] or "现场照片"} for x in pic]}
        return {"layout": "table", "title": f"工勘 {len(rows)} 项，" + (f"=={len(no)} 项不满足==：{cut('、'.join(r['item'] for r in no), 24)}" if no else "==全部满足=="), "source": self.src("site"),
                "blocks": [self.table("site", [("item", "检查项", 1), ("need", "要求", 1), ("actual", "现场情况", 1.2), ("result", "结论", .5)], rows[:n or 12])]}

    def p_photos(self, p, n):
        return None                     # its photos come as pages of pictures (exhibits.slides)

    def p_plan(self, p, n):
        rows = self.rows("milestones")
        if not rows:
            rows = [{"name": self.names[i]["zh"], "end": self.show(i)} for i in ("po_date", "arrival", "install_start", "accept_date", "final_date") if self.val(i)]
        if not rows:
            return self.missing(p, p["section"], "请提供交付计划：到货、安装、验收的日期", ["到货", "安装", "初验", "终验"])
        tl = []
        for r in rows[:7]:
            d_ = P.date_of(r.get("end") or "")
            tl.append({"when": d_ or cut(r.get("end") or "未定", 12), "title": cut(r["name"], 26 if r["name"].isascii() else 12)})
        a, b = self.val("arrival"), self.val("accept_date")
        span = (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days if a and b else None
        spans = [(cut(r["name"], 16), P.date_of(r.get("start") or ""), P.date_of(r.get("end") or "")) for r in rows[:9]]
        spans = [x for x in spans if x[1] and x[2] and x[1] <= x[2]]
        gantt = None
        if len(spans) >= 3:
            z = dt.date.fromisoformat(min(x[1] for x in spans))
            wk = lambda v: round((dt.date.fromisoformat(v) - z).days / 7, 1)      # noqa: E731
            gantt = {"type": "chart", "chart": "gantt", "title": f"周数，从 {z.month}月{z.day}日 起", "categories": [x[0] for x in spans], "start": [wk(x[1]) for x in spans], "end": [wk(x[2]) for x in spans], "unit": "周", "weight": .42}
        bl = [{"type": "timeline", "weight": .22, "items": tl}] + ([gantt] if gantt else []) + [self.table("milestones", [("name", "里程碑", 1.4), ("start", "开始", .8), ("end", "完成", .8), ("owner", "负责人", .8)], [dict(r, start=P.date_of(r.get("start") or "") or r.get("start"), end=P.date_of(r.get("end") or "") or r.get("end")) for r in rows[:n or 9]])]
        bad = self.check("dates")
        if bad["state"] == "fail":
            bl.append({"type": "callout", "tone": "accent", "label": "日期倒挂", "text": bad["detail"]})
        return {"layout": "stack", "title": f"{self.day('arrival')}到货，{self.day('accept_date')}初验，中间==只有 {span} 天==" if span and span > 0 else f"交付计划共 {len(rows)} 个里程碑", "source": self.src("milestones", "arrival", "accept_date"), "blocks": bl}

    def p_raci(self, p, n):
        rows = self.rows("raci")
        if not rows:
            return self.missing(p, p["section"], "谁上架、谁布线、谁装系统、谁看告警？请给职责表", ["我方", "客户", "分包商"])
        ask = [c["zh"] + "：" + c["detail"] for c in map(self.check, ("sub", "os", "alarm")) if c["state"] == "fail"]
        tb = self.table("raci", [("task", "工作项", 1.8), ("us", "我方", .6), ("customer", "客户", .6), ("sub", "分包商", .6)], rows[:n or 11])
        for c in tb["columns"][1:]:
            c["align"] = "center"
        team = [dict(x, _d=P.number_of(x.get("days") or "")) for x in self.rows("team")]
        team = [x for x in team if x["_d"] is not None]
        self.team_shown = 2 <= len(team) <= 5
        r = sum(1 for x in rows if (x.get("customer") or "").strip().upper().startswith("R") or "R" == (x.get("customer") or "").strip())
        note = {"type": "callout", "tone": "accent" if ask else "soft", "label": "要补" if ask else "说明", "text": "；".join(ask) if ask else "R 负责执行，A 对结果负责，C 事前征求意见，I 事后告知"}
        if self.team_shown:
            tot = sum(x["_d"] for x in team)
            return {"layout": "panels", "title": (f"{len(rows)} 项工作都有负责方" if not ask else f"{len(rows)} 项工作已分工，==还有 {len(ask)} 处要写明==") + f"，投入 {tot:g} 人天", "source": self.src("raci", "team"),
                    "blocks": [dict(tb, col=0, col_weight=1.8), {"type": "chart", "chart": "hbar", "col": 1, "title": f"人天，合计 {tot:g}", "categories": [cut(x["role"], 18 if x["role"].isascii() else 10) for x in team], "values": [x["_d"] for x in team], "value_labels": "all"}, dict(note, col=1)]}
        return {"layout": "table", "title": f"{len(rows)} 项工作都有负责方" + (f"，其中=={r} 项由客户负责==" if r else "") if not ask else f"{len(rows)} 项工作已分工，==还有 {len(ask)} 处要写明==", "source": self.src("raci"),
                "blocks": [tb, {"type": "callout", "tone": "accent" if ask else "soft", "label": "要补" if ask else "说明", "text": "；".join(ask) if ask else "R 负责执行，A 对结果负责，C 事前征求意见，I 事后告知"}]}

    def p_team(self, p, n):
        rows = [dict(r, _d=P.number_of(r.get("days") or "")) for r in self.rows("team")]
        rows = [r for r in rows if r["_d"] is not None]
        if len(rows) < 2 or getattr(self, "team_shown", False):
            return None
        tot = sum(r["_d"] for r in rows)
        return {"layout": "panels", "title": f"投入 {len(rows)} 类角色，共=={tot:g} 人天==", "source": self.src("team"),
                "blocks": [dict(self.table("team", [("role", "角色", 1.4), ("people", "人数", .6), ("days", "人天", .6)], rows[:10]), col=0), {"type": "chart", "chart": "hbar", "col": 1, "title": "各角色人天", "categories": [cut(r["role"], 14) for r in rows[:8]], "values": [r["_d"] for r in rows[:8]], "unit": "人天", "value_labels": "all"}]}

    def p_parts(self, p, n):
        a, b = self.rows("third"), self.rows("spares")
        if len(a) + len(b) <= 6:
            return None         # few lines: they stand on the maintenance page
        bl = []
        if a:
            bl.append(self.table("third", [("part", "第三方部件", 1.4), ("buy", "谁采购", .7), ("install", "谁安装", .7), ("care", "谁维护", .7)], a[:6], title="第三方部件"))
        if b:
            bl.append(self.table("spares", [("part", "备件", 1.2), ("qty", "数量", .5), ("place", "存放地点", 1), ("when", "到位日期", .9)], b[:7], title="备件计划"))
        if not bl:
            return None
        t = "，".join(x for x in (f"{len(a)} 类第三方部件责任已写明" if a else "", f"{len(b)} 类备件已安排" if b else "==备件计划还没有==") if x)
        return {"layout": "stack", "title": t, "source": self.src("third", "spares"), "blocks": bl}

    def p_acceptance(self, p, n):
        rows = self.rows("cases")
        if not rows:
            return self.missing(p, p["section"], "请提供客户确认的验收用例和通过标准", ["基本用例", "测试方法", "通过标准"])
        poc = self.check("poc")
        if len(rows) <= 5 and not n:
            bl = [{"type": "cards", "cols": len(rows), "numbered": True, "connect": "arrow", "style": "top", "items": [{"title": r["case"], "text": r.get("method") or "", "points": ["通过标准：" + (r.get("criteria") or "没有写")]} for r in rows]}]
        else:
            bl = [self.table("cases", [("case", "用例", 1), ("method", "方法", 1.4), ("criteria", "通过标准", 1.3)], rows[:n or 11])]
        bl.append({"type": "callout", "tone": "soft", "label": "约定", "text": "POC 结果不作为验收用例。"} if poc["state"] == "pass" else {"type": "callout", "tone": "accent", "label": "要写明", "text": "POC 结果是否作为验收用例，资料里还没有说明。"})
        return {"layout": "table", "title": f"验收用 =={len(rows)} 个用例==，" + (f"计划{self.day('accept_date')}初验" if self.val("accept_date") else "初验日期待定"), "source": self.src("cases", "accept_date"), "blocks": bl}

    def p_care(self, p, n):
        items = [{"icon": ic, "title": self.names[i]["zh"], "text": self.show(i) + (f" {self.names[i]['unit']}" if self.names[i].get("unit") else "")} for i, ic in (("ma_start", "flag"), ("ma_years", "calendar"), ("sla", "clock")) if self.val(i) is not None]
        if not items:
            return self.missing(p, p["section"], "请写明维保从什么时候起算、几年、服务级别", ["维保起算", "维保年限", "服务级别"])
        al = [r for r in self.rows("raci") if re.search(r"告警|监控|monitor|alarm", r.get("task") or "", re.I)]
        items[0]["highlight"] = True
        few = len(self.rows("third")) + len(self.rows("spares")) <= 6
        th = self.table("third", [("part", "第三方部件", 1.4), ("buy", "谁采购", .7), ("install", "谁安装", .7), ("care", "谁维护", .7)], self.rows("third")[:4]) if self.rows("third") and few else None
        sp = self.table("spares", [("part", "备件", 1.2), ("qty", "数量", .5), ("place", "存放地点", 1), ("when", "到位日期", .9)], self.rows("spares")[:6]) if self.rows("spares") else None
        bl = [{"type": "cards", "cols": len(items), "style": "top", "weight": .3, "items": items}] + [x for x in (sp, th) if x]
        bl.append({"type": "callout", "tone": "soft" if al else "accent", "label": "告警", "text": f"{al[0]['task']}：客户 {al[0].get('customer') or '—'}，我方 {al[0].get('us') or '—'}，分包商 {al[0].get('sub') or '—'}" if al else "交付后谁看告警，资料里没有写"})
        s = f"维保 {self.show('ma_years')} 年，" if self.val("ma_years") is not None else ""
        return {"layout": "stack", "title": (f"{s}从=={self.show('ma_start')}==起算" if wide(self.show("ma_start")) <= 26 and not self.show("ma_start").isascii() else f"{s}起算点和服务级别==已经写明==") if self.val("ma_start") else f"{s}==起算日期待定==", "source": self.src("ma_start", "sla", "spares"), "blocks": bl}

    def p_business(self, p, n):
        rows = self.rows("payment")
        am = self.val("amount")
        if not rows and not am:
            return self.missing(p, p["section"], "请提供订单金额和付款节点", ["订单总额", "付款节点", "服务金额"])
        sv = self.val("service_amount")
        ks = [{"icon": "money", "label": "订单总额", "value": self.show("amount")}] if am else []
        if sv:
            ks.append({"icon": "users", "label": "服务金额", "value": self.show("service_amount"), "foot": f"占订单 {sv['n'] / am['n'] * 100:.1f}%" if am and am["n"] else ""})
        if len(ks) < 2 and not self.rows("payment"):
            return self.missing(p)
        bl = [{"type": "kpis", "style": "card", "items": ks}] if ks else []
        title = f"订单总额=={self.show('amount')}==" if am else "付款节点"
        if rows:
            pc = [P.number_of(r.get("pct") or "") for r in rows]
            rr = [dict(r, amount=r.get("amount") or (f"{am['cur']} {am['n'] * q / 100:,.0f}".strip() if am and q is not None else "")) for r, q in zip(rows, pc)]
            bl.append(self.table("payment", [("name", "付款节点", 1), ("pct", "比例", .5), ("amount", "金额", 1), ("when", "条件", 1.6)], rr[:n or 8]))
            if None not in pc and len(pc) > 1:
                run = [sum(pc[:j + 1]) for j in range(len(pc))]
                bl[-1].update(weight=.45)
                bl.append({"type": "chart", "chart": "column", "weight": .33, "title": "累计回款比例（%）", "categories": [cut(r["name"], 16) for r in rows], "values": run, "unit": "%", "value_labels": "all"})
            i = next((i for i, r in enumerate(rows) if re.search(r"初验|验收|accept|pac", r["name"], re.I) and not re.search(r"终|final", r["name"], re.I)), None)
            if None not in pc and i is not None:
                title = f"初验前能收=={sum(pc[:i]):g}%==，初验再收 {pc[i]:g}%"
        return {"layout": "stack", "title": title, "source": self.src("amount", "payment"), "blocks": bl}

    def p_risks(self, p, n):
        rows = self.rows("risks")
        if not rows:
            return self.missing(p, p["section"], "请提供风险清单：措施、责任人、关闭日期", ["风险", "措施", "责任人", "关闭日期"])
        rows = sorted(rows, key=lambda r: 0 if RED.search(r.get("level") or "") else 1 if MID.search(r.get("level") or "") else 2)
        hi = [r for r in rows if RED.search(r.get("level") or "")]
        bad = [c["zh"] + "，" + c["detail"] for c in map(self.check, ("risk_owner", "risk_due")) if c["state"] == "fail"]
        bl = [self.table("risks", [("risk", "风险", 1.6), ("level", "等级", .4), ("action", "措施", 1.7), ("owner", "责任人", .7), ("due", "关闭日期", .7)], rows[:n or 9])]
        if bad:
            bl.append({"type": "callout", "tone": "accent", "label": "要补", "text": "；".join(bad)})
        return {"layout": "table", "title": f"{len(rows)} 条风险，" + (f"最要紧的是=={cut(hi[0]['risk'], 26)}==" if hi else "没有高等级风险"), "source": self.src("risks"), "blocks": bl}

    def p_decision(self, p, n):
        bad = [c for c in self.s["checks"] if c["state"] == "fail" and not c["soft"]]
        items = [{"title": "同意按本方案交付" if not bad else "同意带条件通过，条件跟踪到关闭", "text": f"{self.day('arrival')}到货，{self.day('accept_date')}初验" if self.val("arrival") and self.val("accept_date") else "日期待补充", "owner": "评审组", "date": "本次会议"}]
        items += [{"title": c["fix"], "text": cut(c["detail"] if c["detail"] != "资料里没有找到" else c["why"], 40) or c["why"], "owner": "项目经理", "date": "会前"} for c in bad[:3]]
        return {"layout": "closing", "kicker": "请评审", "title": "请同意按本方案交付" if not bad else f"请同意==带条件通过==，{len(bad)} 项由项目组补齐", "subtitle": self.show("project"), "items": items}


def plain(slide: dict) -> dict:
    """The same words in a table: what a card page becomes when its cards do not fit (long names, wider fonts on another computer)."""
    out = dict(slide, blocks=[])
    for b in slide.get("blocks") or []:
        if b.get("type") != "cards":
            out["blocks"].append(b)
            continue
        groups = b.get("rows") or [{"label": "", "items": b.get("items") or []}]
        rows = []
        for g in groups:
            for it in g.get("items") or []:
                fig = f"{it.get('value') or ''} {it.get('unit') or ''} {it.get('label') or ''}".strip()
                rows.append({"g": g.get("label") or "", "a": str(it.get("title") or ""), "b": "；".join(str(x) for x in [fig, it.get("text"), *(it.get("points") or []), it.get("foot")] if x) or "—"})
        cols = ([{"key": "g", "label": "类别", "width": .5}] if any(r["g"] for r in rows) else []) + [{"key": "a", "label": "项目", "width": 1}] + ([{"key": "b", "label": "内容", "width": 2}] if any(r["b"] != "—" for r in rows) else [])
        out["blocks"].append({"type": "table", "style": "lines", "columns": cols, "rows": rows, **{k: b[k] for k in ("title", "col", "col_weight") if k in b}})
    return out


def make(k: dict, s: dict, placed: dict | None = None, wording: dict | None = None, made: dict | None = None, out: Path | None = None, formats=("pptx", "png"), log=lambda x: None) -> dict:
    """Build, render, and where a page does not fit, build again with fewer rows on it. The checks of the engine decide."""
    from .. import build as _b  # noqa: F401  (keeps the studio's asset path set up)
    from ... import engine
    d = Deck(k, s, placed, wording, made)
    size: dict[str, int] = {}
    best = None
    for turn in range(4):
        b = d.build(size)
        r = engine.render(b["spec"], formats=formats, out_dir=str(out) if out else None)
        per = r["report"].get("slides") or []
        fails = [(i, x) for i, sl in enumerate(per) for x in sl.get("issues") or [] if x.get("severity") == "fail"]
        log(f"build {turn + 1}: {len(per)} slides, {len(fails)} to fix")
        got = dict(b, report=r["report"], files=r["files"], fails=[f"{b['pages'][i]}: {x.get('rule')} {str(x.get('msg'))[:140]}" for i, x in fails if i < len(b["pages"])])
        if best is None or len(got["fails"]) < len(best["fails"]):
            best = got
        if not fails:
            break
        before = dict(size)
        for i, _ in fails:
            pid = b["pages"][i] if i < len(b["pages"]) else None
            tab = next((x for x in b["spec"]["slides"][i].get("blocks") or [] if x.get("type") == "table"), None) if pid else None
            if not pid:
                continue
            if pid in d.made["pages"]:
                size["m:" + pid] = min(2, size.get("m:" + pid, 0) + 1)
                continue
            if pid.startswith("x:"):
                for a in b["shown"].get(i) or []:
                    size["x:" + a["id"]] = 1
                continue
            bl = b["spec"]["slides"][i].get("blocks") or []
            if not size.get("split:" + pid) and (len(bl) > 1 and all(x.get("type") == "table" for x in bl) or b["shown"].get(i) or bl and bl[0].get("type") == "cards" and bl[0].get("numbered")):
                size["split:" + pid] = 1        # what was put together does not fit: apart again
                continue
            if any(x.get("type") == "cards" for x in b["spec"]["slides"][i].get("blocks") or []):
                size[pid] = -1
            elif tab and len(tab["rows"]) > 4:
                size[pid] = max(4, len(tab["rows"]) - 3)
        if size == before:
            break
    draws = {i: on[0] for i, on in best["shown"].items() if on[0]["kind"] == "drawing"}
    if draws and "deck.pptx" in best["files"]:
        best["files"]["deck.pptx"] = X.finish(best["files"]["deck.pptx"], draws)
    if out:
        if draws:
            (out / "deck.pptx").write_bytes(best["files"]["deck.pptx"])
        (out / "deck.json").write_text(json.dumps({"pages": best["pages"], "gaps": best["gaps"], "fails": best["fails"]}, ensure_ascii=False, indent=1), "utf-8")
    return best
