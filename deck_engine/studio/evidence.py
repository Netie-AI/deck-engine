"""Evidence: the user's files as passages Claude can search, read and cite, and the check that a slide's
quotes and file figures sit in a passage the slide cites.

Tables are answered exactly: bound rows, derived datasets (filter, group, total, sort, top over every row)
and the figure guard in trace.py. Prose is answered from passages. A passage is a stretch of one file
under one heading on one page, about 700 characters, with an id (E1, E2, ...). Search is lexical BM25 over
words and, for Chinese, two-character pieces, with a bonus for an exact phrase: no model, no key, no
network, so it runs in tests and on a laptop with no download.

The deck call gets every passage tagged with its id when they fit its budget; else a catalogue of the
files, the first passages of each, and tools to fetch the rest in batches (search_files, read_passages,
query_table). Each slide lists the passages it rests on in "cite". `check` then
- fails a quote ("...", “...”, 「...」) that no file, table cell or the brief holds (misquote),
- warns when a quote, a file figure or a sentence matches a passage the slide does not cite (cite_missing),
- warns on a cite that is not a passage (cite),
and measures how much of each slide's text its cited passages, the data and the brief support (grounded).
"""
from __future__ import annotations

import copy
import csv
import io
import json
import math
import re
from collections import Counter

from .. import sources
from ..util import plain
from . import trace

CHUNK = 700           # characters per passage, about
MIN_CHUNK = 160       # a shorter passage takes the next paragraph too, when it shares page and heading
PROMPT_CHARS = 60_000
SNIPPET = 300
MAX_ROWS = 50         # rows a query_table answer shows
MAX_TURNS = 6         # tool rounds in one deck call

WORD = re.compile(r"[a-z][a-z'\-]*[a-z]|\d+(?:[.,]\d+)*")
CJK_RUN = re.compile(r"[㐀-䶿一-鿿豈-﫿]+")
STOP = set(("a an and are as at be been but by for from has have had in into is it its of on or that the their them "
            "they this to was were will with we our you your not no than then there these those which who what when "
            "where how all any can may also more most such per via so if do does did up out over under about each "
            "one two its it's i us he she his her").split())
PAGE = re.compile(r"^\[(page|slide) (\d+)[^\]]*\]\s*$")
HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
SENT_END = re.compile(r"(?<=[。！？!?；;])|(?<=\.)\s+(?=[A-Z0-9\"“(])")
QUOTE = re.compile(r"[“\"]([^“”\"\n]{6,300})[”\"]|「([^」\n]{4,300})」|『([^』\n]{4,300})』|‘([^‘’\n]{6,300})’")
CITE_ID = re.compile(r"^E\d{1,5}$")


def _stem(w: str) -> str:
    if w[0].isdigit():
        return w.replace(",", "")
    for suf, rep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: len(w) - len(suf)] + rep
    return w


def terms(text: str) -> list[str]:
    """Search terms: English words (stop words out, light stemming), numbers without separators, and
    each two-character piece of a Chinese run (a single character when the run is one long)."""
    t = plain(text)
    out = [_stem(w) for w in WORD.findall(t.lower()) if w not in STOP]
    for run in CJK_RUN.findall(t):
        out += [run] if len(run) == 1 else [run[i:i + 2] for i in range(len(run) - 1)]
    return out


def norm(s: str) -> str:
    """For comparing quotes: case, spaces and punctuation out."""
    return re.sub(r"[\W_]+", "", plain(s).lower())


# ---------------------------------------------------------------- passages

