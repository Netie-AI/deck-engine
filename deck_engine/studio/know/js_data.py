"""Data written inside a script, read as text. Nothing is ever run.

A one-file book keeps its pages in a script: `const BOOK = {flows: [...]}`, `window.DATA = JSON.parse('...')`, or a JSON script tag.
`find(script)` walks the text, tries every place where a value may start (after `=`, `(`, `:`, `return` or at the top) and gives back the
objects and lists it could read as plain literals: strings, numbers, true, false, null, objects, lists. A value that needs
running (a call, a sum, a name) is read as None, so half a book is better than none."""
from __future__ import annotations

import json
import re

LIMIT = 60_000_000              # characters of one script
NAME = re.compile(r"[A-Za-z_$\u00a1-\uffff][\w$]*")
NUM = re.compile(r"[-+]?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
SPACE = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)+", re.S)
START = re.compile(r"(?:=|\(|return|^|;)\s*(?=[\[{])")
PARSE = re.compile(r"JSON\s*\.\s*parse\s*\(\s*(?=['\"`])")
WORDS = {"true": True, "false": False, "null": None, "undefined": None, "NaN": None}
ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "", "f": "", "v": "", "0": "", "\n": ""}
DEEP = 60


class NotData(ValueError):
    pass


class _Reader:
    def __init__(self, text: str):
        self.t, self.n = text, len(text)

    def gap(self, i: int) -> int:
        m = SPACE.match(self.t, i)
        return m.end() if m else i

    def string(self, i: int) -> tuple[str, int]:
        q, out, a = self.t[i], [], i + 1
        i += 1
        while i < self.n:
            c = self.t[i]
            if c == "\\":
                out.append(self.t[a:i])
                e = self.t[i + 1:i + 2]
                if e == "u" and self.t[i + 2:i + 3] == "{":
                    z = self.t.find("}", i)
                    out.append(chr(int(self.t[i + 3:z], 16)))
                    i = z + 1
                elif e in ("u", "x"):
                    k = 4 if e == "u" else 2
                    out.append(chr(int(self.t[i + 2:i + 2 + k], 16)))
                    i += 2 + k
                else:
                    out.append(ESC.get(e, e))
                    i += 2
                a = i
                continue
            if c == q:
                out.append(self.t[a:i])
                s = "".join(out)
                return s.encode("utf-16", "surrogatepass").decode("utf-16", "replace") if any("\ud800" <= x <= "\udfff" for x in s) else s, i + 1
            if c == "\n" and q != "`":
                break
            i += 1
        raise NotData("string")

    def value(self, i: int, deep: int = 0):
        i = self.gap(i)
        if i >= self.n or deep > DEEP:
            raise NotData("end")
        c = self.t[i]
        if c in "\"'`":
            s, i = self.string(i)
            while (j := self.gap(i)) < self.n and self.t[j] == "+" and self.t[self.gap(j + 1):self.gap(j + 1) + 1] in ("'", '"', "`"):      # "a" + "b"
                more, i = self.string(self.gap(j + 1))
                s += more
            return s, i
        if c == "[":
            out, i = [], self.gap(i + 1)
            while self.t[i:i + 1] != "]":
                v, i = self.value(i, deep + 1)
                out.append(v)
                i = self.gap(i)
                if self.t[i:i + 1] == ",":
                    i = self.gap(i + 1)
                elif self.t[i:i + 1] != "]":
                    raise NotData("list")
            return out, i + 1
        if c == "{":
            d, i = {}, self.gap(i + 1)
            while self.t[i:i + 1] != "}":
                if self.t[i:i + 1] in ("'", '"'):
                    k, i = self.string(i)
                elif m := NAME.match(self.t, i) or NUM.match(self.t, i):
                    k, i = m[0], m.end()
                else:
                    raise NotData("key")
                i = self.gap(i)
                if self.t[i:i + 1] != ":":
                    raise NotData("colon")
                v, i = self.value(i + 1, deep + 1)
                d[k] = v
                i = self.gap(i)
                if self.t[i:i + 1] == ",":
                    i = self.gap(i + 1)
                elif self.t[i:i + 1] != "}":
                    raise NotData("object")
            return d, i + 1
        if m := NUM.match(self.t, i):
            s = m[0]
            try:
                v = int(s, 16) if "x" in s.lower() else float(s) if re.search(r"[.eE]", s) else int(s)
            except ValueError:
                raise NotData("number") from None
            return v, m.end()
        if (m := NAME.match(self.t, i)) and m[0] in WORDS:
            return WORDS[m[0]], m.end()
        return None, self.skip(i)

    def skip(self, i: int) -> int:
        """Past something that would have to be run (a call, a function, a name): to the comma or bracket that ends it."""
        deep, a = 0, i
        while i < self.n:
            c = self.t[i]
            if c in "\"'`":
                _, i = self.string(i)
                continue
            if c in "([{":
                deep += 1
            elif c in ")]}":
                if not deep:
                    break
                deep -= 1
            elif c == "," and not deep:
                break
            elif c == ";" and not deep:
                raise NotData("code")
            i += 1
        if i == a or i >= self.n:
            raise NotData("code")
        return i


def _worth(v) -> bool:
    """A book, not a setting: somewhere inside stand words."""
    left, words = [v], 0
    while left and words < 12:
        x = left.pop()
        if isinstance(x, dict):
            left += list(x.values())
        elif isinstance(x, list):
            left += x
        elif isinstance(x, str):
            words += len(re.findall(r"[\u3400-\u9fff]", x)) + 3 * len(re.findall(r"[A-Za-z]{3,}", x))
    return words >= 12


def find(script: str) -> list:
    """Every object or list of plain data in a script, the outer ones only."""
    s, out = script[:LIMIT], []
    t = s.strip()
    if t[:1] in "[{":
        try:
            v = json.loads(t)
            return [v] if _worth(v) else []
        except ValueError:
            pass
    r, i = _Reader(s), 0
    while i < len(s):
        a, b = START.search(s, i), PARSE.search(s, i)
        m = min((x for x in (a, b) if x), key=lambda x: x.start(), default=None)
        if not m:
            break
        at = m.end()
        try:
            if m is b:
                text, end = r.string(at)
                v = json.loads(text)
            else:
                v, end = r.value(at)
                while isinstance(v, dict) and not any(isinstance(x, (dict, list, str)) for x in v.values()):
                    raise NotData("empty")
        except (NotData, ValueError, RecursionError, IndexError):
            i = at + 1
            continue
        if _worth(v):
            out.append(v)
        i = max(end, at + 1)
    return out
