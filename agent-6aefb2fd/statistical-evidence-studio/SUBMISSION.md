# Statistical Evidence Studio 提交说明

## 好任务

科研分组比较和连续目标分析容易出现三类断裂：检验方法与数据前提不匹配，图形与统计输入不一致，报告数字经手工回填后失去来源。本作品把统计路由、效应量、多重比较、图底数据、代码版本和报告模板纳入同一可复算证据链，重点改进下游统计决策与呈报，不做上游双源真实性裁决，也不把观察性关联解释为因果。

## 好作品

Agent 读取实际任务与数据字典后，显式选择 `grouped` 或 `continuous`、数据表、分组/目标及特征列，运行 `evidence_pipeline.py` 和 `verify_evidence.py`。管线支持 CSV、TSV 和只读 SQLite，先写诚实 `partial`，再生成清洗表、逐步台账、IQR 标记、结构化统计、150 dpi PNG、图底 CSV、图形清单、运行清单、代码副本、自动报告和 `result.json`。

分组模式按各组 Shapiro 与 Levene 结果路由到 classic ANOVA、Welch ANOVA 或 Kruskal–Wallis；两两检验与路由一致，给出效应量和明确家族的 Holm 校正，并按 omnibus 描述效应量排序。连续模式给 Spearman、标准化 OLS、VIF、残差 Shapiro 与 Cook distance 摘要。默认使用完整案例；中位数填补必须显式选择并保留 indicator，IQR 和影响点不触发自动删除。

验证器从原始输入重算清洗行数、描述统计、omnibus p、Spearman 与 OLS 核心结果，检查来源、代码、图形和图底数据 SHA256、PNG 结构、全部契约字段，并用唯一模板逐字节重渲染报告。未知契约字段不伪造，保持 `partial`。

## 好效果

主会话真实运行的合成测试结果为：三组 Kruskal 示例 19/19 检查通过；连续 SQLite 与中位数填补示例 18/18 通过；classic/Kruskal 组合和独立 Welch 示例均 19/19 通过。Welch p 值与 SciPy 独立实现一致，连续示例 OLS $R^2=0.6102490051$。分组原始点图、效应量排序图和连续残差图均已实际渲染并目检；缺列、缺依赖和 SQLite 查询失败路径保留契约完整的 `partial`。

以上数值均来自合成示例，不是 UCI 正式案例结果或平台分数。本地未实施基础 Agent 对照，因此不宣称已有质量/效率增益；正式对照应比较统计路由正确性、契约完整性、报告复算通过率、人工补字段与重跑次数。
