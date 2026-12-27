# 工作文件 JSON Schema（v1.1）

所有文件均为 UTF-8 JSON，不使用注释、NaN 或尾随逗号。ID 在同一个文件内唯一。建议 ID 分别为 `C001`、`E001`、`L001`、`P001`、`F001`；ID 只是稳定引用，不包含科学结论。

## 1. 共用 sentence location

```json
{
  "block_id": "S001-B00012",
  "quote": "必须从该 block 的 text 逐字复制的一个完整句子或句内连续片段。"
}
```

- `block_id` 必须存在于 `/app/work/blocks.json`。
- `quote` 非空；脚本仅在空白归一化后检查它是否为该块的连续子串。不能用跨块拼接、改写、省略号或仅章节名代替。
- 页码、章节和来源由脚本从 block 补入报告，Agent 不需猜页码。
- 这是基础正确性门，不代表语义关系成立。

## 2. claims.json

根对象必须含 `claims` 列表：

```json
{
  "claims": [
    {
      "claim_id": "C001",
      "type": "author_assertion",
      "core": true,
      "text": "作者主张的规范化短述，不替代原文 quote",
      "strength": "causal",
      "strong": true,
      "scope": "明确的人群、场景、时间、终点；若原文没有则写 none stated",
      "qualifiers": ["原文中的限定条件，逐字或忠实短述"],
      "limitations": ["与该主张同句或紧密相连的局限；没有则为空列表"],
      "location": {"block_id": "S001-B00002", "quote": "原文句子"},
      "grill": [
        {
          "category": "endpoint",
          "challenge": "一个具体反证或替代解释",
          "response": "已读材料如何回应；没有回应须明说",
          "verdict": "not_resisted"
        }
      ]
    }
  ]
}
```

字段规则：

| 字段 | 类型/枚举 | 规则 |
|---|---|---|
| `claim_id` | string | 必填、唯一 |
| `type` | `author_assertion`, `cited_view`, `hypothesis`, `limitation`, `control_expectation` | 必填；按言语角色而非句子真伪分类 |
| `core` | boolean | 是否影响论文核心结论；只有核心 `author_assertion` 被强制要求证据关系 |
| `text` | string | 必填；忠实短述，不扩大原意 |
| `strength` | `descriptive`, `associational`, `causal`, `universal`, `preventive`, `predictive`, `normative`, `unspecified` | 记录断言强度，不只是动词词形 |
| `strong` | boolean | 强断言人工标记；上述 causal/universal/preventive/predictive 也自动视为 strong |
| `scope` | string | 作者断言必填；没有范围写 `none stated` |
| `qualifiers` | list[string] | 保留 may、特定人群、随访时长、替代终点等；不得把别处的限定移植过来 |
| `limitations` | list[string] | 与该主张直接相关的局限；无则 `[]` |
| `location` | location | 必填，定位主张原句 |
| `grill` | list[object] | strong 主张必须 3–5 项且 category 不重复；其他主张可省略或 `[]` |

Grill 每项：`category` 为 `design / endpoint / scope / statistics / alternative / measurement` 之一，`challenge` 和 `response` 非空，`verdict` 为 `resisted / not_resisted / pending`。它是对抗测试记录，不是 findings 列表。被抵御的挑战不进入 finding；`not_resisted` 必须链接到该主张的 confirmed finding，否则构建器报 `unresisted_grill_unreported`。

### 非作者断言的保护

- `cited_view`：他人观点，引用不支持可以另审，但不能直接写成“作者自己的错误结论”。
- `hypothesis`：明确假设或设想，不要求已被本文结果证明。
- `limitation`：作者主动承认的边界，不因承认为局限而变成缺陷。
- `control_expectation`：实验设计中的预期对照或方向，不等于实际观察结果。

上述角色不能直接支撑 confirmed 作者缺陷。若实际所供 `cited_source` 与转述矛盾，可用 contradicts 边支撑专门的 `citation_support` finding；它审查的是引用归属，而不是把他人观点本身判为错误。

## 3. evidence_links.json

根对象必须含 `evidence_links` 列表，每条边同时描述证据节点和关系：

