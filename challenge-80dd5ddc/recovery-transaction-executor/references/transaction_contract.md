# 事务接口合同

## 1. 安全模型

执行器版本 `1.0.0`，计划/日志 schema 均为 `1`，Python 3 标准库。所有操作路径必须是 UTF-8 JSON 字符串形式的 POSIX 绝对路径；拒绝 `..`、NUL、未声明根、目标根本身和任何已存在的符号链接路径组件。每次变更前再次检查。声明根须为已经存在的真实目录。

- `--source-root`：只读材料，可重复，例如 `/input`。
- `--work-root`：计划、草稿及可读工作文件，可重复，例如 `/app/work`。
- `--target-root`：唯一允许变更的根，可重复。`copy`/`write_text`/`mkdir`/`delete` 的 target 与 `move` 两端均受它约束。
- 日志、备份根、result 也必须位于 target root 内。apply 会为簿记创建备份目录和日志，这不是文档操作，亦会明确写入路径。
- 不自动递归创建目标父目录；用显式 `mkdir` 操作表达。`mkdir` 每次只创建一层。根和输出父目录应预先存在。
- 不防护两个进程同时写同一日志；同一 journal 只能串行使用。检测到 `applying`/`rolling_back` 的中断日志时拒绝盲目续跑，先按 runbook 核查。

## 2. Plan JSON

```json
{
  "schema_version": 1,
  "operations": [
    {
      "id": "recover-alias",
      "action": "copy",
      "source": "/input/archive/item.txt",
      "target": "/app/output/repaired_library/item.txt",
      "expected_source_sha256": "64 lowercase hex characters",
      "expected_target_sha256": null
    },
    {
      "id": "rebuild-index",
      "action": "write_text",
      "target": "/app/output/repaired_library/index.json",
      "content": "{\"records\":[]}\n",
      "expected_target_sha256": null
    }
  ],
  "postconditions": [
    {
      "id": "index-exact",
      "path": "/app/output/repaired_library/index.json",
      "exists": true,
      "type": "file",
      "sha256": "actual expected lowercase SHA-256"
    }
  ]
}
```

### 操作字段

| action | 必填 | 语义与保护 |
|---|---|---|
| `mkdir` | `target` | 已存在目录 `noop`；否则单层创建。目标不能为文件。 |
| `copy` | `source`,`target`,`expected_source_sha256` | 源必须仍为该哈希；目标相同则 `already_applied`。目标不同须同时提供匹配当前目标的 `expected_target_sha256`，覆盖前备份。 |
| `move` | `source`,`target`,`expected_source_sha256` | 两端都可变，故都须在 target roots。源缺失且目标等于 expected source 时幂等返回 `already_applied`。两端同时存在时必须提供匹配目标的 expected target hash。源和目标覆盖前均备份。 |
| `write_text` | `target`,`content` | UTF-8 精确写入，不自动加换行。目标已不同须 expected target hash；覆盖前备份。 |
| `delete` | `target`,`expected_target_sha256` | 仅普通文件；匹配后备份再删。已缺失返回 `already_applied`。不递归删目录。 |

通用可选字段 `expected_target_sha256` 描述**变更前**目标；目标应不存在时省略或为 `null`。`copy`/`move` 的 expected source 必填，以免恢复错误版本。ID 缺省为 `op-0001` 等，也可只用字母数字、`_.-` 显式指定且不可重复。

### 后置条件

每项有 `path`、可选 `id`、`exists`（默认 true）、`type`（file/dir）、`sha256`。不存在条件写 `{"exists": false}`，不能再给 type/hash。目录不给 SHA-256。至少一项；应覆盖每个交付文件以及 move/delete 的消失条件。

## 3. 两阶段与命令

