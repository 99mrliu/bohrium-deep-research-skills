# 事务状态机与归档格式

## 1. 不变量

1. 源文件只读，不移动、不原地修改。
2. 每个可读实际材料恰有一个 `source_path → archive_path` 映射；异名同内容不抹掉源路径。
3. 已存在不同内容绝不覆盖；已存在相同内容不重复提交。
4. 提交前必须经过 staging 和独立哈希复读；提交后再读一次。
5. 回滚集合只含本次新提交项。运行前已有文件，尤其相同内容文件，不属于回滚集合。
6. 未验证 ZIP、未决冲突、失败/缺失源或未解决合同字段使结果保持 `partial`。
7. 版本事实必须能回到行政原文 locator；文件名与 mtime 不构成事实。

## 2. 状态机

```text
START
  └─> EARLY_PARTIAL_RESULT_WRITTEN
       └─> SCANNED ──扫描错误也进入清单/issues──┐
            └─> PLANNED                        │
                 └─> STAGING ──失败──> FAILED_BEFORE_COMMIT / ROLLED_BACK
                      └─> STAGE_VERIFIED ──哈希不符──> ROLLED_BACK
                           └─> COMMIT_CHECK
                                ├─已有同哈希──> ALREADY_COMMITTED_IDENTICAL
                                ├─已有异哈希──> DETERMINISTIC_ALTERNATE + UNRESOLVED_CONFLICT
                                └─目标不存在──> OS_REPLACE
                                      └─> COMMIT_VERIFIED ──失败──> ROLLBACK_NEW_ONLY
                                           └─> PACKAGE_STAGING
                                                ├─CRC/路径/哈希/集合失败──> PARTIAL
                                                └─> PACKAGE_COMMITTED / ALREADY_IDENTICAL
                                                     └─> AUDITED → RESULT
```

单个源失败不会把其他源伪写成成功，也不会自动抹掉其他有效产物。未预期的复制异常按 new-commit 集合回滚；包阶段是独立事务，包失败时已核验的 `archive/` 文件可保留用于诊断，但总体必须 `partial`。`blocked` 仅用于输入根不存在等无法执行场景。

重跑时，读取到既有 manifest 只是“观察重跑”的条件，不是幂等证明。所有材料 operation 和包 operation 都为 `already_committed_identical`，且 verifier 无新增提交，才记录 `converged:true`。首次运行的 `converged:null` 表示未观察，而非已通过。

## 3. 目录与路径

默认 `archive/<源相对路径>`；`/app/work/task_policy.json` 的显式 `path_map` 优先，用于落实 `task.md` 规则。拒绝绝对路径、空段、`.`、`..`。为 ZIP/跨平台安全，段内 `%`、反斜杠和控制字符作 UTF-8 百分号编码；其他 Unicode 原样保留。原名始终在 `source_path`，所以编码不会丢失映射。`transaction_plan.json` 只写逻辑运行角色 `/input`、`/app/work`、`/app/output`，不嵌入作者主机绝对路径，保证不同干净目录生成的交接包字节一致。

同名不同内容目标使用：

```text
<stem>__conflict-<sha256前16位><suffix>
```

若该路径被不同内容占用，再用完整 SHA-256。冲突副本是保存证据，不是人工版本裁决，故仍 `partial`。

## 4. JSONL 清单

每行一个 UTF-8 JSON 对象。主要字段：

| 字段 | 含义 |
|---|---|
| `role` | `material` 或 `control`；控制文件不复制 |
| `kind` | `file`、`directory`、`symlink`、`special`、`missing` 等 |
| `source_path/source_uri` | 输入根相对原路径及 `input://` 证据 URI |
| `size/mtime_ns/mode/permissions` | 扫描时事实；失败时保留 error/status |
| `sha256` | 流式内容哈希；不可读时为 null |
| `archive_path` | 输出根相对归档路径 |
| `status` | 最终 `verified` 或具体失败状态；当次动作在 operations 中 |
| `exact_alias*` | 同内容组的 canonical 与别名；物理映射仍一一对应 |
| `metadata` | 仅伴随表显式值，逐值有 source/locator |
| `metadata_ledger.jsonl` | 每条字段断言的原值、目标、来源、locator 与 match_basis；竞争值全部保留 |
| `relations.json` | exact_alias 组、显式版本边、未解析/自环/环与 validation |
| `search_index.jsonl` | 支持文本的逐行内容、行号、locator、归档路径与 SHA-256；不可索引文件有明确原因 |
| `superseded_by` | 显式新旧关系、证据文件、locator、verbatim |
| `unicode` | 非 ASCII 标志及 NFC/NFD 形式 |

