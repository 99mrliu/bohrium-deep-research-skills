# 统计决策、效应量与多重性

## 1. 设计先于计算

列角色由实际任务、数据字典和字段语义确定，不从文件名推断。分组比较要求组间独立；连续模式是观察性关联与预测性描述。本实现不检查抽样机制、组间独立性、配对关系或混杂，因此不能据此作因果声称。

## 2. 清洗优先级

1. 对源表全部字段识别完全重复行，保留首次出现；`__source_row` 保留原始表的一基行号。
2. 对选定数值列执行严格数值转换，非法文本不会被静默变成缺失。
3. 默认 `complete` 只检查显式分析列（分组或 target，加 features）的缺失并删除相应行；不相关列的缺失不导致删除。
4. 可选 `median` 只填补数值分析列，使用非缺失观测的中位数；每列保留 0/1 indicator 和日志。分组标签不能中位数填补，缺失分组标签的行被删除。全缺失数值列无法估计中位数，运行失败并保留 partial。
5. IQR 栅栏为 Q1−1.5×IQR 与 Q3+1.5×IQR。grouped 模式在每个组内、逐 feature 标记；continuous 模式在全体分析行、逐 target/feature 标记。标记不触发删除。

`affected_rows` 对删除步骤是删除行数，对数值中位数步骤是填补单元格数；具体语义随规则文本保存。

## 3. 分组路由

每个 feature 独立执行：

- 每组给 n、mean、样本 sd（ddof=1）、median。
- n≥3 且非常数时做 Shapiro–Wilk；p>0.05 记为“未拒绝正态”，不是证明正态。n<3 或常数组返回 null 和原因。
- 至少两组、每组 n≥2 时做 Levene，center=median；p>0.05 进入方差齐分支。
- 所有组 Shapiro p>0.05 且 Levene p>0.05：`classic_anova`。
- 所有组 Shapiro p>0.05 且 Levene p≤0.05：`welch_anova`。
- 其余（包括正态性未建立或方差检验不可用）：`kruskal_wallis`。

classic ANOVA 使用 scipy `f_oneway`。Welch ANOVA 使用组均值 mᵢ、样本方差 sᵢ²、nᵢ，k 组：

```text
wᵢ = nᵢ/sᵢ²
m_w = Σwᵢmᵢ / Σwᵢ
A = Σwᵢ(mᵢ−m_w)²/(k−1)
B = Σ(1−wᵢ/Σw)²/(nᵢ−1)
F = A / [1 + 2(k−2)B/(k²−1)]
df1 = k−1
df2 = (k²−1)/(3B)
p = F_distribution.sf(F, df1, df2)
```

零组内方差使 Welch 权重无定义，因此给 null+reason，不套用 classic，也不伪造 p。Kruskal–Wallis 用 scipy；全部值常数、样本不足或数值失败均给 null+reason。

两两比较跟随路由：classic→独立 Student t（equal_var=True）；Welch→Welch t（equal_var=False）；Kruskal→双侧 Mann–Whitney U。它不是 Dunn–Conover 事后框架；成对秩检验与 omnibus 的零假设并非完全相同，报告须避免把二者当作同一检验。

## 4. 效应量

- classic omnibus：`eta_squared = SS_between/SS_total`。
- Kruskal：`epsilon_squared = (H−k+1)/(N−k)`，不截断到 0；小样本零假设下可为负。
- Welch omnibus：报告 `eta_squared_descriptive_not_welch_adjusted`，仍是观测数据的经典 SS_between/SS_total，只是描述性分解，**不是** Welch 调整后的推断效应量。
- Student 两两：pooled-SD Cohen's d，符号为 group1−group2。
- Welch 两两：`cohens_d_pooled_descriptive_not_welch_adjusted`，同样明确不是 Welch 调整效应量。
- Mann–Whitney：`rank_biserial_from_u_group1 = 2U₁/(n₁n₂)−1`。

分母为零或样本不足时效应量为 null 并附原因。

## 5. Holm 家族

- 所有 feature 的 omnibus p 构成一个 feature 家族。
- 每个 feature 内的全部两两组对 p 各构成一个家族；不同 feature 的两两检验不混在一起。
- 连续模式所有 feature 的 Spearman p 构成独立家族。
- 只对可估计的有限 p 校正，m 是有效 p 数；null p 不参与，校正结果也为 null。

对 m 个排序 p₍₁₎≤…≤p₍ₘ₎，计算 `(m−i+1)p₍ᵢ₎`，从低到高累积取最大，再截断到 1。原始 p 与 Holm p 同时保留。

## 6. 连续模式

Spearman 要求 n≥3 且 target/feature 均非常数。多元 OLS 对 target 和非恒定 predictors 使用样本均值和样本 sd（ddof=1）标准化，含截距；给 beta、se、t、双侧 p、t 分布 95%CI、R² 和 adjusted R²。恒定 predictor 被排除并单列原因；设计秩亏、无正残差自由度或常数 target 时模型为 null+reason。

VIF 来自每个标准化 predictor 对其余 predictors 的 OLS：`1/(1−Rⱼ²)`；只有一个 predictor 时 VIF=1；完全或数值近似完全共线时给 null+原因。残差 Shapiro 遵循与上述相同的 n/常数约束。Cook distance 使用标准帽子矩阵杠杆值与标准化残差公式，摘要 max/mean/median/p95 和 `>4/n` 数量；4/n 只是提示阈值，不自动删点。

连续散点图里的红色拟合线是**单变量可视化 OLS**，不冒充标准化多元模型的偏回归线；残差图才使用多元标准化 OLS 的 fitted/residual/Cook distance。

## 7. 局限

正态性检验会受样本量影响；路由规则不替代科学判断。多重性控制不代表所有可能探索性分析的全局错误率。OLS 标准误是常规独立同方差标准误，不是稳健/聚类标准误。IQR、Shapiro、Levene、Cook 或 VIF 都不是自动删数据的理由。极端类别不平衡、大量并列、很小样本和近似共线结果需谨慎解释。
