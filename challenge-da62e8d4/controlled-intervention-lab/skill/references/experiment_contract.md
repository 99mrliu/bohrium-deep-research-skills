# 实验计划与接口契约

## 计划结构

`experiment.json` 的顶层字段：

- `schema_version`: `"1.0"`。
- `evaluation_mode`: `formal` 或 `synthetic`；后者强制整体 `partial`。
- `case_file`, `task_file`: 实际输入路径；`--case` 可覆盖 case_file。
- `materials`: 至少路径，推荐 id/role/version/commit；controller 保存 SHA-256。
- `metrics`: 非空、唯一的候选 JSON 数值字段名。
- `effect_tolerances`: 每个 metric 均须 `{ "abs": 非负数, "rel": 非负数 }`。
- `paper_targets`: 可选论文目标，含 `value/source/locator/tolerance`；目标指标必须也在 metrics 中。
- `baseline`: 可含 `environment` 和 `input_file`。环境值必须为字符串。
- `candidates`: 至少两项，每项含唯一 `id/argv/timeout_seconds/output`，可含 `cwd/source_path/author_code`。
- `interventions`: 至少一项，事前填写 id 和 hypothesis。
- `contract_values`: 仅当前案例已有证据支持的契约字段。
- `completion_witness`: 正式 success 所需五类实际检查记录。

计划规范化序列化使用 UTF-8、排序键、紧凑分隔符和 `ensure_ascii=false`，其 SHA-256 写入报告。计划修订会产生新哈希，必须在科学报告中说明原因。

## 候选输出

`output.mode`：

- `stdout_json`：最后一个非空 stdout 行必须是 JSON object；
- `file_json`：另给 `output.path`，推荐让 argv 显式传入 `{json_out}` 并从同一路径读取。

允许占位符：`{plan_dir}`、`{run_dir}`、`{output_dir}`、`{json_out}`、`{input_file}`。`run_dir` 对每次基线/干预唯一；controller 启动前删除自己分配的旧 `json_out`，避免陈旧文件误判。

候选输出中的每个声明 metric 必须是有限 JSON number。布尔、numeric string、NaN、Infinity、缺失均记为指标错误；不会静默转换或填零。

## 单因素干预

每项干预只能选一种：

```json
{"argv_overrides": {"--iterations": "8"}}
```

必须恰好一个 flag；目标候选基线 argv 必须含 `--flag value` 或 `--flag=value`，controller 只替换其值，不追加未知入口。

```json
{"environment": {"OMP_NUM_THREADS": "2"}}
```

必须恰好一个变量。子进程继承当前环境，再应用 baseline 和该干预；报告只记录 baseline/干预明确涉及的变量及 PYTHONHASHSEED 控制，不导出凭据。

```json
{"input_file": "alternate.csv"}
```

替换 `{input_file}` 的解析路径。原输入与替代输入应在 materials 中分别登记，科学报告需给版本、哈希和差异；controller 不会自动证明除文件外其他条件完全一致。

`candidate_ids` 可将干预限定于部分候选；缺省作用于全部候选。每个候选先跑 baseline，再跑适用干预。所有运行均受各自 timeout 和全局最多 900 秒预算限制。

## 结果字段与状态

`intervention_report.json` 保存每次运行的 process/parse/metric_values/paper_comparisons，干预运行另有 effects。`baseline_cross_candidate` 给各指标候选基线值、range 和成对容差判定；它不是候选内干预效应。

`result.json` 平铺 output_contract 所有字段。支持直接 mapping、字符串或 name/key 对象列表、fields/required_fields、JSON Schema properties/required。未识别字段保留：

```json
{
  "status": "not_populated_by_intervention_runner",
  "reason": "Case-specific evidence is required; no placeholder was converted into a scientific claim."
}
```

Agent 必须用案例证据补全，不可删除字段。`status=success` 不意味着候选通过论文指标，只表示计划、来源、契约和见证证据完整；科学一致性由 matched/mismatched 单独表达。合成模式、运行失败、指标缺失、来源缺失和契约不全均为 partial。
