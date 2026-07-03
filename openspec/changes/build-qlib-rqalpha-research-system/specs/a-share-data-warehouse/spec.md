## ADDED Requirements

### Requirement: A 股标准数据仓库表
系统 SHALL 定义标准 A 股数据仓库表，作为 Qlib、RQAlpha 桥接检查和分析层的数据来源。

#### Scenario: 校验必需仓库表
- **WHEN** 运行 `validation_mode = full_research` 的仓库校验命令
- **THEN** 校验 `dim_instrument`、`trading_calendar`、`daily_bar`、`daily_status`、`industry`、`index_member`、`fundamentals_pit` 和 `corporate_action`
- **AND** 缺失表会作为阻塞性数据质量失败报告

#### Scenario: 区分 MVP 最小表与完整研究表
- **WHEN** 冻结信号 MVP 以 `validation_mode = mvp_frozen_signal` 运行仓库校验
- **THEN** 仅将 `dim_instrument`、`trading_calendar`、`daily_status`、冻结 score、high-vol gate 和 RQAlpha 数据覆盖检查作为阻塞输入
- **AND** `daily_bar`、`industry`、`index_member`、`fundamentals_pit`、`corporate_action` 和风险/风格暴露输入标记为完整研究阶段输入

### Requirement: 仓库校验模式
系统 MUST 按明确校验模式区分 MVP 冻结信号闭环与完整研究平台。

#### Scenario: MVP 冻结信号模式
- **WHEN** `warehouse_validation_mode = mvp_frozen_signal`
- **THEN** 只阻塞 `dim_instrument`、`trading_calendar`、`daily_status`、`frozen_score`、`high_vol_gate` 和 `rqalpha_data_coverage`
- **AND** 完整研究表缺失只能作为 warning 或后续阶段 caveat，不能阻塞 MVP-1

#### Scenario: 完整研究模式
- **WHEN** `warehouse_validation_mode = full_research`
- **THEN** `daily_bar`、`industry`、`index_member`、`fundamentals_pit`、`corporate_action` 和风险/风格暴露输入缺失会阻塞完整研究运行
- **AND** 报告必须标明当前运行使用的校验模式

#### Scenario: 校验证券标识
- **WHEN** 校验 `dim_instrument`
- **THEN** 每只活跃股票都有 `instrument_id`、`qlib_code`、`rqalpha_code`、`exchange`、`list_date` 和 `is_active`
- **AND** 对同一个活跃 `instrument_id`，`qlib_code` 和 `rqalpha_code` 都保持唯一

### Requirement: 交易日历与日期对齐
系统 SHALL 提供交易日历，能够为实验中的所有信号日期解析上一交易日和下一交易日。

#### Scenario: 解析下一交易日
- **WHEN** 桥接层收到 `signal_date`
- **THEN** 它从 `trading_calendar` 解析 `trade_date = next_trade_date(signal_date)`
- **AND** 如果 `signal_date` 不是有效交易日且没有显式日历修复步骤将其映射到前一个有效交易日，则拒绝该记录

### Requirement: 旧 Qlib 数据源退出当前运行链路
系统 MUST 从当前项目运行配置和数据注册中移除旧 Tushare-Qlib provider。

#### Scenario: 注销旧 cn_tushare 数据源
- **WHEN** 数据源切换门禁执行
- **THEN** 当前项目删除或注销 `/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data` 的运行配置、数据注册和派生数据引用
- **AND** 后续 Qlib 训练、score 生成和模型层复算不得读取该 provider

#### Scenario: 使用配置变量引用外部路径
- **WHEN** 运行配置引用上游 Qlib 项目、RQAlpha bundle、RQAlpha 派生 Qlib provider、冻结策略目录或 high-vol gate 文件
- **THEN** 配置通过 `${QLIB_PROJECT_ROOT}`、`${RQALPHA_BUNDLE_ROOT}`、`${RQALPHA_DERIVED_QLIB_PROVIDER_ROOT}`、`${FROZEN_STRATEGY_ROOT}` 和 `${HIGH_VOL_GATE_PATH}` 等变量表达
- **AND** 示例配置写入 `.env.example` 或 `config/external_resources.example.yml`，不得把本机绝对路径硬编码为唯一运行入口

