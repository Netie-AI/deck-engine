"""The pictures of the playbook page: the first pages of every finished file, drawn now from the same data, and small copies of the
marked pictures (docs/guide/pics).    python docs/guide/play_pics.py     run it after studio_shots.py, media_shots.py or a change to a golden.json"""
import io
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "deck_engine/studio/work/playbook/pics"
GUIDE = ROOT / "docs/guide/pics"


def save(im, name, w=760):
    im = im.convert("RGB")
    im.thumbnail((w, 2000))
    im.save(OUT / name, quality=80, optimize=True)
    print(name, im.size, (OUT / name).stat().st_size)


def grid(ims, cols, w, gap=14):
    h = max(int(w * i.height / i.width) for i in ims)
    rows = (len(ims) + cols - 1) // cols
    s = Image.new("RGB", (cols * w + (cols + 1) * gap, rows * h + (rows + 1) * gap), "#8b8f94")
    for k, i in enumerate(ims):
        s.paste(i.convert("RGB").resize((w, h)), (gap + (k % cols) * (w + gap), gap + (k // cols) * (h + gap)))
    return s


def main():
    from deck_engine import engine
    from deck_engine.studio.work import playbook as PB
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.jpg"):
        f.unlink()
    for c in PB.cases()["cases"]:
        f, pic = PB.spec_of(c), c.get("pic") or ""
        if f and not pic:
            s = json.loads(f.read_text("utf-8"))
            got = engine.render(s, formats=("png",), base_dir=f.parent)["files"]
            ims = [Image.open(io.BytesIO(got[x])) for x in sorted(got) if x.startswith(("slides/", "pages/"))][:4]
            save(grid(ims, 2, 760) if s["kind"] == "deck" else grid(ims, 4, 420).crop((0, 0, 4 * 420 + 70, 970)), c["id"] + ".jpg", 900)
        elif pic and not pic.startswith("/"):
            for lang in ("zh", "en") if "LANG" in pic else ("",):
                n = pic.replace("LANG", lang)
                save(Image.open(GUIDE / n), n.replace("/", "-"))


if __name__ == "__main__":
    main()
