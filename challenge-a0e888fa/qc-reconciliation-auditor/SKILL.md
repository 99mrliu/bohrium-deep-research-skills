---
name: qc-reconciliation-auditor
description: 面向科研 aggregate-table 清洗交付的独立质量审计与 reconciliation Skill；将明确 cleaning workorder 转为带前提条件的操作，生成候选表和 review queue，再从原始表重算缺失、单位、QC、重复和 output-contract 断言。适用于需要发现漏处理、错分母、报告与表格不一致的固定案例，不用于无工单猜规则、总体统计推断、缺失插补或单纯图表美化。
---

# QC Reconciliation Auditor

## 核心分工

本 Skill 的重心是**下游质量控制与交付验收**，不是再写一个通用单位转换器。执行器只负责把明确工单逐操作变成候选产物；独立审计器不导入执行器、不相信 observations 或自然语言总结，重新读取原始表、规则、候选 CSV 和 review queue，生成逐条 assertion。PASS 只代表规则与产物一致，不代表来源科学真实性。

相近非触发：若任务只需从 PDF 找数值页码，应做来源定位；若只需修复 UTF-16/mojibake 字节，应做存储取证；若需统计建模，应在审计通过的候选表上另做并独立说明假设。

## 正式运行契约

安装根目录为 `/skills/weekly-skill`。读取实际 `/input/case.json`、`/input/task.md`、数据字典、unit/QC 规则和 cleaning workorder，定位真实表格，不能假定示例列名。中间文件写 `/app/work`，最终候选表、断言、审计报告和 `result.json` 写 `/app/output`，不改 `/input`。只用 Python 3 标准库。

`result.json` 从运行开始即存在，最终包含真实 `case_id`、原 `output_contract` 的每个业务字段、status、source(s)、uncertainty/uncertainties、changes、review 和产物哈希。支持直接字段 map、JSON-Schema properties、fields map/list 和字段描述 list；`type/properties/required` 等控制键不当作结果字段。未映射字段填 null 并列明，不能编造答案；未决 review 不得 success。

## 调用序列

先把正式工单逐项翻成 `/app/work/operations.json`，schema 见 `references/operation-schema.md`。规则中每个操作必须有唯一 `id`，可选 `expected_raw` 是防止陈旧工单误改的前提条件；缺失语义、单位、QC 和主键都必须能在正式材料中定位。然后执行：

```bash
python3 /skills/weekly-skill/scripts/reconcile_qc.py \
  --case /input/case.json --table /input/ACTUAL_TABLE.csv \
  --rules /app/work/operations.json --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/audit_assertions.py \
  --case /input/case.json --table /input/ACTUAL_TABLE.csv \
  --rules /app/work/operations.json --output /app/output
```

清洗器返回 0 只表示执行器写出了结果，不能跳过第二命令。审计器返回非零或 `audit_verdict.json.all_pass=false` 时，result 会被降为 failed；应修复规则/候选产物，不能手工把失败改成成功。时间不足先保留 result、review queue、输入哈希和已生成候选表。

## 操作与质量门槛

1. **冻结输入**：记录原始字节 SHA-256、case/rules 哈希、编码和分隔符。UTF-8/UTF-16 解码后检查 NUL 与 U+FFFD；参差行、重复表头、空表、哈希不符直接 failed。存储故障没有明确依据时不自动猜测。
2. **normalize_text**：只生成 `qc__列__normalized`，不改原列。ID 前导零、原始大小写和原始空格仍在 source 列；文本规范化顺序由 `using` 给出。
3. **classify_missing**：按列精确 token map 分类，写 `qc__列__missing_reason`。空白需 `blank:true`；真值 0 没有显式 token 就不是缺失。缺失不能用均值、中位数、0 或 LOD/2 填补。
4. **convert_units**：使用 Decimal 和显式 conversions；生成 candidate 数值、目标单位、scale/offset、LOD 限值和状态。缺 unit 或 unit 是声明的哨兵时，即使数值为 0 也不能当成可用的目标单位零，必须 review。绝对量用 `x*scale+offset`，区间/pm 只用 scale；`<LOD` 的 candidate 数值为空。
5. **flag_range**：在转换后的值上按 inclusive min/max 标 `below_min`/`above_max`，不自动删除、盖帽或修复；异常是否真实由工单/科研人员判断。
6. **deduplicate**：必须是最后一个操作。按真实 key 的规范化值形成顺序无关组 ID；精确重复只排除冗余副本到 `excluded_exact_duplicates.csv`，冲突组全部留在 candidate 并复制到 quarantine，同时进入 review。禁止多数票和随意选一条。
7. **独立 reconciliation**：审计器逐操作重算，检查 raw 列不变、行守恒、quarantine 是 candidate 子集、缺失/QC 分母、重复组成员、pm/区间安全和所有产物哈希。报告从 candidate/excluded/quarantine 和 review queue 重算，不能手填与表不符的数字。
8. **下游边界**：`analysis_contract.json` 声明 aggregate 行不等于独立观测、未做总体推断，并给出基于质量计数的图表选择；不把图表规格冒充渲染结果，不在没有观察单位依据时做分布/假设检验。

## 产物说明

- `candidate.csv`：下游主表，原列加 `qc__` 派生列和 `__source_row`/重复状态。
- `excluded_exact_duplicates.csv`：被排除的精确冗余行；`quarantine.csv`：冲突组的非加法子集。
- `observations.jsonl`：执行器操作观察记录，仅作线索，审计器不把它当真值。
- `review_queue.json`：未知单位、非法数值、陈旧前提、冲突重复和其他未决项。
- `quality.json`、`quality_report.md`、`reconciliation.json`：执行器计数与待独立核验的声明。
- `audit_verdict.json`：独立断言矩阵、覆盖率、期望值/观察值和证据定位。
- `analysis_contract.json`、`run_manifest.json`、`result.json`：统计/图表边界、版本血缘和完整运行契约。

## 状态与限制

`success` 表示操作和独立断言均完成且无未决 review；`partial` 表示有可用候选产物但存在冲突、未知单位或其他未决项；`failed` 表示输入/契约/审计阻断。QC flag 本身可以是已完成的标记，不自动等于失败，但必须保留。审计通过不解决 review，也不证明外部论文数值正确。规则未覆盖的字段不会被“智能猜测”。

## 合成示例

`examples/synthetic/` 是**合成示例，非正式案例**，包含有意的缺失、零单位哨兵、温度 pm/区间、单位转换、QC、精确重复和冲突重复。README 给出真实执行命令，expected 保存可移植的核心实测产物；示例中的规则和值不能复制到正式案例。
