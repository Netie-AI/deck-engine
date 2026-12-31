"""An INVENTED process book: Bluebay Crane Service (蓝湾港机服务), a company that does not exist. The same eight processes as one
interactive page with its data in a script, as a folder of pages, as a Word file and as an Excel list. Nothing here is from a real company.

    python -m tests.process_book examples/process-book      writes the one-file book the page offers as an example"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

ROLES = [("项目经理", "Project manager", "带项目，主持评审", "客户经理"), ("勘察工程师", "Survey engineer", "到现场量尺寸、看地面和电源", "项目经理"), ("质检工程师", "Quality engineer", "出厂检查和到场检查", "项目经理"),
         ("备件专员", "Parts specialist", "备件清单、询价和到货", "项目经理"), ("安装队长", "Installation lead", "吊装、接线和试车", "项目经理"), ("客户经理", "Account manager", "合同、客户和签字", "项目经理"),
         ("安全主管", "Safety officer", "吊装许可和安全交底", "项目经理"), ("财务专员", "Finance specialist", "开票和回款", "客户经理")]

# name, English, short, goal, when, next, steps: (what, English, role, in, out, template)
FLOWS = [
    ("现场勘察", "Site survey", "KC", "安装之前弄清楚码头能不能放下这台吊机", "合同签字后 10 个工作日内", ["交付评审"], [
        ("约客户和码头管理方", "Agree the visit", "客户经理", ["合同"], ["勘察通知单"], ""),
        ("量尺寸和地面承重", "Measure site and ground load", "勘察工程师", ["勘察通知单", "码头图纸"], ["勘察记录表"], "勘察记录表模板.xlsx"),
        ("写勘察报告", "Write the survey report", "勘察工程师", ["勘察记录表"], ["勘察报告"], "勘察报告模板.docx"),
        ("办吊装许可", "Get the lifting permit", "安全主管", ["勘察报告"], ["吊装许可"], "")]),
    ("交付评审", "Delivery review", "JF", "出发之前确认资料、人和设备都齐了", "发货前 5 个工作日", ["吊机安装"], [
        ("收齐评审资料", "Collect the papers", "项目经理", ["勘察报告", "备件到货清单", "吊装许可"], ["评审资料包"], "评审资料清单.xlsx"),
        ("做出厂检查", "Do the factory check", "质检工程师", ["评审资料包"], ["出厂检查记录表"], "出厂检查记录表模板.xlsx"),
        ("开评审会", "Hold the review meeting", "项目经理", ["评审资料包", "出厂检查记录表"], ["评审结论单"], "评审结论单模板.docx"),
        ("跟踪遗留问题", "Follow up open points", "项目经理", ["评审结论单"], ["遗留问题清单"], "")]),
    ("备件采购", "Spare parts purchase", "CG", "备件按时到，不耽误安装", "发货前 30 天", ["交付评审"], [
        ("列备件清单", "List the parts", "备件专员", ["勘察报告"], ["备件清单"], ""),
        ("三家询价", "Ask three suppliers", "备件专员", ["备件清单"], ["比价表"], "比价表模板.xlsx"),
        ("验收到货", "Check the delivery", "质检工程师", ["比价表"], ["备件到货清单"], "")]),
    ("吊机安装", "Crane installation", "AZ", "吊机安全立起来，能动", "评审通过后 15 天", ["验收移交"], [
        ("安全交底", "Safety briefing", "安全主管", ["评审结论单"], ["安全交底签到表"], ""),
        ("吊装和接线", "Lift and wire", "安装队长", ["吊装许可", "安全交底签到表"], ["安装日志"], ""),
        ("空载和重载试车", "Test run", "安装队长", ["安装日志"], ["试车记录"], "试车记录模板.xlsx")]),
    ("验收移交", "Acceptance and handover", "YS", "客户签字，资料交给客户", "试车后 7 天", ["年度保养"], [
        ("和客户一起验收", "Accept with the customer", "项目经理", ["试车记录"], ["验收单"], "验收单模板.docx"),
        ("移交资料", "Hand over the papers", "项目经理", ["验收单", "操作手册"], ["移交清单"], ""),
        ("开票", "Invoice", "财务专员", ["验收单"], ["发票"], "")]),
    ("故障抢修", "Emergency repair", "QX", "吊机坏了，最快恢复", "接电话后 4 小时到场", ["变更管理"], [
        ("接报修电话", "Take the call", "客户经理", [], ["报修单"], ""),
        ("到场诊断", "Find the fault", "安装队长", ["报修单"], ["诊断记录"], ""),
        ("更换备件", "Replace the part", "安装队长", ["诊断记录", "备件清单"], ["抢修报告"], "抢修报告模板.docx")]),
    ("年度保养", "Annual maintenance", "BY", "每年一次，少坏", "每 12 个月", ["故障抢修"], [
        ("排保养计划", "Plan the visit", "项目经理", ["移交清单"], ["保养计划"], ""),
        ("做保养", "Do the maintenance", "安装队长", ["保养计划"], ["保养记录"], "保养记录模板.xlsx")]),
    ("变更管理", "Change control", "BG", "方案变了，大家都知道，费用说清楚", "提出后 3 个工作日内答复", [], [
        ("写变更申请", "Write the request", "项目经理", [], ["变更申请单"], "变更申请单模板.docx"),
        ("评估费用和工期", "Judge cost and time", "备件专员", ["变更申请单"], ["变更评估表"], ""),
        ("客户签字确认", "Customer signs", "客户经理", ["变更评估表"], ["变更确认单"], "")]),
]
PRIVATE = {"title": "我的笔记：评审会的坑", "text": "Ravenna Quill 总说吊装许可晚两天也行，其实码头管理方会拒绝进场。报价底价 48,650 写在紫色本子里。"}        # invented; the "only me" part of the tests


def _js(v, deep: int = 0) -> str:
    """The way people write data by hand: keys without quotes, single quotes, commas at the end."""
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_js(x, deep + 1)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        nl = "\n" + "  " * (deep + 1) if v and isinstance(v[0], dict) else ""
        return "[" + nl + ("," + (nl or " ")).join(_js(x, deep + 1) for x in v) + ("," if nl else "") + "]"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'" if isinstance(v, str) else json.dumps(v)


def book(private: bool = False) -> dict:
    out = {"title": "蓝湾港机服务流程手册（虚构）", "flows": [{"name": n, "en": e, "code": c, "goal": g, "when": w, "next": x, "steps": [
        {"name": s, "en": se, "owner": r, "input": i, "output": o, **({"template": t} if t else {})} for s, se, r, i, o, t in steps]} for n, e, c, g, w, x, steps in FLOWS],
        "roles": [{"name": n, "en": e, "duty": d, "ask": a} for n, e, d, a in ROLES]}
    if private:
        out["notes"] = [{"title": PRIVATE["title"], "text": PRIVATE["text"]}]
    return out


PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>蓝湾港机服务流程手册（虚构）</title>
<style>body{font:15px/1.6 "Microsoft YaHei",sans-serif;margin:0;display:grid;grid-template-columns:220px 1fr}nav{padding:16px;background:#eef3f6;min-height:100vh}nav button{display:block;width:100%;margin:4px 0;padding:8px;border:0;background:#fff;text-align:left}main{padding:24px}.s{border-left:3px solid #1b6e8c;padding:6px 12px;margin:10px 0}</style></head>
<body><nav id="nav"></nav><main><h1>蓝湾港机服务流程手册</h1><p>这是一本虚构的流程手册，公司、人和数字都是编的。左边点流程，右边看步骤。</p><div id="view"></div></main>
<script>
// 数据都在这里 (all invented)
const BOOK = @@DATA@@;
const nav = document.getElementById('nav'), view = document.getElementById('view');
function show(f) { view.innerHTML = '<h2>' + f.name + '</h2><p>' + f.goal + '</p>' + f.steps.map((s, i) => '<div class="s"><b>' + (i + 1) + '. ' + s.name + '</b><br>' + s.owner + '</div>').join(''); }
BOOK.flows.forEach((f) => { const b = document.createElement('button'); b.textContent = f.name; b.onclick = () => show(f); nav.append(b); });
show(BOOK.flows[0]);
</script></body></html>
"""


