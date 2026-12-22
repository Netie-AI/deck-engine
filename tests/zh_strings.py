"""Which words do the Deck, Doc, App and workbook pages show? A small reader of their scripts and html.

It splits JavaScript into tokens (strings, templates, regex, code) and keeps the call each string sits in, so
h("span", {}, "suggested") counts as shown and addEventListener("click") does not. A template literal comes back
with {} where its values go: `${n} files` is "{} files". Used by tests/test_studio_zh.py."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "deck_engine" / "studio" / "static"
SCRIPTS = [STATIC / "studio.js", STATIC / "workbench.js", STATIC / "editor.js",
           ROOT / "doc_studio" / "static" / "doc.js", ROOT / "app_studio" / "static" / "appstudio.js"]
PAGES = [STATIC / "index.html", ROOT / "doc_studio" / "static" / "index.html", ROOT / "doc_studio" / "workbook" / "static" / "studio.html",
         ROOT / "app_studio" / "static" / "index.html"]

SHOWN_ATTRS = {"title", "placeholder", "aria-label", "alt"}
# calls whose words reach the page: the first argument, or any for h()
SPEAKS = {"toast", "confirm", "label", "who", "needFree", "commit", "editSlide", "editDeck", "applyOps", "B", "G", "setProp", "Error", "tile", "scoreBar", "dl",
          "restyle", "list", "roleBox", "sel", "say", "fieldNum", "fieldCol", "seg"}
CODE_CALLS = {"addEventListener", "removeEventListener", "querySelector", "querySelectorAll", "$", "getItem", "setItem", "removeItem",
              "createElement", "includes", "startsWith", "endsWith", "split", "join", "replace", "test", "exec", "ic", "toggle", "add",
              "remove", "contains", "closest", "getContext", "append_", "setAttribute", "getAttribute", "api", "fetch", "SV", "animate",
              "getElementById", "wbShow", "wbToggle", "go", "watch", "open", "setProperty", "match", "createElementNS", "wbBusy", "indexOf",
              "L", "put", "el", "running", "contains", "structuredClone"}
_ID = re.compile(r"[A-Za-z_$][\w$]*")
_NUM = re.compile(r"\d[\w.]*")


def tokens(src: str, line: int = 1):
    """(kind, text, line): kind is id, num, op, str, tpl or re. A tpl's text has {} for each value and its values follow as code."""
    out, i, n = [], 0, len(src)

    def regex_ok():
        if not out:
            return True
        k, v, _ = out[-1]
        return (k == "op" and v not in (")", "]", "}")) or (k == "id" and v in ("return", "typeof", "case", "in", "of"))

    while i < n:
        c = src[i]
        if c == "\n":
            line += 1; i += 1; continue
        if c.isspace():
            i += 1; continue
        if src.startswith("//", i):
            j = src.find("\n", i); i = n if j < 0 else j; continue
        if src.startswith("/*", i):
            j = src.index("*/", i) + 2; line += src.count("\n", i, j); i = j; continue
        if c in "\"'":
            j = i + 1
            while src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(("str", unescape(src[i + 1:j]), line)); i = j + 1; continue
        if c == "`":
            at, text, inner, i = line, "", [], i + 1
            while src[i] != "`":
                if src[i] == "\\":
                    text += unescape(src[i:i + 2]); i += 2
                elif src.startswith("${", i):
                    depth, j = 1, i + 2
                    while depth:                                  # find the matching brace; strings and templates inside may hold braces
                        ch = src[j]
                        if ch in "\"'":
                            k = j + 1
                            while src[k] != ch:
                                k += 2 if src[k] == "\\" else 1
                            j = k
                        elif ch == "`":
                            j = _skip_tpl(src, j)
                        elif ch == "{": depth += 1
                        elif ch == "}": depth -= 1
                        j += 1
                    inner.append((src[i + 2:j - 1], line)); text += "{}"; line += src.count("\n", i, j); i = j
                else:
                    line += src[i] == "\n"; text += src[i]; i += 1
            i += 1
            out.append(("tpl", text, at))
            for code, ln in inner:
                out.append(("op", "${", ln)); out += tokens(code, ln); out.append(("op", "}$", ln))
            continue
        if c == "/" and regex_ok():
            j, cls = i + 1, False
            while src[j] != "/" or cls:
                if src[j] == "\\": j += 1
                elif src[j] == "[": cls = True
                elif src[j] == "]": cls = False
                j += 1
            j += 1
            while j < n and src[j].isalpha(): j += 1
            out.append(("re", src[i:j], line)); i = j; continue
        m = _ID.match(src, i)
        if m:
            out.append(("id", m.group(), line)); i = m.end(); continue
        m = _NUM.match(src, i)
        if m:
            out.append(("num", m.group(), line)); i = m.end(); continue
        for op in ("===", "!==", "...", "=>", "==", "!=", "&&", "||", "??", "?."):
            if src.startswith(op, i):
                out.append(("op", op, line)); i += len(op); break
        else:
            out.append(("op", c, line)); i += 1
    return out


