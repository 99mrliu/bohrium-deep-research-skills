# Ledger、Structure 与审计约定（v2）

本文件是约定式 schema，不声称是外部 JSON Schema 标准。所有文件 UTF-8；数值建议用 JSON 字符串。

## 1. Ledger

```json
{
  "schema_version": "2.0",
  "claims": [],
  "uncertainties": []
}
```

`claims` 非空；`uncertainties` 每项含 `type`（conflict/gap/semantic_review/other）、`description`，建议含 `id`、`related_claims`、`status`。冲突/缺口必须登记，不能只在正文暗示。

## 2. Claim 必备字段

| 字段 | 要求 |
|---|---|
| `id` | 稳定唯一，匹配 `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}` |
| `text` | 正文论断的简明语义表述 |
| `manuscript.locator` | `章节 > 段落`；章节必须是实际 Markdown 标题 |
| `manuscript.match` | `claim_id` 或 `exact_text` |
| `manuscript.exact_text` | exact_text 模式必填，正文逐字片段 |
| `min_occurrences` / `max_occurrences` | 闭区间；min 默认 1 |
| `source.path/quote/line_start/line_end` | 实际 UTF-8 材料、逐字 quote、1-based 含端点行区间 |
| `support_type` | direct/derived/interpretation/background/other |
| `strength` | descriptive/associational/causal/mechanistic/speculative 等，与证据资格一致 |
| `scope` | 人群、条件、时间、比较基准、公式边界和不可外推范围 |
| `evidence_mode` | observational/correlational/randomized_experiment/intervention/unknown 等 |
| `support_rationale` | Agent 的语义支撑理由，不能用 quote 命中替代 |
| `alignment` | 见下 |
| `citation_keys` | `structure.citations` 中的稳定键数组，可为空 |

`alignment` 必须含四个非空字符串：

- `claim_component`：正文中需要被支撑的组成部分；
- `evidence_component`：来源中实际对应的组成部分；
- `inference`：直接转写、算术派生、保守重述或基于设计的限制等；
- `limitations`：该论断不能说明什么。

direct 的 `inference` 必须为 `direct_transcription`，derived 必须为 `arithmetic_derivation`，interpretation 不得使用这两种推理。脚本只检查字段存在和类型冲突，不能判断论证是否真的成立。

## 3. Direct 与 Derived

Direct 数值检查：

```json
{
  "source_number": "18.0", "manuscript_number": "18.0",
  "source_unit": "mg/L", "manuscript_unit": "mg/L",
  "tolerance": {"absolute": "0", "relative": "0"}
}
```

脚本要求 source 数值/单位出现在该 claim 的 quote 中，manuscript 数值/单位出现在该 claim 的正文片段中；不能从稿件其他 claim 借数字。数值容差为 `|a-b| <= max(absolute, relative*|b|)`，单位去首尾空白后一致。

Derived 必须有 `derivation`：

- `expression`：1–500 字符，仅变量、数字、`+ - * /`、一元正负和括号；AST 白名单 + Decimal，无 eval/exec。
- `inputs`：1–64 个变量，每项含 `value`、`unit` 和独立 `source`；逐一核对 quote 中的数值/单位。
- `expected`、`manuscript_number`、`result_unit`、`manuscript_unit`、`tolerance`。
- 分别比较 computed↔expected 与 computed↔manuscript；单位只查一致性，不做量纲推导。

## 4. Structure 与引用

```json
{
  "required_sections": [
    {"heading": "Abstract", "min_claims": 0},
    {"heading": "Results", "min_claims": 2},
    {"heading": "References", "min_claims": 0}
  ],
  "required_reference_fields": ["authors", "year", "title", "container", "doi_or_url"],
  "citations": {
    "R1": {
      "authors": "...", "year": "...", "title": "...",
      "container": "...", "doi_or_url": "...",
      "verification": "supplied_metadata"
    }
  }
}
```

- 每个必需标题在实际 Markdown 中恰好出现一次；章节按正文实际出现的 claim 标记/精确文本计数，不按 locator 声明计数。
- `[R1]` 必须出现在被支撑 claim 的正文片段及 `## References` 条目中。
- References 条目须包含登记的作者、年份、题名、容器和 DOI/URL（忽略 Markdown 强调符、空白和文本字段大小写；DOI/URL 保持大小写）；缺项报 `REFERENCE_METADATA_MISMATCH`。
- 所有正文引用键都必须在登记表中；未登记键报错。
- `verification` 可为 `supplied_metadata`、`externally_verified`、`unresolved`。unresolved 产生 warning、进入 uncertainty 并导致 partial。
- 元数据存在不证明文献真实；Agent/人工仍须查证。

## 5. 修改记录

`change_records` 必须为非空列表。实质修改每项含：

```json
{
  "change_type": "revision",
  "location": "Discussion > limitation",
  "before": "...",
  "after": "...",
  "reason": "...",
  "claim_ids": ["C-LIMIT"]
}
```

无实质修改时用 `{"change_type":"none","description":"真实说明"}`。脚本检查类型、必填字段、claim id 必须为已有字符串、前后文不得相同、after 文本须出现在 location 的实际章节中，以及 location 章节与关联 claim 的 locator 章节一致。跨章节修改应拆成多条记录。

## 6. Result 与状态

case 根含 `case_id`（或 `id`）和对象型 `output_contract`；fields 根为对象。递归保留合同全部键：缺键、null、空字符串、`PENDING` 写 `PENDING`、记错误并 partial。额外 fields 不写入 result，列在审计中。

即使合同未列出，`sources` 与 `change_records` 也是必填；`uncertainty` 合并 fields 与审计发现。最终 result 另有 `status=complete|partial`、布尔 `partial` 和 `_audit`。`_audit` 是保留键，合同不得使用。

audit status：错误为 fail；无错误但 causal overstatement 或 unresolved citation 为 partial；其他 warning 为 pass_with_warnings；否则 pass。strict 对任何 partial 退出 2，并仍写出三份产物。

## 7. 边界

精确匹配和结构检查不证明语义支撑、引用真实性、研究设计或结论可推广。References 元数据检查是规范化文本对应，不证明文献真实，也不替代作者格式转换。行号依赖文本版本；因果词扫描是启发式；脚本不做 OCR、外部文献验证、统计方法选择或量纲分析。
