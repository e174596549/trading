## 背景

本项目当前处于研究系统初始化阶段，目录中已有 OpenSpec 配置和 Qlib、RQAlpha 源码压缩包，但尚未形成可执行的研究工程。用户提供的目标文档明确了系统定位：Qlib 是研究与预测引擎，RQAlpha 是交易规则回测与执行模拟引擎，中间必须有桥接层把 score 转为可审计、可版本化的 target_weight。

目标市场是 A 股日频 / 周频 / 月频股票多因子策略。A 股研究必须显式处理交易日历、上市/退市、ST、停牌、涨跌停、指数成分历史、PIT 基本面、复权、流动性和交易成本。系统也必须避免常见量化错误：日期错位、未来函数、幸存者偏差、全样本标准化、样本内过拟合和股票池定义漂移。

本设计把工作拆成五层：

1. 数据层：统一数据仓库和 Qlib/RQAlpha 所需数据导出。
2. 研究层：Qlib 因子、训练、滚动预测和 score 导出。
3. 桥接层：代码映射、日期协议、score 清洗、中性化、股票池过滤和 target_weight 生成。
4. 回测层：RQAlpha 读取 target_weight 并执行事件驱动回测。
5. 分析层：绩效、暴露、换手、成本压力、对账和实验归档。

本轮源码核对新增以下约束，后续讨论和实现必须以源码行为为准：

- 当前根目录下的 `rqalpha-master.zip` 中，`sys_simulation/mod.py` 会把 `frequency == "1d"` 且 `matching_type == "next_bar"` 的配置降级为 `current_bar` 并输出 warning。因此，日频 `next_bar` 不能被当作 T+1 开盘成交的默认实现。
- 当前 RQAlpha CLI 注入的撮合参数是 `-mt` / `--matching-type`，不是旧资料中可能出现的 `-me` / `--match-engine`。
- `order_target_portfolio_smart` 只允许在 `OPEN_AUCTION` 和 `ON_BAR` 阶段调用，返回值是 `order_book_id -> Order 对象或拒单原因字符串`，这些返回值本身就是交易可行性审计输入。
- Qlib `SignalRecord` 会把模型预测保存为 `pred.pkl`；当预测是 Series 时会转换为包含 `score` 列的 DataFrame。桥接层应把这个 artifact 作为首要输入锚点。
- Qlib `DataHandlerLP.from_df()` 创建的是静态 DataFrame handler，不自动附带 learn/infer processors；如果使用该路径，自定义预处理和防泄漏边界必须由本项目显式负责。

本轮外部项目核对新增迁移约束：

- 上游 Qlib 项目实际位置为 `/Users/liuyuan/Documents/qlib`，不是当前项目的直接上一级目录；迁移文档和脚本必须使用已验证的绝对路径或可配置路径，不能假设 `../qlib` 存在。
- 上游 Qlib 虚拟环境 `/Users/liuyuan/Documents/qlib/.venv` 已安装 `pyqlib==0.1.dev2066`、`pandas==2.3.3`、`numpy==2.0.2`、`lightgbm==4.6.0`、`tushare==1.4.29`、`pyarrow==20.0.0`、`scikit-learn==1.6.1`；当前核对未安装 `rqalpha`、`duckdb`、`polars`。
- 旧 Qlib 数据源 `/Users/liuyuan/.qlib/qlib_data/cn_tushare_300_500_data` 只保留为历史审计事实，后续不再作为当前项目运行输入；当前项目应删除或注销对它的注册、配置和派生数据引用，不再把它列入可复用数据源。
- 冻结策略目录为 `/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d`。首个正式验证策略使用其 `csi300_csi500_replay/signals/gen_003_018_6b83555d_csi300_csi500_test.pkl`，该 Series 名称为 `score`，MultiIndex 为 `datetime` / `instrument`，覆盖 `2023-01-03` 到 `2026-06-24`、`839` 个交易日、`1036` 只股票、`667683` 行，sha256 为 `79646f9afb73ae9dff023cc8e5d9d7fd6c17e4033cc090be7de76c355a9cb242`。
- 原始测试信号 `signals/test/gen_003_018_6b83555d_label5_test.pkl` 仍作为对照输入，覆盖 `2023-01-03` 到 `2026-05-07`、`806` 个交易日、`367` 只股票、`240013` 行，sha256 为 `e71a1db57320a6e4a2d54d403172da150b8e31eea52074fe9353d78257138947`。
- 本地 high-vol replay 使用 `/Users/liuyuan/Documents/qlib/strategy_research_experiments/ga_v3_high_vol_fixed_horizon_q67_2023_to_provider_tail/config/signals/high_vol_signal.csv`，其定义是本地 q67 `market_equal_weight_trailing_volatility_proxy`，不等同于冻结归档源项目的 `primary_regime=high_vol` 原始逐日状态。任何报告必须显式标注这个口径差异。