def one_file(private: bool = False, more: str = "") -> bytes:
    return (PAGE.replace("@@DATA@@", _js(book(private))) + more).encode()


def pages() -> dict[str, bytes]:
    """A folder: one page for each process, one for the roles."""
    out = {}
    for n, e, c, g, w, x, steps in FLOWS:
        rows = "".join(f"<tr><td>{i}</td><td>{s}</td><td>{r}</td><td>{'、'.join(a) or '无'}</td><td>{'、'.join(o)}</td><td>{t}</td></tr>" for i, (s, _, r, a, o, t) in enumerate(steps, 1))
        out[f"{c.lower()}.html"] = (f"<html><head><title>{n}</title></head><body><nav><a href='index.html'>目录</a></nav><h1>{n}流程（{e}）</h1><p>目的：{g}</p><p>时限：{w}</p><h2>步骤</h2>"
                                    f"<table><tr><th>序号</th><th>步骤</th><th>负责人</th><th>输入</th><th>输出</th><th>模板</th></tr>{rows}</table><p>下一个流程：{'、'.join(x) or '无'}</p></body></html>").encode()
    out["roles.html"] = ("<html><body><h1>角色</h1><table><tr><th>角色</th><th>英文</th><th>职责</th><th>找谁</th></tr>" + "".join(f"<tr><td>{a}</td><td>{b}</td><td>{d}</td><td>{q}</td></tr>" for a, b, d, q in ROLES) + "</table></body></html>").encode()
    return out


