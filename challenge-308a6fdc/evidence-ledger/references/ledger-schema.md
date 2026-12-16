# Ledger 与审计 JSON Schema（约定式）

本文件是本 Skill 的输入约定，不声称是外部 JSON Schema 标准。所有文件为 UTF-8；数字建议用 JSON 字符串避免二进制浮点先入误差。

## 1. Ledger 顶层

```json
{
  "schema_version": "1.0",
  "claims": [],
  "uncertainties": []
}
```

`claims` 必须非空。`uncertainties` 可空；每项必须是对象，含 `type`（`conflict`/`gap`/`semantic_review`/`other`）、非空 `description`，建议含稳定 `id`、`related_claims`、`status`。Agent 发现材料冲突或材料缺口时必须在此登记，不能只在散文里暗示。脚本会原样带入 audit 的 uncertainty，并合并到合同的顶层 `uncertainty` 列表（若存在）。

## 2. 每条 claim

| 键 | 要求 |
|---|---|
| `id` | 稳定且唯一；匹配 `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}` |
| `text` | Agent 对正文论断的简明语义表述，供强度词检查与人工阅读 |
| `manuscript.locator` | 人读章节/段落定位，必填；脚本不会假装理解该自然语言定位 |
| `manuscript.match` | `claim_id` 或 `exact_text`；默认 `claim_id` |
| `manuscript.exact_text` | match 为 exact_text 时必填，使用正文逐字片段 |
| `min_occurrences` / `max_occurrences` | 正文出现次数闭区间；min 默认 1，max 可省略 |
| `source.path` | 实际 UTF-8 文本材料；相对路径以 materials-root 为根，绝对路径可用于 /input 等真实材料 |
| `source.quote` | 非空逐字原文，可跨行；不是释义，不支持正则 |
| `source.line_start` / `line_end` | 1-based、含端点；quote 必须完整落在该行区间拼出的文本中 |
| `support_type` | `direct`、`derived`、`interpretation`、`background` 或 `other` |
| `strength` | 如 descriptive、associational、causal、mechanistic、speculative；应与证据资格一致 |
| `scope` | 非空字符串/对象/数组，写人群、条件、时间、公式边界及不可外推范围 |
| `evidence_mode` | 如 observational、correlational、cross_sectional、randomized_experiment、intervention、mechanistic、unknown |
| `support_rationale` | Agent 的语义支撑理由；脚本不以 quote 命中替代该判断 |

`manuscript.match=claim_id` 时，正文必须含稳定标记（例如 `[C-DIRECT]`）；若用户不希望最终稿保留标记，可在定稿前采用 exact_text，或在交付可审计版本与清洁版本时分别说明，不得审计一份却交付另一份。

## 3. Direct 数值/单位

direct 论断有数字时填写 `numeric_checks` 列表。每项：

```json
{
  "source_number": "18.0",
  "manuscript_number": "18.0",
  "source_unit": "mg/L",
  "manuscript_unit": "mg/L",
  "tolerance": {"absolute": "0", "relative": "0"}
}
```

脚本检查：

1. source_number + source_unit 的字面组合出现在该 claim 的精确 quote 中；
2. manuscript_number + manuscript_unit 的字面组合出现在该 claim 命中的正文行或 exact_text 中，而非仅出现在稿件其他位置；
3. 十进制数值满足 `|a-b| <= max(absolute, relative*|b|)`；
4. 两个单位去除首尾空白后完全一致。

单位换算不在 direct 检查中自动进行，应先由 Agent 明确转换并作为 derived 记录。数字写法不同但数学相等时，数值比较可通过，字面组合仍须真实出现；这是有意保留的可复核约束。

## 4. Derived 安全复算

`support_type=derived` 必须有 `derivation`：

- `expression`：1–500 字符；只允许输入变量、数字常量、`+ - * /`、一元正负和括号。禁止函数调用、属性、下标、幂、导入和名称外的任意 Python 语法。实现用 AST 白名单递归和 Decimal，**没有 eval/exec**。
- `inputs`：1–64 个合法变量名。每项含 `value`、`unit` 和独立 `source`（path/quote/行区间）；脚本逐一验证输入锚点，并要求 value + unit 的字面组合出现在该输入的精确 quote 中。
- `expected`：Agent 声明的派生结果。
- `manuscript_number`：正文写出的结果，须与 manuscript_unit 一起真实出现在该 claim 命中的正文行或 exact_text 中。
- `result_unit` / `manuscript_unit`：结果单位；两者须一致。
- `tolerance`：绝对/相对十进制容差，公式同上；默认均为 0。应依据任务精度、舍入规则明确设置，不用宽容差掩盖冲突。

分别比较 computed↔expected 与 computed↔manuscript_number。AST 拒绝、未知变量、除零、非有限值和超深表达式均为错误。单位符号只做一致性检查，不做量纲推导；输入单位能否直接代入公式仍需 Agent/人工核验。

## 5. 强度与语义

observational、correlational、cross_sectional 或 unknown 证据遇到 causal/mechanistic 强度，或 claim.text/命中的正文行出现中英文因果词时，产生 `CAUSAL_OVERSTATEMENT`。词表是保守启发式，可能漏报或误报。否定句、引述他人观点和真正随机设计都需要语义判断，不能仅依赖关键词。

所有 claim 的 `semantic_entailment` 固定标为 `not_proven_by_mechanical_audit`。精确 quote、行区间与数值通过只证明“声明的机械条件满足”，不证明原文支持论断，不证明文献真实、实验有效或结论可推广。

## 6. Case、fields 与 result

case JSON 根必须是对象，含 `case_id`（或 `id`）和对象型 `output_contract`。fields JSON 根也是对象，键路径对应合同。合同可嵌套对象；数组/字符串/数值等作为叶值由 fields 替换。脚本递归保留全部合同键：

- 缺键、null、空字符串、`PENDING` → 叶值写 `PENDING`，记 `RESULT_FIELD_MISSING`，partial=true；strict 最终退出 2。
- 额外 fields 不写入 result，列于 `audit.result_fields.extra_not_inserted`。
- 顶层 `case_id` 以 case 的真实标识为准；`_audit` 是保留键，合同中不得使用。
- 即使原合同未列出，`sources` 与 `change_records` 也是运行必填项；`uncertainty` 缺省由 fields 与审计发现组成。最终 `result.json` 另有 `status=complete|partial` 和布尔 `partial`，与 `_audit.status` 的机械检查状态区分开。
- `--artifact-field a.b` 会检查 fields 的 `a.b` 是现存文件路径，不检查其科学内容。

`audit.json` 的 status：有错误为 `fail`；无错误但存在需要 partial 的情况为 `partial`；其他警告为 `pass_with_warnings`；否则 `pass`。声明一个已公开的 conflict/gap 本身不会让完整产物失败，但它始终保留在 uncertainty。strict 对任何 partial 均退出 2。
