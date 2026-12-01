# 电动汽车充电灵活性与配电网安全约束有序充电

电气工程硕士论文研究仓库。截至 2026-12-01，已完成 ACN-Data 两站的数据审查、剩余连接时长预测预研及 JPL 电量重建审查。当前候选方向是检验用户申报的延迟与修订、连接时长不确定性对安全约束下逐车充电决策的影响。题目、创新性及调度收益仍待验证。

**[研究主记录与开题材料](docs/research-master-record.md)** 汇总研究边界、数据证据、近邻文献差异、实验计划与待决问题。

## 审查证据

| 报告 | 可核查内容 |
| --- | --- |
| [会话与字段审查](data_audit_report.md) | JPL、Caltech 的样本范围、字段覆盖和快照来源 |
| [申报时点与拔枪偏差](data_availability_timing.md) | 延迟、修改、方向性偏差与个人历史覆盖 |
| [剩余连接时长预测](docs/remaining_connection_prediction_feasibility.md) | 时间外基准、分角色误差与区间覆盖 |
| [剩余请求电量重建](docs/remaining_energy_reconstruction_audit.md) | 电流时序、累计积分假设与末充和占用的区别 |
