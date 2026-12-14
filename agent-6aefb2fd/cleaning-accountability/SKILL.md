---
name: cleaning-accountability
description: 面向科研表格清洗的可复核行级审计 Skill。当任务要求处理 CSV、TSV 或 SQLite 中的重复、缺失、类型错误、异常值，或需要解释每行去向、撤销单元格修改、核对清洗前后行数时使用。尤其适合“按任务和数据字典清洗且不得静默丢数据”的场景；不用于多源真实性评分、主源裁决、未经依据的自动填补/删除或领域统计结论。
---

# Cleaning Accountability

## 核心边界

本 Skill 把**实际输入、显式规则、逐行 fate、逐单元格 old/new、行数恒等式和反向恢复**连成一条证据链。它不根据数据集名称猜规则，不做多源真实性评分或主源裁决，也不代替任务要求的领域统计分析。

- 默认安全行为：完整行重复仅标记；`NULL`/空字符串缺失仅标记；不检测异常、不填补、不删除、不改单元格。
- 只有显式配置才执行规范化、去重删除、缺失删除/填补、异常截断/置空/删除等操作。
- 每个变更或删除规则必须有 `source`（task/数据字典定位）与 `justification`。这些字段记录决策依据，脚本不声称能验证自然语言依据的科学正确性。
- `rules` 数组顺序就是实际优先级。推荐“显式规范化/类型检查 → 重复 → 缺失 → 异常”，但任务另有依据时可调整；后一个规则只处理仍活跃的行。

## 标准运行流程

1. 读取 `/input/case.json`、`/input/task.md`、实际数据字典与数据文件。确认表、列、单位、缺失标记、键和允许范围；不要从 Concrete、Iris、Wine 等标签推断答案。
2. 将任务/数据字典驱动的规则写到 `/app/work/cleaning_config.json`。配置格式见 [references/configuration.md](references/configuration.md)，优先级和统计口径见 [references/method.md](references/method.md)。
3. 从本 Skill 目录调用主脚本：

```bash
python3 scripts/cleaning_accountability.py run \
  --case /input/case.json --task /input/task.md \
  --config /app/work/cleaning_config.json \
  --work-dir /app/work --output-dir /app/output
```

   主脚本在读取配置和数据**之前**先写 `status=partial` 的 `/app/output/result.json`。失败时用有意义的非零退出码并覆写诚实的 failed/partial 结果；成功后保留全部合同字段。运行细节见 [references/runtime.md](references/runtime.md)。
4. 若 `output_contract` 含本清洗器不能生成的任务专属字段，先将真实结果整理为 `/app/work/result_fields.json`，并用 `--result-fields` 传入。不得编造字段值；无法填写的字段保持 `null`，最终状态必须是 `partial`，并列入 `unpopulated_contract_fields`。
5. 独立复核核心哈希与可逆性：

```bash
python3 scripts/cleaning_accountability.py verify --run-dir /app/output
python3 scripts/cleaning_accountability.py restore \
  --run-dir /app/output --output /app/work/restored.csv
```

6. 检查 `report.md`、`statistics.json`、`audit/rule_summary.csv`、`audit/row_fate.csv` 和 `audit/cell_changes.csv`。报告中的数字必须来自同次统计文件，不得手填另一套口径。
7. **继续完成原任务，不要把清洗成功当作全案成功。** 若任务要求组间检验、连续目标建模、SQL 查询或科研图，按 [references/analysis_completion.md](references/analysis_completion.md) 在 `/app/work` 编写并实际执行分析代码，将任务专属统计、图、图源 manifest 和综合报告写入 `/app/output`，再通过 `--result-fields` 回填契约。清洗器自身只生成清洗统计和行数图；未完成的科学分析必须保持 `partial`，但可在预算内完成时不得提前停止。

`output_contract` 支持扁平字典、字段名数组，以及 `{"fields":[{"name":"..."}]}` 形式。原始契约完整保留在 `result.output_contract`，每个命名字段在顶层都有实际值或诚实的 `null`。

## 输入与输出

支持带表头的常见 CSV/TSV，以及只读 SQLite 表/视图。SQLite 多表时必须显式指定 `input.table`。输入路径可在配置中给出；无配置时只有在输入目录能唯一发现一个支持的数据文件时才自动选择，否则拒绝猜测。

每次成功清洗至少产生：

- `cleaned.csv`：保留原始列模式和列顺序的清洗表；行顺序仍是输入顺序。
- `audit/row_fate.csv`：每个输入行恰好一条，含 kept/dropped、终止规则、输出位置、原始/最终行哈希和完整规则轨迹。
- `audit/cell_changes.csv`：每次真实变化的类型化 JSON old/new 值、哈希、规则与原因。
- `audit/rule_summary.csv`、`statistics.json`：逐规则 `rows_in/rows_out/affected/dropped/cells_changed` 与列统计。
- `audit/row_states.jsonl`、`audit/audit.json`：恢复所需类型化状态、输入/输出哈希、配置指纹与反向回放结果。
- `cleaning_impact.svg`：只表示逐规则剩余行数，不冒充科研分布图。
- `report.md`、`result.json`：同源报告和结构化状态。

## 失败与自查

空表、重复/空列名、行宽不一致、编码错误、未知列、无效配置、缺决策来源、多表未指定、BLOB/非有限数据库浮点数、输出目录非空均明确拒绝。不要把失败改成静默通过。已生成的清洗产物若存在，失败结果为 `partial`；否则为 `failed`。

完成前必须确认：

1. `input_rows = kept_rows + dropped_rows`，且每条规则 `rows_out = rows_in - dropped`。
2. 被删行不再进入后续规则，轨迹中为 `skipped_inactive`；`affected` 是命中行数而非单元格数。
3. 每个 old/new 变化可逆，`verify` 返回 0；恢复诊断输出放在 `/app/work`，不要覆盖原始输入。
4. 原始 case_id 和 output_contract 字段全部保留，状态、来源、不确定性和错误说明诚实完整。

## 可运行合成示例

`examples/` 内全部为本 Skill 自行生成的 **SYNTHETIC / 合成示例**，不是正式案例答案。以下命令通过 subprocess 实际运行成功、拒绝、篡改拒绝、校验和恢复分支；测试目录必须为空：

```bash
python3 scripts/run_example.py --test-root /tmp/cleaning-accountability-test
```

加 `--sync-expected` 可在全部断言通过后刷新 `examples/expected/` 中的预期示意输出。无需安装第三方库。