本轮评审意见新增以下设计约束：

- 当前 change 的第一版名称和范围按 `frozen_signal_to_rqalpha_mvp` 收敛处理。完整 Qlib + RQAlpha 研究平台仍是长期方向，但首版只验收冻结信号到 RQAlpha 的可审计闭环。
- 实现必须按三阶段推进：MVP-0 先确认 RQAlpha 执行路径；MVP-1 再跑通冻结 high-vol 信号闭环；MVP-2 才增加成本压力、hold10/hold20、订单拒绝审计、现金暴露和 Qlib/RQAlpha 对账。
- T+1 执行路径 spike 是阻塞性前置任务。未生成 `execution_spike_report.md`、`rqalpha_cli_help.txt`、`execution_assumption.yml` 和订单/成交证据前，不允许把任何主回测描述为 T+1 开盘成交。
- 本地源码判断必须有版本锁定和证据产物：记录 `rqalpha --version`、`rqalpha run -h`、`pip freeze`、源码 zip 哈希、关键源码文件哈希、`-mt` / `-me` 参数可用性和日频 `next_bar` 降级日志。
- high-vol gate 默认按 `signal_date` 判定并锁定下一交易日目标，避免使用 trade_date 当日未知信息；若改用 `trade_date` gate，必须证明 gate 状态在交易前已知。
- 当前首验口径选择“gate 优先”：非 high-vol 日期目标股票暴露为 0，已有持仓也进入清仓目标。该选择只作为系统验收口径，不得直接外推为策略泛化结论。
- `target_weight` 缺行、显式零权重和 cash-only 行必须分清：缺行表示非调仓日不主动交易；显式零权重表示调仓日要求清仓；cash-only 表示策略明确要求股票暴露为 0 并记录原因。
- A 股残留持仓必须单独审计。若目标清仓但停牌、跌停或其他原因无法卖出，后续交易日必须继续标记 `is_residual_position`、`residual_reason`、`days_since_target_zero` 和 `retry_sell_flag`。
- 绝对路径只允许作为已验证本机事实写入设计和审计材料；运行配置必须通过 `${QLIB_PROJECT_ROOT}`、`${RQALPHA_BUNDLE_ROOT}`、`${RQALPHA_DERIVED_QLIB_PROVIDER_ROOT}`、`${FROZEN_STRATEGY_ROOT}`、`${HIGH_VOL_GATE_PATH}` 等变量表达，并提供 `.env.example` 或 `config/external_resources.example.yml`。

本轮二次评审进一步明确以下 P0 语义边界，进入 MVP-1 前必须同步到规格、任务和验收：

- 数据仓库必须提供 `warehouse_validation_mode`，其中 `mvp_frozen_signal` 只校验冻结信号闭环必需输入，`full_research` 才要求完整行情、行业、指数成分、PIT 基本面和公司行为表。
- `target_weights.parquet` 只保存证券级目标权重行；交易日级组合状态、cash-only、blocked、partial execution、状态原因和状态哈希写入 `portfolio_state.parquet`。
- high-vol gate 默认使用 `signal_date` 判定是否允许生成下一交易日 `trade_date` 的股票暴露；默认记录 `default_gate_date = signal_date` 和 `trade_date_gate_allowed = false`。
- `execution_label` 不能单独表达执行口径，必须由机器可读 `execution_assumption.yml` 同步记录触发阶段、日期策略、下单时点、成交价格、估值价格、频率、撮合类型、是否 T+1、是否开盘执行、是否回退和证据路径。
- 首轮 `hold=5` 明确定义为调仓间隔而不是逐笔持仓生命周期：high-vol `signal_date` 生成下一 `trade_date` Top5 等权目标，非 high-vol `signal_date` 生成下一 `trade_date` cash-only 或清仓目标，high-vol gate 优先于持有间隔。
- `desired_target_weight` 只能使用 `signal_time_available` 信息，`executable_target_weight` 可以使用 `pre_trade_available` 信息，绩效分析可以使用 `post_trade_realized` 信息但不得回灌到同日目标生成。

本轮数据源切换讨论进一步明确以下优先设计方向：

- 当前 MVP-1 已验证 RQAlpha bundle 可作为事件驱动回测执行数据源；后续重新训练 Qlib 模型或新增 Alpha158/Alpha360 基线前，必须先将 Qlib provider 切换为 RQAlpha 派生 provider。
- RQAlpha bundle 是当前项目唯一行情上游。它不能直接作为 Qlib provider 使用，必须经过受控转换：`RQAlpha bundle -> 项目 Parquet warehouse -> Qlib provider/exporter`。转换必须记录字段映射、复权口径、交易日历、停牌、ST、分红拆股、指数和基金/期货数据边界。
- 旧 Tushare-Qlib provider 退出当前项目运行链路。实现阶段需要删除或注销本项目内已生成的旧 provider 注册文件、配置引用和派生数据引用；外部原始目录不作为当前项目资源继续记录。
- 新训练实验的准入标准改为强制同源：Qlib 训练 provider、桥接层可交易状态和 RQAlpha 回测 bundle 必须指向同一个 RQAlpha bundle 指纹；否则不得作为当前项目正式训练或准实盘结论。

