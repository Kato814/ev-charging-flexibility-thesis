# V6.0 文献对照与研究定位

本文件只用于确定 V6.0 的研究方法参照和对照关系。下列文献代表不同研究路线；“已有研究”意味着相关技术路线已有公开工作，不意味着后续不能在模型、算法或应用问题上继续改进。

## 一、主要研究路线

| 研究路线 | 代表研究 | 已覆盖的内容 | V6.0 可进一步开展的工作 |
|---|---|---|---|
| 单车时间与能量灵活性预测 | Huber et al. (2020), *Probabilistic forecasts of time and energy flexibility in battery electric vehicle charging* | 单车停车时长和能量灵活性的概率预测 | 将单车行为概率进一步映射为多车集群的物理一致性灵活性边界 |
| ACN 行为特征与预测 | Genov et al. (2024), *Forecasting flexibility of charging of electric vehicles: Tree and cluster-based methods* | 基于 ACN 的到达、停车时长和充电需求预测 | 从单车会话变量预测扩展到集群功率—能量边界的多任务概率预测 |
| 集群灵活性量化 | Striani et al. (2024), *Flexibility potential quantification of electric vehicle charging clusters* | 工作场所集群灵活性潜力指标与敏感性分析 | 研究不确定行为下多时间尺度灵活性包络和网络可行边界 |
| 集群灵活性聚合 | Panda & Tindemans (2024), *Efficient quantification and representation of aggregate flexibility in Electric Vehicles* | 单车可行域到集群聚合可行域的高效表示 | 比较精确 Minkowski Sum、Zonotope 和可分解内近似，并加入动态连接行为场景 |
| 灵活性预测与优化 | Wu & Xiang (2026), *Integrated deep learning framework for electric vehicles' flexibility forecasting and optimal dispatch* | 预测集群功率/能量边界和 Energy Jump，并用于经济调度 | 研究物理约束多任务概率预测、动态多源不确定性和节点级网络约束耦合 |
| 意外离开与灵活性聚合 | Su et al. (2026), *An inner approximation aggregation of electric vehicles considering uncertain dynamic characteristics of users* | 根据意外离开风险调整单车灵活性区域，并进行内近似聚合 | 研究预测边界的概率校准、不同时间尺度轨迹可兑现性及配网安全约束 |
| 概率保证可行域 | Hu et al. (2026), *Enhancing grid balancing services from electric vehicle aggregators under uncertainty: A probability-guaranteed feasible region approach* | 不确定性下的聚合商概率可行域 | 研究行为场景驱动的集群灵活性预测与配电网约束下的动态可行域 |
| 预测与网络滚动调度 | Xu et al. (2026), *Forecast-Informed Rolling Conformal Robust Scheduling of Source–Load–Storage Systems With Electric Vehicle Flexibility* | 概率预测、轨迹校准、EV 服务约束和配电网滚动调度 | 进一步将未来车辆行为不确定性纳入集群灵活性预测和滚动网络优化 |

## 二、V6.0 的研究切入点

V6.0 不以“首次使用某个算法”为创新标准，而是围绕以下三个可验证的改进目标组织研究：

1. **随机数据层：** 使用真实行为统计校准的多变量相关性蒙特卡洛场景生成方法，避免独立抽样造成不合理车辆行为组合，并提供完整仿真物理状态。
2. **预测模型层：** 设计具有多任务输出、概率分位数和物理一致性约束的灵活性预测模型，联合预测功率、能量边界和动态能量变化。
3. **电力系统层：** 将预测的集群灵活性边界与配电网节点电压、支路热容量和变压器容量约束结合，研究理论灵活性与网络可行灵活性的差异，并验证滚动优化收益。

## 三、需要开展的直接对照

- 与单任务预测比较多任务共享结构的作用。
- 与无物理损失模型比较物理一致性约束的作用。
- 与独立抽样比较 Copula/条件相关场景生成的作用。
- 与精确 Minkowski Sum 比较 Zonotope 和内近似的计算效率及可分解性。
- 与确定性灵活性调度比较概率灵活性场景调度的经济性、服务性和网络安全表现。
- 与无网络约束调度比较节点电压、支路热限和变压器约束对灵活性利用的限制。

## 四、参考文献核查原则

文献题录、卷期、页码、DOI 和具体公式在正式论文引用前须以出版社页面或作者公开全文再次核对。对于仅能访问摘要或机构题录的研究，不将未核实的算法细节写成确定事实。研究方法可以借鉴和改进，但必须准确说明相对已有工作的具体差异。
