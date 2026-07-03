## ADDED Requirements

### Requirement: 实验身份与元数据
系统 SHALL 为每个完整研究运行分配唯一实验 ID 和元数据记录。

#### Scenario: 创建实验元数据
- **WHEN** 启动实验
- **THEN** 实验 ID 包含策略名、模型名、特征集、标签、股票池、调仓模式和运行日期或序号
- **AND** 元数据在可用时记录数据版本、Qlib 配置、RQAlpha 配置、模型版本、score 文件哈希、target-weight 文件哈希、结果路径和 Git commit 哈希

### Requirement: 外部运行环境与冻结产物来源
系统 MUST 记录复用上游 Qlib 运行时资源和冻结策略产物的来源。

#### Scenario: 采集迁移依赖快照
- **WHEN** 当前项目复用或迁移 `/Users/liuyuan/Documents/qlib/.venv` 中的依赖
- **THEN** 环境元数据记录已安装包版本，并明确列出当前项目所需但缺失的包
- **AND** 缺少 RQAlpha、DuckDB 或 Polars 支持时，阻塞依赖它们的实现步骤，除非该运行标记为文档-only 或探索性

#### Scenario: 采集冻结策略来源
- **WHEN** 实验使用 `alpha_high_vol_v1_gen_003_018_6b83555d`
- **THEN** 元数据记录源项目根目录、冻结策略目录、清单路径和哈希、模型路径、源信号路径和哈希、标签 `LABEL5`、源运行 ID、股票池、基准、信号平移，以及上游 清单记录的任何被排除源目录
- **AND** 报告归档包含来源元数据，但不复制大型原始数据、模型备份或 数据源目录，除非明确要求

#### Scenario: 采集源码审计文件
- **WHEN** 实验依赖本地 Qlib 或 RQAlpha 源码行为
- **THEN** 系统记录源码 zip 哈希、关键源码文件哈希、安装来源、是否为本地修改版本和审计时间
- **AND** 结果写入 `artifacts/environment/source_audit.json` 或等价元数据文件

### Requirement: MVP 阶段门禁
系统 MUST 按 MVP-0、MVP-1、MVP-2 阶段控制实验推进。

#### Scenario: MVP-0 阻塞主回测
- **WHEN** RQAlpha 执行路径 spike 未通过
- **THEN** MVP-1 冻结信号主回测任务不得标记为可执行
- **AND** 任务状态说明缺少的执行协议证据

#### Scenario: MVP-1 限定输入范围
- **WHEN** 运行冻结信号闭环
- **THEN** 输入范围限定为冻结 score、high-vol gate、`dim_instrument`、`trading_calendar`、`daily_status` 和 RQAlpha 数据覆盖检查
- **AND** PIT 基本面、完整公司行为、Alpha158 重训、中性化和 TopKDropout 不作为 MVP-1 阻塞项

#### Scenario: MVP-2 才允许审计增强
- **WHEN** MVP-1 闭环未通过
- **THEN** 成本压力矩阵、hold10/hold20 对照、复杂暴露归因和评审压缩包不得作为替代闭环证据
- **AND** 它们只能在闭环通过后作为增强任务推进

### Requirement: 量化常见问题 Checklist
系统 MUST 运行或记录 A 股真实性和常见量化研究失败模式检查。

#### Scenario: 校验防泄漏检查清单
- **WHEN** 实验被标记为可评审
- **THEN** 检查清单覆盖 PIT 对齐、信号/交易日期对齐、train/valid/test 分离、滚动窗口处理器拟合、历史股票池 成分、幸存者偏差、全样本标准化、成本假设和过拟合敏感性
- **AND** 未解决 检查清单项作为阻塞注意事项列入报告归档

### Requirement: 性能预检
系统 SHALL 在启动长时间研究任务前测量运行时间和内存可行性。

#### Scenario: 运行短预检
- **WHEN** 请求完整数据采集、滚动训练或长时间回测
- **THEN** 系统使用代表性日期和证券运行小范围预检
- **AND** 在完整任务启动前报告预期运行时间、内存压力、日志路径和恢复策略

### Requirement: 可续跑且可观测的长任务
系统 SHALL 让长时间数据、训练、预测和回测任务可续跑、进度可观测。

#### Scenario: 恢复中断任务
- **WHEN** 使用同一实验 ID 或输出目录重启任务
- **THEN** 它复用已完成 checkpoint 和已缓存中间文件
- **AND** 除非强制要求，否则不重新计算昂贵的股票池、score 分区或已完成滚动窗口

#### Scenario: 输出有用进度日志
- **WHEN** 长任务正在运行
- **THEN** 它周期性写出进度日志，包含当前阶段、已完成数量、已知总量、已耗时和输出路径
- **AND** 用户可以使用 `tail -f` 风格命令跟踪进度

#### Scenario: 记录每日数据更新日志
- **WHEN** 每日数据更新任务正在运行
- **THEN** 日志按阶段输出 bundle 更新、manifest diff、warehouse refresh、Qlib provider export、provider smoke、active snapshot 晋升或回滚状态
- **AND** 日志必须包含当前最新交易日、目标最新交易日、已完成交易日数、失败证券或文件、最近一次有效进展和恢复命令

### Requirement: 代码变更回归覆盖
系统 MUST 为行为变化提供聚焦测试或替代验证。

#### Scenario: 为桥接和组合逻辑增加测试
- **WHEN** 代码变更影响映射、日期对齐、score 校验、目标权重生成、RQAlpha 策略过滤或报告计算
- **THEN** 在可行时为变化行为增加单元测试或回归测试
- **AND** 如果无法增加测试，实现说明解释原因并提供替代验证命令