### 只读阶段

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py plan --plan PLAN --source-root /input --work-root /app/work --target-root /app/output
python3 /skills/weekly-skill/scripts/repair_transaction.py preflight --plan PLAN --source-root /input --work-root /app/work --target-root /app/output
```

`plan` 只验证 schema/根/当前路径组件；`preflight` 还读取当前文件并计算哈希、给出 decision。二者只输出 stdout，`mutated:false`，不写 journal。预检是逐项当前状态快照，不是完整虚拟文件系统；有依赖时以 apply 的逐项重新检查为准。

### 变更阶段

```bash
python3 /skills/weekly-skill/scripts/repair_transaction.py apply --plan PLAN --journal JOURNAL --backup-root BACKUPS --confirm APPLY ROOT_ARGS
python3 /skills/weekly-skill/scripts/repair_transaction.py verify --plan PLAN --journal JOURNAL [--update-journal] ROOT_ARGS
python3 /skills/weekly-skill/scripts/repair_transaction.py rollback --plan PLAN --journal JOURNAL --confirm ROLLBACK ROOT_ARGS
```

apply 必须同时具备子命令和确认词。每个操作重新验证 expected hash；首错停止，后续 skipped。每项后原子替换日志（同目录临时文件、flush/fsync、os.replace），并尝试 fsync 目录。文件写入/覆盖也使用同目录临时文件 + atomic replace；copy 使用 `copy2` 尽量保留时间戳和模式。

verify 默认只读；只有 `--update-journal` 才写验证结果。apply 结束也会自动验证。rollback 要求独立确认词并原子记录每一步。

## 4. Journal 与真实状态

顶层主要字段：

- `journal_id`,`plan_path`,`plan_sha256`,`roots`,`executor_version`；
- `status`: initialized/applying/verified/unverified/failed/rolling_back/rolled_back/rollback_failed 等；
- `attempts`: 每次 apply/verify/rollback 的独立历史；
- `operations`: 最近一次 apply 的操作状态；
- `active_operations`,`active`: 当前仍可回滚的实际变更。幂等重跑不会以 no-op 记录覆盖这些原始备份；
- `verification`: 最新后置验证；`rollback`: 最新逆序恢复及验证。

操作记录包括 `id/action/source/target`、`expected_source_sha256/expected_target_sha256`、source/target 的 kind before 和 SHA-256 before/after、`backup_path`、`target_backup_path`（move 覆盖目标时）、`target_created`、`rollback_required`、状态、错误、开始/结束 UTC 时间。

状态含义：`applied` 本次实际变更且即时结果吻合；`noop` 已有目录无需变更；`already_applied` 所需内容/终态已存在，本次没有变更；`failed` 当前操作失败；`skipped` 因前错未执行。计划或预检本身永远不会让 finalize 生成 applied 记录。

备份位于 `BACKUPS/apply-NNNN/`，按操作 ID 和角色命名，已存在备份不会被覆盖。日志不包含文件内容快照，备份才是恢复依据；交付后不得清理仍需回滚的备份。

## 5. Rollback 验证

按 `active_operations` 逆序，只处理本事务实际变更或可能部分变更的记录：

- copy/write：现目标必须仍等于 after hash；若原不存在则删除该创建文件，若原存在则从备份原子恢复；
- delete：目标仍缺失才从备份恢复；若已恢复原哈希可重试，其他占用则冲突；
- move：校验源/目标，恢复源备份，移除新建目标或恢复被覆盖目标；
- mkdir：只删除 `target_created:true` 且仍为空的目录，不递归清理。

每一步核对 before kind/hash，任何外部漂移、备份错误、非空目录都会失败并停止。全部成功才清空 active；失败时保留恢复上下文。rollback 的通过仅说明已恢复，不代表计划 postconditions 仍通过。

## 6. Bootstrap / Finalize

`bootstrap --case /input/case.json --result /app/output/result.json ...` 从 `output_contract` 提取字段：直接 dict 的 key、list 的字符串/含 name/key/field/id 的对象；单键字典也取其键名，或上述两种放在 `contract.fields`。建立全部字段 null、case_id、partial 及默认 sources/uncertainty/change_records。已有结果会保留非缺失内容。

`finalize --case CASE --draft DRAFT --journal JOURNAL --result RESULT ...`：以合同 null 模板合并 draft；保留 answers/sources/uncertainty；用日志真实历史覆盖 change_records/verification，并附 transaction 摘要和日志内容哈希。可选 `--verification-report` 读取单独验证报告。缺合同字段、任何历史 failed/skipped、验证未通过、journal 非 verified 或 draft partial 都会降级为 partial，并写 `completion_issues`。

## 7. 退出码和限制

| 码 | 含义 |
|---|---|
| 0 | 命令成功；finalize 可能成功写出 partial，以其 JSON status 为准 |
| 2 | 用法、JSON、schema、根、路径或簿记 I/O 错误 |
| 3 | preflight/apply 操作或哈希保护失败 |
| 4 | postcondition/操作状态验证失败 |
| 5 | rollback 失败 |

限制：只处理普通文件/目录；不支持递归删除、任意 shell、二进制内容内嵌、跨机器锁、自动权限修复或崩溃自动判定。write_text 的新文件权限受临时文件/umask 影响；需要特殊 ACL/所有者时应停止并人工处理。日志和备份本身占用 target root 空间；调用者需保证容量。
