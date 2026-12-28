"""Write it like this one: a finished Word document in, its format learned; new material in, a new document out that is
built from the pieces of the old file itself, so fonts, tables, borders, headers and numbering are the same.

learn   the sample is cut into sections and slots: a title, "label: value" cells and lines, runs of paragraphs (each look
        once: a bullet, a sub-heading, a lead-in line) and tables with a header row. Form tables, where one big table holds
        the whole record, are read row by row.
harvest the material becomes numbered lines. The model collects decisions, actions, points and open issues from every part
        of it, each with its lines, so a two hour transcript is read to the end and not only at the start.
write   the model fills the slots; every text and every row names its lines.
prove   code, not the model: a figure must stand in the lines it cites, an owner must be named in the material, a line that
        cites nothing is taken off. Harvested decisions and actions the document leaves out are asked for once more.
build   the pieces of the sample are copied and their words replaced. Pictures, comments and the author of the sample do not
        travel, and a sentence of the sample found in the result is a failure.
"""
from __future__ import annotations

import copy
import io
import json
import re
from pathlib import Path

from lxml import etree

from deck_engine.studio.rows import rows_of

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CN = "一二三四五六七八九十"
CONFIRM = {"zh": "待确认", "en": "to be confirmed"}
# a form asks for these on the left and has the answer on the right
LABEL = re.compile(r"(会议)?(名称|主题|议题|时间|日期|地点|方式|主持人?|召集人?|记录人?|纪要人?|参会人?员?|参加人?员?|出席人?员?|列席人?员?|缺席人?员?|与会人?员?|抄送|主送|拟制|审核|签发|编号|密级|项目(名称)?|客户|部门|类型|版本|目的)"
                   r"|(date|time|venue|place|location|chair|host|attendees?|participants?|absent|recorder|minutes by|cc|subject|topic|project|customer|department|purpose)[\w ]{0,14}", re.I)
OWNER = re.compile(r"责任|负责|跟进人|owner|who|assignee|in charge", re.I)
SERIAL = re.compile(r"^(序号|编号|no\.?|#|项次)$", re.I)
KV = re.compile(r"^\s*([^:：\n]{1,16}?)\s*[:：]\s*(.*)$", re.S)
NUM = [("cn", re.compile(rf"^([{CN}]{{1,3}})([、.．]\s*)")), ("par", re.compile(rf"^[（(]([{CN}]{{1,3}})[)）](\s*)")), ("dec", re.compile(r"^(\d{1,2})([、.．]\s*|\s+(?![年月日号点时分秒天周个台人次份套件家种页米吨美元万千百亿%~至到-]|(?:小时|项(?!目)|公|平方|[a-zA-Z]{1,4}\b)))(?!\d)"))]      # "12 月 29 号" is a date, not item 12
SIGN = re.compile(r"\s*(?:[^:：\n。；，]{1,14}[:：][\s_＿]*){2,}|\s*[^:：\n。；，]{0,12}(?:签字|签名|签章|盖章|signature|signed by)[^:：\n]{0,8}[:：][\s_＿]*", re.I)
GENERIC = re.compile(r"(会议|项目|工作|例会|周会|部门)*(纪要|记录|周报|月报|日报|报告|总结)|(meeting)?(minutes|notes)|(weekly|monthly)?report", re.I)
MOST, PART = 160_000, 12_000


class LikeError(ValueError):
    pass


# ------------------------------------------------------------------ reading Word

def words(el) -> str:
    """The text of a paragraph or cell as it is printed: deleted words and field codes are not in it."""
    out = []
    for n in el.iter(W + "t", W + "tab", W + "br", W + "p"):
        if n.tag == W + "t":
            out.append(n.text or "")
        elif n.tag == W + "p":
            out.append("\n" if out else "")
        else:
            out.append(" " if n.tag == W + "tab" else "\n")
    return "".join(out).strip()


def _on(rpr, tag: str) -> bool:
    b = rpr.find(W + tag) if rpr is not None else None
    return b is not None and b.get(W + "val") not in ("0", "false", "none")


class Styles:
    """What a paragraph style says about bold and heading level, with what it is based on."""

    def __init__(self, doc):
        self.by = {s.get(W + "styleId"): s for s in doc.styles.element.iter(W + "style")}

    def chain(self, sid):
        seen = set()
        while sid in self.by and sid not in seen:
            seen.add(sid)
            yield self.by[sid]
            up = self.by[sid].find(W + "basedOn")
            sid = up.get(W + "val") if up is not None else None

    def level(self, p) -> int | None:
        ppr = p.find(W + "pPr")
        own = ppr.find(W + "outlineLvl") if ppr is not None else None
        if own is not None and int(own.get(W + "val")) < 9:
            return int(own.get(W + "val")) + 1
        st = ppr.find(W + "pStyle") if ppr is not None else None
        for s in self.chain(st.get(W + "val") if st is not None else None):
            name = s.find(W + "name").get(W + "val").lower() if s.find(W + "name") is not None else ""
            m = re.fullmatch(r"(?:heading|标题) ?(\d)", name)
            if m:
                return int(m[1])
            o = s.find(f"{W}pPr/{W}outlineLvl")
            if o is not None and int(o.get(W + "val")) < 9:
                return int(o.get(W + "val")) + 1
        return None

    def named(self, p, rx: str) -> bool:
        st = p.find(f"{W}pPr/{W}pStyle")
        return any(s.find(W + "name") is not None and re.search(rx, s.find(W + "name").get(W + "val"), re.I) for s in self.chain(st.get(W + "val") if st is not None else None))

    def bold(self, p, run) -> bool:
        rpr = run.find(W + "rPr")
        if rpr is not None and rpr.find(W + "b") is not None:
            return _on(rpr, "b")
        st = p.find(f"{W}pPr/{W}pStyle")
        return any(_on(s.find(W + "rPr"), "b") for s in self.chain(st.get(W + "val") if st is not None else None))


def _runs(p) -> list:
    return [r for r in p.iter(W + "r") if any((t.text or "") for t in r.iter(W + "t"))]


def _all_bold(p, st: Styles) -> bool:
    r = [x for x in _runs(p) if words(x)]
    return bool(r) and all(st.bold(p, x) for x in r)


def _number(t: str):
    for kind, rx in NUM:
        m = rx.match(t)
        if m:
            return kind, m
    return None, None


def _look(p, st: Styles) -> str:
    """Paragraphs that look the same share this."""
    ppr = p.find(W + "pPr")
    keep = [] if ppr is None else [etree.tostring(x).decode() for x in ppr if x.tag in (W + "pStyle", W + "numPr", W + "ind", W + "jc", W + "shd", W + "pBdr")]
    r = _runs(p)
    first = r[0].find(W + "rPr") if r else None
    size = first.find(W + "sz").get(W + "val") if first is not None and first.find(W + "sz") is not None else ""
    lead = "lead" if _lead(p, st) else "bold" if _all_bold(p, st) else ""
    num = _number(words(p))[0] or ("dot" if re.match(r"^[-•·●▪◦➢]\s*", words(p)) else "")
    return "|".join([re.sub(r' xmlns:\w+="[^"]*"', "", "".join(keep)), size, lead, num])


