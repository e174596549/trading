## ADDED Requirements

### Requirement: 目标权重 RQAlpha 策略
系统 SHALL 提供一个 RQAlpha 策略，用于读取目标权重并执行组合级调仓订单。

#### Scenario: 初始化时加载目标权重
- **WHEN** RQAlpha 策略初始化
- **THEN** 它加载配置的 `target_weights.parquet`
- **AND** 它按 `trade_date` 分组可执行目标行，同时保留 `signal_date` 供审计使用
- **AND** 它用实验所需的所有目标证券更新 RQAlpha 股票池

#### Scenario: 根据 action_type 执行
- **WHEN** 策略读取目标权重行
- **THEN** 它按 `action_type` 区分 `rebalance`、`hold`、`cash_only`、`forced_liquidation`、`no_signal` 和 `blocked`
- **AND** `no_signal` 不主动交易，`cash_only` 和 `forced_liquidation` 生成清仓目标，`blocked` 阻止该日下单并写入审计

#### Scenario: 在交易日调仓
- **WHEN** `open_auction` 或 `handle_bar` 在带目标权重的 `trade_date` 运行
- **THEN** 策略从可选行构建目标组合
- **AND** 在提交订单前应用股票存在性、停牌、ST、价格有效性、单票最大权重和现金缓冲检查

### Requirement: 源码兼容执行协议
系统 MUST 选择与已核对 RQAlpha 源码行为和可用数据频率兼容的执行协议。

#### Scenario: 拒绝被降级的日频 next-bar 配置
- **WHEN** 执行配置在当前已核对 RQAlpha 源码下使用 `frequency = 1d` 和 `matching_type = next_bar`
- **THEN** 校验必须拒绝它作为主 T+1 开盘执行协议
- **AND** 校验信息解释已核对源码会把日频 `next_bar` 降级为 `current_bar`

#### Scenario: 选择 T+1 执行路径
- **WHEN** 某个信号在 `signal_date = T` 收盘后生成
- **THEN** 主实验必须使用经过验证的路径，在 `trade_date = next_trading_date(T)` 执行目标权重，例如 T+1 `open_auction`、`1m next_bar` 或显式标注的回退
- **AND** 报告元数据记录实际 RQAlpha 频率、撮合类型、策略阶段和执行时点假设

#### Scenario: 标注 current-bar 回退
- **WHEN** 因 T+1 开盘执行不可用而使用日频 `current_bar`
- **THEN** 结果标记为回退 或敏感性运行
- **AND** 该结果不得描述为 T+1 开盘执行

### Requirement: 交易成本与滑点压力测试
系统 SHALL 支持成本和滑点敏感性运行。

#### Scenario: 执行成本压力矩阵
- **WHEN** 评估 MVP 策略
- **THEN** 系统至少可以运行 10bp、20bp、30bp 和 50bp 成本或滑点压力变体
- **AND** 每个变体写出独立结果产物和元数据

#### Scenario: 使用已核对 RQAlpha 参数名
- **WHEN** 生成 RQAlpha 命令或配置模板
- **THEN** 撮合类型使用 `-mt` / `--matching-type` 或 `mod.sys_simulation.matching_type` 表达
- **AND** 滑点使用 `mod.sys_simulation.slippage`
- **AND** 佣金压力使用 `mod.sys_transaction_cost` multiplier 字段

### Requirement: RQAlpha 结果导出
系统 SHALL 将 RQAlpha pickle 结果导出为便于分析的文件。

#### Scenario: 转换回测结果
- **WHEN** 生成 RQAlpha 结果 pickle
- **THEN** 系统导出可用的 summary、total portfolio、基准 portfolio、stock positions、trades、turnover 和配置快照输出
- **AND** 缺失可选结果键会记录日志，但不会导致整个导出失败

### Requirement: RQAlpha 订单结果审计
系统 MUST 保留 RQAlpha 组合级下单 API 返回的订单创建结果。

#### Scenario: 捕获 smart order 结果
- **WHEN** `order_target_portfolio_smart` 返回 order book id 到 Order 对象或拒单原因字符串的映射
- **THEN** 策略审计输出记录交易日、信号日、order book id、目标权重、期望目标权重、可执行目标权重、结果类型、可用时的 order id 和可用时的拒单原因
- **AND** 拒单原因字符串纳入绩效和对账诊断

### Requirement: 订单与成交四层审计
系统 SHALL 将订单意图、订单提交、实际成交和持仓对账拆成独立审计产物。

#### Scenario: 写出订单请求
- **WHEN** RQAlpha 策略准备提交调仓
- **THEN** 写出 `order_requests.parquet`，记录策略希望达到的目标、期望目标权重、可执行目标权重和请求原因
- **AND** 该表表示策略意图，不等同于 RQAlpha API 返回或实际成交

#### Scenario: 写出订单提交返回
- **WHEN** 调用 RQAlpha 下单 API 后
- **THEN** 写出 `order_submissions.parquet`，记录 API 返回的 Order 对象摘要、拒单字符串、order id 和提交状态
- **AND** 该表不得被当作最终成交事实

#### Scenario: 写出实际成交和持仓对账
- **WHEN** RQAlpha 产生 trades 和 positions
- **THEN** 写出 `trades.parquet` 和 `position_reconciliation.parquet`
- **AND** 持仓对账表比较目标权重、实际持仓权重、成交数量、成交价格、偏离幅度和失败原因

### Requirement: 残留持仓审计
系统 MUST 审计目标清仓后仍然存在的残留持仓。

#### Scenario: 记录无法清仓的残留持仓
- **WHEN** 目标权重为 0 但实际持仓因为停牌、跌停、拒单或其他原因仍然大于 0
- **THEN** 系统记录 `is_residual_position`、`residual_reason`、`days_since_target_zero`、`retry_sell_flag` 和实际持仓权重
- **AND** 后续交易日继续尝试卖出或明确记录不重试原因

#### Scenario: 残留持仓影响后续资金
- **WHEN** 存在残留持仓
- **THEN** 系统在生成可执行目标权重时考虑残留持仓占用的资金和风险暴露
- **AND** 报告说明残留持仓对现金暴露、换手和收益的影响
