## ADDED Requirements

### Requirement: RQAlpha 版本锁定与源码审计
系统 MUST 在任何主回测运行前锁定 RQAlpha 运行环境和本地源码行为。

#### Scenario: 采集 RQAlpha 版本证据
- **WHEN** 执行路径 spike 启动
- **THEN** 系统记录 Python 版本、`pip freeze`、`rqalpha --version`、`rqalpha run -h` 输出、本地 `rqalpha-master.zip` 哈希和关键源码文件哈希
- **AND** 审计结果写入 `artifacts/environment/source_audit.json` 或等价元数据文件

#### Scenario: 校验 CLI 参数差异
- **WHEN** RQAlpha 命令行参数被用于回测配置
- **THEN** 系统分别验证 `-mt` / `--matching-type` 和 `-me` / `--match-engine` 在当前锁定版本中的可用性
- **AND** 报告标明当前项目实际使用的参数名及其来源证据

### Requirement: T+1 执行路径 Spike
系统 MUST 在主回测前完成极小样本执行路径 spike。

#### Scenario: 运行最小执行样本
- **WHEN** 执行路径 spike 运行
- **THEN** 它使用 2 只股票和 3 到 5 个交易日的小样本目标权重
- **AND** 分别测试 `open_auction` 下单、`handle_bar` 下单、日频 `current_bar`、日频 `next_bar` 降级行为和可用时的 `1m next_bar`

#### Scenario: 保存执行路径证据
- **WHEN** 执行路径 spike 完成
- **THEN** 系统保存 `execution_spike_report.md`、`rqalpha_cli_help.txt`、`execution_assumption.yml`、订单输出、成交输出、价格证据和日志
- **AND** 未保存这些证据时，主 RQAlpha 回测不得标记为已验证执行路径

### Requirement: 主回测准入
系统 MUST 在执行协议通过前阻塞主 RQAlpha 回测。

#### Scenario: 阻塞未验证执行协议
- **WHEN** `execution_spike` 未通过或缺少执行假设文件
- **THEN** 主 RQAlpha 回测配置校验失败
- **AND** 失败信息指出缺少的执行协议证据

#### Scenario: 标记执行标签
- **WHEN** 任意 RQAlpha 结果产出
- **THEN** 元数据必须包含 `execution_label`
- **AND** `execution_label` 只能取 `t_plus_1_open_auction_verified`、`minute_next_bar_verified` 或 `daily_current_bar_fallback`

### Requirement: 执行假设机器可读
系统 MUST 将执行路径 spike 的结论写成机器可读 `execution_assumption.yml`。

#### Scenario: 写出 execution_assumption
- **WHEN** execution spike 通过
- **THEN** 写出 `execution_label`、`trigger_phase`、`signal_date_policy`、`target_trade_date_policy`、`order_submit_time`、`fill_price_basis`、`valuation_price_basis`、`frequency`、`matching_type`、`is_t_plus_1`、`is_open_execution`、`is_fallback` 和 `evidence_paths`
- **AND** 主回测配置必须引用该文件，而不是手写重复执行假设

#### Scenario: 精确描述日频回退
- **WHEN** `execution_label = daily_current_bar_fallback`
- **THEN** `execution_assumption.yml` 必须说明 `fill_price_basis`、`valuation_price_basis`、是否 T+1、是否开盘成交和是否回退
- **AND** 报告不得只写 `current_bar fallback` 而不说明成交价格口径

### Requirement: order_target_portfolio_smart 行为探针
系统 MUST 单独验证当前 RQAlpha 版本中 `order_target_portfolio_smart` 的关键行为。

#### Scenario: 验证目标组合语义
- **WHEN** 执行 smart order 探针
- **THEN** 系统测试目标组合缺少当前持仓、目标组合为空、目标权重为 0 和部分股票不可交易时的行为
- **AND** 探针记录是否自动清仓、是否保留残留持仓、返回值类型和拒单原因

#### Scenario: 验证开盘阶段价格语义
- **WHEN** 在 `open_auction` 阶段调用 `order_target_portfolio_smart`
- **THEN** 系统记录估值价格、下单价格、成交价格和实际触发阶段
- **AND** 报告不得在缺少价格证据时宣称 T+1 开盘成交
