# 多源文献身份与字段证据审计报告

- case_id：`SYNTHETIC-MALFORMED-RECOVERY-001`
- 状态：**partial**
- 输入观察：1；合并记录：1；身份候选对：0
- 有向 reference assertions：0；unresolved targets：0（见 `reference_graph.json`；不代表已验证真实引用）。
- 范围：仅处理组织方提供的离线快照；未发送实时请求，不声明数据库实时覆盖、召回率、全球新颖性或最新发表。
- 来源真实性：SHA-256 固定本地原始字节，adapter 解析验证结构；上游服务器身份仍为组织方声明，未被伪装成密码学认证。
- 字段 `selected_value` 只是稳定展示值，不是已裁决事实；规范证据为 alternatives、raw_values 和 origins。

## 来源与查询台账

| source_id | adapter | 状态 | observations | sha256 | source_path |
|---|---|---:|---:|---|---|
| synthetic_valid_observations | observations | recognized | 1 | `ecc4ab6adde34cd1e0a7fcf10e8f06439d40053f871a881bbc3d4fc618c5ca6a` | `snapshots/valid.json` |
| synthetic_broken_crossref | crossref | failed | 0 | `927063ca86b90a31b75c41448bd2236a3e0b59e4da07de8a0302eaab92a1efde` | `snapshots/broken.json` |

## 合并记录

### rec_9ed31420a7ee6ba62b22 — Synthetic Recovered Observation

- DOI：['10.9999/synthetic.recovered']；PMID：unknown
- 来源：synthetic_valid_observations
- observations：obs_fcc7d859543dff20833d
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`77842071ee1244159ada438673a7a56d07edcce52c997190b431b0776ff1677f`

## 冲突与 review queue

无记录的冲突或开放身份复核项。

## 失败与不确定性

- `malformed_source_record`：snapshots/broken.json: Expecting ',' delimiter: line 7 column 1 (char 122)

## 增量导入

```json
{
  "deleted": [],
  "deletion_policy": "Absence is reported as not_observed_in_current_input; no deletion is inferred or fabricated.",
  "records": {
    "added": [],
    "changed": [
      "rec_9ed31420a7ee6ba62b22"
    ],
    "not_observed_in_current_input": [],
    "unchanged": []
  },
  "sources": {
    "added": [],
    "changed": [],
    "not_observed_in_current_input": [],
    "unchanged": [
      "synthetic_broken_crossref",
      "synthetic_valid_observations"
    ]
  }
}
```

缺失的历史记录仅标为 `not_observed_in_current_input`，不推断删除。

## 复核入口

1. 在 `records.json` 选择 record_id，沿 observation_ids 找到 `evidence_observations.jsonl`。
2. 用 source_path、sha256、record_pointer 和字段 field_pointer 核对原始快照。
3. 在 `query_ledger.json` 核对 query/request context；在 `candidates.json` 核对身份决策。
4. 对 `review_queue.json` 的开放项人工裁决；工具不会把版本疑义或矛盾标识符强行合并。
5. 在 `reference_graph.json` 沿有向 assertion edge 核对 target identifier、record content hash 或 unresolved 原因；这些边不证明真实引用状态。