def _lead(p, st: Styles) -> str:
    """The bold words a line opens with: "结论：" of "结论：按计划交付"."""
    out = ""
    for r in _runs(p):
        if not st.bold(p, r):
            return out.strip() if 0 < len(out.strip()) <= 24 else ""
        out += words(r) or " "
    return ""


# ------------------------------------------------------------------ cutting the sample into slots

class Sample:
    def __init__(self, blob: bytes):
        from docx import Document
        try:
            self.doc = Document(io.BytesIO(blob))
        except Exception:
            raise LikeError("this is not a Word file (.docx). Open it in Word and save it as .docx first") from None
        for x in list(self.doc.element.body.iter(W + "del", W + "moveFrom")):       # tracked changes: read as accepted
            x.getparent().remove(x)
        for x in list(self.doc.element.body.iter(W + "ins", W + "moveTo", W + "smartTag")):
            up, at = x.getparent(), x.getparent().index(x)
            for c in list(x):
                up.insert(at, c)
                at += 1
            up.remove(x)
        for x in list(self.doc.element.body.iter(W + "sdt")):                       # a content control is only a frame round its words
            box, up = x.find(W + "sdtContent"), x.getparent()
            if box is not None and up is not None:
                at = up.index(x)
                for c in list(box):
                    up.insert(at, c)
                    at += 1
            if up is not None:
                up.remove(x)
        self.st = Styles(self.doc)
        self.slots: dict[str, dict] = {}
        self.pictures = 0
        self.sections = self._sections()
        if not self.slots:
            raise LikeError("nothing to learn: the document has no text")

    def _slot(self, kind: str, **kw) -> dict:
        s = {"id": f"{kind[0]}{len(self.slots) + 1}", "kind": kind, **kw}
        self.slots[s["id"]] = s
        return s

    def _sections(self) -> list[dict]:
        body = [x for x in self.doc.element.body if x.tag != W + "sectPr"]
        secs = [{"id": "s0", "level": 0, "head": None, "heading": "", "units": []}]
        run: list = []
        titled = False

        def flush():
            if run:
                secs[-1]["units"].append(self._text(run[:]))
                run.clear()
        for el in body:
            if el.tag == W + "tbl":
                flush()
                secs[-1]["units"].append(self._table(el))
                titled = True
            elif el.tag != W + "p":                 # a content control, a table of contents: stays as it is
                flush()
                secs[-1]["units"].append({"u": "fixed", "el": el})
            else:
                t = words(el)
                if el.find(f"{W}pPr/{W}sectPr") is not None:
                    flush()
                    secs[-1]["units"].append({"u": "fixed", "el": el})
                    continue
                if SIGN.fullmatch(t):                                          # 甲方（盖章）：   乙方（盖章）： is signed by hand
                    flush()
                    secs[-1]["units"].append({"u": "fixed", "el": el})
                    continue
                if t and self.st.named(el, r"^(?:toc|目录) ?\d$"):
                    flush()
                    secs[-1]["units"].append({"u": "toc", "el": el})
                    continue
                if not t:
                    if next(el.iter(W + "drawing", W + "pict", W + "object"), None) is not None:
                        flush()
                        if _pic_role(el, cover=not titled) != "content":
                            secs[-1]["units"].append({"u": "fixed", "el": el})
                            continue
                        self.pictures += 1
                        secs[-1]["units"].append({"u": "picture", "el": el, "slot": self._slot("picture", label=secs[-1]["heading"])})
                    elif run:
                        run.append(el)
                    else:
                        secs[-1]["units"].append({"u": "fixed", "el": el})
                    continue
                lv = self._level(el, t, len(secs) > 1 or titled)
                if lv:
                    flush()
                    secs.append({"id": f"s{len(secs)}", "level": lv, "head": el, "heading": t, "units": []})
                elif not titled and len(secs) == 1 and not KV.match(t):
                    flush()
                    if GENERIC.fullmatch(re.sub(r"\s", "", t)):            # 会 议 纪 要: names the kind of paper, not the meeting
                        secs[0]["units"].append({"u": "fixed", "el": el})
                    else:
                        secs[0]["units"].append({"u": "value", "el": el, "slot": self._slot("value", label="文档标题 / title", was=t, title=True)})
                    titled = True
                elif len(secs) == 1 and KV.match(t) and LABEL.search(KV.match(t)[1]):
                    flush()
                    secs[0]["units"].append({"u": "kv", "el": el, "slot": self._slot("value", label=KV.match(t)[1].strip(), was=KV.match(t)[2])})
                    titled = True
                else:
                    run.append(el)
        flush()
        return secs

    def _level(self, p, t: str, after_title: bool) -> int | None:
        if len(t) > 60 or "\n" in t:
            return None
        lv = self.st.level(p)
        if lv:
            return lv
        if not after_title or re.search(r"[。；;，,]$", t):
            return None
        kind, _ = _number(t)
        short = len(t) <= 24 and not re.search(r"[:：]\s*\S", t)
        if kind == "cn" and short:
            return 1
        return {"par": 2, "dec": 3}.get(kind, 1) if short and _all_bold(p, self.st) else None

    def _text(self, els: list) -> dict:
        while els and not words(els[-1]):
            els.pop()
        looks: dict[str, dict] = {}
        for e in els:
            if words(e):
                looks.setdefault(_look(e, self.st), {"el": e, "example": words(e)[:80], "lead": _lead(e, self.st)})
        named = {f"look{n}": v for n, v in enumerate(looks.values(), 1)}
        return {"u": "text", "els": els, "slot": self._slot("text", looks=named, was=[words(e) for e in els if words(e)])}

    def _table(self, tbl) -> dict:
        rows = [r for r in tbl if r.tag == W + "tr"]
        cells = [[c for c in r if c.tag == W + "tc"] for r in rows]
        text = [[words(c) for c in r] for r in cells]
        strong = [[bool(t) and (all(_all_bold(p, self.st) for p in c.iter(W + "p") if words(p)) or self._shaded(c)) for t, c in zip(tr, r)] for tr, r in zip(text, cells)]
        # a shaded row can be a stripe; a second header is bold as well
        bold = [[bool(t) and all(_all_bold(p, self.st) for p in c.iter(W + "p") if words(p)) for t, c in zip(tr, r)] for tr, r in zip(text, cells)]
        parts, i = [], 0
        while i < len(rows):
            n, tr = len(cells[i]), text[i]
            if n == 1:
                m = KV.match(tr[0])
                if m and LABEL.fullmatch(m[1].strip()) and m[2] and "\n" not in tr[0]:       # 抄送：... on a row of its own
                    parts.append({"r": "cell", "tr": rows[i], "at": 0, "keep": tr[0][:m.start(2)], "slot": self._slot("value", label=m[1].strip(), was=m[2])})
                    i += 1
                    continue
                head = tr[0] and len(tr[0]) <= 24 and not re.search(r"[。；;!！]|[:：]\s*\S", tr[0]) and (strong[i][0] or LABEL.fullmatch(tr[0].strip("：: ")) or _number(tr[0])[0] == "cn") and "\n" not in tr[0]
                parts.append({"r": "fixed", "tr": rows[i]} if head or not tr[0] else {"r": "cell", "tr": rows[i], "at": 0, "slot": self._cell(cells[i][0], self._above(parts, text, i))})
                i += 1
                continue
            j = i + 1
            while j < len(rows) and len(cells[j]) == n and not (n > 2 and all(bold[j])) and not self._pairs(text[j], strong[j]):
                j += 1
            if j > i + 1 and all(tr) and not self._pairs(tr, strong[i]) and (all(strong[i]) or (n > 2 and all(len(t) <= 10 for t in tr))) and max(map(len, tr)) <= 16:
                cols = [re.sub(r"\s+", " ", t) for t in tr]
                parts.append({"r": "fixed", "tr": rows[i]})
                parts.append({"r": "grid", "trs": rows[i + 1:j], "slot": self._slot("grid", cols=cols, was=[r for r in text[i + 1:j] if any(r)][:3], rows=j - i - 1)})
                i = j
                continue
            if all(not t or re.search(r"[:：]\s*$", t) for t in tr) and any(tr):            # 甲方（盖章）： | 乙方（盖章）： is signed by hand
                parts.append({"r": "fixed", "tr": rows[i]})
                i += 1
                continue
            for a in range(0, n - 1, 2):            # label, value, label, value
                parts.append({"r": "cell", "tr": rows[i], "at": a + 1, "slot": self._cell(cells[i][a + 1], tr[a])})
            i += 1
        return {"u": "table", "el": tbl, "parts": parts}

    @staticmethod
    def _above(parts, text, i) -> str:
        return text[i - 1][0] if i and len(text[i - 1]) == 1 and parts and parts[-1]["r"] == "fixed" else ""

    @staticmethod
    def _shaded(c) -> bool:
        s = c.find(f"{W}tcPr/{W}shd")
        return s is not None and (s.get(W + "fill") or "auto").upper() not in ("AUTO", "FFFFFF")

    @staticmethod
    def _pairs(tr: list[str], strong: list[bool]) -> bool:
        left = [t.strip("：: ") for t in tr[0::2]]
        if len(tr) % 2 or not all(left):
            return False
        return all(LABEL.fullmatch(re.sub(r"\s", "", t)) or LABEL.fullmatch(t) for t in left) or (all(strong[0::2]) and not any(s for s, t in zip(strong[1::2], tr[1::2]) if t) and max(map(len, left)) <= 16)

    def _cell(self, tc, label: str) -> dict:
        ps = [p for p in tc.iter(W + "p") if words(p)]
        label = label.strip("：: ")
        if len(ps) > 1 or sum(len(words(p)) for p in ps) > 60 or not LABEL.search(label or "x"):
            looks: dict[str, dict] = {}
            for p in ps:
                looks.setdefault(_look(p, self.st), {"el": p, "example": words(p)[:80], "lead": _lead(p, self.st)})
            if looks:
                return self._slot("text", label=label, looks={f"look{n}": v for n, v in enumerate(looks.values(), 1)}, was=[words(p) for p in ps])
        return self._slot("value", label=label, was=words(tc))

    # -------------------------------------------------------------- what the model and the page see
    def outline(self) -> list[dict]:
        out = []
        for s in self.sections:
            slots = []
            for u in s["units"]:
                for x in [u["slot"]] if u.get("slot") else [p["slot"] for p in u.get("parts") or [] if p.get("slot")]:
                    d = {"id": x["id"], "kind": x["kind"], **({"label": x["label"]} if x.get("label") else {})}
                    if x["kind"] == "text":
                        d["looks"] = {k: ("**" + v["lead"] + "** ..." if v["lead"] else "") + v["example"][len(v["lead"]):40] for k, v in x["looks"].items()}
                        d["old_lines"] = [t[:220] for t in x["was"][:40]]
                    elif x["kind"] == "grid":
                        d.update(cols=x["cols"], rows=x["rows"], old_rows=x["was"][:2])
                    elif x["kind"] == "value" and x.get("was"):
                        d["old"] = str(x["was"])[:60]
                    slots.append(d)
            out.append({"id": s["id"], "level": s["level"], "heading": s["heading"], "slots": slots})
        return out

    def frame(self) -> list[str]:
        """Words of the headers and footers: they stay, so the person has to know them."""
        got = []
        for sec in self.doc.sections:
            for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
                if not part.is_linked_to_previous:
                    got += [words(p) for p in part._element.iter(W + "p") if words(p)]
        for x in self.doc.element.body.iter(W + "txbxContent"):         # a floating box is part of the page, not of the text
            got += [words(p) for p in x.iter(W + "p") if words(p)]
        return list(dict.fromkeys(got))


