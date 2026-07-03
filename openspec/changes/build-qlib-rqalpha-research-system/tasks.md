## 0. MVP 阶段与优先级门禁

- [x] 0.1 [P0-MVP0] 将第一版实现范围命名并收敛为 `frozen_signal_to_rqalpha_mvp`，明确完整研究平台能力进入后续阶段
- [x] 0.2 [P0-MVP0] 完成 MVP-0：RQAlpha 执行路径 spike，生成 `execution_spike_report.md`、`rqalpha_cli_help.txt`、`execution_assumption.yml`、订单/成交/价格证据和日志
- [x] 0.3 [P0-MVP1] 完成 MVP-1：冻结 `csi300_csi500` score 到 Top5 hold5 RQAlpha 回测的最小闭环，只使用最小数据输入和已验证执行协议
- [x] 0.4 [P0-MVP2] 完成数据源切换门禁：Qlib 训练 provider 切换为 RQAlpha 派生 provider，旧 Tushare-Qlib provider 从当前项目运行配置、注册和派生数据引用中移除
- [x] 0.5 [P0-MVP2] 完成每日数据更新门禁：支持 RQAlpha bundle 更新到当前可获得最新交易日，并级联刷新 manifest、warehouse、RQAlpha 派生 Qlib provider 和 active snapshot
- [x] 0.6 [P1-MVP2] 完成 MVP-2 增强：在数据源切换和每日更新门禁通过后再增加成本压力、hold10/hold20 对照、订单拒绝审计、现金暴露分析和 Qlib/RQAlpha 对账
- [x] 0.7 [P3-PLATFORM] 将完整 A 股数据仓库、滚动训练、中性化、TopKDropout、Alpha158 新基线训练和优化器能力标记为 P3 平台化任务
- [x] 0.8 [P0-MVP0] 为任务维护优先级标签：`[P0-MVP0]`、`[P0-MVP1]`、`[P0-MVP2]`、`[P1-MVP2]`、`[P2-MVP2]`、`[P3-PLATFORM]`

## 1. 项目初始化

- [x] 1.1 [P0-MVP0] 创建研究项目目录结构，覆盖 `config/`、`data/`、`src/`、`artifacts/`、`notebooks/` 和 `tests/`
- [x] 1.2 [P0-MVP0] 增加 Python 项目元数据、依赖文件、格式化/测试配置和 README 快速开始说明
- [x] 1.3 [P0-MVP0] 更新 `.gitignore`，确保生成数据、Qlib bin 文件、模型、结果 pickle、报告、日志、缓存和虚拟环境不会被提交
- [x] 1.4 [P0-MVP0] 增加 `frozen_signal_to_rqalpha_mvp` 默认配置；Alpha158 + LightGBM 配置标记为 [P3-PLATFORM] 后续基线
- [x] 1.5 [P0-MVP0] 增加外部资源清单，记录 `/Users/liuyuan/Documents/qlib`、上游 `.venv`、冻结策略目录、源信号文件、high-vol 门控文件及其可移植边界；旧 Qlib 数据源仅作为历史审计事实
- [x] 1.6 [P0-MVP0] 记录上游依赖快照和当前项目依赖差异，包括缺失的 RQAlpha、DuckDB 和 Polars
- [x] 1.7 [P0-MVP0] 增加 `.env.example` 或 `config/external_resources.example.yml`，使用 `${QLIB_PROJECT_ROOT}`、`${RQALPHA_BUNDLE_ROOT}`、`${RQALPHA_DERIVED_QLIB_PROVIDER_ROOT}`、`${FROZEN_STRATEGY_ROOT}`、`${HIGH_VOL_GATE_PATH}` 引用外部资源

## 2. 数据仓库基础

