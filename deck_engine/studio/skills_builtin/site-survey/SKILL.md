---
name: 工勘报告
description: 现场勘测后整理结论与问题时使用。Site survey report: site facts, measurements, gaps against requirements, actions.
triggers: 工勘, 工勘报告, 现场勘测, 勘测, 机房勘察, site survey
output: any
---
让没去现场的人知道：能不能装、缺什么、谁去补。

## 页面
1. 勘测结论：可实施、有条件可实施或不可实施，附条件。图：文字
2. 基本信息：站点、日期、参与人、勘测范围。图：文字
3. 平面与位置：机柜位置、搬运路线、照片对应点位。图：结构 structure
4. 空间与承重：实测值与要求值。图：对比 compare
5. 供电：可用容量、接口、冗余、接地。图：对比 compare
6. 制冷与环境：方式、能力、温湿度。图：对比 compare
7. 网络与布线：上联、线缆路由、距离。图：结构 structure
8. 搬运与安全：门宽、电梯、坡道、作业许可。图：流程 process
9. 不满足项清单：项目、现状、要求、责任方、期限。图：矩阵 matrix
10. 下一步计划与复勘条件。图：计划 plan

## 问题
- 站点处于什么状态？
  - 现有机房
  - 改造中
  - 新建未完工
- 手上有什么记录？
  - 照片
  - 实测数据
  - 客户提供的图纸
  - 只有口述
- 报告给谁？
  - 内部交付团队
  - 客户

## 规则
- 区分"实测""客户提供""估计"三类数据并标注。
- 没测到的项写"未勘测"，不用设计值代替实测值。
- 照片上的框、圈、箭头都写准确的名字（照铭牌写，例如「PDU-A 12 号空开」），不写「这里」。
- 照片只放与结论有关的；遮挡人脸、门禁卡、屏幕内容。
- 结论保守，条件写清楚。

## Pages
1. Survey verdict: can install, can with conditions, or cannot.
2. Site, date, people, scope.
3. Layout and access, with photo points.
4. Space and load: measured versus required.
5. Power: capacity, sockets, redundancy, earth.
6. Cooling and environment.
7. Network and cabling.
8. Move-in and safety: door width, lift, permits.
9. Gaps: item, as-found, required, owner, date.
10. Next steps and when to survey again.

## Questions
- What state is the site in? (live room / being rebuilt / new and unfinished)
- What records do you have? (photos / measured data / customer drawings / spoken only)
- Who is the report for? (internal delivery / the customer)

## Rules
- Label measured, customer-supplied and estimated values.
- Unmeasured items stay "not surveyed".
- Marks on photos use the name on the plate, not "here".
- Conservative verdict, conditions written out.

## Length
8 to 15 pages.

## 长度
8 到 15 页。
