---
name: 3D 零件设计说明
description: 设计小零件、支架、外壳，要打印或请人加工时使用。Part brief for 3D printing: use, sizes, material, tolerances, print settings, test.
triggers: 3D 零件设计说明, 零件设计说明, 打印件说明, 3D 打印方案, 3d part brief, 3d design brief
output: any
---
让打印或加工的人不用再问：做什么用、多大、什么料、哪几个尺寸不能错。

## 页面
1. 用途和受力：放在哪里、承多重、会不会热、会不会碰水。图：文字
2. 外形和尺寸：长宽高、孔位、圆角，单位毫米。图：结构 structure
3. 关键尺寸：和别的东西配合的那几个，写公差。图：矩阵 matrix
4. 材料和原因：PLA、PETG、ABS 或金属，各自的限制。图：对比 compare
5. 打印或加工设置：方向、层厚、填充、支撑，预计时间和克数。图：矩阵 matrix
6. 验证：先打哪一小块试配合，怎么算合格。图：流程 process
7. 风险和没试过的：承重、耐热、老化，哪些还没有验证。图：矩阵 matrix
8. 下一步：谁打、什么时候装上试。图：计划 plan

## 问题
- 做来做什么？
  - 支架或固定件
  - 外壳或盖子
  - 工装夹具
  - 模型展示
- 用在什么环境？
  - 室内常温
  - 靠近热源
  - 室外
- 怎么做出来？
  - 自己打印
  - 请人加工
  - 还没定

## 规则
- 尺寸写实测值；没量过的写「未测量」，不估。
- 配合的孔比轴大 0.2 到 0.4 毫米，先打一小块试，写下试出来的数。这是常用起点，不是标准。
- 壁厚写出来：一般不少于 1.2 毫米，受力处加厚或加筋。
- 承重、耐热、绝缘没有试过就写「未验证」；关系到人身安全和带电设备的，不用打印件代替认证件。
- 图上每个箭头写准确的名字，例如「线缆孔 直径 8」，不写「这里」。

## Pages
1. Use and loads.
2. Shape and sizes in millimetres.
3. Fit sizes with tolerances.
4. Material and why.
5. Print or machine settings.
6. How a first piece is tested.
7. Unverified load, heat, ageing.
8. Who prints and when it is fitted.

## Questions
- What is the part for? (bracket / shell / jig / display model)
- Environment? (indoor / near heat / outdoor)
- How is it made? (print here / send out / not decided)

## Rules
- Sizes as measured. Unmeasured stays unmeasured.
- Fit holes start 0.2 to 0.4 mm over the shaft; test a scrap first.
- Unverified strength or heat stays unverified.

## Length
2 to 6 slides, or 1 to 2 pages of a document.

## 长度
2 到 6 页，或 1 到 2 页文档。
