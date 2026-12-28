---
name: 交付技术评审 DTRb
description: 项目交付前做技术评审胶片时使用。Delivery technical review deck: scope, solution, plan, RACI, acceptance, risks, service boundary.
triggers: DTRb, DTR, 交付技术评审, 交付评审, 技术评审, delivery technical review
output: deck
---
让评审人在一套胶片里判断：范围清不清、方案能不能交付、风险有没有人管。

## 页面
1. 评审结论页：项目一句话、申请评审的结论、还缺什么。图：文字 + 状态矩阵 matrix
2. 项目概况与范围：做什么、不做什么、数量与站点，范围内外并排。图：对比 compare
3. 技术方案总览：分层或组网结构，标出本次新增部分。图：结构 structure
4. 关键配置与依赖：设备、软件版本、机房电力制冷等前提条件。图：矩阵 matrix
5. 交付计划：阶段、里程碑、关键路径和依赖方。图：计划 plan
6. 实施流程：到货、安装、调测、割接、移交，每步的进入和退出条件。图：流程 process
7. 责任分工 RACI：每项任务只有一个 A。图：角色 roles
8. 验收方案：验收项、判定标准、方法、签字人。图：矩阵 matrix
9. 风险与应对：可能性、影响、责任人、触发条件、最迟处理日期。图：矩阵 matrix
10. 服务边界与移交运维：保修、支持级别、谁负责什么、什么情况另行收费。图：角色 roles
11. 遗留问题与决策事项：问题、需要谁拍板、期限。图：计划 plan

## 问题
- 手上有哪些资料？缺的要先补
  - 合同或订单 + 设备清单 BOQ
  - 再加工作说明书 SOW
  - 再加勘测报告和会议纪要
  - 只有口头信息
- 这次评审处于什么阶段？
  - 首次评审
  - 整改后复审
  - 变更评审
- 评审人最关心什么？
  - 范围与合同风险
  - 技术可行性
  - 进度
  - 验收与回款

## 规则
- 先问缺的资料：合同或订单、SOW、BOQ、勘测报告、计划、纪要。缺哪份就在页面上写明"缺：某资料"，不要编。
- 数量、型号、日期只能来自资料；两份资料对不上时两个值都列出来，作为待确认问题。
- 没有来源的承诺（性能、工期、响应时间）不写。
- 风险要写清后果和责任人；不把风险写成"已可控"而没有证据。
- 语气客观，结论在前，一页一个判断。

## Pages
1. Review verdict: one-line project, the ask, what is still missing.
2. Scope: in, out, quantities and sites.
3. Solution overview: layers or topology, what is new this time.
4. Key configuration and dependencies.
5. Delivery plan: stages, milestones, critical path.
6. Implementation flow with entry and exit conditions.
7. Roles: one accountable owner per task.
8. Acceptance: items, criteria, method, sign-off.
9. Risks: likelihood, impact, owner, trigger, latest date.
10. Service boundary and handover.
11. Open issues and decisions needed.

## Questions
- Which papers do you have? (order plus BOQ / plus SOW / plus survey and minutes / spoken only)
- What stage is this review? (first / re-review after fixes / change review)
- What does the reviewer care about most? (scope and contract / technical fit / schedule / acceptance and payment)

## Rules
- Name missing papers on the page. Do not invent them.
- Quantities, models and dates only from the papers; conflicting values both listed.
- No unsourced promises of performance, duration or response time.
- Risks name the consequence and the owner.
- Verdict first, one claim per page.

## Length
10 to 14 pages.

## 长度
10 到 14 页。
