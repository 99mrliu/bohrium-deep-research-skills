# 执行计划与输出字段

## 顶层字段

`plan.json` 是 UTF-8 JSON 对象：

- `schema_version`: 固定 `"1.0"`。
- `evaluation_mode`: 正式任务可省略或为 `formal`；示例必须为 `synthetic`，并强制 `partial`。
- `case_file`, `task_file`: 相对计划目录或绝对路径；`--case` 可覆盖前者。
- `materials`: 每项至少含 `path`，推荐 `id/role/version/commit/locator`。runner 对每个路径记录字节数、SHA-256 和加载状态。
- `environment_keys`: 明确允许记录的变量名。禁止加入 token、密码、密钥或凭据路径；runner 不导出完整环境。
- `parameter_decisions`: 非空数组。每项含 `name/value/basis/source_id/locator`，可含 `unit/conflicts/resolution`。
- `paper_targets`: 指标名到目标对象的 mapping。目标含数值 `value`、`source_id/locator` 和事前 `tolerance.abs/rel`。没有目标就不声明该指标。
- `candidates`: 至少两项，见下节。
- `contract_values`: 只放有当前案例证据支持的输出字段值。
- `completion_witness`: 正式 `success` 所需的五类真实检查记录。

runner 对完整计划对象以 UTF-8、`sort_keys=true`、紧凑分隔符、`ensure_ascii=false` 序列化并计算 SHA-256。该哈希用于识别本次计划；修改计划必须形成新的哈希和变更记录。

## 候选字段

```json
{
  "id": "candidate_a",
  "source_path": "candidate_a.py",
  "author_code": false,
  "cwd": "{plan_dir}",
  "argv": ["python3", "candidate_a.py", "--n", "100"],
  "timeout_seconds": 30,
  "output": {"mode": "last_json_line"}
}
```

`id` 仅允许字母、数字、点、下划线和连字符，且不可重复。`author_code` 未知时省略，不要猜为 `true`。`argv` 必须包含实际入口及全部参数，不允许 shell 字符串。

`output.mode`：

- `last_json_line`：读取最后一个非空 stdout 行，顶层必须为 JSON 对象。
- `json_file`：还需 `output.path`；建议显式把 `{json_out}` 同时写入 argv 和 output.path。runner 在启动前删除自己上次分配的同名临时输出，避免读取陈旧结果。

支持的占位符只有 `{plan_dir}`、`{work_dir}`、`{output_dir}`、`{json_out}`。`work_dir` 是当前候选的独立中间目录。未知占位符在任何候选启动前拒绝。

## 比较与状态语义

候选必须直接报告 `paper_targets` 中的同名有限 JSON number。numeric string 不自动转换，以免掩盖协议差异。缺失、布尔、NaN/Infinity 或非数值均为 `not_available`。

对每个指标：

```text
absolute_error = abs(actual - paper)
bound = tolerance.abs + tolerance.rel * max(abs(actual), abs(paper))
matched iff absolute_error <= bound
```

论文目标不会作为 expected 输入传给候选，也不参与环境或参数计算。该比较不是独立数学 Oracle。

`result.json` 的 `status`：

- `unable`：缺 case_id 或出现致命运行错误。
- `partial`：合成模式、候选失败、来源缺失、契约字段未填、witness 不全或执行未结束。
- `success`：上述证据门槛全部满足。`matched/mismatched` 是科研比较结论，不直接映射执行状态。
- `refused`：仅用于任务本身需拒绝的情形，runner 不自动使用。

## 动态 output_contract

字段提取支持：

1. 直接字段 mapping：`{"metric_comparison": "..."}`；
2. 字符串列表或含 `name/key` 的对象列表；
3. `fields` 或 `required_fields` 容器；
4. JSON Schema 风格的 `properties` 与 `required`。

所有字段平铺在 `result.json` 顶层，容器键本身不会误作输出。已知字段由 runner 或 `contract_values` 填值；未知字段保留对象：

```json
{
  "status": "not_populated_by_evidence_runner",
  "reason": "The Agent must supply case-specific evidence for this declared field; it was not invented."
}
```

Agent 的最终职责是依据真实材料和运行证据替换该对象并重新计算诚实状态，而不是删除字段或仅把状态改为成功。
