# 代表性文献与待核问题

## 既有讨论的可追溯情况

截至 2026-12-01，目标仓库建档前只有初始化 README，当前可核对材料未给出此前讨论的题名、DOI 或纪要。历史讨论书目暂待补录。取得原始记录后，按“论文、讨论日期与出处、当时的判断、待核问题”逐条登记，并标明与下列论文是否重合。

## 本次补充核查的原始研究（2026-12-01）

### 1. 会话数据中能看到哪些充电需求？

Zachary J. Lee、Tongxin Li、Steven H. Low（2019），*ACN-Data: Analysis and Applications of an Open EV Charging Dataset*，ACM e-Energy。作者发布工作场所充电会话数据，并用其分析用户行为与充电灵活性。

**待核查。** 核查候选站点的用户申报覆盖率及时间戳。`kWhRequested` 和 `requestedDeparture` 分别表示申报电量和预计离开时刻，`modifiedAt` 表示该次输入时间。实际交付电量 `kWhDelivered` 和断开时刻 `disconnectTime` 可用于事后回放。若同一会话有多次申报，应按每次调度时已收到的版本重构输入。[论文](https://doi.org/10.1145/3307772.3328313) · [数据字段](https://ev.caltech.edu/dataset.html)

### 2. 何种聚合计划可以拆分到每辆车？

Nanda Kishor Panda、Simon H. Tindemans（2024），*Efficient quantification and representation of aggregate flexibility in Electric Vehicles*，Electric Power Systems Research，235，110811。论文从单车充电功率和窗口内电量约束推导车群可行轨迹的精确表示。其中一个关键条件是纳入的车辆在整个请求窗口内均接入。参见原文第 2.2–2.3 节。[论文](https://doi.org/10.1016/j.epsr.2024.110811) · [开放全文](https://repository.tudelft.nl/file/File_19641e56-c0d7-4485-b18a-15b6cd1ffb68)

**待核查。** 按窗口长度筛选后能保留多少会话？按申报离站时间安排的轨迹，在车辆提前离开时会产生多大电量缺口？

### 3. 哪些网络约束实际改变逐车充电功率？

Peter Richardson、Damian Flynn、Andrew Keane（2012），*Optimal Charging of Electric Vehicles in Low-Voltage Distribution Systems*，IEEE Transactions on Power Systems，27(1)，268–279。作者在住宅低压配电网中按时段优化逐车充电功率，考虑电压及变压器、主干电缆的负载限制，以增加给定时段内交付的电量。原文假设低谷期开始后没有新增接入，车辆充满前保持连接。[论文](https://doi.org/10.1109/TPWRS.2011.2158247)

**待核查。** 目标场景有多少车辆在低谷期开始后才接入，或在充满前拔枪？总交付电量相近的方案是否产生不同的逐车离站缺电量分布？

### 4. 电网接纳容量与节点运行约束分别能说明什么？

Ge Chen、Nima Rashgi Shishvan、Zhaomiao Guo、Junjie Qin（2025），*Quantifying spatiotemporal charging flexibility of electric vehicles as virtual grid assets to accelerate sustainable energy transition*，Cell Reports Physical Science，6(11)，102905。作者结合出行、充电设施与县域接纳容量数据，利用虚拟电池和虚拟线路表示充电负荷的时间与空间迁移。其电网表示使用县域聚合有功功率上限。[论文及模型局限](https://doi.org/10.1016/j.xcrp.2025.102905)

**待核查。** 在县域有功功率上限相同的条件下，改变接入节点与基础负荷分布后，哪些节点电压或支路负载会先达到限值？需要哪些馈线数据才能复算？

## 与候选创新的关系

上述研究已经分别处理了车群可行域和受网络约束的调度，也有研究将出行灵活性与电网接纳能力一起量化。下一轮检索应沿这些论文的引文和后续引用，优先找同时报告决策时可用信息、逐车交付和节点越限的工作，逐项比较假设、基线与适用范围。四篇初筛文献不足以判定研究空白。[拟验证的问题与比较设计](research-questions.md)
