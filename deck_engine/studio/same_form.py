"""What kind of file a sample is, and which language to write.

The sample's page shape owns the rebuild form. The request's kind is a tie-breaker
when the sample is mixed or unnamed. Language comes from the content files; the
request only wins when it names a language.
"""
from __future__ import annotations

import re
from typing import Literal

Form = Literal["deck", "doc", "sheet"]
FORMS = ("deck", "doc", "sheet")
Lang = Literal["zh", "en"]

NAMED = (
    (re.compile(r"(in\s+)?english|英文|英语", re.I), "en"),
    (re.compile(r"(in\s+)?chinese|中文|汉语|普通话", re.I), "zh"),
)


def form_of(sizes: list[tuple[float, float]], want: str = "", *, tables: bool = False) -> Form:
    """Sample page shape first. `want` only when the sample is mixed or empty."""
    want = want if want in FORMS else ""
    if want == "sheet" and tables:
        return "sheet"
    if not sizes:
        return want or "doc"
    n = len(sizes)
    wide = sum(w > h * 1.2 for w, h in sizes)
    tall = sum(h > w * 1.2 for w, h in sizes)
    if wide > n / 2:
        return "deck"
    if tall > n / 2:
        return "doc"
    return want or ("deck" if wide >= tall else "doc")


def named_lang(request: str) -> Lang | None:
    t = request or ""
    for rx, lang in NAMED:
        if rx.search(t):
            return lang  # type: ignore[return-value]
    return None


def lang_of(texts: str, request: str = "") -> Lang:
    """Content file first. Request only when the files do not decide and it names a language."""
    blob = texts or ""
    cjk = len(re.findall(r"[\u3400-\u9fff]", blob))
    if cjk > 5:
        return "zh"
    named = named_lang(request)
    if named:
        return named
    latin = len(re.findall(r"[A-Za-z]{3,}", blob))
    if latin >= 4:
        return "en"
    latin_req = len(re.findall(r"[A-Za-z]{3,}", request or ""))
    return "en" if latin_req >= 4 else "zh"
