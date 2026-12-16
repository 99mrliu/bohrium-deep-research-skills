# 状态、冲突与复核语义

## 四种逐行裁决

| status | 含义 | normalized_value | 必需证据与规则 |
|---|---|---|---|
| `confirmed` | 原文支持该输入行的值，无需改变值 | 非 null | 至少一条来自该行原始 source 的有效 quote；rule_id 必须说明确认规则 |
| `corrected` | 有依据地纠错或做机械标准化 | 非 null，且与 raw_value 不同 | 本行来源证据、非空 reason、rule_id；如有 conversion，必须给出单位、因子、公式、精度并通过精确算术检查 |
| `conflict` | 两条以上证据在科学含义或来源/实验上下文上不能归为同一值 | **null** | 至少两条有效 quote；candidates 应分别保留条件和定位；进入 conflict_register 与 review_queue |
| `unreported` | 目标规范值不能据所引范围报告或确定 | **null** | scoped quote、定位、rule_id、unreported_reason；保留原始值（若有） |

`unreported_reason`：

- `absent_in_scope`：明确引用的表行/段落/字段范围内未出现目标字段；不是“全文绝对没有”。
- `unknown_unit`：数字有原文，但单位未知、不可辨认或映射无依据，故目标规范值不可确定。
- `illegible`：原文图像或文字不可读。
- `not_determinable`：材料存在但不足以确定目标值。
- `other`：必须在 reason 中说明边界。

缺值不是 0，空字符串不是缺值，未知单位不是任意默认单位。raw_value 必须原样保留，包括 JSON 类型与 null。只有验证通过的 confirmed/corrected 行的 `include_in_statistics=true`；冲突、未报告及校验失败行的发布 normalized_value 为 null，提议值仅保留在 proposed_normalized_value 供审计。

## 不可错并与不可自动裁决

1. **行身份先于值相似性**：row_id、完整原始行 SHA-256、输入 JSON Pointer/表行、source_id 必须一致。重复值不等于重复实验。
2. **上下文不可合并**：温度、压力、时间、材料、样品、run、实验组、图表/来源上下文不同的记录保持不同行。脚本不聚合、不平均、不按值去重。
3. **冲突是有效裁决，不是程序错误**：完整覆盖且证据有效的案例可 `status=complete`，同时保留冲突和复核项。
4. **换算不是科学裁决**：`raw × factor = normalized` 只核验算术。它不能证明两个条件等价、不能选择冲突候选，也不能修复未知单位。
5. **证据摘录不是科学解释**：quote 必须逐字存在于声明来源（仅空白归一化）；脚本验证存在性、哈希和定位字段，不会自行推断原文科学含义。Agent 对语义判断负责，冲突交人工复核。
6. **缺失 reconciliation 不是 unreported**：这是运行缺漏，status=null、adjudication=missing_reconciliation、运行 partial；不得伪装成文献未报告。

## 运行与未知字段

- `complete`：所有原始行均有裁决，行身份/raw/rule/quote/hash/locator 校验通过；允许仍存在科学冲突和未报告。
- `partial`：reconciliation 缺失、行遗漏、证据/哈希/定位/规则/换算校验失败、缺 case_id/output_contract，或契约字段无法填充。已写文件可供接管，进程退出 2。
- 致命输入/I/O 错误退出 1；参数错误由 argparse 非零退出。
- result.json 永远含顶层 case_id、status、sources、uncertainty、change_records、artifacts、unresolved。原 output_contract 每个字段均保留；未知字段为 null 且列在 unresolved，不编造对象。
