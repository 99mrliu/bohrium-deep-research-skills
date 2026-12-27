# 论断—证据审计报告

- case_id：`synthetic-evidence-ledger-002`
- 状态：**pass**；partial：**false**
- 范围：精确引文、声明行区间、正文出现、数值/单位、派生表达式与强度词机械检查。
- 完整性：实际 Markdown 章节、逐章节论断覆盖、引用登记与参考文献条目、结构化修改记录。
- 限制：quote 存在不等于原文语义蕴含论断；语义支撑、研究设计和因果资格仍须 Agent/人工判断。

## 逐条论断

| Claim ID | 类型 | 强度 | 机械审计 | 错误 | 警告 | 语义蕴含 |
|---|---|---|---|---:|---:|---|
| `C-BACKGROUND` | background | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-METHOD` | direct | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-DIRECT` | direct | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-DERIVED` | derived | descriptive | pass | 0 | 0 | 未由脚本证明 |
| `C-INTERP` | interpretation | associational | pass | 0 | 0 | 未由脚本证明 |
| `C-LIMIT` | interpretation | speculative | pass | 0 | 0 | 未由脚本证明 |

## 问题

- 无机械审计错误或警告。

## Uncertainty / 人工复核

- [conflict; open] Synthetic line 5 records n=12 while line 7 records an unentered notebook value n=11; the conflict remains open and neither value is promoted into the manuscript.
- [semantic_review; open] R1 is fabricated metadata for software testing and must never be cited as a real publication.

## 章节与引用覆盖

- Abstract：`C-DIRECT`、`C-DERIVED`、`C-INTERP`
- Introduction：`C-BACKGROUND`
- Methods：`C-METHOD`
- Results：`C-DIRECT`、`C-DERIVED`、`C-INTERP`
- Discussion：`C-LIMIT`
- Data availability：无绑定论断（按合同可为 0）
- References：无绑定论断（按合同可为 0）
- 引用键：`R1`

## Result contract

- 缺项：无
- 缺项在 result.json 中保留原键并写为 `PENDING`，不得解释为已核实事实。

## 填入后的结果（便于复核）

```json
{
  "case_id": "synthetic-evidence-ledger-002",
  "manuscript_path": "examples/output/manuscript.md",
  "evidence_ledger_path": "examples/output/claims.json",
  "structure_contract_path": "examples/output/structure.json",
  "audit_markdown_path": "examples/output/audit.md",
  "audit_json_path": "examples/output/audit.json",
  "sources": [
    "examples/materials/observations.txt",
    "examples/structure.json"
  ],
  "uncertainty": [
    {
      "id": "U-SAMPLE-SIZE",
      "type": "conflict",
      "description": "Synthetic line 5 records n=12 while line 7 records an unentered notebook value n=11; the conflict remains open and neither value is promoted into the manuscript.",
      "related_claims": [
        "C-METHOD"
      ],
      "status": "open",
      "origin": "ledger"
    },
    {
      "id": "U-CITATION-SYNTHETIC",
      "type": "semantic_review",
      "description": "R1 is fabricated metadata for software testing and must never be cited as a real publication.",
      "related_claims": [
        "C-BACKGROUND"
      ],
      "status": "open",
      "origin": "ledger"
    }
  ],
  "change_records": [
    {
      "change_type": "revision",
      "location": "Results > association",
      "before": "Temperature drives the response.",
      "after": "Higher temperature was associated with higher response in this synthetic observational log; this wording does not assert causation.",
      "reason": "Remove causal wording unsupported by the observational log and state the identification boundary.",
      "claim_ids": [
        "C-INTERP"
      ]
    },
    {
      "change_type": "revision",
      "location": "Methods > recorded measurements",
      "before": "The study included 12 participants.",
      "after": "The two sample-size entries conflict, so no sample size is reported as a settled result.",
      "reason": "Avoid choosing between n=12 and n=11 without adjudication.",
      "claim_ids": [
        "C-METHOD"
      ]
    }
  ],
  "status": "complete",
  "partial": false,
  "_audit": {
    "status": "pass",
    "partial": false,
    "audit_json": "examples/output/audit.json",
    "audit_markdown": "examples/output/audit.md",
    "summary": {
      "claims_total": 6,
      "claims_passed": 6,
      "errors": 0,
      "warnings": 0,
      "missing_result_fields": 0,
      "required_sections": 7,
      "registered_citations": 1,
      "change_records": 2
    },
    "uncertainty": [
      {
        "id": "U-SAMPLE-SIZE",
        "type": "conflict",
        "description": "Synthetic line 5 records n=12 while line 7 records an unentered notebook value n=11; the conflict remains open and neither value is promoted into the manuscript.",
        "related_claims": [
          "C-METHOD"
        ],
        "status": "open",
        "origin": "ledger"
      },
      {
        "id": "U-CITATION-SYNTHETIC",
        "type": "semantic_review",
        "description": "R1 is fabricated metadata for software testing and must never be cited as a real publication.",
        "related_claims": [
          "C-BACKGROUND"
        ],
        "status": "open",
        "origin": "ledger"
      }
    ],
    "semantic_entailment": "not_proven_by_mechanical_audit"
  }
}
```
