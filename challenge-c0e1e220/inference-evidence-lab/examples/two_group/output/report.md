# 合成示例｜统计分析与证据报告

> **合成示例：仅用于验证 Skill 流程，不是正式案例答案。**

- case_id：`synthetic-two_group-v1`
- 状态：**completed**

## 预先声明的估计目标与分析顺序

- 主分析：独立两组 Welch 均值差；多组 Welch omnibus 与全部两两 Welch 均值差
- 方向：所有两两差值均为 comparison − reference；结局单位：synthetic score unit，未静默换算
- 分布在主分析之后描述；Shapiro/Mann–Whitney/Kruskal 不用于挑选有利 p 值。
- 区间是总体参数的估计区间，不是个体观测的预测范围。

## 清洗与描述（显式口径）

- 原始 73 行；检测到完全重复 1 行；duplicate_policy=`dedupe`：完全相同的整行只保留首次；未按关键字段猜测去重；删除 1 行、额外保留重复 0 行。
- 仅按分组和结局做完整案例分析：纳入 69 行；排除分组缺失 1 行、结局缺失/非数值 2 行。
- Tukey 1.5×IQR 共标记 1 个观测，**全部保留**；未静默 winsorize 或按结果删点。

| 组 | n | 均值 | SD | 中位数 | Q1 | Q3 | 最小 | 最大 | 异常标记（保留） |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| control | 34 | 50.4029 | 4.28794 | 51.007 | 46.667 | 53.3516 | 42.0469 | 58.344 | 0 |
| treatment | 35 | 54.1885 | 10.5296 | 54.1759 | 47.3032 | 58.3906 | 32.6491 | 95 | 1 |

## 估计、效应量、区间与检验

### EV-f5a1ae2bce12｜pairwise_primary

- 估计目标：独立两组算术均值差：比较组−参照组；Welch 允许方差不等
- 比较组 treatment 相对参照组 control 的均值差（比较−参照）为 3.78558 synthetic score unit；比较组均值更高。95% Welch CI [-0.0925404, 7.66371]，Welch t=1.96575，df=45.2408，p=0.0554826；Hedges g=0.463126，95% CI [-0.0152969, 0.94155]。区间跨越 0，不能据此断言等效或证明没有差异。
- 这是唯一预先声明的两组对比，不作多重性校正；区间为单个 95% Welch CI。
- 敏感性：Mann–Whitney U，p=0.0244204；目标为两组秩分布/随机排序概率，不是算术均值差，不与主检验择优。
- 图形锚点：distribution.svg#distribution-all；pairwise_forest.svg#forest-EV-f5a1ae2bce12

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

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/two_group/case.json`，SHA-256 `aa937dc17ee199c67451d25b42ba16c417ad10df07f230b5e47554fc325951e0`
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/two_group/task.md`，SHA-256 `c24dc4df50ad0c929cf240f67838ae1ec0e1bb41321e4be69bd4ece34be0ff68`
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__inference-evidence-lab/skill/examples/two_group/observations.csv`，SHA-256 `4a6677d8ec914e5dc7fcecf2695cecb20c2a2dabb36bb054e3b291933e36d8d7`

统计关联或组间差异不自动构成因果效应；不显著、区间跨 0 或敏感性检验一致都不等于等效。
