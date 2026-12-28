---
name: 配置清单
description: 把配置和数量做成可核对的清单页。BOQ: models, quantities, sites, gaps.
triggers: BOQ, 配置清单, 物料清单, 配置表, bill of quantities, 设备清单
output: deck
pack: huawei-red
density: dense
---
让采购和交付按同一份数量工作：型号、数量、站点、缺口。

## 页面
1. 清单结论：齐套、缺口、待确认项。图：文字
2. 按站点数量：站点、型号、数量。图：矩阵 matrix
3. 按型号汇总：型号、总数、已到、未到。图：对比 compare
4. 与需求对照：SOW 或设计数量 vs 本清单。图：对比 compare
5. 缺口与替代：缺什么、能否替、谁批。图：矩阵 matrix
6. 到货与周期：已下单、在途、周期。图：计划 plan
7. 站点差异：各站点多或少的项。图：矩阵 matrix
8. 待确认问题：型号、版本、接口。图：文字
9. 下一步：谁补清单、何时冻结。图：计划 plan

## 问题
- 清单给谁用？
  - 采购下单
  - 交付核对
  - 客户确认
- 数量以什么为准？
  - 设计文件
  - 合同
  - 现场实测
- 有替代型号吗？
  - 无
  - 有，已批准
  - 有，待批

## 规则
- 每个数量写出单位和站点，不要只有总数。
- 缺口单列，不用 0 代替"未知"。
- 型号、版本以资料原文为准，不凭记忆补全。

## Pages
1. Completeness: full, gaps, items to confirm.
2. Quantities by site.
3. Totals by model: ordered, arrived, outstanding.
4. Versus SOW or design quantities.
5. Gaps and substitutes.
6. Lead times and in-transit.
7. Site-to-site differences.
8. Open questions on model, version, interface.
9. Who completes the list and when it freezes.

## Questions
- Who uses this list? (buying / delivery check / customer confirm)
- What is the quantity source? (design / contract / measured on site)
- Substitutes? (none / approved / waiting approval)

## Rules
- Every quantity has a unit and a site.
- Gaps stay gaps, not zero.
- Models and versions as written.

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