- [x] 2.1 [P3-PLATFORM] 定义 instruments、交易日历、日线行情、每日状态、行业、指数成分、PIT 基本面和公司行为的 Parquet 仓库结构
- [x] 2.2 [P3-PLATFORM] 实现仓库校验，覆盖必需表、必需字段、唯一性、日期范围和缺失状态字段
- [x] 2.3 [P0-MVP1] 实现 `dim_instrument` 的代码映射校验，覆盖 `instrument_id`、`qlib_code` 和 `rqalpha_code`
- [x] 2.4 [P0-MVP1] 实现 `prev_trade_date` 和 `next_trade_date` 交易日历工具
- [x] 2.5 [P1-MVP2] 增加 calendar、instruments、bars、status、industry 和 index membership 测试夹具
- [x] 2.6 [P0-MVP1] 记录 `/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data` 的历史审计事实；该 provider 后续不再作为当前项目运行输入
- [x] 2.7 [P0-MVP1] 增加校验，确保冻结信号实验记录所依赖的外部历史来源指纹，后续新训练切换到 RQAlpha 派生 provider
- [x] 2.8 [P0-MVP1] 将仓库表区分为 MVP 阻塞输入和完整研究输入；MVP 只阻塞 `dim_instrument`、`trading_calendar`、`daily_status`、冻结 score、high-vol gate 和 RQAlpha 数据覆盖检查
- [x] 2.9 [P0-MVP1] 增加 `warehouse_validation_mode`，支持 `mvp_frozen_signal` 和 `full_research`
- [x] 2.10 [P0-MVP1] 生成 `rqalpha_data_coverage_report`，字段覆盖 `rqalpha_code`、`in_rqalpha_bundle`、`has_price_data_start`、`has_price_data_end`、`missing_trade_dates_count`、`first_missing_trade_date`、`last_missing_trade_date`、`is_benchmark_available` 和 `benchmark_rqalpha_code`

## 3. Qlib 研究流水线

- [x] 3.1 [P3-PLATFORM] 实现 warehouse-to-Qlib 导出脚手架和元数据采集
- [x] 3.2 [P3-PLATFORM] 增加 Qlib 训练配置模板，覆盖单次 train/valid/test、年度滚动和季度滚动模式
- [x] 3.3 [P0-MVP1] 实现从 Qlib `SignalRecord` `pred.pkl`、DataFrame 或 Series 到标准 score Parquet 的预测归一化
- [x] 3.4 [P0-MVP1] 增加 score 导出元数据、校验报告、model recorder 字段和 DataHandler 预处理来源记录
- [x] 3.5 [P3-PLATFORM] 增加 Qlib score 诊断，覆盖覆盖率、IC、Rank IC、score 分布和 Top-N 行业集中度
- [x] 3.6 [P0-MVP1] 增加预测归一化、重复检测、非法 score 和必需元数据测试
- [x] 3.7 [P0-MVP1] 增加 `alpha_high_vol_v1_gen_003_018_6b83555d` 的 `csi300_csi500` Series score 冻结信号导入，不重训、不修改上游产物
- [x] 3.8 [P1-MVP2] 增加原始 `signals/test/gen_003_018_6b83555d_label5_test.pkl` 的对照导入支持
- [x] 3.9 [P0-MVP1] 校验冻结信号元数据，包括 MultiIndex 名称、日期范围、股票数量、行数、源路径、sha256、genome、标签和股票池

## 4. 信号桥接

- [x] 4.1 [P0-MVP1] 使用 `dim_instrument` 实现 Qlib 到 RQAlpha 的证券代码映射
- [x] 4.2 [P0-MVP1] 使用交易日历实现 `signal_date` 到 `trade_date` 的对齐
- [x] 4.3 [P0-MVP1] 实现 score 清洗，覆盖 NaN、无限值、非法日期、未映射代码、上市天数不足、ST、停牌、低换手和缺失状态数据
- [x] 4.4 [P0-MVP1] 实现桥接审计输出，按原因和日期统计排除数量
- [x] 4.5 [P3-PLATFORM] 实现 raw、industry-neutral 和 industry-size-neutral score 版本，且只使用 signal-date 可得数据
- [x] 4.6 [P0-MVP1] 增加代码映射、下一交易日对齐、非法日期拒绝、过滤和中性化输入边界测试
- [x] 4.7 [P0-MVP1] 实现本地 q67 门控文件的 high-vol 门控导入，并为非 high-vol 日期输出现金-only 审计行
- [x] 4.8 [P0-MVP1] 记录门控来源，并明确区分本地 q67 high-vol 代理与归档 `primary_regime=high_vol`
- [x] 4.9 [P0-MVP1] 明确 high-vol gate 默认按 `signal_date` 判定；如改用 `trade_date` gate，必须记录交易前可得性证据
- [x] 4.10 [P0-MVP1] 在元数据中记录 `default_gate_date = signal_date` 和 `trade_date_gate_allowed = false`

