# ACN 数据处理日志

**运行日期为 2026-12-01。** 数据来自 ACN 官方 REST API。元数据查询使用 `/api/v1/sessions/jpl` 和 `/api/v1/sessions/caltech`，未加日期、电量或用户过滤。时序抽样使用相应站点的 `/ts/<记录键>`。认证只读取进程环境中的 `ACN_API_TOKEN`。以下记录只含聚合量、时间与内容校验值。[官方接口文档](https://ev.caltech.edu/dataset.html)

## 快照与复核

| 数据源 | JPL | Caltech |
| --- | --- | --- |
| API 总数 / JSONL 行数 / 唯一记录键 / 唯一会话键 | 四项均 33,638 | 四项均 31,424 |
| 每页最多 100 条的页数 | 337 | 315 |
| 分页实际获取区间（UTC） | 2026-12-01T08:15:29Z 至 2026-12-01T08:17:02Z | 2026-12-01T08:15:29Z 至 2026-12-01T08:18:06Z |
| 官方记录的接入时刻范围（UTC） | 2018-09-05T11:04:13Z 至 2021-09-14T05:43:39Z | 2018-04-25T11:08:04Z 至 2021-09-14T01:52:37Z |
| 原始会话 JSONL 的 SHA-256 | `c17fb5d28bfe080a8fc48f8a21c4a12f82d6cccfaef639a545b6d08619ccec60` | `0ca76acf0477aa0c7107d3151f6950b4f3552480a2f89c64c37db903ca445fcd` |
| 时序抽样 | 32 条，按 4 年 × 2 种日期 × 每层 4 条 | 同一规则，32 条 |
| 私有 as-of 决策行 | 956,191 | 741,716 |
| 公开统计行（不计表头） | 2,780 | 2,840 |

1. 按 `_id` 稳定排序下载元数据，逐页保存官方响应，校验总数、页号、实际行数、下一页链接和站点。完成后用单独的正序、逆序请求核对首末记录键及总数，另行核实两个标识的唯一数和内容哈希。JPL 的站点编码有 33,638 个字符串 `0001`。Caltech 包含 29,343 个字符串 `0002` 和 2,081 个整数 `2`，按端点所属站点保留两类记录。
2. 在原始 JSONL 之上计算本地日历分组、申报版本和可见性。交叉复算两站有效申报覆盖、首报离站误差、±1 小时命中数、用户频次及长尾。统计时保留迟报、重复、缺失与冲突的计数。私有版本明细中同一会话按提交时间排列，同秒以原数组位置排列，无法解析者放在末尾。
3. 建立决策时快照和独立的事后标签。两站分别按当地有记录的接入日期切分，保留跨分界标记。以合成边界用例检查同秒冲突、撤销或缺失字段、修改晚于决策、历史恰在决策时刻结束、跨段标签及夏令时。合成用例未进入任何公布的统计量。 对两站的 1,697,907 条真实决策行另行逐一回查，核对行键、在场时间边界、最新可见申报时间、有效电量与预计离站字段，以及独立标签表中的实际断开与交付量，均与原始记录一致。
4. 按固定哈希从元数据抽取时序样本，逐条核对返回身份，分别检查电流与导引信号。缓存原响应，回读缓存复算时间窗覆盖，核查没有用信号可用性事先选样。
5. 汇总六张分站聚合表，公开 [data_audit_summary.csv](../data_audit_summary.csv)。运行环境为 Python 3.12.7、requests 2.32.3、tzdata 2023.3。公开文件 SHA-256 为 `7aa5ba2e28ad1b55c3409be33bfb632c6c1e4f50d812a81a5098d93b8e598702`。相同输入下汇总表可逐字节复建。官方服务今后如修订记录，应另建快照并记录新时间和哈希。

## 复算顺序

在仓库根目录执行。Python 3.11 或更新版本、`requests` 和 IANA 时区库是依赖。Windows 缺少系统时区库时可安装 `tzdata`。下面的私有目录路径仅为示例。API 凭据应由本地环境预先提供，命令不包含凭据值。

```powershell
$privateAudit = Join-Path ([System.Environment]::GetFolderPath('LocalApplicationData')) 'acn-feasibility-snapshot'
python scripts/fetch_acn_sessions.py --output $privateAudit --sites jpl caltech
foreach ($site in @('jpl','caltech')) {
    $siteDir = Join-Path $privateAudit $site
    python scripts/audit_session_stats.py --private-root $privateAudit --site $site
    python scripts/build_asof.py --site $site --input (Join-Path $siteDir 'sessions.jsonl') --output $siteDir
    python scripts/audit_timeseries.py --private-root $privateAudit --site $site --per-stratum 4
}
python scripts/collect_audit_summary.py --private-root $privateAudit --output data_audit_summary.csv
```

每站私有目录包含分页缓存、`sessions.jsonl` 和 `manifest.json`。统计脚本生成 `session_versions.csv.gz`、`stats.json` 及站级 `stats.csv`。as-of 脚本生成特征、标签、身份对照、`asof-manifest.json` 和 `asof.csv`。时序脚本生成抽中原始响应、`ts-diagnostics.json` 和 `ts.csv`。逐用户分析可在本地按身份查验，公开表只发布人数和分布。获取脚本支持在同一私有目录复用已验证的分页，时序脚本可复用已核对的样本缓存。新快照请使用新的私有目录。
