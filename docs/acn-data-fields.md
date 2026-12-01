# ACN 审查字段与复算说明

统计单位为官方 API 返回的会话和申报版本。JPL 与 Caltech 分别统计。API 时间以 UTC 解析，接入日期、星期及小时换为 `America/Los_Angeles`（包含夏令时）。本审查的工作日指当地周一至周五，不剔除节假日。[ACN 官方字段表](https://ev.caltech.edu/dataset.html) · [数据集原始论文](https://doi.org/10.1145/3307772.3328313)

| 字段 | 原始含义 | 本次处理 |
| --- | --- | --- |
| `_id`、`sessionID`、`siteID`、`clusterID` | 记录、会话、站点、集群标识 | 按官方站点端点取数，以两个记录键分别核对唯一数。Caltech 编码含字符串及整数，按站点等价编码校验后保留原值。真实记录键、会话 ID 和用户 ID 仅在私有目录。 |
| `connectionTime`、`disconnectTime` | 接入、实际拔枪时刻 | 接入时生成第一个决策行。断开用于事后构造在场窗口、计算实际停留及标签。预测特征不含真实断开时刻。 |
| `doneChargingTime` | 最后一次非零充电时刻 | 单独统计缺失。最后非零取电与拔枪、用户物理离场含义不同。 |
| `kWhDelivered` | 整次会话实交电量（kWh） | 作为事后实测交付与申报作描述性比较。决策特征不读本次会话最终交付量。 |
| `userInputs`、`modifiedAt` | 用户提交的多版本记录、该版本提交时刻 | 版本数取数组长度。修改次数取首报以后的版本数。先按时刻排序，仅使用决策当时可见的版本。同秒记录保留原次序用于追溯，不用数组先后推断两次修改的实际顺序。 |
| `kWhRequested`、`requestedDeparture` | 该版本申报的电量（kWh）和预计离开时刻 | 非空、数值有效、决策时可用三种口径分别统计。有效对须在同一版本内同时有正的有限电量及可解析、晚于接入的预计离站。严格决策口径还要求预计离站晚于当前决策且整版无同秒歧义。 |
| 顶层 `userID`、申报内 `userID` | 会话归属和提交时携带的用户标识 | 全期回顾用顶层 ID。可执行个性化仅使用带时间戳、已可见的申报内 ID，与既往已结束会话的同类 ID 匹配。两个命名空间单列，跨站不拼接用户。 |
| `chargingCurrent`、`pilotSignal` | 实测充电电流与控制导引信号（A），分别有时间戳和数值数组 | 分别检查容器、长度、有限值、时序、有无重复、会话边界与 15 分钟窗口覆盖。导引信号不等同于实测电流。换算 kW/kWh 还需电压、相制、计量侧及相应电气参数。 |

## 汇总表和本地明细

[公开汇总 CSV](../data_audit_summary.csv) 每行给出站点、指标组、分组、指标、数值、单位和参考分母。`fraction_of_denominator` 在可解释的计数指标上记录 0–1 份额。日期、小时偏差、用户数中位数等不强行计算份额。分母为空或为零的比率不解释为零。以下几组口径影响论文使用。

- `coverage` 为曾有相应记录的会话数，`version_timing` 为提交版本数。同一会话能同时有到站前及到站后的版本。`version_count`、`modifications_after_first` 和 `sessions_per_identified_user` 给出精确频次分布。
- `departure_error_*` 的有符号值取实际拔枪减预计离开（小时）。`energy_error_*` 为实交减申报（kWh）。两组均保留长尾。出于命名兼容，电量部分沿用英文分组名，其中的统计量仅描述差值。`first_before_disconnect` 和 `last_before_disconnect` 按拔枪前最早或最晚的可用对应字段选取，`known_at_connection` 仅使用接入前或当时的最后有效对应字段。同一选定时刻该字段有冲突便排除该次配对。
- `calendar_split`、`longitudinal_split` 按各站有接入记录的当地日期排序划分。`declaration_asof` 用当前最新整版，遇到冲突、缺失或预计离站过期分别做标记。与回顾性“曾出现有效版本”口径分开。
- `personal_history` 将首个接入决策和会话内所有决策分开。固定历史只计在训练段结束前已完成且在当前决策前结束的历史会话。滚动历史允许计入当前决策前已结束的后续会话。统计阈值为恰好 0 次以及至少 1、5、10、20 次。按会话计算的覆盖率分母含无法识别者，缺 ID 与零历史分别记账。跨多个阈值的用户人数不相加。
- `timeseries` 的分母是实际抽中的会话或这些会话的 15 分钟在场窗口数。窗口内至少有一个实测时间戳才计作有观测。缺采、事件驱动信号以及停车结束附近的边界记录需分别考察。

私有的 `session_versions.csv.gz` 用于逐会话查看每次提交，`stats.json` 的 `private_users` 给出每位用户的样本数和偏差分布。`asof-features.csv.gz` 与 `asof-labels.csv.gz` 仅通过行键关联，身份对照另存。训练取属于训练段且 `within_temporal_partition=1`、`label_ready_before_next_partition=1` 的行，验证同理。带目标的标签表和身份对照不能作为特征输入。以上文件均可按[处理日志](data-processing-log.md)复建。