本轮每日数据更新讨论进一步明确以下设计方向：

- 每日数据更新能力必须建立在 RQAlpha bundle 单一行情上游之上，不能重新引入 Tushare-Qlib provider 或第二套价格源。
- 本地 RQAlpha CLI 已提供 `update-bundle` 命令，参数包括 `--data-bundle-path`、`--rqdatac/--rqdatac-uri`、`--compression` 和 `--concurrency`；该命令依赖 `rqdatac` 与有效凭证，执行时还可能受到当前 Python `urllib3` / LibreSSL warning 影响。
- 每日更新的目标不是“覆盖当前数据”，而是生成可审计的新快照：更新前 manifest、更新后 manifest、最新交易日、变更文件、增量交易日、warehouse snapshot、Qlib provider export、加载验证结果和日志路径都必须落盘。
- “最新交易日”必须来自更新后的 RQAlpha bundle `trading_dates.npy` 与实际数据文件覆盖共同确认；不能只因为自然日是交易日就声称更新到了该日，也不能使用未来日历中尚无行情的日期。
- 已完成实验必须继续引用原始 manifest / warehouse / provider export id；每日更新只提升新的 active snapshot，不能回写旧实验元数据或覆盖旧结果。

## 目标 / 非目标

**目标：**

- 建立一套能从 Qlib score 跑到 RQAlpha 源码兼容执行结果的最小闭环，并明确标注成交时点假设。
- 将第一版实现范围收敛为 `frozen_signal_to_rqalpha_mvp`，先证明执行协议、信号导入、桥接、目标权重、订单、持仓和报告链路可审计。
- 将已冻结策略信号作为第一个正式验证策略输入，优先验证“已有 Qlib 信号离开 Qlib 后进入桥接层和 RQAlpha 是否仍然可复现、可解释”。
- 让 `signal_date = T`、`trade_date = T+1 交易日` 成为强制协议，避免 T 日收盘信号 T 日收盘成交。
- 优先输出 `target_weight`，让组合构建逻辑脱离 RQAlpha 策略并可单独测试。
- 用 RQAlpha bundle 派生的统一数据仓库和 `dim_instrument` 约束 Qlib、桥接层、RQAlpha 和分析层的同源数据血缘。
- 在后续重新训练和新基线实验前，优先完成 RQAlpha bundle 到项目仓库和 Qlib provider 的受控转换路径。
- 支持每日把 RQAlpha bundle 更新到当前可获得的最新交易日，并级联刷新仓库快照、Qlib provider 和训练准入元数据。
- 支持 TopK 等权 MVP，并为 TopKDropout、行业中性、基本面融合和优化器目标权重预留扩展。
- 每次实验都能用 元数据、配置快照、哈希、报告和日志复现。
- 长任务具备性能预检、断点续跑和进度日志，完成后能生成可三方评审的报告压缩包。
- 配套单元测试、集成测试和数据质量检查，覆盖日期、权重、映射、未来函数和回测输出。

**非目标：**

- 第一版不在 RQAlpha 的 `handle_bar` 中实时训练或调用复杂 Qlib 模型。
- 第一版正式验证不重训 `alpha_high_vol_v1`，不重新搜索 genome，不重新计算冻结 pkl 信号；只允许做格式归一化、日期对齐、权重构建、执行模拟和对账。
- 第一版不实现分钟级或 tick 级交易模拟。
- 第一版不承诺接入真实券商 API、vn.py 或实盘自动下单。
- 第一版不把复杂优化器作为默认组合构建方式，CVXPY/Riskfolio 只作为后续增强方向。
- 第一版不实现完整 A 股数据仓库、PIT 基本面、完整公司行为、完整行业/风格暴露和 Alpha158 重新训练；这些进入后续完整研究平台阶段。
- 第一版冻结信号首验不基于 RQAlpha 派生 provider 重训模型；但数据源切换进入 MVP-2 前置门禁，优先级高于 hold10/hold20、成本压力和复杂对账增强。
- 第一版不自动联网更新或下载数据；每日更新能力先作为受控命令和审计流程设计，执行前必须明确凭证、网络和更新目标。
- 第一版不把 Qlib 原生回测作为最终准实盘结论，只作为基线对照。
- 第一版不把大体积原始数据、模型、pickle 结果和报告产物提交到 Git。

