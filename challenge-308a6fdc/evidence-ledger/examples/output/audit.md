# 论断—证据审计报告

- case_id：`synthetic-evidence-ledger-001`
- 状态：**pass**；partial：**false**
- 范围：精确引文、声明行区间、正文出现、数值/单位、派生表达式与强度词机械检查。
- 限制：quote 存在不等于原文语义蕴含论断；语义支撑、研究设计和因果资格仍须 Agent/人工判断。

## 逐条论断

| Claim ID | 类型 | 强度 | 机械审计 | 错误 | 警告 | 语义蕴含 |
|---|---|---|---|---:|---:|---|
| `C-DIRECT` | direct | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-DERIVED` | derived | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-INTERP` | interpretation | associational | pass | 0 | 0 | 未由脚本证明 |

## 问题

- 无机械审计错误或警告。

## Uncertainty / 人工复核

- [conflict; open] 合成材料第5行记录 n=12，第7行记录未录入笔记本的 n=11；样本量冲突未解决，正文不采用任一样本量。

## Result contract

- 缺项：无
- 缺项在 result.json 中保留原键并写为 `PENDING`，不得解释为已核实事实。

## 填入后的结果（便于复核）

```json
{
  "case_id": "synthetic-evidence-ledger-001",
  "manuscript_path": "examples/output/manuscript.md",
  "evidence_ledger_path": "examples/output/claims.json",
  "audit_markdown_path": "examples/output/audit.md",
  "audit_json_path": "examples/output/audit.json",
  "sources": [
    "examples/materials/observations.txt"
  ],
  "uncertainty": [
    {
      "id": "U-SAMPLE-SIZE",
      "type": "conflict",
      "description": "合成材料第5行记录 n=12，第7行记录未录入笔记本的 n=11；样本量冲突未解决，正文不采用任一样本量。",
      "related_claims": [],
      "status": "open",
      "origin": "ledger"
    }
  ],
  "change_records": [
    "合成示例：审计未改写稿件，仅复制可编辑稿件到输出目录并生成审计产物。"
  ],
  "status": "complete",
  "partial": false,
  "_audit": {
    "status": "pass",
    "partial": false,
    "audit_json": "examples/output/audit.json",
    "audit_markdown": "examples/output/audit.md",
    "summary": {
      "claims_total": 3,
      "claims_passed": 3,
      "errors": 0,
      "warnings": 0,
      "missing_result_fields": 0
    },
    "uncertainty": [
      {
        "id": "U-SAMPLE-SIZE",
        "type": "conflict",
        "description": "合成材料第5行记录 n=12，第7行记录未录入笔记本的 n=11；样本量冲突未解决，正文不采用任一样本量。",
        "related_claims": [],
        "status": "open",
        "origin": "ledger"
      }
    ],
    "semantic_entailment": "not_proven_by_mechanical_audit"
  }
}
```