def _tall_cm(el) -> float:
    e = next((x for x in el.iter() if x.tag.endswith("}extent")), None)
    return int(e.get("cy")) / 360000 if e is not None else 9.0


def _wide_cm(el) -> float:
    e = next((x for x in el.iter() if x.tag.endswith("}extent")), None)
    return int(e.get("cx")) / 360000 if e is not None else 9.0


def _pic_role(el, cover: bool = False) -> str:
    """logo | chrome | content. Size and cover, not whether a title has been seen."""
    h, w = _tall_cm(el), _wide_cm(el)
    if min(h, w) < 3.2:
        return "logo"
    if cover or h < 5 and w < 8:
        return "chrome"
    return "content"


def _new_year(title: str, extra: str = "") -> str:
    """The new report year: title first, then a heading / report-period phrase, then body.

    Meeting and AGM dates in the body (18 February 2027) are not the report year when
    the title already names one.
    """
    year = r"\b(?:19|20)\d{2}\b"
    t = re.findall(year, title or "")
    if t:
        return t[-1]
    extra = extra or ""
    meet = re.compile(
        r"(?i)(?:\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
        r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
        r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2},?)"
        r"\s+((?:19|20)\d{2})"
        r"|(?:agm|annual general|board meeting|shareholder|股东大会|董事会)[^\n.]{0,40}((?:19|20)\d{2})"
    )
    masked = meet.sub(" ", extra)
    period = re.findall(
        r"(?i)(?:annual report|year ended|year ending|fiscal(?: year)?|\bfy\b|报告|年度|年报)\D{0,16}((?:19|20)\d{2})",
        masked,
    )
    if period:
        return period[-1]
    rest = re.findall(year, masked)
    if rest:
        return rest[-1]
    body = re.findall(year, extra)
    return body[-1] if body else ""