## 设计决策

### 决策 1：Qlib 只负责研究和预测，RQAlpha 只负责交易模拟

Qlib 负责数据处理、因子工程、模型训练、滚动预测、IC / Rank IC 和实验记录。RQAlpha 策略只读取已生成的 `target_weight`，执行交易可行性过滤和下单。

依据：这样能隔离预测逻辑和执行逻辑，避免在事件驱动循环里混入训练状态、模型加载、未来数据或不可复现的动态计算。

备选方案：

- 在 RQAlpha `handle_bar` 中调用 Qlib 模型：放弃，因为模型状态、运行性能和数据时间点难以审计。
- 只用 Qlib 回测：放弃作为最终结论，因为它无法充分模拟订单、撮合、交易成本和持仓约束。

### 决策 2：桥接层输出 target_weight，而不是只输出 score

Qlib score 先经过桥接层清洗、日期对齐、代码映射、中性化、过滤和组合构建，最终输出 `target_weights.parquet`。RQAlpha 只把当前持仓调到目标组合。

证券级目标权重写入 `target_weights.parquet`；组合级状态、cash-only 原因、blocked 原因、partial execution 状态和状态哈希写入 `portfolio_state.parquet`。两者通过 `experiment_id`、`portfolio_id`、`signal_date`、`trade_date` 和 `target_version` 关联，但不能把组合状态挤进证券级权重行。

依据：目标权重可以版本化、哈希化、单独回放和单独测试，行业/市值中性、换手约束、单票权重和现金 buffer 也更容易审计。拆分证券级权重和组合级状态后，缺行、显式零权重、cash-only、blocked 与 partial execution 的语义可以被机器校验。

备选方案：

- RQAlpha 内部读取 score 并做 TopK：适合快速原型，但组合构建逻辑难以复用到报告、实盘模拟或其他交易引擎。

### 决策 3：强制 signal_date / trade_date 双日期协议，并让执行日期跟随 trade_date

所有 score、clean_score、neutral_score 和 target_weight 都必须区分 `signal_date` 和 `trade_date`。日频主协议为 `signal_date = T 日收盘后信号`，`trade_date = next_trading_date(T)`。由于当前 RQAlpha 源码会把日频 `next_bar` 降级为 `current_bar`，策略执行不能再假设“在 T 日 handle_bar 下单并由日频 next_bar 自动 T+1 开盘成交”。目标权重策略应按 `trade_date` 执行，同时保留 `signal_date` 作为信号来源审计字段。

依据：日期错位是本系统最危险的失败模式。双日期字段让每个阶段都可以检查是否使用 T 日及以前数据生成 T+1 交易目标；按 `trade_date` 执行可以避免依赖 RQAlpha 日频 `next_bar` 的无效配置。

备选方案：

- 只保留一个 `date` 字段：放弃，因为无法判断是信号日、预测日、交易日还是成交日。
- 日频配置 `matching_type = next_bar`：当前源码会降级为 `current_bar`，放弃作为默认主路径。
- 主结果使用 `current_bar`：只允许作为回退 或敏感性测试，必须标明不是 T+1 开盘成交。

### 决策 3.1：T+1 成交时点需要先做执行路径 spike

当前可讨论的源码兼容路径有三条：

1. `trade_date = T+1`，在 T+1 的 `open_auction` 阶段调用 `order_target_portfolio_smart`，利用其默认 open auction 行为接近 T+1 开盘成交；前提是数据包支持所需开盘集合竞价或相关开盘数据。
2. 使用 `frequency = 1m` 和 `matching_type = next_bar`，在分钟事件中获得真实的下一 bar 语义；前提是有分钟数据，且运行成本明显更高。
3. 使用日频 `current_bar` 作为退化对照或保守/替代回测，但报告中必须明确它不是 T+1 开盘成交。

第一版实现前必须先完成小样本 spike，确认哪条路径能被当前 RQAlpha 源码和可用数据真实支持。

执行结果必须带 `execution_label`：

- `t_plus_1_open_auction_verified`：已证明在 T+1 `open_auction` 阶段按预期触发并成交。
- `minute_next_bar_verified`：已证明分钟级 `next_bar` 路径可用。
- `daily_current_bar_fallback`：日频 `current_bar` 回退，只能作为敏感性或替代结果，不得描述为 T+1 开盘成交。

报告还必须写清实际触发阶段、成交价格假设、估值价格假设、是否 T+1、是否回退。

每次 RQAlpha 运行还必须保存 `execution_assumption.yml`，至少包含 `execution_label`、`trigger_phase`、`signal_date_policy`、`target_trade_date_policy`、`order_submit_time`、`fill_price_basis`、`valuation_price_basis`、`frequency`、`matching_type`、`is_t_plus_1`、`is_open_execution`、`is_fallback` 和 `evidence_paths`。主报告引用该文件而不是只引用自由文本说明。

