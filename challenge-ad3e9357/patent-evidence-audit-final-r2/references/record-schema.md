# audit_record.json 工作记录结构

脚本入口是 `scripts/audit_case.py`。`init` 生成模板；Agent 将实际查询与核验结果填入同一文件，再运行 `finalize`。所有列表默认为空，空列表不代表已经查过。

## 顶层字段

| 字段 | 类型 | 内容 |
|---|---|---|
| `synthetic_example` | boolean | 仅合成示例为 true；正式运行保持 false |
| `case_id` | string | 与 case.json 逐字一致 |
| `scope` | object | 科研问题、辖区、时间边界、所需权利要求版本 |
| `queries` | array | 每次实际执行的查询及异常 |
| `candidates` | array | 纳入、排除和待定候选 |
| `evidence` | array | 可逐字复核的证据单元 |
| `families` | array | 观察到的族成员和关系 |
| `legal_status` | array | 分辖区的状态或 unknown |
| `claims` | array | 分版本权利要求文本证据 |
| `omissions` | array | 未查库、未覆盖时间段、漏检风险及原因 |
| `uncertainty` | array | 缺失、冲突、权限及其他限制 |
| `change_records` | array | 每次增量修改的时间、内容和原因 |
| `sources` | array | 由脚本按输入文件重算，不手工伪造 |
| `coverage_requirements` | array | 任务分解出的覆盖义务及 required 标记 |
| `coverage_matrix` | array | 覆盖义务到查询、候选、证据、遗漏的闭环 |
| `dedup_report` | array | 稳定标识去重依据、保留候选、来源与冲突 |

## queries

每项至少包含：

```json
{
  "query_id": "Q1",
  "database": "实际数据库或提供材料",
  "exact_query": "逐字检索式；无检索式则说明号码定位操作",
  "query_date": "YYYY-MM-DD",
  "filters": {"jurisdiction": ["US"]},
  "outcome": "hits | empty | rate_limited | permission_denied | interface_error",
  "hit_count": 1,
  "raw_response_path": "相对于 /app/work 的获准留存响应，或 null",
  "access_class": "green | yellow | red",
  "coverage_limit": "零命中或接口异常时必填"
}
```

数据库版本和 URL 分别用可选字段 `source_version`、`url` 记录。计划但未执行的查询不能标为 `hits` 或 `empty`，应使用 `not_run` 并在 omissions 说明。

重复合并规格时，覆盖要求按 `coverage_id` 取并集；候选/证据 ID 与保留的外部记录冲突时，新生成 ID 确定性追加 `-Rnn`，查询、候选、证据和去重报告中的引用同步更新。

本地引擎另写 `track`、`coverage_ids`、`candidate_ids`、`evidence_ids`。`hit_count` 是原始来源记录命中数，去重后的候选数可能更少；两者不得混用。

## candidates

```json
{
  "candidate_id": "C1",
  "document_id": "本案稳定 ID",
  "document_kind": "patent | paper | other",
  "title": "来源中的标题",
  "identifiers": [
    {"raw": "原始号码", "normalized": "规范号码", "role": "publication", "kind_code": "A1"}
  ],
  "metadata": {"publication_date": null, "applicants": [], "ipc": [], "cpc": [], "doi": null},
  "relevance": {"matched_concepts": ["概念"], "rationale": "为什么相关/不相关"},
  "screening": {"decision": "include | exclude | uncertain", "reason": "可复核理由"},
  "evidence_ids": ["E1"]
}
```

排序是可选的；如提供 `rank`，还要在相关性对象中提供 `ranking_factors`，不能给没有计算依据的数值分数。

本地引擎还写 `matched_query_ids`、`provenance`、`duplicate_group`、`missing_metadata`。`provenance` 保留每个合并来源的路径、范围、哈希、角色、版本和访问级别；`duplicate_of` 不用于凭空建立同族关系。

## evidence

```json
{
  "evidence_id": "E1",
  "source_path": "相对于 /input 的文件路径",
  "sha256": "原文件 SHA-256",
  "field": "title | abstract | claim | family_link | legal_event | ...",
  "quote": "逐字引文",
  "locator": {"page": 1, "char_start": 0, "char_end": 12},
  "source_role": "official_facsimile",
  "retrieved_at": "YYYY-MM-DD",
  "source_version": "文献版本或数据库版本；未知为 null",
  "access_class": "green",
  "license_note": "本次可展示范围",
  "extraction": {"method": "provided_text | pdftotext | ocr", "text_path": null},
  "raw_response_path": null
}
```

字符区间采用 Python 的 UTF-8 解码字符串索引，`char_end` 不含在区间内。PDF 的 `text_path` 相对于 `/app/work`，页码从 1 开始；`char_start/end` 相对该提取文本。工作目录提取文本也可用 `source_base="work"` 与 `source_path="extracted/..."` 定位。重复引文允许存在，但每条必须有精确区间。`red` 证据的 `quote` 必须为空且 `raw_response_path=null`。

带 `candidate_id`/`query_id` 的证据必须引用存在的记录；同时声明两者时，该候选必须出现在对应查询的 `candidate_ids` 中。查询不能因已链接候选而省略任一检索证据 ID。

## families、legal_status、claims

- family：`group_id`、`family_basis`、`member_ids`、`evidence_ids`、`completeness`。观察关系时最后一项固定为 `observed_only`。
- legal status：`document_id`、`jurisdiction`、`status`、`event_date`、`as_of`、`evidence_ids`、`note`。`unknown` 允许证据列表为空，但 note 必须明确未核验事项。
- claim：`claim_id`、`document_id`、`version_label`、`claim_numbers`、`evidence_ids`、`comparison_to`、`scope_relation`。范围关系只取 `same_text`、`different_text`、`unknown`。
- omission：`omission_id`、`coverage_ids`、`status`、`resolution`、`followup_query_ids`。状态只取 `open`、`accepted_empty`、`resolved`；`resolved` 必须至少有一个成功执行的后续查询。

## 状态判定

`finalize` 对任何审计问题生成 `partial` 并返回 1，结果仍写入 `/app/output/result.json`。只有查询、候选、筛选、证据及所声明族/状态/权利要求均通过检查时才返回 `ok`。这是一种交付完整性检查，不是全球检索穷尽性或法律意见。
