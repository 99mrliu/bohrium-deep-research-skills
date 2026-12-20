# 统计复算输入规范

顶层为 `{"checks":[...]}`。每项共同字段：

- `check_id`：唯一标识；finding 用 `computation_ids` 引用。
- `type`：下表类型之一。
- `location`：章节、表图号、页码（已知时）。
- `source_file`：输入目录内相对路径；可省略，省略则搜索全部抽取文本。
- `source_quote`：包含全部输入参数的逐字原文。参数分散在多处时，拆成多个 check 或在 finding 的 evidence 中分别引用，不能把不相邻文本拼成假引文。

默认双侧检验，`alpha=0.05`。`reported_p` 是数值；`reported_p_text` 保存 `<0.05`、`≤0.05` 等原文形式，支持 `<`、`>`、`=`、`<=`、`>=`、`≤`、`≥`。默认精确 p 容差为 0.0005，可用 `p_tolerance` 按原文舍入精度覆盖。所有容差必须使用与所比较量一致的单位。

## `welch_two_means`

字段：`mean1, sd1, n1, mean2, sd2, n2`；可选 `reported_p/reported_p_text, reported_ci, alpha, ci_tolerance`（默认 0.005）。计算组 1 减组 2 的 Welch t、Satterthwaite df 和 CI。仅适用于独立组的未调整摘要；配对或聚类数据不能使用。

## `paired_mean_difference`

字段：`mean_difference, sd_difference, n`；可选项同上。这里的 SD 必须是个体内差值的 SD，而非两个时间点各自 SD。计算配对均值差的 t、df=n−1 和 CI。

## `two_proportions`

字段：`x1, n1, x2, n2`；可选 `reported_p/reported_p_text, reported_ci, alpha, ci_tolerance`（默认 0.0005）。计算两独立比例、无连续性校正的 z 检验和风险差 Wald CI。`reported_ci` 必须是风险差的 CI，不能填 RR/OR 的 CI。

同一 check 还输出 RR 和 OR 的独立嵌套结果及其 natural-log Wald CI。可分别用 `reported_risk_ratio, reported_risk_ratio_ci` 和 `reported_odds_ratio, reported_odds_ratio_ci` 对账；`ratio_tolerance` 与 `ratio_ci_tolerance` 默认均为 0.005。顶层 p 值仍属于合并比例 z 检验，顶层 CI 仍属于风险差，不与 RR/OR 混用。出现零单元格时相应比值标为 `not_evaluable`，不自动加 0.5 或虚构连续性校正；小样本或零事件时，近似结果不能替代精确检验审查。

## `count_percentage`

字段：`count, denominator, reported_percent`；可选 `percentage_point_tolerance`（默认 0.05 个百分点）。计算 `100*count/denominator`，差异单位为百分点。

## `ci_p_consistency`

字段：`effect, reported_ci:[lower,upper]`，以及 `reported_p` 或 `reported_p_text`；可选 `alpha, df, p_tolerance, symmetry_tolerance`。由关于效应点估计对称的 raw-scale Wald CI 反推 SE 和双侧 p。RR/OR/HR 不直接输入本项；使用下述对数尺度类型。回归调整 CI 不应与未调整 p 值比较。

## `log_ratio_ci_p_consistency`

字段：`ratio`（正的 RR、OR、HR 或率比）、`reported_ci:[lower,upper]`，以及 `reported_p` 或 `reported_p_text`；可选 `alpha, df, p_tolerance`。对比值和区间取自然对数，由 CI 宽度反推 Wald SE，再用点估计计算双侧 p。输出 `log_scale_center_offset` 以显示区间舍入或不对称程度；微小中心偏移不阻断复算，但明显偏移应结合原图、方法和舍入规则复核。该类型不适用于 raw-scale 均值差，也不把 CI 隐含 p 与另一模型或另一效应的 p 混为一谈。

## `sample_size_two_means`

字段：`effect`（组间均值差绝对值）、`sd`；可选 `alpha, power`（默认 0.8）、`allocation_ratio`（n2/n1，默认 1）、`reported_n_per_group`、`attrition_fraction`。用双侧正态近似计算两组样本量，并分别向上取整。它是计划参数的复算，不是事后效能分析。若论文用 t 迭代、非劣设计、聚类或脱落膨胀规则不同，应标为方法差异而非直接报错。

## `sample_size_two_proportions`

字段：`p1, p2`（两组计划事件比例且二者不同）；可选 `alpha, power`、`allocation_ratio`（n2/n1）、`reported_n_per_group`（仅等比例）、`attrition_fraction`。使用双侧正态近似：原假设下采用合并比例方差，备择假设下采用非合并方差，分别计算并向上取整 n1、n2。该复算不包含连续性校正、精确检验、非劣界值或聚类设计效应；论文采用这些方法时只报告方法差异，不直接判定算错。

## `multiplicity`

字段：`p_values:[...]`、`method:"holm"|"bh"`；可选等长 `labels` 和 `alpha`。输出单调调整后的 p 值及显著性。Holm 控制 FWER，BH 控制 FDR，两者目标和结论不能互换。输入列表必须属于原文定义的同一检验族，不能任意收集全文所有 p 值。

## `correlation`

字段：`r,n`；可选 `reported_p/reported_p_text, reported_ci, alpha, ci_tolerance`。计算 Pearson r 的 t 检验与 Fisher-z CI。重复测量、聚类或严重偏离双变量正态时，这只用于算术核对，不能证明推断适用。

## 结果解释

每项返回 `evaluated` 或 `not_evaluable`，保留输入和假设。嵌套的 `p_comparison`、`ci_comparison` 可分别为 `match/mismatch/not_reported/not_evaluable`。`evaluated` 不表示全部比较均 match。审查人必须读取嵌套状态、差异和容差；不同检验方法的差异应写成方法待复核，而不是宣称论文算错。