def split(text: str, file: str, nid: str = "") -> list[dict]:
    """Passages of one file: [{file, nid, page, head, start, end, text}], in file order. A passage never
    crosses a page or a heading; a paragraph longer than about 1.5 passages is cut at sentence ends."""
    paras, page, heads = [], None, []
    pos, cur, cstart = 0, [], None

    def end_para(at):
        nonlocal cur, cstart
        body = "".join(cur).strip()
        if body:
            paras.append({"page": page, "head": " / ".join(heads), "start": cstart, "end": at, "text": body})
        cur, cstart = [], None

    for line in text.splitlines(keepends=True):
        s = line.strip()
        m, h = PAGE.match(s), HEAD.match(s)
        if m:
            end_para(pos)
            page = int(m.group(2))
        elif h:
            end_para(pos)
            level = len(h.group(1))
            heads = heads[: level - 1] + [h.group(2).strip()]
        elif not s:
            end_para(pos)
        else:
            if cstart is None:
                cstart = pos
            cur.append(line)
        pos += len(line)
    end_para(pos)

    out: list[dict] = []
    for p in paras:
        pieces = _cut(p["text"]) if len(p["text"]) > CHUNK * 1.5 else [p["text"]]
        at = p["start"]
        for piece in pieces:
            prev = out[-1] if out else None
            if (prev and prev["page"] == p["page"] and prev["head"] == p["head"]
                    and (len(prev["text"]) < MIN_CHUNK or len(prev["text"]) + len(piece) <= CHUNK)):
                prev["text"] += "\n" + piece
                prev["end"] = at + len(piece)
            else:
                out.append({"file": file, "nid": nid, "page": p["page"], "head": p["head"], "start": at,
                            "end": at + len(piece), "text": piece})
            at += len(piece)
    return out


def _tail(h: str, n: int) -> str:
    """A heading path cut to n characters from the left, so the deepest section stays readable."""
    return h if len(h) <= n else "..." + h[-(n - 3):]


def _cut(text: str) -> list[str]:
    sents = [x for x in SENT_END.split(text) if x and x.strip()]
    out, buf = [], ""
    for s in sents:
        while len(s) > CHUNK * 1.5:   # one huge sentence (a table dump): hard cut
            out.append((buf + s[:CHUNK]).strip())
            buf, s = "", s[CHUNK:]
        if buf and len(buf) + len(s) > CHUNK:
            out.append(buf.strip())
            buf = ""
        buf = _join(buf, s)
    if buf.strip():
        out.append(buf.strip())
    return out


def _join(a: str, b: str) -> str:
    """Two sentences back together: the split ate the space after an English full stop; Chinese has none."""
    if not a or a[-1].isspace() or b[:1].isspace() or ord(a[-1]) > 0x2E80:
        return a + b
    return a + " " + b


