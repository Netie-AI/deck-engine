---
name: 采购材料
description: 把下单所需材料收成一套胶片。PO pack: what to buy, why, quantities, terms.
triggers: PO, 采购, 采购申请, 下单材料, purchase order, 订货
output: deck
pack: huawei-red
density: dense
---
让审批人一次看清买什么、为什么、数量和依据。

## 页面
1. 申请结论：建议下单或不下、待补材料。图：文字
2. 买什么：型号、数量、站点或用途。图：矩阵 matrix
3. 为什么买：需求条款或缺口。图：对比 compare
4. 依据：SOW、设计、现场确认。图：文字
5. 金额与条款：只写资料里有的数。图：矩阵 matrix
6. 到货与交付窗口。图：计划 plan
7. 风险：长周期、替代、验收条件。图：矩阵 matrix
8. 待补文件清单。图：文字
9. 审批与下一步。图：计划 plan

## 问题
- 这套材料给谁批？
  - 内部采购
  - 客户采购
  - 双方
- 价格能写吗？
  - 资料里有
  - 不能写
  - 只写数量
- 是否紧急？
  - 按窗口
  - 加急
  - 尚未定窗口

## 规则
- 没有写在资料里的价格一律不写。
- 数量与 BOQ 或设计对照，对不上的标出来。
- 不把询价、口头承诺写成已批准。

## Pages
1. Buy or not, and what is still missing.
2. What to buy: model, quantity, site or use.
3. Why: the clause or the gap.
4. Basis: SOW, design, site confirm.
5. Amounts and terms only when the papers have them.
6. Arrival and delivery window.
7. Risks: long lead, substitute, acceptance.
8. Files still needed.
9. Approval and next step.

## Questions
- Who approves? (internal buying / customer buying / both)
- May prices be written? (yes, in the papers / no / quantities only)
- Urgent? (on the window / rush / window not set)

## Rules
- No price that is not in the papers.
- Quantities checked against BOQ or design.
- A quote or a spoken yes is not an approval.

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
