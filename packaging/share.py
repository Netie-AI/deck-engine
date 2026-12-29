"""Every demo and every guide in one folder, Chinese and English, made now from what is in the repo.

    python packaging/share.py -o out/Deck-Studio-Share [--only a-analysis,w-annual] [--zip]

index.html opens in any browser without a network: each example with its picture, the line to type, its papers and its finished
files. The one source is playbook/cases.json, so the folder, the page "Examples and guide" and the guide say the same.
A finished file that fails governance stops the run: a demo with a fault teaches the fault. All companies and figures are invented."""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]
# examples of the engine that are not a case of their own: (file, Chinese, English)
MORE = [("examples/before-after.json", "一页对比：改之前和改之后", "Before and after on one page"), ("examples/retail-board.json", "经营会胶片（英文）", "Board review"),
        ("examples/portfolio-matrix.json", "业务组合分析（英文）", "Portfolio review"), ("examples/hw-digital-transformation.json", "方案汇报：分层架构", "Solution proposal with layers"),
        ("examples/hw-five-level-review.json", "五级复盘", "A review in five levels"), ("examples/hc-review-zh.json", "人力复盘", "Staffing review"),
        ("examples/hw-vivid-showcase.json", "彩色一点的汇报风格", "The more colourful report look"), ("examples/panorama-library-zh.json", "一页全景图", "The whole picture on one page"),
        ("examples/doc-memo.json", "备忘录（Word）", "A memo in Word")]


def ratio(f: Path) -> float:
    from PIL import Image
    w, h = Image.open(f).size
    return w / h


def render(spec: Path, out: Path, name: str) -> list[Path]:
    from deck_engine import engine
    s = json.loads(spec.read_text("utf-8"))
    kinds = ("pptx", "pdf") if s.get("kind", "deck") == "deck" else ("docx", "pdf")
    got = engine.render(s, formats=kinds, base_dir=spec.parent)
    if got["report"]["fails"]:
        raise SystemExit(f"{spec.name}: {got['report']['fails']} fails, not shared")
    files = []
    for k, v in got["files"].items():
        if Path(k).suffix[1:] in kinds:
            files.append(out / f"{name}{Path(k).suffix}")
            files[-1].write_bytes(v)
    return files


