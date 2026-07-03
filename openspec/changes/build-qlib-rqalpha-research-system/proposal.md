## 背景原因

当前个人量化研究需要把 Qlib 的模型训练和预测能力，与 RQAlpha 更贴近交易规则的事件驱动回测能力连接起来。直接在 Qlib 内得出最终结论，或在 RQAlpha `handle_bar` 中调用复杂模型，都会让信号生成、交易执行、成本约束和审计边界混在一起，难以复现和排查日期错位、未来函数等问题。

本变更的目标是建立一套可复现、可审计、可逐步接近实盘的 A 股日频 / 周频 / 月频股票多因子研究系统：Qlib 负责数据处理、因子、训练和滚动预测；桥接层负责信号清洗、日期对齐、中性化、股票池过滤和目标权重生成；RQAlpha 负责读取目标权重并完成事件驱动交易模拟；分析层负责绩效、暴露、换手、成本压力和 Qlib/RQAlpha 对账。

根据评审意见，本 change 的第一版实现范围需要从“完整研究平台”收敛为 `frozen_signal_to_rqalpha_mvp`：先完成 RQAlpha 执行协议确认，再跑通冻结 Qlib 信号到 RQAlpha 的可审计最小闭环，最后再追加成本压力、对账和报告增强。完整数据仓库、中性化、TopKDropout、Alpha158 重新训练和复杂暴露归因保留为后续平台化阶段。

## 变更内容

- 新建统一项目结构，覆盖 `config/`、`data/`、`src/`、`artifacts/`、`notebooks/`、`tests/` 等研究目录。
- 建立 A 股统一数据仓库约定，使用 RQAlpha bundle 作为当前项目唯一行情上游，通过 Parquet/DuckDB/Polars/Pandas 承载行情、交易日历、股票主数据、状态、行业、指数成分、PIT 基本面和公司行为数据，并通过 `warehouse_validation_mode` 区分首轮冻结信号 MVP 校验与完整研究校验。
- 将 Qlib 训练数据源切换前置为 MVP-2 的优先门禁：在重新训练 Qlib 模型或新增 Alpha158/Alpha360 基线前，必须完成 `RQAlpha bundle -> 项目 Parquet warehouse -> Qlib provider` 的受控转换路径，并从当前项目运行配置和数据注册中移除旧 Tushare-Qlib provider。
- 新增每日数据更新能力：支持使用 RQAlpha `update-bundle` 或等价受控更新流程，将唯一行情上游更新到当前可获得的最新交易日，并级联生成新的 manifest、warehouse snapshot、RQAlpha 派生 Qlib provider、血缘校验和更新报告。
- 建立 Qlib 研究输出约定，支持 Alpha158 / Alpha360 / 自定义因子，LightGBM / GRU / CatBoost 等模型训练，滚动预测，并输出带元数据的每日股票 score。
- 明确允许迁移或复用上游 Qlib 项目 `/Users/liuyuan/Documents/qlib` 中已存在的依赖和冻结研究产物，但旧 Qlib 数据源不再作为当前项目运行输入；冻结历史来源只保留路径、版本、哈希、覆盖范围和不可迁移边界说明。
- 将冻结策略 `alpha_high_vol_v1_gen_003_018_6b83555d` 的 `csi300_csi500` 扩池信号作为当前项目第一个正式验证策略输入，第一轮不重训模型、不重算信号。
- 新增 RQAlpha 执行协议 spike 作为阻塞性前置验收，必须锁定本地 RQAlpha 版本、CLI 参数、日频 `next_bar` 降级行为、`open_auction` / `handle_bar` 下单语义、`order_target_portfolio_smart` 返回结构和机器可读 `execution_assumption.yml` 后，才允许运行主回测。
- 新建 Qlib 到 RQAlpha 的桥接层，完成代码映射、`signal_date` / `trade_date` 对齐、score 清洗、中性化、股票池过滤、交易可行性字段和 `target_weight` 生成。
- 新建目标权重状态机约定，明确 `raw_score -> clean_score -> gated_score -> desired_target_weight -> executable_target_weight -> submitted_orders -> actual_positions -> portfolio_returns` 的产物边界，将证券级 `target_weights.parquet` 与组合级 `portfolio_state.parquet` 拆分，并区分“缺少目标权重行”“显式零权重”“cash-only 状态”和“残留持仓”。
- 新建 RQAlpha 目标权重回测能力，策略只读取 `target_weight` 并在调仓日按交易约束下单，主回测使用经源码验证的执行路径并明确标注成交时点，支持成本和滑点配置。
- 新建绩效分析与审计能力，输出净值、超额收益、回撤、换手、交易、持仓、行业/风格暴露、成本敏感性和 Qlib/RQAlpha 对账结果。
- 新建实验版本治理能力，要求每个实验保存唯一 ID、配置快照、数据版本、模型版本、score/target_weight 哈希、回测结果、报告和 Git commit 哈希。
- 新建针对量化常见风险的验证与测试体系，覆盖日期错位、未来函数、PIT 对齐、股票池幸存者偏差、全样本标准化、代码映射、权重约束和回测输出。