## 5. 组合构建

- [x] 5.1 [P0-MVP1] 实现目标权重结构和按组合版本写出 Parquet 的写出器
- [x] 5.2 [P3-PLATFORM] 实现 TopK 等权构建，默认 Top100、3% 现金缓冲、1.5% 单票上限和周频调仓
- [x] 5.3 [P0-MVP1] 实现总权重、单票权重、非负权重、可交易性、换手阈值和 `trade_date = next_trading_date(signal_date)` 校验
- [x] 5.4 [P3-PLATFORM] 实现 TopKDropout 构建，覆盖 `topk`、`n_drop`、当前持仓、卖出候选、买入候选和审计原因
- [x] 5.5 [P1-MVP2] 增加 TopK 等权、可选股票不足、最大权重裁剪、dropout 换手和约束失败测试
- [x] 5.6 [P0-MVP1] 实现 `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 目标权重生成，使用 TopK=5、hold=5、high-vol-only 暴露和非门控日期现金-only
- [x] 5.7 [P1-MVP2] 为同一冻结信号和门控生成 hold10、hold20 对照组合版本
- [x] 5.8 [P0-MVP1] 实现目标权重状态机产物边界：`raw_score`、`clean_score`、`gated_score`、`candidate_selection`、`desired_target_weight`、`executable_target_weight`、`submitted_orders`、`actual_positions`、`portfolio_returns`
- [x] 5.9 [P0-MVP1] 拆分 `target_weights.parquet` 和 `portfolio_state.parquet`，区分证券级目标权重与交易日级组合状态
- [x] 5.10 [P0-MVP1] 增加 `action_type` 和 `portfolio_state`，区分缺行、显式零权重、cash-only、forced liquidation、no-signal、blocked 和 partial execution
- [x] 5.11 [P0-MVP1] 明确 `desired_target_weight`、`executable_target_weight` 和绩效分析字段的信息时点边界
- [x] 5.12 [P0-MVP1] 形式化 hold=5 规则，记录 `holding_period_unit`、`entry_policy`、`exit_policy`、`overlap_policy`、`rebalance_policy`、`weight_policy` 和 `gate_priority`
- [x] 5.13 [P0-MVP1] 明确 high-vol 与 hold=5 冲突时 gate 优先，非 high-vol 日期生成清仓目标，并在报告中说明这是系统验收口径

## 6. RQAlpha 回测执行

- [x] 6.1 [P0-MVP0] 针对 T+1 执行路径做源码兼容 spike：T+1 `open_auction`、`1m next_bar` 和日频 `current_bar` 回退
- [x] 6.2 [P0-MVP1] 实现 `src/rqalpha_strategy/qlib_target_weight.py`，加载目标权重、按交易日分组、保留信号日、更新股票池、过滤可交易性并提交目标组合订单
- [x] 6.3 [P0-MVP0] 增加所选源码兼容执行路径的 RQAlpha 配置，覆盖基准、初始资金、成本、滑点、analyser 输出和进度展示
- [x] 6.4 [P0-MVP0] 增加命令封装或文档，使用 `-mt` / `--matching-type`，并提示已核对 RQAlpha 源码会把日频 `next_bar` 降级
- [x] 6.5 [P1-MVP2] 使用 `sys_simulation.slippage` 和 `sys_transaction_cost` multiplier 字段实现 10bp、20bp、30bp、50bp 成本压力配置
- [x] 6.6 [P0-MVP1] 实现 RQAlpha pickle 结果导出，生成 summary、portfolio、基准、positions、trades、turnover 和 config snapshot 文件
- [x] 6.7 [P0-MVP1] 将 `order_target_portfolio_smart` 返回的 Order 或拒单原因持久化到按交易日审计输出
- [x] 6.8 [P0-MVP1] 增加目标权重加载、空交易日、非法 bar、停牌/ST 过滤、日频 next-bar 拒绝、订单结果审计和结果导出的测试或空跑校验
- [x] 6.9 [P0-MVP1] 为冻结 high-vol Top5 组合增加首个验证 RQAlpha 运行配置，基准使用 `SH000300` 或其 RQAlpha 映射代码
- [x] 6.10 [P0-MVP0] 增加 RQAlpha 版本锁定和源码审计，记录 `rqalpha --version`、`rqalpha run -h`、`pip freeze`、源码 zip 哈希、关键源码文件哈希、`-mt` / `-me` 可用性和日频 `next_bar` 降级日志
- [x] 6.11 [P0-MVP0] 为每个 RQAlpha 结果写入 `execution_label`，只允许 `t_plus_1_open_auction_verified`、`minute_next_bar_verified`、`daily_current_bar_fallback`
- [x] 6.11a [P0-MVP0] 定义 `execution_assumption.yml` 结构，记录 `execution_label`、`trigger_phase`、`signal_date_policy`、`target_trade_date_policy`、`order_submit_time`、`fill_price_basis`、`valuation_price_basis`、`frequency`、`matching_type`、`is_t_plus_1`、`is_open_execution`、`is_fallback` 和 `evidence_paths`
- [x] 6.12 [P0-MVP0] 单独测试 `order_target_portfolio_smart` 对缺失当前持仓、空目标组合、目标权重为 0、open auction 价格、停牌、涨跌停和 ST 的行为
- [x] 6.13 [P0-MVP1] 增加残留持仓审计字段：`is_residual_position`、`residual_reason`、`days_since_target_zero`、`retry_sell_flag` 和实际持仓权重
- [x] 6.14 [P1-MVP2] 拆分订单审计产物为 `order_requests.parquet`、`order_submissions.parquet`、`trades.parquet` 和 `position_reconciliation.parquet`

## 7. 分析与报告

- [x] 7.1 [P0-MVP1] 实现核心绩效指标，覆盖收益率、波动率、Sharpe、回撤、Calmar、胜率、超额收益、信息比率和跟踪误差
- [x] 7.2 [P1-MVP2] 实现换手、交易笔数、平均持有期、单票权重和成本拖累分析
- [x] 7.3 [P2-MVP2] 实现暴露审计，覆盖行业、市值、流动性、波动率、动量、价值、股息和缺失输入说明
- [x] 7.4 [P1-MVP2] 实现 Qlib 与 RQAlpha 对账表和常见失败诊断
- [x] 7.5 [P1-MVP2] 首版报告固定为 Markdown + CSV/Parquet + PNG 图表 + `metadata.yml`，HTML 和 notebook 作为后续增强或探索工具
- [x] 7.6 [P1-MVP2] 实现评审归档压缩包，包含配置、命令、环境快照、数据范围、元数据、哈希、报告、日志和可复现说明
- [x] 7.7 [P1-MVP2] 将 `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 结果与冻结归档和本地 replay 摘要对账，并区分归档 `primary_regime` 与本地 q67 门控基线
- [x] 7.8 [P0-MVP1] 报告第一个验证策略的日期范围、信号哈希、交易日数、现金暴露、年化收益、IR、MaxDD、换手、订单数和差异分类
- [x] 7.9 [P0-MVP1] 强制报告 high-vol-only 首验的总交易日数、high-vol 日期数、实际持仓日期数、cash-only 日期数、平均股票暴露、投资日收益、全样本收益、持仓日收益、现金日收益、单票贡献集中度和 Top1 / Top5 收益贡献
- [x] 7.10 [P0-MVP0] 报告每次 RQAlpha 运行的 `execution_label`、实际触发阶段、成交价格假设、估值价格假设、是否 T+1 和是否回退

