# 答案、回链、冲突与最终输出合同

## 1. 三个阶段

1. **bootstrap**：从 `/input/case.json` 建立 `/app/output/result.json` 的部分结果骨架，防止长时间处理或崩溃后没有可交接结果。
2. **audit**：读取 `/app/work/native_index.json` 和草稿，生成独立审计报告；通过前不覆盖早期部分结果。
3. **finalize**：重新审计草稿，补齐原始输出字段、附加定位与字符跨度，生成来源、论断回链、冲突和覆盖报告，最后原子替换 `result.json`。

运行时中间文件放 `/app/work`，正式结果和需要交接的清单放 `/app/output`。不要修改 `/input`。

## 2. 草稿接口

以下为接口示例，不是正式案例答案：

```json
{
  "case_id": "来自 case.json",
  "summary": "实际摘要或诚实缺证说明",
  "answers": [
    {
      "question": "问题原文",
      "answer": "答案原文",
      "citations": [
        {
          "evidence_id": "ev_实际索引值",
          "quote": "实际证据单元的连续原文",
          "claim_ids": ["claim-1"]
        }
      ],
      "claims": [
        {"id": "claim-1", "text": "这一条关键论断", "citation_indices": [0]}
      ]
    }
  ],
  "status": "complete",
  "uncertainty": [],
  "errors": [],
  "change_records": []
}
```

`locator` 可以省略，审计会从 evidence ID 复制；若提供则必须完整相等。`char_start`/`char_end` 也可以省略，由审计计算；若提供则必须与 quote 在单元中的首个精确位置一致。最终 `sources`/`verified_sources` 自动保留 path、SHA-256、locator 和字符跨度。

每个 evidence 型 answer 都必须保留非空 `question`、`answer` 与 `claims`，不能只在段尾堆放引文。`claim.citation_indices` 是必需的正整数列表；`citation.claim_ids` 可选，但若出现必须指向已声明 claim，并与 `citation_indices` 双向一致。只有 `no_evidence`/`insufficient_evidence`/`unanswerable`/`abstained` 且无有效引文的缺证回答不要求 claims。

若 `case.json` 显式声明问题（根或 `metadata`/`task`/`workorder`/`input` 中的 `questions`、`requested_questions` 或 `queries`），answer 保留 `question` 原文，并用 `question_ids` 列表或单数 `question_id` 回指声明 ID。审计拒绝遗漏问题或未知 ID；不会从 task 自由文本猜测问题。

## 3. 冲突合同

冲突写在 answer 的 `conflicts` 列表中。每个冲突至少两个 side，每个 side 必须有文本和有效 `citation_indices`：

```json
{
  "id": "conflict-1",
  "topic": "当前有效版本",
  "sides": [
    {"id": "side-a", "text": "版本 A", "citation_indices": [0]},
    {"id": "side-b", "text": "版本 B", "citation_indices": [1]}
  ],
  "resolution": {
    "status": "unresolved",
    "reason": "缺少可判定版本的行政规则"
  }
}
```

- `resolved` 必须有非空 `rule`、存在的 `selected_side_id` 和有效 `rule_citation_indices`；规则本身必须由通过审计的材料引文支持。
- `unresolved` 的 `resolution` 自身必须有非空 `reason` 或 `uncertainty`，说明该冲突的专属缺口；同时在 answer.uncertainty 或顶层 uncertainty 中明示。只有无关的全局免责声明会被拒绝。
- 双方 side 都至少有一条通过 quote/locator/hash 审计的来源。
- 机械审计不判断冲突是否真实，只检查结构、引用与回链；Agent 必须读取原文判断是否存在矛盾。

## 4. 缺证合同

缺证 answer 可设 `status: "no_evidence"`（或 `insufficient_evidence`/`unanswerable`/`abstained`）和 `citations: []`，但必须有非空白 `evidence_gap.missing` 与 `evidence_gap.searched`。列表项也不能全部为空白。缺证状态同时携带 citations 会报 `conflicting_answer_status`。合规缺证计入 `summary.abstained_answers`，可审计通过且不要求伪造来源。