### 决策 4：数据仓库分为 MVP 最小集和完整研究集

长期以 Parquet 表作为主数据仓库，至少包含 `dim_instrument`、`trading_calendar`、`daily_bar`、`daily_status`、`industry`、`index_member`、`fundamentals_pit`、`corporate_action`。但第一版冻结信号 MVP 只强制最小数据集：`dim_instrument`、`trading_calendar`、`daily_status`、冻结 score、high-vol gate 和 RQAlpha 数据覆盖检查。

仓库校验入口必须显式接收 `warehouse_validation_mode`：

- `mvp_frozen_signal`：只阻塞冻结信号闭环必需输入，缺少完整行情、行业、指数成分、PIT 基本面和公司行为表不能阻塞 MVP-1。
- `full_research`：校验完整 A 股研究表结构、字段、日期覆盖和 PIT 语义，供平台化研究、重新训练和暴露归因使用。

完整 `daily_bar`、行业、指数成分、PIT 基本面、公司行为和风险/风格暴露输入进入后续完整研究阶段。

依据：RQAlpha bundle 已经承担交易执行数据源角色，后续 Qlib 训练也必须由同一 bundle 血缘派生，统一仓库用于把行情、日历、复权和状态口径固定下来。

备选方案：

- 第一版直接实现完整仓库：推迟，因为会拖慢冻结信号闭环验收；完整仓库仍作为后续平台化目标。
- 继续使用旧 Qlib provider 作为训练源：放弃。旧 provider 仅保留为冻结历史审计材料，不再进入当前项目运行链路。

### 决策 4.1：优先切换 Qlib 数据源到 RQAlpha 派生 provider

MVP-1 的冻结信号首验已经使用冻结 score 和 RQAlpha bundle 完成执行回测。下一步优先任务不是继续做成本压力或 hold 对照，而是先把 Qlib 训练 provider 切换为 RQAlpha 派生 provider，并清理当前项目内对旧 Tushare-Qlib provider 的注册、配置和派生数据引用。

推荐数据流如下：

```text
RQAlpha bundle
  ├─ stocks.h5 / indexes.h5 / funds.h5 / futures.h5
  ├─ trading_dates.npy
  ├─ instruments.pk
  ├─ suspended_days.h5 / st_stock_days.h5
  ├─ dividends.h5 / split_factor.h5 / ex_cum_factor.h5
  ▼
项目 Parquet warehouse
  ├─ dim_instrument
  ├─ trading_calendar
  ├─ daily_bar
  ├─ daily_status
  ├─ corporate_action
  └─ rqalpha_source_manifest
  ▼
Qlib provider / Qlib bin
  ├─ calendars/day.txt
  ├─ instruments/*.txt
  └─ features/$open/$close/$factor/...
  ▼
Qlib 训练 / 预测
  ▼
target_weight
  ▼
同源 RQAlpha bundle 回测
```

这个方向的核心目标不是“省一个数据源”，而是让训练、预测、可交易过滤和回测执行共享同一份价格、日历、复权和状态血缘。任何 Qlib 训练实验必须记录：

- `rqalpha_bundle_path`
- `rqalpha_bundle_manifest_sha256`
- `warehouse_snapshot_id`
- `qlib_provider_export_id`
- `calendar_range`
- `field_mapping_version`
- `adjustment_policy`
- `status_policy`
- `known_gaps`

在转换完成前，禁止启动新的 Qlib 训练、Alpha158/Alpha360 新基线或模型层复算。旧 Tushare-Qlib provider 相关的当前项目注册文件、配置引用和派生数据需要在切换任务中删除或注销；冻结策略原始信号仍按源 pkl 哈希保留为历史输入，不重训、不回写旧 provider。

依据：只有先完成 RQAlpha 派生 Qlib provider，后续训练和回测才能把问题收敛到模型、组合构建和执行协议本身。

备选方案：

- 直接让 Qlib 读取 RQAlpha bundle HDF5：放弃作为默认路径，因为 Qlib provider 需要明确 calendar、instrument、feature 字段和处理器语义，直接读取会绕过仓库校验和血缘记录。
- 重新建设 Tushare 行情仓库再同时导出 Qlib/RQAlpha：放弃作为当前 change 路线。当前项目以 RQAlpha bundle 为唯一行情上游。

### 决策 4.2：每日数据更新生成新快照，不覆盖旧实验

每日更新流程分为五段：

