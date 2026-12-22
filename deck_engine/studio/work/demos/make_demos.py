"""Writes the example papers next to this file: python -m deck_engine.studio.work.demos.make_demos. Every name and number is invented."""
import csv
import datetime as dt
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def folder(name: str, demo: dict) -> Path:
    d = HERE / name / "files"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    (HERE / name / "demo.json").write_text(json.dumps(demo, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return d


def hours():
    d = folder("a-analysis", {"title": "表格变汇报胶片", "say": "这个月人力分析，给领导看", "make": "deck", "about": "一张工时明细加一份例会要点，变成有结论、有图、有要批事项的胶片",
                              "project": "示例公司 人力月报", "answers": ["交付主管，只有 10 分钟"], "then": ["第 3 页换成折线图", "换个样子"]})
    random.seed(11)
    dept = {"平台部": (9, 1.02), "交付一部": (13, 1.12), "交付二部": (11, .92), "测试部": (6, .97), "客户支持部": (8, 1.05)}
    proj, people = ["港口调度", "仓储升级", "门店系统", "数据中台"], []
    for k, (n, _) in dept.items():
        people += [(f"E{1000 + len(people) + i}", k) for i in range(n)]
    with open(d / "工时明细 2026.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["月份", "部门", "员工编号", "用工类型", "项目", "计划工时", "实际工时", "加班工时", "成本（元）"])
        for m in range(1, 12):
            for i, (e, dep) in enumerate(people):
                out = i % 4 == 0
                k = dept[dep][1] * (1 + .012 * (m - 6)) * (1.13 if dep == "交付一部" and m >= 9 else 1)
                for j in range(2):
                    plan = [100, 60][j]
                    act = round(plan * k * random.uniform(.94, 1.06))
                    w.writerow([f"2026-{m:02d}", dep, e, "外包" if out else "自有", proj[(i + j + m // 5) % 4], plan, act, max(0, act - plan), act * (165 if out else 210)])
    (d / "例会要点.md").write_text("# 11 月人力例会要点（示例数据）\n- 参会：陈示例（交付主管）、周示例（平台部）、林示例（记录）\n- 交付一部 9 月起同时上两个站点，周示例认为加班偏高，建议从测试部借 3 人，借到 2027 年 1 月底\n- 外包比例控制目标是不超过 25%，由陈示例在 12 月定稿\n- 数据中台项目 12 月 15 日上线，之后可以释放 4 人\n- 待定：客户支持部是否增加 1 个夜班岗位，12 月 10 日前由陈示例决定\n", "utf-8")


def training():
    d = folder("b-training", {"title": "流程文件变培训胶片", "say": "帮我做个培训ppt，给新人讲这个流程", "make": "deck", "about": "一份没有数字的管理办法，变成泳道图、判断流程、对照表",
                              "project": "变更管理 培训", "answers": ["第一次提变更的新同事"], "then": ["第 4 页太满，拆成两页", "写一份一页的 Word 操作卡"]})
    (d / "变更管理办法 V2.3.md").write_text("""# 生产变更管理办法 V2.3（示例公司，虚构）
发布：2026-10-08，运维管理部。适用：所有生产环境的配置、版本、网络、数据变更。流程负责人：运维管理部 陈示例。
## 1 变更分三类
- 标准变更：做过 3 次以上、步骤固定、失败可以 10 分钟内回退。登记后直接执行，不用开会。例如：证书更换、扩容一台同型号节点。
- 一般变更：影响一个系统，有回退方案。变更经理审批，提前 3 个工作日提交。
- 重大变更：影响两个以上系统或核心业务，或者不能完全回退。必须开变更评审会，提前 7 个工作日提交。
- 紧急变更只在故障处理时使用，电话批准后 24 小时内补单。
## 2 怎么判断走哪一类
先问是否正在处理故障：是，走紧急变更。不是，再问是否在标准变更清单里：在，走标准变更。不在，再问是否影响两个以上系统或不能回退：是，重大变更；否，一般变更。
## 3 九个步骤，谁来做
1. 申请人写变更单：目的、范围、时间窗、步骤、回退方案、影响的客户。
2. 申请人在测试环境验证，附上验证截图。
3. 技术负责人检查步骤和回退方案，1 个工作日内给意见。
4. 变更经理判断类别，不符合要求的退回。
5. 重大变更由变更经理组织评审会，评审专家给出通过、带条件通过、不通过。
6. 变更经理排进变更日历，通知客户经理。
7. 客户经理提前 2 个工作日通知客户。
8. 实施工程师在时间窗内执行，值班经理旁站。超过时间窗 30 分钟没有完成，必须回退。
9. 申请人在 1 个工作日内写结果，变更经理关闭变更单。
## 4 谁负责什么
- 申请人：对变更单内容真实完整负责，对结果负责。
- 技术负责人：对步骤可执行、回退可用负责。
- 变更经理：对分类、排期和关闭负责。
- 评审专家：对评审结论负责。
- 实施工程师：按步骤执行，不得临时增加步骤。
- 值班经理：时间窗内有权叫停。
- 客户经理：对客户通知负责。
## 5 三条红线
- 没有变更单不得动生产环境。
- 没有验证过的回退方案不得执行。
- 执行中不得临时增加步骤，需要增加就停下来重新提单。
## 6 2026 年上半年退回最多的原因
- 回退方案只写「恢复备份」，没有步骤和预计时间
- 没有附测试环境截图
- 影响的客户写「无」，实际有客户接口
- 时间窗和客户的结算时间冲突
## 7 提交前自查
目的一句话说清；步骤到命令级；回退步骤和时间；测试截图；影响客户清单；时间窗避开月末最后 2 天和每天 9 点到 11 点。
## 8 时间窗
标准变更：工作日 20:00 到 23:00。一般变更：周二、周四 22:00 到次日 02:00。重大变更：周六 23:00 到周日 05:00。
""", "utf-8")


def review():
    d = folder("c-review", {"title": "项目资料变评审胶片", "say": "帮我做dtrb", "make": "deck", "about": "合同、清单、SOW、工勘、纪要、风险表一起拖进来，出交付技术评审胶片", "project": "示例项目 交付评审",
                            "answers": [], "then": ["这个项目最大的风险是什么？", "把风险和责任人做成 Excel 台账"]})
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, "-m", "deck_engine.studio.cases.simulate", t, "-n", "1", "--seed", "4242"], cwd=ROOT, check=True)
        for f in sorted((Path(t) / "project-4242").iterdir()):
            shutil.copyfile(f, d / f.name)


PROBATION = """# 林示例 试用期周报（示例数据，公司和人名都是虚构的）
姓名：林示例，岗位：测试工程师，2026-10-12 入职示例公司 质量部；导师周示例，主管陈示例。试用期 3 个月，转正答辩 2027-01-08。
## 第 1 周（10-12 至 10-16）
- 完成入职课程 6 门，信息安全考试 92 分；和周示例走了一遍测试环境，领到缺陷系统和用例系统账号
## 第 2 周（10-19 至 10-23）
- 写了第一批 14 个用例，周示例评审后改了 5 个，原因是边界条件没写；学会接口测试，跑通 3 个接口
## 第 4 周（11-02 至 11-06）
- 港口调度 2.1 版回归测试：执行 126 个用例，发现 9 个缺陷，其中 2 个严重；每天 17:30 和开发核对，当天关闭率 78%
## 第 6 周（11-16 至 11-20）
- 把回归用例里的 40 个做成自动化，每晚跑，执行时间从 180 分钟降到 25 分钟；主管建议把方法分享给仓储升级组
- 第一次线上值班漏看一条告警，15 分钟后由周示例发现，没有影响客户；之后把告警分级写成一页检查表
## 第 8 周（11-30 至 12-04）
- 给仓储升级组 6 个人讲了一次自动化，45 分钟，评分 4.6（满分 5）；仓储升级组已经照着做了 22 个用例
## 第 10 周（12-14 至 12-18）
- 和吴示例做了第一次压测：200 个并发时平均响应 1.8 秒，目标是 1.5 秒，没有达到；定位到报表查询没有索引，开发计划 12-25 前改完再测
## 下一步计划（还没有开始）
- 2027 年 1 月：压测复测达到 1.5 秒；2 月：门店系统回归自动化覆盖 60%；3 月：考软件测试中级认证
## 需要的支持
- 一台压测专用机器；跟一次门店系统需求评审，补业务知识
"""


def probation():
    d = folder("d-probation", {"title": "周报变转正答辩", "say": "转正答辩胶片", "make": "deck", "about": "几个月的周报，变成结论先行、有对比、有反思和下一步的答辩胶片", "project": "林示例 转正", "answers": ["主管和导师，讲 15 分钟"], "then": ["第 2 页加上线上值班漏看告警的教训", "再写一份 Word 自评报告"]})
    (d / "林示例 周报合集.md").write_text(PROBATION, "utf-8")


def same():
    d = folder("e-same", {"title": "照着别人的样例做", "say": "照着这个样例，做我的", "make": "deck", "about": "一份做好的胶片加自己的周报：借它的格式和页面，内容全部换成自己的", "project": "", "answers": [], "then": ["第 3 页：标题写短一点"]})
    (d / "我的周报.md").write_text(PROBATION, "utf-8")
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, "-m", "deck_engine", "render", str(HERE / "sample-review.json"), "-o", t], cwd=ROOT, check=True)
        shutil.copyfile(Path(t) / "deck.pptx", d / "述职胶片 样例.pptx")


def minutes():
    d = folder("f-minutes", {"title": "录音文字变纪要", "say": "写个纪要", "make": "doc", "about": "一段会议录音转出来的文字，变成有决定、有责任人、有时间的纪要", "project": "", "answers": [], "then": ["待办再做一张 Excel 表"]})
    (d / "周会录音转写.txt").write_text("""（示例数据）2026-12-07 14:00 港口调度项目周会 线上
陈示例：先过进度。林示例你说。
林示例：回归测试跑完了，126 个用例，9 个缺陷，关了 7 个，剩下两个是报表那边的。
吴示例：报表那两个是同一个原因，查询没有索引，我 12 月 25 日前改完。
陈示例：上线时间还是 1 月 15 日？
周示例：客户昨天来电话，想提前到 1 月 8 日，说是他们年检。
陈示例：1 月 8 日太赶。压测还没过，200 并发 1.8 秒，合同写的是 1.5 秒。
周示例：那我回客户，还是 15 日，但是 8 日给他们一个演示环境。
陈示例：可以，就这么定。演示环境谁来搭？
吴示例：我来，1 月 6 日前。
林示例：那压测复测我约 12 月 28 日，需要一台单独的机器。
陈示例：机器我去申请，这周五之前答复你。还有培训的事。
周示例：客户要两场培训，一场管理员，一场操作员，时间没定，等客户给名单。
陈示例：周示例你跟客户要名单，12 月 18 日前。培训材料林示例写，先出提纲，下周一给我看。
林示例：好。
吴示例：还有一个风险，客户的网络只给开了一个端口，联调可能会卡。
陈示例：这个先记下来，周示例去问客户网络那边的人，下次会说。散会。
""", "utf-8")


def poster():
    """No papers: the words are the poster."""
    folder("h-poster", {"title": "一句话变海报", "say": "做张海报「十分钟写好周报」\n时间：周四 12:30-13:00\n地点：5 楼会议室\n带上自己的电脑", "make": "poster",
                        "about": "写上要出现的字，自动排版，能打印，也能做成会动的", "answers": [], "then": ["换成蓝色", "手机尺寸", "做成会动的"]}).rmdir()


def film():
    """No papers: one line is one shot."""
    folder("j-film", {"title": "几句话变短片", "say": "做条短片：\n安全周从周一开始\n进门先戴好安全帽\n有问题马上说", "make": "film",
                      "about": "一行一个镜头，字幕加免费音乐，不用模型", "answers": [], "then": ["竖版", "第 2 句改成「戴好安全帽再进门」", "换成深色"]}).rmdir()


def book():
    d = folder("i-book", {"title": "明细变分析表和看板", "say": "按部门分析这一年的工时，看哪里在涨，做成表格", "make": "sheet", "about": "一张工时明细，变成带活公式的 Excel 和一页看板，每个数和 SQL 对过", "answers": [], "then": ["只看外包"]})
    shutil.copyfile(HERE / "a-analysis" / "files" / "工时明细 2026.csv", d / "工时明细 2026.csv")


if __name__ == "__main__":
    for f in (hours, training, review, probation, same, minutes, poster, book, film):
        f()

# The English example g-rollout (a plan, a tracker, a mail thread) was written by hand; its files are in the repo as they are.
