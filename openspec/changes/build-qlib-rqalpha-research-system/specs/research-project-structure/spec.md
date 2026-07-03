## ADDED Requirements

### Requirement: 标准研究项目结构
系统 SHALL 提供标准化项目结构，用于承载 Qlib 研究、信号桥接、RQAlpha 回测、分析、产物、notebook 和测试。

#### Scenario: 初始化项目结构
- **WHEN** 创建项目结构
- **THEN** 项目包含 `config/`、`data/`、`src/`、`artifacts/`、`notebooks/`、`tests/`、`requirements.txt`、`pyproject.toml` 和 `README.md`
- **AND** `src/` 目录树包含 `data_pipeline/`、`qlib_research/`、`bridge/`、`rqalpha_strategy/`、`analysis/` 和 `utils/`

#### Scenario: 研究产物不写入源码模块
- **WHEN** 生成模型、预测、回测结果、报告或 notebook 输出
- **THEN** 产物写入 `artifacts/`、`data/bridge/` 或 `notebooks/outputs/`
- **AND** 产物不会写入 `src/` 下可 import 的源码模块

### Requirement: 配置分层
系统 SHALL 将 Qlib、RQAlpha 和项目级实验配置分离。

#### Scenario: 保存框架专属配置
- **WHEN** 配置 Qlib 模型、RQAlpha 回测或项目级实验
- **THEN** 配置分别存放在 `config/qlib/`、`config/rqalpha/` 或 `config/project.yml`
- **AND** 配置文件可以复制进实验快照，而不需要修改源码

#### Scenario: 保存外部资源示例配置
- **WHEN** 项目需要引用上游 Qlib 项目、RQAlpha bundle、RQAlpha 派生 Qlib provider、冻结策略或 high-vol gate
- **THEN** 示例配置提供 `.env.example` 或 `config/external_resources.example.yml`
- **AND** 示例使用 `${QLIB_PROJECT_ROOT}`、`${RQALPHA_BUNDLE_ROOT}`、`${RQALPHA_DERIVED_QLIB_PROVIDER_ROOT}`、`${FROZEN_STRATEGY_ROOT}` 和 `${HIGH_VOL_GATE_PATH}` 变量，而不是把本机绝对路径作为唯一入口

#### Scenario: 保存每日更新配置
- **WHEN** 项目支持每日更新到最新交易日
- **THEN** 示例配置提供 RQAlpha bundle 根目录、更新目标日期策略、`rqdatac` 凭证引用、并发参数、dry-run 开关、active snapshot 路径和更新日志目录
- **AND** 凭证不得写入 Git 仓库，配置只能引用环境变量或本机私有配置路径

#### Scenario: 定义首个验证配置
- **WHEN** 增加第一个正式验证实验配置
- **THEN** 配置明确冻结 `alpha_high_vol_v1_gen_003_018_6b83555d` 信号、`csi300_csi500` 股票池、high-vol-only 门控、TopK=5、hold=5、基准 `SH000300` 和源码兼容执行协议
- **AND** 后续 Alpha158 + LightGBM 训练配置标记为后续基线实验，而不是第一个正式验证策略

#### Scenario: 避免 Alpha158 配置进入 MVP 阻塞项
- **WHEN** 初始化 MVP 默认配置
- **THEN** 默认配置命名为 `frozen_signal_to_rqalpha_mvp`
- **AND** Alpha158 + LightGBM 配置只能标记为 P3 后续基线，不得作为 MVP-0 或 MVP-1 的完成条件

### Requirement: 大型量化产物仓库卫生
系统 MUST 防止本地数据、模型二进制和大型回测输出被误提交。

#### Scenario: 忽略生成型量化产物
- **WHEN** 为研究项目更新 `.gitignore`
- **THEN** 它会忽略生成的数据仓库、Qlib bin 数据、模型产物、结果 pickle 文件、报告、日志、缓存和本地虚拟环境
- **AND** 它允许源码、小型测试夹具、配置模板和 OpenSpec 文件进入版本管理