```text
更新前 active snapshot
  ├─ rqalpha_bundle_manifest_before
  ├─ warehouse_snapshot_before
  └─ qlib_provider_export_before
        │
        ▼
RQAlpha update-bundle / 受控 bundle 更新
        │
        ▼
更新后 bundle 校验
  ├─ check-bundle
  ├─ manifest_after
  ├─ latest_trade_date
  └─ changed_files / added_trade_dates
        │
        ▼
增量或全量重建当前项目 warehouse
        │
        ▼
导出新的 RQAlpha 派生 Qlib provider
        │
        ▼
latest snapshot promotion
  ├─ active_manifest_sha256
  ├─ active_warehouse_snapshot_id
  └─ active_qlib_provider_export_id
```

每日更新必须支持 dry-run：在不改动 active snapshot 的情况下，报告当前 bundle 最新交易日、目标最新交易日、预计新增交易日、需要更新的文件和可能阻塞项。正式更新通过后，才允许把新的 manifest / warehouse / provider export 标记为 active。

更新完成后的训练准入规则保持不变：Qlib 训练 provider、桥接层状态数据和 RQAlpha 回测 bundle 必须引用同一个更新后 manifest 指纹。若 warehouse 已更新但 provider 导出或加载验证未通过，新快照不得晋升为 active。

依据：量化研究需要同时满足“尽快拿到最新交易日”和“历史实验可复现”。把每日更新设计为追加快照和显式晋升，可以避免一边更新数据一边悄悄改变旧实验结论。

备选方案：

- 每天直接覆盖 `data/warehouse/rqalpha_derived` 和 `data/qlib_bin/rqalpha_derived`：放弃作为默认设计，因为失败中断会留下半更新状态，也会让旧实验难以追溯。
- 只运行 `rqalpha update-bundle` 后让 Qlib 直接读取 bundle：放弃，仍会绕过字段映射、复权策略和 provider 加载验证。

### 决策 5：首个正式验证策略采用冻结 high-vol alpha 信号

第一版正式验证策略为 `frozen-alpha-high-vol-v1-csi300-csi500-hold5`。输入使用冻结归档中的 `csi300_csi500` 扩池信号，不重训模型、不重算信号；组合口径以 high-vol-only 门控、TopK=5、hold=5 为主，hold=10/20 作为对照。非 high-vol 日期目标权重为 0 并持现金，基准使用 `SH000300` 对齐既有归档口径。

首验默认解释中，`hold=5` 表示调仓间隔而不是逐笔持仓生命周期：high-vol `signal_date` 生成下一 `trade_date` Top5 等权目标，非 high-vol `signal_date` 生成下一 `trade_date` cash-only 或清仓目标；如果 high-vol gate 与持有间隔冲突，gate 优先，并在报告中说明该口径只服务系统验收。

依据：用户已明确上游 Qlib 项目中冻结策略信号是当前项目第一个正式验证策略。它比重新训练 Alpha158 MVP 更适合作为桥接层和 RQAlpha 执行层的首个验收样本，因为已有冻结清单、信号哈希、复测报告和本地数据源 replay 结果可用于对账。

备选方案：

- 先做 `qlib_lgb_alpha158_csi800_weekly_top100`：改为后续基线策略，因为它需要重新训练和重新出分，不符合“冻结信号作为首个正式验证策略”的约束。
- 直接做 TopKDropout 或优化器组合：推迟到冻结信号可审计闭环之后，以免在基础日期、映射和执行口径未闭环前引入额外复杂度。
- 使用原始 `test` 信号作为主输入：改为对照输入，因为 `csi300_csi500` 扩池信号覆盖股票更多，更贴近当前数据源迁移目标。

### 决策 5.1：冻结 high-vol 首验只证明系统闭环，不证明策略泛化

`TopK=5`、`hold=5`、high-vol-only 和大量现金暴露会让收益高度依赖少数持仓日和少数股票贡献。首个验证策略用于验证系统链路，不得在报告中直接作为策略有效性的最终证据。

首验报告除常规年化收益外，必须输出总交易日数、high-vol 日期数、实际持仓日期数、cash-only 日期数、平均股票暴露、投资日收益、全样本收益、持仓日收益、现金日收益、单票贡献集中度、Top1 / Top5 收益贡献。

### 决策 5.2：目标权重采用显式状态机和残留持仓审计

桥接和执行之间的核心状态机为：

```text
raw_score
  -> clean_score
  -> gated_score
  -> candidate_selection
  -> desired_target_weight
  -> executable_target_weight
  -> submitted_orders
  -> actual_positions
  -> portfolio_returns
```

目标权重必须区分：

- 缺少 `target_weight` 行：该日不是调仓日，不主动交易。
- `target_weight = 0`：该日是调仓日，目标是清仓。
- `portfolio_state = cash_only`：策略明确要求股票暴露为 0，并记录 high-vol gate 或其他原因。
- `portfolio_state = blocked`：目标存在但因数据、可交易性或执行协议未通过而阻塞。
- `portfolio_state = partial_execution`：部分订单失败或残留持仓导致实际持仓偏离目标。

