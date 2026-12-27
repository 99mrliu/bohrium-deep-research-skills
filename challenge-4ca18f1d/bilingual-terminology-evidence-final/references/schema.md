# curation.json 与输出字段

## 输入中的来源

`sources.json` 可以是数组，也可以是 `{"sources": [...]}`。每个来源至少使用：

- `source_id`：稳定来源 ID；
- `title`、`doi` 或其他真实标识、`url`、`version`；
- `card`：相对于 input 目录的 UTF-8 来源卡路径，也可直接用 `text` 提供已落盘短摘录；
- `reading_status`：`read`、`partially_read`、`missing`、`unread`、`access_failed` 或 `concept_mismatch`；
- `reading_scope`：实际阅读章节或摘要范围；
- `sha256`：本地来源卡哈希；`material_type` 与权利说明按任务要求填写。

同一作品的次要入口设置 `canonical_source_id`，证据只引用规范来源。

## 工作文件

`/app/work/curation.json` 是 Agent 的原始语义输出，至少含：

```json
{
  "schema_version": "term-evidence-curation/1.1",
  "case_id": "与 input.json 一致",
  "terms": [],
  "pending": [],
  "evidence": [],
  "relations": [],
  "changes": [],
  "contract": {},
  "incomplete": false,
  "partial_notes": "",
  "execution": {
    "network": "offline",
    "semantic_review": "agent",
    "external_search_performed": false
  }
}
```

正式 `terms` 每项必须含：`term_id`、`zh`、`en`、`subfield`、`definition`、`usage_boundary`、`aliases`、`evidence_ids`、`status="collected"`。可另加 `review_status`，但不得把 collected 解释为评审通过。

`evidence` 每项必须含：`evidence_id`、`term_id`、`source_id`、`quote`、`locator`、`quote_span`、`reading_scope`。`quote_span` 是从 1 开始的 `{"start_line": 8, "end_line": 8}`，引文必须同时出现在整张来源卡和该行范围。证据必须回指一个术语，术语也必须引用这些证据 ID。多术语共享证据时用 `term_ids` 数组。

`relations` 每项含 `relation_id`、`source_term_id`、`target_term_id`、`relation_type`、`rationale`、`evidence_ids`。类型包括 `broader`、`narrower`、`type_of`、`synonym`、`related`、`method_for`、`depends_on`、`used_to_calculate`、`characterizes`、`contrasts_with`、`excludes`。两端必须是正式术语，关系必须有已通过门禁的证据；`synonym` 会被拒绝，因为同义表达应先合并。`broader`/`narrower`/`type_of` 构成的无向层级不得有环。关系输出在 `terms.json` 顶层，不复制到每个术语。

`pending` 每项至少含 `candidate_id`、中英文（未知可空）、`reason`、`missing_evidence`、`status="pending"`；维护场景用 `related_term_id` 连接旧条目。

`changes` 每项至少含 `change_id`、`term_id`、`action`、`subject_ids`、`before`、`after`、`reason`、`evidence_ids`。`subject_ids` 是本次变更影响的术语或来源 ID 全集，用于逐目标闭环。新增条目的 before 为 null；合并必须另含 `lineage={"merged_from":[...],"target":"..."}`，并保留旧条目的全部中英文词形。维护场景的 before 是冻结旧表字段的精确子集，after 中与正式术语同名的字段必须与最终术语精确一致。请求的每个 target_id 都必须出现在对应 change 的 subject_ids 中。validation 记录请求、目标、旧条目和旧证据四类闭环状态。

维护输入可把冻结旧证据嵌入 `existing-library.json` 的 `old_evidence`，并将 `old_evidence_path` 写为 `existing-library.json#old_evidence`。脚本核验旧证据的原文行范围，并通过 `evidence.json` 的 `baseline_evidence` 原样输出；该核验不证明旧表的中英对应或定义正确。

## result.json

`case_id` 与输入完全一致，`status` 为 `complete` 或 `partial`；输入的 `output_contract` 每个键都必须出现在顶层。已知产物键可由 `curation.contract` 填为文件名；不确定的额外字段保留 null/空值并在 `uncertainties` 或 `partial_notes` 说明。

标准输出 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json` 均为带 `case_id` 和对应数组的对象；`run-log.json` 记录实际工具、网络和未完成部分；`validation.json` 保留降级前的错误、关系计数与维护闭环，避免最终“全通过”掩盖原始问题。
