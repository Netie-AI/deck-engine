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


def log():
    """The daily log before and after: the commands of the case, run as they are written there."""
    import subprocess
    import tempfile
    d, py = ROOT / "deck_engine/studio/work/playbook/files/x-log", [sys.executable, "-m", "app_studio", "logbook"]
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "新日报.xlsx"
        subprocess.run([*py, "fill", str(d / "我的日报.xlsx"), str(d / "今天.json"), "-o", str(out)], cwd=ROOT, check=True, capture_output=True)
        import openpyxl
        wb = openpyxl.load_workbook(out)
        for n in wb.sheetnames:
            ws = wb[n]
            ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
            ws.sheet_properties.pageSetUpPr = openpyxl.worksheet.properties.PageSetupProperties(fitToPage=True)
        wb.save(out)
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", t, str(out)], check=True, capture_output=True)
        subprocess.run(["pdftoppm", "-r", "110", "-png", str(Path(t) / "新日报.pdf"), str(Path(t) / "p")], check=True)
        from PIL import ImageChops
        ims = []
        for f in sorted(Path(t).glob("p*.png")):
            im = Image.open(f).convert("RGB")
            box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
            ims.append(im.crop((box[0] - 8, box[1] - 8, box[2] + 8, box[3] + 8)))
        w = max(i.width for i in ims)
        s = Image.new("RGB", (w + 28, sum(i.height for i in ims) + 14 * (len(ims) + 1)), "#8b8f94")
        y = 14
        for i in ims:
            s.paste(i, (14, y))
            y += i.height + 14
        save(s, "log.jpg", 900)


def main():
    from deck_engine import engine
    from deck_engine.studio.work import playbook as PB
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.jpg"):
        f.unlink()
    for c in PB.cases()["cases"]:
        f, pic = PB.spec_of(c), c.get("pic") or ""
        if pic == "log.jpg":
            log()
            continue
        if f and not pic:
            s = json.loads(f.read_text("utf-8"))
            got = engine.render(s, formats=("png",), base_dir=f.parent)["files"]
            ims = [Image.open(io.BytesIO(got[x])) for x in sorted(got) if x.startswith(("slides/", "pages/"))]
            if s["kind"] == "deck":                       # the cover, then pages with something on them
                ims = [ims[0]] + [im for im, x in zip(ims[1:], s["slides"][1:]) if x.get("blocks")]
            ims = ims[:4]
            save(grid(ims, 2, 760) if s["kind"] == "deck" else grid(ims, len(ims), 420), c["id"] + ".jpg", 900)
        elif pic and not pic.startswith("/"):
            for lang in ("zh", "en") if "LANG" in pic else ("",):
                n = pic.replace("LANG", lang)
                save(Image.open(GUIDE / n), n.replace("/", "-"))


if __name__ == "__main__":
    main()
