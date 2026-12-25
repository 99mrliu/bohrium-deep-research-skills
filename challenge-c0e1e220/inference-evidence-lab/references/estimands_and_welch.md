# 估计目标与 Welch 主分析

## 先固定科学问题

本 Skill 的参数是独立组总体的**算术均值**，不是个体响应、中位数或随机排序概率。两组的对比始终为

$$
\Delta = \mu_{\text{comparison}}-\mu_{\text{reference}}.
$$

所以正差值表示比较组均值更高，负差值表示更低。参照/比较组优先来自 case 约束，其次来自 task.md；默认排序必须在不确定性中披露。不能把方向反过来却仍沿用同一证据卡。

多组 omnibus 的原假设是各组总体均值全等，备择是至少一个均值不同。omnibus 本身不定位差异；定位由预先列出的全部两两对比完成。不要只报告最小 p 的一对。

## 两独立组

对比较组 $x$ 与参照组 $y$，样本量为 $n_1,n_0$，均值为 $\bar x,\bar y$，无偏样本方差为 $s_1^2,s_0^2$：

$$
\hat\Delta=\bar x-\bar y,\qquad SE=\sqrt{s_1^2/n_1+s_0^2/n_0}.
$$

Welch–Satterthwaite 自由度：

$$
\nu=\frac{(s_1^2/n_1+s_0^2/n_0)^2}
{(s_1^2/n_1)^2/(n_1-1)+(s_0^2/n_0)^2/(n_0-1)}.
$$

检验统计量 $t=\hat\Delta/SE$，双侧 p 来自 $t_\nu$，95% CI 为 $\hat\Delta\pm t_{\nu,0.975}SE$。Welch 不以方差齐性为使用前提，因此不做 Levene 门控。每组至少 n=2 且 SE>0 才可计算；零 SE 时报告不可估计，而不是输出 t=inf 或捏造 p。

## 多组 Welch omnibus

对 k 组，令 $w_i=n_i/s_i^2$，加权总均值 $\tilde\mu=\sum w_i\bar x_i/\sum w_i$，并令 $q_i=1-w_i/\sum w_j$。实现使用常见 Welch 异方差单因素公式：

$$
C=\sum q_i^2/(n_i-1),\quad
A=\frac{\sum w_i(\bar x_i-\tilde\mu)^2}{k-1},\quad
B=\frac{2(k-2)}{(k^2-1)}C,
$$
$$
F_W=\frac{A}{1+B},\quad df_1=k-1,\quad df_2=\frac{k^2-1}{3C}.
$$

任一组方差为 0 会使权重无定义，此时状态为 partial/not_estimable。多组仍逐一给 Welch 两两差值，不用普通等方差 ANOVA 替代主 omnibus。

## 分布诊断与秩方法的位置

Shapiro–Wilk、偏度、原始点图是描述和近似风险证据；n<3 时不做 Shapiro，n>5000 时仅用固定 seed 的 5000 个观测做该诊断并记录 n_used。诊断 p 不触发主分析切换。

Mann–Whitney U 与 Kruskal–Wallis 是固定敏感性分析。它们主要反映秩/随机排序或分布位置；只有在额外分布形状假设下才可解释成中位数或位置平移。两组另给秩二列相关 $2U/(n_1n_0)-1$，但不把它当 Hedges g。不能根据哪个方法显著就选择哪个结论。

## 数据来源与设计边界

观察性组均值差是关联性对比，不自动等于干预的因果效应。配对、重复测量、聚类和复杂抽样会改变方差与自由度；当前实现检测到这些设计时只交付描述性 partial。若科学问题是相关、回归斜率、等效界值或预测性能，需使用对应估计目标，不能把本流程硬套。