```json
{
  "evidence_links": [
    {
      "link_id": "L001",
      "claim_id": "C001",
      "evidence_id": "E001",
      "evidence_type": "own_result",
      "relation": "supports",
      "fit": "adequate",
      "transfer": ["none"],
      "summary": "证据内容的短述",
      "reason": "为什么该证据能支撑、限定或反驳主张，以及还缺哪一步推理",
      "location": {"block_id": "S001-B00020", "quote": "结果章节中的原句"}
    }
  ]
}
```

| 字段 | 规则 |
|---|---|
| `link_id`, `evidence_id` | 必填字符串；link_id 唯一，同一 evidence_id 可被多条边复用 |
| `claim_id` | 必须引用已有 claim |
| `evidence_type` | `own_result`, `own_method`, `cited_source`, `figure_table`, `assumption` |
| `relation` | `supports`, `qualifies`, `contradicts`, `pending_review` |
| `fit` | 核心作者主张的边必填：`adequate / partial / inadequate / unknown`；表示证据对主张强度与范围的适配，不只是有无引用 |
| `transfer` | 核心作者主张的边必填：`["none"]` 或 `strength/causal/endpoint/population/time` 的非空子集；`none` 不得与其他值并存 |
| `summary` | 证据短述，可为空但不能替代 quote |
| `reason` | 必填，解释推理作用；不能只写“相关” |
| `location` | 必填，证据原句位置 |

`qualifies` 用于范围、局限、边界条件；`contradicts` 是反向证据；`pending_review` 表示存在待核实关系而非已证实支撑。核心作者主张若只有 `contradicts`，仍算缺少所需的支撑/限定/待复核关系。主张块与证据块章节不同，脚本自动形成 `cross_section=true` 边。

核心主张若没有 `fit=adequate` 的 supports/qualifies 边，必须至少有一个链接该主张的 confirmed finding；否则报 `core_claim_unsupported_unreported`。这阻止“证据存在但强度不足”被静默当作已支撑。

## 4. reasoning_chains.json

根对象必须含 `reasoning_chains` 列表；每条核心 `author_assertion` 恰好一条链。

```json
{
  "reasoning_chains": [
    {
      "chain_id": "R001",
      "claim_id": "C001",
      "premise_link_ids": ["L001", "L002"],
      "bridge_assumptions": [
        {
          "assumption_id": "A001",
          "text": "从结果推到结论必须额外成立的假设",
          "status": "unresolved",
          "basis_link_ids": ["L002"]
        }
      ],
      "alternative_explanations": [
        {
          "alternative_id": "X001",
          "explanation": "同样符合结果但会推翻原强解释的机制",
          "disposition": "open",
          "basis_link_ids": ["L002"],
          "exclusion_basis": "若未排除，写明还缺什么；不得留空冒充已排除"
        }
      ],
      "scope_transfer": {
        "kinds": ["causal", "endpoint", "population"],
        "status": "unjustified",
        "justification": "说明迁移是否有证据；不能只写“相关”"
      },
      "verdict": "unsupported",
      "finding_ids": ["F001"],
      "summary": "一句话说明链条在哪闭合或断裂"
    }
  ]
}
```

- `premise_link_ids` 非空，且每条 link 必须属于同一 claim。
- `bridge_assumptions[].status`：`supported / unresolved / refuted`；supported/refuted 必须有 basis links。
- `alternative_explanations[].disposition`：`excluded / open / pending`；excluded 必须有 basis links 和具体 `exclusion_basis`。
- `scope_transfer.kinds` 与证据边 transfer 使用同一枚举；`status=justified/unjustified/pending`，`justification` 必填。
- `verdict=adequate/qualified/unsupported/pending`。adequate 不得同时存在 unresolved 假设、open/pending 替代解释或非 justified 迁移；unsupported 或 unjustified 迁移必须链接 confirmed finding。
- strong 主张至少一个桥接假设、一个替代解释，并显式声明非 `none` 的迁移。描述性同范围主张可以没有假设/替代解释，迁移写 `["none"]`。

## 5. promises.json

根对象必须含 `promises` 列表：

