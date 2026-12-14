# 统计方法与解释规则

## 1. 分析单位与完整案例

只使用用户显式指定的 `group_column` 和 `value_column`。支持的设计声明是 `between_subjects`；该声明不是独立性证据，`independence_machine_verified` 永远为 `false`。重复测量、配对、聚类和实验单位混用需要外部设计信息及别的模型。

输入行依次按以下规则排除出本次两变量分析，并保留 1-based `source_row`（不含表头）及原因：组缺失/空白、数值缺失/空白、非数值、无穷值。数值有限且组非空的行进入分析集。没有插补、去重、离群值删除或跨来源裁决。每组至少两行且至少两组才运行本工具支持的推断。

## 2. 描述统计

每组报告 n、算术均值、样本 SD（ddof=1）、SEM、中位数、线性插值 Q1/Q3、最小值、最大值及均值的 95% t 区间。均值区间是模型下的描述量，不能弥补独立性不明或小样本问题。

## 3. 前提诊断与选择，而非“前提通过证明”

- 对组内中心化后的残差及每组原始值运行 Shapiro–Wilk；n<3、n>5000 或常量时不运行并记原因。
- 用以中位数为中心的 Levene 检查离散程度差异。
- `auto` 的固定启发式：残差或任一组 Shapiro p<0.01、任一组 n<3、任一组零方差，选 Kruskal–Wallis；否则 Levene p<0.05 选 Welch ANOVA；否则经典单因素 ANOVA。诊断未定义时 auto 选 Kruskal–Wallis。
- 用户可用 `test` 明确指定方法。显式指定不绕过数学定义域检查；例如 Welch 遇到组内零方差会 partial，而不是偷偷换检验。

诊断检验有样本量敏感性，不显著不证明正态或方差相等，显著也不能单独判断实际偏离的严重程度。选择阈值是透明规则，不是普遍最优标准。

## 4. Omnibus 与效应量

- **经典 ANOVA**：F，df=(k−1,N−k)。主效应量 η²=SSbetween/SStotal，同时报告 ω²=(SSbetween−(k−1)MSwithin)/(SStotal+MSwithin)；ω²可为负，不截断。
- **Welch ANOVA**：权重 wi=ni/si²，按 Welch 校正 F 与近似分母自由度计算。主效应量明确标为 `descriptive_eta_squared`，即未加权的观察 SSbetween/SStotal；它是描述性分解，不冒充 Welch 专用解释方差估计。
- **Kruskal–Wallis**：H，df=k−1；ε²=(H−k+1)/(N−k)。并列值由 SciPy 处理。它比较分布/秩，不在一般情形下解释为均值差。

所有 p 值为双侧或相应上尾 omnibus 概率，以完整浮点数写入 JSON；报告的短格式只是显示，机器核验读取 `data-ac-value` 中的原值。

## 5. 成对比较与多重性

经典 ANOVA 后使用 pooled-variance Student t，Welch 后使用 Welch t，Kruskal 后使用双侧 Mann–Whitney U。所有 `k(k−1)/2` 个比较构成一个 family，以 Holm–Bonferroni 调整，排序相同时按比较索引稳定决胜，并对已调整值实施单调化。

t 检验后报告 Hedges g：以合并 SD 标准化均值差并用小样本校正；Welch 场景下也应结合方差差异解释。Mann–Whitney 后报告 rank-biserial=`2U/(n1n2)−1`，方向始终是 group1 相对 group2。均值差始终是 mean(group1)−mean(group2)。

成对显著不自动意味着实际重要；效应量也不修复选择偏差、非独立或混杂。undefined p-value 保持 null，对应 Holm 值不编造，并加入警告。

## 6. 图形数据血缘

PNG 对每个源行绘制散点，x 方向仅使用固定等距 jitter，不引入随机状态；红色菱形及误差棒为均值 ±1 个样本 SD，不是 SE/CI。manifest 固定记录：

1. 实际分析 CSV 的相对路径和 SHA-256；
2. 分组列、数值列、源行标识及 complete-case 规则；
3. raw points 各组源行列表；
4. mean/error-bar 的聚合名、ddof 和倍数；
5. 每组 n/mean/SD 与轴标签。

verify 从 CSV 重算 n/mean/SD 并检查组及源行列表。PNG 自身的 SHA-256 在 seal 中；hash 不能代替视觉检查，因此仍应打开图片查看标签、截断、遮挡和错误棒含义。

## 7. 报告数字回填

生成器把统计对象的完整 JSON 值放入 `<span data-ac-key=… data-ac-value=…>`，正文只负责显示。verify 要求所有必备指标恰好出现一次、key 能解析到 statistics，值在 1e−12 容差内一致，并检查报告内的 statistics SHA-256。手工修改关键数值、漏掉一组、把 adjusted p 换成 unadjusted p 或复用旧统计都会拒绝。

## 8. 明确限制

- 不做跨文档/多数据库真实性裁决，不决定哪个来源“正确”。
- 不是逐行通用清洗引擎，只记录本次两个分析变量的排除。
- 不自动判定独立、配对、重复测量、随机化、因果或外部效度。
- 不支持协变量、多因素、混合模型、非独立设计和自动多重终点治理。
- SciPy/Matplotlib 的版本差异可能带来末位数值或渲染差别；实际版本随产物保存，无法导入时明确失败。