## 5. 根元数据回链

根 `case.json` 不属于材料 evidence units。版本规则若直接来自根元数据，使用：

```json
{
  "case_metadata_refs": [
    {"path": "case.json", "pointer": "/metadata/version_rule", "quote": "目标标量的完整原文"}
  ]
}
```

pointer 按 RFC 6901 解析，quote 必须精确等于目标标量（字符串）或该标量的规范化 JSON 词形。报告写入 `case_metadata_ref_report`。它不能冒充材料 evidence ID；材料中的行政说明仍应使用正常引文。

## 6. 原始 `output_contract`

支持字典映射、字段列表和 `{"fields": ...}` 包装；字段条目可用 `name`/`field`/`key`/`id`。`case_id` 总是额外存在。无法识别的条目、缺失字段或 null 值会保留并导致 partial。

## 7. 审计判定

### 引文级

- evidence ID 缺失、未知或重复；
- quote 缺失、纯空白或不精确；
- `char_start`/`char_end` 与 quote 跨度不一致；
- locator、path 或 SHA-256 不一致；
- 当前源不可读、越界、变成符号链接或哈希已变化。

### 论断、冲突与覆盖

- evidence 型 answer 缺非空 `question`/`answer`/`claims`；
- claim ID/文本/索引无效、重复、越界或映射不一致；
- claim 没有任何有效来源；
- 冲突 side 不足、无有效来源、resolution 无效，或未解决冲突缺少专属 reason/uncertainty/全局 uncertainty；
- 显式声明的问题未回答，或 answer 的 `question_id`/`question_ids` 指向未知 ID；
- 根元数据引用路径、pointer 或 quote 无效；
- coverage 报告逐文件公开证据单元数、已引用单元数、抽取状态和未引用文件，并公开目录清单、逐 answer 的 `answer_coverage`、证据缺口及显式问题覆盖；保留整数 `answers` 计数以兼容既有读取方。未引用只表示覆盖观察，不自动推断遗漏。

`semantic_entailment.checked` 永远为 `false`。`status: pass` 只表示机械证据完整性检查通过。

## 8. 最终状态

### `complete`

合同字段非空、case_id 可用、草稿无错误且不声明 partial、审计 pass、索引至少一个证据单元、支持格式材料无读取/抽取错误、索引顶层无错误。已解决或诚实呈现的未解决冲突本身不强制 partial；后者必须带 uncertainty。

### `partial`

任一上述条件不满足。`finalization_issues` 给出机器可读原因。不能为追求 complete 删除错误、虚构字段或隐去冲突。

## 9. 退出码

| 命令 | 0 | 1 | 2 |
|---|---|---|---|
| bootstrap | 骨架已写入 | 不使用 | 案例读取或输出写入错误 |
| audit | pass | 引文/结构审计 fail，报告已写入 | 致命参数、读取或写入错误 |
| finalize | complete | partial，结果已写入 | 致命索引/草稿/写入错误 |

native_index 可返回 0 而索引自身为 partial；必须看 JSON，不能只看进程退出码。

## 10. 恢复顺序

1. 修路径、JSON 语法和输出目录权限。
2. `quote_mismatch`/`quote_blank` 回到同一 evidence unit 复制非空白原文。
3. `locator_mismatch` 删除草稿 locator 让审计附加，或完整复制。
4. `stale_evidence` 重新索引，更新 evidence ID、quote、locator、字符跨度和 claim/冲突索引。
5. claim/冲突索引错误按报告修正双向映射，不改审计报告。
6. unreadable/no_text/unsupported 说明缺口并请求可读副本或人工核对，不绕过权限。
7. 每次修改后重新 audit，再 finalize。
