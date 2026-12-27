# 统计方法与解释规则

## 1. 分析单位、导入与完整案例

列角色必须来自实际 task/case/数据字典。支持 CSV、TSV、JSON records 和只读 SQLite；无表头输入可用 `header=false` 与 `column_names` 显式命名，自动检测只作保守辅助，不按数据集标签猜字段。

分组模式只使用显式 `group_column` 与 `value_column`，设计声明为 `between_subjects`。连续模式使用显式 `target_column` 与 `feature_columns`，设计为观察性回归。两者都保持 `independence_machine_verified=false`。重复测量、配对、聚类、实验单位混用、因果识别需要其他设计信息与模型。

每个输入行保留 1-based `source_row`（不含表头）。排除优先级：

1. 若 `duplicate_policy=drop`，跨全部源列完全相同的后续行以 `duplicate_row` 排除，并记录首次出现的 `duplicate_of`；默认 `keep` 只在分析表标记。
2. 分组缺失/空白（分组模式）或 target/feature 缺失/空白。
3. 非数值。
4. 无穷值。

数值有限且所需列完整的行进入分析集。没有插补。IQR 只标记、不删除。所有行满足 `n_total=n_used+n_excluded`。每组至少两行且至少两组才运行分组推断；OLS 要求 `n>p+1`、满秩、非零方差。

## 2. 描述统计

分组模式每组报告 n、算术均值、样本 SD（ddof=1）、SEM、中位数、线性插值 Q1/Q3、最小值、最大值及均值的 95% t 区间。连续模式对 target 和每个 feature 报告同一组描述量。均值区间是模型下的描述量，不能弥补独立性不明或小样本问题。

## 3. 分组前提诊断与选择

- 对组内中心化后的残差及每组原始值运行 Shapiro–Wilk；n<3、n>5000 或常量时不运行并记原因。
- 用以中位数为中心的 Levene 检查离散程度差异。
- `auto` 的固定启发式：残差或任一组 Shapiro p<0.01、任一组 n<3、任一组零方差，选 Kruskal–Wallis；否则 Levene p<0.05 选 Welch ANOVA；否则经典单因素 ANOVA。诊断未定义时 auto 选 Kruskal–Wallis。
- 用户可用 `test` 明确指定方法。显式指定不绕过数学定义域检查；例如 Welch 遇到组内零方差会 partial，而不是偷偷换检验。

诊断检验有样本量敏感性，不显著不证明正态或方差相等，显著也不能单独判断实际偏离的严重程度。选择阈值是透明规则，不是普遍最优标准。

## 4. 分组 omnibus 与效应量

- **经典 ANOVA**：F，df=(k−1,N−k)。主效应量 η²=SSbetween/SStotal，同时报告 ω²=(SSbetween−(k−1)MSwithin)/(SStotal+MSwithin)；ω²可为负，不截断。
- **Welch ANOVA**：权重 wi=ni/si²，按 Welch 校正 F 与近似分母自由度计算。主效应量明确标为 `descriptive_eta_squared`，即未加权的观察 SSbetween/SStotal；它是描述性分解，不冒充 Welch 专用解释方差估计。
- **Kruskal–Wallis**：H，df=k−1；ε²=(H−k+1)/(N−k)。并列值由 SciPy 处理。它比较分布/秩，不在一般情形下解释为均值差。

所有 p 值为双侧或相应上尾 omnibus 概率，以完整浮点数写入 JSON；报告的短格式只是显示，机器核验读取 `data-ac-value` 中的原值。

## 5. 成对比较与多重性

经典 ANOVA 后使用 pooled-variance Student t，Welch 后使用 Welch t，Kruskal 后使用双侧 Mann–Whitney U。所有 `k(k−1)/2` 个比较构成一个 family，以 Holm–Bonferroni 调整，排序相同时按比较索引稳定决胜，并对已调整值实施单调化。

t 检验后报告 Hedges g：以合并 SD 标准化均值差并用小样本校正；Welch 场景下也应结合方差差异解释。Mann–Whitney 后报告 rank-biserial=`2U/(n1n2)−1`，方向始终是 group1 相对 group2。均值差始终是 mean(group1)−mean(group2)。

多终点编排只实现终点内 pairwise Holm；omnibus 与 pairwise 均没有跨终点 adjusted p。任务要求全局 family 时保持 partial，不把终点内 Holm 冒充全局校正。

## 6. 连续结果关联与标准化 OLS

### 关联筛查

对每个 feature 与 target 计算 Pearson r 与 Spearman rho、双侧 p 和 n。Pearson 与 Spearman 各自形成一个 feature family，在各自 family 内做 Holm。常量输入返回 `null + reason`。关联筛查不能替代调整模型，也不能作因果解释。

### 标准化 OLS

- target 与 features 用总体 SD（ddof=0）标准化；模型含截距。
- 用最小二乘拟合，检查 rank 是否等于 `p+1`；秩亏时拒绝唯一系数解释。
- 报告标准化 β、SE、t、p、特征族内 Holm p、95% t CI、原始尺度斜率、R²、adjusted R²、残差标准误、整体 F 与 p。
- VIF 使用逆相关矩阵对角线；在总体标准化设计下等价于 `n * diag(inv(X_with_intercept'X))[1:]`。VIF>10 时不把 β 解释为独立贡献。
- 残差诊断：Shapiro–Wilk、辅助回归 Breusch–Pagan、Durbin–Watson。Durbin–Watson 只作描述，不假设行序是时间序列。
- 影响诊断：leverage、Cook distance、`4/n`  review 阈值和 top rows；只标记，不自动删除。

标准化 β 表示样本内一个 SD 特征变化对应的目标 SD 变化。观察性关联、模型显著性和拟合优度都不支持因果结论。

## 7. 图形数据血缘

分组 PNG 对每个源行绘制散点，x 方向仅使用固定等距 jitter，不引入随机状态；红色菱形及误差棒为均值 ±1 个样本 SD，不是 SE/CI。

连续 PNG 三面板：observed vs fitted（附恒等线）、residuals vs fitted（附零线）、标准化 β 森林图（95% CI）。逐行预测、残差、leverage 与 Cook distance 写入 `model_predictions.csv`。

manifest 记录实际分析 CSV/预测 CSV 的相对路径与 SHA-256、列、源行标识、过滤规则、聚合/模型语义和轴标签。verify 从源数据重算。PNG 自身 SHA-256 在 seal 中；hash 不能代替视觉检查，仍应打开图片查看标签、截断、遮挡和误差棒含义。

## 8. 报告数字回填

生成器把统计对象的完整 JSON 值放入 `<span data-ac-key=… data-ac-value=…>`，正文只负责显示。verify 要求所有必备指标恰好出现一次、key 能解析到 statistics、值在 1e−12 容差内一致，并检查报告内的 statistics SHA-256。手工修改关键数字、漏掉一组、把 adjusted p 换成 unadjusted p 或复用旧统计都会拒绝。

## 9. 明确限制

- 不自动做多源真实性裁决；Agent 先对账并显式选择主源，无法裁决时 partial。
- 不是通用逐行清洗引擎；只记录本次分析所需列的排除、精确重复和 IQR 标记。
- 不自动判定独立、配对、重复测量、随机化、因果或外部效度。
- 不支持协变量、多因素、混合模型、非独立设计和跨终点全局多重性。
- 完整案例删除可能偏差；IQR/Cook 标记不是数据错误证明。
- SciPy/Matplotlib 版本差异可能带来末位数值或渲染差别；实际版本随产物保存，无法导入时明确失败。
