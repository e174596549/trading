## ADDED Requirements

### Requirement: 目标权重 Schema
系统 SHALL 使用稳定结构 生成目标组合权重，供 RQAlpha 和分析工具消费。

#### Scenario: 写出目标权重
- **WHEN** 生成目标权重
- **THEN** 每行在可用时包含 `signal_date`、`trade_date`、`rqalpha_code`、`target_weight`、`desired_target_weight`、`executable_target_weight`、`score`、`raw_score`、`neutral_score`、`industry`、`rank`、`model_version`、`portfolio_version`、`rebalance_flag`、`action_type` 和 `reason`
- **AND** 输出按组合版本分区或命名

#### Scenario: 区分缺行、零权重和现金状态
- **WHEN** 某个交易日没有目标权重行
- **THEN** 系统只在对应 `portfolio_state.parquet` 标记为 `no_signal` 时将其解释为非调仓日不主动交易
- **AND** 当 `portfolio_state = cash_only` 或证券级 `target_weight = 0` 时，系统将其解释为显式清仓或现金-only 目标

### Requirement: 组合级状态输出
系统 SHALL 将证券级目标权重与交易日级组合状态拆分为两个产物。

#### Scenario: 写出证券级目标权重
- **WHEN** 生成目标权重
- **THEN** `target_weights.parquet` 每行表示一只证券在一个 `signal_date` / `trade_date` / `portfolio_version` 下的目标权重
- **AND** 该表不得用缺失证券行隐式表达组合级 `cash_only`、`blocked` 或 `no_signal`

#### Scenario: 写出每日组合状态
- **WHEN** 生成任意目标权重或现金-only 状态
- **THEN** 同步写出 `portfolio_state.parquet`
- **AND** 每行包含 `signal_date`、`trade_date`、`portfolio_version`、`portfolio_state`、`target_gross_exposure`、`expected_cash_exposure`、`selected_count`、`executable_count`、`blocked_count`、`state_reason`、`gate_source` 和 `gate_value`

#### Scenario: 解释组合状态与证券行关系
- **WHEN** `portfolio_state = no_signal`
- **THEN** 当日允许没有 `target_weights.parquet` 证券行，并且策略不主动交易
- **AND** 当 `portfolio_state = cash_only` 时，系统必须生成清仓语义，不得把缺行误读为不交易

### Requirement: 目标权重状态机
系统 SHALL 为桥接到执行的每个阶段定义可审计产物边界。

#### Scenario: 生成状态机产物
- **WHEN** 冻结信号闭环运行
- **THEN** 系统按顺序生成或记录 `raw_score`、`clean_score`、`gated_score`、`candidate_selection`、`desired_target_weight`、`executable_target_weight`、`submitted_orders`、`actual_positions` 和 `portfolio_returns`
- **AND** 每一步都带有输入哈希、输出哈希、行数、日期范围和阻塞原因摘要

#### Scenario: 阻止跳过关键状态
- **WHEN** 缺少 `desired_target_weight` 或 `executable_target_weight`
- **THEN** RQAlpha 主回测不得直接消费 score 或临时在策略内选股
- **AND** 校验信息指出缺失的状态机产物

### Requirement: 目标权重信息时点边界
系统 MUST 区分期望目标权重、可执行目标权重和绩效分析可使用的信息时点。

#### Scenario: 限制 desired_target_weight 输入
- **WHEN** 生成 `desired_target_weight`
- **THEN** 只能使用 `signal_time_available` 数据，例如 score、`signal_date` 收盘后可知状态、上市天数和历史成交信息
- **AND** 不得使用 `trade_date` 全天成交、收盘涨跌停或真实成交明细

#### Scenario: 限制 executable_target_weight 输入
- **WHEN** 生成 `executable_target_weight`
- **THEN** 可以使用 `pre_trade_available` 数据，例如 `trade_date` 开盘前或开盘瞬间已知的停牌状态、开盘价有效性和集合竞价可下单性
- **AND** 不得使用 `post_trade_realized` 数据反向改变当日目标组合