```json
{
  "promises": [
    {
      "promise_id": "P001",
      "promise": "引言承诺要分析或交付的内容",
      "location": {"block_id": "S001-B00008", "quote": "We will examine ..."},
      "required_delivery": ["method", "result"],
      "deliveries": [
        {
          "kind": "method",
          "location": {"block_id": "S001-B00014", "quote": "方法中实际兑现承诺的原句"},
          "note": "该句具体交付什么"
        }
      ],
      "notes": "范围、部分交付或缺失说明"
    }
  ]
}
```

- `required_delivery` 是 `method` 和/或 `result` 的非空子集；通常两者都需要。若承诺只要求方法，必须能给出来源理由。
- `deliveries[].kind` 可为 `method / result / discussion / supplement`；只有 required 中的 kind 会消除对应缺口。
- 每个 delivery 都需要有效 location。没有交付用 `[]`，不要编造“待补”句块。
- 脚本计算 `delivered_kinds`、`missing_delivery` 和 `delivered / partial / undelivered`。
- 每个真实缺口应由 finding 通过 `promise_ids` 引用并给出修改方案；否则矩阵仍显示缺口，但整体校验错误且 status=partial。脚本不会自动造 finding。

## 6. findings.json

根对象必须含 `findings` 列表；允许 `{"findings":[]}`。

```json
{
  "findings": [
    {
      "finding_id": "F001",
      "facet": "reasoning",
      "type": "evidence_gap",
      "status": "confirmed",
      "severity": "major",
      "location": {"block_id": "S001-B00002", "quote": "需要修改的原句"},
      "reason": "将设计、实际终点和主张之间的断裂写成可核对的理由",
      "claim_ids": ["C001"],
      "evidence_link_ids": ["L001"],
      "promise_ids": [],
      "severity_rationale": {
        "conclusion_impact": "high",
        "reasoning_break": "high",
        "repairability": "easy",
        "explanation": "为何是该等级；说明影响主结论与否及修复成本"
      },
      "revision": {
        "target_quote": "需要修改的原句",
        "action": "downscope 或 add_analysis 等具体动作",
        "replacement_text": "可直接替换且与证据强度一致的句子",
        "required_evidence": "若必须补证据则具体列出；无需则为空字符串",
        "completion_test": "怎样判断修改完成，包括需要出现的分析/限定",
        "verification_block_ids": ["S001-B00002", "S001-B00020"]
      }
    }
  ]
}
```

字段约束：

- `facet`：`fact_check / citation_support / method_design / statistical_report / reasoning / academic_norms`。
- `type`：`fact_error / evidence_gap / method_design / statistical_report / citation_support / normative_issue / reasoning_gap / cross_section_inconsistency / suggestion`。
- `status`：`confirmed / pending_review`。坏 block、缺 quote、quote 不匹配会降为 pending_review。
- `severity`：`critical / major / minor / suggestion`。`suggestion` 类型必须使用 suggestion 等级。
- `severity_rationale.conclusion_impact` 和 `reasoning_break`：建议 `high / medium / low / none`；`repairability`：`easy / moderate / hard`。三项及 explanation 均必填。
- `claim_ids / evidence_link_ids / promise_ids`：可空列表，但出现的 ID 必须存在。一个 finding 可连接多张图，体现跨章节依据。
- `reason` 必须基于已读原文和关系；不能用“可能不够充分”替代。
- `revision.target_quote` 与 `location.quote` 空白归一化后必须完全相同。
- `revision.action`、`completion_test` 必填；`replacement_text` 或 `required_evidence` 至少一项非空。可给两项。不能仅写“加强论证”。
- `revision.verification_block_ids` 必须列出至少一个有效 block，作为修改后回查原文/图表/结果的位置。
- confirmed finding 至少有一个有效 claim、evidence link 或 promise 锚点。`reasoning_gap` 必须同时有 claim 与 evidence link；claim-linked `evidence_gap` 也必须有 evidence link。
- `cross_section_inconsistency` 的 finding/claim/evidence 锚点必须覆盖至少两个章节，不能只凭一句摘要自称跨章节矛盾。

构建器按三项 rationale 给出推荐严重度：高影响+高断裂+hard 为 critical；高影响或高断裂为 major；其余实质问题为 minor；suggestion 保持 suggestion。不一致会留校验错误，Agent 应修正等级或解释字段后重跑。

## 7. review_meta.json

根对象：

