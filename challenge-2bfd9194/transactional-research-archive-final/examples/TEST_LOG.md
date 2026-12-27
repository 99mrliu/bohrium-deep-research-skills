# 合成示例与本地执行记录

> 本目录全部输入和输出都是**合成示例**，不是正式案例、预置答案或平台成绩。正式目录只含 UTF-8 文本；`handoff.zip` 是运行时二进制产物，已在临时目录真实生成、重跑并校验，但按提交规则不保留在 bundle 中。因此直接对 `synthetic-output/` 再运行 verifier 会因 ZIP 被有意排除而失败，应先按下述命令重新生成。

## 输入

- `synthetic-input/case.json`：7 个合同字段，包含嵌套 fields 描述。
- `synthetic-input/task.md`：一个版本证据查询问题。
- 7 个实际材料：旧报告、新报告、同内容异名副本、行政备注、伴随元数据 CSV、含空格/`&`/`#` 的文件、深路径读数。静态示例使用 ASCII 路径以避免 Playground CLI 的 Unicode 文件名错码；回归脚本另行动态生成 Unicode 文件名与 UTF-16 正文用例。
- `synthetic-agent_updates.json`：合成 QA、合同值、不确定性和变更补录；其中新版报告 SHA-256 为 `36843bd4f531e9286ded53d1e5b8f4667b27de283d8dffa1721de45be3a19c41`。
- `synthetic-edge-task_policy.json`：额外要求一个故意不存在的源，验证诚实 partial。
- `test_regression.py`：仅依赖 Python 标准库的端到端回归，动态生成冲突、版本环、UTF-16、缺源和损坏包用例。

## 实际执行形式

在最终目录的上一级工作区，以 `TEST_ROOT` 指向临时测试目录执行：

```bash
cp skill/examples/synthetic-agent_updates.json "$TEST_ROOT/work/agent_updates.json"
python3 skill/scripts/archive.py --input skill/examples/synthetic-input \
  --work "$TEST_ROOT/work" --output "$TEST_ROOT/output"
python3 skill/scripts/verify.py --input skill/examples/synthetic-input \
  --output "$TEST_ROOT/output"
python3 skill/scripts/query.py --manifest "$TEST_ROOT/output/manifest.jsonl" \
  --query 'report v1.txt'
python3 skill/scripts/search.py --index "$TEST_ROOT/output/search_index.jsonl" \
  --query '逐字节相同'
python3 skill/scripts/archive.py --input skill/examples/synthetic-input \
  --work "$TEST_ROOT/work" --output "$TEST_ROOT/output"
python3 skill/scripts/verify.py --input skill/examples/synthetic-input \
  --output "$TEST_ROOT/output"
python3 skill/examples/test_regression.py
```

## 退出状态与关键计数

| 操作 | 实际退出状态 | 结果 |
|---|---:|---|
| 最终第一次 archive | 0 | complete；7 个 committed |
| 第一次 verify | 0 | pass；159 项检查，0 失败 |
| 最终第二次 archive | 0 | complete；7 个 already_committed_identical；0 个新源提交 |
| 第二次 verify | 0 | pass；162 项检查，0 失败 |
| query `report v1.txt` | 0 | 1 个匹配；manifest 行与版本证据 locator 可追踪 |
| search `逐字节相同` | 0 | 2 个匹配；新版报告与 exact_alias 均定位到第 2 行 |
| ZIP 目检/CRC | 0 | 16 个成员；`ZipFile.testzip()` 返回 None |
| 独立 RESTORE 代码块 | 0 | 不导入 Skill；CRC、路径、大小、SHA-256 通过并解压到临时 restored/ |
| 缺源 archive | 1（预期） | partial；`required_source_missing`，有恢复说明 |
| 缺源 verify | 0 | 对实际存在文件和包结构 160 项检查通过；不将缺源改为 complete |
| 截断 ZIP verify | 1（预期） | result 被降为 partial 并记录 external_verification_failed |
| 元数据竞争值回归 | 1（预期） | 2 条断言均保留；字段 value=null+conflict；partial |
| 版本环回归 | 1（预期） | 2 条环边均保留并标记 in_cycle；partial |
| 伴随目录相对引用 + UTF-16 | 0 | match_basis=sidecar_relative；正文检索 1 命中 |
| 全量回归脚本 | 0 | 6 组测试全部 pass |

最终主用例：manifest 45 条（含目录、2 个控制文件和 7 个材料），7/7 源哈希与归档一致，1 组 exact_alias，1 条显式版本关系，9 条元数据断言，7 个支持文本文件全部建立行索引，7/7 合同字段有值，0 个 error issue。最终包 SHA-256 为 `d284f3968b8a1e0d4ee80dcc0e3b0244f24776809ec0b1c51b5cca5e3e1e3ca7`。

## 确定性与包目检

同目录第二次运行与两个独立干净输出目录生成的 `handoff.zip` 均逐字节一致。对 `manifest.jsonl`、`metadata_ledger.jsonl`、`relations.json`、`search_index.jsonl`、`archive_contents.json`、`transaction_plan.json`、`issues.json`、`handoff.zip` 做 clean-run `cmp` 全部通过。

ZIP 目检成员：

1. `HANDOFF.md`、`RESTORE.md`、`manifest.jsonl`、`archive_contents.json`；
2. `transaction_plan.json`、`issues.json`、`metadata_ledger.jsonl`、`relations.json`、`search_index.jsonl`；
3. 7 个 `archive/project-A/...` 文件（含深层与 Unicode 路径）。

共 16 个成员，compression type 均为 8（ZIP_DEFLATED）。当次 committed/already 动作留在包外 `operations.jsonl`，避免轮次动作破坏包字节收敛。逐成员大小和 SHA-256 见 `synthetic-output/archive_contents.json`；完整第二次检查结果见 `verification.json`。

## 保留的文本证据

- `synthetic-output/`：第二次主用例的文本输出、7 个文本归档副本、query/search 结果及 archive_contents/verification；不含 ZIP。
- `synthetic-edge-output/`：缺源用例的 manifest、issues、audit、result、verification 选定快照；不含 ZIP 和重复归档副本。
- `regression.json` 不作为提交资源；测试脚本可在任意临时目录复跑并输出等价 JSON 摘要。

这些文本是本地运行证据快照。事务计划只记录逻辑运行角色，不嵌入作者主机路径；`verification.json` 的 `output_root` 是当次临时运行位置，不是脚本依赖。正式运行时按 `/input`、`/app/work`、`/app/output` 重新生成。