## 能力范围

### 新增能力

- `research-project-structure`: 定义 Qlib + RQAlpha 个人量化研究项目的目录、配置、数据、源码、产物和测试布局。
- `a-share-data-warehouse`: 定义 A 股统一数据仓库、关键表 结构、交易日历、股票状态、行业、指数成分和 PIT 基本面约束。
- `qlib-research-pipeline`: 定义 Qlib 数据接入、DataHandler、模型训练、滚动预测、score 导出和模型元数据管理。
- `signal-bridge`: 定义 Qlib score 到 RQAlpha target_weight 的代码映射、日期协议、score 清洗、中性化、股票池过滤和审计输出。
- `target-portfolio-construction`: 定义 TopK 等权、TopKDropout、行业中性和后续优化器目标权重的组合构建契约。
- `execution-time-protocol`: 定义 RQAlpha 版本锁定、CLI/源码审计、T+1 执行路径 spike、执行标签和主回测准入规则。
- `rqalpha-backtest-execution`: 定义 RQAlpha 目标权重策略、源码兼容执行协议、交易约束、成本滑点配置和回测产物导出。
- `performance-analysis-reporting`: 定义绩效、超额收益、回撤、换手、暴露、成本敏感性、Qlib/RQAlpha 对账和评审报告归档。
- `experiment-governance`: 定义实验 ID、版本元数据、可复现记录、性能预检、断点续跑、进度日志、测试验证和防未来函数检查。

### 修改能力

- 无。

## 影响范围

- 新增 Python 研究工程骨架，后续主要影响 `config/`、`src/data_pipeline/`、`src/qlib_research/`、`src/bridge/`、`src/rqalpha_strategy/`、`src/analysis/`、`src/utils/`、`tests/`、`notebooks/` 和 `artifacts/`。
- 需要 Python 量化研究依赖，包括但不限于 Qlib、RQAlpha、pandas、polars、pyarrow、duckdb、numpy、scipy、scikit-learn、lightgbm、catboost、matplotlib/plotly、pytest；GRU 模型还可能需要 PyTorch。
- 当前可复用的上游 Qlib 虚拟环境位于 `/Users/liuyuan/Documents/qlib/.venv`，已覆盖 Qlib、LightGBM、Tushare、PyArrow、scikit-learn 等研究依赖，但未安装 RQAlpha、DuckDB、Polars；当前项目运行环境需要显式补齐差异依赖。
- 旧 Qlib 数据源 `/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data` 已不再作为当前项目运行输入；后续任务必须删除或注销当前项目内对它的注册、配置和派生数据引用，仅在冻结历史审计说明中保留来源边界。
- 当前唯一行情上游为 RQAlpha bundle `/Users/liuyuan/.rqalpha/bundle`，已作为 MVP-1 回测执行数据源；后续必须生成 bundle manifest、字段映射、仓库快照和 Qlib provider 导出记录，并把新 Qlib 训练配置默认切换到 RQAlpha 派生 provider。
- 每日更新能力会触发联网、凭证、RQDatac/RQAlpha 授权、增量文件一致性和最新交易日判定风险；实现时必须先做 dry-run 或小样本更新验证，并把更新前后 manifest 指纹、最新交易日、变更文件、失败恢复命令和日志路径写入审计产物。
- 需要明确 A 股数据源和授权边界。第一版 MVP 使用 `warehouse_validation_mode = mvp_frozen_signal`，只强制最小数据集：`dim_instrument`、`trading_calendar`、`daily_status`、冻结 score、high-vol gate 和 RQAlpha 数据覆盖检查；完整 `daily_bar`、`industry`、`index_member`、`fundamentals_pit`、`corporate_action` 和风格暴露输入在 `warehouse_validation_mode = full_research` 下校验并进入后续完整研究阶段。
- 输出路径会产生较多本地研究产物，需通过 `.gitignore` 或产物目录策略避免把大体积数据、模型和回测结果误提交。