```json
{
  "schema_version": "1.0",
  "summary": "基于实际 findings 与图谱的简短总体结论",
  "chunks": [
    {
      "chunk_id": "S001-C001",
      "status": "read",
      "blocks_reviewed": ["S001-B00001", "S001-B00002"],
      "notes": "本块实际核查内容或异常"
    }
  ],
  "sections": [
    {"section": "abstract", "status": "reviewed", "block_ids": ["S001-B00002"], "notes": "已核对"},
    {"section": "references", "status": "missing", "block_ids": [], "notes": "材料未含参考文献表，外部支持未核"}
  ],
  "facets": {
    "fact_check": {"status": "checked_clean", "block_ids": ["S001-B00020"], "notes": "实际检查范围"},
    "citation_support": {"status": "issues_found", "block_ids": [], "notes": "问题或核查边界"},
    "method_design": {"status": "checked_clean", "block_ids": [], "notes": ""},
    "statistical_report": {"status": "checked_clean", "block_ids": [], "notes": ""},
    "reasoning": {"status": "issues_found", "block_ids": [], "notes": ""},
    "academic_norms": {"status": "checked_clean", "block_ids": [], "notes": ""}
  },
  "cross_section": {
    "abstract_vs_body": {"status": "issues_found", "block_ids": [], "notes": "摘要与正文终点/强度比较"},
    "introduction_promises_vs_delivery": {"status": "issues_found", "block_ids": [], "notes": "见承诺矩阵"},
    "methods_vs_results": {"status": "checked_clean", "block_ids": [], "notes": "口径比较"},
    "results_vs_discussion": {"status": "checked_clean", "block_ids": [], "notes": "方向和外推比较"},
    "figures_tables_vs_text": {"status": "not_applicable", "block_ids": [], "notes": "全文无图表"},
    "limitations_vs_claim_scope": {"status": "issues_found", "block_ids": [], "notes": "局限是否回流到摘要/结论"}
  },
  "uncertainty": ["外部文献未获取等真实边界"],
  "change_log": ["Agent 实际完成的建模和修正"]
}
```

- chunk：`read / partial / unread / unable_to_check`。`read` 必须列出 template 中该 chunk 的全部 block_id；少列即未完成。
- section：`reviewed / missing / not_applicable / unable_to_check / not_checked`。missing/not_applicable/unable 必须有 notes；unable/not_checked 会使整体 partial。section 缺失不会自动变成 finding，但若因此无法完成分面，分面不得标 clean。
- facet：`checked_clean / issues_found / partially_checked / unable_to_check / not_checked`。只有前两者计入完成。
- cross-section：`checked_clean / issues_found / not_applicable / partially_checked / unable_to_check / not_checked`。前三者且有 notes 才计入完成；not_applicable 必须解释。
- complete 由脚本根据覆盖和错误计算，Agent 不能自行声明覆盖；任何 source 为 extract_error/no_text/not_extracted/extracted_with_gaps 等非完整抽取状态时均为 partial。

## 8. 脚本生成文件

- `source_manifest.json`：case_id、契约字段、synthetic 标记、sources、chunks、uncertainty；source 含抽取状态、路径、页数/空页、block 和 chunk 数。
- `blocks.json`：`blocks[]`，每项 `block_id/source_id/page/section/text/char_count`。
- `coverage_template.json`：初始未检查清单。
- `claim_graph.json`：claim/evidence nodes、edges、core_claim_audit、cross_section_edges、grill 和 validation_errors。
- `reasoning_audit.json`：每条核心主张的前提、桥接假设、替代解释、范围/强度迁移、verdict 与 finding 闭环。
- `promise_matrix.json`：逐承诺 required/delivered/missing/status/finding_ids 及汇总。
- `coverage.json`：最终 chunk、section、facet、cross-section 覆盖。
- `result.json`：契约字段加 `claim_graph/reasoning_audit/promise_matrix/coverage/validation/null_reasons/generated_at/synthetic`。
- `review_report.md`：findings、图谱、Grill、承诺矩阵、覆盖、来源、不确定性和校验错误。

`status=complete` 仅表示所供材料已完成声明范围的结构与覆盖检查，不表示论文科学结论为真，也不表示外部事实均已验证。