def _swap_chrome(text: str, was: str, title: str, extra: str = "") -> str:
    """Replace sample names, and the sample's own report year, case-insensitive.

    The report year is the one in the sample title (`was`), or when that has none,
    the year standing in this cell or header (the same place a key-figures year
    comes from). Distant years such as Founded 1998, and nearby years that are
    not that report year (Base 2024, Compared with 2025), stay.
    """
    out = text or ""
    year = r"\b(?:19|20)\d{2}\b"
    if was and title and was.lower() != title.lower():
        out = re.sub(re.escape(was), title, out, flags=re.I)
    ny = _new_year(title, extra)
    if not ny:
        return out
    old_y = re.findall(year, was or "")
    hold = re.compile(r"(?i)((?:founded|base|compared with|versus|vs\.?|since|until)\s+)((?:19|20)\d{2})")
    marks = []

    def hide(m):
        marks.append(m.group())
        return f"\x00{len(marks) - 1}\x00"

    tmp = hold.sub(hide, out)
    if old_y:
        report = old_y[-1]
    else:
        rest = re.findall(year, tmp)
        report = rest[-1] if rest else (out.strip() if re.fullmatch(year, (out or "").strip()) else "")
        if report and abs(int(report) - int(ny)) > 3:
            report = ""
    if report and report != ny:
        tmp = re.sub(rf"\b{re.escape(report)}\b", ny, tmp)
    for i, s in enumerate(marks):
        tmp = tmp.replace(f"\x00{i}\x00", s)
    return tmp


def _paint_chrome(s: Sample, title: str, extra: str = "") -> None:
    """Replace the sample's own title in headers and footers; other chrome stays."""
    was = next((str(x.get("was") or "") for x in s.slots.values() if x.get("title")), "")
    if not title and not extra:
        return
    for sec in s.doc.sections:
        for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            if part.is_linked_to_previous:
                continue
            for p in part._element.iter(W + "p"):
                t = words(p)
                n = _swap_chrome(t, was, title, extra)
                if n != t:
                    _put(p, n, s.st)


def learn(blob: bytes, name: str = "") -> dict:
    s = Sample(blob)
    kinds = [x["kind"] for x in s.slots.values()]
    head = " ".join([name, *(x["heading"] for x in s.sections), *(str(v.get("was") or "")[:80] for v in list(s.slots.values())[:2])])
    return {"name": re.sub(r"\.docx$", "", name, flags=re.I)[:80] or "sample", "kind": "minutes" if re.search(r"纪要|minutes|会议|meeting", head, re.I) else "other",
            "lang": "zh" if len(re.findall(r"[\u4e00-\u9fff]", head)) > 5 else "en", "outline": s.outline(), "frame": s.frame(), "pictures": s.pictures,
            "counts": {"sections": len(s.sections) - 1, "fields": kinds.count("value"), "texts": kinds.count("text"), "tables": kinds.count("grid")}}


# ------------------------------------------------------------------ the material

def number(files: list[tuple[str, str]], request: str = "") -> tuple[dict[str, str], str]:
    """{"L12": line} and a note when something did not fit. Long lines are cut at sentence ends, never in a figure."""
    out, left, cut = {}, MOST, ""
    for name, text in ([("request", request)] if request.strip() else []) + files:
        for ln in text.splitlines():
            for piece in re.findall(r".{1,360}(?:[。！？；!?;]|(?<!\d)\.(?!\d)|$)|.{1,360}", ln.strip()):
                piece = piece.strip()
                if not piece:
                    continue
                if left <= 0:
                    cut = cut or f"the material is longer than {MOST} characters: the end of {name} was not read"
                    break
                out[f"L{len(out) + 1}"] = piece
                left -= len(piece)
    return out, cut


HARVEST = """You read notes or a transcript line by line and collect what a record needs. Lines are numbered L1, L2 ...
Types: decision (agreed), action (somebody will do something), point (a fact, a figure, a view that matters, with who said it), open (raised, not settled), info (time, place, people, topic).
One item per thing. Keep figures, names, versions, dates and conditions exactly as they stand. Give the lines each comes from. Miss no decision and no action: "I will", "你来", "下周给我" is an action.
JSON only: {"items": [{"type": "decision|action|point|open|info", "text": "", "who": "", "when": "", "src": ["L3"]}]}"""

WRITE = """You write a new document in the exact format of a sample. You get the outline of the sample (sections and slots), what was collected from the material, and the material as numbered lines.
Language: LANG.
RULES
Return the sections in order. "like" names the sample section a section is built from. s0 always comes first. Use a section again when the sample repeats it per topic (议题一, 议题二) and the material has more topics. Leave a section out when the material has nothing for it.
"heading": the words of the heading without its number (numbers are set for you); keep the sample's own words when they are general (会议决定), change them when they name the old topic.
"slots", by kind:
- value: {"v": "text", "src": ["L2"]}. Nothing in the material: {"v": ""}.
- text: a list of {"look": "look1", "text": "...", "src": ["L4", "L9"]}. Choose the look whose example fits. A look that opens with a **lead-in** wants "**lead-in：** rest". Do not type bullets or list numbers that the look already has.
- grid: a list of {"c": ["one value per column"], "src": ["L7"]}. Leave the number column empty.
- picture: {"p": "P2"} takes a picture of the list under Pictures that belongs in that section; {} when none does.
"old", "old_lines" and "old_rows" show how the sample is worded: length, tone, order. They belong to the OLD matter, their facts never go into the new one. Standard wording that is true for the new matter exactly as it stands (a clause, a greeting, a safety rule, a request to sign) is taken over by its number, counted from 0: {"look": "look1", "same": 3}. When a name, figure or date in it changes, write the line anew.
Every text and row names the lines it rests on. Every figure stands in those lines. Unknown owner or date: leave the value empty; list the gap in asks. Never print CONFIRM, "Not in the papers" or "Not specified" on the page. Table header rows and repeating chrome: rewrite the sample's words into LANG when the language differs.
"asks": at most 6 short questions the material leaves open and a reader would ask, with who can answer.
JSON only: {"sections": [{"like": "s0", "heading": "", "slots": {"v1": {"v": "", "src": []}, "t2": [], "g3": []}}], "asks": [{"ask": "", "who": ""}]}"""


def skill(kind: str) -> str:
    f = Path(__file__).parent / "skills" / f"{kind}.md"
    return f.read_text("utf-8") if f.is_file() else "Write for a reader who was not there: the point first, then its reason or figure, one point per line, no filler."


