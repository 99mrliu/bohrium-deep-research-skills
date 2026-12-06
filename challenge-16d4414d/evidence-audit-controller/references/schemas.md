# JSON 接口与质量门 schema

所有文件为 UTF-8 JSON/JSONL。下面是字段契约，不是正式审查答案。尖括号占位符必须替换为实际材料内容。

## passages.jsonl

每行：

```json
{
  "passage_id": "p-稳定标识",
  "source": "相对输入路径.pdf",
  "section": "methods",
  "page": 3,
  "sequence": 4,
  "text": "从此 passage 复制原文",
  "char_count": 123
}
```

文本文件的 `page=null`。`quote/context.text/evidence_spans[].quote/revision.target_quote` 必须与指定 passage 的 `text` 直接子串匹配；脚本不做空白归一化，以避免把近似文本当原文。

## candidates.json（合并裁决方式）

顶层可为数组，或 `{ "candidates": [...] }`。完整 confirmed 骨架：

```json
{
  "candidates": [
    {
      "candidate_id": "C001",
      "root_cause_id": "kebab-case-root-cause",
      "facet": "reasoning_chain",
      "coverage_facets": ["reasoning_chain", "cross_section"],
      "type": "unsupported_generalization",
      "allegation": "<至少 12 字的具体指控机制>",
      "quote": "<从 passage 复制的被指控原句>",
      "passage_id": "<实际 passage_id>",
      "author_role": "author",
      "context": {
        "passage_id": "<必须与主张 passage_id 相同>",
        "text": "<同一 passage 中包含 quote 的完整相关上下文>",
        "scope_note": "<上下文、限定与言语行为范围>"
      },
      "evidence_spans": [
        {
          "passage_id": "<实际 passage_id>",
          "quote": "<指控原句>",
          "role": "accusation",
          "author_role": "author",
          "relevance": "<此 span 如何支持指控>"
        },
        {
          "passage_id": "<实际 passage_id>",
          "quote": "<支撑或比较证据>",
          "role": "comparison",
          "author_role": "author",
          "relevance": "<为何能检验主张强度/一致性>"
        }
      ],
      "innocent_reading": "<最强且符合全文的无辜解释>",
      "counterevidence_check": {
        "searched": true,
        "passage_ids": ["<实际检查过的 passage_id>"],
        "summary": "<找到/未找到何反证，如何影响裁决>"
      },
      "verdict": "confirmed",
      "verdict_reason": "<明确裁决理由>",
      "alternative_rejection_basis": "<至少 20 字，引用具体文本说明替代解释为何不成立>",
      "severity": {
        "main_conclusion_impact": "high",
        "reproducibility_impact": "moderate",
        "fixability": "localized",
        "rationale": "<三因素依据>"
      },
      "revision": {
        "target_passage_id": "<实际 passage_id>",
        "target_quote": "<目标 passage 中的原句>",
        "action": "downgrade",
        "replacement_text": "<完整可替换文本>",
        "completion_test": "<可观察的验收条件>"
      }
    }
  ]
}
```

### 枚举与条件字段

- `facet`：`fact_check/citation_support/method_design/statistical_reporting/reasoning_chain/academic_norms/cross_section`。
- `author_role`：`author/cited/hypothesis/control/limitation`。confirmed 只接受 `author`。
- `evidence_spans[].role`：`accusation/support/comparison/context/counterevidence`。confirmed 至少含 `accusation` 加 `support/comparison` 之一。
- `verdict`：`confirmed/rejected/pending`。
- `severity.main_conclusion_impact` 与 `reproducibility_impact`：`none/low/moderate/high`。
- `severity.fixability`：`localized/moderate/structural`。
- `revision.action`：`replace/add/downgrade/remove/request_evidence`。

Revision 条件：

| action | 必需内容 |
| --- | --- |
| `replace/add/downgrade` | 非空 `replacement_text`、非空 `completion_test` |
| `remove` | 显式 `"replacement_text": ""`、非空 `completion_test` |
| `request_evidence` | 非空 `required_evidence`、非空 `completion_test`；不需 replacement_text |

Rejected 骨架仍需 quote/context/evidence/innocent_reading/counterevidence_check，且 `verdict_reason` 至少 20 字，具体说明为何排除指控；不需 severity/revision。

Pending 骨架仍需双方论证与反证检查，并增加：

```json
{
  "verdict": "pending",
  "verdict_reason": "<为何无法可靠区分无辜解释与缺陷>",
  "pending_requirements": ["<需要的全文/图表/章节或下一项具体检查>"]
}
```

科学材料不足的 pending 不需 severity/revision。若 confirmed 因质量错误被自动降为 pending，脚本会添加质量修复要求。

