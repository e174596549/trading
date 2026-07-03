## ADDED Requirements

### Requirement: 绩效报告
系统 SHALL 生成绝对收益、相对收益、回撤、换手和稳定性绩效报告。

#### Scenario: 生成核心绩效指标
- **WHEN** 分析回测结果
- **THEN** 报告包含年化收益、年化波动、Sharpe、最大回撤、Calmar、月度胜率、相对 基准 的超额收益、信息比率、跟踪误差和超额回撤
- **AND** 报告元数据包含指标定义和日期范围

### Requirement: 暴露与交易行为审计
系统 SHALL 审计每个完整实验的组合暴露和交易行为。

#### Scenario: 生成暴露审计
- **WHEN** 持仓和仓库因子数据可用
- **THEN** 系统报告行业权重、行业偏离、市值暴露、流动性暴露、波动率暴露、动量暴露、价值暴露、股息暴露、换手、买入数量、卖出数量、平均持有期和成本拖累
- **AND** 缺失暴露输入作为注意事项 报告，而不是静默省略

### Requirement: Qlib 与 RQAlpha 对账
系统 SHALL 在 Qlib 基线结果和 RQAlpha 事件驱动结果均可用时进行对比。

#### Scenario: 构建对账表
- **WHEN** Qlib 和 RQAlpha 每日收益及持仓输出可用
- **THEN** 系统写出包含日期、Qlib 收益、RQAlpha 收益、收益差异、Qlib 换手、RQAlpha 换手、持仓重合度、买入数量差异、卖出数量差异和原因的表
- **AND** 大幅偏差会被标记用于 评审

#### Scenario: 诊断常见对账失败
- **WHEN** Qlib 绩效较强但 RQAlpha 绩效明显坍塌
- **THEN** 分析检查信号日期对齐、RQAlpha 频率、撮合类型、策略执行阶段、代码映射、RQAlpha 数据覆盖、可交易过滤、目标权重生成和成本假设

### Requirement: 冻结策略基线对账
系统 SHALL 将第一个正式验证策略与既有冻结归档和本地 replay 证据对账。

#### Scenario: 对比冻结 high-vol 验证输出
- **WHEN** `frozen-alpha-high-vol-v1-csi300-csi500-hold5` 完成 RQAlpha 验证运行
- **THEN** 报告将其日期范围、信号哈希、股票池、high-vol 门控来源、交易日数、现金暴露、年化收益、信息比率、最大回撤、换手和订单数，与可用冻结归档和本地 replay 摘要对比
- **AND** 差异被分类为预期执行引擎差异、数据快照差异、门控定义差异或未解决差异

#### Scenario: 报告 high-vol-only 暴露结构
- **WHEN** 报告冻结 high-vol Top5 首验结果
- **THEN** 报告必须包含总交易日数、high-vol 日期数、实际持仓日期数、cash-only 日期数、平均股票暴露、投资日收益、全样本收益、持仓日收益、现金日收益、单票贡献集中度和 Top1 / Top5 收益贡献
- **AND** 报告明确说明该结果用于系统闭环验收，不构成策略泛化有效性的最终证据

#### Scenario: 报告执行标签和成交假设
- **WHEN** 报告任意 RQAlpha 回测结果
- **THEN** 报告必须展示 `execution_label`、实际触发阶段、成交价格假设、估值价格假设、是否 T+1 和是否回退
- **AND** 缺少执行路径证据时，结果不得进入正式验证结论

#### Scenario: 保持归档结果边界
- **WHEN** 报告引用 `/Users/liuyuan/Documents/qlib/frozen_strategies/alpha_high_vol_v1_gen_003_018_6b83555d/csi300_csi500_replay/REPORT.md` 或本地 replay 结果
- **THEN** 它识别被引用基线使用的是归档 `primary_regime` 还是本地 q67 high-vol 代理
- **AND** 它不会把这两种 门控定义下的指标合并到同一基线行

### Requirement: 可评审报告归档
系统 MUST 为实质性回测运行生成可评审的报告归档。

#### Scenario: 使用 Markdown 作为首版主报告
- **WHEN** 生成 MVP-0、MVP-1 或 MVP-2 报告
- **THEN** 首版主报告使用 Markdown + CSV/Parquet + PNG 图表 + `metadata.yml`
- **AND** notebook 可以作为探索工具，但不得作为唯一评审产物

#### Scenario: 打包实验评审产物
- **WHEN** 完成一个完整实验
- **THEN** 系统创建压缩归档，包含 proposal 或实验摘要、配置、命令、环境快照、源码审计、执行路径 spike 证据、数据范围、元数据、score 和 target-weight 哈希、绩效报告、暴露报告、对账表、日志和可复现说明
- **AND** 除非明确要求，否则归档排除原始数据和大型模型二进制
