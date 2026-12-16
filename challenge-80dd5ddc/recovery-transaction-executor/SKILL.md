---
name: recovery-transaction-executor
description: >-
  为真实科研文档库恢复、别名归档、目录整理和索引重建工单提供可逆事务执行；以只读预检、显式应用、哈希保护、备份、原子日志、后置验证、幂等重跑和逆序回滚完成实际文件修复，适用于需要安全变更 /app/work 或 /app/output 中目标库并留下可核验恢复证据的任务。
---

# Recovery Transaction Executor

## 1. 何时触发与边界

**触发**：`case.json` 或工单要求实际恢复缺失文件、从归档相同别名复制、整理目录、迁移管理说明、删除明确临时文件、重建索引，并要求变更记录、失败恢复或可复核产物。核心动作是**执行安全的可逆修复事务**，不是再做法证目录、通用 BM25/引用审核、拒答器、只回放哈希链日志或渲染器。

**不触发/停止升级**：
- 只需只读检索、引用问答、格式渲染，且没有明确文件变更工单；
- 未给出目标根、路径越界、含符号链接组件、权限不足、来源版本不清或哈希冲突；
- 要求覆盖未知现状、修改 `/input`、访问私人账号/网络/凭据、处理真实删除但无备份空间；
- 计划外的科学内容生成。本 Skill 不凭文件名推断科学结论，不准备正式案例答案。

## 2. 固定运行合同

 evaluator 将本目录安装为 `/skills/weekly-skill`。执行器为：

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py --version
```

- `/input/case.json`、`/input/task.md` 和材料：**只读事实来源**；先读真实内容。
- `/app/work`：计划、草稿、预检报告、临时清单。可声明为 `--work-root /app/work`。
- `/app/work/repaired_library`：若工单指定，可声明为额外 `--target-root`。
- `/app/output`：最终 `result.json`、日志、备份及交付物；声明为 `--target-root /app/output`。
- 根目录必须已经存在。所有计划路径使用绝对路径；变更目标必须是目标根的严格后代。`move` 会删源，因此其源和目标都必须在目标根内。`copy` 可读已声明 source/work/target 根。
- 只依赖 Python 3 标准库，不安装包、不联网。默认 `plan`/`preflight` 只写 stdout，不创建日志、备份或目录，不修改文件。

详细字段见 [references/transaction_contract.md](references/transaction_contract.md)，故障处置见 [references/recovery_runbook.md](references/recovery_runbook.md)。

## 3. 中文执行流程

### A. 盘点、尽早保底

1. 阅读 `/input/case.json`、`task.md` 与真实文件；记录文件类型、目录、读写权限、来源和缺失项。不要假定标签就是内容。
2. 在任何修复前调用 `bootstrap`，创建早期 `/app/output/result.json`。它包含 `case_id`、原 `output_contract` 的全部字段（支持字段字典、字段列表及 `{"fields": ...}`）和 `status: partial`：

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py bootstrap \
  --case /input/case.json --result /app/output/result.json \
  --source-root /input --target-root /app/output
```

3. 若输出已存在，bootstrap 保留已有答案等值，只补空合同字段并强制 `partial`，防止中途失败没有可交接结果。

### B. 权限、版本、别名和冲突

- 对归档、当前文件、同名别名分别计算 SHA-256；只有**字节相同**才记录 `identical_alias`，不能把同标题当同版本。内容不同则记录 `distinct_versions`/冲突，不擅自选新版。
- 记录实际读/写/执行权限和不可读项。不要伪造 ACL、所有者、Zotero/出版方版本或外部同步状态。
- 目标已存在且内容不同：只有工单允许覆盖且 `expected_target_sha256` 等于当前文件哈希才执行；否则失败并保留原文件。
- 无法判断重复、同版或冲突时，保持原状，在 `uncertainty` 写明缺少什么。

### C. 生成计划与只读预检

在 `/app/work/plan.json` 写 `schema_version: 1`、`operations`、非空 `postconditions`。支持 `mkdir`、`copy`、`move`、`write_text`、`delete`；复制归档相同别名即可表达恢复，索引由 `write_text` 明确重建。`copy`/`move` 必须提供 `expected_source_sha256`，`delete` 必须提供 `expected_target_sha256`。

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py preflight \
  --plan /app/work/plan.json \
  --source-root /input --work-root /app/work \
  --target-root /app/output --target-root /app/work/repaired_library \
  > /app/work/preflight.stdout.json
