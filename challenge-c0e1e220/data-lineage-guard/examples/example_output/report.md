# 合成示例：数据谱系与统计分析报告

> **合成示例，仅用于演示；不是正式案例答案。**

- case_id：`synthetic-lineage-demo`
- 状态：**completed**
- 主分析源：`S001::csv_table`
- 清洗原则：缺失不零填；完全重复与键重复分别标记；IQR 异常不删除。

## 数据来源与 SHA-256

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/generated_input/measurements.csv` → `source_snapshots/S001_measurements.csv`  
  SHA-256 `4f01f74511548e2bfac3d5f9b7466965f2b72445b6bd8872a640664e2dee4bf8`；802 bytes；解析状态 ok
- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/generated_input/audit_copy.tsv` → `source_snapshots/S002_audit_copy.tsv`  
  SHA-256 `88cf8831b8f0e7d0738c297a5d89117c1e613c222d0ef2673fff59385e22ea90`；802 bytes；解析状态 ok

## 描述统计（按变量有效 n）

|变量|n|缺失|均值|SD|中位数|Q1|Q3|单位|
|---|---:|---:|---:|---:|---:|---:|---:|---|
|response_mg|25|1|12.364|3.456621664766529|12.0|10.7|12.8|mg|
|instrument_reading|24|2|4.966666666666666|0.4218661096755149|4.95|4.775|5.225|未说明|

## 组间推断

```json
{
  "method": "Welch independent two-sample t test",
  "n1": 13,
  "n2": 12,
  "alpha": 0.05,
  "direction": "group_1 minus group_2",
  "mean1": 12.038461538461538,
  "mean2": 12.716666666666667,
  "mean_difference": -0.6782051282051285,
  "sd1": 4.836585996605881,
  "sd2": 0.5373898759633258,
  "status": "ok",
  "t": -0.5022372726565699,
  "df": 12.320719712266216,
  "p_value": 0.6243561702731762,
  "mean_difference_ci": [
    -3.611932261830624,
    2.2555220054203673
  ],
  "confidence_level": 0.95,
  "hedges_g": -0.18667801792472458,
  "hedges_g_ci_95": [
    -0.9731439188537415,
    0.5997878830042923
  ],
  "hedges_g_note": "small-sample bias corrected; approximate normal-theory CI",
  "analysis_plan": {
    "table_id": "S001::csv_table",
    "source_path": "/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/generated_input/measurements.csv",
    "group_column": "cohort",
    "outcome_column": "response_mg",
    "role_origin": {
      "group": "explicit",
      "outcome": "explicit"
    },
    "key_columns": [
      "sample_id"
    ],
    "alpha": 0.05,
    "inference_population": "selected table only; no automatic pooling across sources",
    "group_order": [
      "control",
      "treatment"
    ],
    "analysis_n_by_group": {
      "control": 13,
      "treatment": 12
    },
    "excluded_for_this_test_n": 1
  },
  "assumption_note": "Welch does not require equal variances; no normality/Levene gate is used. Small samples limit distribution assessment."
}
```

## 解释

response_mg 在 control 与 treatment 间的 Welch 检验未达到预设 0.05 显著性水平；均值差（control−treatment）为 -0.678205，95% CI [-3.61193, 2.25552]。Hedges g=-0.18667801792472458。统计显著不等于实际重要；实际意义需领域阈值。该观察性比较本身不证明因果，重复/异常标记仍须源数据核验。

## 限制与不确定性

- IQR 标记不是测量错误判定；重复行在无明确删除政策时仍参与统计，解释时需考虑独立性。
- 横断面组间关联不提供因果识别；缺失机制与实际意义阈值需领域确认。
- instrument_reading 的单位未明确；保留原数值，不猜测、不换算。

## 可复核文件

- `result.json`：动态合同字段与全部结果。
- `cleaned.csv`：保留原始行及谱系列。
- `change_ledger.csv`：行级变更与标记。
- `source_manifest.json`：原始快照、哈希、SQLite 查询和跨源检查。
- `distribution.svg`：分布/组间图。

## 复跑

```bash
python3 '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/scripts/lineage_pipeline.py' --case '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/generated_input/case.json' --task '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/generated_input/task.md' --work '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/example_work' --output '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__data-lineage-guard/skill/examples/example_output' --seed 20261225
```
