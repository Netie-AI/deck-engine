"""The playbook: every example with its exact words, papers and finished file. cases.json is the one source of the page
(/#/play), of the document (docs/guide/playbook.py) and of this pack, so none of them can say something else."""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DEMOS = HERE.parent / "demos"
NAME = re.compile(r"\[\[(.+?)\]\]")


def cases() -> dict:
    return json.loads((HERE / "cases.json").read_text("utf-8"))


def papers(c: dict) -> list[Path]:
    """The invented papers of a case: those of its example on the front page, or its own under files/."""
    d = HERE / "files" / c["do"]["files"] if c["do"].get("files") else DEMOS / str(c["do"].get("demo")) / "files"
    return sorted(f for f in d.glob("*") if f.is_file())


def spec_of(c: dict) -> Path | None:
    """The finished pages of a case as data: the same file gives the same deck on every computer."""
    f = ROOT / c["do"]["spec"] if c["do"].get("spec") else DEMOS / str(c["do"].get("demo")) / "golden.json"
    return f if f.is_file() else None


def words(c: dict, lang: str) -> str:
    x, zh = c[lang], lang == "zh"
    q = lambda t: NAME.sub(r"「\1」" if zh else r'"\1"', t)                       # noqa: E731
    out = [f"## {x['title']}", "", x["use"], ""]
    if x["say"]:
        out += ["**要打的话**" if zh else "**What to type**", "", "```", x["say"], "```", ""]
    out += [f"{i}. {q(s)}" for i, s in enumerate(x["steps"], 1)]
    if x["then"]:
        out += ["", ("接着可以说：" if zh else "Then say: ") + ("；" if zh else "; ").join(f"「{t}」" if zh else f'"{t}"' for t in x["then"])]
    return "\n".join(out) + "\n"


def pack() -> bytes:
    """Everything needed to make each example again: papers, words, finished pages."""
    got, b = cases(), io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        put = lambda name, data: z.writestr(zipfile.ZipInfo(name, (2026, 12, 23, 9, 0, 0)), data, zipfile.ZIP_DEFLATED)    # noqa: E731
        put("README.md", "# 示例包\n\n每个文件夹是一个例子：资料、要打的话、做好的页面（finished.json）。公司、人和数字都是编的。\n\n"
            "做一样的东西有两种办法：\n\n1. 照着打字：把资料拖进首页，打同一句话。模型写的字每次会有一点不同，结构和数字一样。\n"
            "2. 要一模一样：在「示例和教程」页按「看成品」，或运行 `python -m deck_engine render finished.json -o out`。\n\n"
            "# Example pack\n\nEach folder is one example: the papers, the words to type, the finished pages (finished.json). Every company, person and figure is invented.\n\n"
            "Two ways to get the same result:\n\n1. Type it: drop the papers on the front page and type the line. A model's wording differs a little each time; structure and figures stay.\n"
            "2. Exactly the same: press \"See it finished\" on the page \"Examples and guide\", or run `python -m deck_engine render finished.json -o out`.\n")
        for lang, name in (("zh", "全部提示词.md"), ("en", "All prompts.md")):
            put(name, "\n".join(words(c, lang) for c in got["cases"]))
        for n, c in enumerate(got["cases"], 1):
            d = f"{n:02d} {re.sub(r'[^\w\u4e00-\u9fff ().-]', ' ', c['zh']['title']).strip()}"
            put(f"{d}/怎么做 How.md", words(c, "zh") + "\n---\n\n" + words(c, "en"))
            for f in papers(c):
                put(f"{d}/资料/{f.name}", f.read_bytes())
            if s := spec_of(c):
                put(f"{d}/finished.json", s.read_bytes())
    return b.getvalue()