## 8. 实验治理

- [x] 8.1 [P0-MVP0] 实现实验 ID 生成和元数据采集，覆盖策略、模型、特征集、标签、股票池、调仓模式和运行日期
- [x] 8.2 [P0-MVP1] 实现 score 文件、目标权重文件、配置和结果产物的哈希采集
- [x] 8.3 [P0-MVP1] 将 A 股真实性和防泄漏检查清单加入实验完成校验
- [x] 8.4 [P2-MVP2] 增加代表性小范围数据、训练、预测和回测运行的性能预检命令
- [x] 8.5 [P2-MVP2] 为长时间数据、训练、预测和回测任务增加 checkpoint 和 resume 元数据
- [x] 8.6 [P2-MVP2] 增加进度日志约定，并记录长任务 `tail -f` 风格监控命令
- [x] 8.7 [P0-MVP1] 采集冻结产物来源，覆盖源项目根目录、清单哈希、模型路径、信号路径/哈希、标签、源运行 ID、股票池、基准、信号平移和被排除的大型源目录
- [x] 8.8 [P1-MVP2] 确保评审归档通过元数据/哈希引用外部数据源和冻结产物，除非明确要求生成可移植快照
- [x] 8.9 [P0-MVP0] 生成 `artifacts/environment/source_audit.json` 或等价元数据，记录本地源码、运行环境和执行协议证据
- [x] 8.10 [P0-MVP0] 在元数据中记录 MVP 阶段，禁止用 P2/P3 增强结果替代 MVP-0/MVP-1 闭环证据

