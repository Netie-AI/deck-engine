---
name: 验收
description: 把验收材料整理成可签字的胶片时使用。Acceptance (PAC / FAC): tests, gaps, sign-off.
triggers: 验收, PAC, FAC, 初验, 终验, 验收报告, acceptance
output: deck
pack: huawei-red
density: dense
---
让签字人看见测了什么、还缺什么、能不能收。

## 页面
1. 验收结论：通过、有条件通过或未通过，附条件。图：文字
2. 范围与依据：合同或 SOW 条款、本次验收边界。图：对比 compare
3. 测试覆盖：项目、方法、通过数。图：矩阵 matrix
4. 关键结果：必须通过的项及其实测。图：对比 compare
5. 缺陷与遗留：等级、责任、关闭期限。图：矩阵 matrix
6. 交付物清单：文档、配置、培训、备件。图：矩阵 matrix
7. 未完成项与风险。图：矩阵 matrix
8. 签字与后续：PAC 或 FAC、谁签、何时复验。图：计划 plan

## 问题
- 这是哪一次验收？
  - 初验 PAC
  - 终验 FAC
  - 阶段验收
- 测试记录全吗？
  - 全，有报告
  - 部分
  - 只有口头
- 有遗留项吗？
  - 无
  - 有，已约定关闭期
  - 有，未约定

## 规则
- 没测到的项写"未测"，不用设计值代替实测。
- 数字来自测试记录或配置表，估的标"估计"。
- 结论保守：有未关闭的高风险缺陷不得写成通过。

## Pages
1. Verdict: pass, pass with conditions, or fail.
2. Scope and the clause it rests on.
3. Test coverage.
4. Must-pass results as measured.
5. Defects left: grade, owner, close-by date.
6. Deliverables: documents, config, training, spares.
7. Unfinished work and risk.
8. Sign-off and retest.

## Questions
- Which acceptance? (PAC / FAC / a stage)
- Are the test records complete? (full report / partial / spoken only)
- Leftovers? (none / dated close-out / none agreed)

## Rules
- Untested stays untested.
- Figures from the test record or the configuration table.
- An open high-risk defect is not a pass.

## Length
8 to 10 pages.

## 长度
8 到 10 页。

## 步骤
- 每页由模型排版
- 画完后看图打分

## 样子
- 密度 dense
- 配色 huawei-red
