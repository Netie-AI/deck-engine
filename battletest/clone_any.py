"""Any file as the format, end to end through the front page's own code, with the model that is set up. Invented data.

python -m battletest.clone_any OUT [name ...]   writes OUT/<name>/ (sample, result, pages) and OUT/table.json"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from battletest import odd_samples as O
from deck_engine import pdfread
from deck_engine.studio import same
from deck_engine.studio.cases import formats
from deck_engine.studio.work import desk

ROOT = Path(__file__).parents[1]
SHOP = """示例明日科技有限公司要买一批会议设备。联系人陈示例，电话 6000 0000。
报价日期 2026-12-24，报价有效 14 天。
无线投屏器 ScreenGo 2，数量 6，单价 850 元。
会议摄像头 CamView 4K，数量 3，单价 2,480 元。
桌面麦克风 MicPod，数量 12，单价 365.5 元。
移动白板 BoardRoll 120cm，数量 2，单价 1,190 元。
挂墙支架 WallFix，数量 6，单价 95 元。
付款：签约付 40%，到货验收后付 60%。价格含税，含市内运费。"""
STAFF = """12 月人员：交付部 18 人，比上月多 2 人；研发部 31 人，少 1 人；测试部 9 人，没有变化；行政部 5 人，多 1 人。
设备：叉车 F2 正常，吴示例负责，12 月 3 日换过轮胎；空压机 K1 维修中，郑示例负责，等密封圈到货；冷库 C4 停用，吴示例负责，1 月拆除。"""
DEAL = """采购方：示例明日科技有限公司。供货方：示例远帆设备有限公司。合同编号 EX-2026-118。
供货方提供冷却水泵 4 台，型号 P-300，单价 8,600 元，技术要求看附件二。
2027 年 2 月 10 日前送到示例园区 3 号楼。
签约后 7 个工作日内付 30%，验收合格后 15 个工作日内付 70%。
逾期一天按合同总额的 0.2% 付违约金。"""
CLEAN = """咖啡机每天下班后要清洁，防止奶垢堵住出水口，食堂的人负责。
要用：清洁片 1 片，软毛刷 1 把，干布 2 块。
先关机拔电，等 10 分钟凉下来。再把滴水盘和奶管拆下来冲洗。放 1 片清洁片，按清洗键，跑 3 分钟。最后用干布擦干，装回去。
机器还热的时候不能拆奶管，会烫伤。
做完在咖啡机旁边的清洁表上签名，写时间。"""
CV = """Lim Example, lim.example@example.com, 6000 1111, Singapore.
Site engineer at Example Harbour Power since March 2023: runs the maintenance of 24 pumps, cut unplanned stops from 11 to 4 a year, trained 6 technicians.
Before that technician at Example Marine Works, 2019 to 2023: serviced 60 valves a year.
Bachelor of Mechanical Engineering, Example University, 2015 to 2019.
Skills: pump alignment, vibration analysis, permit to work, Excel."""


def pdf(name: str) -> bytes:
    return formats.convert(name, O.ALL[name](), ".pdf")


def slides() -> bytes:
    from deck_engine import engine
    spec = json.loads((ROOT / "examples" / "hw-business-review.json").read_text("utf-8"))
    spec["slides"] = spec["slides"][:7]
    return next(v for k, v in engine.render(spec, formats=("pdf",))["files"].items() if k.endswith(".pdf"))


def shot(name: str) -> bytes:
    with pdfread.open_pdf(pdf(name)) as d:
        from PIL import Image, ImageChops
        import io
        im = Image.open(io.BytesIO(pdfread.render_png(d[0], width=1700))).convert("RGB")
        box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
        im = im.crop((max(0, box[0] - 20), max(0, box[1] - 20), box[2] + 20, box[3] + 20))
        o = io.BytesIO()
        im.save(o, "PNG")
        return o.getvalue()


NOTE = "# 旧设备周报\n\n**负责人：** 旧人甲\n\n## 一、本周完成\n\n- 旧泵换了密封圈\n- 旧阀门做了测试\n\n## 二、数据\n\n| 设备 | 状态 | 次数 |\n|---|---|---|\n| 旧泵 | 正常 | 3 |\n\n## 三、下周计划\n\n- 检查旧仓库\n".encode()
CASES = {  # name: (sample file, its bytes, papers, what is typed, must stand in the result, must not)
    "quote": ("quotation.xlsx", lambda: O.ALL["quotation.xlsx"](), {"询价.txt": SHOP}, "照着报价单的格式，给示例明日科技做一份新报价单", ["ScreenGo 2", "BoardRoll", "WallFix", "365.5"], ["旧"]),
    "tables": ("two_tables.xlsx", lambda: O.ALL["two_tables.xlsx"](), {"12月情况.txt": STAFF}, "照着这个表的格式做 12 月的", ["交付部", "31", "空压机", "冷库"], ["旧"]),
    "form": ("form_only.xlsx", lambda: O.ALL["form_only.xlsx"](), {}, "照着这个申请表的格式写一份：我叫林示例，培训部，要借 2 台投影仪，2026-12-28 借，2026-12-30 还，新员工培训用", ["林示例", "投影仪", "培训部"], ["旧"]),
    "contract": ("contract.docx", lambda: O.ALL["contract.docx"](), {"采购要点.txt": DEAL}, "照着这份合同的格式写一份新的采购合同", ["EX-2026-118", "P-300", "8,600", "0.2%", "违约"], ["旧", "OLD"]),
    "sop": ("sop.docx", lambda: O.ALL["sop.docx"](), {"咖啡机.txt": CLEAN}, "照着这份指导书的格式写咖啡机清洁指导书", ["清洁片", "奶管", "10 分钟"], ["旧"]),
    "letter": ("letter.docx", lambda: O.ALL["letter.docx"](), {}, "Write a new letter in the same format as this: to Ms Tan Example, order NEW-314, the training room moves to level 5 on 11 January 2027, the start time 9 am stays, signed by Lim Example, Example Training Pte Ltd", ["Tan Example", "NEW-314", "level 5", "Lim Example"], ["Old", "OLD"]),
    "contract-pdf": ("contract.pdf", lambda: pdf("contract.docx"), {"采购要点.txt": DEAL}, "照着这个 PDF 的格式写一份新的采购合同", ["EX-2026-118", "P-300", "8,600", "0.2%"], ["旧", "OLD"]),
    "resume-pdf": ("resume.pdf", lambda: pdf("resume.docx"), {"about.txt": CV}, "Make my CV in the same format as this PDF", ["Lim Example", "24 pumps", "Example Marine Works"], ["Old", "旧"]),
    "quote-shot": ("报价单截图.png", lambda: shot("quotation.xlsx"), {"询价.txt": SHOP}, "照着这张截图的格式做一份新的报价表格", ["ScreenGo 2", "BoardRoll", "WallFix"], ["旧"]),
    "note-md": ("旧周报.md", lambda: NOTE, {"12月情况.txt": STAFF}, "照着这个旧周报的格式写一份 12 月的", ["交付部", "空压机"], ["旧"]),
    "slides-web": ("旧汇报.pdf", slides, {}, "照着这个 PDF 的格式做一份胶片，讲锂电池储能电站的消防安全：常见风险、国际标准（NFPA 855、UL 9540A）、预防措施，上网查资料", ["9540A", "855"], ["三个转变", "铁三角"]),
}


def words(ext: str, blob: bytes) -> str:
    import io
    if ext == "xlsx":
        import openpyxl
        return "\n".join(str(c.value) for ws in openpyxl.load_workbook(io.BytesIO(blob)).worksheets for r in ws.iter_rows() for c in r if c.value is not None)
    if ext == "docx":
        import re
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(blob))
        return "\n".join(re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", z.read(n).decode())) for n in z.namelist() if re.match(r"word/(document|header|footer)\d*\.xml", n))
    from pptx import Presentation
    out = []
    for s in Presentation(io.BytesIO(blob)).slides:
        for x in s.shapes:
            out += [x.text_frame.text] if x.has_text_frame else [c.text for r in x.table.rows for c in r.cells] if getattr(x, "has_table", False) and x.has_table else []
    return "\n".join(out)


def one(name: str, out: Path) -> dict:
    file, blob, papers, typed, must, never = CASES[name]
    store, d, t0 = Path(tempfile.mkdtemp()), out / name, time.time()
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    log: list[str] = []
    try:
        pid = same.new_project(store, name, "")["id"]
        b = blob()
        (d / f"sample{Path(file).suffix}").write_bytes(b)
        for n, x in {file: b, **{k: v.encode() for k, v in papers.items()}}.items():
            f = store / "up"
            f.write_bytes(x)
            same.add_file(store, pid, n, f)
        cid = desk.new_chat(store, pid)
        cid = cid["id"] if isinstance(cid, dict) else cid
        ids = [f["id"] for f in same.view(store, pid)["files"]]
        m = desk.send(store, pid, cid, typed, ids, log.append)
        plan = m["brief"]
        r = desk.go(store, pid, cid, m["id"], {}, log.append)
        rd = store / "same" / "projects" / pid / "runs" / r["run"]
        run = json.loads((rd / "run.json").read_text("utf-8"))
        for f in rd.iterdir():
            if f.suffix in (".jpg", ".md") or f.stem == "out":
                shutil.copyfile(f, d / f.name)
        for f in (store / "same" / "samples").glob("*/sample.*x"):
            shutil.copyfile(f, d / f"rebuilt{f.suffix}")
        t = words(run["ext"], (d / f"out.{run['ext']}").read_bytes())
        flat = t.replace(" ", "")
        R = run["report"]
        row = {"name": name, "ext": run["ext"], "way": plan["way"], "seconds": round(time.time() - t0), "missing": [w for w in must if w.replace(" ", "") not in flat], "old": [w for w in never if w in t], "ok": R.get("ok"), "like": R.get("like"),
               **{k: R[k] for k in ("rebuilt", "left", "kept", "loose", "open", "dropped", "asks", "web") if R.get(k)}}
    except Exception as e:
        row = {"name": name, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:], "seconds": round(time.time() - t0)}
    row["log"] = log[-30:]
    (d / "row.json").write_text(json.dumps(row, ensure_ascii=False, indent=1), "utf-8")
    print(name, row.get("error") or f"{row['ext']} {row['seconds']}s missing={row['missing']} old={row['old']} like={row['like']} ok={row['ok']}", flush=True)
    return row


if __name__ == "__main__":
    out = Path(sys.argv[1])
    names = sys.argv[2:] or list(CASES)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda n: one(n, out), names))
    (out / "table.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