## 9. 验证

- [x] 9.1 [P0-MVP1] 运行数据结构、日历、代码映射、score 校验、目标权重和报告计算单元测试
- [x] 9.2 [P0-MVP1] 运行测试夹具级 MVP 端到端流程，从样例 Qlib score 到目标权重、RQAlpha 兼容输入再到分析导出
- [x] 9.3 [P0-MVP1] 运行测试夹具级冻结信号流程，导入小型 Series score 样本、应用 high-vol 门控、生成 Top5 目标权重并校验来源元数据
- [x] 9.4 [P0-MVP0] 运行 `git diff --check`
- [x] 9.5 [P0-MVP0] 运行 `build-qlib-rqalpha-research-system` 的 OpenSpec 校验
- [x] 9.6 [P0-MVP0] 记录任何跳过的测试或不可用外部依赖，并提供替代验证证据
- [x] 9.7 [P0-MVP0] 验证主 RQAlpha 回测在执行路径 spike 未通过时会被阻塞
- [x] 9.8 [P0-MVP1] 验证缺行、零权重、cash-only、blocked、partial execution 和残留持仓语义不会互相混淆

## 10. RQAlpha 数据源切换为 Qlib 训练上游

- [x] 10.1 [P0-MVP2] 生成 RQAlpha bundle manifest，记录 `/Users/liuyuan/.rqalpha/bundle` 下 `stocks.h5`、`indexes.h5`、`funds.h5`、`futures.h5`、`trading_dates.npy`、`instruments.pk`、`suspended_days.h5`、`st_stock_days.h5`、`dividends.h5`、`split_factor.h5`、`ex_cum_factor.h5` 的文件清单、大小、sha256、日期范围和证券覆盖
- [x] 10.2 [P0-MVP2] 设计 RQAlpha bundle 到项目 Parquet warehouse 的字段映射，覆盖 `dim_instrument`、`trading_calendar`、`daily_bar`、`daily_status`、`corporate_action`、复权策略和缺失字段说明
- [x] 10.3 [P0-MVP2] 实现 RQAlpha bundle 到项目 Parquet warehouse 的抽取脚手架，先支持日频股票、指数、交易日历、停牌、ST、分红拆股和复权因子，不接入大体积生成物到 Git
- [x] 10.4 [P0-MVP2] 实现 RQAlpha 血缘仓库到 Qlib provider/Qlib bin 的导出脚手架，导出 calendar、instrument 和 open/high/low/close/volume/money/factor/vwap 等字段，并记录 `rqalpha_bundle_manifest_sha256` 和 `warehouse_snapshot_id`
- [x] 10.5 [P0-MVP2] 增加 RQAlpha 派生 Qlib provider 的最小加载验证，使用 Qlib DataHandler 或等价 smoke test 检查 calendar、instrument、feature 字段和日期范围可读
- [x] 10.6 [P0-MVP2] 删除或注销当前项目内旧 Tushare-Qlib provider 注册、配置引用和派生数据引用，确保后续运行不再读取 `/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data`
- [x] 10.7 [P0-MVP2] 定义并实现新 Qlib 训练实验的数据源准入门：训练 provider 必须是同一 RQAlpha bundle 派生 provider，否则训练配置校验失败
- [x] 10.8 [P0-MVP2] 更新后续 Alpha158/Alpha360 新基线训练模板，使其默认引用 RQAlpha 派生 provider，并移除旧 Qlib provider 参数入口
- [x] 10.9 [P1-MVP2] 生成 RQAlpha 数据源切换验收报告，记录 manifest、字段映射、仓库快照、Qlib provider 导出 id、加载验证结果和旧 provider 清理结果
- [x] 10.10 [P1-MVP2] 为 RQAlpha bundle manifest、字段映射、仓库抽取、Qlib provider 导出、旧 provider 禁用和血缘一致性校验补充单元测试或小样本回归测试