def cover(spec: Path, f: Path) -> None:
    """The first three pages with something on them, side by side: what a person sees before the click."""
    import io

    from PIL import Image

    from deck_engine import engine
    s = json.loads(spec.read_text("utf-8"))
    got = engine.render(s, formats=("png",), base_dir=spec.parent)["files"]
    ims = [Image.open(io.BytesIO(got[k])).convert("RGB") for k in sorted(got) if k.startswith(("slides/", "pages/"))][:4]
    w = 440 if s.get("kind", "deck") == "deck" else 220
    ims = [i.resize((w, round(w * i.height / i.width))) for i in ims]
    cols = 2 if s.get("kind", "deck") == "deck" else len(ims)
    rows = -(-len(ims) // cols)
    sheet = Image.new("RGB", (cols * w + (cols + 1) * 8, rows * ims[0].height + (rows + 1) * 8), "#8b8f94")
    for n, i in enumerate(ims):
        sheet.paste(i, (8 + n % cols * (w + 8), 8 + n // cols * (ims[0].height + 8)))
    sheet.save(f, quality=82, optimize=True)


def designs(out: Path) -> list[Path]:
    """The staffing deck in four designs: the same words and figures."""
    from deck_engine import engine
    from deck_engine.studio import suite as SU
    s = json.loads((ROOT / "deck_engine/studio/work/demos/a-analysis/golden.json").read_text("utf-8"))
    head, files = s["slides"][0], []
    for x in SU.draw(8, 4, "人力分析 汇报"):
        own = SU.cover(x["style"], {"title": head["title"], "subtitle": head.get("subtitle") or ""}, "zh", 2)
        spec = {**s, "style": {"density": "dense", "variety": True, "seed": 2, **{k: v for k, v in x["style"].items() if k not in ("cover", "suite")}}, "slides": [own or head, *s["slides"][1:]]}
        spec, rep, _ = SU.govern(spec)
        if rep["fails"]:
            continue
        files.append(out / f"风格{len(files) + 1} {x['zh'].replace(' · ', ' ')}.pptx")
        files[-1].write_bytes(engine.render(spec, formats=("pptx",))["files"]["deck.pptx"])
        if len(files) == 4:
            return files
    raise SystemExit("fewer than four designs hold")


def book(out: Path) -> list[Path]:
    """The workbook example with its dashboard, proved against its SQL while it is built."""
    import subprocess
    tmp = out / "_demo"
    subprocess.run([sys.executable, "-m", "doc_studio.workbook", "demo", "-o", str(tmp)], cwd=ROOT, check=True, capture_output=True)
    files = []
    for f in sorted([*tmp.rglob("*.xlsx"), *tmp.rglob("*.html")]):
        t = out / f"{f.parent.name if f.parent != tmp else 'demo'} {f.name}"
        shutil.move(str(f), t)
        files.append(t)
    shutil.rmtree(tmp)
    return files


def poster(out: Path) -> list[Path]:
    """The poster example, set by rules: no picture model is asked."""
    import subprocess
    brief = json.loads((ROOT / "deck_engine/studio/work/demos/h-poster/demo.json").read_text("utf-8"))["say"].split("「", 1)[1].replace("」", "", 1)
    f = out / "brief.txt"
    f.write_text(brief, "utf-8")
    tmp = out / "_poster"
    r = subprocess.run([sys.executable, "-m", "media_engine", "poster", str(f), "-o", str(tmp)], cwd=ROOT, capture_output=True, text=True)
    f.unlink()
    files = [out / f"海报{x.suffix}" for x in sorted(tmp.rglob("*")) if x.suffix in (".png", ".pdf", ".pptx")] if tmp.is_dir() else []
    if r.returncode or not files:
        raise SystemExit(f"poster: {r.stdout[-400:]} {r.stderr[-400:]}")
    for x in sorted(tmp.rglob("*")):
        if x.suffix in (".png", ".pdf", ".pptx"):
            shutil.move(str(x), out / f"海报{x.suffix}")
    shutil.rmtree(tmp)
    return sorted(set(files))


def catalog(out: Path) -> list[Path]:
    from doc_studio.catalog import EXAMPLES
    from doc_studio.catalog import render as make
    f = out / "Northline 产品目录.pdf"
    f.write_bytes(make(json.loads((Path(EXAMPLES) / "northline-instruments.json").read_text("utf-8")), formats=("pdf",))["files"]["catalog.pdf"])
    return [f]


CSS = """body{margin:0;background:#F6F5F1;color:#1d1b16;font:16px/1.6 "Microsoft YaHei","Noto Sans SC",Inter,"Segoe UI",sans-serif}main{max-width:1180px;margin:0 auto;padding:40px 20px 80px}
h1{font-size:34px;line-height:1.25;margin:0 0 8px}h2{font-size:23px;margin:44px 0 14px}p{margin:0 0 10px}.top{display:flex;gap:12px;align-items:start;justify-content:space-between;flex-wrap:wrap}
.lead{color:#5d594f;max-width:760px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(340px,100%),1fr));gap:18px}.card{background:#fff;border:1px solid #e2dfd5;border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.card img{width:100%;height:200px;object-fit:cover;object-position:top;background:#8b8f94;display:block}.card img.w{object-fit:contain}.in{padding:16px 18px;display:flex;flex-direction:column;gap:8px;flex:1}.in b{font-size:18px;line-height:1.35}.use{color:#5d594f;font-size:14.5px}
.say{background:#F6F5F1;border-left:3px solid #B4432B;padding:8px 12px;font-size:14.5px;border-radius:0 8px 8px 0}ol{margin:0;padding-left:20px;font-size:14.5px}.files{margin-top:auto;display:flex;flex-wrap:wrap;gap:6px 8px;padding-top:6px}
a.f{font-size:13.5px;padding:5px 10px;border:1px solid #d8d3c6;border-radius:8px;color:#1d1b16;text-decoration:none;overflow-wrap:anywhere}a.f:hover,a.f:focus-visible{border-color:#B4432B;color:#B4432B}a.f.g{background:#1d1b16;color:#fff;font-size:15px;padding:9px 16px}
button{font:inherit;padding:8px 16px;border-radius:8px;border:1px solid #1d1b16;background:#fff;cursor:pointer}body.en .zh,body:not(.en) .en{display:none}"""


def page(parts: list, rows: dict, more: list, guides: list) -> str:
    e = html.escape
    both = lambda zh, en, tag="span": f'<{tag} class="zh">{zh}</{tag}><{tag} class="en" lang="en">{en}</{tag}>'                    # noqa: E731
    link = lambda f, c="f": f'<a class="{c}" href="{e(f.as_posix())}">{e(f.name)}</a>'                                         # noqa: E731

    def card(r):
        c, x = r["case"], lambda k: r["case"][k]
        q = lambda t, zh: re.sub(r"\[\[(.+?)\]\]", r"「\1」" if zh else r'"\1"', re.sub(r" ?(\[\[.+?\]\]) ?", r"\1", e(t, quote=False)) if zh else e(t, quote=False))  # noqa: E731
        side = lambda k: (f'<b>{e(x(k)["title"])}</b><div class="use">{e(x(k)["use"])}</div>' + (f'<div class="say">{e(x(k)["say"])}</div>' if x(k)["say"] else "")                # noqa: E731
                          + (f'<ol>{"".join(f"<li>{q(s, k == chr(122) + chr(104))}</li>" for s in x(k)["steps"])}</ol>' if x(k).get("steps") else ""))
        wide = ' class="w"' if r.get("wide") else ""
        pic = f'<img{wide} loading="lazy" alt="" src="{e(r["pic"].as_posix())}">' if r.get("pic") else ""
        return f'<article class="card" id="{e(c["id"])}">{pic}<div class="in">{both(side("zh"), side("en"), "div")}<div class="files">{"".join(link(f) for f in r["files"])}</div></div></article>'
    body = "".join(f'<h2>{both(e(zh), e(en))}</h2><div class="grid">{"".join(card(r) for r in rows[p])}</div>' for p, zh, en in parts if rows.get(p))
    if more:
        body += f'<h2>{both("更多成品", "More finished files")}</h2><div class="grid">{"".join(card(r) for r in more)}</div>'
    return ("<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Deck Studio 示例和教程 / Examples and guide</title>"
            f"<style>{CSS}</style><main><div class=top><div>{both('<h1>Deck Studio 示例和教程</h1>', '<h1>Deck Studio: examples and guide</h1>', 'div')}"
            + both('<p class="lead">胶片、文档、表格、应用、海报，一处看全。每个例子都有：要打的话、资料、做好的文件。公司、人和数字都是编的。</p>',
                   '<p class="lead">Slides, documents, workbooks, apps and posters in one place. Each example has the line to type, its papers and the finished files. Every company, person and figure is invented.</p>', "div")
            + "</div><button onclick=\"document.body.classList.toggle('en')\">中文 / English</button></div>"
            f'<div class="files">{"".join(link(f, "f g") for f in guides)}</div>{body}</main>'
            "<script>if(!/^zh/i.test(navigator.language))document.body.classList.add('en')</script></html>")


def main(argv=None) -> int:
    from deck_engine.studio.work import playbook as PB
    ap = argparse.ArgumentParser(prog="share")
    ap.add_argument("-o", "--out", type=Path, default=ROOT / "out" / "Deck-Studio-Share")
    ap.add_argument("--only", default="", help="ids of cases, for a quick look")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args(argv)
    only = set(filter(None, a.only.split(",")))
    if a.out.exists():
        shutil.rmtree(a.out)
    (a.out / "pics").mkdir(parents=True)
    got, rows, more, done = PB.cases(), {}, [], {}
    special = {"s-designs": designs, "x-month": book, "w-catalog": catalog, "h-poster": poster}
    for c in got["cases"]:
        if only and c["id"] not in only:
            continue
        d, files = a.out / "files" / c["id"], []
        d.mkdir(parents=True)
        spec, title = PB.spec_of(c), c["zh"]["title"].split("：")[0].replace("/", " ")
        if c["id"] in special:
            files += special[c["id"]](d)
        elif spec and spec not in done:                       # two cases on one deck: the file is given once
            files += render(spec, d, title)
            done[spec] = files
        for f in PB.papers(c) if not (c["id"] in special or c["id"] in ("s-recipe", "s-words")) else []:
            t = d / "资料 papers" / f.name
            t.parent.mkdir(exist_ok=True)
            shutil.copy(f, t)
            files.append(t)
        p = (c.get("pic") or f"{c['id']}.jpg").replace("LANG", "zh")
        src = ROOT / "app_studio/static/ready" / Path(p).name if p.startswith("/app/") else PB.HERE / "pics" / p.replace("/", "-")
        pic = None
        if src.is_file():
            pic = Path("pics") / f"{c['id']}{src.suffix}"
            shutil.copy(src, a.out / pic)
        rows.setdefault(c["part"], []).append({"case": c, "files": [f.relative_to(a.out) for f in files], "pic": pic, "wide": bool(pic) and ratio(a.out / pic) > 2.4})
        print(c["id"], len(files), "files", flush=True)
    for n, (s, zh, en) in enumerate(MORE, 1) if not only else []:
        d, i = a.out / "files" / f"more-{n:02d}", f"more-{n:02d}"
        d.mkdir(parents=True)
        files = render(ROOT / s, d, zh.split("（")[0].replace("：", " "))
        cover(ROOT / s, a.out / "pics" / f"{i}.jpg")
        x = lambda t: {"title": t, "use": "", "say": "", "steps": []}                # noqa: E731
        more.append({"case": {"id": i, "zh": x(zh), "en": x(en)}, "files": [f.relative_to(a.out) for f in files], "pic": Path("pics") / f"{i}.jpg"})
        print(i, len(files), "files", flush=True)
    guides, short = [], a.out / "_guide"
    import subprocess
    subprocess.run([sys.executable, "docs/guide/build.py", "--out", str(short)], cwd=ROOT, check=True, capture_output=True)
    for src, name in (("Deck-Studio-Guide-zh.pdf", "使用指南（中文）.pdf"), ("Deck-Studio-Guide-en.pdf", "Short guide (English).pdf")):
        shutil.move(short / src, a.out / name)
        guides.append(Path(name))
    shutil.rmtree(short)
    for src, name in ((PB.HERE / "guide.pdf", "完整教程 Full guide 中英对照.pdf"), (ROOT / "media_engine/static/guide.pdf", "海报和视频教程 Media guide 中英对照.pdf")):
        shutil.copy(src, a.out / name)
        guides.append(Path(name))
    (a.out / "全部提示词 All prompts.md").write_text("\n".join(PB.words(c, k) for k in ("zh", "en") for c in got["cases"]), "utf-8")
    guides.append(Path("全部提示词 All prompts.md"))
    (a.out / "index.html").write_text(page(got["parts"], rows, more, guides), "utf-8")
    lost = [f for r in [*(x for v in rows.values() for x in v), *more] for f in r["files"] if not (a.out / f).is_file()]
    n = sum(f.is_file() for f in a.out.rglob("*"))
    if lost or n < 5:
        raise SystemExit(f"missing: {lost}")
    if a.zip:
        z = a.out.with_suffix(".zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            for x in sorted(a.out.rglob("*")):
                f.write(x, x.relative_to(a.out.parent))
        print(z, round(z.stat().st_size / 1e6, 1), "MB")
    print(json.dumps({"folder": str(a.out), "examples": sum(map(len, rows.values())) + len(more), "files": n, "mb": round(sum(f.stat().st_size for f in a.out.rglob("*") if f.is_file()) / 1e6, 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
