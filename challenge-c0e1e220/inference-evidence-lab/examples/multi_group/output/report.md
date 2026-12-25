# 合成示例｜统计分析与证据报告

> **合成示例：仅用于验证 Skill 流程，不是正式案例答案。**

- case_id：`synthetic-multi_group-v1`
- 状态：**completed**

## 预先声明的估计目标与分析顺序

- 主分析：独立两组 Welch 均值差；多组 Welch omnibus 与全部两两 Welch 均值差
- 方向：所有两两差值均为 comparison − reference；结局单位：synthetic score unit，未静默换算
- 分布在主分析之后描述；Shapiro/Mann–Whitney/Kruskal 不用于挑选有利 p 值。
- 区间是总体参数的估计区间，不是个体观测的预测范围。

## 清洗与描述（显式口径）

- 原始 107 行；检测到完全重复 1 行；duplicate_policy=`dedupe`：完全相同的整行只保留首次；未按关键字段猜测去重；删除 1 行、额外保留重复 0 行。
- 仅按分组和结局做完整案例分析：纳入 103 行；排除分组缺失 1 行、结局缺失/非数值 2 行。
- Tukey 1.5×IQR 共标记 3 个观测，**全部保留**；未静默 winsorize 或按结果删点。

| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | 最小 | 最大 | 异常标记（保留） |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 34 | 48.9846 | 4.22487 | 49.0345 | 46.0872 | 50.8976 | 42.3117 | 59.2896 | 2 |
| B | 34 | 52.0064 | 4.62389 | 51.6854 | 48.5505 | 54.0321 | 44.4328 | 61.5956 | 0 |
| C | 35 | 49.9489 | 11.0619 | 49.0844 | 43.2818 | 55.1293 | 30.954 | 95 | 1 |

## 估计、效应量、区间与检验

### EV-07d2bd0b68da｜multi_group_omnibus

- 估计目标：多组总体算术均值是否全部相等；Welch 允许异方差
- 3 组的 Welch omnibus F=3.93706，df=(2, 62.3553)，p=0.0245362。组均值极差为 3.02176 synthetic score unit；普通单因素方差分解的 ω²=0.00934973，95% bootstrap CI [0, 0.122946]。ω² 是效应幅度的普通方差分解敏感性描述，并非 Welch F 的检验统计量；omnibus 不指明哪组不同，也不证明因果。
- 敏感性：Kruskal–Wallis，p=0.0566049；目标为秩分布差异，不是 Welch 均值差异；不因 p 值更有利而替换主分析，不与主检验择优。
- 图形锚点：distribution.svg#distribution-all

### EV-f0d307c3b06d｜pairwise_primary

- 估计目标：独立两组算术均值差：比较组−参照组；Welch 允许方差不等
- 比较组 B 相对参照组 A 的均值差（比较−参照）为 3.02176 synthetic score unit；比较组均值更高。95% Welch CI [0.876806, 5.16671]，Welch t=2.81314，df=65.4696，p=0.00646998；Hedges g=0.674499，95% CI [0.18541, 1.16359]。区间未跨越 0，但这不证明因果关系或实际重要性。
- Holm 校正 p=0.0194099；family 包含本结局全部 3 个两两 Welch 检验。区间为单个 95% Welch CI，未宣称同时覆盖率。
- 敏感性：Mann–Whitney U，p=0.00851437；目标为两组秩分布/随机排序概率，不是算术均值差，不与主检验择优。
- 图形锚点：distribution.svg#distribution-all；pairwise_forest.svg#forest-EV-f0d307c3b06d

### EV-7410816334e5｜pairwise_primary

- 估计目标：独立两组算术均值差：比较组−参照组；Welch 允许方差不等
- 比较组 C 相对参照组 A 的均值差（比较−参照）为 0.964351 synthetic score unit；比较组均值更高。95% Welch CI [-3.07714, 5.00584]，Welch t=0.480906，df=43.9564，p=0.632969；Hedges g=0.11325，95% CI [-0.359092, 0.585593]。区间跨越 0，不能据此断言等效或证明没有差异。
- Holm 校正 p=0.632969；family 包含本结局全部 3 个两两 Welch 检验。区间为单个 95% Welch CI，未宣称同时覆盖率。
- 敏感性：Mann–Whitney U，p=0.796367；目标为两组秩分布/随机排序概率，不是算术均值差，不与主检验择优。
- 图形锚点：distribution.svg#distribution-all；pairwise_forest.svg#forest-EV-7410816334e5

### EV-29a3551cc729｜pairwise_primary

- 估计目标：独立两组算术均值差：比较组−参照组；Welch 允许方差不等
- 比较组 C 相对参照组 B 的均值差（比较−参照）为 -2.05741 synthetic score unit；比较组均值更低。95% Welch CI [-6.14609, 2.03127]，Welch t=-1.013，df=45.804，p=0.316383；Hedges g=-0.238705，95% CI [-0.712386, 0.234976]。区间跨越 0，不能据此断言等效或证明没有差异。
- Holm 校正 p=0.632765；family 包含本结局全部 3 个两两 Welch 检验。区间为单个 95% Welch CI，未宣称同时覆盖率。
- 敏感性：Mann–Whitney U，p=0.165662；目标为两组秩分布/随机排序概率，不是算术均值差，不与主检验择优。
- 图形锚点：distribution.svg#distribution-all；pairwise_forest.svg#forest-EV-29a3551cc729

## 图形读法

`distribution.svg` 保留每个已纳入的原始观测点，箱线图不隐藏异常点；`pairwise_forest.svg` 展示比较−参照的差值及 Welch CI。图与表用 evidence_id/锚点互相定位。

## 局限与剩余不确定性

- 本流程面向独立组数值结局的均值推断；配对、重复测量、聚类或复杂抽样需要匹配设计的方法。
- Welch 对小样本和极端分布并非无条件稳健；分布诊断用于揭示近似风险，不作自动选检验门控。
- Mann–Whitney/Kruskal 的秩目标与均值差不同，形状不同的时候尤其不能当作均值检验替代。
- Hedges g 使用正态近似区间；多组 ω² 是普通方差分解效应量及固定组 n 的 bootstrap 区间。
- 统计不显著不等于等效；关联不证明因果；实际意义需要预设领域阈值和研究设计支持。

## 来源与复核

每个 evidence card 记录来源文件 SHA-256、SQLite 表/查询（若适用）、字段、图形文件哈希和原始估计。`analysis_values.csv` 提供机器可读数值；`reproducibility.json` 记录实际版本、命令和随机种子。

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/multi_group/case.json`，SHA-256 `d596be95ae5d8f165cc744733693f66324a3a4b6a3da74718c4c8511d4b0c72a`
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/multi_group/task.md`，SHA-256 `c24dc4df50ad0c929cf240f67838ae1ec0e1bb41321e4be69bd4ece34be0ff68`
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/multi_group/observations.csv`，SHA-256 `bc0081f77f4362fd715e5c45508e7ca604115d09fb0eefea59ed26d822a3435f`

统计关联或组间差异不自动构成因果效应；不显著、区间跨 0 或敏感性检验一致都不等于等效。
