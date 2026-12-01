# 硕士论文研究主记录

**研究证据截至 2026-12-01，研究定位于 2026-12-02 按 V4.1 修订。暂定题目为《考虑用户信息动态可用性与车辆充电连接时长不确定性的配电网安全约束电动汽车有序充电优化研究》**，待导师审定。已确定的优化定位是**经济性与配电网安全性协调**。分时电价作为外部购电价格体现在研究目标、对照与评价中。本文统一记录当前方向，四份技术审查报告保留各自的快照和方法。

**核心问题。** 工作日办公场所车辆陆续接入，电量请求与预计离开时间可能迟报或改报，实际拔枪也可能早于用户给出的期限。站端怎样依据当时已收到的信息评估连接中断风险，在满足节点、支路和变压器安全边界以及可行的用户服务要求后，利用外部分时电价安排逐车充电？需要比较同一批车辆的期限内服务、集群购电成本与网络可行性，并识别预测无收益或过度保守的工况。

本文用**公开数据统计**标记由历史观测计算的量，用**模型预测结果**标记时间外测试得分，用**仿真假设**标记将来必须设定的参数和反事实状态。**研究判断**给出当前取舍，**待验证的创新候选**与**待核查**均保留被后续证据推翻的可能。已完成的工作止于数据审查和预测预研，调度实验列为开题计划。

## 一、研究背景、边界与方向演变

同批办公车辆可能在低价开始时同步提高充电功率。即使全站购电支出下降，接入位置、基础负荷与支路额定值仍决定末端电压和热裕度。若用户请求尚未提交，站端只能依据已发生的连接事件与设备能力安排首个时段。补报、提前拔枪、延后占桩又会分别改变服务义务、可执行时长与端口占用。分时移峰的价值须与这些实际信息条件、逐车服务及网络安全一起评价。

