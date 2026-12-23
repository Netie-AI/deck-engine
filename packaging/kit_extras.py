"""What a colleague can look at without starting the program: every page design as a picture book, the labels of all designs as a workbook, the rules
of each kind of work as text, papers to try, and finished results. Made from the templates folder of the kit and the repo."""
from __future__ import annotations

import io
import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOMENT = {"training_concept": "培训、讲概念", "architecture": "架构", "business_insight": "业务洞察", "process_flow": "流程", "comparison": "对比", "spec_table": "规格表", "hardware_detail": "硬件细节", "kpi_dashboard": "指标看板",
          "action_plan": "行动计划", "capability_map": "能力地图", "market_trend": "市场趋势", "topology_network": "组网拓扑", "roadmap_timeline": "路标和时间线", "risk_issue": "风险和问题", "cost_commercial": "成本和商务",
          "exec_summary": "摘要", "status_progress": "进展", "root_cause": "根因分析", "org_raci": "组织和分工", "case_study": "案例", "value_props": "价值点", "closing": "结束页", "agenda": "目录"}
# what no page may hold when it leaves this computer: mails, phones, staff numbers, amounts of money, links
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?<!\d)1[3-9]\d{9}(?!\d)|\+\d{2}[ -]?\d{4,}|\b[a-zA-Z]{1,2}00\d{6}\b|(?<!\d)0\d{7}(?!\d)|https?://\S+|\\\\[\w.]+\\")


def designs(templates: Path) -> list[dict]:
    d = sqlite3.connect(templates / "templates.sqlite")
    d.row_factory = sqlite3.Row
    out = [dict(r) for r in d.execute("SELECT * FROM polished WHERE status='done' ORDER BY moment, ref")]
    d.close()
    return out


def private(rows: list[dict]) -> list[str]:
    return sorted({f"{r['ref']}: {m[0]}" for r in rows for m in PRIVATE.finditer(" ".join(str(r.get(k) or "") for k in ("slide", "when_to_use", "needs", "pattern", "keywords")))})


def book(rows: list[dict], templates: Path) -> bytes:
    """The picture book: six designs a page, by what the page is for."""
    from PIL import Image, ImageDraw, ImageFont
    font = next((f for f in ("C:/Windows/Fonts/msyh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc") if Path(f).is_file()), None)
    F = lru_cache(None)(lambda n: ImageFont.truetype(font, n) if font else ImageFont.load_default())
    pages, W, H = [], 1754, 1240
    by: dict[str, list] = {}
    for r in rows:
        if (templates / "polished" / (r["ref"].replace("/", "_") + ".jpg")).is_file():
            by.setdefault(r["moment"] or "other", []).append(r)
    for m, rs in sorted(by.items(), key=lambda x: -len(x[1])):
        for k in range(0, len(rs), 6):
            im = Image.new("RGB", (W, H), "white")
            g = ImageDraw.Draw(im)
            g.rectangle((60, 44, 68, 92), fill="#C8102E")
            g.text((84, 42), f"{MOMENT.get(m, m)}", font=F(38), fill="#111418")
            g.text((W - 330, 58), f"{len(rs)} 个版式 · {k // 6 + 1} / {-(-len(rs) // 6)}", font=F(20), fill="#5E6670")
            for i, r in enumerate(rs[k:k + 6]):
                x, y = 60 + (i % 3) * 552, 130 + (i // 3) * 540
                p = Image.open(templates / "polished" / (r["ref"].replace("/", "_") + ".jpg")).convert("RGB")
                p = p.resize((530, round(530 * p.height / p.width)), Image.LANCZOS)
                im.paste(p, (x, y))
                g.rectangle((x, y, x + 530, y + p.height), outline="#D9DEE5")
                t, line, ty = str(r["when_to_use"] or ""), "", y + p.height + 12
                for c in t[:130]:
                    if g.textlength(line + c, font=F(17)) > 520:
                        g.text((x, ty), line, font=F(17), fill="#5E6670")
                        line, ty = "", ty + 24
                    line += c
                g.text((x, ty), line, font=F(17), fill="#5E6670")
            pages.append(im)
    b = io.BytesIO()
    pages[0].save(b, "PDF", save_all=True, append_images=pages[1:], resolution=150, quality=82)
    return b.getvalue()


def labels(rows: list[dict]) -> bytes:
    """Every design with its labels: what it is for, when to use it, what it needs."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "版式标签"
    cols = [("编号", 8), ("用途", 14), ("什么时候用", 60), ("表达的关系", 26), ("要准备的内容", 46), ("适合的材料", 26), ("关键词", 40)]
    for c, (h, w) in enumerate(cols, 1):
        x = ws.cell(1, c, h)
        x.font, x.fill, x.alignment = Font(name="Microsoft YaHei", bold=True, color="FFFFFF"), PatternFill("solid", fgColor="9B1C1C"), Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[x.column_letter].width = w
    def flat(v):
        try:
            v = json.loads(v or "")
        except ValueError:
            return str(v or "")
        return "；".join(map(str, v)) if isinstance(v, list) else str(v)
    for n, r in enumerate(rows, 1):
        for c, v in enumerate([n, MOMENT.get(r["moment"], r["moment"]), r["when_to_use"], r["relation"], flat(r["needs"]), flat(r["doc_types"]), r["keywords"]], 1):
            x = ws.cell(n + 1, c, v)
            x.data_type = "n" if c == 1 else "s"
            x.font, x.alignment = Font(name="Microsoft YaHei", size=10), Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes, ws.auto_filter.ref = "A2", f"A1:G{len(rows) + 1}"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def rules() -> dict[str, str]:
    """The rules the program works by, readable: one file per kind of work, and the forms of the reports."""
    from doc_studio import forms, like
    out = {}
    for f in sorted((ROOT / "deck_engine/studio/skills_builtin").glob("*/SKILL.md")):
        t = f.read_text("utf-8")
        out[f"{re.search(r'^name: *(.+)$', t, re.M)[1].strip()}.md"] = t
    for k, f in forms.FORMS.items():
        out[f"固定表单 {f['zh']}.md"] = f"# {f['zh']}\n\n模型只填内容，排版和核对由程序做，所以每次形状一样。\n\n## 栏目\n{forms.outline(k, 'zh')}\n\n## 写法\n{forms.SKILL.get(f['skill']) or like.skill(f['skill'])}\n"
    return out


def tries() -> dict[str, bytes]:
    """Papers to try with, all invented."""
    d = ROOT / "deck_engine/studio/work/demos/f-minutes/files"
    import kit_samples as S
    return {**{f"2 会议纪要/{f.name}": f.read_bytes() for f in d.iterdir() if f.is_file()}, "3 周报/日报.xlsx": S.daily(), "4 照着做/样例 风险台账.xlsx": S.register(), "4 照着做/我的问题记录.txt": S.ISSUES.encode("utf-8-sig")}