## 11. 每日数据更新到最新交易日

- [x] 11.1 [P0-MVP2] 设计每日更新配置模板，覆盖 `RQALPHA_BUNDLE_ROOT`、`RQDATAC_URI` 或凭证引用、`target_latest_trade_date_policy`、`dry_run`、`concurrency`、`compression`、`active_snapshot_dir` 和 `log_dir`
- [x] 11.2 [P0-MVP2] 增加 daily update dry-run 任务，读取当前 manifest、`trading_dates.npy`、股票/指数 h5 覆盖范围和状态数据覆盖范围，输出 `current_latest_trade_date`、`target_latest_trade_date`、缺失交易日和预计更新范围
- [x] 11.3 [P0-MVP2] 增加 RQAlpha `update-bundle` 执行封装设计，记录命令、版本、`rqdatac` 凭证来源说明、并发/压缩参数、日志路径和退出码
- [x] 11.4 [P0-MVP2] 增加更新后 bundle 校验，要求 `check-bundle`、manifest sha、关键文件大小/sha、交易日历与股票/指数日线最新交易日一致
- [x] 11.5 [P0-MVP2] 增加增量或候选 warehouse snapshot 刷新任务，记录 `previous_manifest_sha256`、`new_manifest_sha256`、`added_trade_dates`、`latest_trade_date` 和 `warehouse_snapshot_id`
- [x] 11.6 [P0-MVP2] 增加候选 RQAlpha 派生 Qlib provider 导出与 smoke 校验，记录 `qlib_provider_export_id`、字段覆盖和日期范围
- [x] 11.7 [P0-MVP2] 增加 active snapshot 晋升/回滚机制设计，只有全部校验通过后才更新 active manifest、warehouse 和 provider 指针
- [x] 11.8 [P0-MVP2] 增加训练准入门检查，声明 latest 数据的新训练必须使用 active snapshot，且 `latest_trade_date` 不落后于确认目标
- [x] 11.9 [P1-MVP2] 生成每日更新验收报告，包含 dry-run、更新命令、manifest diff、最新交易日、warehouse/provider 导出、active 晋升和失败恢复说明
- [x] 11.10 [P1-MVP2] 为每日更新 dry-run、manifest diff、active snapshot 晋升/回滚和训练准入门补充单元测试或小样本回归测试
