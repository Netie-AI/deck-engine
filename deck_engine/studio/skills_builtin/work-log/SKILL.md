---
name: 作业记录
description: 把现场作业记成可复核的记录页。Work log: who, when, what, result, leftovers.
triggers: 作业记录, 施工记录, 工作日志, work log, 现场记录, 作业票
output: any
pack: huawei-red
density: dense
---
让没在现场的人能复核：谁、何时、做了什么、结果、还留什么。

## 页面
1. 本次作业结论：完成、部分完成、中止。图：文字
2. 基本信息：站点、日期、班组、许可。图：文字
3. 作业步骤与实际。图：流程 process
4. 人员与分工。图：角色 roles
5. 材料与工具消耗。图：矩阵 matrix
6. 测试或点检结果。图：对比 compare
7. 异常、停工、遗留。图：矩阵 matrix
8. 照片对应点位（有图才放）。图：结构 structure
9. 下一步与复工条件。图：计划 plan

## 问题
- 记录给谁？
  - 内部存档
  - 客户签字
  - 安全检查
- 有作业票吗？
  - 有
  - 无，只有手记
- 有现场照片吗？
  - 有
  - 无

## 规则
- 时间、人名、点位以记录原文为准。
- 没做的步骤写"未做"，不补成已做。
- 照片只放与结论有关的；遮挡人脸和门禁信息。

## Pages
1. Job verdict: done, part done, or stopped.
2. Site, date, crew, permit.
3. Steps versus what actually ran.
4. People and roles.
5. Materials and tools used.
6. Tests or checks.
7. Stops, leftovers, issues.
8. Photos of named points, if any.
9. Next step and restart conditions.

## Questions
- Who is this record for? (archive / customer sign-off / safety)
- Is there a work permit? (yes / no, notes only)
- Are there site photos? (yes / no)

## Rules
- Times, names and points as written on the record.
- A step not done stays "not done".
- Photos that support the verdict only.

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
