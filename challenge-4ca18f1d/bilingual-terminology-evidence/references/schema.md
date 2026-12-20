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
  "schema_version": "term-evidence-curation/1.0",
  "case_id": "与 input.json 一致",
  "terms": [],
  "pending": [],
  "evidence": [],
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

`evidence` 每项必须含：`evidence_id`、`term_id`、`source_id`、`quote`、`locator`、`reading_scope`。证据必须回指一个术语，术语也必须引用这些证据 ID。多术语共享证据时可改用 `term_ids` 数组。

`pending` 每项至少含 `candidate_id`、中英文（未知可空）、`reason`、`missing_evidence`、`status="pending"`；维护场景用 `related_term_id` 连接旧条目。

`changes` 每项至少含 `change_id`、`term_id`、`action`、`before`、`after`、`reason`、`evidence_ids`。新增条目的 before 为 null；合并在 reason 中明确 merged_from 与 target。维护输入的每个 `request_id` 至少由一条 change 覆盖，validation 记录 expected/covered/missing/extra；无变化核验也必须有 before/after，不得省略请求。

## result.json

`case_id` 与输入完全一致，`status` 为 `complete` 或 `partial`；输入的 `output_contract` 每个键都必须出现在顶层。已知产物键可由 `curation.contract` 填为文件名；不确定的额外字段保留 null/空值并在 `uncertainties` 或 `partial_notes` 说明。

标准输出 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json` 均为带 `case_id` 和对应数组的对象；`run-log.json` 记录实际工具、网络和未完成部分；`validation.json` 保留降级前的错误，避免最终“全通过”掩盖原始问题。
