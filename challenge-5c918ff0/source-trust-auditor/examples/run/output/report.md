# 多源文献身份与字段证据审计报告

- case_id：`SYNTHETIC-SOURCE-TRUST-001`
- 状态：**partial**
- 输入观察：8；合并记录：6；身份候选对：5
- 有向 reference assertions：4；unresolved targets：1（见 `reference_graph.json`；不代表已验证真实引用）。
- 范围：仅处理组织方提供的离线快照；未发送实时请求，不声明数据库实时覆盖、召回率、全球新颖性或最新发表。
- 来源真实性：SHA-256 固定本地原始字节，adapter 解析验证结构；上游服务器身份仍为组织方声明，未被伪装成密码学认证。
- 字段 `selected_value` 只是稳定展示值，不是已裁决事实；规范证据为 alternatives、raw_values 和 origins。

## 来源与查询台账

| source_id | adapter | 状态 | observations | sha256 | source_path |
|---|---|---:|---:|---|---|
| synthetic_crossref | crossref | recognized | 4 | `750536423dc8b3ba830a63a46a2ff0ee7d3529922aeae33ae13440dc0d6d429e` | `snapshots/crossref.json` |
| synthetic_europepmc | europepmc | recognized | 3 | `5f143f464bab5f68e99578aef35624be66cdbefb9f2ca88a2ec668520ce70217` | `snapshots/europepmc.json` |
| synthetic_publisher | publisher | recognized | 1 | `4c73f1c43e8d690e320e4b33834187a1352a8a71a9d29612342a6111db803862` | `snapshots/publisher.html` |

## 合并记录

### rec_0232907dcfb981de3fcf — Synthetic Version Ambiguity Study

- DOI：unknown；PMID：['90000003']
- 来源：synthetic_europepmc
- observations：obs_398e7d688a0b4c6f8c20
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`623758e36436638b45c90dd429ea2c680ffbcf9092e21b089a76c0fbfc7b6f71`

### rec_34b099945518e1f2e088 — Synthetic Evidence Graph Study: A Worked Example

- DOI：['10.9999/synthetic.alpha']；PMID：['90000001']
- 来源：synthetic_crossref, synthetic_europepmc, synthetic_publisher
- observations：obs_3a43f5266698933a335d, obs_6b080c3fc76a4151d405, obs_ea5bd022114b24fc4b83
- citation counts：2 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`87348c5989bc9201b15720789bcee52eb7672c7f123001d277e604584f69b26b`

### rec_92ed9c3c6d149afc3eb5 — Source Only Synthetic Note

- DOI：['10.9999/synthetic.beta']；PMID：unknown
- 来源：synthetic_crossref
- observations：obs_cf10ec4886279822e7fe
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`354d3881050f3276ce8c178114dc7fd707d38349c8ff9a367e4b74a3df131a5d`

### rec_b71efebab774b9823031 — Synthetic Identifier Conflict Study

- DOI：['10.9999/synthetic.delta']；PMID：unknown
- 来源：synthetic_crossref
- observations：obs_b7199a512d4f92cb6944
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`2a2b9dda74f056c0aa902a6750087a833a5fbd6f4f79919678796a456d7ef4b5`

### rec_34d54b285d109cac6040 — Synthetic Identifier Conflict Study

- DOI：['10.9999/synthetic.delta.other']；PMID：['90000004']
- 来源：synthetic_europepmc
- observations：obs_6bc730e58e0b002df9ef
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`not_retracted_reported_by_all_asserting_sources`（unknown 不是 false）。
- content_hash：`87397f6473d4be445228aab960704d73e3c828c980b975b9d9f560169a63db9c`

### rec_83b46298b05de0ac2b87 — Synthetic Version Ambiguity Study

- DOI：['10.9999/synthetic.gamma']；PMID：unknown
- 来源：synthetic_crossref
- observations：obs_0752072c655e1c0baae2
- citation counts：0 条按来源保留的观察；不跨源求和或取最大。
- retraction_status：`unknown`（unknown 不是 false）。
- content_hash：`eff34f9d5c91ba7ddfc92eab978d746b83b45e4ef77b4ddf6f9ce36017641f5d`

## 冲突与 review queue

- `conf_b0bc873a440da1eb99db`：identifier_conflict；处理：not_auto_merged。
- `conf_466fbff31c7839a72079`：field_value_conflict；处理：display_value_selected_all_alternatives_retained。
- `conf_2aa61fd8f26d9839a427`：formatting_variant；处理：display_value_selected_all_alternatives_retained。
- `conf_07c56ffc90cf5e63b54f`：formatting_variant；处理：display_value_selected_all_alternatives_retained。
- `rev_8980218b3a23718d71c7`：version_ambiguity；Preprint/journal version ambiguity requires review; no automatic merge.；状态：open。
- `rev_4de358c9fbd3ac93ecf8`：identifier_conflict；Contradictory DOI/PMID values prohibit automatic merging.；状态：open。

## 失败与不确定性

没有解析或契约错误；仍受输入快照范围限制。

## 增量导入

```json
{
  "deleted": [],
  "deletion_policy": "Absence is reported as not_observed_in_current_input; no deletion is inferred or fabricated.",
  "records": {
    "added": [],
    "changed": [],
    "not_observed_in_current_input": [],
    "unchanged": [
      "rec_0232907dcfb981de3fcf",
      "rec_34b099945518e1f2e088",
      "rec_34d54b285d109cac6040",
      "rec_83b46298b05de0ac2b87",
      "rec_92ed9c3c6d149afc3eb5",
      "rec_b71efebab774b9823031"
    ]
  },
  "sources": {
    "added": [],
    "changed": [],
    "not_observed_in_current_input": [],
    "unchanged": [
      "synthetic_crossref",
      "synthetic_europepmc",
      "synthetic_publisher"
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