class Ledger:
    """Every passage of a project's files, searchable. Ids run E1.. in file order."""

    def __init__(self, passages: list[dict]):
        self.passages = []
        for i, p in enumerate(passages, 1):
            self.passages.append({**p, "id": f"E{i}"})
        self.by_id = {p["id"]: p for p in self.passages}
        self.tf = [Counter(terms(p["head"] + "\n" + p["text"])) for p in self.passages]
        self.lens = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df = Counter(t for c in self.tf for t in c)
        n = len(self.passages)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.normed = [norm(p["text"]) for p in self.passages]
        self._nums: list[list[float]] | None = None
        self._quotes: list[tuple[str, str]] | None = None

    def quotes(self) -> list[tuple[str, str]]:
        """(passage id, quoted words) for every quotation in the files, in order."""
        if self._quotes is None:
            self._quotes = [(p["id"], next(g for g in m.groups() if g).strip())
                            for p in self.passages for m in QUOTE.finditer(p["text"])]
        return self._quotes

    @classmethod
    def from_texts(cls, files: list[tuple[str, str, str]]) -> "Ledger":
        """files: [(name, nid, text)]."""
        out = []
        for name, nid, text in files:
            out += split(text or "", name, nid)
        return cls(out)

    @classmethod
    def from_notes(cls, root, metas: list[dict], private: list[dict] | None = None) -> "Ledger":
        from . import notes, privacy
        return cls.from_texts([(m["name"], m["id"], privacy.mask_text(notes.text_of(root, m), private or []))
                               for m in metas])

    def __len__(self):
        return len(self.passages)

    def chars(self) -> int:
        return sum(len(p["text"]) for p in self.passages)

    # -- search
    def score(self, q: list[str], i: int) -> float:
        c, s = self.tf[i], 0.0
        k1, b = 1.2, 0.75
        for t in set(q):
            f = c.get(t)
            if f:
                s += self.idf.get(t, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * self.lens[i] / self.avg))
        return s

    def search(self, query: str, k: int = 5) -> list[tuple[float, dict]]:
        q = terms(query)
        if not q or not self.passages:
            return []
        nq = norm(query)
        scored = []
        for i in range(len(self.passages)):
            s = self.score(q, i)
            if len(nq) >= 4 and nq in self.normed[i]:
                s += 2.0 + 0.1 * len(nq)    # the exact phrase is there
            if s > 0:
                scored.append((s, i))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [(round(s, 3), self.passages[i]) for s, i in scored[:k]]

    def snippet(self, p: dict, query: str = "") -> str:
        """The passage, or its stretch with the most query terms when it is long."""
        t = p["text"]
        if len(t) <= SNIPPET:
            return t
        q = set(terms(query))
        sents = [s for s in SENT_END.split(t) if s and s.strip()]
        if not q or len(sents) < 2:
            return t[:SNIPPET].rstrip() + "..."
        # the sentence with the most query terms, then its neighbours while they fit: whole sentences only
        best = max(range(len(sents)), key=lambda i: (len(q & set(terms(sents[i]))), -i))
        lo = hi = best
        size = len(sents[best])
        while True:
            grew = False
            for j in (hi + 1, lo - 1):
                if 0 <= j < len(sents) and size + len(sents[j]) + 1 <= SNIPPET:
                    size += len(sents[j]) + 1
                    lo, hi = min(lo, j), max(hi, j)
                    grew = True
            if not grew:
                break
        body = ""
        for s in sents[lo:hi + 1]:
            body = _join(body, s.strip())
        if len(body) > SNIPPET * 2:   # one very long sentence
            body = body[:SNIPPET * 2].rstrip() + "..."
        return ("..." if lo else "") + body + (" ..." if hi < len(sents) - 1 else "")

    def where(self, p: dict) -> str:
        bits = [p["file"]]
        if p.get("page"):
            bits.append(f"p.{p['page']}")
        if p.get("head"):
            bits.append(_tail(p["head"], 80))
        return ", ".join(bits)

    def numbers(self, i: int) -> list[float]:
        if self._nums is None:
            self._nums = [trace.ordered({v for v, _, _ in trace.tokens(p["text"])}) for p in self.passages]
        return self._nums[i]

    def holding(self, v: float, dec: int, scale: float) -> list[str]:
        """Ids of passages that hold this figure at the precision shown."""
        return [p["id"] for i, p in enumerate(self.passages) if trace.matches(v, dec, scale, self.numbers(i))]

    # -- what the model reads
    def tagged(self, ps: list[dict]) -> str:
        out, last = [], None
        for p in ps:
            if p["file"] != last:
                out.append(f"### File `{p['file']}`")
                last = p["file"]
            out.append(f"[{p['id']} | {self.where(p)}]\n{p['text']}")
        return "\n\n".join(out)

    def catalogue(self, budget: int = 12_000) -> str:
        """Each file with its size, and its sections in order with the passage ids under each: a table of
        contents the model reads to pick what to fetch. Sections past the file's share of `budget` are
        counted, not listed."""
        files: dict[str, list[dict]] = {}
        for p in self.passages:
            files.setdefault(p["file"], []).append(p)
        per = max(600, budget // max(len(files), 1))
        rows = []
        for f, ps in files.items():
            pages = max((p["page"] or 0) for p in ps)
            rows.append(f"- `{f}`: {len(ps)} passages ({ps[0]['id']} to {ps[-1]['id']}), {sum(len(p['text']) for p in ps):,} characters"
                        + (f", {pages} pages" if pages else ""))
            runs: list[list] = []
            for p in ps:
                if runs and runs[-1][0] == p["head"]:
                    runs[-1][2] = p["id"]
                else:
                    runs.append([p["head"], p["id"], p["id"], p["page"]])
            used = 0
            for n, (h, first, last, page) in enumerate(runs):
                if not h:
                    continue
                parts = h.split(" / ")
                line = ("  " * len(parts) + f"- {parts[-1][:70]} ({first}" + (f" to {last}" if last != first else "")
                        + (f", p.{page}" if page else "") + ")")
                if used + len(line) > per:
                    rows.append(f"  - ... {len(runs) - n} more sections (search_files finds them)")
                    break
                rows.append(line)
                used += len(line) + 1
        return "\n".join(rows)

    def for_prompt(self, cap: int = PROMPT_CHARS) -> tuple[str, bool]:
        """(text, complete). Every passage tagged with its id when they fit `cap`; else the catalogue and
        each file's first passages up to its share, and complete is False (the model fetches the rest).
        The text never passes `cap`."""
        if not self.passages:
            return "", True
        if self.chars() <= cap:
            full = self.tagged(self.passages)
            if len(full) <= cap:
                return full, True
        cat = "Catalogue of the files:\n" + self.catalogue(min(12_000, cap // 4))
        if self.quotes():
            cat += f"\n\n{len(self.quotes())} quotation(s) in the files: list_quotes lists them with their ids."
        files: dict[str, list[dict]] = {}
        for p in self.passages:
            files.setdefault(p["file"], []).append(p)
        share = max(0, (cap - len(cat) - 600)) // max(len(files), 1)
        shown = []
        for f, ps in files.items():
            used = len(f) + 16
            for p in ps:
                cost = len(p["text"]) + len(self.where(p)) + 12
                if used + cost > share:
                    break
                shown.append(p)
                used += cost
        left = len(self.passages) - len(shown)
        return (cat + f"\n\nThe first passages of each file are below; {left} more are not shown. Fetch what each slide needs "
                "with search_files (several queries at once) and read_passages (ids from the catalogue) before you write "
                "it.\n\n" + self.tagged(shown)), False


# ---------------------------------------------------------------- tools

TOOLS = [
    {"name": "search_files",
     "description": ("Search the user's files (documents, notes, pictures read by the model) for passages. Send several "
                     "queries at once, one per fact or claim you need to prove; each query returns its best passages with "
                     "id, file, page, section and a snippet. Cite the ids you rely on in the slide's \"cite\" list."),
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["queries"],
                      "properties": {"queries": {"type": "array", "minItems": 1, "maxItems": 10, "items": {"type": "string"}},
                                     "per_query": {"type": "integer", "minimum": 1, "maximum": 8}}}},
    {"name": "read_passages",
     "description": "The full text of passages by id (from search_files or the catalogue), optionally with the passages around each.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["ids"],
                      "properties": {"ids": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "string"}},
                                     "around": {"type": "integer", "minimum": 0, "maximum": 2}}}},
    {"name": "list_quotes",
     "description": ("Every quotation in the files (words inside quotation marks: what a customer, a mentor or a report "
                     "said), each with its passage id and where it is. Use it to find what people said instead of guessing "
                     "their words; quote only these words, exactly, and cite the id."),
     "input_schema": {"type": "object", "additionalProperties": False,
                      "properties": {"file": {"type": "string", "description": "only quotations in this file"}}}},
    {"name": "query_table",
     "description": ("Exact answers from an uploaded dataset over all of its rows, with the same steps as a derived dataset in "
                     "the spec's data section: filter, derive, group_by, agg, derive_after, select, sort, top. Returns up to "
                     f"{MAX_ROWS} result rows. To show a result on a slide, put the same steps in the spec's data section and bind it."),
     "input_schema": {"type": "object", "required": ["dataset"],
                      "properties": {"dataset": {"type": "string"}, "filter": {"type": "object"}, "derive": {"type": "object"},
                                     "group_by": {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                                     "agg": {"type": "object"}, "derive_after": {"type": "object"},
                                     "select": {"type": "array", "items": {"type": "string"}}, "sort": {"type": "string"},
                                     "top": {"type": "integer", "minimum": 1}}}},
    {"name": "list_icons",
     "description": ("Drawn line-icon names that match the subject words (Chinese or English). "
                     "Use a returned name on a card, kpi, bullet or event. Do not invent a name."),
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"],
                      "properties": {"query": {"type": "string"}, "n": {"type": "integer", "minimum": 1, "maximum": 12}}}},
    {"name": "search_photos",
     "description": ("Free landscape photos for a cover: Wikimedia Commons (CC0 or public domain) and Pexels when a key is set. "
                     "Returns id, title, licence and credit. Do not put the image URL in the spec. "
                     "Call this only when the request asks for a picture."),
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"],
                      "properties": {"query": {"type": "string"}, "n": {"type": "integer", "minimum": 1, "maximum": 6}}}},
]
STEPS = ("filter", "derive", "group_by", "agg", "derive_after", "select", "sort", "top")