| 研究阶段 | 当时的设想 | 保留、调整及其理由 |
| --- | --- | --- |
| 初探、方案 A/B | 从充电负荷预测与需求响应出发，比较多站时空预测和面向网络安全的有序充电 | 多站图模型的学习成本较高，与逐车决策联系较弱，暂缓 A。保留 B 中逐车服务与馈线安全的结合。 |
| V2 | 在单一集群预测尚未到达车辆的**新增聚合电量**，通过预留功率协调已接入车辆 | 当时区分既有与未来车辆，到车后撤销相应预测预留，避免重复计量。新增 kWh 到分时 kW 的映射未经验证，Sone 等已研究需求不确定性与容量预留。未使用的预留不计入执行负荷、电费或网损。原 E0–E6 仅为当时的预案。该路线归入历史。[原 V2 记录](https://github.com/Kato814/ev-charging-flexibility-thesis/blob/7e3c3d504bf378187afeb5987a3f7745050860e3/docs/research-proposal-v2.md) |
| V3 | 由固定离开申报转向个体偏差与未知拔枪时刻 | 历史偏差修正、EDF 和未知断开时刻的预测控制已有直接对照。保留有符号偏差、申报版本和每次决策当时的信息。 |
| V4.1 当前候选 | 以外部分时购电价安排逐车充电，在配电网硬约束下检验连接风险信息的增量价值 | 四轮审查支持按时点重建申报及评价连接预测。策略间交付量须分别仿真递推。以同一服务尺度比较经济性、网络可行性和缺电，保留零收益或负收益。 |

**已确定的范围。** 电气工程硕士论文，使用公开数据。研究工作日园区/办公场所单一充电集群的单向 G2V。JPL 优先作为主站，Caltech 作为周末与信息缺失对照，并预留跨站验证，各站分开报告。IEEE 33 节点只作典型径向配网。保留概率预测，优先采用确定性滚动优化。V2 中的未来新增车辆仍可作历史比较，未来车辆的身份、SOC 和离开时刻均不作已知输入。

**暂定方案。** 15 分钟为初始调度间隔，到站、首次完整申报和有效修改保留事件时间。单一运营方采用集中式确定性滚动优化。场景随机优化、分布鲁棒优化、强化学习及新预测网络均在研究范围之外。成熟的分位数模型、DistFlow 或 SOCP 可作为方法选择，最终参数、校准及求解设置待验证。

### 经济性与配电网安全性如何协调

| 层次 | 在调度中怎样处理 | 需要报告的量 |
| --- | --- | --- |
| 配电网安全 | 节点电压、支路热限与变压器容量作为硬约束。安全可行性优先于价格信号。 | 最低电压、最大负载率、越限幅度、时长及不可行时段。 |
| 用户服务 | 对有有效申报的车辆优先在用户给出的期限内交付所请求的电量。若支持的连接窗口、车桩能力或网络边界使请求不可行，保留原请求并显式记录。 | 期限内完成率、拔枪时欠交 kWh、不可行原因；缺报单列。 |
| 经济运行 | 给定网络可行域和可实现的服务水平，最小化集群按外部 TOU 时段计量的购电成本。 | 总购电成本、会话平均成本，以及对应的交付量与时段。 |
| 其他运行指标 | 网损、峰值负荷和电压偏差用于评价，必要时作为次级目标。 | 日网损、日峰及其发生时刻、电压偏差。 |

电量不足单独计量，不能由低价抵销；安全越限也不与电费作任意加权交换。电价待定。正式算例须记录地区、有效年月、用户类别、计价时段、币种及单位，并注明是否仅计电量费，另列需量费、固定费用或零售服务费的处理。可查南加州爱迪生历史费率表核对同期商业客户适用条件，尚无 JPL 实际购电合同证据。若使用假设电价，则标明假设并改变峰谷价差和时段复算。[SCE 2021 年历史费率目录](https://www.sce.com/regulatory/regulatory-information/tariff-books/historical-rates/historical-rate-schedules-for-2021)

### 既有手稿可借用哪些基础方法

Shiting Cui、Wenqiang Tao、Zuogang Guo、Jun Wu、Hongkun Chen、Zixuan Liu 的 *A joint active–reactive pricing-driven interaction framework between the distribution network and the charging cluster* 以 DSO 为上层，通过 Stackelberg 交互制定有功和无功价格。下层光伏充电站与光伏换电站响应价格，再用 Nash 协商分配内部共享收益。论文采用 Kriging 辅助外层搜索、预测校正 PCM-ADMM 协调内层，以改进 IEEE 33 节点等算例考察双向充放电。以下已按用户提供的原稿章节、式号与表号核对；发表题录和 DOI 待核查。

| 原稿位置及依据 | 本课题可借用的做法 | 使用前的改造或核查 |
| --- | --- | --- |
| §2.2(2) 式 (9)–(11)，停车矩阵、充放电能量状态、连接窗内的功率和离开能量要求 | 维护当时已接入的车辆、逐车充电功率上限与状态递推，按有效申报规定服务 | 去除放电变量。区分电池侧和电表侧，按实际连接的步长和效率，以各策略已执行功率递推仿真交付。改报后更新请求余额；缺报保持未知，最终交付量不能反推当时 SOC。 |
| 表 2 的 S4 为传统 TOU 与有功 V2G 对照；附表 A4 给出算例买卖电价 | 借用按时段累积购电成本的思想，价格由外部给定 | A4 仅为原算例。此处采用单向购电，移除售电、有功/无功市场结算、共享网络费与多运营方成本。本节原稿的 S4 与第四节本课题的 S4 含义不同。 |
| §2.4 式 (16)–(17)，支路有功/无功平衡、压降、节点电压及支路电流边界，采用 Branch-flow OPF 和 SOCP 松弛 | 单一集群作为接入节点的 G2V 有功负荷，考虑典型网的电压、热限与变压器容量；用 AC 潮流复核 | 核对支路方向、无功符号、设备功率因数与独立额定值。无功量按物理负荷处理。原稿表 5 前的松弛残差及 AC 回代误差仅适用于原稿工况，新案例须独立检验。 |

本课题仅涉及单一集群运营者，因此排除 Stackelberg 与 Nash 博弈、有功—无功联合定价、四象限控制、V2G、光伏/储能/换电站及内部能源共享，也无需外层 Kriging 搜索或分布式 PCM-ADMM。以上是既有基础方法；使用原稿公式、图表或文字时须按学校规范引用并标明改造之处。

## 二、公开数据、决策信息与已有预测证据

### 申报在什么时候可用

下表日期按站点当地接入日，JPL 覆盖 2018-09-05 至 2021-09-13，Caltech 覆盖 2018-04-25 至 2021-09-13。工作日按周一至周五。全期覆盖、测试期覆盖和事后条件覆盖描述三个不同总体。

| 公开数据统计与分母 | JPL | Caltech |
| --- | ---: | ---: |
| 官方会话总数 | 33,638 | 31,424 |
| 工作日 / 周末 | 32,753 / 885 | 26,616 / 4,808 |
| 历史上曾在同一版填入正电量和晚于接入的预计离开，占全站 | 31,445（93.48%） | 16,387（52.15%） |
| 接入时最新无歧义整版的两项均有效，占全站 | 6,716（19.97%） | 2,875（9.15%） |
| 接入后 5 分钟内曾经可用，占全站 | 30,841 / 33,638（91.68%） | 15,903 / 31,424（50.61%） |
| 同一分子，占最终曾提交有效双字段的会话 | 30,841 / 31,445（98.08%） | 15,903 / 16,387（97.05%） |
| 测试期第 5 / 第 15 分钟**当时可用**，占该站全部测试会话 | 3,664 / 3,914（93.6%）。3,683 / 3,914（94.1%） | 2,137 / 2,391（89.4%）。2,099 / 2,391（87.8%） |

全期“曾经可用”按首次可用时刻累计。测试期固定时点要求车仍连接、最新申报无冲突且预计离开仍在未来，已拔枪会话计入分母。Caltech 测试期第 5 到第 15 分钟，当时可用率下降，但同期累计曾可用率从 89.7% 升至 90.2%。不能在到站时按“最终有申报”筛车。[基础审查](../data_audit_report.md) · [累计口径与分母](../declaration_availability_timing.csv) · [固定时点及分区统计](../prediction/results/information_validity.csv)

### 提早拔枪、延后拔枪和申报修改

**公开数据统计。** 定义 `Δt = disconnectTime − requestedDeparture`，单位为分钟。负值表示提前拔枪，正值表示延后拔枪。以在拔枪前提交、提交时仍指向未来、无歧义的**第一条有效离开申报**配对，不要求同版有请求电量。下列比例以该站配对会话为分母。

| 首报与拔枪的配对结果 | JPL | Caltech |
| --- | ---: | ---: |
| 配对数、偏差中位数 | 31,397，+22.95 分 | 16,361，+21.08 分 |
| 提早 / 延后拔枪 | 39.51% / 60.48%（同秒 1 次） | 40.59% / 59.41%（同秒 0 次） |
| 提早至少 60 分钟 | 24.66% | 26.55% |
| 工作日 12–17 时到站 / 周末到站的中位偏差 | −16.3 / −18.4 分 | −7.9 / −23.3 分 |

提前拔枪是否造成服务损失取决于当时有效请求及实际或模拟交付。延后占桩也不授予推迟服务期限的权限。方向与用户群、到达时段有关，仅报告 MAE 会丢失这一信息。[方向性审查](../data_availability_timing.md) · [按首报、末报与时段的统计](../departure_mismatch_direction.csv)

JPL 有 5,525 个会话出现 9,601 次后续提交，Caltech 为 2,319 个会话、4,050 次。距接入的中位时间分别为 59.42 和 13.83 分钟。按有效末充时刻之前 / 同秒 / 之后 / 无法判断计，JPL 为 5,472 / 2 / 1,610 / 2,517 次，Caltech 为 2,993 / 2 / 621 / 434 次。后续提交包括重复原值，只有能确认电量或期限发生变化时才归为有效改值。每次回放以 `modifiedAt ≤ t` 的最新整版为准，同秒冲突、字段失效或过期须标注。历史用户特征仅可取当时已知身份且在决策时刻**严格之前**结束的会话。[用户修改统计](../user_revision_analysis.csv) · [个性化历史覆盖](../personalization_feasibility.csv)

### 剩余连接时长的预测能说明什么

**模型预测结果。** 历史标签为 `disconnectTime − decision_time`。两站按本地日期顺序划分训练、验证和测试，保留整次会话，排除一条跨越训练与验证边界的 Caltech 会话。65,061 个建模会话共产生 1,744,493 个去重决策时点。下表为既有预研的测试结果，按会话等权，原报告另列决策等权结果。模型以站点条件经验分位数为主要对照，用户历史分位数可按验证期确定的门槛回退。

| 时间外预测指标 | JPL | Caltech |
| --- | ---: | ---: |
| P10/P50/P90 平均 Pinball，站点条件基线 → LightGBM（h） | 0.607 → 0.543 | 0.462 → 0.400 |
| LightGBM P50 MAE（h）| 1.73 | 1.33 |
| 中央 80% 区间覆盖，所有决策 / 仅到站 | 76.5% / 72.6% | 81.5% / 85.9% |
| P10 / P90 经验覆盖（观测值落在该分位数以下的比例） | 10.2% / 86.7% | 14.5% / 95.9% |
| 到站申报完整率，训练 → 测试 | 8.9% → 81.6% | 2.2% → 78.3% |

JPL 到站时，LightGBM 的 MAE 为 2.71 h，站点条件基线为 2.69 h。总体得分改善没有延伸到该组。Caltech 上中央覆盖接近名义值，两端却均有偏移。研究需要单独的验证期校准，并在时间外按站点、到站、首次完整申报、修改、后续格点和信息状态报告覆盖、宽度及样本量。至今没有比较调度收益，未经独立校准的分位数也无法充当服务或电网安全保证。[预测预研](remaining_connection_prediction_feasibility.md) · [评价表](../prediction/results/forecast_metrics.csv) · [时间漂移](../prediction/results/arrival_drift.csv)

### 充电活动、请求余额与电量真值

**公开数据统计与条件估计。** JPL 测试集 3,914 个会话中，3,445 个有可用的电流和导引信号，181 个仅有电流，173 个仅有导引，115 个两者均无。官方返回字段没有同期累计电表、区间电能、实测有功功率、电压、功率因数或相线配置。ACN-Sim 的 208 V 单相跨 AB/BC/CA 可作端口建模参考，实际 JPL 馈线连接图仍无同期验证。

在**单相 208 V、功率因数 1、电流最多向前保持 60 秒**的假设下，3,626 个共同可比会话的积分终值与 `kWhDelivered` 的 MAE 为 0.607 kWh。全程有读数支撑的 237 个会话为 0.233 kWh。终值吻合不能校准中途前缀。在 97,205 个接入后调度格点中，92,121 个有正请求，仅 5,691 个（占正请求格点的 6.18%）具有从接入起连续支撑的电流前缀。有些缺段只有几秒，但其影响依赖假定功率上限。真实 SOC、未申报需求及全测试期逐时真实剩余电量均缺乏相应真值。[能量重建审查](remaining_energy_reconstruction_audit.md) · [终值积分](../energy_audit/results/energy_reconstruction.csv) · [决策时点余额](../energy_audit/results/decision_energy.csv)

**字段的用途决定哪些量可以进入调度。** `connectionTime` 是接入事件。`requestedDeparture` 是当时申报的服务期限，`kWhRequested` 是该版会话请求电量。`disconnectTime` 只在事件发生时表示拔枪，可事后作连接结束标签，停车场真实驶离未被观测。`doneChargingTime` 是元数据所记最后一次检测到非零电流的时刻，只作事后分层，时序缺测时不能判定该秒电流。`kWhDelivered` 是整次最终交付量。以上事后量不得作为本次会话的在线预测特征。对元数据末充有效的同一批 JPL 决策，原连接模型的 80% 区间对连接结束覆盖 76.4%，改评距末充时间仅 49.4%。连接占用、正在充电、剩余需求和经用户授权的服务期限需各自评价。[ACN 字段](acn-data-fields.md) · [预测字段](../prediction/data/fields.md) · [电量字段与假设](../energy_audit/fields.md)

## 三、国内外研究现状与文献差异

**一、充电需求、连接时长与用户行为预测。** 研究对象从站级需求延伸至单次会话。Lee 等区分了用户填写和历史交付，Kreft 等在住宅数据上量化了用户异质性。Zhang 等用历史会话估计办公充电偏好。对本课题，先核对论文预测的是总连接时长、当前剩余时长、申报意图还是交付量，再比较各决策时刻可见的特征与校准证据。

**二、车辆灵活性量化与用户异质性。** Striani 等用工作场所会话估计可延迟电量，Panda 等从逐车约束构造聚合轨迹，Xiaowei Wang 等进一步研究网络下的可分解性。同样的空闲停车时长可能对应未申报、已经充足或仍有有效请求。需要检验提前拔枪和修订请求对逐车兑现的影响，分别核算可调功率、持续时间与欠交电量。

**三、缺报、异步提交和修订下的在线调度。** Tucker 等使用仍连接的信息更新离站情景，Nijenhuis 等支持网页改报与重排，EnOptiMine 在 JPL 分析修订并用历史偏差修正 EDF。待比较的是同秒冲突与历史样本如何冻结、期限怎样结算，以及预测随决策角色变化时能否保持校准。

**四、分时电价与配电网安全约束下的经济有序充电。** Bailey 等提供低价时段同步充电的住宅实验依据；Lilienkamp 与 Namockel 比较价格下的配网限充；Gupta 等研究含节点电压与支路电流约束的实时控制；Hou 等将价格、聚合灵活性与 33 节点滚动协调相连。Gabriele、Zhu 等还考察预测如何服务下游决策。对办公集群，需在同一外生电价、网络与用户服务口径下分离价格、网络限制和连接风险信息的作用。下表是定向核查集，覆盖范围仍待引文追踪。

### 综述与灵活性量化

| 文献（题名链接至 DOI） | 已核范围与已有工作 | 对本课题仍需核查的差异 |
| --- | --- | --- |
| Julia B. Gutiérrez-Lopez、Dominik Möst，2023，Transport Reviews。[Characterising the flexibility of electric vehicle charging strategies: a systematic review and assessment](https://doi.org/10.1080/01441647.2023.2217519) | **出版方摘要。** 从时间、持续期、数量和位置比较充电灵活性。研究本身是一项系统综述。 | 逐车在某一窗口能兑现多少调节量，需要回到入选原始研究核查。 |
| Simone Striani 等，2024，Sustainable Energy, Grids and Networks。[Flexibility potential quantification of electric vehicle charging clusters](https://doi.org/10.1016/j.segan.2024.101547) | **作者机构全文，第 2 节。** 用工作场所历史会话比较尽快充电和在驻留期均摊充电，估算集群可延迟电量，并改变接入容量与车辆参数。 [核查来源](https://orbit.dtu.dk/en/publications/flexibility-potential-quantification-of-electric-vehicle-charging/) | 给定驻留窗口下的集群结果如何迁移到会话中途改报或提前拔枪？ |
| Chaoran Si 等，2025，Journal of Energy Storage。[Optimal scheduling for electric vehicle charging: A review of methods, technologies, and uncertainty management](https://doi.org/10.1016/j.est.2025.117500) | **出版方摘要与章节节选。** 按协调架构、未来信息的可得程度和不确定性管理方式梳理调度方法。 | 涉及实时信息修订的算法及其网络边界须追溯到被引原始工作。 |
| Andrzej Bielecki 等，2026，Energies。[Models for Forecasting Electric Vehicle Charging Demand—A Review](https://doi.org/10.3390/en19215219) | **出版全文，方法综述。** 比较不同尺度的充电需求预测及概率输出，提供按应用选择预测目标的背景。 [核查来源](https://www.mdpi.com/1996-1073/19/21/5219) | 站级负荷区间与逐车条件连接时长的校准和调度用途需分别评价。 |

### 会话、在线调度与网约束的近邻研究

| 文献（题名链接至 DOI） | 已核范围与已有工作 | 对本课题仍需核查的差异 |
| --- | --- | --- |
| Zachary J. Lee、Tongxin Li、Steven H. Low，2019，ACM e-Energy。[ACN-Data: Analysis and Applications of an Open EV Charging Dataset](https://doi.org/10.1145/3307772.3328313) | **作者全文，第 2、4–5 节。** ACN 会话区分用户填写与测量。论文使用到站、持续时间和交付量进行群体或个体建模。 [核查来源](https://ev.caltech.edu/assets/pub/ACN_Data_Analysis_and_Applications.pdf) | 会话中途如何利用改报？应分别对拔枪与末充两个标签评价，并按决策角色核查校准。 |
| Nathaniel Tucker、Mahnoosh Alizadeh，2022，IEEE SmartGridComm。[A Deployable Online Optimization Framework for EV Smart Charging with Real-World Test Cases](https://doi.org/10.1109/SmartGridComm52983.2022.9961029) | **作者全文，第 II–III 节及算法 1。** 支持缺报，仍连接时剔除已过候选离站情景，在变压器容量约束下每步重算逐车功率并执行当前步。 [核查来源](https://nathanieltucker.github.io/SmartGridComm_2022_ntucker_06_july22_606.pdf) | 需在相同可见信息下对照情景更新与版本回放，比较服务期限、提前拔枪风险和馈线校验。 |
| Markus Kreft 等，2024，Applied Energy。[Predictability of electric vehicle charging: Explaining extensive user behavior-specific heterogeneity](https://doi.org/10.1016/j.apenergy.2024.123544) | **作者机构全文。** 英国住宅 Electric Nation 的个体记录显示时长与交付量可预测性存在用户差异，过夜连接是重要分层。 [核查来源](https://fis.uni-bamberg.de/server/api/core/bitstreams/29c6ee92-73ee-4e67-a1d7-2b04055696b2/content) | 过夜类别何时可知？住宅观察能否迁移至办公站的会话内剩余时长？ |
| Weilun Wang、Lei Wu，2024，IEEE Transactions on Smart Grid。[A Semi-Decentralized Real-Time Charging Scheduling Scheme for Large EV Parking Lots Considering Uncertain EV Arrival and Departure](https://doi.org/10.1109/TSG.2024.3422330) | **作者机构摘要。** 用 GMM 表达聚合到离站不确定性，上层粗粒度滚动机会约束，桩端根据离站情景与紧迫度决定细粒度功率。 [核查来源](https://researchwith.stevens.edu/en/publications/a-semi-decentralized-real-time-charging-scheduling-scheme-for-lar/) | 需复核逐车能量约束、版本修订及节点电压/支路热限的原文公式。 |
| Su Pyae Sone 等，2024，IEEE Transactions on Intelligent Transportation Systems。[Robust EV Scheduling in Charging Stations Under Uncertain Demands and Deadlines](https://doi.org/10.1109/TITS.2024.3466514) | **机构出版全文，第 III 节、算法 1–2。** 从 Caltech 到站模式构造合成数据。预测逐时到站数量及上界，以离线 MILP 与在线截止/装箱规则降低最大同时充电数。 [核查来源](https://oulurepo.oulu.fi/handle/10024/52328) | 模型生成的截止裕度与真实版本化申报有何差异？容量以并发会话衡量时，如何比较馈线安全？ |
| Bart Nijenhuis、Gerwin Hoogsteen、Johann L. Hurink，2025，Sustainable Energy, Grids and Networks。[Congestion-aware multi-objective scheduling and control for a user-centered EV charging hub](https://doi.org/10.1016/j.segan.2025.101656) | **机构出版全文，第 3.2、4.2–4.3 节。** 仿真采用办公场所模式，现场示范允许网页改报或退出。策略采用历史停留均值减一个标准差和能量均值加一个标准差。15 分钟计划叠加区间内控制，考虑 PCC 和内部馈线容量。 [核查来源](https://ris.utwente.nl/ws/portalfiles/portal/499572089/1-s2.0-S2352467725000384-main.pdf) | 到离站及偏差可触发重算。需对照下文的事件分组校准、馈线功率边界与节点级潮流。 |
| Rahul K. Gupta 等，2025，IEEE Transactions on Smart Grid。[Grid-Aware Scheduling and Control of Electric Vehicle Charging Stations for Dispatching Active Distribution Networks: Theory and Experimental Validation](https://doi.org/10.1109/TSG.2025.3526477) | **作者机构全文，式 (3)、(7a–c) 及图 7。** 园区两站、储能、光伏与办公负荷。日前 GMM 场景经聚类。实时 MPC 使用车桩信息与量测，明确约束节点电压、支路电流和并网点视在功率。 [核查来源](https://infoscience.epfl.ch/bitstreams/b50e018a-8dec-42c1-a135-638a53f9759c/download) | 日前场景范围与逐车事件级分位校准有何对应？没有实时 SOC 时的服务义务如何复现？ |
| Xiaowei Wang 等，2025，IEEE Transactions on Transportation Electrification。[Online Hierarchical Aggregate Power Flexibility Characterization of EV Charging Stations With Disaggregation Feasibility Guarantee](https://doi.org/10.1109/TTE.2025.3593904) | **IEEE 摘要及章节目录。** 站级可行功率区域可分解到车辆，再由配网侧推导满足网络约束的范围。在 123 节点多相网络测试调度反馈。 | 逐车截止是事前给定还是时变申报、支路界限及重优化的确切形式待核。 |
| Anukriti Tripathi 等，2026，Energies。[EnOptiMine: Energy Optimization Framework for Electric Vehicles Through Object-Centric Process Mining](https://doi.org/10.3390/en19122944) | **出版全文，第 4、6.2、8 节。** EnOptiMine 从 JPL 申报中识别首报与改报，比较申报与拔枪，利用个人历史偏差和可靠度修正 EDF。 [核查来源](https://www.mdpi.com/1996-1073/19/12/2944) | 比较选取版本、误差符号和再确认仿真的事后信息。该文为拟复现的偏差修正基线提供依据。 |
| Giuseppe Gabriele 等，2026，ACM e-Energy。[Forecasting What Matters: Decision‑Focused RL for Controlled EV Charging with Unknown Departure Times](https://doi.org/10.1145/3744255.3811736) | **作者机构全文，第 2–4 节、表 1。** 根据时段及能量状态预测总连接时长，再减去已连接时长，预测器与 SAC 联合训练，报告充电费用和未满足量。医院用户数据用于拟合生成模拟会话。 [核查来源](https://imec-publications.be/server/api/core/bitstreams/434c7d0a-5c19-4a55-b027-40f997b5ff26/content) | 点预测的决策价值已有验证案例。需比较已知到站总需求假设、按事件的区间校准和多车网络限制。 |
| Arpana Singh 等，2026，Sustainable Energy, Grids and Networks。[Real-time flexibility aware electric vehicle charging scheduling for photovoltaic-integrated distribution networks using fuzzy control](https://doi.org/10.1016/j.segan.2026.102459) | **出版方摘要与方法节选。** 含光伏的停车场将短期 LSTM 预测、车辆状态和模糊控制用于逐时隙调度，并约束变压器容量。 [核查来源](https://www.sciencedirect.com/science/article/abs/pii/S2352467726003413) | 导入本题时，应分别核查预测对象、逐车期限是否硬约束，以及支路/节点约束的具体形式。 |
| Giwoong Han、Young-Jin Kim，2026，IEEE Transactions on Smart Grid。[Time-Efficient and Tractable DRCC-Based Optimal Operation of EV Charging Stations Under Uncertainty](https://doi.org/10.1109/TSG.2026.3681939) | **IEEE 登记题录，卷期 17(5)。** 面向不确定条件下充电站运行的分布鲁棒机会约束（DRCC）方法，为复杂优化路线的对照。 | 歧义集的参数、个体截止信息及网络约束的方程待阅读全文。此路线不列为必复现模型。 |
| Su P. Sone 等，2026（2025 在线），IEEE Transactions on Intelligent Transportation Systems。[A Cost-Efficient Approach to Managing Simultaneous Charging Sessions in Large-Scale EV Stations](https://doi.org/10.1109/TITS.2025.3629616) | **机构出版全文，成本函数及数值算例。** 以贝叶斯神经网络预测到达率均值与上界，结合时变排队、并发服务容量和等待成本决定预留。 [核查来源](https://oulurepo.oulu.fi/bitstream/handle/10024/59183/nbnfioulu-202511136705.pdf?sequence=1) | 到达率上界如何映射为预留成本已有依据。其排队目标与已接入用户的逐车申报兑现须分开。 |
| Piersilvio Marcolin 等，2026，World Electric Vehicle Journal。[Characterizing Flexibility Potential and Activation Effects of a Workplace EV Charging Facility from a CPO Perspective](https://doi.org/10.3390/wevj17050260) | **出版全文，模型与案例。** 从运营方视角对工作场所单向充电的可调电量、激活和后续反弹进行量化，约束跨时段补回电量。 [核查来源](https://www.mdpi.com/2032-6653/17/5/260) | 在服务窗异步修订、逐车可用时长未知时，原能量守恒及回补假设是否仍成立？ |
| Zhen Zhu 等，2026，IEEE Transactions on Smart Grid。[A Dual-Guided Predict-then-Optimize Method for Real-Time EV Charging under Uncertainty](https://doi.org/10.1109/TSG.2026.3740758) | **IEEE 出版方摘要。** 以低维对偶价格轨迹作为预测对象，用于指导实时充电决策。说明预测目标可以按下游决策设计。 [核查来源](https://ieeexplore.ieee.org/abstract/document/11721356/) | 与预测逐车连接窗口使用不同信息，完整代价、申报状态和共用网络下的基线需核查。 |

### 从 V1/V2 迁入的补充对照

| 文献（题名链接至 DOI） | 已核范围与已有工作 | 对本课题仍需核查的差异 |
| --- | --- | --- |
| Lilit Avetisyan 等，2026，Transportation Research Part D: Transport and Environment。[Workplace EV charging management system: Optimizing for employee convenience and system efficiency](https://doi.org/10.1016/j.trd.2026.105372) | **出版方摘要与方法节选。** 工作场所实时处理员工即到及预约请求，兼顾等待偏好、资源分配与峰值。 [核查来源](https://www.sciencedirect.com/science/article/pii/S1361920926001653) | 需核对服务期限、逐车终端电量、设备及馈线约束的层级。 |
| Xiaoyuan Yan、Leyan Chen、Zhonghao Zhao，2026，Energy。[Integrated scheduling and charging rate control for peak load reduction at electric vehicle charging stations](https://doi.org/10.1016/j.energy.2026.142626) | **出版方摘要与方法预览。** 联合公共充电站服务窗安排和充电速率控制，分析排队、可用设备与削峰。 [核查来源](https://www.sciencedirect.com/science/article/pii/S0360544226027337) | 给定请求怎样更新、站级上限与节点潮流如何衔接，仍待全文核查。 |
| Nanda Kishor Panda、Simon H. Tindemans，2024，Electric Power Systems Research。[Efficient quantification and representation of aggregate flexibility in Electric Vehicles](https://doi.org/10.1016/j.epsr.2024.110811) | **机构出版全文，第 2.2–2.3 节。** 固定请求窗口中，从单车功率和能量约束推导聚合可行轨迹。该推导对纳入车辆在窗口内的连接作出条件限制。 [核查来源](https://repository.tudelft.nl/file/File_19641e56-c0d7-4485-b18a-15b6cd1ffb68) | 若以真实时点可见的申报筛选，能覆盖多少车？提前拔枪时轨迹还能否逐车兑现？ |
| Peter Richardson、Damian Flynn、Andrew Keane，2012，IEEE Transactions on Power Systems。[Optimal Charging of Electric Vehicles in Low-Voltage Distribution Systems](https://doi.org/10.1109/TPWRS.2011.2158247) | **作者机构全文，住宅低压网络算例。** 逐车功率受节点电压、变压器与主干电缆负载制约。研究假设低谷期开始后无额外接入、车辆充满前保持连接。 [核查来源](https://researchrepository.ucd.ie/server/api/core/bitstreams/aa4aa60b-0da7-448c-b25c-a1e321d9c380/content) | 转到开放办公会话后，个别车辆提前断开和逐车缺电如何影响网络侧结论？ |
| Ge Chen 等，2025，Cell Reports Physical Science。[Quantifying spatiotemporal charging flexibility of electric vehicles as virtual grid assets to accelerate sustainable energy transition](https://doi.org/10.1016/j.xcrp.2025.102905) | **出版全文，模型及局限。** 结合出行与县域接纳容量，以虚拟电池和线路表示空间、时间灵活性。 | 同一县域有功接纳上限下的节点电压和支路载荷仍需馈线数据和潮流复算。 |

### 用户偏好、价格与配网安全的补充近邻

| 文献（题名链接至 DOI） | 已核范围与已有工作 | 对本课题仍需核查的差异 |
| --- | --- | --- |
| Shicong Zhang、Klaas Thoelen、Mohamed Yasko、Geert Deconinck，2026，Sustainable Energy, Grids and Networks 45, 102112。[Consensus clustering-based electric vehicle charging considering inaccurate user preferences and efficient charging operation zone](https://doi.org/10.1016/j.segan.2025.102112) | **出版社摘要、引言与 §2–5 节选，机构题录。** DOI 于 2025 年登记，正式卷期为 2026 年 3 月；第三作者按出版社题头。以 EnergyVille 和 ACN/Caltech 会话分析离开申报与电量偏差，基于历史共识聚类估计新会话偏好，把充电效率随功率变化的高效运行区纳入排程。 [出版社节选](https://www.sciencedirect.com/science/article/abs/pii/S2352467725004941) · [作者机构题录](https://lirias.kuleuven.be/handle/20.500.12942/779147) | 逐次改报是否按当时版本冻结？是否分决策角色校准？逐节点电压、热限及 AC 校验的具体形式待取得期刊全文核实。历史交付量与用户请求须分开。 |
| Megan R. Bailey、David P. Brown、Erica Myers、Blake Shaffer、Frank A. Wolak，2025，American Economic Review: Insights 7(4), 550–566。[Electric Vehicles and the Energy Transition: Unintended Consequences of Time-of-Use Pricing](https://doi.org/10.1257/aeri.20240476) | **作者存档的出版全文，§II–IV。** 加拿大住宅随机分组实验观察到车辆向低价时段同步，形成影子峰；研究用虚拟变压器分组评价容量压力，并比较主动管理。 [出版全文存档](https://fawolak.org/pdf/unintended_consequences_of_tou_pricing.pdf) | 实测充电行为与虚拟设备容量评价须区分。办公站在相同价格下是否出现同步、哪个支路受限，仍需独立考察。 |
| Arne Lilienkamp、Nils Namockel，2025（2024 在线），Applied Energy 378, 124775。[Integrating EVs into distribution grids — Examining the effects of various DSO intervention strategies on optimized charging](https://doi.org/10.1016/j.apenergy.2024.124775) | **期刊题录与机构公开工作稿全文，§2–4。** 对照固定价、TOU 与实时价；在德国合成配网上用 AC 潮流和负载分配信息比较静态限充、动态限充及逐车限充等 DSO 干预。 [期刊题录](https://www.ewi.uni-koeln.de/en/publikationen/integrating-evs-into-distribution-grids-examining-the-effects-of-various-dso-intervention-strategies-on-optimized-charging-2/) · [机构工作稿](https://www.ewi.uni-koeln.de/cms/wp-content/uploads/2024/01/EWI_WP_24-01_Integrating_EVs_into_distribution_grids_Arne-Lilienkamp_Nils-Namockel.pdf) | 电价与限充协调已有直接对照。真实申报修订对办公逐车服务的影响、正式版与工作稿细节对应关系待核。 |
| Sizu Hou、Yao Sang、Xuan Zhao、Yifan Yu、Qiwei Xue，2026，Energies 19(18), 4245。[Coordinated Scheduling of Distribution Network and Transportation System for EVs with Aggregated Flexibility and Endogenous Dynamic Pricing](https://doi.org/10.3390/en19184245) | **出版社全文，§2–6。** 用对偶价格协调多个聚合商、选站和滚动 MPC，算例将 33bw 与 Sioux Falls 交通网耦合，允许部分 V2G。式 (24)–(26) 为线性电压约束，式 (21) 的支路电流用于网损。文末说明行程链给定到离时刻。 [出版社全文](https://www.mdpi.com/1996-1073/19/18/4245) | 对照外生 TOU 与内生动态价、单办公集群与多站选站、真实申报版本与给定行程。支路损耗项不能作为强制热限的证据。 |
| 彭文河、蔡瑞天、张华英、王化龙、黄欢、吴宜聪，2026，《综合智慧能源》48(4), 60–71。[基于可调度时长预测的电动汽车优化调度研究](https://doi.org/10.3969/j.issn.2097-0706.2026.04.007) | **中文出版全文，§1–3、式 (27)–(29)、图 15。** §1.1.1 写 Adaptive Charging Network，参考文献 [27] 指向 Caltech ACN-Sim，摘要另作 ACM；具体采样站待核。以 XGBoost 预测整次可充电时长，结合车辆分群、充放电激励与储能调度。在 IEEE 33 节点的节点 6 接站、以电压和线路电流约束校验并反馈越限。 [期刊题录](https://www.hdpower.net/CN/10.3969/j.issn.2097-0706.2026.04.007) · [学会期刊全文入口](https://epjournal.csee.org.cn/zh/article/doi/10.3969/j.issn.2097-0706.2026.04.007/) | §1.2 将本次充电完成时刻列为预测输入，§3.2 任取三日测试。该设置无法直接证明到站可用性或跨期泛化。拟在冻结的到站、首报与改报信息下，对照服务期限和连接风险的增量价值，保留分时调度与潮流反馈已有先例。 |
| 周星月、李晓皓、王智东、张勇军，2022，《全球能源互联网》5(6), 543–551。[计及预测负荷和用户需求差异的电动汽车实时调度优化](https://doi.org/10.19705/j.cnki.issn2096-5125.2022.06.003) | **期刊全文，§2–4、表 1。** 商业区仿真采用与广州某站一致的峰平谷电价，按预测总负荷与馈线控制目标触发调度，区分签约用户与普通用户的响应，比较补偿、用户收益和聚合商收益。 [期刊全文入口](https://www.gei-journal.com/cn/recommendCn/20221201/1598127015842680832.html) | 馈线聚合功率约束提供嵌套对照依据，仍须分别验证逐节点电压、支路热限以及这些约束对办公集群购电成本和期限内服务的影响。 |
| Shicong Zhang、Klaas Thoelen、Geert Deconinck，2026，Applied Energy 417, 128039。[User preference cluster-based optimization for electric vehicles charging in smart buildings under uncertainty](https://doi.org/10.1016/j.apenergy.2026.128039) | **出版社摘要与方法节选。** 根据用户偏好及历史的可用性选择基于聚类的当前窗口或滚动窗口策略，同时处理建筑负荷和光伏的不确定性。这一工作与同组的 ECOZ 论文分列。 [出版社节选](https://www.sciencedirect.com/science/article/pii/S0306261926006914) | 已有按信息条件选取控制策略的实例。需核实会话内版本重放、分事件校准与节点级网络评价的具体口径。 |

### 会改变选题的近邻证据与待检验差异

| 对照文献 | 已确认的方法细节 | 仍需核实或通过共同基线检验 |
| --- | --- | --- |
| Nijenhuis，2025 | 同一卡号历史形成停留和用能安全裕度。到离站、新预测或执行偏差可触发重优化。演示对有足够历史的用户主动调度，用户可通过网页修改或退出。PCC 与内部馈线容量进入模型。 | 其工程裕度在到站、首报、改报各组能达到怎样的经验覆盖？内部馈线功率限制与拟议逐节点电压、支路热限在什么工况下产生不同结果？[第 3.2、4.2–4.3 节](https://ris.utwente.nl/ws/portalfiles/portal/499572089/1-s2.0-S2352467725000384-main.pdf) |
| Tripathi（EnOptiMine），2026 | 第 4 节按版本标识提交与改报，第 6.2 节按最高数组下标取申报。式 (4) 为“用户申报的预计离开时刻减实际拔枪时刻”，与本文符号相反。第 7.2 节对超时占桩的文字解释与式 (4) 的符号需对账。第 8 节用个人历史进行 EDF 修正，再确认仿真使用事后观察的超额停留量构造干预。 | 在保留同秒冲突、只用已结束历史、冻结截至当时可见的申报后，历史中位数基线能保留多少收益？须区分观察到的改报与模拟干预。[第 6.2、8.1–8.2 节](https://www.mdpi.com/1996-1073/19/12/2944) |
| Gabriele，2026 | 假定到站已知整次所需能量，在会话中预测总时长，再扣除已连接时间。时长点预测与 SAC 联合训练，在由医院用户分布生成的会话上比较成本和未满足量。 | 将能量信息改为异步可见并在每种策略下单独递推交付量，分位数相对于时长点预测还带来多少服务收益？[第 2–4 节、表 1](https://imec-publications.be/server/api/core/bitstreams/434c7d0a-5c19-4a55-b027-40f997b5ff26/content) |
| Gupta，2025 | 日前按日型生成场景，实时根据车桩量测和用户信息更新。式 (7a) 约束节点电压，(7b) 约束支路电流，(7c) 约束并网点视在功率。场景的覆盖目标与每次决策的个体分位校准口径不同。 | 缺少实时 SOC、用户服务期限后到或多次变更时，哪些输入和回退仍可复现？需要在相同网络与信息下比较，不以硬件演示直接推断本课题收益。[式 (3)、(7)，图 7](https://infoscience.epfl.ch/bitstreams/b50e018a-8dec-42c1-a135-638a53f9759c/download) |

表中证据已覆盖动态修订、历史纠偏、容量预留、概率预测辅助控制、分时价格以及含网络约束的滚动调度。分时电价、紧迫度、LightGBM、分位数、滚动优化、单向 G2V、IEEE 33 节点和 SOCP 均已有方法基础。下一轮全文核查按以下三个可被证伪的问题组织。

| 待检验的问题 | 保持可比的条件 | 对开题判断的影响 |
| --- | --- | --- |
| 校准分位数有多少增量信息？ | S2、S3、S4 共用最新用户版本、服务期限、TOU、网络和调度器，只改变风险信息；按到站、首报、改报、格点及已知/缺报分层。 | 预测分数改善须另经服务与费用的对照检验。若历史中位修正已足够，报告采用概率信息的适用边界。 |
| 节点级网络约束会在哪些工况下改变结果？ | 比较 S1 与 S2，再在安全层对照中保留相同 PCC/馈线功率上限，逐项加入节点电压、支路热限、变压器边界并作 AC 回代；改变接入节点和基础负荷。 | 报告哪些约束实际起作用，以及对应车辆、未满足电量和购电成本的变化。 |
| 收益依赖哪些反事实假设？ | 每种策略按执行功率递推自身交付，在同一主回放中固定申报、拔枪和计量侧；另改变功率、效率、行为对策略的响应和缺报处理。 | 检验服务差异对能量与行为假设的敏感性。保留无法由公开数据识别的结论。 |

## 四、开题报告提纲与验证方案

### 研究背景、现状和目标

开题可从办公站的低价时段切入。用第二节分母明确的迟报和提前拔枪数据说明，站端制定首步计划时能知道什么、承担怎样的服务义务；再说明相同的集群总功率在不同接入节点可能有不同电压与热约束。按第三节四条主线归纳方法、最近邻及差异，区分公开样本事实、外部实证和拟议仿真。

**研究目标。** 建立基于决策时刻信息的车辆连接时间不确定性评估方法，检验其对分时电价下逐车经济调度的决策价值，在 IEEE 33 节点典型径向网量化节点、支路和变压器边界对费用及服务的影响。

1. 怎样按 `modifiedAt` 重建各决策时刻可见的申报，并处理延迟、冲突和有效改值？
2. 怎样区分申报服务期限、实际拔枪、末次非零电流和剩余连接时长？
3. 怎样检验各站点、信息状态和决策角色下剩余连接时长分位数的可靠性？
4. 怎样利用提前断开风险安排低价时段功率，并继续履行用户最近一次有效申报的服务期限？
5. 哪些接入节点、负荷水平与车辆规模会使网络硬约束改变 TOU 排程的逐车结果？
6. 怎样区分 ACN 实际观测与各策略递推的反事实交付量，量化能量和行为假设对结论的影响？

### 三项研究内容与技术路线

1. **用户充电信息可用性与动态行为分析。** 从会话和 `userInputs` 事件建立截至每一决策时刻的信息集。记录缺失、延迟、冲突、重复提交、有效改值与过期，按工作日/周末和到达时段分析有符号偏差。接入中的会话满足 `connectionTime ≤ t < disconnectTime`，决策只根据已经发生的连接/拔枪事件维护在场集合。从相同时刻观察到的信息起步，为后两项研究提供可重复的输入。
2. **决策时刻条件下的剩余连接时长概率预测。** 对站点条件基线、用户历史分位数及回退、LightGBM 分位数模型，在到站、首报、有效修改、后续格点预测 P10/P50/P90。用独立验证段选阈值并校准，再按时间外分组报告校准稳定性、长尾及覆盖不足。连接时长估计只辅助判断端口占用或提前断开风险，用户明确给出的截止时间仍决定服务义务。预测拔枪较晚不能据此延长承诺。
3. **分时电价下经济性与配电网安全协调的动态有序充电。** 在单一集群按最新有效申报更新逐车请求和服务期限。集中式确定性滚动调度在网络硬约束内优先兑现可行服务，进而降低集群购电成本；校准后的连接风险只辅助提前安排可能中断的服务。记录无法兑现的电量与限制原因。未申报会话参加系统用电和端口占用评价，临时处置规则事先固定，单列服务状态。计划以 MATPOWER 交流潮流复核每步执行功率。

技术路线依次为 ACN 会话与申报版本 → 决策时刻信息重建 → 缺失、延迟、修订与方向性偏差 → 剩余连接时长分位数及独立校准 → 分列服务期限、请求电量与连接风险 → TOU 购电成本与配网硬约束 → 集中式确定性滚动排程 → 历史事件回放及 MATPOWER AC 潮流回代 → 评价经济、服务、占用和网络安全。前三步已有样本证据，预测已有时间外预研，独立校准与后续调度属于计划。

### 唯一核心创新候选及撤回条件

**尚未验证的唯一核心创新候选**为“决策时刻信息状态感知的车辆连接时间不确定性评估及其在分时电价—配电网安全协调充电调度中的决策价值。”需要同时给出真实版本时序、时间外分组校准，以及相对于最新申报及历史均值或中位数修正在相同服务义务、价格和网络下的增量结果。随车辆规模、网络负荷和提前断开风险变化，保守充电可能增支，也可能没有可辨识的服务收益。

**撤回条件。** 若全文核查显示已有相同的信息口径、分组校准及节点级决策评价，则收敛为“预测信息的决策价值与适用边界评估”。若 S4 相对 S2、S3 在独立日期、到站组或缺报组没有稳定收益，报告分母、零收益与负收益。若节点级网络约束始终宽松，报告其在所测工况未表现出增量作用；再依实际起作用的设备边界、服务期限或价格解释排程。

### 怎样比较六组实验

以下均为拟议对照。固定会话样本、历史申报与改报时间、TOU、车桩额定功率、基础负荷、网络参数、结算规则和计算预算。每组在同一馈线回代，以无 EV 工况辨认基础越限。S0、S1 用于诊断网络压力；S2–S5 执行相同网络硬约束。各组使用按时点可见的请求，S5 仅额外知道实际拔枪时间。分位点、校准和回退阈值由独立验证期选择。

| 组别 | 决策时可用信息与策略 | 要回答的问题 |
| --- | --- | --- |
| S0 | 即插即充，在设备允许范围按统一请求处理规则交付。 | 无序充电的购电成本、峰值、欠交和网络压力有多大？ |
| S1 | 仅按 TOU 作经济调度，保留车桩物理条件和服务要求，排程中不施加节点级配网安全约束；事后在同一网络记录越限。 | 低价同步、接入位置或基础负荷是否造成反弹峰或越限？可能越限的排程只作诊断。 |
| S2 | 在 S1 的价格与最新申报基础上施加节点电压、支路热限及变压器容量硬约束。 | 在相同服务口径下，确保网络可行改变了哪些车辆的功率、服务与购电成本？ |
| S3 | 在 S2 上用决策前已结束会话的均值或中位数修正估计提前拔枪风险，缺少个人历史时回退。 | 简单历史信息相对最新申报值增加多少决策价值？ |
| S4 | 在 S2 上加入经独立验证期校准的条件连接时长分位数；与 S3 共用调度器和服务优先级。 | 逐车概率信息相对历史修正能否减少欠交？成本、过早充电和校准误差的代价如何变化？ |
| S5 | 保持 S2 的外部价格、网络、用户申报回放和服务期限，仅在离线排程中揭示事后实际拔枪时刻。 | 作为连接信息的理想参考，不可在线部署。在同等服务、安全和执行条件下，若能充分求解，理想信息下的最低购电成本可作相应成本下界。 |

| 评价维度 | 主要统计量与分母 |
| --- | --- |
| 经济性 | 在同一电表边界统计集群购电成本、每接入会话平均购电成本（总成本/会话数）与最大同时充电功率；各组并列仿真交付总 kWh 和未满足 kWh，以识别少交电造成的费用下降。 |
| 用户服务 | 按有效请求的会话报告请求完成率、申报期限内完成率，以及在期限和实际拔枪时累计的未满足 kWh。保留逾期未兑现的原请求，截止后改报不追溯改写已结算记录。缺报、冲突和不可兑现会话另列分母与原因。 |
| 连接占用 | 用历史拔枪评价剩余连接时间误差、占用窗口和提前断开风险识别。末充标签有效时另报末次检测到非零电流至拔枪的占用时长，说明标签来源。 |
| 配电网安全 | 按实际执行步及步内功率变化的子时段作 AC 回代，按实际时长汇总，报告最低节点电压、最大支路及变压器负载率、越限幅度与持续时间、日网损、不可行步数及单步求解时间。区分车辆时间窗、设备与网络受限所致欠交；多重约束并发时标注归因不确定。 |

预测模块另以 MAE、RMSE、P10/P50/P90 Pinball Loss、端点经验覆盖、中央区间覆盖与宽度评价；提前拔枪的识别分别报告命中及误报。按站点、月份、到站时段、角色和信息状态列会话数与决策数，同时报告会话等权和决策等权结果。

### 能量状态与算例可行性

**仿真假设。** 各策略从同一声明的初始状态开始，以该策略已执行的车桩功率、步内实际连接时长、计量侧与效率递推其自身累计交付量。用户改报时从当时请求总量中扣除该策略已交付量，负余额单列为超交，未满足量最低为零。步内拔枪即停止交付，无申报的真实请求保持未知。若用初始 SOC、桩限或备用需求评估方案，其来源、单位、适用范围和敏感性须单列。历史电流轨迹和整次历史交付量只用于解释原策略。回放原时间的改报和拔枪，意味着在主算例中假定用户行为不随新策略改变。需通过改变事件时点或采用不同响应假设检验这一条件。

**配网参数与验证次序。** MATPOWER 8.1 的 `case33bw` 提供静态母线有功/无功负荷与支路阻抗，支路 `rateA/rateB/rateC` 均为 0。按格式说明表示未设容量上限。若研究热限，须另给额定值、单位、来源或假设，并改变限值复算。典型日 P/Q 曲线需说明各节点静态值、逐时归一化方法和数据来源。记录候选接入节点、电压上下限、变压器容量、桩功率、效率与功率因数，改变接入位置和负荷水平作压力测试。先检验无 EV 的典型日 AC 基线，再加入 EV。候选方法可用 DistFlow 近似或 SOCP，拟在 MATPOWER 对拟执行的首步作 AC 校验，再对执行轨迹回代。若近似解违反电压或热限，应记录幅度和时长，修正并复核。仍越限则记不可行，不将该计划列为安全可执行。这个研究算例与 JPL 实际配线之间没有实测映射。[MATPOWER 8.1 原始算例](https://github.com/MATPOWER/matpower/blob/8.1/data/case33bw.m) · [支路额定值定义，表 B‑3](https://matpower.app/manual/matpower/DataFileFormat.html)

**可行性与预期成果。** JPL 与 Caltech 支持分站考察申报与连接行为。时间外预测在到站角色、区间端点与时间漂移上仍有不足，跨站迁移待验。旧稿提供基础模型；本课题还需落实公开电价、热限、典型日负荷及反事实行为假设。后续拟交付信息时序和行为分析、连接时长分组校准、分时电价下经济性与配网安全协调的逐车充电模型、事件回放与 IEEE 33 节点验证，以及硕士论文和可复现的聚合结果与代码。上述模型、实验及收益目前均未验证。

## 五、证据归档与复核入口

| 归档对象 | 本文使用的位置 | 原报告及复算入口 |
| --- | --- | --- |
| 会话与字段基础审查（PR #2） | 全期规模、缺失、原始快照、时间切分 | [审查报告](../data_audit_report.md) · [字段字典](acn-data-fields.md) · [获取及复算日志](data-processing-log.md) |
| 申报与拔枪偏差（PR #3） | 延迟、方向、用户修改、历史样本量 | [审查报告与脚本说明](../data_availability_timing.md) · [聚合基表](../declaration_availability_timing.csv) |
| 连接时长预研（PR #4） | 冻结基准、按组与按月评分 | [预测报告](remaining_connection_prediction_feasibility.md) · [字段与防泄漏口径](../prediction/data/fields.md) · [分区清单](../prediction/results/dataset_counts.csv) |
| 电量重建（PR #5） | 时序、积分误差、末充与占用的独立评价 | [重建报告](remaining_energy_reconstruction_audit.md) · [估算假设](../energy_audit/fields.md) · [时序质量表](../energy_audit/results/trace_quality.csv) |

2026-11-20 的仓库初始化只有项目标题，未记录方法选择。12 月 1 日首版提出灵活性兑现、网络限制与滚动更新价值三个探索问题，随后形成 V2。初始研究进度、范围、文献综述和矩阵、问题、决策日志及 V2 方案的历史文本保存在 [PR #1 的固定版本](https://github.com/Kato814/ev-charging-flexibility-thesis/tree/7e3c3d504bf378187afeb5987a3f7745050860e3/docs)。当前方向以本文为准。四份技术报告保留各次审查的参数和判断，各报告附有相应统计表、图表和脚本链接。公开仓库仅存聚合证据，原始会话、逐用户记录、逐行预测和凭据留在仓库外。
