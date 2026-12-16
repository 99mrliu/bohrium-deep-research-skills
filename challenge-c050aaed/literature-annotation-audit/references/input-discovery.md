# 输入发现与证据规则

## 固定路径

- 只读事实源：`/input/case.json`、`/input/task.md` 及其实际材料树。
- 可写工作区：`/app/work`；工具只把变更应用到 `/app/work/repaired_library`。
- 最终交付：`/app/output`，含 `result.json`、审计 JSON/JSONL/Markdown 和 `repaired_library/`。
- 不得把素材目录名当成内容事实，不得假设存在 PDF、Zotero 账号、出版商修订或语义金答案。

先完整读取 task 和 case，再递归盘点实际文件。根级 `case.json`、`task.md` 标为 control，只读取，不复制进修复库；其余普通文件标为 material。每个文件记录相对路径、字节数、SHA-256、权限 mode、可读性和 hash 状态；目录也记录权限。符号链接不跟随并进入 issues。哈希失败、权限不足、缺失文件、无法判断和语义无证据是不同状态，不互相替代。

## 内容判定

1. **重复**：仅相同 SHA-256 的文件进入 duplicate group。同名、相似标题、相邻目录、相近文本都不足以证明重复；不自动删除重复文件。
2. **版本**：明确 administrative version note 优先于文件名、日期或 Agent 推断。计划中必须给出来源相对路径、1 起始行号范围和逐字 quote；`plan` 会回读原文、保存 captured_text 和来源 SHA-256。文件名中的 `v2/latest/final` 本身不构成版本关系。
3. **冲突**：互相矛盾的 supersedes 指令、hash 前置条件不符、目标已存在且内容不同，都进入 issues/conflict，不静默选边。
4. **别名**：只创建带目标路径、目标 SHA-256 和管理证据的 UTF-8 JSON 指针，不创建 symlink，不把 alias 当作新论文版本。
5. **问题/检索**：可以交付文件索引和来源证据；没有逐字证据的问题保持 `insufficient_evidence`、`answer: null`。不得从题目标签或文件名生成论文结论。

## Agent 转换文本说明

脚本有意不猜自然语言。Agent 应阅读管理说明，把明确操作转换成 `plan.json`；把不支持、歧义、缺字段或冲突保留为原始操作或显式 issue，让 `plan` 拒绝并记录。行号必须按实际 UTF-8 文件重新核对，不能照抄其他案例。

官方输入可能含 JSON/CSV 管理操作。JSON 可直接审阅后映射到 plan；CSV 需 Agent 按表头逐行转换，保留原 CSV 路径及行号作为版本/alias 证据。未知列或动作不得忽略，应进入 issues。常见操作及最小字段见 `plan-schema.md`。
