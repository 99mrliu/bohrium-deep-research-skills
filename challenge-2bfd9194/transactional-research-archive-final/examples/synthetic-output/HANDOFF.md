# 归档交接

这是事务化归档交接包。先阅读 `RESTORE.md`，再用 `manifest.jsonl` 与 `archive_contents.json` 做独立校验；不要依据文件名判断版本或重复。

- `archive/`：每个可读实际材料的独立归档副本；相同内容的异名文件以 `exact_alias` 关联，但所有源路径和映射均保留。
- `manifest.jsonl`：控制文件、目录、普通文件、符号链接/缺失项的逐项记录。只有伴随表明确给出的元数据进入 `metadata`；`superseded_by` 必须带行政备注原文与 locator。
- `archive_contents.json`：ZIP 负载成员的大小与 SHA-256，以及自成员校验边界。
- 包内 `transaction_plan.json`、`issues.json`、`metadata_ledger.jsonl`、`relations.json` 和 `search_index.jsonl` 提供计划、失败恢复、字段级来源、版本图与可定位检索；包外 `operations.jsonl` 保留当次提交/复用动作。
- 包外 `audit.json`、`verification.json` 和 `result.json` 提供本次幂等、独立核验与合同状态；包内快照不重复写入会形成自引用的包哈希。

接手人应在另一目录执行恢复说明中的标准库校验。不要把“ZIP 已生成”等同于“任务 complete”；状态取决于源扫描、冲突、合同字段和包校验。该包不声称完成外部云上传或长期保存。