```

预检逐项给出当前 before hash、决定 `apply/noop/already_applied` 和错误；`status` 不因计划而写成 applied。预检是当前状态检查，不模拟任意复杂的操作间依赖；apply 会在每项执行前重新检查，顺序运行，首错停止，其余 `skipped`。

### D. 显式应用、验证与幂等重跑

只有确认工单、预检和备份位置后才执行。`apply` 子命令与 `--confirm APPLY` 缺一不可：

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py apply \
  --plan /app/work/plan.json \
  --journal /app/output/transaction-journal.json \
  --backup-root /app/output/transaction-backups \
  --confirm APPLY \
  --source-root /input --work-root /app/work \
  --target-root /app/output --target-root /app/work/repaired_library \
  > /app/work/apply.stdout.json

python3 /skills/weekly-skill/scripts/repair_transaction.py verify \
  --plan /app/work/plan.json --journal /app/output/transaction-journal.json \
  --update-journal \
  --source-root /input --work-root /app/work \
  --target-root /app/output --target-root /app/work/repaired_library \
  > /app/work/verify.stdout.json
```

apply 顺序执行、每项后立即原子更新日志，并自动检查 postconditions。重复同一 apply 命令验证幂等：已存在目录为 `noop`，内容/终态相同为 `already_applied`，不会伪造二次 applied，也不会丢失首轮仍可用于回滚的备份记录。若活动事务的既有操作发生漂移，拒绝再次覆盖，先检查或回滚。

### E. 形成有引用的实际答案并 finalize

实际案例仍须完成工单中的问答：逐项读真实材料；答案关键论断附具体文件、版本/SHA-256、页码或段落坐标；冲突和不可读分别说明；库内无依据时写“未找到依据”及缺口。将 `answers`、`sources`、`uncertainty` 和目录/元数据结果放入 `/app/work/draft.json`。这些字段由 finalize 原样保留；本 Skill 不另行实现引用评分或审核流水线。

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py finalize \
  --case /input/case.json --draft /app/work/draft.json \
  --journal /app/output/transaction-journal.json \
  --result /app/output/result.json \
  --source-root /input --work-root /app/work --target-root /app/output
```

finalize 合并真实 apply/rollback 历史、最新验证和事务摘要，合同缺字段补 `null`。有失败/跳过、未验证、缺字段、已回滚未重应用或草稿要求 partial 时，最终保持 `partial`；不能从“计划存在”推断 applied。

## 4. 回滚与恢复

失败先读日志，不手工猜测。需要撤销当前活动事务时：

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py rollback \
  --plan /app/work/plan.json --journal /app/output/transaction-journal.json \
  --confirm ROLLBACK \
  --source-root /input --work-root /app/work \
  --target-root /app/output --target-root /app/work/repaired_library \
  > /app/work/rollback.stdout.json
```

回滚严格逆序并验证 before 状态：恢复覆盖/删除文件，恢复 move 源并还原或移除其目标，只删除本事务创建且哈希未漂移的文件，只移除本事务创建且仍为空的目录。外部后改、非空目录、备份哈希异常会停止并标 `rollback_failed`，绝不强删。成功后日志为 `rolled_back`；修复计划/冲突后可重新 apply + verify + finalize。

## 5. 状态、自检与最小示例

- 操作状态：`applied`、`noop`、`already_applied`、`failed`、`skipped`；每项含 ID、动作、源/目标、expected/before/after hash、备份、错误和时间。
- 退出码：0 成功；2 用法/路径/JSON/根配置错误；3 操作失败；4 验证失败；5 回滚失败。操作失败会被记录并以受控非零退出。
- 自检：合同字段齐全；预检前后库哈希不变；源/目标无越界和符号链接；备份可读且哈希吻合；重跑无新增变更；postconditions 全通过；回滚恢复原树；最终结果与日志状态一致。
- 完全合成的端到端示例：

```bash
bash /skills/weekly-skill/examples/run_example.sh /app/work/recovery-transaction-demo-NEW
```

示例要求传入一个尚不存在的显式目录，覆盖预检无变更、apply、verify、幂等重跑、rollback、重应用/finalize 和 expected-hash mismatch 非变更测试。详见 [examples/minimal_example.md](examples/minimal_example.md)。
