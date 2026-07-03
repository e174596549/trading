## ADDED Requirements

### Requirement: Qlib 数据导出
系统 SHALL 将仓库数据导出为 Qlib 兼容数据集，同时保留与标准仓库版本之间的关联。

#### Scenario: 向 Qlib 导出日频字段
- **WHEN** 从仓库生成 Qlib 数据
- **THEN** 数据至少包含 open、high、low、close、volume、money、factor 和 vwap 字段
- **AND** 导出元数据记录仓库版本、日期范围、证券 股票池 和包含字段

#### Scenario: 从 RQAlpha 血缘仓库导出 Qlib provider
- **WHEN** 仓库快照来源于 RQAlpha bundle
- **THEN** Qlib provider 导出元数据记录 `rqalpha_bundle_manifest_sha256`、`warehouse_snapshot_id`、`field_mapping_version`、`adjustment_policy`、`status_policy` 和 `known_gaps`
- **AND** 导出的 Qlib calendar、instrument 和 feature 字段可以追溯到同一个 RQAlpha bundle 指纹

#### Scenario: 拒绝缺少关键字段的 Qlib provider 导出
- **WHEN** RQAlpha 派生仓库无法提供 Qlib 训练必需字段或字段语义无法确认
- **THEN** 导出流程阻塞 `full_research` 训练运行
- **AND** 报告缺失或不确定字段，例如 open、high、low、close、volume、money、factor、vwap、停牌、ST、复权或分红拆股口径

### Requirement: Qlib 训练模式
系统 SHALL 支持单次 train/valid/test、年度滚动和月度或季度滚动训练模式。

#### Scenario: 配置滚动训练
- **WHEN** 执行滚动训练配置
- **THEN** 每个窗口都有明确的训练、验证和预测区间
- **AND** 每个窗口保存模型、处理器状态、特征集、标签定义和 记录器标识

#### Scenario: 防止处理器标签泄漏
- **WHEN** 配置推理处理器
- **THEN** 它们不得依赖标签值或未来收益
- **AND** 标准化参数只在该滚动窗口的训练区间拟合

#### Scenario: 强制训练与回测使用同一 RQAlpha 血缘
- **WHEN** 运行新的 Qlib 训练实验并计划使用 RQAlpha 回测结果作为主结论
- **THEN** 训练元数据必须记录 Qlib provider 的上游仓库快照和 RQAlpha bundle 指纹
- **AND** 如果训练 provider 不是同一 RQAlpha bundle 派生 provider，训练配置校验失败

#### Scenario: 使用每日更新后的 active provider
- **WHEN** 新 Qlib 训练实验声明使用最新数据
- **THEN** 训练配置读取每日更新门禁晋升后的 active manifest、active warehouse snapshot 和 active Qlib provider export
- **AND** 训练元数据记录 `latest_trade_date`、`active_manifest_sha256`、`active_warehouse_snapshot_id`、`active_qlib_provider_export_id` 和每日更新审计路径
- **AND** 如果 active provider 落后于已确认的目标最新交易日，训练配置校验失败

#### Scenario: 使用基于 DataFrame 的静态 DataHandler
- **WHEN** 使用 `DataHandlerLP.from_df()` 处理自定义 DataFrame 数据
- **THEN** 项目必须把它视为不自动携带 learn 或 infer 处理器的静态 handler
- **AND** 预处理、处理器状态、拟合窗口和泄漏检查由项目代码或元数据记录

### Requirement: 标准 Qlib Score 导出
系统 SHALL 将 Qlib 预测导出为稳定 score 结构，供下游桥接处理。

#### Scenario: 使用 SignalRecord 预测产物
- **WHEN** Qlib `SignalRecord` 生成 `pred.pkl`
- **THEN** 桥接层将该产物视为标准模型预测输入
- **AND** 如果预测原本是由 Qlib 转换的 Series，桥接层期望得到包含 `score` 列的 DataFrame

#### Scenario: 归一化 Qlib 预测
- **WHEN** 导出 Qlib `pred.pkl`、DataFrame 或 Series 预测
- **THEN** 输出包含 `signal_date`、`qlib_code`、`score`、`model_name`、`model_version`、`train_start`、`train_end`、`valid_start`、`valid_end`、`label_name`、`feature_set`、`data_version` 和 `recorder_id`
- **AND** score 文件保存为 Parquet，并附带元数据文件和校验报告

#### Scenario: 拒绝非法 score 导出
- **WHEN** 导出的 score 文件存在重复 `(signal_date, qlib_code)` 行、NaN score、无限 score 或缺失模型元数据
- **THEN** 在桥接层生成目标权重前校验失败

### Requirement: 冻结 Qlib 信号导入
系统 SHALL 从上游 Qlib 项目导入冻结 Qlib 信号产物，作为第一个正式验证策略输入，且不重训或重算信号。

#### Scenario: 导入冻结 csi300_csi500 信号
- **WHEN** 第一个正式验证策略导入 `/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d/csi300_csi500_replay/signals/gen_003_018_6b83555d_csi300_csi500_test.pkl`
- **THEN** 导入器接受名称为 `score`、MultiIndex 为 `datetime` 和 `instrument` 的 pandas Series
- **AND** 它将行归一化为标准 score 结构，并写入冻结策略名、genome、标签、股票池、源信号路径、sha256、日期范围、证券数量和行数元数据

#### Scenario: 保持冻结产物不可变
- **WHEN** 冻结信号用于验证
- **THEN** 系统不得重训 `alpha_high_vol_v1`、重新运行 genome 搜索、修改源 pkl 或覆盖上游冻结目录
- **AND** 任何派生的归一化 score 输出都写入当前项目生成产物路径，并使用独立哈希

#### Scenario: 保留原始 test 信号作为对照
- **WHEN** 请求对照运行
- **THEN** 导入器也可以归一化 `signals/test/gen_003_018_6b83555d_label5_test.pkl`
- **AND** 报告将其标注为原始测试范围信号，而不是主 `csi300_csi500` 验证输入

### Requirement: Qlib 基线研究指标
系统 SHALL 在 RQAlpha 执行前计算模型质量指标。

#### Scenario: 生成 Qlib 研究诊断
- **WHEN** 完成 score 导出
- **THEN** 系统报告样本覆盖率、IC、Rank IC、score 分布、缺失率和样本外区间 Top-N 行业集中度
- **AND** 这些诊断链接到实验元数据