def word() -> bytes:
    from docx import Document
    d = Document()
    d.add_heading("蓝湾港机服务流程手册（虚构）", 0)
    for n, _, _, g, w, x, steps in FLOWS:
        d.add_heading(f"{n}流程", 1)
        d.add_paragraph(f"目的：{g}")
        d.add_paragraph(f"时限：{w}")
        d.add_heading("步骤", 2)
        for i, (s, _, r, a, o, t) in enumerate(steps, 1):
            d.add_paragraph(f"{i}. {s}（{r}）。输入：{'、'.join(a) or '无'}；输出：{'、'.join(o)}" + (f"；模板：{t}" if t else ""))
        if x:
            d.add_paragraph(f"下一个流程：{'、'.join(x)}")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def excel() -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "流程清单"
    ws.append(["流程", "序号", "步骤", "负责角色", "输入", "输出", "模板"])
    for n, _, _, _, _, _, steps in FLOWS:
        for i, (s, _, r, a, o, t) in enumerate(steps, 1):
            ws.append([n if i == 1 else "", i, s, r, "、".join(a), "、".join(o), t])
    p = wb.create_sheet("资料")
    p.append(["资料", "谁给", "用在哪个流程"])
    p.append(["操作手册", "安装队长", "验收移交"])
    p.append(["码头图纸", "客户经理", "现场勘察"])
    m = wb.create_sheet("评审会")
    m.append(["评审会", "所属流程", "参加角色", "时间"])
    m.append(["交付评审会", "交付评审", "项目经理、质检工程师、安全主管", "发货前 5 个工作日"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def write(to: Path) -> None:
    to.mkdir(parents=True, exist_ok=True)
    (to / "bluebay-process-book.html").write_bytes(re.sub(rb"\r\n", b"\n", one_file()))


if __name__ == "__main__":
    write(Path(sys.argv[1] if len(sys.argv) > 1 else "examples/process-book"))