manifest 不写入当次 committed/already 动作，以保证相同输入重跑时字节稳定；这些动作在 `operations.jsonl`。

## 5. 操作、问题与审计

`operations.jsonl` 每个材料一条，含 `steps[]`。step 至少含 `step`、`before`、`after`、`hash`、`status`。已存在相同内容的 before/after 同哈希，是幂等证据。

`issues.json` 每项含 severity/code/source_path/detail/recovery。Unicode/深度通常为 info；不可读、符号链接、缺失、冲突、包失败、合同未知为 error 或明确 warning。`failures_and_recovery` 直接取 error，不隐藏恢复责任。

`audit.json` 汇总材料数、哈希数、已归档数、别名组、显式版本关系、元数据断言/冲突、版本图错误、检索覆盖、合同未决数、一一对应、重跑与包验证。文字汇总不能替代逐文件检查。

元数据冲突不采用“最后写入者获胜”：同一 target+field 的不同值进入 ledger，manifest 的该字段为 `value:null`、`reason:conflicting_explicit_values`、`conflict:true`，并登记 error。版本图只接受可解析到普通已哈希材料的显式边；自环和环保留并登记 error。两端 SHA-256 相同的显式替代边标注 `identical_exact_alias`，不能据此声称发生了内容版本变化。

## 6. ZIP envelope 与独立验证

ZIP 固定包含：

- 所有已验证 `archive/...` 文件；
- `manifest.jsonl`、`RESTORE.md`、`HANDOFF.md`；
- `transaction_plan.json`、`issues.json`、`metadata_ledger.jsonl`、`relations.json`、`search_index.jsonl`；
- `archive_contents.json`（envelope）。

当次 `operations.jsonl` 留在包外，因为 committed/already_committed_identical 是轮次动作；包内使用稳定计划、问题快照和最终 manifest，避免重跑时因动作变化生成不同 ZIP。

envelope 的 `members[]` 列出除自身外每个成员的路径、大小、解压 SHA-256。所有成员（包括 envelope 自身）都通过读取到 EOF 做 CRC 检查； envelope 自身还与包外 `archive_contents.json` 逐字节比较。该设计避免自哈希递归，同时明确：若只有 ZIP、没有外部 envelope，envelope 自身只有 CRC 和成员集合约束，不能获得与外部锚定相同的防替换保证。

验证器拒绝重复/不安全成员，检查精确成员集合、源→归档→ZIP 哈希、包内稳定证据与包外逐字节一致、元数据断言/冲突、版本图环、搜索行与归档文本、manifest/result 合同与重跑。ZIP 条目统一 1980-01-01 和 0600，原始时间/权限在 manifest；这不是完整文件系统元数据备份。

全文索引只支持白名单文本扩展名，严格解码 UTF-8 或 BOM 标记的 UTF-16/32；单文件 8 MiB、5 万行上限，超限/截断/不可解码均写 warning 和 manifest 状态。检索结果只提供证据定位，不自动生成任务答案。

## 7. result 合同与恢复边界

合同 walker 对 dict/list/string 和嵌套 fields/properties 形成叶路径。`contract_fields[contract_path]` 是权威映射；顶层镜像是相同 value/path 的对象。保留名冲突不覆盖核心字段并记录 issue。未知必须是 `value:null` 加 reason，不能用看似合理的字符串填空。

恢复只需 Python 标准库，但恢复不代表源设备未再变化，也不补齐外部云上传、加密、异地副本或保存期限。macOS Unicode 规范化、大小写折叠和其他平台保留名需要接手人按清单复核。
