# 案例适配器契约

适配器是运行配置文件，不是预写答案。它只声明真实材料的位置、案例约束和已发生的检索行为。

```json
{
  "case_id": "actual-case-id",
  "subscription": {"topic": "actual scope", "query": "actual query"},
  "window": {"start": "2026-01-01T00:00:00Z", "end": "2026-01-08T00:00:00Z"},
  "previous_snapshot": "/input/previous.json",
  "current_sources": ["/app/work/crossref-response.json"],
  "network_search_performed": false,
  "search_log": [],
  "requires_external_delivery": false,
  "output_contract": {}
}
```

## 当前记录常用字段

脚本可直接读取规范化记录或 Crossref/EuropePMC 响应。转换其他来源时，使用 `items` 数组，每项只写实际存在的字段：

| 规范字段 | 含义 | 常见来源字段 |
|---|---|---|
| `doi` / `DOI` | 当前记录 DOI | Crossref `DOI`、EuropePMC `doi` |
| `arxiv_id` | 含版本的 arXiv ID | 来源显式字段 |
| `title` | 标题字符串或单元素数组 | `title` |
| `author` / `authors` | 作者对象或字符串数组 | Crossref `author` |
| `authorString` | 作者字符串 | EuropePMC |
| `indexed_at` | 入库/导入时间 | `created`、`indexed`、`firstIndexDate` |
| `published_at` | 发表时间 | `issued`、`firstPublicationDate` |
| `version` | 当前版本 | arXiv `vN` 或来源版本字段 |
| `type` / `is_preprint` | 文献类型 | 来源明确类型 |
| `update_type` / `status` | 更新或撤稿状态 | 来源明确标记 |
| `relation` | 更新关系 | Crossref `relation` / `update-to` |
| `url` | 来源 URL | 原始响应 |

`source` 和 `source_locator` 可由适配器写入；脚本也会以文件路径和数组位置生成定位。转换过程中不能合成摘要、DOI、日期、作者、引用数、版本关系或撤稿状态。

## 结果字段

- `events`：所有工作簇事件及逐源证据。
- `new_publications`：基线可用且未匹配的新增工作。
- `version_updates`：版本更新、预印本转正式版、撤稿更正的合集。
- `excluded`：窗外记录及理由。
- `notifications`：本地待投递记录，不表示已经外发。
- `sources`：文件角色、读取状态、记录数和 SHA-256。
- `change_records`：身份簇和归一化决策。
- `uncertainty`：缺失、冲突、失败、权限与外发限制。
- `replay`：算法版本、命令、输入散列与窗口。

若原案例的 `output_contract` 使用其他名称，脚本按名称映射常见别名；Agent 必须逐字段复核。任何不能从实际结果支持的字段保持空值，并在 `uncertainty` 中说明。
