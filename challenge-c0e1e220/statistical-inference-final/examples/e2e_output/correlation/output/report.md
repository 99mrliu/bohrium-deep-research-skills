# 合成示例：数据谱系与统计分析报告

> **合成示例，仅用于演示；不是正式案例答案。**

- case_id：`synthetic-correlation`
- 状态：**completed**
- 主分析源：`S001::csv_table`
- 清洗原则：缺失不零填；完全重复与键重复分别标记；IQR 异常不删除。

## 数据来源与 SHA-256

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/correlation/data.csv` → `source_snapshots/S001_data.csv`  
  SHA-256 `7f787d072cb90b10d770f0fa1fb4d4b635ff392eddfd6617574b265090096fad`；143 bytes；解析状态 ok

## 描述统计（按变量有效 n）

|变量|n|缺失|均值|SD|中位数|Q1|Q3|单位|
|---|---:|---:|---:|---:|---:|---:|---:|---|
|dose|12|0|6.5|3.605551275463989|6.5|3.75|9.25|未说明|
|response|11|1|6.8090909090909095|3.71495748170946|6.3|4.199999999999999|8.9|未说明|

## 推断结果与适用条件

- 设计：`correlation`；α=0.05；方向来源：见 analysis_plan。
- Pearson r=0.81133064；95% Fisher-z CI [0.41195087, 0.94922212]；p=0.0024346332。
- 线性斜率=0.81675567（y单位未说明 / x单位未说明）；R²=0.65825741。
- 区间针对总体相关系数；不是个体观测范围，也不是因果效应。
- 本次分析因分组/结局缺失或非数值排除 1 行；逐行理由见 `cleaned.csv`。
## 解释

response 与 dose 的 Pearson r=0.811331，95% Fisher-z CI [0.411951, 0.949222]，p=0.00243463；斜率=0.816756 单位未说明/x单位未说明。相关描述线性关联，不能证明因果；需检查非线性、极端值、混杂和观测独立性。

## 限制与不确定性

- IQR 标记不是测量错误判定；重复行在无明确删除政策时仍参与统计，解释时需考虑独立性。
- 横断面组间关联不提供因果识别；缺失机制与实际意义阈值需领域确认。
- dose 的单位未明确；保留原数值，不猜测、不换算。
- response 的单位未明确；保留原数值，不猜测、不换算。
- 未明确主键；未猜测键重复，完全重复仍按整行审计。

## 可复核文件

- `result.json`：动态合同字段与全部结果。
- `cleaned.csv`：保留原始行及谱系列。
- `change_ledger.csv`：行级变更与标记。
- `source_manifest.json`：原始快照、哈希、SQLite 查询和跨源检查。
- `distribution.svg`：分布/组间图。

## 复跑

```bash
python3 '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/scripts/lineage_pipeline.py' --case '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/correlation/case.json' --task '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/correlation/task.md' --work '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/correlation/work' --output '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/correlation/output' --seed 20261225
```
