# 代表性文献与待核问题

## 既有讨论的可追溯情况

2026-12-01 建立首版时，仓库中只有初始化 README，可核对的材料中没有此前讨论的题名、DOI 或纪要。首版据此补查了下列四篇原始研究。本轮研究讨论明确指定了九篇文献，按给出的次序登记为 L1–L9。该清单可以追溯到本轮讨论，建档前的书目仍待原始记录补录。

## 首版补充核查的四篇原始研究（2026-12-01）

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

## 首版对候选创新的判断（四篇初筛）

上述研究已经分别处理了车群可行域和受网络约束的调度，也有研究将出行灵活性与电网接纳能力一起量化。下一轮检索应沿这些论文的引文和后续引用，优先找同时报告决策时可用信息、逐车交付和节点越限的工作，逐项比较假设、基线与适用范围。四篇初筛文献不足以判定研究空白。[拟验证的问题与比较设计](research-questions.md)

## 本轮讨论明确指定的九篇文献

表中年份取正式卷期。L1、L4 为综述，其分类可用于检索，具体算法和实验结论需追溯到被引原文。各项约束、已确认的重合之处及待核查问题见[逐篇对照矩阵](literature-gap-matrix.md)。

| 编号 | 作者、年份与正式题名 | 与本题直接相关的内容 |
| --- | --- | --- |
| L1 | Julia B. Gutiérrez-Lopez、Dominik Möst（2023），[Characterising the flexibility of electric vehicle charging strategies: a systematic review and assessment](https://doi.org/10.1080/01441647.2023.2217519) | 系统综述按充电时刻、持续时间、数量和地点分析策略所提供的灵活性。 |
| L2 | Simone Striani、Tim Unterluggauer、Peter Bach Andersen、Mattia Marinelli（2024），[Flexibility potential quantification of electric vehicle charging clusters](https://doi.org/10.1016/j.segan.2024.101547) | 依据工作场所会话与站点接入容量，比较尽快充电和在驻留时段内均摊需求两种策略，估算逐小时可延迟电量。仿真使用历史断开时刻与充电需求。 |
| L3 | Weilun Wang、Lei Wu（2024），[A Semi-Decentralized Real-Time Charging Scheduling Scheme for Large EV Parking Lots Considering Uncertain EV Arrival and Departure](https://doi.org/10.1109/TSG.2024.3422330) | 高斯混合模型描述到离站聚合需求的不确定性。停车场运营方用机会约束滚动估计能量需求，充电器结合车辆离站情景、充电动态与分配到的能量确定功率。 |
| L4 | Chaoran Si、K.T. Chau、Wei Liu、Yunhe Hou（2025），[Optimal scheduling for electric vehicle charging: A review of methods, technologies, and uncertainty management](https://doi.org/10.1016/j.est.2025.117500) | 综述比较充电方式、协调控制架构与不确定性处理方法，可用于查找未来信息可得程度相近的调度基线。 |
| L5 | Rahul K. Gupta、Sherif Fahmy、Max Chevron、Riccardo Vasapollo、Enea Figini、Mario Paolone（2025），[Grid-Aware Scheduling and Control of Electric Vehicle Charging Stations for Dispatching Active Distribution Networks: Theory and Experimental Validation](https://doi.org/10.1109/TSG.2025.3526477) | 在含两座充电站、光伏、储能和办公负荷的园区配网，将充电需求场景、日前计划与实时模型预测控制结合，并开展实验验证。 |
| L6 | Xiaowei Wang、Shengyi Wang、Liang Du、Yue Chen（2025），[Online Hierarchical Aggregate Power Flexibility Characterization of EV Charging Stations With Disaggregation Feasibility Guarantee](https://doi.org/10.1109/TTE.2025.3593904) | 给出站级聚合轨迹可分解至逐车计划、网级功率可分解至满足网络约束方案的保证，并利用已执行的调度指令更新后续灵活性。 |
| L7 | Arpana Singh、Uma Nangia、M. Rizwan（2026），[Real-time flexibility aware electric vehicle charging scheduling for photovoltaic-integrated distribution networks using fuzzy control](https://doi.org/10.1016/j.segan.2026.102459) | 计及剩余驻留时间、充电需求和变压器裕度，结合光伏与负荷预测，以模糊控制安排充电优先级。 |
| L8 | Lilit Avetisyan、Zifei Wang、Zhen Hu、Feng Zhou、Shan Bao、Jian Hu（2026），[Workplace EV charging management system: Optimizing for employee convenience and system efficiency](https://doi.org/10.1016/j.trd.2026.105372) | 面向员工即时与预约充电请求，以多目标优化协调使用者偏好、充电设施利用和峰值负荷。 |
| L9 | Xiaoyuan Yan、Leyan Chen、Zhonghao Zhao（2026），[Integrated scheduling and charging rate control for peak load reduction at electric vehicle charging stations](https://doi.org/10.1016/j.energy.2026.142626) | 联合优化请求时段与充电速率，在站级功率容量和排队条件下比较削峰与等候表现。 |

**L3 和 L5 是评估本课题预测与调度方案时应优先比较的两篇研究。** L3 已将到离站不确定性纳入实时调度，给出了从聚合计划到逐车执行的计算过程。L5 在园区实网同时处理日前充电需求场景、逐车充电动态和实时控制。其电网模型式（7a）约束节点电压，式（7b）约束支路电流，式（7c）约束并网点视在功率。在相同到站信息、车辆需求和馈线工况下，改变离站信息的可用程度或取消站内储能，逐车离站缺电量、节点电压与支路负载会如何变化？须先核对 L3 是否显式建模馈线，以及两篇论文的输入和对照组，再用数据检验这些差异能否成立。[L3 作者机构记录](https://researchwith.stevens.edu/en/publications/a-semi-decentralized-real-time-charging-scheduling-scheme-for-lar/) · [L5 作者机构全文](https://infoscience.epfl.ch/bitstreams/b50e018a-8dec-42c1-a135-638a53f9759c/download)
