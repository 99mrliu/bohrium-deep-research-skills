# 答案、审计与最终输出合同

## 1. 三个阶段的文件

1. **bootstrap**：从 `/input/case.json` 建立 `/app/output/result.json` 的部分结果骨架，防止长时间处理或崩溃后没有可交接结果。
2. **audit**：读取 `/app/work/native_index.json` 和草稿，生成独立审计报告；通过前不覆盖早期部分结果。
3. **finalize**：重新审计草稿，补齐原始输出字段、附加定位、汇总来源与问题，最后原子替换 `result.json`。

运行时中间文件放 `/app/work`，正式结果和需要交接的清单放 `/app/output`。不要修改 `/input`。

## 2. 草稿的最小形状

以下为接口示例，所有文字均为接口说明，不是正式案例答案：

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
          "locator": {
            "path": "实际相对路径",
            "format": "json",
            "pointer": "/actual/pointer"
          }
        }
      ]
    }
  ],
  "status": "complete",
  "uncertainty": [],
  "errors": [],
  "change_records": []
}
```

`locator` 可以省略，审计会从 evidence ID 复制；若提供则必须完整相等。建议同时让最终 sources 保留 `path` 和 `sha256`，finalize 会自动生成经检查的 `sources` 与 `verified_sources`。

如果一条答案包含多个独立关键论断，应为每个论断配置能够直接核对的引用。仅在段尾堆放一批引用并不能解决对应关系；必要时应拆成多条 answer。

## 3. 原始 `output_contract`

### 字典映射

```json
{"summary": "摘要要求", "answers": "答案要求", "sources": "来源要求"}
```

键名就是必须保留的输出字段。

### 列表

```json
["summary", "answers", {"name": "sources"}, {"field": "uncertainty"}]
```

字符串或条目里的 `name`/`field`/`key`/`id` 是字段名。单键字典也可表示字段。

### fields 包装

```json
{"fields": ["summary", "answers"]}
```

或：

```json
{"fields": {"summary": "摘要要求", "answers": "答案要求"}}
```

解析保持首次出现顺序并去重，`case_id` 总是额外存在。无法识别的条目产生 `output_contract_item_unrecognized`，合同不是字典/列表时产生 `output_contract_missing_or_invalid`。缺失或值为 `null` 的字段会在最终 JSON 保留为 `null`，同时产生 `missing_output_field` 并降级。

## 4. 审计判定

### 引文级检查

- `evidence_id_missing` / `evidence_id_unknown` / `evidence_id_ambiguous`；
- `quote_missing` / `quote_blank` / `quote_mismatch`；
- `locator_mismatch`、`path_mismatch`、`sha256_mismatch`；
- `source_unavailable`：当前文件无法读取或安全定位；
- `stale_evidence`：当前整文件 SHA-256 与索引不同。

报告中的 `quote_exact` 只描述逐字子串关系；`locator_status` 为 `attached`、`matched` 或 `mismatched`；`stale` 为布尔值或无法判断前的 null。`valid` 只有全部检查通过才为 true。

### 结构级检查

- 证据型 answer 必须有非空 `citations` 列表；citation 必须是对象；
- 缺证 answer 可设 `status: "no_evidence"`（或 `insufficient_evidence`/`unanswerable`/`abstained`）和 `citations: []`，但必须有 `evidence_gap.missing` 与 `evidence_gap.searched`，分别说明缺什么和已查范围；字符串必须有非空白内容，列表/对象至少要有一个有意义的内容项，空字符串数组不算检索范围。缺任一项报 `missing_evidence_explanation` 或 `missing_search_scope`；缺证状态却同时带引文报 `conflicting_answer_status`；
- answers/citations 若出现必须是列表；
- 合规缺证回答计入 `summary.abstained_answers`，可审计通过且不要求伪造来源；完全没有证据型或缺证型可审计内容时为 `nothing_to_audit`。

`semantic_entailment.checked` 永远为 `false`。即使报告 `status: pass`，也只表示机械证据完整性检查通过。

## 5. 最终状态

### `complete`

同时满足：

- 合同字段均存在且非 null，`case_id` 可用；
- 草稿不是 partial/error/failed，且没有已记录错误；
- 审计 pass，没有无效、缺失或陈旧引文；
- 索引至少一个证据单元；
- 支持格式的常规材料没有 `error`、`partial`、`empty`、`not_attempted` 或读取失败；
- 索引顶层没有错误。

### `partial`

任何上述条件不满足，或草稿本身声明未完成。`finalization_issues` 给出机器可读原因，例如：

- `missing_output_field`；
- `citation_audit_failed`；
- `required_evidence_unavailable`；
- `empty_evidence_index`；
- `index_errors_present`；
- `draft_errors_present` / `draft_not_complete`。

不支持类型和符号链接会被保留为跳过记录；它们本身不自动证明必需证据缺失，但 Agent 必须判断其是否造成实际覆盖缺口并在 uncertainty 说明。即使机械条件全部满足，也不能把 `complete` 解释为科学真实性保证。

## 6. 退出码

| 命令 | 0 | 1 | 2 |
|---|---|---|---|
| bootstrap | 骨架已写入 | 不使用 | 案例读取或输出写入错误；尽可能已写部分结果 |
| audit | pass | 引文/结构审计 fail，报告已写入 | 致命参数、读取或写入错误 |
| finalize | complete | partial，结果已写入 | 致命索引/草稿/写入错误；尽可能保留部分结果 |

单文件抽取失败由 native_index 捕获并继续，所以 native_index 可返回 0 而索引自身为 `status: partial`；必须看 JSON，不能只看进程退出码。

## 7. 恢复顺序

1. 先修致命调用问题：路径、JSON 语法、输出目录可写性。
2. 对 `quote_mismatch` 回到同一 evidence unit 复制原文，不手工“纠正”引号或空白。
3. 对 `locator_mismatch` 删除草稿 locator 让审计附加，或从该单元完整复制。
4. 对 `stale_evidence` 重新运行 native_index，更新答案、evidence ID、quote 和 locator。
5. 对 unreadable/no_text/unsupported 说明缺失范围并请求可读副本、文本层或人工核对；不要绕过权限。
6. 对缺字段填入真实结果；确实无法得到时保留 null 和 partial。
7. 每次修改后重新 audit，再 finalize。不要编辑审计报告让它看起来通过。

## 8. 案例元数据引用

根 `case.json` 不属于材料 evidence units。若版本取舍直接来自根元数据，可在草稿额外使用：

```json
{
  "case_metadata_refs": [
    {"path": "case.json", "pointer": "/metadata/version_rule", "quote": "从该 JSON 字符串值精确复制"}
  ]
}
```

这些引用用于交代行政依据，但没有材料 evidence ID，不能通过材料 quote 审计。材料中的行政说明仍应正常使用 evidence ID 引用。若元数据与材料说明冲突，应同时呈现并记录不确定性，而不是静默选择一个。
