## ADDED Requirements

### Requirement: 证券代码映射
系统 SHALL 通过可审计映射表，将 Qlib 证券代码映射到 RQAlpha 证券代码。

#### Scenario: 转换 Qlib 代码到 RQAlpha 代码
- **WHEN** 桥接处理接收 `SH600000`、`SZ000001`、`600000.SH` 或 `000001.SZ` 等 Qlib 代码
- **THEN** 它解析为 `600000.XSHG` 或 `000001.XSHE` 等 RQAlpha 代码
- **AND** 每次转换都通过 `dim_instrument` 校验

#### Scenario: 拒绝未映射证券
- **WHEN** 某条 score 记录无法映射为有效 RQAlpha 证券
- **THEN** 该行从 clean scores 中排除
- **AND** 审计报告记录被拒绝代码和原因

### Requirement: 信号日与交易日协议
系统 MUST 在每个桥接输出中区分信号日期和交易日期。

#### Scenario: 生成下一交易日
- **WHEN** 某条 score 记录的 `signal_date = T`
- **THEN** 桥接层将 `trade_date` 设置为 T 之后的下一交易日
- **AND** 下游目标权重同时保留 `signal_date` 和 `trade_date`

#### Scenario: 发现不可能的日期对齐
- **WHEN** 在 T+1 执行实验中，`trade_date` 等于或早于 `signal_date`
- **THEN** 桥接校验失败
- **AND** 失败信息指出受影响日期

### Requirement: Score 清洗与可交易过滤
系统 SHALL 在组合构建前清洗 score 记录。

#### Scenario: 应用 A 股过滤
- **WHEN** 生成 clean scores
- **THEN** 排除 NaN 或无限 score、非法交易日期、未映射代码、上市天数不足、ST 状态、停牌、低换手或缺失必需状态字段的记录
- **AND** 按原因和日期报告排除数量

#### Scenario: 保留 score 审计字段
- **WHEN** 写出 clean 或 neutralized scores
- **THEN** 输出在可用时保留 raw score、rank score、z-score、neutral score 候选、行业、市值、流动性、波动率和过滤原因字段

### Requirement: Score 中性化
系统 SHALL 支持 raw、industry-neutral 和 industry-size-neutral score 版本。

#### Scenario: 构建中性化 score
- **WHEN** 为某个信号日启用中性化
- **THEN** 系统只使用该信号日可得数据，通过回归或其他方式去除配置的行业、市值、流动性和波动率暴露
- **AND** 按配置写出 `score_raw`、`score_industry_neutral` 和 `score_industry_size_neutral`

### Requirement: High-Volatility Gate 输入
系统 SHALL 为冻结信号验证策略支持显式 high-volatility 门控输入。

#### Scenario: 应用本地 high-vol 门控
- **WHEN** `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 桥接流程使用 `/Users/liuyuan/Documents/qlib/strategy_research_experiments/ga_v3_high_vol_fixed_horizon_q67_2023_to_provider_tail/config/signals/high_vol_signal.csv`
- **THEN** 每个 `signal_date` 都通过门控文件判定是否允许生成下一交易日 `trade_date` 的股票暴露
- **AND** 非 high-vol 日期产生零目标股票暴露并带审计原因，而不是静默跳过该日期

#### Scenario: 明确 gate 判定日期
- **WHEN** 生成 `trade_date = next_trade_date(signal_date)` 的目标组合
- **THEN** 默认使用 `signal_date` 对应的 high-vol gate 状态决定下一交易日目标
- **AND** 如果改用 `trade_date` gate，必须在元数据中证明该状态在交易前已知且不会引入未来函数

#### Scenario: 记录 gate 日期策略
- **WHEN** high-vol gate 被用于组合构建
- **THEN** 元数据记录 `default_gate_date = signal_date`
- **AND** `trade_date_gate_allowed` 默认为 `false`，除非有单独证据证明 `trade_date` gate 不泄漏未来信息

#### Scenario: 披露门控来源
- **WHEN** 使用本地 q67 high-vol 门控
- **THEN** 桥接元数据说明它基于 `market_equal_weight_trailing_volatility_proxy`
- **AND** 除非单独提供并验证原始状态，否则不得把该 门控描述为冻结归档原始 `primary_regime=high_vol` 状态
