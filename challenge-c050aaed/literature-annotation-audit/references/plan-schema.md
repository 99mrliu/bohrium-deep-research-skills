# Plan schema（v1）

原始 plan 是 UTF-8 JSON object：`{"case_id": "...", "operations": [...]}`。`plan` 子命令只输出通过校验的操作；拒绝项成为 `operation_rejected` issue，apply 只接受验证后的 plan。所有路径均为 POSIX 风格相对路径，拒绝绝对路径、`..`、反斜杠、NUL 和 symlink 逃逸。`op_id` 仅允许字母、数字、点、下划线、连字符且必须唯一。

## 操作

| op | 必需字段 | 行为与防护 |
|---|---|---|
| `copy` | `source`, `target`, `expected_source_sha256` | work mirror 内复制；源 hash 必须匹配；目标不静默覆盖。 |
| `restore` | 同上 | 从只读 input 的明确备份恢复到 mirror；input 仍不写。 |
| `move` | 同上 | mirror 内 rename/move；目标已存在则冲突；记录逆向恢复项。 |
| `alias` | `alias_id`, `target`, `alias_path`, `evidence` | 写 JSON 指针；目标必须实际存在；可选 `expected_target_sha256` 控制指针文件覆盖。 |
| `version_link` | `from`, `to`, `relation`, `authority`, `evidence` | 仅登记关系，不移动文件。relation 为 `supersedes` / `predecessor_of` / `version_of`；authority 必须为 `administrative`。 |
| `write_text` | `target`, `content` | 仅 `.json/.jsonl/.md/.txt/.csv`；JSON/JSONL/CSV 做格式检查。已存在且不同内容时必须给 `expected_target_sha256`。 |
| `json_patch` | `target`, `expected_target_sha256`, `updates` | 仅 patch JSON object 的既有父路径。每个 update 含 object-key `path` 数组和 `value`；可加 `expected`、`expected_exists` 做前置约束。 |
| `rebuild_index` | `target` | 生成 `.json` 全量索引或 `.jsonl` 文件记录；索引排除自身，包含文件 hash/权限、alias、版本关系，不生成语义答案。可选 `expected_target_sha256`。 |

未列出的 op（例如按标题合并、OCR 推断、联网查询出版商、语义回答）不会执行。请保留它们以生成 issue，或改写成受支持且证据充分的明确操作。

## Evidence object

```json
{
  "source_path": "admin/version-notes.md",
  "line_start": 2,
  "line_end": 2,
  "quote": "drafts/v2.txt supersedes drafts/v1.txt"
}
```

`quote` 必须逐字包含于所引用行。验证后追加 `captured_text` 和 `source_sha256`。管理说明之间矛盾时相关版本关系被拒绝并报告，不按文件名猜测。

## JSON patch 示例

```json
{
  "op_id": "metadata-001",
  "op": "json_patch",
  "target": "metadata/item.json",
  "expected_target_sha256": "<64 lowercase hex>",
  "updates": [{
    "path": ["item", "status"],
    "expected": "active",
    "value": "recovered"
  }]
}
```

这只适用于管理元数据，不可用来补造 DOI、论文标题、作者、出版商版本或科学结论。content/hash 可从实际输入得到，未知值保持未知。