若目标清仓但实际无法卖出，系统必须记录残留持仓，并在下一交易日继续尝试或明确阻塞原因。

信息时点必须随状态机一并记录：

- `desired_target_weight` 只能使用 `signal_time_available` 信息，例如冻结 score、signal-date 可得日历、代码映射和已确认可在 signal-date 获得的门控状态。
- `executable_target_weight` 可以使用 `pre_trade_available` 信息，例如交易前已知的停牌、ST、涨跌停约束、RQAlpha 数据覆盖和可交易性过滤。
- `performance_analysis` 可以使用 `post_trade_realized` 信息，例如成交、持仓、估值、收益和残留持仓，但这些信息不能反馈到同日目标生成。

### 决策 6：报告和归档是完成标准的一部分

每次完整实验必须生成 `experiment_id`，保存 Qlib/RQAlpha 配置、数据版本、模型版本、score 哈希、target_weight 哈希、回测结果、分析报告、运行命令、环境摘要和 Git commit 哈希。最终输出评审压缩包。

首版评审报告的主形态固定为 Markdown + CSV/Parquet 明细 + PNG 图表 + `metadata.yml`，notebook 和 HTML 只作为探索或后续增强，不作为首轮主交付。

依据：量化实验的核心价值在于可复现和可审计。没有元数据和报告归档的回测结果，后续很难复核是否存在未来函数、成本偏差或参数漂移。

备选方案：

- 只保存 result.pkl：放弃，因为 pickle 结果无法单独说明数据、配置、信号和执行假设。

## 风险 / 权衡

- [风险] RQAlpha bundle 派生 Qlib provider 的字段语义不完整，例如 money/amount/vwap/factor、分红拆股、ST/停牌区间或指数成分无法完全映射 -> 缓解：先做字段映射表和加载验收，缺失字段阻塞 full_research 或标注为当前不支持的研究口径。
- [风险] 每日更新联网或 RQDatac 凭证不可用，导致无法更新到最新交易日 -> 缓解：更新命令必须支持 dry-run、失败状态记录、凭证缺失提示和手动恢复说明；不能把旧快照误标为最新。
- [风险] RQAlpha bundle 更新到未来交易日历但行情文件未覆盖最新有效交易日 -> 缓解：最新交易日必须同时校验交易日历、股票/指数日线数据覆盖、停牌/ST 状态和关键文件修改时间。
- [风险] 更新过程中断导致 warehouse、Qlib provider 与 bundle manifest 不一致 -> 缓解：每日更新使用临时 snapshot 目录，全部校验通过后再晋升 active，训练准入门拒绝不一致指纹。
- [风险] 旧 Qlib provider 注册、配置或派生产物未清理，后续实验误读旧数据 -> 缓解：新增优先清理任务，删除或注销当前项目内旧 provider 引用，并在配置校验中拒绝旧 provider 路径。
- [风险] 误以为 RQAlpha 日频 `next_bar` 会执行 T+1 开盘成交，实际被源码降级到 `current_bar` -> 缓解：配置校验禁止把 `frequency=1d` + `matching_type=next_bar` 当作主路径；先做 open auction / 1m next_bar / 日频回退 spike。
- [风险] 使用 T 日收盘信号进行 T 日收盘成交 -> 缓解：双日期 结构、`next_trading_date` 校验、策略按 `trade_date` 执行，并在报告中显式标注实际撮合时点。
- [风险] PIT 基本面或指数成分使用未来数据 -> 缓解：基本面按 `announce_date` 对齐，指数成分使用历史 membership，测试覆盖未来函数检查。
- [风险] 滚动训练或标准化 fit 到全样本 -> 缓解：每个训练窗口单独保存处理器/model 状态，推理处理器禁止依赖标签。
- [风险] 目标权重可生成但无法真实成交 -> 缓解：桥接层生成 `can_buy` / `can_sell` / 涨跌停 / 停牌字段，RQAlpha 策略二次过滤，并保存 `order_target_portfolio_smart` 返回的 Order / 拒单原因。
- [风险] `order_target_portfolio_smart` 对缺失目标证券、空目标组合、open auction 价格、停牌、涨跌停和 ST 的行为与预期不一致 -> 缓解：执行路径 spike 必须单独测试这些场景，并保存返回结构、订单、成交和拒单原因。
- [风险] `target_weight` 缺行被误解为清仓，或零权重被误解为非调仓日 -> 缓解：增加 `action_type` 和 `portfolio_state`，并在执行策略中按状态机处理。
- [风险] 目标清仓但实际残留持仓未审计，导致收益和风险被误读 -> 缓解：持久化 residual position 字段，并在报告中解释残留天数、原因和后续重试。
- [风险] 长时间训练、预测或回测中断后不可恢复 -> 缓解：任务按 experiment_id 分区输出，保存 checkpoint/progress 元数据，日志定期输出进度。
- [风险] 大体积数据或产物误提交 -> 缓解：`.gitignore` 忽略 `data/raw/`、`data/warehouse/`、`data/qlib_bin/`、`artifacts/` 中的大文件，只提交代码、配置样例和小型测试夹具。
- [风险] 第一版指标好看但来自行业或小市值暴露 -> 缓解：报告必须包含行业、市值、流动性、波动率等暴露审计，并比较 raw / industry-neutral / industry-size-neutral score。
- [风险] 复用上游 Qlib 虚拟环境时误以为依赖完整 -> 缓解：环境审计必须记录已安装版本和缺失依赖；RQAlpha、DuckDB、Polars 等当前项目差异依赖必须在本项目环境中显式安装或标注不可用。
- [风险] 本地 q67 high-vol 代理状态与冻结归档 `primary_regime=high_vol` 不一致 -> 缓解：首验报告必须区分“归档 primary_regime 结果”和“本地 q67 high-vol replay 结果”，禁止混用为同一口径。
- [风险] 直接复制大型数据源或冻结产物导致仓库膨胀 -> 缓解：首轮使用外部路径引用、哈希、清单和小型测试夹具；只有明确需要可移植归档时才生成受控快照。

