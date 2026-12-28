---
name: coverage-report-engine
description: 将已有多数据库 merged/candidate 证据转为可复核的覆盖率报告，验证 raw pointer/SHA-256、查询台账的库覆盖、稳定证据深链和筛选理由，并诚实解析输出契约；用于下游报告与 QC，不执行去重、联网检索或科学相关性裁决。
---

# Coverage Report Engine（方向 B，61 分基线的独立优化）

## 边界

本 Skill 接受上游已经给出的记录，不重新判重、不补造论文、不发送网络请求。报告中的覆盖率仅指**输入证据与输入查询台账**，不是全球或实时数据库召回。缺失 provenance、缺库、缺 query 记录、缺纳入/排除理由都会使结果保持 honest partial。

## 运行契约

- 实际输入：`/input/case.json`、`/input/task.md`、merged/candidate JSON 与授权原始快照。
- annotations：`/app/work/annotations.json`；稳定 ID 状态：`/app/work/evidence_ids.json`。
- 最终结果：`/app/output/result.json` 及报告、QC、覆盖与 provenance 审计。
- Python 3 标准库；无安装、凭据或网络。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/coverage_report.py \
  --input /input/case.json --work /app/work --output /app/output
```

## 执行顺序

1. 读取 case 和原材料，立即运行脚本写 partial checkpoint。
2. 按 `active_materials` 选择 active evidence；否则按可识别 records/candidates 数组选择。不得把 baseline/current 静默拼接。
3. 每条 provenance 必须联合检查 path 边界、SHA-256（若给出）、JSON Pointer 和 target 内容。JSON Pointer 转义与数组索引按规范校验；pointer target 的 DOI/title 与记录冲突时失败；scalar target 可与 `expected_value` 按 JSON 类型和值精确核对。
4. 查询台账递归收集 `database/source/source_id`；分别报告记录覆盖和查询覆盖，缺一不可。timeout/quota_exhausted 等失败状态计入 QC error，不算成功查询覆盖。
5. annotations 只能匹配唯一 evidence ID/record key。重复 record key/evidence ID、无匹配、多匹配或非法决定均为 QC error；include/exclude 必须有 screening reason。
6. 复核 `qc.json`、`review_queue.json`、Markdown 和 HTML 深链；不要手修报告。修正输入后重跑。

## 输出

- `records.json`：稳定 E### 风格 ID、fingerprint、决定、理由和原记录。
- `coverage.json`：required/observed/query sources、missing sources、真实决定计数与 scope。
- `provenance_audit.json` / `source_audit.json`：逐指针核验和输入文件 hash。
- `query_audit.json`：输入查询台账；`qc.json`：错误、警告、未映射契约字段。
- `review_queue.json`：pending 项及深链。
- `report.md` / `report.html`：相同数据渲染的可读报告；HTML 转义动态文本。
- `result.json`：case_id、状态、不确定性、change log、全部原 output_contract 字段。

已知别名包括 records/evidence_cards、coverage、review_queue、provenance、sources、query_ledger、qc、report、report_html、status。未知语义保留 unknown，不猜。

## 退出与限制

- `0 complete`：所有契约字段已映射，provenance 无错误，必需库同时出现在记录和 query ledger 中。
- `2 partial`：仍有可交付报告，但存在 QC error、缺库、缺 query、warning 或 unknown 契约字段。
- 空记录、文件不可读、annotation 错绑都不会被伪装成完成。
- 平台预算：64 model requests / 900 秒 / 每响应 16384 tokens。脚本不消耗模型请求。

## 合成示例与测试

`examples/synthetic/` 明确标为合成数据：3 records、include/exclude/pending=1/1/1、4/4 provenance pointers verified、三库 query coverage 完整、exit 0。两个独立 work/output 的重复运行逐字节一致。

```bash
python3 scripts/coverage_report.py --input examples/synthetic/input \
  --work examples/synthetic/work --output examples/synthetic/output
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

16 项回归覆盖 hash mismatch、pointer 语法/内容冲突、JSON 类型敏感 expected_value、重复键 QC、缺 query、缺库、查询失败、稳定 ID 重排、annotation 错绑、HTML 转义、未知契约与确定性。失败复现见 `FAILURE_REPRODUCTION.md`。