#### Scenario: 阻止旧 provider 回流
- **WHEN** 运行 Qlib 训练、模型层复算或新基线配置校验
- **THEN** 如果配置仍引用旧 Tushare-Qlib provider 路径，校验必须失败
- **AND** 失败信息提示先完成 RQAlpha 派生 Qlib provider 切换

### Requirement: RQAlpha 数据覆盖报告
系统 SHALL 在冻结信号主回测前生成 RQAlpha 数据覆盖报告。

#### Scenario: 校验股票池和基准覆盖
- **WHEN** MVP-1 使用冻结 `csi300_csi500` 信号和 `SH000300` 基准运行
- **THEN** 系统生成 `rqalpha_data_coverage_report`，记录 `rqalpha_code`、`in_rqalpha_bundle`、`has_price_data_start`、`has_price_data_end`、`missing_trade_dates_count`、`first_missing_trade_date`、`last_missing_trade_date`、`is_benchmark_available` 和 `benchmark_rqalpha_code`
- **AND** 报告必须覆盖冻结信号中的证券代码、映射后的 RQAlpha 代码和基准代码

#### Scenario: 阻塞关键覆盖缺口
- **WHEN** RQAlpha 数据缺少基准、关键交易日历或大量目标证券价格数据
- **THEN** MVP-1 主回测被阻塞
- **AND** 阻塞信息指向 `rqalpha_data_coverage_report` 中的缺口摘要

### Requirement: RQAlpha Bundle 单一行情上游血缘
系统 SHALL 将 RQAlpha bundle 注册为后续 Qlib 训练和 RQAlpha 回测的单一行情上游。

#### Scenario: 注册 RQAlpha bundle manifest
- **WHEN** 项目准备使用 `/Users/liuyuan/.rqalpha/bundle` 或配置化 RQAlpha bundle 作为统一数据源
- **THEN** 系统生成 `rqalpha_bundle_manifest`，记录 bundle 路径、文件清单、文件大小、sha256、交易日历范围、证券数量、基准覆盖和生成时间
- **AND** manifest 至少覆盖 `stocks.h5`、`indexes.h5`、`funds.h5`、`futures.h5`、`trading_dates.npy`、`instruments.pk`、`suspended_days.h5`、`st_stock_days.h5`、`dividends.h5`、`split_factor.h5` 和 `ex_cum_factor.h5` 的可用性

#### Scenario: 抽取 RQAlpha bundle 到标准仓库
- **WHEN** 将 RQAlpha bundle 作为仓库上游
- **THEN** 系统抽取或映射 `dim_instrument`、`trading_calendar`、`daily_bar`、`daily_status` 和 `corporate_action`
- **AND** 仓库快照记录 `rqalpha_bundle_manifest_sha256`、字段映射版本、复权策略、状态字段策略和已知缺口

#### Scenario: 生成切换验收报告
- **WHEN** RQAlpha bundle 已抽取为标准仓库
- **THEN** 系统生成切换验收报告，记录日历、证券、字段映射、复权策略、停牌/ST 状态、缺失字段和 Qlib provider 导出 id
- **AND** 验收报告不得要求旧 Tushare-Qlib provider 作为并行行情源

#### Scenario: 禁止非 RQAlpha 血缘训练数据源
- **WHEN** Qlib 训练或模型层复算启动
- **THEN** 实验元数据必须记录 RQAlpha bundle manifest、仓库快照和 Qlib provider 导出 id
- **AND** 如果训练 provider 不是 RQAlpha 派生 provider，实验不得启动

