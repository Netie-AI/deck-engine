"""An English front page never answers in Chinese: every sentence its server writes has a line in static/say.js."""
import ast
import json
import re
from pathlib import Path

STUDIO = Path(__file__).parents[1] / "deck_engine" / "studio"
SRC = (STUDIO / "static" / "say.js").read_text(encoding="utf-8")
SAY = json.loads("[" + SRC.split("window.dsSay = [", 1)[1].rsplit("];", 1)[0] + "]")
CJK = re.compile(r"[\u3400-\u9fff]")
SPEAKS = {"log", "Err", "SameError", "AnyError", "ValueError", "HTTPException", "_say", "_tell", "update"}      # the calls whose words reach a person


def tell(t: str) -> str:
    for pat, en in SAY:
        t = re.sub(pat, re.sub(r"\$(\d)", r"\\\1", en), t)
    return t


def _flat(n) -> list[str]:
    """Every wording an expression can have; a hole in an f-string is filled with a number."""
    if isinstance(n, ast.Constant):
        return [n.value] if isinstance(n.value, str) else []
    if isinstance(n, ast.JoinedStr):
        out = [""]
        for v in n.values:
            opts = (_flat(v.value) or ["7"]) if isinstance(v, ast.FormattedValue) else [v.value]
            out = [a + b for a in out for b in opts]
        return out
    if isinstance(n, ast.IfExp):
        if "zh" in ast.dump(n.test):                       # the server already speaks both here
            return []
        return _flat(n.body) + _flat(n.orelse)
    if isinstance(n, ast.BinOp):
        return [a + b for a in _flat(n.left) or [""] for b in _flat(n.right) or [""]]
    if isinstance(n, ast.Dict):
        return [s for v in n.values for s in _flat(v)]
    if isinstance(n, ast.BoolOp):
        return [s for v in n.values for s in _flat(v)]
    return []


def spoken() -> dict[str, str]:
    got = {}
    for f in [*sorted((STUDIO / "work").glob("*.py")), STUDIO / "same.py", STUDIO / "any_sample.py", STUDIO / "look_up.py"]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in SPEAKS:
                args = [*n.args, *(k.value for k in n.keywords if k.arg in ("text", "error"))]
            elif isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SAID":
                args = [n.value]
            else:
                continue
            for s in (s for a in args for s in _flat(a) if CJK.search(s)):
                got[s] = f"{f.name}:{n.lineno}"
    return got


def test_every_sentence_of_the_server_has_english():
    said = spoken()
    assert len(said) > 40                                   # the reader still finds them
    left = {f"{at} {s}": tell(s) for s, at in said.items() if CJK.search(tell(s)) and s not in ("新对话", "新项目")}
    assert not left, left


def test_what_a_result_says_is_english_in_every_case():
    from deck_engine.studio.work.desk import _done
    cases = [{"ext": e, "previews": 3, "seconds": 9, "report": {"ok": ok, "pages": 12, "sheets": [1, 2], "drawn": dr, **pr}}
             for e in ("pptx", "docx", "xlsx", "app", "png", "mp4") for ok in (True, False) for dr in (True, False) for pr in ({}, {"proved": 4, "formulas": 5})]
    cases += [{"ext": "mp4", "kind": "film", "previews": 3, "seconds": 90, "report": {"ok": ok, "shots": 3, "seconds": 12}} for ok in (True, False)]
    cases += [{"ext": "pptx", "previews": 3, "seconds": 9, "report": {"ok": True, "pages": 12, "designs": 3}}]
    for c in cases:
        assert not CJK.search(tell(_done(c))), (c, tell(_done(c)))


def test_the_check_can_fail():
    assert [len(p) for p, _ in SAY] == sorted((len(p) for p, _ in SAY), reverse=True)      # a short line first would break a long one
    assert CJK.search(tell("今天天气不错"))


def test_the_page_uses_the_table():
    page, js = ((STUDIO / "static" / n).read_text(encoding="utf-8") for n in ("work.html", "work.js"))
    assert page.index("/static/say.js") < page.index("/static/work.js")
    assert "window.dsSay" in js and "tell(m.text)" in js and "tell(err.error)" in js