def _skip_tpl(src: str, i: int) -> int:
    j = i + 1
    while src[j] != "`":
        if src[j] == "\\": j += 2; continue
        if src.startswith("${", j):
            depth, j = 1, j + 2
            while depth:
                if src[j] == "`": j = _skip_tpl(src, j)
                elif src[j] == "{": depth += 1
                elif src[j] == "}": depth -= 1
                j += 1
            continue
        j += 1
    return j


def unescape(s: str) -> str:
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "0": "\0"}.get(m.group(1), m.group(1)), s, flags=re.S)


CODEISH = re.compile(r"^(#|/|\.|~|--|data:|https?:|[a-z-]+:[^ ]|M\d)|[<>]=|=>|^[\w-]+=|[;{}]\s*$|^\W*$|\b(px|deg|cqw)\b|cubic-bezier|inset\(|scale\(|translate|rgba?\(|^\d")


def sentence(s: str) -> bool:
    """Words a person reads, judged by the text alone: a capital first letter, or several words."""
    t = s.replace("{}", " ").strip()
    if not re.search(r"[A-Za-z]{2}", t) or s.lstrip().startswith("<") or CODEISH.search(s.strip()):
        return False
    return bool(re.match(r"^[^A-Za-z]*[A-Z][a-z]", t)) or len(re.findall(r"[A-Za-z]{2,}", t)) >= 3


def shown(src: str, line: int = 1) -> list[tuple[str, int, str]]:
    """(text, line, why) of each literal in a script that a page shows."""
    toks = tokens(src, line)
    out, stack = [], []          # one frame per open bracket: [bracket, callee, argument index, key of the pair]
    for i, (k, v, ln) in enumerate(toks):
        prev, nxt = toks[i - 1] if i else ("op", "", 0), toks[i + 1] if i + 1 < len(toks) else ("op", "", 0)
        if k == "op":
            if v in ("(", "[", "{", "${"):
                stack.append([v, prev[1] if v == "(" and prev[0] == "id" else "", 0, ""])
            elif v in (")", "]", "}", "}$") and stack:
                stack.pop()
            elif v == "," and stack:
                stack[-1][2] += 1; stack[-1][3] = ""
            elif v == ":" and stack and stack[-1][0] == "{" and prev[0] in ("id", "str") and not stack[-1][3]:
                stack[-1][3] = prev[1]
            continue
        if k not in ("str", "tpl") or not re.search(r"[A-Za-z]", v.replace("{}", "")):
            continue
        if (nxt[0] == "op" and nxt[1] in ("===", "!==", "==", "!=")) or (prev[0] == "op" and prev[1] in ("===", "!==", "==", "!=")):
            continue                                                  # compared, not shown
        if prev[0] == "id" and prev[1] in ("in", "case"): continue
        if nxt[1] == "in" and nxt[0] == "id": continue
        if stack and stack[-1][0] == "{" and nxt[1] == ":" and prev[1] in ("{", ","): continue    # a key
        why, frames = "", list(reversed(stack))
        for f in frames:
            br, callee, arg, key = f
            if br == "{" and key:
                if key in SHOWN_ATTRS and any(g[1] == "h" for g in frames): why = "attr"
                elif key in ("class", "style", "href", "src", "html", "id", "type", "accept", "rel", "target", "role", "d", "for", "body",
                             "method", "headers", "path", "op", "data", "color", "fill", "rows", "chart", "easing", "transform", "value"): why = "-"
                break
            if br == "(" and callee:
                if callee == "h": why = "h" if arg >= 2 else "-"
                elif callee in CODE_CALLS: why = "-"
                elif callee in SPEAKS: why = callee
                break
            if br == "${": break
            if br == "[" and re.fullmatch(r"[a-z_]+", v): why = "-"; break       # a value beside its label: ["left", "To the left"]
            if br == "[" and f is frames[0] and prev[1] == "[" and nxt[1] == "]" and i > 1 and toks[i - 2][0] in ("id",) : why = "-"; break
        if why == "-": continue
        if not why and prev[1] == "=" and i > 1 and toks[i - 2][1] == "textContent": why = "text"
        if why and why not in ("h", "attr", "text") and not re.search(r"[A-Za-z]{2}", v): continue
        if not why:
            if not sentence(v): continue
            why = "words"
        out.append((v, ln, why))
    return out


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.out, self.js, self.skip = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "title"): self.skip = tag
        for k in SHOWN_ATTRS & set(a):
            self.out.append((a[k], self.getpos()[0], "attr"))

    def handle_endtag(self, tag):
        if tag == self.skip: self.skip = None

    def handle_data(self, d):
        if self.skip == "script": self.js.append((d, self.getpos()[0]))
        elif not self.skip and re.search(r"[A-Za-z]", d): self.out.append((d.strip(), self.getpos()[0], "html"))


def of_page(path: Path) -> list[tuple[str, int, str]]:
    p = _Page(); p.feed(path.read_text(encoding="utf-8"))
    out = list(p.out)
    for code, ln in p.js: out += shown(code, ln)
    return out


def all_shown() -> dict[str, list[str]]:
    """Every shown text: {text: [where, ...]}."""
    got: dict[str, list[str]] = {}
    for f in SCRIPTS + PAGES:
        for text, ln, why in (of_page(f) if f.suffix == ".html" else shown(f.read_text(encoding="utf-8"))):
            got.setdefault(text.strip(), []).append(f"{f.name}:{ln} {why}")
    return got
