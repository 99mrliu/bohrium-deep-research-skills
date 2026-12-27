# 合成示例：数据谱系与统计分析报告

> **合成示例，仅用于演示；不是正式案例答案。**

- case_id：`synthetic-lineage-demo`
- 状态：**completed**
- 主分析源：`S001::csv_table`
- 清洗原则：缺失不零填；完全重复与键重复分别标记；IQR 异常不删除。

## 数据来源与 SHA-256

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/generated_input/measurements.csv` → `source_snapshots/S001_measurements.csv`  
  SHA-256 `4f01f74511548e2bfac3d5f9b7466965f2b72445b6bd8872a640664e2dee4bf8`；802 bytes；解析状态 ok
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/generated_input/audit_copy.tsv` → `source_snapshots/S002_audit_copy.tsv`  
  SHA-256 `88cf8831b8f0e7d0738c297a5d89117c1e613c222d0ef2673fff59385e22ea90`；802 bytes；解析状态 ok

## 描述统计（按变量有效 n）

|变量|n|缺失|均值|SD|中位数|Q1|Q3|单位|
|---|---:|---:|---:|---:|---:|---:|---:|---|
|response_mg|25|1|12.364|3.456621664766529|12.0|10.7|12.8|mg|
|instrument_reading|24|2|4.966666666666666|0.4218661096755149|4.95|4.775|5.225|未说明|

## 推断结果与适用条件

- 设计：`group_comparison`；α=0.05；方向来源：natural_sort_of_observed_labels。
- Welch t=-0.50223727，df=12.32072，p=0.62435617。
- 均值差（control − treatment）=-0.67820513 mg；95% CI [-3.6119323, 2.255522]。
- Hedges g=-0.18666627211122913；95% 近似 CI [-0.97313194, 0.5997994]。
- 差值的 CI 与 p 值使用同一 Welch–Satterthwaite 自由度；未根据诊断或较小 p 值换方法。

### 分布诊断（不用于择优）

|组|n|SD|偏度|Shapiro W|Shapiro p|
|---|---:|---:|---:|---:|---:|
|control|13|4.836585996605881|3.499924930312425|0.43154594161244253|3.1934777666100615e-06|
|treatment|12|0.5373898759633258|0.27774059567585857|0.9830750633318753|0.9930731340758766|

Brown–Forsythe：assessed；统计量=1.020002536719007，p=0.3230260120448062。未通过/未检验都不自动切换主检验。

### 不同估计目标的敏感性分析

- Mann-Whitney U (asymptotic, tie-corrected, no continuity correction)：p=0.00040590572173701035；估计目标=rank-probability superiority P(X>Y)+0.5P(X=Y), not a mean difference。
- 秩检验的显著性不一致时，应报告目标差异，而不是挑选更有利的 p 值。
- 本次分析因分组/结局缺失或非数值排除 1 行；逐行理由见 `cleaned.csv`。
## 解释

response_mg 在 control 与 treatment 间的 Welch 检验未达到预设 0.05 显著性水平；均值差（control−treatment）为 -0.678205，95% CI [-3.61193, 2.25552]。Hedges g=-0.18666627211122913。统计显著不等于实际重要；实际意义需领域阈值。该观察性比较本身不证明因果，重复/异常标记仍须源数据核验。 注意：预先固定的 Welch 均值检验与秩分布敏感性结论不一致；这反映估计目标、极端值和分布形状的差异，不是择优更换检验的理由。应同时报告两种目标，并优先核验原始异常、重复和测量流程。 至少一组 Shapiro–Wilk p<alpha，提示分布偏离正态；Welch 均值推断需结合样本量、极端值和不同目标敏感性谨慎解读，不能仅凭诊断 p 值切换方法。

## 限制与不确定性

- IQR 标记不是测量错误判定；重复行在无明确删除政策时仍参与统计，解释时需考虑独立性。
- 横断面组间关联不提供因果识别；缺失机制与实际意义阈值需领域确认。
- instrument_reading 的单位未明确；保留原数值，不猜测、不换算。
- 未声明参照/比较组；按观测标签自然排序，差值方向为第一组减第二组，需研究者确认。

## 可复核文件

- `result.json`：动态合同字段与全部结果。
- `cleaned.csv`：保留原始行及谱系列。
- `change_ledger.csv`：行级变更与标记。
- `source_manifest.json`：原始快照、哈希、SQLite 查询和跨源检查。
- `distribution.svg`：分布/组间图。

## 复跑

```bash
python3 '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/scripts/lineage_pipeline.py' --case '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/generated_input/case.json' --task '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/generated_input/task.md' --work '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/example_work' --output '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/example_output' --seed 20261225
```
