"""Invented papers for the kit: a daily log for a weekly report, a team's register as a format to copy, and notes to put into it."""
import io

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

LOG = [("2026-12-14", "港口调度 2.2 回归测试", "测试", "已完成", "执行 126 个用例，发现 9 个缺陷，关闭 7 个", "等报表修复", "吴示例"),
       ("2026-12-15", "200 并发压测", "测试", "进行中", "平均响应 1.8 秒，合同要求 1.5 秒；定位到报表查询没有索引", "索引加好后复测", "吴示例"),
       ("2026-12-16", "液冷机柜培训", "学习", "已完成", "单柜 92 到 100 kW；供液温度先看露点，低于露点会凝露；漏液检测分三级，二级起要停机", "整理成检查表", "周示例"),
       ("2026-12-17", "客户网络联调", "项目", "延期", "客户只开了一个端口，接口调不通，已发邮件给客户网络组", "催客户", "郑示例"),
       ("2026-12-18", "自动化用例", "测试", "已完成", "40 个回归用例改成每晚自动跑，时间从 180 分钟降到 25 分钟", "教仓储组用", "陈示例")]
ISSUES = """港口调度项目 问题记录（虚构） 项目经理 陈示例 更新 2026-12-18
1. 客户网络只开了一个端口，接口调不通，联调停了三天。郑示例在催客户网络组，影响上线日期，等级高。
2. 压测 200 并发 1.8 秒，合同 1.5 秒。原因是报表查询没有索引，吴示例 12 月 25 日前加好再复测，等级高。
3. 培训名单客户还没给，周示例跟进，可能只来得及办一场，等级中。
4. 演示环境的机器和测试环境共用，演示当天测试要停半天。吴示例安排错开，等级低。
"""
BOX = Border(*(Side(style="thin", color="7F7F7F"),) * 4)


def _save(wb) -> bytes:
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def daily() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "12月日报"
    for c, (h, w) in enumerate((("工作日期", 13), ("任务", 26), ("类别", 9), ("状态", 9), ("工作进展", 60), ("下一步计划", 24), ("合作对象", 12)), 1):
        x = ws.cell(1, c, h)
        x.font, x.fill, x.border = Font(name="Microsoft YaHei", bold=True), PatternFill("solid", fgColor="DAE9F7"), BOX
        ws.column_dimensions[x.column_letter].width = w
    for r, row in enumerate(LOG, 2):
        for c, v in enumerate(row, 1):
            x = ws.cell(r, c, v)
            x.font, x.border, x.alignment = Font(name="Microsoft YaHei", size=10), BOX, Alignment(wrap_text=True, vertical="center")
    p = wb.create_sheet("我")
    for t in ("姓名：林示例，团队：质量部测试组（示例数据）", "主管：陈示例；导师：周示例"):
        p.append([t])
    return _save(wb)


def register() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "风险台账"
    ws.merge_cells("A1:G1")
    ws["A1"] = "春季仓库搬迁项目 风险与问题台账"
    ws["A1"].font, ws["A1"].fill, ws["A1"].alignment = Font(name="Microsoft YaHei", size=16, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E46"), Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34
    for c, v in enumerate(["项目经理", "黄示例", "更新日期", "2025-03-04", "版本", "V3"], 1):
        ws.cell(2, c, v).border = BOX
    for c, (v, w) in enumerate((("类别", 10), ("编号", 9), ("风险或问题", 38), ("影响", 22), ("等级", 8), ("应对措施", 40), ("责任人", 12)), 1):
        x = ws.cell(3, c, v)
        x.font, x.fill, x.border, x.alignment = Font(name="Microsoft YaHei", bold=True), PatternFill("solid", fgColor="C6E0D9"), BOX, Alignment(horizontal="center")
        ws.column_dimensions[x.column_letter].width = w
    for r, row in enumerate([("运输", "R-01", "大货车限行，白天进不了老仓库", "每天少搬 2 车", "高", "1) 改夜间运输\n2) 提前办通行证", "黄示例"), ("运输", "R-02", "叉车只有 1 台", "装车慢", "中", "1) 租 1 台备用", "李示例"),
                             ("人员", "R-03", "临时工第一天才到齐", "培训来不及", "低", "1) 前一天集合", "黄示例")], 4):
        for c, v in enumerate(row, 1):
            x = ws.cell(r, c, v)
            x.font, x.border, x.alignment = Font(name="Microsoft YaHei", size=10), BOX, Alignment(wrap_text=True, vertical="center")
        ws.cell(r, 5).fill = PatternFill("solid", fgColor={"高": "F8CBAD", "中": "FFE699", "低": "C6E0B4"}[row[4]])
        ws.row_dimensions[r].height = 40
    ws.merge_cells("A4:A5")
    ws.freeze_panes = "A4"
    return _save(wb)
