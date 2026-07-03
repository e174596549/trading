# 上游依赖快照

本文件记录当前项目首轮初始化时已经核对的上游 Qlib 环境事实。它是实现阶段的可审计说明，不代表当前项目运行环境已经完整安装。

## 上游 Qlib 环境

- 上游项目路径：`/Users/liuyuan/Documents/qlib`
- 上游虚拟环境：`/Users/liuyuan/Documents/qlib/.venv`
- 已核对命令：`/Users/liuyuan/Documents/qlib/.venv/bin/python -m pip freeze`

已确认存在的关键包：

- `pandas==2.3.3`
- `numpy==2.0.2`
- `lightgbm==4.6.0`
- `tushare==1.4.29`
- `pyarrow==20.0.0`
- `scikit-learn==1.6.1`

当前核对未在上游 Qlib 环境中发现：

- `rqalpha`
- `duckdb`
- `polars`

## 当前项目依赖边界

当前项目通过 `pyproject.toml` 和 `requirements.txt` 显式声明依赖。第一轮 MVP-0 可以只安装基础开发依赖并运行源码/环境审计；进入 RQAlpha 执行路径 spike 前，必须补齐或明确记录 RQAlpha 运行环境。

生成最新审计文件：

```bash
python -m trading_research.tools.source_audit --output artifacts/environment/source_audit.json
```
