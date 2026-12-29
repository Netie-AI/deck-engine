"""Pictures of what a finished deck can do: one deck in four designs, a page that grows with its data, a product catalog.
    python docs/guide/deck_pics.py     -> docs/guide/pics/play/styles.jpg, grow.jpg, catalog.jpg; then run play_pics.py
Everything is drawn now from the invented examples in the repo; no model is asked."""
import io
import json
import re
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(HERE)]
from play_pics import grid  # noqa: E402

OUT = HERE / "pics" / "play"


def styles():
    """The staffing deck of the examples in four designs of one seed. The words and figures are the same objects."""
    from deck_engine.studio import suite as SU
    s = json.loads((ROOT / "deck_engine/studio/work/demos/a-analysis/golden.json").read_text("utf-8"))
    head = s["slides"][0]

    def build(style):
        own = SU.cover(style, {"title": head["title"], "subtitle": head.get("subtitle") or ""}, "zh", 2)
        first = own or {**head, **({"variant": {"cover": style["cover"]}} if style.get("cover") in ("split", "wash") else {})}
        return {**s, "style": {"density": "dense", "variety": True, "seed": 2, **{k: v for k, v in style.items() if k not in ("cover", "suite")}}, "slides": [first, *s["slides"][1:]]}
    got = SU.offers(build, SU.draw(8, 4, "人力分析 汇报"), 4)
    assert len(got) == 4 and not any(x["fails"] for x in got), [x["zh"] for x in got]
    return grid([Image.open(io.BytesIO(b)) for x in got for b in x["shots"][:3]], 3, 620)


STEPS = [("登记", ("填变更单，写清影响", "附回退办法", "指定复核人")), ("评审", ("两位工程师看影响范围", "回退步骤逐条过", "没有备份不通过")), ("排期", ("只放在周二、周四晚上", "避开月底结账", "提前两天通知")),
         ("演练", ("先在测试环境走一遍", "记下每步用时", "回退也走一遍")), ("执行", ("一人做，一人核对", "超时就回退", "每步截图")), ("复盘", ("三天内写下学到什么", "更新操作卡", "未完成的列责任人"))]


def grow():
    """A page drawn for five steps gets six: the path and the cards under it both become six, and the page is measured again."""
    from deck_engine import engine
    from deck_engine.studio import fit

    def words(sl, n):
        for (t, x), step, card in zip(STEPS[:n], next(v for v in sl["blocks"][0].values() if isinstance(v, list)), sl["blocks"][1]["items"], strict=True):
            step["label"], card["title"], card["text"] = t, t, x[0]
            card["points"] = list(x[1:])
        return sl
    slide = {"layout": "stack", "title": "变更照这几步走，回退办法先写好", "message": "没有回退办法的变更不排期", "source": "变更管理办法 V2.3，虚构示例",
             "blocks": [{"type": "diagram", "diagram": "stairs", "stages": [{"label": "", "text": ""} for _ in range(5)]}, {"type": "cards", "cols": 5, "items": [{"title": "", "text": "", "points": []} for _ in range(5)]}]}
    f = {"id": "steps", "needs": {"process": 5}, "style": {"pack": "hw-report", "density": "dense"}, "slide": words(slide, 5)}
    more = fit.fit(f, {"process": 6}, 1)
    assert "short" not in more, more["short"]
    page = lambda sl: Image.open(io.BytesIO(engine.preview({"kind": "deck", "meta": {"title": "x", "lang": "zh"}, "style": f["style"], "slides": [sl]}, shots=[0], width=1200)["images"][0]))      # noqa: E731
    return grid([page(f["slide"]), page(words(more["slide"], 6))], 2, 900)


def catalog():
    """Pages of the example product catalog, laid out by rules."""
    from doc_studio.catalog import EXAMPLES, render
    got = render(json.loads((Path(EXAMPLES) / "northline-instruments.json").read_text("utf-8")), formats=("png",))["files"]
    return grid([Image.open(io.BytesIO(got[k])) for k in sorted(got) if re.search(r"\d\.png$", k)][:4], 4, 460)


if __name__ == "__main__":
    for f in (styles, grow, catalog):
        if sys.argv[1:] and f.__name__ not in sys.argv[1:]:
            continue
        im = f()
        im.save(OUT / f"{f.__name__}.jpg", quality=84, optimize=True)
        print(f.__name__, im.size)
