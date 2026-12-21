# relation-auditor 数据与输出格式

所有提交资源均为 UTF-8 文本。records、repair ledger 和 change_log 均使用标准 JSON 数组，数组元素为完整 JSON object；不使用逐行 JSON 作为交付格式。脚本接受 UTF-8 BOM，但建议无 BOM。为兼容历史工作文件，records 和 repair ledger 的读取函数也接受旧 JSONL（每行一个 object），但新生成文件与交付一律为 `.json` 数组。Python 3 标准库即可运行。

## 1. 双语 records JSON 数组

数组中的每条 object 必填：

| 字段 | 类型 | 约束 |
|---|---|---|
| `segment_id` | string | 非空、文件内唯一；跨修订保持稳定 |
| `source` | string | 非空原文；审校不得改变它 |
| `target` | string | 当前完整译文；未完成可空字符串，但会产生硬失败 |
| `locator` | string/object/array | 非空且非纯数字；建议页码+章节/段落/图表/公式定位 |
| `rationale` | string | 当前译法或状态依据，不能为空 |
| `status` | string | 如 `draft`、`revised`、`final`、`needs_review`；`untranslated/missing/failed/not_started` 是硬失败 |

可选 `semantic_reviews` 是数组。允许保留其他任务字段，渲染器不会用它们替代必需字段。示例：

```json
[
  {"segment_id":"p2-s1","source":"It may not improve under anoxic conditions.","target":"在缺氧条件下，它可能不会改善。","locator":{"page":2,"paragraph":1},"rationale":"保留条件、指代、可能性和否定。","status":"revised","semantic_reviews":[]}
]
```

此短例仅展示结构；空数组遇到语义线索会得到待裁决项，不是通过示例。

### locator 建议

- 正文：`{"page":4,"section":"2.1","paragraph":3}`；
- 图注：`{"page":5,"figure":"Figure 2","caption":true}`；
- 表格：`{"page":6,"table":"Table 1","row":"header"}`；
- 公式：`{"page":6,"equation":"(3)"}`；
- PDF 抽取/OCR 不确定时加 `region`、`extraction` 等实际信息，但不要伪造坐标。

本格式假定 source/target 已有对应关系；它不是跨栏分段或自动对齐格式。

## 2. 术语表 CSV

表头必须包含 `source,target`，可选 `case_sensitive,forbidden_variants,note`：

```csv
source,target,case_sensitive,forbidden_variants,note
calibrated flux,校准通量,false,校准流量|标准通量,按任务术语表锁定
p53,p53,true,,保留大小写
```

- `case_sensitive` 接受 `true/false`、`yes/no`、`1/0`，空值等同 false。
- `forbidden_variants` 用竖线分隔多个字面值；含逗号的字段按 CSV 规则加双引号。
- 同一源术语的大小写归一键不得对应冲突译名。
- 源段含 source 时才适用：缺 required target 或出现 forbidden variant 都是硬失败。
- 这是字面值出现约束，不自动理解词形变化，也不自动替换。出现多次源术语而译文只出现一次译名可能仍需 Agent 检查。

## 3. semantic_reviews

每条：

```json
{
  "relation_type": "negation",
  "direction": "source_to_target",
  "verdict": "preserved",
  "source_evidence": "did not improve",
  "target_evidence": "并未改善",
  "reviewer": "Agent",
  "rationale": "“并未”保留主句否定，且修饰同一动作。"
}
```

约束：

- relation_type：`negation, comparison, exclusion, qualification, condition, causal, concession, coreference`。
- direction 可省略，默认 `source_to_target`；目标新增关系用 `target_to_source`。
- verdict 为 `preserved/violated/uncertain`。`preserved` 不生成 finding，但 judgment 本身及理由保留在报告；`violated` 是语义硬失败；`uncertain` 是 open review。
- 两个 evidence 必须分别为**当前** source/target 的非空精确子串；不得复制旧版译文证据。
- 每个 segment 的 relation_type+direction 最多一条，需概括该关系在本段的整体判断；若同段多个独立关系结论不同，应在记录上游保持合理粒度，不能隐藏其中一项。
- reviewer 必须字面为 `Agent`。这是可审计的 Agent 判断，不是人工认证；交付仍需提示人工复核。

## 4. repair ledger JSON 数组

数组中的每条 object 表示一个 segment 的一次完整前后快照：

| 字段 | 约束 |
|---|---|
| `segment_id` | 同时存在于 baseline 和 final；每条 ledger 内唯一 |
| `locator` | 与 final record locator 完全相等 |
| `source_evidence` | 当前 source 的非空精确子串，可为整段原文 |
| `before` | 与 baseline target 完全一致 |
| `after` | 与 final target 完全一致且不同于 before |
| `rationale` | Agent 非空说明：依据原文何处、为何这样改 |
| `reviewer` | 必须为 `Agent` |
| `status` | 必须为 `applied` |
| `finding_ids` | 可选字符串数组；提供 baseline-report 时每个 ID 必须存在 |

校验还要求：ledger 存在时必须提供 baseline-records；baseline/final segment 集合相同、source 不变；所有实际 target 变化都有台账，未登录变化直接退出 2。输出 `change_log.json` 增加稳定 `change_id`；它是标准 JSON 数组，无修订时为 `[]`。

该格式不接收“把全篇 A 改成 B”的替换指令，也没有自动修复入口。格式合法不代表科学理由正确，必须人工/Agent 阅读原文。

## 5. qa_report.json

顶层主要字段：

- `schema_version`、`algorithm_version`、`skill`、`case_id`；
- `status`：`fail`（硬失败）、`review_required`（仅待复核）或 `pass`；
- `records_total`、`findings`、`semantic_judgments`；
- `summary.findings_total/hard_failures/errors/warnings/manual_review_open/by_category`；
- `glossary.entries/applicable_segment_terms`；
- `scope_note`：明确线索检查不证明语义等价。

每个 finding 必有：

```text
finding_id, segment_id, category, rule_id, severity, hard_failure,
review_required, source_evidence, target_evidence, locator, message
```

常见 category：`hard_anchor`、`glossary`、`semantic_review`、`semantic_fidelity`、`completeness`。details 可含锚点规范值、出现次数、关系类型等。finding_id 由算法版本、segment、规则、排序键和双方证据 SHA-256 派生；相同输入稳定，证据或记录改变时相应改变。

## 6. finalize 输出与退出码

输出目录包含 `qa_report.json,bilingual.md,translation_zh.md,change_log.json,result.json`。不会修改传入 records。

- audit：0 = 无硬失败（仍可能 review_required），1 = 有硬失败，2 = 输入错误。
- finalize：0 = `status:success`，1 = `status:partial`，2 = 记录、合同或台账校验失败。

result 的 `comparison` 只有提供 baseline-report 才生成，scope 固定声明不是平台 benchmark。未解决硬失败、open review、动态合同缺失都会让 finalize 返回 partial。

## 7. 动态 output_contract 值

`--contract-values` 指向一个 JSON object，例如：

```json
{
  "answer": "已完成指定范围的完整翻译，证据见双语文件。",
  "task_specific_fields": {"not_reported": []}
}
```

实际键完全由当前 `/input/case.json` 决定。不要用此示例键替代真实合同。自动产物和常见别名可复用；未知字段必须由 Agent 填真实值。缺失字段会以 null 出现在 result，同时进入 `contract_missing_fields` 并产生 partial。
