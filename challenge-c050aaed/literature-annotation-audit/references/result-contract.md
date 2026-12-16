# Result contract 与状态

## 动态字段

`result` 从实际 `/input/case.json` 读取 `case_id`（也兼容 `id`）和 `output_contract`。输出总是含顶层 `case_id`，并保留 contract 声明的每一个字段；支持：

- `{"fields": {"status": {"type": "string"}, ...}}`
- `{"fields": ["status", ...]}` 或直接字段 mapping/list
- JSON Schema 风格 `{"properties": {...}, "required": [...]}`
- 字段项使用 `name` 或 `field` 的 list

字段描述中的 `type/default` 用于确定空值形状。已知审计字段（status、files、sources、version_relations、aliases、issues、questions、change_records、recovery、verification、delivery、artifacts 等）填入实际运行数据。未知字段保持 `null`、空数组/对象或声明的 default，并列入 `_audit.unpopulated_contract_fields`；绝不猜测填值。额外 `_audit` 保存工具版本、真实状态、issues 和 `semantic_answers_inferred: false`。

`contract` 子命令独立检查 case_id 和字段存在性，但不把“字段存在”误当成“任务完成”。

## 状态

- `complete`：inventory、plan、apply、verify、deliver 均已执行，verify 通过，没有 issue/conflict，操作全部成功。
- `partial`：任一阶段未跑、操作被拒绝/冲突、输入不可读、contract 字段未知、verify 失败、问题未回答或存在其他不确定性。无证据问题保留在 questions 中并产生 `question_unanswered` issue，不能把它写成已回答。
- CLI 的 `error`：参数、JSON、路径等使命令无法安全执行；应先保留已有 partial 产物再修复。

 inventory 后立即运行一次不带 apply/verification/delivery 的 `result`，即可得到 honest partial。最终用同一命令补齐实际报告路径并覆盖该结果。所有 JSON 使用 UTF-8、排序键和换行，无时间戳，便于复跑比较。

## 问题证据

默认每个 case question/search 返回 `status: insufficient_evidence`、`answer: null`。若 Agent 从实际文本得到答案，可提供 `--question-results` JSON/JSON list；answered 项必须有 `question_id`、`answer` 和 evidence 数组。每条 evidence 与版本证据一样通过来源行号和逐字 quote 回读校验。无法校验的回答会被拒绝并进入 issues。

## 主要产物

- `inventory.json`：源文件、目录、权限、hash、重复组、问题。
- `plan.validated.json`：可执行操作、原文证据、拒绝原因、plan hash。
- `apply_report.json` / `change_records.jsonl` / `changes.md`：前后路径/hash、UTF-8 unified diff（二进制为 hash_only）、冲突。
- `recovery_manifest.json`：逆向顺序恢复项及覆盖前精确备份位置。
- `verification.json`：源 hash/mode/readability/file-set 不变、work 限定、最终 hash 和 JSONL 可解析。
- `delivery.json` 与 `repaired_library/`：verify 通过后的最终只读源副本；交付覆盖保护。
- `result.json`：动态 contract、来源、不确定性、变更和恢复入口。