## 迁移计划

1. MVP-0：建立外部资源清单、源码审计清单和最小项目骨架；完成 RQAlpha 执行路径 spike，锁定版本、CLI、撮合参数、执行阶段和 `order_target_portfolio_smart` 行为。
2. MVP-1：只使用冻结 `csi300_csi500` score、high-vol gate、`dim_instrument`、`trading_calendar`、`daily_status` 和 RQAlpha 数据覆盖检查，跑通 `normalized_score -> clean_score -> gated_score -> Top5 hold5 target_weight -> RQAlpha -> trades/positions/portfolio -> summary`。
3. 数据源切换门禁：优先盘点 RQAlpha bundle，建立 source manifest，抽取 Parquet warehouse，生成 RQAlpha 派生 Qlib provider，删除或注销当前项目内旧 Qlib provider 注册、配置和派生数据引用，并通过 Qlib provider 加载验收。
4. 每日更新门禁：设计并验收 RQAlpha bundle 到最新交易日的受控更新流程，生成更新前后 manifest diff、最新交易日校验、增量 warehouse、Qlib provider export、active snapshot 晋升和失败恢复记录。
5. MVP-2：在数据源切换门禁和每日更新门禁通过后，再增加 10bp/20bp/30bp/50bp 成本压力、hold5/hold10/hold20 对照、订单拒绝原因审计、现金暴露分析、Qlib/RQAlpha 对账，以及与冻结归档/本地 replay 的对比。
6. 平台化阶段：再实现完整 A 股数据仓库、warehouse-to-Qlib 导出、滚动训练模板、Qlib score 诊断、中性化、TopKDropout、Alpha158 + LightGBM 新基线训练、CVXPY/Riskfolio 优化器和完整评审归档。

回退策略：本变更初期主要新增目录、配置和脚本，不应影响外部系统。若某阶段实现不可用，可以回退到上一个 experiment_id 的配置和产物，并保留失败日志与 元数据供排查。

## 待确认问题

- RQAlpha bundle 派生 Qlib provider 时，`money`、`vwap`、复权因子、分红拆股和停牌/ST 状态如何逐字段映射到 Qlib 特征，哪些字段缺失时阻塞 full_research，哪些标注为当前不支持？
- 每日更新使用 RQDatac 凭证还是只使用官方月度 bundle 下载作为保底？若无 RQDatac 凭证，最新交易日能力是否降级为“最新可下载 bundle 月度快照”？
- 每日更新的 active snapshot 晋升策略是人工确认、自动确认，还是先自动生成候选快照再人工晋升？
- 当前 RQAlpha bundle 是否包含足够历史指数成分、行业和 PIT 基本面；若不包含，完整研究阶段是否将这些能力标记为暂不支持，或只允许非行情补充源但不得覆盖 RQAlpha 行情血缘？
- 首版股票池是 CSI800、高流动性全 A，还是先用 CSI300/CSI500 子集缩短验证周期？
- Qlib 源码压缩包和 RQAlpha 源码压缩包是否要解压为本项目 vendored 依赖，还是仅通过虚拟环境安装上游包？
- 冻结策略外部路径是长期只读引用、软链接、本项目受控快照，还是仅在评审归档中按需打包哈希清单？
- T+1 开盘成交首选路径是 T+1 `open_auction`、`1m next_bar`，还是先用日频回退 明确标注偏差？
