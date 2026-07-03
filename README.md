# Qlib + RQAlpha 个人量化研究工程

本项目用于建设 A 股日频 / 周频 / 月频股票多因子研究闭环：Qlib 负责研究、训练和冻结信号，桥接层负责信号清洗、日期对齐和目标权重生成，RQAlpha 负责事件驱动回测，分析层负责绩效、审计和对账。

当前 OpenSpec change 为 `build-qlib-rqalpha-research-system`，第一版实现范围收敛为 `frozen_signal_to_rqalpha_mvp`。首个正式验证策略是冻结策略 `alpha_high_vol_v1_gen_003_018_6b83555d` 的 `csi300_csi500` 扩池信号；第一轮不重训模型、不重算冻结 pkl 信号。

## 快速开始

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
```

安装 RQAlpha 执行路径 spike 所需依赖：

```bash
SETUPTOOLS_SCM_PRETEND_VERSION_FOR_RQALPHA=0.0.0 \
  python -m pip install -e '.[dev]' duckdb polars ./rqalpha-master.zip
```

说明：`rqalpha-master.zip` 是当前项目根目录下的本地源码包。该源码包不包含 Git 元数据，因此本项目用 `0.0.0` 作为本地构建临时版本，并通过 `artifacts/environment/source_audit.json` 记录源码 zip 哈希和关键源码文件哈希。

生成本机源码与运行环境审计：

```bash
PATH="$PWD/.venv/bin:$PATH" python -m trading_research.tools.source_audit --output artifacts/environment/source_audit.json
```

生成 RQAlpha 执行路径 spike 的 CLI、bundle、源码和真实小样本订单/成交证据：

```bash
PATH="$PWD/.venv/bin:$PATH" python -m trading_research.tools.execution_spike
```

如果本机没有完整 RQAlpha bundle，该命令会生成阻塞状态的 `execution_spike_report.md`，但不会把主回测标记为已验证，也不会伪造正式 `execution_assumption.yml`。当前默认路径 `/Users/liuyuan/.rqalpha/bundle` 已补齐 day bar bundle 后，命令会生成 `execution_label = t_plus_1_open_auction_verified` 的执行假设；分钟级 `next_bar` 因当前 bundle 不含分钟数据，记录为不可用。

注册外部 Qlib provider，并用日历尾日或指纹识别数据源漂移：

```bash
PATH="$PWD/.venv/bin:$PATH" python -m trading_research.tools.register_qlib_provider \
  --expected-calendar-tail 2026-07-01
```

导入冻结 `csi300_csi500` score。当前 RQAlpha 环境保持 `numpy<2.0` 以兼容 RQAlpha；冻结 pkl 使用上游 Qlib `.venv` 作为只读转换器，不修改上游产物：

```bash
PATH="$PWD/.venv/bin:$PATH" python -m trading_research.tools.import_frozen_score
```

OpenSpec 校验：

```bash
npx --yes @fission-ai/openspec@latest validate build-qlib-rqalpha-research-system --type change --strict --no-interactive
git diff --check
```

## 关键约束

- 运行配置通过 `.env.example` 和 `config/external_resources.example.yml` 的变量表达外部路径，不把大型 Qlib provider、模型、pickle 或报告产物提交到 Git。
- MVP-0 必须先完成 RQAlpha 执行路径 spike，生成 `execution_spike_report.md`、`rqalpha_cli_help.txt`、`execution_assumption.yml` 和订单/成交/价格证据。
- MVP-1 才运行冻结信号到 RQAlpha 的最小闭环；PIT 基本面、完整数据仓库、Alpha158 重训、中性化和 TopKDropout 均不是 MVP-1 阻塞项。