## candidates + adjudications 分离方式

也可把基本指控放 candidates.json，把下列字段按 candidate_id 放 adjudications.json：

```json
{
  "adjudications": [
    {
      "candidate_id": "C001",
      "innocent_reading": "<最强无辜解释>",
      "counterevidence_check": {"searched": true, "passage_ids": [], "summary": "<检查记录>"},
      "verdict": "rejected",
      "verdict_reason": "<具体驳回理由>"
    }
  ]
}
```

裁决文件字段覆盖同 ID 候选字段。运行：

```bash
python3 /skills/weekly-skill/scripts/adjudicate.py \
  --work /app/work \
  --candidates /app/work/candidates.json \
  --adjudications /app/work/adjudications.json \
  --coverage /app/work/coverage.json
```

## coverage.json

```json
{
  "summary": "<整体覆盖与主要限制>",
  "document_review": {
    "status": "pass",
    "note": "<分段通读记录>",
    "read_passage_ids": ["<必须覆盖 passages.jsonl 的全部 ID>"]
  },
  "coverage": {
    "fact_check": {"status": "pass", "note": "<实际检查>", "passage_ids": ["p-..."], "candidate_ids": []},
    "citation_support": {"status": "pending", "note": "<缺何全文>", "passage_ids": ["p-..."], "candidate_ids": ["C002"]},
    "method_design": {"status": "issues", "note": "< confirmed 根因>", "passage_ids": ["p-..."], "candidate_ids": ["C001"]},
    "statistical_reporting": {"status": "pass", "note": "<实际检查>", "passage_ids": ["p-..."], "candidate_ids": []},
    "reasoning_chain": {"status": "issues", "note": "< confirmed 根因>", "passage_ids": ["p-..."], "candidate_ids": ["C001"]},
    "academic_norms": {"status": "pass", "note": "<实际检查>", "passage_ids": ["p-..."], "candidate_ids": []},
    "cross_section": {"status": "issues", "note": "<跨章节对照>", "passage_ids": ["p-...", "p-..."], "candidate_ids": ["C001"]}
  }
}
```

`document_review` 只取 `pass/pending/not_checked`。七个分面只取 `pass/issues/pending/not_checked`。有 confirmed 的相关分面必须 `issues`；只有 pending 的相关分面必须 `pending`；`cross_section` 的 pass/issues 至少涉及两个 section 或 source。

## gate_summary.json 与常见错误码

| 错误码 | 含义与修复 |
| --- | --- |
| `claim_quote_mismatch` | 从指定 passage 重新复制 quote。 |
| `context_omits_claim_quote/context_text_not_in_passage` | 使用同 passage 的真实完整上下文。 |
| `missing_innocent_reading` | 补最强无辜解释，而非重复指控。 |
| `missing_counterevidence_check` | 实际查找并记录反证。 |
| `non_author_role_cannot_confirm_author_defect` | 改判 rejected/pending，或定位真正作者主张。 |
| `confirmed_needs_accusation_and_support_or_comparison` | 加另一证据角色与具体 relevance。 |
| `missing_specific_alternative_rejection_basis` | 用实际文本排除替代解释。 |
| `revision_target_quote_mismatch` | 修订目标必须真实存在。 |
| `missing_replacement_text/required_evidence/completion_test` | 把建议编译成可执行动作。 |
| `document_review:pass_requires_every_passage` | 读完所有 passages 或改 pending。 |
| `*:confirmed_findings_require_issues` | 覆盖状态与裁决保持一致。 |

同根因重复 confirmed 不报错：按 candidate_id 排序保留第一条，其余自动 rejected 并记录 `duplicate_of`。

## result.json

默认顶层字段：

```text
case_id, status, review_report, findings, sources, uncertainty, change_log
```

并保留原 output_contract 的其他字段。附加审计字段包括 `coverage/document_review/rejected_candidates/pending_candidates/quality_gate/null_reasons/generated_at`。

正式 finding：

```text
id, root_cause_id, facet, coverage_facets,
location{source,section,page,passage_id}, quote, type,
severity{level,main_conclusion_impact,reproducibility_impact,fixability,rationale},
rationale,
basis{allegation,author_role,context,evidence_spans,innocent_reading,
      counterevidence_check,alternative_rejection_basis,adjudication},
revision{target_passage_id,target_quote,action,replacement_text 或 required_evidence,completion_test}
```

`review_report` 同时以完整 Markdown 字符串存入 JSON，并写为 `/app/output/review_report.md`。`audit_trail.json` 保存全部候选（含 rejected/pending）、质量检查、抽取状态、覆盖和变更记录。