#### Scenario: 限制绩效分析反向污染
- **WHEN** 生成绩效分析和事后诊断
- **THEN** 可以使用 `post_trade_realized` 数据，例如实际成交、全天成交额、最高最低和收盘状态
- **AND** 这些字段只能进入分析和审计，不得回写当日 `desired_target_weight` 或 `executable_target_weight`

### Requirement: TopK 等权组合
系统 SHALL 为 MVP 支持 TopK 等权组合构建模式。

#### Scenario: 构建周频 Top100 目标权重
- **WHEN** TopK 等权构建使用 `topk = 100`、`cash_buffer = 0.03` 和 `max_weight = 0.015` 运行
- **THEN** 它在每个调仓日选择得分最高的可选股票
- **AND** 每个目标权重最多为 1.5%
- **AND** 目标权重总和最多为 97%

#### Scenario: 处理可选股票少于 TopK
- **WHEN** 过滤后剩余可选股票少于 TopK
- **THEN** 系统为剩余可选股票构建权重
- **AND** 在组合审计输出中记录减少后的数量和原因

### Requirement: 冻结 High-Vol Top5 组合
系统 SHALL 基于冻结 high-vol alpha 信号定义第一个正式验证组合。

#### Scenario: 形式化 hold=5 规则
- **WHEN** 构建冻结 high-vol Top5 组合
- **THEN** 元数据必须明确 `holding_period_unit`、`rebalance_signal_policy`、`entry_policy`、`exit_policy`、`overlap_policy`、`rebalance_policy`、`weight_policy` 和 `gate_priority`
- **AND** 报告不得只写 `hold=5` 而不解释具体持有期语义

#### Scenario: 首验简化持有期口径
- **WHEN** 使用 `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 首验口径
- **THEN** 默认解释为每个 high-vol `signal_date` 生成下一 `trade_date` 的 Top5 等权目标，非 high-vol `signal_date` 生成下一 `trade_date` 的 cash-only 目标，`hold=5` 表示调仓间隔而不是逐笔 lot 生命周期
- **AND** 如果后续改为逐笔持仓生命周期或允许重叠批次，必须新建组合版本并单独对账

#### Scenario: 构建冻结 high-vol Top5 hold5 权重
- **WHEN** 为 `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 运行组合构建
- **THEN** 它使用已导入的 `csi300_csi500` 冻结 scores、`topk = 5`、`holding_period = 5` 和 high-vol-only 门控
- **AND** 符合条件的 high-vol 调仓日，除非受可交易过滤约束，否则在选中证券之间分配等权 long-only 目标权重
- **AND** 非 high-vol 日期目标股票暴露为零，并记录现金-only 状态

#### Scenario: 处理 high-vol 与持有期冲突
- **WHEN** 已有持仓尚未达到 `holding_period = 5` 但 gate 在后续信号日变为 non-high-vol
- **THEN** 首验口径以 gate 优先，生成清仓目标并进入 `cash_only` 或 `forced_liquidation` 动作
- **AND** 报告必须说明该口径是系统验收选择，不是唯一合理交易策略

#### Scenario: 生成持有期对照
- **WHEN** 第一个验证报告请求对照
- **THEN** 系统可以生成其他条件相同的 hold10 和 hold20 目标权重集合
- **AND** 每个对照拥有独立组合版本和元数据记录

### Requirement: TopKDropout 组合
系统 SHALL 在 MVP 验证后支持用于降低换手的 TopKDropout 构建模式。

#### Scenario: 使用 dropout 调仓
- **WHEN** TopKDropout 使用 `topk` 和 `n_drop` 运行
- **THEN** 它最多卖出 `n_drop` 只排名跌出 TopK 的持仓股票
- **AND** 它最多买入 `n_drop` 只排名最高的非持仓可选股票
- **AND** 它将持仓数量保持在 TopK 以内

### Requirement: 组合约束校验
系统 MUST 在 RQAlpha 执行前校验已生成目标权重。

#### Scenario: 校验组合约束
- **WHEN** 校验目标权重
- **THEN** 系统检查每日总权重、单票最大权重、long-only 组合非负权重、可交易性、ST 排除、停牌排除、换手阈值和 `trade_date = next_trading_date(signal_date)`
- **AND** 除非显式 override 将实验标记为探索性运行，否则任何违规都会阻塞回测运行
