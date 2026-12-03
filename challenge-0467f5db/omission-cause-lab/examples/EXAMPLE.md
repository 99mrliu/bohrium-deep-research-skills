# 合成示例：从 baseline 到本地修复验收

**合成示例，非正式案例结果。** 本目录所有题名均含 Synthetic；DOI 使用保留的合成样式，不指向正式论文。这里展示脚本真实运行产物，不是组织方正式案例、远程数据库状态或白皮书答案。

## 输入与运行

输入：`examples/input/case.json`。它有 8 条显式参考记录、8 个 baseline queries、3 个有界 organizer-local source snapshots（共 22 条本地记录）。

```bash
python3 skill/scripts/counterfactual_audit.py \
  --input skill/examples/input \
  --work skill/examples/run/work \
  --output skill/examples/run/output
```

该命令真实退出码为 `0`，`result.json` 实测为 `status="complete"`、`exit_code=0`。运行时在材料提取与计算前先写 `partial/2` 占位，随后以完整结果覆盖；只有未捕获运行异常才写 `fatal/3`。实际输出位于：

- `examples/run/output/result.json`
- `examples/run/output/coverage_report.md`
- `examples/run/output/omission_attributions.jsonl`
- `examples/run/output/repair_trials.jsonl`
- `examples/run/output/repair_evaluation.json`
- `examples/run/output/query_evidence.csv`
- `examples/run/work/input_snapshot_manifest.json`

## 实测覆盖

| 阶段 | Covered / 显式分母 | Coverage | Omissions |
|---|---:|---:|---:|
| Baseline，严格身份 | 1 / 8 | 0.125（12.5%） | 7 |
| Organizer-local 修复验收后 | 7 / 8 | 0.875（87.5%） | 1 |

共执行 21 个 trials，16 个 accepted、5 个 rejected；accepted 对应 6 个唯一 baseline omissions。重复命中保留审计轨迹但不增加额外覆盖。R04 没有出现在任何本地快照中，因此精确标识符和精确标题探针均 rejected/inconclusive，残余遗漏为 `R04`。

## 实测归因类别

脚本对 7 条 omissions × 8 条 queries 生成 56 条 `query_evidence.csv` 行。下表列出**针对该记录设计的查询行**，而不是暗示其他查询行不存在：

| Reference / query | 查询级归因 | 强度与关键证据 | 本地修复结果 |
|---|---|---|---|
| R01 / Q01 | `time_window` | observed：2018-06-15 在 2020-01-01 至 2023-12-31 之外 | expanded_time_window accepted；严格本地身份匹配 CR01/EP01/PB01 |
| R02 / Q02 | `field_scope` | inferred：`title:"gamma oscillation"` 未匹配 title，但短语在 abstract | expanded_fields accepted，验证字段确实扩展而非只改文字 |
| R03 / Q03 | `terminology` | inferred：来源本地存在、时间合格，`neural entrainment` 在三个文本字段均无匹配 | 精确标识符 accepted；不匹配的术语扩展探针有 rejected/falsified 示例 |
| R04 / Q04 | `source_absent` | inferred：Publisher 有界快照存在但无 R04；不是远程未收录声明 | 精确标识符/标题 rejected 且 inconclusive，保留 residual |
| R05 / Q05 | `result_truncation` | inferred：`total=25 > returned=1`，本地 CR05 时间合格且满足词项但不在 hits | 精确标识符 accepted，after 只增加一个唯一参考 |
| R06 / Q06 | `unknown` | unknown：来源本地存在且 `unresolved` 匹配，无足够证据支持其他原因 | 精确标识符本地命中可验收，但不反向编造 baseline 原因 |
| R07 / Q07 | `record_identity_anomaly` | inferred：返回项题名/作者/年相似但 DOI 不同，未计 baseline hit | 正确 DOI 的本地记录 accepted；相似候选仍需身份复核 |

此外，R01–R07 在无关查询上可合法获得其他标签，omission 级 `labels` 保留这些多标签并按优先级选 primary。因此 R05 的 omission 级 primary 可以是 `terminology`，同时 Q05 仍明确保留 `result_truncation`；R06 在 Q06 是 unknown，但在其他查询可有术语证据。`attribution_coverage=7/7=1.0` 的含义是“每条 omission 至少在一个查询上有非 unknown 证据”，不表示 R06/Q06 被强行归因，也不表示远程原因已证实。

## 严格身份与去重核验

- R00 的 hit 使用 DOI URL 和大小写变体，规范化后与参考 DOI 严格一致，所以 baseline covered=1。
- R07 的相似返回项使用另一个 DOI，baseline 不命中；只有 snapshot 中正确 DOI 的本地探针能验收。
- 21 个 trials 不改变分母；after 用 reference ID 并集计算，所以 16 个 accepted 探针事件不会被当作 16 篇新增文献。
- manifest 实测 `raw_reference_records=8`、`canonical_references=8`、`baseline_queries=8`、`local_snapshot_records=22`，输入 SHA-256 可追溯。
- 另有合成自查验证：两个同 DOI、不同非空规范化标题的参考虽可保留为一个 conflict ref，但必须披露双方 constituent locators；baseline 与 repair 均不得命中，coverage 保持 0，结果为 `partial/2`。
- 所有实际输入均登记来源 hash；PDF 标记 `parse_status=not_parsed` 并披露未读全文，不当作全文证据，也不使普通完整 JSON 例从 `complete/0` 降级。

## 自查

```bash
python3 skill/scripts/self_check.py
```

真实退出码为 `0`，输出包括：

```text
PASS synthetic: complete/0, baseline 1/8, local after 7/8, seven cause labels, accepted+rejected probes
PASS recursive CSV+JSONL/no snapshot: no source_absent, baseline retained, partial/2
PASS date-window exclusion and string status/numeric exit_code across contract forms
PASS missing explicit reference set: material absence remains partial/2, not fatal/3
PASS shared DOI/different titles: conflict disclosed, strict hits blocked, coverage stays 0, partial/2
PASS PDF/task registration: hashes and not_parsed provenance, PDF uncertainty, ordinary case complete/0
PASS early checkpoint: contract-shaped partial/2 files precede extraction and complete/0 overwrites them
PASS fatal handler: synthetic uncaught exception maps to fatal/3 and string contract status
SELF_CHECK_OK
```

自查另行动态生成临时材料，验证无参考集为 `partial/2` 而非 `fatal/3`、无快照不产生 `source_absent`、日期窗外为 observed、扩展字段/窗口真实验收、同 DOI 不同标题不获得严格命中、PDF/task 来源登记、提取前 early partial 文件及其完整覆盖，以及 properties/list/direct dict/fields/required_fields 契约中的字符串 status 和数值 exit_code；另以注入的未捕获异常实测 main 的 `fatal/3` handler。临时目录运行后删除。