class Research:
    """Runs the tools for one deck call and keeps a trace the studio shows ("how I got this")."""

    def __init__(self, ledger: Ledger | None, sets: list[dict]):
        self.ledger = ledger or Ledger([])
        self.sets = {ds["name"]: ds for ds in sets}
        self.trace: list[dict] = []
        self.read_ids: list[str] = []          # passages fetched in full, in order
        self.results: dict[str, str] = {}      # each distinct table query and its answer

    def memory(self, cap: int = 24_000) -> str:
        """What earlier calls fetched, for the next call of the same deck (a repair round): the answer to each
        table query and the passages read in full. Empty when nothing was fetched."""
        if not self.read_ids and not self.results:
            return ""
        head = "## Evidence you already fetched for this deck (reuse it; call a tool only for what is not here)\n"
        parts, used = [], len(head)
        for key, text in self.results.items():
            block = f"query_table {key}\n{text}"
            if used + len(block) > cap // 2:
                break
            parts.append(block)
            used += len(block) + 2
        shown = []
        for i in self.read_ids:
            p = self.ledger.by_id.get(i)
            if not p:
                continue
            cost = len(p["text"]) + len(self.ledger.where(p)) + 12
            if used + cost > cap:
                break
            shown.append(p)
            used += cost
        if shown:
            parts.append(self.ledger.tagged(shown))
        return head + "\n\n".join(parts)

    def tools(self) -> list[dict]:
        names = ((["search_files", "read_passages"] + (["list_quotes"] if self.ledger.quotes() else [])) if len(self.ledger) else []) \
            + (["query_table"] if self.sets else []) \
            + ["list_icons", "search_photos"]
        return [t for t in TOOLS if t["name"] in names]

    def run(self, name: str, inp) -> tuple[str, bool]:
        """(result text, is_error). Inputs are checked here: a bad input is an error result, never a crash."""
        if not isinstance(inp, dict):
            return "input must be a JSON object", True
        try:
            if name == "search_files":
                return self._search(inp), False
            if name == "read_passages":
                return self._read(inp), False
            if name == "list_quotes":
                return self._quotes(inp), False
            if name == "query_table":
                return self._query(inp), False
            if name == "list_icons":
                return self._icons(inp), False
            if name == "search_photos":
                return self._photos(inp), False
        except _Bad as e:
            return str(e), True
        return f"unknown tool '{name}'", True

    def _icons(self, inp: dict) -> str:
        from . import gather
        q = inp.get("query")
        if not isinstance(q, str) or not q.strip():
            raise _Bad("query: subject words, Chinese or English")
        n = inp.get("n", 8)
        n = n if isinstance(n, int) and 1 <= n <= 12 else 8
        names = gather.icon_names(q, n)
        self.trace.append({"tool": "list_icons", "query": q[:80], "found": names})
        if not names:
            return "(no drawn icon matches; call list_icons with a shorter subject)"
        return "icons: " + ", ".join(names)

    def _photos(self, inp: dict) -> str:
        from . import photos
        q = inp.get("query")
        if not isinstance(q, str) or not q.strip():
            raise _Bad("query: a short English search phrase")
        n = inp.get("n", 4)
        n = n if isinstance(n, int) and 1 <= n <= 6 else 4
        try:
            hits = photos.search(q.strip()[:80], n)
        except photos.PhotoError as e:
            raise _Bad(str(e)) from None
        self.trace.append({"tool": "search_photos", "query": q[:80], "found": [h["id"] for h in hits]})
        if not hits:
            return "(no free landscape photo for that query)"
        lines = [f"{h['id']} | {h['title']} | {h['licence']} | {h['credit']}" for h in hits]
        return "\n".join(lines) + "\nDo not put a URL in the spec. The studio places the photo."

    def _search(self, inp: dict) -> str:
        qs = inp.get("queries")
        if not isinstance(qs, list) or not qs or not all(isinstance(q, str) and q.strip() for q in qs):
            raise _Bad("queries: a list of 1 to 10 non-empty strings")
        k = inp.get("per_query", 4)
        k = k if isinstance(k, int) and 1 <= k <= 8 else 4
        out, found = [], []
        for q in qs[:10]:
            hits = self.ledger.search(q, k)
            out.append(f"## {q}")
            if not hits:
                out.append("(no passage matches: the files may not say this)")
            for s, p in hits:
                out.append(f"[{p['id']} | {self.ledger.where(p)} | score {s}]\n{self.ledger.snippet(p, q)}")
                found.append(p["id"])
        self.trace.append({"tool": "search_files", "queries": [q[:120] for q in qs[:10]], "found": _uniq(found)})
        return "\n\n".join(out)

    def _read(self, inp: dict) -> str:
        ids = inp.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(x, str) for x in ids):
            raise _Bad("ids: a list of passage ids like \"E12\"")
        around = inp.get("around", 0)
        around = around if isinstance(around, int) and 0 <= around <= 2 else 0
        want = []
        for x in ids[:12]:
            p = self.ledger.by_id.get(x.strip())
            if not p:
                continue
            n = int(p["id"][1:])
            for j in range(n - around, n + around + 1):
                q = self.ledger.by_id.get(f"E{j}")
                if q and q["file"] == p["file"] and q not in want:
                    want.append(q)
        missing = [x for x in ids[:12] if x.strip() not in self.ledger.by_id]
        self.trace.append({"tool": "read_passages", "ids": [p["id"] for p in want]})
        self.read_ids = _uniq(self.read_ids + [p["id"] for p in want])
        text = self.ledger.tagged(want) if want else ""
        if missing:
            text += ("\n\n" if text else "") + f"(no such passage: {', '.join(missing[:12])})"
        return text or "(nothing found)"

    def _quotes(self, inp: dict) -> str:
        f = inp.get("file")
        if f is not None and not isinstance(f, str):
            raise _Bad("file: a file name")
        qs = [(i, q) for i, q in self.ledger.quotes() if not f or self.ledger.by_id[i]["file"] == f]
        self.trace.append({"tool": "list_quotes", "found": _uniq([i for i, _ in qs])[:40]})
        if not qs:
            return "(no quotations in " + (f"`{f}`" if f else "the files") + ")"
        lines = [f"[{i} | {self.ledger.where(self.ledger.by_id[i])}] \"{q}\"" for i, q in qs[:80]]
        if len(qs) > 80:
            lines.append(f"({len(qs) - 80} more; pass a file to narrow)")
        return "\n".join(lines)

    def _query(self, inp: dict) -> str:
        name = inp.get("dataset")
        ds = self.sets.get(name) if isinstance(name, str) else None
        if not ds:
            raise _Bad(f"dataset: one of {sorted(self.sets)}")
        steps = {k: inp[k] for k in STEPS if k in inp}
        try:
            got, _ = sources.load({"q": {**steps, "from": "rows", "rows": copy.deepcopy(ds["rows"])}})
        except sources.DataError as e:
            raise _Bad("; ".join(e.errors[:3])) from None
        rows = got.get("q") or []
        hide = {p["value"]: p["masked"] for p in ds.get("private") or [] if len(p["value"]) >= 4}
        keys = list(rows[0].keys()) if rows else []
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(keys)
        for r in rows[:MAX_ROWS]:
            w.writerow(["" if r.get(k) is None else _mask(r.get(k), hide) for k in keys])
        self.trace.append({"tool": "query_table", "dataset": name, "steps": {k: steps[k] for k in steps},
                           "rows": len(rows), "of": len(ds["rows"])})
        more = f"\n({len(rows)} rows; the first {MAX_ROWS} shown)" if len(rows) > MAX_ROWS else f"\n({len(rows)} rows)"
        text = f"{name} over all {len(ds['rows'])} rows:\n{buf.getvalue()}{more}"
        self.results[json.dumps({"dataset": name, **steps}, ensure_ascii=False, sort_keys=True)] = text
        return text


