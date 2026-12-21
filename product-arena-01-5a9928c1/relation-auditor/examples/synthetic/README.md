# 合成最小示例：从错误基线到可追溯修订

本目录完全是 synthetic，不是平台正式案例、白板或基础 Agent 对照。五条记录含故意错误，覆盖图注/表号、公式、百分比、范围、带数单位、DOI/URL、文献编号，以及否定、比较、排他、条件、因果、让步、指代和可能性限定。

## 输入

`baseline_records.json`、`final_records.json` 与 `repair_ledger.json` 均为标准 JSON 数组；finalize 生成的 `change_log.json` 也是标准 JSON 数组。

- `baseline_records.json`：故意有错的基线，Agent 已明确标出语义 violated；
- `final_records.json`：Agent 根据原文修订后的当前记录，含 preserved 裁决；
- `glossary.csv`：实际执行的锁定术语和禁用变体；
- `repair_ledger.json`：每段 before/after/source_evidence/rationale 及基线 finding_ids；
- `case.json`：合成 case_id 和含额外 `contract_extension` 的 output_contract；
- `contract_values.json`：Agent 为任务特定合同字段提供的真实示例值。

## 实际复现

以下命令从本目录运行，Python 3 无需第三方包。

### 1. 基线审校（预期退出 1，因为故意存在硬失败）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 ../../scripts/audit_translation.py \
  --records baseline_records.json --glossary glossary.csv \
  --case-id synthetic-relation-auditor-001 \
  --output baseline_qa_report.json
```

实测：21 findings、21 hard failures、0 open reviews。退出 1 是预期结果，不是测试失败。

### 2. 修订版独立审校（预期退出 0）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 ../../scripts/audit_translation.py \
  --records final_records.json --glossary glossary.csv \
  --case-id synthetic-relation-auditor-001 \
  --output final_qa_report.json
```

实测：0 findings、0 hard failures、0 open reviews。

### 3. 最终化（再次审计，预期退出 0）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 ../../scripts/finalize.py \
  --records final_records.json --glossary glossary.csv \
  --baseline-records baseline_records.json \
  --baseline-report baseline_qa_report.json \
  --ledger repair_ledger.json \
  --case-json case.json --contract-values contract_values.json \
  --output-dir finalized
```

实测：fresh audit 0 findings，5 条变化通过校验，status=success。`finalized/qa_report.json` 与独立 `final_qa_report.json` 内容相同。最终 `result.json` 从 `case.json` 取得合成 case_id，保留 output_contract 全部 10 个字段及额外 `contract_extension`，`contract_missing_fields=[]`。生成：

- `finalized/bilingual.md`；
- `finalized/translation_zh.md`；
- `finalized/change_log.json`；
- `finalized/qa_report.json`；
- `finalized/result.json`。

`result.json.comparison` 给出 baseline 21 → final 0、finding_reduction=21、hard_failure_reduction=21，以及全部 resolved IDs 和空 new IDs。该减少量只能解释为这组合成故意错误被清除，不能声称平台增益、效率提升或正式案例效果。

## 回归测试

从 `skill/` 目录运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

当前实测 10 tests，全部 OK。测试包含标准 JSON 数组读取、旧 JSONL 内容兼容（兼容夹具仍使用 `.json` 文件名）、“假的干净旧报告不能掩盖当前硬失败”“未登记 target 改变被拒绝”“动态 output_contract 缺字段为 partial”和“真实 case_id 不可被覆盖”。
