# 合成示例：数据谱系与统计分析报告

> **合成示例，仅用于演示；不是正式案例答案。**

- case_id：`synthetic-regression`
- 状态：**completed**
- 主分析源：`S001::csv_table`
- 清洗原则：缺失不零填；完全重复与键重复分别标记；IQR 异常不删除。

## 数据来源与 SHA-256

- `/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/regression/data.csv` → `source_snapshots/S001_data.csv`  
  SHA-256 `782837ae00599fb8948c2baa349a52247d85788e4d636a3e3b78b9278b5aea6d`；97 bytes；解析状态 ok

## 描述统计（按变量有效 n）

|变量|n|缺失|均值|SD|中位数|Q1|Q3|单位|
|---|---:|---:|---:|---:|---:|---:|---:|---|
|dose|12|0|6.5|3.605551275463989|6.5|3.75|9.25|未说明|
|response|12|0|14.100000000000001|7.196716422975639|14.1|8.55|19.65|未说明|

## 推断结果与适用条件

- 设计：`simple_linear_regression`；α=0.05；方向来源：见 analysis_plan。
- OLS 斜率=1.9958042；HC3 95% CI [1.9727658, 2.0188426]；常规 CI [1.9756084, 2.016]。
- 截距=1.1272727；R²=0.99979379；残差 SD=0.10838935；最大杠杆=0.294872。
- HC3 只调整异方差；不能消除混杂、非线性、自相关或观测不独立。
- 本次分析因分组/结局缺失或非数值排除 0 行；逐行理由见 `cleaned.csv`。
## 解释

response 对 dose 的 OLS 斜率=1.9958，HC3 95% CI [1.97277, 2.01884]；截距=1.12727，R²=0.999794。斜率解释限于观测 x 范围；HC3 不解决混杂、非线性、自相关或观测不独立，截距在 x=0 无实际意义时不应作物理解释。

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
python3 '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/scripts/lineage_pipeline.py' --case '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/regression/case.json' --task '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/inputs/regression/task.md' --work '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/regression/work' --output '/Users/liuhengshen/Desktop/bhr_product/5th/analysis/c0e1e220__final/skill/examples/e2e_output/regression/output' --seed 20261225
```