def harvest(lines: dict[str, str], ask, log=lambda t: None, prompt: str = "") -> list[dict]:
    ids = list(lines)
    parts, cur, size = [], [], 0
    for i in ids:
        cur.append(i)
        size += len(lines[i])
        if size > PART:
            parts.append(cur)
            cur, size = cur[-4:], 0             # a few lines again, so nothing is cut in two
    if size or not parts:
        parts.append(cur)
    out, seen = [], set()
    for n, p in enumerate(parts, 1):
        log(f"reading part {n} of {len(parts)}")
        for x in ask(prompt or HARVEST, "\n".join(f"{i} {lines[i]}" for i in p), "items").get("items") or []:
            src = [s for s in (x.get("src") or []) if s in lines] if isinstance(x, dict) else []
            t = str(x.get("text") or "").strip() if src else ""
            if t and (key := (x.get("type"), src[0], re.sub(r"\W", "", t)[:24])) not in seen:
                seen.add(key)
                out.append({"id": f"H{len(out) + 1}", "type": str(x.get("type") or "point"), "text": t, "who": str(x.get("who") or ""), "when": str(x.get("when") or ""), "src": src})
    return out


# ------------------------------------------------------------------ proof

def _figs(t: str) -> set[str]:
    return {m[0].replace(",", "").lstrip("0") or "0" for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", str(t))}


def unproved(text: str, src: list[str], lines: dict[str, str], loose: bool = False) -> str:
    """Figures of the text that its lines do not hold. Counts up to 12 written by hand ("3 个问题") pass."""
    near = {f"L{int(i[1:]) + d}" for i in src for d in (-2, -1, 0, 1, 2)}       # one line beside the right one is a slip, not an invention
    held = _figs(" ".join(lines.values() if loose else (t for i, t in lines.items() if i in near)))
    return "、".join(sorted(f for f in _figs(text) - held if not (f.isdigit() and int(f) <= 12)))


def prove(s: Sample, got: dict, lines: dict[str, str], lang: str, free: bool = False, pics: tuple = ()) -> tuple[list[dict], list[dict], list[str]]:
    """(sections that may be built, what was taken off, what is still to confirm). free: a line without a figure and without a source may stand
    (a letter, a guide); it is marked, and the person is told."""
    ok, off, gaps = [], [], []
    secs = {x["id"]: x for x in s.sections}
    flat = re.sub(r"\s", "", " ".join(lines.values())).lower()
    for x in got.get("sections") or []:
        if not isinstance(x, dict) or x.get("like") not in secs:
            continue
        slots, mine = {}, {i for u in secs[x["like"]]["units"] for i in ([u["slot"]["id"]] if u.get("slot") else [p["slot"]["id"] for p in u.get("parts") or [] if p.get("slot")])}
        for sid, v in (x.get("slots") or {}).items():
            if sid not in mine:
                continue
            slot = s.slots[sid]
            if slot["kind"] == "value":
                v = v if isinstance(v, dict) else {"v": v, "src": []}
                t = str(v.get("v") or "").strip()
                if t in CONFIRM.values():
                    t = ""
                bad = unproved(t, [], lines, loose=True)
                if bad:
                    off.append({"text": f"{slot.get('label')}: {t}", "why": f"{bad} is not in the material"})
                    t = ""
                if not t:
                    gaps.append(slot.get("label") or sid)
                slots[sid] = t
            elif slot["kind"] == "text":
                keep = []
                for y in v if isinstance(v, list) else []:
                    y = y if isinstance(y, dict) else {"text": y}
                    if isinstance(y.get("same"), int) and not isinstance(y["same"], bool) and 0 <= y["same"] < len(slot["was"]):
                        t = slot["was"][y["same"]]
                        look = next((k for k, w in slot["looks"].items() if w["example"] == t[:80]), y.get("look") if y.get("look") in slot["looks"] else next(iter(slot["looks"])))
                        lead = slot["looks"][look]["lead"]
                        keep.append({"look": look, "text": f"**{lead}**{t[len(lead):]}" if lead and t.startswith(lead) else t, "src": [], "same": True})
                        continue
                    t, src = str(y.get("text") or "").strip(), [i for i in y.get("src") or [] if i in lines]
                    lead_only = len(t) <= 24 and not _figs(t) and re.fullmatch(r"\*\*.+\*\*|[^。；;，,]+", t)      # a sub-heading claims nothing
                    loose = free and not src and not _figs(t) and len(t) <= 160
                    bad = "" if not t else "no line of the material named" if not src and not lead_only and not loose else unproved(t, src, lines)
                    if bad:
                        off.append({"text": t, "why": bad if bad.startswith("no line") else f"{bad} is not in the lines it names"})
                    elif t:
                        keep.append({"look": y.get("look") if y.get("look") in slot["looks"] else next(iter(slot["looks"])), "text": t, "src": src, **({"loose": True} if loose and not lead_only else {})})
                slots[sid] = keep
            elif slot["kind"] == "picture":
                p = v.get("p") if isinstance(v, dict) else v
                if p in pics:
                    slots[sid] = {"p": p}
            else:
                keep = []
                for y in rows_of(v):
                    src = [i for i in (y.get("src") or []) if i in lines] if isinstance(y, dict) else []
                    c = [str(t if t is not None else "").strip() for t in (y.get("c") or [])] if isinstance(y, dict) else []
                    if not any(c):
                        continue
                    c = (c + [""] * len(slot["cols"]))[:len(slot["cols"])]
                    if not src:
                        src = [i for i, t in lines.items() if any(cell and cell in t for cell in c)]
                    if not src:
                        off.append({"text": " | ".join(c), "why": "no line of the material named"})
                        continue
                    for n, (col, t) in enumerate(zip(slot["cols"], c)):
                        if SERIAL.match(col):
                            continue
                        if t in CONFIRM.values():
                            t = ""
                        bad = unproved(t, src, lines)
                        if not bad and t and OWNER.search(col):
                            bad = "、".join(w for w in re.split(r"[、,，/;；&和及\n]+", re.sub(r"[（(].*?[)）]", "", t)) if w.strip() and w.strip() not in CONFIRM.values() and re.sub(r"\s", "", w).lower() not in flat)
                        if bad:
                            off.append({"text": f"{col}: {t}", "why": f"{bad} is not in the material"})
                            t = ""
                        c[n] = t
                        if not c[n]:
                            gaps.append(f"{col}: {max(c, key=len)[:40]}")
                    keep.append({"c": c, "src": src})
                slots[sid] = keep
        for sid in mine - set(slots):
            if s.slots[sid]["kind"] == "value":
                slots[sid] = ""
                gaps.append(s.slots[sid].get("label") or sid)
        head = re.sub(r"\s+", " ", str(x.get("heading") or "")).strip()
        if head and unproved(head, [], lines, loose=True):
            head = ""
        ok.append({"like": x["like"], "heading": head, "slots": slots})
    if not ok or ok[0]["like"] != "s0":
        front = [u["slot"] for u in secs["s0"]["units"] if u.get("slot")] + [p["slot"] for u in secs["s0"]["units"] for p in u.get("parts") or [] if p.get("slot")]
        first = next((x for x in ok if x["like"] == "s0"), {"like": "s0", "heading": "", "slots": {v["id"]: "" for v in front if v["kind"] == "value"}})
        ok = [first] + [x for x in ok if x is not first]
    return ok, off, list(dict.fromkeys(gaps))


def missed(items: list[dict], secs: list[dict]) -> list[dict]:
    """Decisions and actions of the harvest none of whose lines the document names."""
    used = {i for x in secs for v in x["slots"].values() if isinstance(v, list) for y in v for i in y["src"]}
    return [h for h in items if h["type"] in ("decision", "action") and not used & set(h["src"])]


# ------------------------------------------------------------------ building

def _put(p, text: str, st: Styles, keep: str = "") -> None:
    """The words of a paragraph replaced, its look kept. keep: a label that stays in its own formatting. **x** is a lead-in."""
    runs = _runs(p)
    plain = next((r for r in reversed(runs) if not st.bold(p, r)), None)
    plain = runs[-1] if plain is None and runs else plain
    lead = next((r for r in runs if st.bold(p, r)), None)
    fmt = {False: plain.find(W + "rPr") if plain is not None else None, True: lead.find(W + "rPr") if lead is not None else None}
    first = runs[0].find(W + "rPr") if runs else p.find(f"{W}pPr/{W}rPr")
    for c in [c for c in p if c.tag != W + "pPr"]:
        p.remove(c)
    text = re.sub(r"([：，。；])(\*\*)? +", r"\1\2", text)         # full-width marks carry their own space
    pieces = ([(keep, None)] if keep else []) + [(t, bool(n % 2)) for n, t in enumerate(re.split(r"\*\*(.+?)\*\*", text)) if t]
    for t, bold in pieces:
        r = etree.SubElement(p, W + "r")
        src = first if bold is None else fmt[bold] if fmt[bold] is not None else fmt[False]
        if src is not None:
            r.append(copy.deepcopy(src))
        if bold and lead is None:
            rpr = r.find(W + "rPr")
            if rpr is None:
                rpr = etree.Element(W + "rPr")
                r.insert(0, rpr)
            if rpr.find(W + "b") is None:           # the schema wants it after the fonts
                at = 1 if len(rpr) and rpr[0].tag in (W + "rFonts", W + "rStyle") else 0
                rpr.insert(at, etree.Element(W + "b"))
        for n, ln in enumerate(t.split("\n")):
            if n:
                etree.SubElement(r, W + "br")
            e = etree.SubElement(r, W + "t")
            e.text = ln
            e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _paras(slot: dict, items: list[dict], st: Styles) -> list:
    out, n = [], {}
    for x in items:
        look = slot["looks"][x["look"]]
        p = copy.deepcopy(look["el"])
        kind, m = _number(look["example"])
        dot = re.match(r"^[-•·●▪◦➢]\s*", look["example"])
        t = x["text"]
        if kind:                                    # typed numbers of the sample go on from 1; its bullets are set again
            k, mm = _number(t)
            t = t[mm.end():] if k == kind and mm[2].strip() + mm[0][-1:].strip() else t        # only a number with its mark is taken off
            n[x["look"]] = n.get(x["look"], 0) + 1
            for other, v in slot["looks"].items():      # 1、2、 start again under the next 二、
                k = _number(v["example"])[0]
                if k and ["cn", "par", "dec"].index(k) > ["cn", "par", "dec"].index(kind):
                    n.pop(other, None)
            t = _count(kind, n[x["look"]], m[2]) + t
        elif dot:
            t = dot[0] + re.sub(r"^[-•·●▪◦➢]\s*", "", t)
        else:
            t = re.sub(r"^[-•·●▪◦➢]\s+", "", t)
        _put(p, t, st)
        out.append(p)
    return out


def _count(kind: str, n: int, tail: str) -> str:
    cn = CN[n - 1] if n <= 10 else "十" + CN[n - 11] if n < 20 else str(n)
    return {"cn": f"{cn}{tail}", "par": f"（{cn}）{tail}", "dec": f"{n}{tail}"}[kind]


def _set_cell(tc, text: str, st: Styles, label: str = "") -> None:
    ps = [p for p in tc if p.tag == W + "p"]
    keep = next((p for p in ps if words(p)), ps[0] if ps else None)
    if keep is None:
        return
    for x in [x for x in tc if x.tag in (W + "p", W + "tbl") and x is not keep]:
        tc.remove(x)
    _put(keep, text, st, keep=label)


def _fill_table(u: dict, vals: dict, st: Styles, was: str = "", title: str = "", extra: str = ""):
    """The parts point into the sample's own table: they are found again in the copy by position."""
    tbl = copy.deepcopy(u["el"])
    at = {id(a): b for a, b in zip([r for r in u["el"] if r.tag == W + "tr"], [r for r in tbl if r.tag == W + "tr"])}
    for part in u["parts"]:
        slot = part.get("slot")
        if part["r"] == "fixed":
            tr = at.get(id(part["tr"]))
            if tr is None:
                continue
            for tc in [c for c in tr if c.tag == W + "tc"]:
                t = words(tc)
                n = _swap_chrome(t, was, title, extra)
                if n != t:
                    _set_cell(tc, n, st)
        elif part["r"] == "cell":
            tc = [c for c in at[id(part["tr"])] if c.tag == W + "tc"][part["at"]]
            v = vals.get(slot["id"])
            if slot["kind"] == "value":
                _set_cell(tc, v if isinstance(v, str) else "", st, part.get("keep", ""))
            else:
                new = _paras(slot, v or [], st)
                old = [x for x in tc if x.tag in (W + "p", W + "tbl")]
                for e in new or [copy.deepcopy(old[0])]:
                    tc.insert(list(tc).index(old[0]), e)
                    if not new:
                        _put(e, "", st)
                for x in old:
                    tc.remove(x)
        elif part["r"] == "grid":
            trs = [at[id(r)] for r in part["trs"]]
            model = max(trs, key=lambda r: sum(bool(words(c)) for c in r))
            proto = [copy.deepcopy(x) for x in (model, trs[1] if len(trs) > 1 else model)]
            serial = next((n for n, c in enumerate(slot["cols"]) if SERIAL.match(c)), None)
            rows = rows_of(vals.get(slot["id"]), slot.get("cols"))
            where = list(tbl).index(trs[0])
            for x in trs:
                tbl.remove(x)
            for n, row in enumerate(rows):
                tr = copy.deepcopy(proto[0])
                band = proto[n % 2]                 # striped rows stay striped
                cells = list(row.get("c") or [])
                for c, (tc, src) in enumerate(zip([c for c in tr if c.tag == W + "tc"], [c for c in band if c.tag == W + "tc"])):
                    pr, bp = tc.find(W + "tcPr"), src.find(W + "tcPr")
                    if pr is not None:
                        for bad in pr.findall(W + "vMerge") + pr.findall(W + "shd"):
                            pr.remove(bad)
                        if bp is not None and bp.find(W + "shd") is not None:
                            nxt = next((i for i, e in enumerate(pr) if e.tag in (W + "noWrap", W + "tcMar", W + "textDirection", W + "tcFitText", W + "vAlign", W + "hideMark")), len(pr))
                            pr.insert(nxt, copy.deepcopy(bp.find(W + "shd")))
                    val = str(n + 1) if c == serial and rows else (cells[c] if c < len(cells) else "")
                    _set_cell(tc, val, st)
                tbl.insert(where + n, tr)
    return tbl


def build(s: Sample, secs: list[dict], pics: dict[str, bytes] | None = None) -> bytes:
    st, body = s.st, s.doc.element.body
    by, new, count, heads, toc = {x["id"]: x for x in s.sections}, [], {}, [], []
    title = next((v for x in secs for sid, v in x["slots"].items() if s.slots[sid].get("title") and isinstance(v, str)), "")
    was = next((str(x.get("was") or "") for x in s.slots.values() if x.get("title")), "")
    extra = " ".join(
        [*(str(x.get("heading") or "") for x in secs),
         *(str(v) for x in secs for v in x["slots"].values() if isinstance(v, str))]
    )
    for x in secs:
        old = by[x["like"]]
        if old["head"] is not None:
            h = copy.deepcopy(old["head"])
            kind, m = _number(old["heading"])
            t = x["heading"] or old["heading"]
            k, mm = _number(t)
            t = t[mm.end():] if k else t
            for lv in [lv for lv in count if lv > old["level"]]:
                count.pop(lv)
            if not kind:
                _put(h, t, st)
            else:
                count[old["level"]] = count.get(old["level"], 0) + 1
                _put(h, _count(kind, count[old["level"]], m[2]) + t, st)
            new.append(h)
            heads.append((old["level"], words(h)))
        for u in old["units"]:
            v = x["slots"].get(u["slot"]["id"]) if u.get("slot") else None
            if u["u"] == "fixed":
                new.append(copy.deepcopy(u["el"]))
            elif u["u"] == "toc":
                toc.append(u["el"])
                if len(toc) == 1:
                    new.append(TOC)
            elif u["u"] == "picture":
                if v and (pics or {}).get(v["p"]):
                    new.append(_picture(s.doc, u["el"], pics[v["p"]]))
            elif u["u"] == "table":
                new.append(_fill_table(u, x["slots"], st, was, title, extra))
            elif u["u"] == "text":
                new += _paras(u["slot"], v or [], st)
            else:
                p = copy.deepcopy(u["el"])
                m = re.match(r"^\s*[^:：\n]{1,16}?\s*[:：]\s*", words(p)) if u["u"] == "kv" else None
                _put(p, v if isinstance(v, str) else "", st, keep=m[0] if m else "")
                new.append(p)
    if toc:
        at = new.index(TOC)
        new[at:at + 1] = _contents(s.doc, toc, heads, st)
    end = body.find(W + "sectPr")
    for x in [x for x in body if x is not end]:
        body.remove(x)
    if new and new[-1].tag == W + "tbl":            # Word wants a paragraph after a table
        new.append(etree.Element(W + "p"))
    for x in new:
        end.addprevious(x) if end is not None else body.append(x)
    _paint_chrome(s, title, extra)
    cp = s.doc.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.comments, cp.keywords, cp.subject = title, "", "", "", "", ""
    part = s.doc.part
    for rid, r in list(part.rels.items()):          # who said what in the margins of the old one stays there
        if re.search(r"/(comments\w*|people)$", r.reltype):
            part.drop_rel(rid) if part._rel_ref_count(rid) < 2 else None
            part.rels.pop(rid, None)
    b = io.BytesIO()
    s.doc.save(b)
    return b.getvalue()


TOC = object()


def _contents(doc, old: list, heads: list[tuple[int, str]], st: Styles) -> list:
    """The table of contents with the new headings, as a live field: Word sets the page numbers when the file is opened."""
    level = lambda p: next((int(m[1]) for s in st.chain((p.find(f"{W}pPr/{W}pStyle")).get(W + "val")) if s.find(W + "name") is not None and (m := re.search(r"(\d)$", s.find(W + "name").get(W + "val")))), 1)      # noqa: E731
    proto: dict[int, object] = {}
    for p in old:
        proto.setdefault(level(p), p)
    out = []
    for lv, t in heads:
        if lv <= max(proto):
            p = copy.deepcopy(proto.get(lv) if proto.get(lv) is not None else proto[min(proto)])
            _put(p, t, st)
            out.append(p)
    if not out:
        return []

    def mark(kind, text=""):
        r = etree.Element(W + "r")
        if kind == "instr":
            e = etree.SubElement(r, W + "instrText")
            e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            e.text = text
        else:
            etree.SubElement(r, W + "fldChar").set(W + "fldCharType", kind)
        return r
    at = 1 if out[0].find(W + "pPr") is not None else 0
    for e in (mark("separate"), mark("instr", f' TOC \\o "1-{max(proto)}" \\h \\z \\u '), mark("begin")):
        out[0].insert(at, e)
    out[-1].append(mark("end"))
    if doc.settings.element.find(W + "updateFields") is None:
        e = etree.Element(W + "updateFields")
        e.set(W + "val", "true")
        doc.settings.element.append(e)
    return out


def _picture(doc, el, blob: bytes):
    """The new picture in the frame of the old one: same width, its own height."""
    from PIL import Image
    p = copy.deepcopy(el)
    rid, _ = doc.part.get_or_add_image(io.BytesIO(blob))
    w, h = Image.open(io.BytesIO(blob)).size
    for b in p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
        b.set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed", rid)
    for e in p.iter():
        if e.tag.endswith("}extent") or e.tag.endswith("}ext") and e.get("cx"):
            cx = int(e.get("cx"))
            cy = int(cx * h / w)
            if cy > 7_200_000:                          # no picture is higher than 20 cm
                cx, cy = int(cx * 7_200_000 / cy), 7_200_000
            e.set("cx", str(cx))
            e.set("cy", str(cy))
        if e.tag.endswith("}srcRect"):
            for k in list(e.attrib):
                del e.attrib[k]
        if e.tag.endswith("}docPr"):
            for k in ("descr", "title"):
                e.attrib.pop(k, None)
    return p


def leftovers(s: Sample, blob: bytes, lines: dict[str, str], kept: tuple = ()) -> list[str]:
    """Sentences of the sample's content that still stand in the result and are not in the material."""
    from docx import Document
    now = re.sub(r"\s", "", words(Document(io.BytesIO(blob)).element.body))
    flat = re.sub(r"\s", "", " ".join(lines.values()))
    out = []
    for x in s.slots.values():
        was = [] if x["kind"] == "picture" else [x["was"]] if x["kind"] == "value" else x["was"] if x["kind"] == "text" else [c for r in x["was"] for c in r]
        out += [t for t in was if len(re.sub(r"\s", "", t)) >= 8 and re.sub(r"\s", "", t) in now and re.sub(r"\s", "", t) not in flat and t not in kept]
    return list(dict.fromkeys(out))


def unsaid(secs: list[dict], blob: bytes) -> list[str]:
    """What was approved for the document and does not stand in the finished file, word for word."""
    from docx import Document
    now = re.sub(r"\s|\*\*", "", words(Document(io.BytesIO(blob)).element.body))

    def said(v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            for k, y in v.items():
                if k not in ("look", "src", "same", "loose", "p"):
                    yield from said(y)
        elif isinstance(v, list):
            for y in v:
                yield from said(y)
    out = []
    for t in said([x["slots"] for x in secs]):
        flat = re.sub(r"\s|\*\*", "", t)
        flat = re.sub(rf"^(?:[-•·●▪◦➢]|(?:\d{{1,2}}|[{CN}]{{1,3}})[、.．](?!\d)|[（(][{CN}]{{1,3}}[)）])", "", flat)
        if len(flat) > 3 and flat not in now:
            out.append(t)
    return list(dict.fromkeys(out))


def likeness(sample: bytes, out: bytes) -> tuple[int, list[str]]:
    """How much of the sample's look the new document has, 0 to 100, measured on the two files: the looks that carry it (paragraph style, bold,
    size, colour, cell fill), the column names of its tables, the page."""
    from docx import Document

    def read(b):
        d = Document(io.BytesIO(b))
        looks: dict = {}
        for p in d.element.body.iter(W + "p"):
            if not words(p):
                continue
            ppr, r = p.find(W + "pPr"), next((x for x in p.iter(W + "r") if words(x) or x.find(W + "t") is not None), None)
            rpr = r.find(W + "rPr") if r is not None else None
            val = lambda e, t: (x.get(W + "val") if e is not None and (x := e.find(W + t)) is not None else "")       # noqa: E731
            cell = next((a for a in p.iterancestors(W + "tc")), None)
            shade = cell.find(f"{W}tcPr/{W}shd") if cell is not None else None
            k = (val(ppr, "pStyle"), _on(rpr, "b"), val(rpr, "sz"), val(rpr, "color"), shade.get(W + "fill") if shade is not None else "", cell is not None)
            looks[k] = looks.get(k, 0) + 1
        s = d.sections[0]
        heads = [c.text.strip() for t in d.tables if len(t.rows) > 1 and len(t.columns) > 2 for c in t.rows[0].cells if c.text.strip()]
        return looks, heads, (s.page_width, s.page_height, s.left_margin, s.top_margin), " ".join(c.text.strip() for t in d.tables for r in t.rows for c in r.cells)
    (a, ha, pa, _), (b, _, pb, every) = read(sample), read(out)
    lost = [k for k in a if k not in b]
    gone = [h for h in dict.fromkeys(ha) if h not in every]
    return round(60 * (1 - len(lost) / max(1, len(a))) + 30 * (1 - len(gone) / max(1, len(set(ha)))) + 10 * (pa == pb)), gone[:6]


def write(blob: bytes, files: list[tuple[str, str]], request: str, ask, kind: str = "minutes", lang: str = "zh", log=lambda t: None, photos: list[tuple[str, bytes, str]] = ()) -> dict:
    """{"docx", "report"}; ask(system, prompt, needed key) -> dict."""
    s = Sample(blob)
    lines, cut = number(files, request)
    if sum(map(len, lines.values())) < 8:
        raise LikeError("add the material first: a recording's transcript, notes, a chat, last week's actions")
    items = harvest(lines, ask, log)
    system = WRITE.replace("LANG", "Simplified Chinese" if lang == "zh" else "English").replace("CONFIRM", CONFIRM[lang]).replace("RULES", skill(kind) + "\nTHE FORMAT")
    base = (f"Outline of the sample:\n{json.dumps(s.outline(), ensure_ascii=False)}\n\nCollected:\n"
            + "\n".join(f"{h['id']} [{h['type']}] {h['text']}" + (f" | who: {h['who']}" if h["who"] else "") + (f" | when: {h['when']}" if h["when"] else "") + f" | {', '.join(h['src'])}" for h in items)
            + ("\n\nPictures:\n" + "\n".join(f"P{n} {about or name}" for n, (name, _, about) in enumerate(photos, 1)) if photos and s.pictures else "") + "\n\nMaterial:\n" + "\n".join(f"{i} {t}" for i, t in lines.items()))
    log("writing")
    got = ask(system, base, "sections")
    free, pics = kind != "minutes", {f"P{n}": b for n, (_, b, _) in enumerate(photos, 1)}
    secs, off, gaps = prove(s, got, lines, lang, free, tuple(pics))
    asked = set(number([], request)[0])                 # "write it in this format" is the job, not something the document has to say
    items = [h for h in items if not h["src"] or not set(h["src"]) <= asked]
    lost = missed(items, secs)
    if off or lost:                                 # one more turn, and only the better answer is kept
        log(f"checking again: {len(lost)} left out, {len(off)} without proof")
        more = ask(system, base + "\n\nYour last answer:\n" + json.dumps(got, ensure_ascii=False) + "\n\nReturn it again, complete, with these put right.\n"
                   + "\n".join([f"- left out: {h['text']} ({', '.join(h['src'])})" for h in lost] + [f"- not proved: {x['text'][:160]} ({x['why']})" for x in off]), "sections")
        secs2, off2, gaps2 = prove(s, more, lines, lang, free, tuple(pics))
        lost2 = missed(items, secs2)
        if len(lost2) * 2 + len(off2) < len(lost) * 2 + len(off):
            got, secs, off, gaps, lost = more, secs2, off2, gaps2, lost2
    said = [y for x in secs for v in x["slots"].values() if isinstance(v, list) for y in v if isinstance(y, dict)]
    kept, loose = [y["text"].replace("**", "") for y in said if y.get("same")], [y["text"].replace("**", "") for y in said if y.get("loose")]
    frame, holes = s.frame(), s.pictures - sum(isinstance(v, dict) and "p" in v for x in secs for v in x["slots"].values())
    out = build(s, secs, pics)
    left, gone = leftovers(s, out, lines, tuple(kept)), unsaid(secs, out)
    alike, missing = likeness(blob, out)
    asks = [{"ask": str(a.get("ask"))[:200], "who": str(a.get("who") or "")[:60]} for a in got.get("asks") or [] if isinstance(a, dict) and a.get("ask")][:6]
    told = {h["type"]: sum(x["type"] == h["type"] for x in items) for h in items}
    empty_grid = [sid for x in secs for sid, v in x["slots"].items() if s.slots[sid]["kind"] == "grid" and not v]
    return {"docx": out, "report": {"ok": not left and not lost and not gone and not cut and not empty_grid, "like": alike, "like_missing": missing, "sections": len(secs) - 1, "collected": told, "missed": [h["text"] for h in lost] + gone + empty_grid, "dropped": off, "confirm": gaps, "asks": asks,
                                    "leftovers": left, "frame": frame, "pictures": holes, "kept": kept, "loose": loose, "cut": cut, "lines": len(lines)}}