class _Bad(ValueError):
    pass


def _mask(v, hide: dict):
    if not hide or not isinstance(v, str):
        return v
    for x, m in hide.items():
        v = v.replace(x, m)
    return v


def _uniq(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# ---------------------------------------------------------------- the check

SKIP = trace.SKIP | {"cite", "notes", "source", "data", "columns"}


def _texts(obj, path=""):
    """(path, string) for every written string on a slide, structure and the source line left out."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SKIP:
                continue
            yield from _texts(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _texts(v, f"{path}[{i}]")
    elif isinstance(obj, str) and obj.strip():
        yield path, obj


def cites_of(slide: dict) -> list[str]:
    c = slide.get("cite")
    if isinstance(c, str):
        c = [c]
    return [x.strip() for x in c if isinstance(x, str)] if isinstance(c, list) else []


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_END.split(plain(text)) if s and len(s.strip()) >= 8]


def _recall(q: list[str], have: set[str]) -> float:
    if not q:
        return 1.0
    return sum(1 for t in q if t in have) / len(q)


def check(spec: dict, ledger: Ledger | None, pool: dict[str, list[dict]], given: str = "") -> dict:
    """Per slide: its cites, problems and grounding. `pool` is every dataset by name (the figure guard's pool),
    `given` the brief, the answers and the uploads' text cells (words and figures the user gave directly).
    Returns {"slides": [{i, cites, issues, grounded, sentences}], "grounded": share or None, "cited": [ids]}."""
    ledger = ledger or Ledger([])
    data_pool = trace.ordered(trace.pool_of(pool))
    given_norm = norm(given)
    given_nums = trace.ordered(trace.free_numbers(given))
    data_terms = set(terms(given))
    for rows in pool.values():
        for r in rows[:2000]:
            for k, v in r.items():
                data_terms.update(terms(str(k)))
                if isinstance(v, str):
                    data_terms.update(terms(v))
    out, cited_all, scores = [], [], []
    for i, s in enumerate(spec.get("slides") or []):
        cites = cites_of(s)
        good = [c for c in cites if c in ledger.by_id]
        issues = []
        for c in cites:
            if c not in ledger.by_id:
                issues.append({"rule": "cite", "severity": "warn",
                               "msg": f"cites {c}, which is not a passage of the files" if CITE_ID.match(c) else f"cite '{c[:30]}' is not a passage id (E1, E2, ...)"})
        cited_text = {c: ledger.normed[int(c[1:]) - 1] for c in good}
        cited_terms = set()
        for c in good:
            cited_terms.update(ledger.tf[int(c[1:]) - 1])
        texts = list(_texts({k: v for k, v in s.items()}))
        suggest: list[str] = []   # passages the slide rests on but does not cite
        # quotes
        for path, t in texts:
            for m in QUOTE.finditer(t):
                q = next(g for g in m.groups() if g)
                nq = norm(q)
                if len(nq) < 4:
                    continue
                if any(nq in v for v in cited_text.values()):
                    continue
                inside = [p["id"] for j, p in enumerate(ledger.passages) if nq in ledger.normed[j]]
                if inside:
                    suggest += inside[:1]
                    issues.append({"rule": "cite_missing", "severity": "warn",
                                   "msg": f"the quote \"{q[:60]}\" is in {', '.join(inside[:3])} ({ledger.where(ledger.by_id[inside[0]])}), "
                                          "which the slide does not cite"})
                elif nq not in given_norm:
                    issues.append({"rule": "misquote", "severity": "fail",
                                   "msg": f"the quote \"{q[:60]}\" is not in the files, the tables or the brief (at {path})"})
        # figures that only a file holds
        for path, t in texts:
            for v, dec, scale in trace.tokens(t):
                ax = abs(v)
                if scale == 1 and dec == 0 and (ax <= trace.FREE_INT or 1900 <= ax <= 2100):
                    continue
                if trace.matches(v, dec, scale, data_pool) or trace.matches(v, dec, scale, given_nums):
                    continue
                if any(trace.matches(v, dec, scale, ledger.numbers(int(c[1:]) - 1)) for c in good):
                    continue
                has = ledger.holding(v, dec, scale)
                if has:
                    shown = trace._show(v, dec, scale)
                    if len(has) <= 2:   # a figure many passages hold names no one of them
                        suggest += has[:1]
                    issues.append({"rule": "cite_missing", "severity": "warn",
                                   "msg": f"{shown} comes from {', '.join(has[:3])} ({ledger.where(ledger.by_id[has[0]])}), "
                                          "which the slide does not cite"})
        # sentences: supported by the cited passages, the data or the brief?
        n_s, ok_s = 0, 0
        support = cited_terms | data_terms
        for path, t in texts:
            if path.endswith("kicker") or path.endswith("label"):
                continue
            for sent in sentences(t):
                q = [x for x in terms(sent) if not x[0].isdigit()]
                if len(q) < 4:
                    continue
                n_s += 1
                figs = [(v, dec, scale) for v, dec, scale in trace.tokens(sent)
                        if not (scale == 1 and dec == 0 and (abs(v) <= trace.FREE_INT or 1900 <= abs(v) <= 2100))]
                if figs and all(trace.matches(v, dec, scale, data_pool) or trace.matches(v, dec, scale, given_nums)
                                or any(trace.matches(v, dec, scale, ledger.numbers(int(c[1:]) - 1)) for c in good)
                                for v, dec, scale in figs):
                    ok_s += 1   # its figures are the claim, and each one traces to the data, the brief or a cited passage
                    continue
                r = _recall(q, support)
                if r >= 0.5:
                    ok_s += 1
                    continue
                best = ledger.search(sent, 1)
                if best:
                    p = best[0][1]
                    rb = _recall(q, set(ledger.tf[int(p["id"][1:]) - 1]) | support)
                    if rb >= 0.6:
                        ok_s += 1
                        suggest.append(p["id"])
                        issues.append({"rule": "cite_missing", "severity": "warn",
                                       "msg": f"\"{sent[:60]}\" rests on {p['id']} ({ledger.where(p)}), which the slide does not cite"})
        grounded = round(ok_s / n_s, 3) if n_s else None
        if grounded is not None:
            scores.append(grounded)
        cited_all += good
        said = " ".join(t for _, t in texts)
        out.append({"i": i, "cites": good, "issues": _dedupe(issues), "grounded": grounded, "sentences": n_s,
                    "suggest": [x for x in _uniq(suggest) if x not in good],
                    "focus": {c: ledger.snippet(ledger.by_id[c], said) for c in good if len(ledger.by_id[c]["text"]) > SNIPPET}})
    return {"slides": out, "grounded": round(sum(scores) / len(scores), 3) if scores else None, "cited": _uniq(cited_all)}


def autocite(spec: dict, ev: dict | None, most: int = 6) -> int:
    """Add to each slide's "cite" the passages the check found it resting on (a quote's passage, the one passage
    holding a figure, a sentence's best match). Returns how many ids were added."""
    if not ev:
        return 0
    n = 0
    slides = spec.get("slides") or []
    for e in ev["slides"]:
        if not e.get("suggest") or e["i"] >= len(slides):
            continue
        s = slides[e["i"]]
        have = cites_of(s)
        add = [x for x in e["suggest"] if x not in have][: max(0, most - len(have))]
        if add:
            s["cite"] = have + add
            n += len(add)
    return n


def _dedupe(issues: list[dict]) -> list[dict]:
    seen, out = set(), []
    for x in issues:
        k = (x["rule"], x["msg"])
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out[:8]


# ---------------------------------------------------------------- after the check

def name_sources(spec: dict, ledger: Ledger | None) -> None:
    """A slide that cites a file names it in its source line (added when the model left it out)."""
    if not ledger:
        return
    for s in spec.get("slides") or []:
        files = _uniq(ledger.by_id[c]["file"] for c in cites_of(s) if c in ledger.by_id)
        if not files:
            continue
        src = str(s.get("source") or "")
        low = src.lower()
        miss = [f for f in files if f.lower() not in low and re.sub(r"\.[a-z0-9]{2,5}$", "", f.lower()) not in low]
        if miss:
            lead = "资料来源：" if CJK_RUN.search(src or s.get("title") or "") else "Source: "
            s["source"] = (src.rstrip("。. ") + "; " if src else lead) + ", ".join(miss)


def speaker_notes(spec: dict, ledger: Ledger | None) -> None:
    """Each slide's cited passages go into its speaker notes, so a reviewer in PowerPoint sees the evidence."""
    if not ledger:
        return
    for s in spec.get("slides") or []:
        good = [ledger.by_id[c] for c in cites_of(s) if c in ledger.by_id]
        if not good:
            continue
        said = " ".join(t for _, t in _texts(s))   # a long passage shows the stretch this slide rests on
        lines = ["Evidence:"] + [f"[{p['id']}] {ledger.where(p)}: {_clip(ledger.snippet(p, said), 400)}" for p in good[:6]]
        old = str(s.get("notes") or "").strip()
        s["notes"] = (old + "\n\n" if old else "") + "\n".join(lines)


def _clip(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def passages_json(ledger: Ledger | None, ids: list[str]) -> dict:
    """What the studio's evidence panel shows for the cited passages."""
    if not ledger:
        return {}
    return {x: {"file": ledger.by_id[x]["file"], "page": ledger.by_id[x]["page"], "head": ledger.by_id[x]["head"],
                "text": ledger.by_id[x]["text"]} for x in ids if x in ledger.by_id}
