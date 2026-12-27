# 合成示例与本地执行记录

> 本目录全部输入和输出都是**合成示例**，不是正式案例、预置答案或平台成绩。正式目录只含 UTF-8 文本。`handoff.zip` 是运行时二进制产物，已在临时运行目录真实生成和校验，但按提交规则未保留在正式 bundle；因此直接对 `synthetic-output/` 再运行 verifier 会因 ZIP 被有意排除而失败，应先按下述命令重新生成。

## 输入

- `synthetic-input/case.json`：7 个合同字段，包含嵌套 fields 描述。
- `synthetic-input/task.md`：一个版本证据查询问题。
- 7 个实际材料：旧报告、新报告、同内容异名副本、行政备注、伴随元数据 CSV、Unicode/特殊字符文件、深路径读数。
- `synthetic-agent_updates.json`：合成 QA、合同值、不确定性和变更补录；其中新版报告 SHA-256 为 `36843bd4f531e9286ded53d1e5b8f4667b27de283d8dffa1721de45be3a19c41`。
- `synthetic-edge-task_policy.json`：额外要求一个故意不存在的源，验证诚实 partial。

## 实际执行形式

在提交根目录的上一级工作区，以 `AGENT_WORK` 指向本题授权的临时 `agent-work` 目录执行；实际命令使用 `skill/scripts/...`，输入为 `skill/examples/synthetic-input`。

```bash
cp skill/examples/synthetic-agent_updates.json "$AGENT_WORK/final-work/agent_updates.json"
python3 skill/scripts/archive.py --input skill/examples/synthetic-input \
  --work "$AGENT_WORK/final-work" --output "$AGENT_WORK/final-output"
python3 skill/scripts/verify.py --input skill/examples/synthetic-input \
  --output "$AGENT_WORK/final-output"
python3 skill/scripts/archive.py --input skill/examples/synthetic-input \
  --work "$AGENT_WORK/final-work" --output "$AGENT_WORK/final-output"
python3 skill/scripts/verify.py --input skill/examples/synthetic-input \
  --output "$AGENT_WORK/final-output"
python3 skill/scripts/query.py --manifest "$AGENT_WORK/final-output/manifest.jsonl" \
  --query '报告 v1.txt' > "$AGENT_WORK/final-query-result.json"
```

边界用例另将 `synthetic-edge-task_policy.json` 复制为临时 work 下的 `task_policy.json`，使用独立的 edge work/output 运行 archive 和 verify。损坏包测试在临时目录复制完整输出，截断副本 ZIP 后运行 verify；没有改动正式输入或正式文本示例。

## 退出状态与关键计数

| 操作 | 实际退出状态 | 结果 |
|---|---:|---|
| 最终第一次 archive | 0 | complete；7 个 committed |
| 第一次 verify | 0 | pass；68 项检查，0 失败 |
| 最终第二次 archive | 0 | complete；7 个 already_committed_identical；0 个新源提交 |
| 第二次 verify | 0 | pass；71 项检查，0 失败 |
| query `报告 v1.txt` | 0 | 1 个匹配；manifest 行 5；版本证据行 4 |
| ZIP 目检/CRC | 0 | 11 个成员；`ZipFile.testzip()` 返回 None |
| 独立 RESTORE 代码块 | 0 | 不导入 Skill；CRC、路径、大小、SHA-256 通过并解压到临时 restored/ |
| 缺源 archive | 1（预期） | partial；`required_source_missing`，有恢复说明 |
| 缺源 verify | 0 | 对实际存在文件和包结构 69 项检查通过；不将缺源改为 complete |
| 截断 ZIP verify | 1（预期） | 4 项失败；result 被降为 partial 并记录 external_verification_failed |

最终主用例：manifest 48 条（含目录、2 个控制文件和 7 个材料），7/7 源哈希与归档一致，1 组 exact_alias，1 条显式版本关系，7/7 合同字段有值，0 个 error issue。最终包 SHA-256 为 `a89cd70273882b58d009c9794245340f5c7ef93cbdc45e0da9b42f49e48cb0c3`，大小 9466 字节；包操作在第二次运行为 `already_committed_identical`。

ZIP 目检成员：

1. `HANDOFF.md`
2. `RESTORE.md`
3. 7 个 `archive/项目A/...` 文件（含深层与 Unicode 路径）
4. `manifest.jsonl`
5. `archive_contents.json`

所有成员 compression type 为 8（ZIP_DEFLATED）。逐成员大小和 SHA-256 见 `synthetic-output/archive_contents.json`；完整第二次检查结果见 `verification.json`，操作状态见 `operations.jsonl` 和 `audit.json`。

## 保留的文本证据

- `synthetic-output/`：第二次主用例的文本输出、7 个文本归档副本、查询结果及 archive_contents/verification；不含 ZIP。
- `synthetic-edge-output/`：缺源用例的 manifest、issues、audit、result、verification；不含 ZIP 和重复归档副本。

这些文本是本地运行证据快照。事务日志中的绝对临时路径用于说明实际执行位置，不是脚本依赖；正式运行时按 `/input`、`/app/work`、`/app/output` 重新生成。

## final-r3 回归与确定性复跑

从 attempt 160238（70.00）基线恢复后，先在不改脚本的情况下运行新增回归：8 项中 6 项失败，证据覆盖空合同误造未知叶、不可读源稳定重跑误判、版本目标未限制为材料文件以及版本成环未拒绝。修正后同一套 **8/8 通过**，命令为：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_regression.py
```

三个独立 work/output 目录分别执行 archive→verify→archive→verify：全部 `complete`，7/7 材料、1 组别名、1 条显式版本关系、7/7 合同值，第二次均 `converged:true`；每次最终 verify 均为 **73/73**。三份 handoff.zip 逐字节相同，SHA-256 均为 `9212ef690616942cc9d847f0e4c84b525899774845327e4c6f74e066f742be29`（9437 字节）。缺 required source 边界补齐同一组合成补录后独立运行，archive 退出 1、result 为 `partial`、verify 退出 0（74/74），唯一 error 为 `required_source_missing`，重跑收敛但未伪报完成。以上均为本机合成回归事实，不是平台成绩。
