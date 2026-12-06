# 严重度、缺陷类型与门控

## 1. 两条独立门控轴

### 完成状态

- `complete`：所有登记要求已检查，且无缺失材料、partial/not_checkable 或 unresolved/partially_verified finding。
- `partial`：至少一项受缺失/不可读材料或证据边界限制。即使发现重大缺陷，也仍须保留 partial，因为“发现了问题”不等于“其余部分已检查”。
- `not_assessed`：只用于 init fallback 的严重度门控，不表示正常审查完成。

### 严重度门控

- `critical`：存在未解决 critical finding。
- `major_revision`：无 critical，但至少一个未解决 major。
- `minor_revision`：最高为 minor。
- `informational`：只有 informational。
- `pass`：无未解决 finding；只有完成状态也为 complete 时，才可解释为覆盖后的通过。

脚本不会让 Agent 手工把 partial 覆盖成 complete，也不会仅因缺方案自动给 critical。完成度与缺陷严重性必须分别说明。

## 2. 严重度判定

### critical

仅在当前证据直接支持时使用。通常指足以使核心结论不可靠、涉及严重研究完整性/伦理问题、主要设计与研究问题根本不相容，或会导致当前输出合同关键部分整体无效的问题。材料缺失本身通常不是 critical；写“无法核实”而非“存在造假”。

### major

可能实质改变主要结论、因果解释、主要结局可信度或统计推断，或缺失关键方法/结果使主要结论无法评价。例如主要结局定义不足、核心样本量假设未报告、关键效应不确定性缺失、引文不能支持强安全主张。

### minor

局部透明度、措辞、非核心报告或规范问题，不太可能改变主要结论，但应修正以提高可理解性和可复用性。

### informational

可选改进、呈现建议或需其他专业工具进一步处理的事项，不构成当前方法学缺陷的强判断。

严重度应结合缺陷对**主要研究问题**的影响，而不是缺陷数量或措辞强度。`unresolved` 表示证据边界未解决，不自动升一级；`resolved` 只有提供 resolution_evidence 后才退出活跃严重度门控。

## 3. 缺陷类型词表

优先使用下表稳定值；确需新类型时用清晰 snake_case，并在 finding 标题和证据中解释。

| defect_type | 含义 | 常见审查面 |
|---|---|---|
| `research_design` | 设计与问题、对照、偏倚控制不适配 | 研究设计 |
| `randomization_reporting` | 随机化或分配隐藏实施信息不足 | 设计/方法透明度 |
| `variable_definition` | 结局、暴露、协变量或测量定义不充分 | 变量定义 |
| `measurement_validity` | 测量工具、时点或评估者可靠性问题 | 变量/偏倚 |
| `statistical_method` | 分析策略与设计或数据结构的适配问题 | 统计方法 |
| `statistical_reporting` | 效应、不确定性、分析集等统计信息不足或解释不当 | 统计报告 |
| `sample_size_reporting` | 样本量依据、假设或实际分析人群报告不足 | 样本量 |
| `results_reporting` | 流程、分母、终点或结果选择/一致性不足 | 结果报告 |
| `factual_accuracy` | 可核实事实与材料不符或缺少事实依据 | 事实 |
| `citation_support` | 引文对象、设计、范围或方向不支持主张 | 引用 |
| `methodological_transparency` | 方案、实施或材料不足，限制方法核实 | 方法/缺失材料 |
| `reasoning_overreach` | 结论超出数据、人群、随访或不确定性边界 | 论证 |
| `causal_overclaim` | 非因果证据被解释为确定因果 | 论证 |
| `reporting_compliance` | 适用报告规范或任务明确的报告要求未满足 | 规范 |
| `task_noncompliance` | task.md 明确要求未执行或输出不合规 | 规范/任务覆盖 |
| `missing_material` | 必需材料缺失或不可读导致无法检查 | 缺失材料/降级 |

## 4. Finding status

- `confirmed`：当前可读原文直接支持缺陷判断，无需把未知当作事实。
- `partially_verified`：部分事实有证据，但影响范围或关键子项仍需材料。
- `unresolved`：因材料或外部来源未提供而无法裁决；建议应写明解除阻塞所需材料。
- `resolved`：后续材料已解决先前问题；必须填 `resolution_evidence`，且仍保留追踪记录。

“未报告”与“未做”不同：前者可由指定范围的全文检索支持，后者需要方案或实施证据。没有引用全文时，可确认“当前提供的信息不足以支持该引文主张”，不能虚构引文内容或断言原文必然不支持。
