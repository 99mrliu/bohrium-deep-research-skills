# 最小合成示例（非官方答案）

本目录所有论文文本、输入记录、裁决和输出都是**合成示例，非官方答案**，也不是正式案例、白板或评分结果。示例只验证证据门控机制。

## 覆盖情形

- `r_convert`：300 K 的 Run A，2.5 h 按 H_TO_MIN_V1 精确改为 150 min；raw value、公式、精度和证据均保留。
- `r_conflict`：Catalyst A 在 300 K/Table 2 为 72%，在 350 K/Figure 4 为 79%；不同上下文不合并、不平均，normalized=null。
- `r_missing`：所引 Run B 句子只报告 yield，duration 在 scoped 范围未报告，normalized=null。
- `r_unknown`：Run C 数字 8 的单位不可辨认，不猜单位，normalized=null，unreported_reason=unknown_unit。

## 实跑命令

从本 Skill 根目录运行（均使用相对路径）：

```bash
python3 scripts/reconcile.py \
  --case examples/input/case.json \
  --task examples/input/task.md \
  --reconciliation examples/work/reconciliation.json \
  --work-dir examples/work \
  --output-dir examples/output \
  --manifest examples/work/input_row_manifest.json
```

预期退出 0，终端汇总为 4 行、0 issues、complete。输出已由此命令真实生成，而非手写成品。

## 自查

```bash
python3 - <<'PY'
import csv, json
from pathlib import Path
out = Path('examples/output')
rows = json.loads((out / 'reconciled_rows.json').read_text(encoding='utf-8'))
result = json.loads((out / 'result.json').read_text(encoding='utf-8'))
validation = json.loads((out / 'validation.json').read_text(encoding='utf-8'))
ledger = [json.loads(x) for x in (out / 'evidence_ledger.jsonl').read_text(encoding='utf-8').splitlines()]
changes = [json.loads(x) for x in (out / 'change_records.jsonl').read_text(encoding='utf-8').splitlines()]
conflicts = json.loads((out / 'conflict_register.json').read_text(encoding='utf-8'))
assert len(rows) == 4 and len(ledger) == 5 and len(changes) == 1
assert rows[0]['normalized_value'] == 150 and rows[0]['include_in_statistics'] is True
assert rows[1]['normalized_value'] is None and rows[1]['unreported_reason'] == 'absent_in_scope'
assert rows[2]['status'] == 'conflict' and rows[2]['normalized_value'] is None
assert len(conflicts) == 1 and conflicts[0]['resolution'] is None
assert rows[3]['raw_value'] == 8 and rows[3]['normalized_value'] is None
assert rows[3]['unreported_reason'] == 'unknown_unit'
assert validation['valid'] is True and validation['issue_count'] == 0
assert result['status'] == 'complete' and result['case_id'] == 'synthetic-evidence-gate-001'
assert all(item['valid'] and item['quote_matched'] for item in ledger)
with (out / 'reconciled_rows.csv').open(encoding='utf-8', newline='') as f:
    assert len(list(csv.DictReader(f))) == 4
print('synthetic assertions: PASS')
PY
```

## 缺失 reconciliation 的诚实 partial

把 `--reconciliation` 指向一个不存在的 JSON 路径，仍用上述其他参数和 manifest。脚本会覆盖本示例输出为 partial，因此若要保留完整示例，应另选一个位于 work/output 的测试目录。实测行为：4 行均 `status=null`、`adjudication=missing_reconciliation`，validation 含 1 个全局缺失和 4 个逐行缺失，共 5 issues，退出 2；不会把运行缺漏冒充文献 unreported。

## 限制

合成文本直接内嵌，所以哈希基准为 provided_text。正式 PDF 需 Agent 用运行环境实际可用的读取/OCR 工具产生精确 text，并对原文件计算 SHA-256；本标准库脚本本身不做 PDF/OCR。quote 存在性、哈希和定位字段可机器验证，科学语义仍需 Agent 阅读，冲突需人工领域复核。