### Requirement: 每日数据更新到最新交易日
系统 SHALL 支持将 RQAlpha bundle 单一行情上游更新到当前可获得的最新交易日，并级联刷新当前项目数据快照。

#### Scenario: 发现当前最新交易日
- **WHEN** 每日更新 dry-run 执行
- **THEN** 系统读取当前 RQAlpha bundle manifest、`trading_dates.npy`、股票/指数日线文件和状态文件覆盖范围
- **AND** 报告 `current_latest_trade_date`、`target_latest_trade_date`、缺失交易日、预计新增文件或数据集、所需凭证和是否需要联网

#### Scenario: 运行 RQAlpha bundle 更新
- **WHEN** 执行正式每日更新
- **THEN** 系统通过 RQAlpha `update-bundle --data-bundle-path` 或等价受控流程更新唯一 RQAlpha bundle
- **AND** 更新命令、RQAlpha 版本、`rqdatac` 凭证来源说明、并发参数、压缩参数、日志路径和退出码写入更新审计

#### Scenario: 校验更新后最新交易日
- **WHEN** bundle 更新完成
- **THEN** 系统重新生成 `rqalpha_bundle_manifest` 并确认 `latest_trade_date` 不早于目标最新交易日
- **AND** 关键文件 `stocks.h5`、`indexes.h5`、`trading_dates.npy`、`instruments.pk`、`suspended_days.h5`、`st_stock_days.h5`、`dividends.h5`、`split_factor.h5` 和 `ex_cum_factor.h5` 的 sha256、大小和覆盖范围被记录
- **AND** 如果交易日历显示最新交易日但股票或指数日线缺失该日期，更新失败且不得晋升 active snapshot

#### Scenario: 级联刷新 warehouse 和 Qlib provider
- **WHEN** 更新后 bundle 校验通过
- **THEN** 系统生成新的 Parquet warehouse snapshot 和新的 RQAlpha 派生 Qlib provider export
- **AND** 新快照记录 `previous_manifest_sha256`、`new_manifest_sha256`、`added_trade_dates`、`latest_trade_date`、`warehouse_snapshot_id` 和 `qlib_provider_export_id`

#### Scenario: 晋升 active snapshot
- **WHEN** 新 warehouse、Qlib provider 和训练血缘准入门全部校验通过
- **THEN** 系统将新的 manifest / warehouse / provider export 标记为 active snapshot
- **AND** 旧实验继续引用原始 manifest、warehouse 和 provider export，不得被每日更新回写或改名覆盖

#### Scenario: 每日更新失败恢复
- **WHEN** 每日更新任一步骤失败、超时或中断
- **THEN** 系统保留失败审计、日志、临时输出目录和恢复命令
- **AND** active snapshot 保持在更新前版本，后续训练和回测不得使用半更新数据

### Requirement: Point-In-Time 数据纪律
系统 MUST 确保历史基本面和成分数据只暴露信号日当时可获得的信息。

#### Scenario: 校验 PIT 基本面
- **WHEN** `fundamentals_pit` 被用于为某个信号日构建特征或过滤条件
- **THEN** 系统只读取 `announce_date` 不晚于 `signal_date` 的记录
- **AND** 记录该次特征生成使用的数据版本

#### Scenario: 校验历史指数成分
- **WHEN** 为某个信号日构建 CSI300、CSI500、CSI800 或自定义指数 股票池
- **THEN** 股票池 使用该 `signal_date` 当日或之前生效的 `index_member` 记录
- **AND** 禁止把当前指数成分用于所有历史日期

### Requirement: A 股可交易状态
系统 SHALL 建模研究过滤和执行模拟所需的 A 股可交易约束。

#### Scenario: 校验每日可交易字段
- **WHEN** 校验 `daily_status`
- **THEN** 每条 `(date, instrument_id)` 记录包含停牌、ST、涨停、跌停、可交易性、换手和上市天数字段
- **AND** 在生成目标权重前，缺失状态数据会进入数据质量报告
