# 当前验证状态

更新时间：2026-07-03

## 已执行验证

- `python3 -m venv .venv`
  - 结果：已创建当前项目虚拟环境。
- `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_RQALPHA=0.0.0 .venv/bin/python -m pip install -e '.[dev]' duckdb polars ./rqalpha-master.zip`
  - 结果：已从本地 `rqalpha-master.zip` 安装 RQAlpha，并安装 `duckdb`、`polars`、`pytest` 等当前阶段依赖。
  - 说明：本地源码包缺少 Git 元数据，使用合法临时版本 `0.0.0` 让 `setuptools_scm` 完成构建。
- `PYTHONPATH=src python3 -m unittest discover -s tests`
  - 结果：10 个测试通过。
- `.venv/bin/python -m pytest`
  - 结果：10 个测试通过。
- `python3 -m compileall -q src tests`
  - 结果：通过。
- `PYTHONPATH=src python3 -m trading_research.tools.source_audit --output artifacts/environment/source_audit.json`
  - 结果：已生成本机审计文件。
  - 关键事实：`rqalpha-master.zip` 和 `qlib-main.zip` 存在并已计算哈希。
  - 关键事实：静态源码审计检测到 RQAlpha 日频 `next_bar` 降级为 `current_bar` 的逻辑。

## 已记录的运行环境事实

- 当前项目 `.venv` 已可 import `rqalpha`、`duckdb`、`polars`、`pandas` 和 `numpy`。
- `.venv/bin/rqalpha run -h` 已写入 `artifacts/execution_spike/rqalpha_cli_help.txt`，确认当前 CLI 使用 `-mt / --matching-type`，未提供 `-me / --match-engine`。
- `.venv/bin/rqalpha --version` 在当前源码版本中不可用，返回 `No such option: --version`；`.venv/bin/rqalpha version` 可输出 `Current Version: 0.0.0`。
- 执行 RQAlpha CLI 时会出现 `urllib3` 的 LibreSSL warning：当前系统 Python ssl 模块使用 `LibreSSL 2.8.3`，但 `urllib3 v2` 期望 OpenSSL 1.1.1+。目前不阻塞 help/version 命令，但后续联网下载 bundle 时需要关注。
- 上游 `/Users/liuyuan/Documents/qlib/.venv` 仍未发现 `rqalpha`、`duckdb`、`polars`；当前项目运行依赖以本项目 `.venv` 为准。

## 尚未完成的验证

- RQAlpha 执行路径 spike 尚未运行；当前只完成运行环境和 CLI/源码审计准备。
- 主 RQAlpha 回测仍应被 MVP-0 门禁阻塞，不能标记为 T+1 开盘成交已验证。
