# 文献对照矩阵｜未来新增需求预留与当前车辆充电灵活性

核查日期为 2026-12-01。本轮由作者指定九篇文献。以下各表用相同编号对应同一篇论文，题录按 DOI 注册元数据核对。**已确定**限于已查看的题录、摘要、方法节选或全文能直接支持的内容。**待核查**表示需要检查原文公式、实施流程或引用的原始工作。综述中介绍的方法按其综述性质记录。矩阵用于判断重合程度，九篇文献的覆盖面不足以认定研究空白。

## 题录

| 编号 | 作者与卷期年份 | 论文题名 | 期刊、卷、页码或文章号 | DOI |
| --- | --- | --- | --- | --- |
| L1 | Julia B. Gutiérrez-Lopez、Dominik Möst（2023） | *Characterising the flexibility of electric vehicle charging strategies: a systematic review and assessment* | Transport Reviews，43，1237–1262 | [10.1080/01441647.2023.2217519](https://doi.org/10.1080/01441647.2023.2217519) |
| L2 | Simone Striani、Tim Unterluggauer、Peter Bach Andersen、Mattia Marinelli（2024） | *Flexibility potential quantification of electric vehicle charging clusters* | Sustainable Energy, Grids and Networks，40，101547 | [10.1016/j.segan.2024.101547](https://doi.org/10.1016/j.segan.2024.101547) |
| L3 | Weilun Wang、Lei Wu（2024） | *A Semi-Decentralized Real-Time Charging Scheduling Scheme for Large EV Parking Lots Considering Uncertain EV Arrival and Departure* | IEEE Transactions on Smart Grid，15，5871–5884 | [10.1109/TSG.2024.3422330](https://doi.org/10.1109/TSG.2024.3422330) |
| L4 | Chaoran Si、K.T. Chau、Wei Liu、Yunhe Hou（2025） | *Optimal scheduling for electric vehicle charging: A review of methods, technologies, and uncertainty management* | Journal of Energy Storage，131，117500 | [10.1016/j.est.2025.117500](https://doi.org/10.1016/j.est.2025.117500) |
| L5 | Rahul K. Gupta、Sherif Fahmy、Max Chevron、Riccardo Vasapollo、Enea Figini、Mario Paolone（2025） | *Grid-Aware Scheduling and Control of Electric Vehicle Charging Stations for Dispatching Active Distribution Networks: Theory and Experimental Validation* | IEEE Transactions on Smart Grid，16，1575–1589 | [10.1109/TSG.2025.3526477](https://doi.org/10.1109/TSG.2025.3526477) |
| L6 | Xiaowei Wang、Shengyi Wang、Liang Du、Yue Chen（2025） | *Online Hierarchical Aggregate Power Flexibility Characterization of EV Charging Stations With Disaggregation Feasibility Guarantee* | IEEE Transactions on Transportation Electrification，11，13274–13286 | [10.1109/TTE.2025.3593904](https://doi.org/10.1109/TTE.2025.3593904) |
| L7 | Arpana Singh、Uma Nangia、M. Rizwan（2026） | *Real-time flexibility aware electric vehicle charging scheduling for photovoltaic-integrated distribution networks using fuzzy control* | Sustainable Energy, Grids and Networks，47，102459 | [10.1016/j.segan.2026.102459](https://doi.org/10.1016/j.segan.2026.102459) |
| L8 | Lilit Avetisyan、Zifei Wang、Zhen Hu、Feng Zhou、Shan Bao、Jian Hu（2026） | *Workplace EV charging management system: Optimizing for employee convenience and system efficiency* | Transportation Research Part D: Transport and Environment，156，105372 | [10.1016/j.trd.2026.105372](https://doi.org/10.1016/j.trd.2026.105372) |
| L9 | Xiaoyuan Yan、Leyan Chen、Zhonghao Zhao（2026） | *Integrated scheduling and charging rate control for peak load reduction at electric vehicle charging stations* | Energy，366，142626 | [10.1016/j.energy.2026.142626](https://doi.org/10.1016/j.energy.2026.142626) |

## 研究场景、预测与不确定性

| 编号 | 对象与场景 | 预测对象和方法 | 不确定性处理与证据范围 |
| --- | --- | --- | --- |
| L1 | 系统综述不同 EV 充电策略及其灵活性 | 汇总策略特征，单一预测对象或预测器不适用 | 从时间、持续时间、数量和地点比较灵活性。各入选工作如何表示不确定性待逐篇回查。[出版方摘要](https://www.tandfonline.com/doi/abs/10.1080/01441647.2023.2217519) |
| L2 | 哥本哈根工作场所充电集群的历史会话 | 用历史接入、断开和电量比较尽快充电与停车期均摊充电，计算可延后电量等指标 | 已核公式使用给定会话参数，并考察参数敏感性。未知到达批次的需求分布及校准口径待核查。[出版版第 2 节](https://backend.orbit.dtu.dk/ws/files/380181491/1-s2.0-S2352467724002765-main.pdf) |
| L3 | 大型商业停车场，中央运营者与单个充电器协同 | 高斯混合模型描述到达和离开带来的聚合充电需求变化。粗时间粒度滚动估计聚合能量需求 | 上层使用机会约束，下层考虑单车离开不确定性场景。是否单独预测每个到达桶的新增请求电量待核查。[作者机构摘要](https://researchwith.stevens.edu/en/publications/a-semi-decentralized-real-time-charging-scheduling-scheme-for-lar/) |
| L4 | 充电技术、协调架构与优化方法综述 | 按不同未来信息条件梳理调度方法，单一预测对象或预测器不适用 | 总结未来信息可知程度与不确定性管理。具体结论应追溯到被综述的原始模型。[出版方摘要](https://www.sciencedirect.com/science/article/pii/S2352152X25022133) |
| L5 | EPFL 园区主动配电网，含两座充电站、储能、光伏和办公负荷 | 预测 EV 会话需求、光伏和基础负荷。EV 需求用高斯混合模型采样与聚类得到代表场景 | 日前使用多场景计划，实时利用量测与更新预测进行短时域控制。[机构全文，图 7 及实时控制部分](https://infoscience.epfl.ch/bitstreams/b50e018a-8dec-42c1-a135-638a53f9759c/download) |
| L6 | 多站参与的 123 节点多相配电网仿真，站端与配网分层 | 估计可分解的站级及配网级功率可行域。外生新增需求预测对象、预测器待核查 | 依据最新调度指令更新可行域。概率分布、预测误差传播方式待核查。[作者机构记录与摘要](https://research.cuhk.edu.hk/en/publications/online-hierarchical-aggregate-power-flexibility-characterization-/) |
| L7 | 光伏接入的停车场及分区径向配电网 | 用 LSTM 作一小时滚动预测，关注基础负荷和光伏。是否预测后到车辆新增请求电量待核查 | 根据预测置信信息切换处理方式，结合模糊控制更新车辆优先级。误差分布及校准方式待核查。[出版方摘要与方法预览](https://www.sciencedirect.com/science/article/abs/pii/S2352467726003413) |
| L8 | 办公场所员工即时与预约充电，分配充电设施和时段 | 从评论提取偏好用于分配。车辆到达、电量或负荷的预测对象及方法待核查 | 区分即时和预约请求，以偏好和等待容忍度安排服务。随机变量及误差建模待核查。[出版方摘要与方法预览](https://www.sciencedirect.com/science/article/pii/S1361920926001653) |
| L9 | 公共充电站的异质请求、服务窗口、占桩与排队 | 传播各时段的充电设施占用和排队状态分布，联合选择服务窗口及充电速率。外生到达或需求预测器待核查 | 用瞬态排队模型描述随机占用和期望等待，并作全时域验证。预测误差是否独立校准待核查。[出版方摘要与方法预览](https://www.sciencedirect.com/science/article/pii/S0360544226027337) |

## 单车、网络与时间推进方式

| 编号 | 单车充电约束 | 配电网节点电压 | 配电网线路容量 | 滚动优化 |
| --- | --- | --- | --- | --- |
| L1 | 综述，逐车建模口径待回查原始研究 | 待核查原始研究 | 待核查原始研究 | 待核查原始研究 |
| L2 | 逐会话连接窗口、需求电量、车桩功率及站级容量，见第 2 节 | 所核公式的网络边界为站点总容量，节点电压待核查 | 所核公式给出站点接入容量，逐支路热限待核查 | 按分钟执行两种充电规则，逐步推进是否有重优化步骤待核查 |
| L3 | 逐充电器考虑紧迫度、放电可用性和充电动态，单车能量及功率上下限的公式待核查 | 待核查 | 待核查 | 是，上层在粗时间尺度滚动估计，下层细时间尺度决定个体功率 |
| L4 | 综述，逐车硬约束待回查原始研究 | 待核查原始研究 | 待核查原始研究 | 待核查原始研究 |
| L5 | 有。停车窗口、车桩功率与 SOC 递推。离站 SOC 偏差进入惩罚目标 | 有。式 (7a) 规定电压范围 | 有。式 (7b) 限制支路电流，式 (7c) 另限并网点视在功率 | 有。日前计划下实行实时短时域 MPC |
| L6 | 有单车可行分解保证。单车能量、功率和离站要求的精确形式待核查 | 已述模型含网络约束，具体电压界限待核查 | 具体支路热限与计算方法待核查 | 已确认在线反馈，是否采用有限时域滚动重优化待核查 |
| L7 | 单车剩余停留和充电需求进入灵活性评分，离站电量是否为硬约束待核查 | 待核查 | 已述变压器余量，逐支路热限待核查 | 作者将主调度方法明确为免优化求解的模糊控制。滚动更新的是预测窗口 |
| L8 | 含个体请求、偏好和等待约束。SOC、终端电量硬约束待核查 | 待核查 | 待核查 | 在线 MILP 分配已确认，滚动窗口和重优化规则待核查 |
| L9 | 考虑请求服务窗口和速率选择，逐车终端电量或 SOC 硬约束待核查 | 待核查 | 已述站级功率上限，逐支路热限待核查 | 已述全时域检验，在线滚动实施待核查 |

## 已解决的问题、重合点与下一轮核查

“已解决”限于作者在其研究对象和假设下报告的工作。下表最后一列列出会改变本课题定位的核查问题。

| 编号 | 既有工作已处理的问题 | 与本课题的重合 | 仍需阅读全文或追溯原始研究的问题 |
| --- | --- | --- | --- |
| L1 | 系统归纳充电策略的灵活性维度 | 提供界定调节量与持续时间的术语 | 入选论文中哪些区分已连接车辆和未到达需求？其数据与指标如何定义？ |
| L2 | 从逐车会话量化可延后功率、电量及时长 | 单车可调能力与集群容量的联系 | 将事后断开和交付换成决策时可见的申报后，还可实现多少灵活性？需哪些信息？ |
| L3 | 用不确定聚合需求衔接到逐车充电参考，并评估效率和收益 | 最接近“未来需求信息与当前单车调度协调” | 估计的聚合能量是否包含已接入车辆？新到会话如何替换预测量？是否留有逐时容量余量并核验馈线安全？ |
| L4 | 按充电技术、控制方式和未来信息划分调度方法 | 为确定性调度与不确定性处理划定比较范围 | 从引用链找出使用分位数预留、约束回放及用户服务指标的原始研究。 |
| L5 | 将日前预测、配网安全与实时充电控制联合，并给出园区实验验证 | 已覆盖预测、逐车调度、网络硬约束和滚动执行 | 比较多场景计划与单条分位数预留的输入、可用时间和基线。储能协同对结果有何影响？ |
| L6 | 保证聚合功率轨迹可分解为单车可行计划，并向上构造配网可行域 | 直接关联站级容量与逐车可执行性 | 尚未到达的车辆如何进入可行域，离站信息在构造时是否可见？应核对定理假设和约束形式。 |
| L7 | 在光伏变化下用灵活性评分和模糊规则安排逐车优先级 | 动态灵活性、预测信息及网络设备余量已有应用 | 是否为后到批次设置显式预留？预留对象、调节规则和电压及线路限值如何区分？ |
| L8 | 同时考虑员工等待、偏好和办公设施使用效率 | 办公场景下的个体服务与有限容量分配 | 预约何时对运营方可见？已预约的未来个体与尚未接入、身份未知的聚合需求如何区分？ |
| L9 | 结合服务窗口、速率控制和排队状态评价削峰 | 关联当前容量分配、后续占桩和服务效率 | 站级峰值约束如何进入模型？是否计入逐车离站服务及节点越限，如何计量被保留但未调用的容量？ |

**暂定方案。** 优先对读 L3、L5 和 L6，在相同的决策时刻逐项比对预测的车群、输入单位、逐车可行性、网络约束及评价指标。即使技术组合不同，也需以相同信息和物理约束下的 E1、E2 对照判断其决策价值。当前研究状态为**尚未验证的创新候选**。若已有方法已覆盖拟议机制，按[研究方案 V2](research-proposal-v2.md)转向预测信息的决策价值评估。
