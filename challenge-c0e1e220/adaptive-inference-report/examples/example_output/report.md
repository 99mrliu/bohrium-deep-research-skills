# Estimand-driven inference report

- case_id: `c0e1e220-synthetic-independent`
- status: **complete**
- design: `{"name": "independent", "inferred": false, "alpha": 0.05, "group": "group", "outcome": "score", "pair": null, "id": null, "x": null, "y": null}`

本报告由 `result.json` 的同一结果对象直接渲染；SVG 是文本矢量图。

## Cleaning

完全重复行：1；政策：`drop_beyond_first`；删除：1。
整行所有字段完全相等；每组完全重复行仅保留第一行。

异常值政策：retain; no automatic deletion。

- `independent:score`: `{"analysis": "independent:score", "group": "group", "control": {"rows_input": 6, "rows_used": 5, "rows_excluded": 1, "missing_or_nonnumeric_by_column": {"score": 1}, "nonnumeric_cells": 0, "policy": "按当前分析所需字段逐行排除；不跨分析全局删行。"}, "treatment": {"rows_input": 5, "rows_used": 5, "rows_excluded": 0, "missing_or_nonnumeric_by_column": {"score": 0}, "nonnumeric_cells": 0, "policy": "按当前分析所需字段逐行排除；不跨分析全局删行。"}, "missing_group_rows": 0}`

## Descriptive statistics

### independent

| group | n | mean | SD | median | min | max |
|---|---|---|---|---|---|---|
| control | 5 | 3 | 1.58114 | 3 | 1 | 5 |
| treatment | 5 | 4 | 1.58114 | 4 | 2 | 6 |

## Hypothesis tests

| design | outcome | method | t | df | raw p | BH p |
|---|---|---|---|---|---|---|
| independent | score | Welch two-sample t (unequal variances) | 1 | 8 | 0.346594 | NA |

## Effect sizes

- Hedges g: **0.57125**; `{"outcome": "score", "measure": "Hedges g", "estimate": 0.5712501579659007, "uncorrected_cohen_d": 0.6324555320336759, "small_sample_correction": 0.9032258064516129, "contrast": "treatment - control"}`

## Confidence intervals

- `{"design": "independent", "outcome": "score", "estimand": "difference of population means", "contrast": "treatment - control", "estimate": 1.0, "lower": -1.306004135204165, "upper": 3.306004135204165, "level": 0.95, "unit": "points", "method": "Welch-Satterthwaite t interval"}`

## Multiplicity

`{"applied": false, "reason": "仅一个结局/检验，未做事后多重性调整。"}`

## Interpretation

- score：treatment - control 的总体均值差估计为 1，95% CI [-1.306, 3.306]。

区间包含零不等同于证明无效，区间不包含零也不证明因果、临床意义或实际重要性。

## Visualizations

### group

![group](analysis.svg)

## Uncertainty

- "区间与 p 值是模型条件下的频率学不确定性，不是参数落在本次区间内的后验概率。"
- "t 分布 CDF 由标准库不完全 Beta 连分式近似，分位数由二分反解；未使用第三方统计包。"
- "缺失/非数值按分析排除；样本量变化会影响代表性与精度。"

## Limitations

- "不执行 D'Agostino/Levene 或任何正态性/方差齐性门槛；独立两组默认 Welch。"
- "原始观测全部保留绘图；没有自动异常值删除。小样本、重尾、异方差和相依性仍可能影响覆盖率。"
- "观察性比较、相关和回归不自动支持因果解释；回归诊断不能证明模型正确。"

## Exceptions

无。

## Change records

- {"stage": "cleaning", "action": "exact_duplicate_policy", "count": 1, "removed": 1, "artifact": "deduplicated.csv"}
- {"stage": "reporting", "action": "rendered_from_result_object", "svg_count": 1, "numeric_binding": "same in-memory values"}

## Sources and SHA256

- `case` `examples/example_input/case.json`
  SHA256 `63d464aeb608973fe4cbefc415c40c90b1f80cc445adc9c9618c731766d3a31a`
- `task` `examples/example_input/task.md`
  SHA256 `b7723a8a3dc1ebf10617a559b7edab81cd8fa078f2e8dfa23dba5f42bf21d802`
- `output_contract` `examples/example_input/output_contract.json`
  SHA256 `5f5889c46b978172b062d0b05ec1c0943197b2a6ad1948e4227a19f29f5ce990`
- `data` `examples/example_input/independent.csv`
  SHA256 `dff82223059df2bc6202884ade2b721e789ae0c10f3788cf4390d561b43190a0`

数值方法：t 分布使用正则化不完全 Beta 连分式；分位数使用二分反解。详见 `references/estimands-and-intervals.md`。
