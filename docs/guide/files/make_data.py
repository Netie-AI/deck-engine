"""Writes the invented table of example 1 (139,230 rows, 9 MB) and its sample deck next to this file: python docs/guide/files/make_data.py"""
import csv
import datetime as dt
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
random.seed(7)
DEPT = {"平台部": (38, 1.02), "交付一部": (52, 1.11), "交付二部": (47, .93), "测试部": (24, .98), "客户支持部": (31, 1.06), "": (3, 1.0)}
PROJECT = ["港口调度", "仓储升级", "门店系统", "数据中台", "内部工具"]
people = [(f"E{1000 + k}", d) for k, d in enumerate(d for d, (n, _) in DEPT.items() for _ in range(n))]
with open(HERE / "工时明细 2026.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["日期", "部门", "员工编号", "用工类型", "项目", "计划工时", "实际工时", "加班工时", "成本（元）"])
    d = dt.date(2026, 1, 1)
    while d <= dt.date(2026, 11, 30):
        if d.weekday() < 5:
            m = d.month
            for e, dep in people:
                out = int(e[1:]) % 5 == 0
                k = DEPT[dep][1] * (1 + .015 * (m - 6)) * (1.12 if dep == "交付一部" and m in (9, 10, 11) else 1)
                for j in range(3):
                    plan = [4, 2, 2][j]
                    act = max(0, round(random.gauss(plan * k, .6) * 2) / 2)
                    ot = round(max(0, act - plan) * 2) / 2 if random.random() < .5 else 0
                    w.writerow([d.isoformat(), dep, e, "外包" if out else "自有", PROJECT[(int(e[1:]) + j * (1 + m // 4)) % 5], plan, act, ot, round(act * (165 if out else 210), 2)])
        d += dt.timedelta(1)
root = HERE.parent.parent.parent
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, "-m", "deck_engine", "render", str(root / "examples" / "hc-review-zh.json"), "-o", t], cwd=root, check=True)
    shutil.copyfile(Path(t) / "deck.pptx", HERE / "人力月度分析 样例.pptx")
