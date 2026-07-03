# RQAlpha 执行路径 Spike 运行说明

MVP-0 的执行路径 spike 目标是确认当前 RQAlpha 版本和可用数据是否支持首轮冻结信号回测所需的成交时点假设。

## 必须产物

- `artifacts/environment/source_audit.json`
- `artifacts/execution_spike/rqalpha_cli_help.txt`
- `artifacts/execution_spike/execution_spike_report.md`
- `artifacts/execution_spike/execution_assumption.yml`
- 订单、成交和价格证据文件

## 当前已知前置条件

当前项目 `.venv` 已可安装并调用本地 `rqalpha-master.zip` 版本的 RQAlpha。`rqalpha version` 返回本地源码包构建版本，`rqalpha --version` 在当前版本中不是有效参数。

本机当前尚未发现完整 `/Users/liuyuan/.rqalpha/bundle`。执行路径 spike 可以先生成 CLI、bundle 和源码行为探测报告，但真实订单、成交和价格证据仍需要完整 RQAlpha bundle 或等价受控数据源。

## 当前探测命令

```bash
PATH="$PWD/.venv/bin:$PATH" python -m trading_research.tools.execution_spike
```

该命令会运行以下探针：

- T+1 `open_auction` 小样本：`000001.XSHE`、`000004.XSHE`，2019-07-30 到 2019-08-05。
- 日频 `current_bar` 小样本。
- 日频 `next_bar` 请求探针，并结合源码证据记录它会被降级为 `current_bar`。
- `1m next_bar` 可用性探针；当前官方 day bundle 没有分钟数据文件，因此记录为不可用。
- `order_target_portfolio_smart` 行为探针，覆盖缺失当前持仓、空目标组合、显式零权重、开盘价格、停牌、涨跌停和 ST 状态边界。

该命令会写出：

- `artifacts/execution_spike/rqalpha_cli_help.txt`
- `artifacts/execution_spike/execution_spike_report.md`
- `artifacts/execution_spike/execution_spike_status.json`
- `artifacts/execution_spike/execution_assumption.yml`
- `artifacts/execution_spike/orders.csv`
- `artifacts/execution_spike/trades.csv`
- `artifacts/execution_spike/prices.csv`
- `artifacts/execution_spike/portfolio.csv`
- `artifacts/execution_spike/stock_positions.csv`
- `artifacts/execution_spike/smart_order_behavior.csv`
- `artifacts/execution_spike/execution_spike_runtime_log.json`

如果缺少完整 bundle 或真实 `orders.csv`、`trades.csv`、`prices.csv` 证据，命令会以非 0 状态退出，并保持主回测阻塞。当前 `/Users/liuyuan/.rqalpha/bundle` 已通过 `rqalpha check-bundle`，可以生成 `execution_label = t_plus_1_open_auction_verified` 的正式执行假设。

## 已核对的源码事实

- 当前 RQAlpha CLI 使用 `-mt` / `--matching-type` 传入撮合类型；`-me` / `--match-engine` 不可用。
- 当前 RQAlpha 源码会把 `frequency = 1d` 且 `matching_type = next_bar` 降级为 `current_bar`。
- `order_target_portfolio_smart` 只允许在 `OPEN_AUCTION` 和 `ON_BAR` 阶段调用，返回 `order_book_id -> Order 对象或拒单原因字符串`。
- 当前 `order_target_portfolio_smart` 源码能识别停牌、无行情、涨跌停、数量过小和可平仓不足等拒单；ST 不是该 API 的专属拒单原因，应由桥接层或执行前过滤单独处理。
- 当前官方 RQAlpha day bundle 不含分钟数据文件，`1m next_bar` 不能作为当前 MVP-0 的可用执行路径。

## 执行假设字段

`execution_assumption.yml` 至少需要记录：

- `execution_label`
- `trigger_phase`
- `signal_date_policy`
- `target_trade_date_policy`
- `order_submit_time`
- `fill_price_basis`
- `valuation_price_basis`
- `frequency`
- `matching_type`
- `is_t_plus_1`
- `is_open_execution`
- `is_fallback`
- `evidence_paths`

在这些字段和证据文件缺失前，主 RQAlpha 回测不得标记为已通过执行路径验证。
