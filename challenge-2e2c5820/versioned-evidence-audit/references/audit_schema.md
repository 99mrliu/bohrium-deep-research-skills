# audit.json 输入契约

`evidence_audit.py finalize` 只接受下述结构。字段名和引文会被程序校验，不能用 Markdown 表格代替 JSON。所有路径字符串使用 UTF-8；推荐相对 `input-root` 的 POSIX 路径。

## 顶层结构

```json
{
  "schema_version": "1.0",
  "case_id": "与 case.json 完全相同",
  "sources": [],
  "plans": [],
  "recommendation": null,
  "contract_results": {},
  "uncertainty": [],
  "change_record": []
}
```

- `sources`：本次实际引用的来源清单。`source_id` 全局唯一。
- `plans`：候选版本的完整清单，顺序就是版本比较顺序。`plan_id` 全局唯一。
- `contract_results`：Agent 对 `case.json.output_contract` 的逐字段回答。值可以是字符串、数值、布尔、数组或对象，但必须符合契约类型。脚本只对缺失字段做有限映射，不覆盖这里的明确值。
- `uncertainty`：可选，字符串数组，记录覆盖范围、提取限制等全局不确定性。
- `change_record`：可选，对象数组，每项含非空 `event` 和 `details`，记录 Agent 的实际审查动作；不要写未发生的动作。

## sources 项

普通文本或 JSON 来源：

```json
{
  "source_id": "plan-v1",
  "path": "materials/plan_v1.txt",
  "description": "候选版本 v1 的可检索文本"
}
```

由实际 PDF 提取的文本：

```json
{
  "source_id": "manual-p3-text",
  "path": "extracted/manual.txt",
  "extracted_from": "original/manual.pdf",
  "description": "保留页标记的文本，不是原文页图"
}
```

要求：

1. `path` 必须指向 `input-root` 内实际存在的 UTF-8 文本文件；路径解析后逃出根目录会被拒绝。脚本计算并输出 SHA256。
2. `extracted_from` 存在时，它必须是 `input-root` 内实际存在的原始 PDF 相对路径；每条引文的 `locator` 必须含 `page N`（也接受 `p. N`）。推荐提取文本保留单独一行 `=== Page N ===` 页标记。有页标记时脚本还在指定页范围内核对 quote；无页标记时只能做全文 quote 核对，提取文本绝不能被描述成页图或扫描原件。
3. 不支持直接对 PDF 二进制做 quote 校验。应先用运行环境真实提供的 PDF 工具提取，再将提取文本登记为来源。
4. 同一文件可以有不同 `source_id`，但每个 ID 只能出现一次；不要为未读取的文献、网页或文件登记来源。

## plans 与 judgments

```json
{
  "plan_id": "v1",
  "label": "候选版本 1",
  "readable": true,
  "coverage_complete": true,
  "version_notes": "仅记录文本或表达变化；不参与判定",
  "judgments": [
    {
      "judge": "v1-H1",
      "plan_id": "v1",
      "check_id": "H1",
      "status": "satisfied",
      "finding": "可证伪假设和主要终点均有原文依据。",
      "evidence": [
        {
          "source_id": "plan-v1",
          "path": "materials/plan_v1.txt",
          "locator": "lines 2-3",
          "quote": "必须逐字摘自来源；连续空白可不同"
        }
      ],
      "condition": null
    }
  ]
}
```

- 每版必须恰好包含检查库全部 16 个 `check_id` 各一次，顺序不限；每版 `judgments` 内不得缺项或多项。
- `judge` 是该条判断的全局唯一标识，不是审查人姓名。推荐 `plan_id-check_id`。脚本在全部版本中查重。
- 判断对象内的 `plan_id` 必须与所属版本一致。
- `readable=false` 表示方案不可读；`coverage_complete=false` 表示实际审查范围不完整。即使如此也保留 16 条记录，用有依据的状态表达限制，finalize 会给出 `undetermined` 和 `partial`，而不是假装完成。
- `version_notes` 可选，只记录同判定下的文字变化。版本差异表的状态/证据行只由同一 `check_id` 的 status 和 evidence 生成，不从 notes 推断变化。

## 六状态及附加要求

`status` 只能是：

| 状态 | 含义 | 强制附加内容 |
|---|---|---|
| `satisfied` | 引文明确支持满足本案要求 | 至少 1 条可定位 evidence |
| `violated` | 引文明确支持违反本案要求或 case 硬阈值 | 至少 1 条可定位 evidence + condition |
| `missing` | 在声明的方案检索范围内未报告 | `search_scope`、`absence_note` + condition；可提供检索范围证据 |
| `unknown` | 有相关内容，但现有材料不足以判定 | `explanation` + condition；相关内容应尽量给 evidence |
| `conflicting` | 两处或更多证据相互冲突 | 至少 2 条可定位 evidence + condition |
| `not_applicable` | 有引文证明该检查对本版不适用 | 至少 1 条可定位 evidence；不得仅因方案没写而使用 |

所有非 `satisfied`/`not_applicable` 判断必须有：

```json
"condition": {
  "action": "具体补件、修订、复算、隔离或审批动作",
  "owner": "可识别的责任角色或本案指定责任方",
  "acceptance_criterion": "可观察、可复核的完成标准"
}
```

`missing` 的 `search_scope` 要列出实际检索的版本章节、表、附件或来源，`absence_note` 要说明未发现的具体字段。`unknown` 的 `explanation` 要说明已有内容与判定缺口。对 missing/unknown，仅写“进一步确认”“待确认”或空泛的 follow up 会被拒绝；动作、责任方和验收标准必须能直接进入开工条件。

## evidence 与定位

每条 evidence 必须含 `source_id`、`path`、`locator`、`quote`：

- `source_id` 必须已登记；`path` 必须与该来源指向同一文件。
- `quote` 是连续原文片段，不允许拼接省略、改写或翻译后冒充原文。校验时仅归一化连续空白，大小写和标点仍敏感。
- 普通 locator 可为 `lines 10-12`、`section 2.1`、`table materials, row 3` 等。脚本核对 quote 在文件中真实存在；Agent 对行列定位的准确性负责。
- JSON Pointer locator 以 `/` 开头，或使用 URI fragment `#/...`。脚本按 RFC 6901 解析 `~0`、`~1` 和数组索引，并要求 quote 位于指针所指的字符串值中；指向对象/数组时，quote 必须位于该值的 JSON 序列化文本中。指针不存在、指向错误值或源文件不是有效 JSON 都会明确报错。
- conflicting 的两条证据应实际支持冲突双方，不能用同一引文重复凑数。脚本验证数量和原文存在性，语义冲突由 Agent 判断。

## 可选 recommendation

```json
{
  "selected_plan_id": "v2",
  "rationale": "选择理由，只引用已核实差异，不打分、不按问题数量排名。",
  "evidence_judges": ["v2-S1", "v2-P1"]
}
```

`evidence_judges` 至少一项且必须引用现有 judge。被推荐版本不能是 `infeasible` 或 `undetermined`。若未填写，脚本只在**唯一版本为 feasible**时给出该版的保守建议；多版 feasible 或只有 conditional 版本时不自动选“最佳”。没有证据时 `selected_plan_id=null`。

## 硬门槛的 case 覆盖

检查库把 P1（有限参数域成员资格）及 S1、S2、S3 标为内建硬门槛。case 可显式增加或解除检查门槛，或声明硬阈值；脚本支持：

```json
{
  "hard_gates": ["E1", "T1"],
  "gate_overrides": {"S2": true, "P1": false},
  "hard_thresholds": {
    "T2": {"field": "total_cost", "max": 5000, "unit": "CNY"}
  }
}
```

`hard_gates` 也可为 `{ "E1": true, "T1": false }`；`hard_thresholds` 也可为含 `check_id` 的对象数组。只有这些显式声明会把非内建检查的 `violated` 提升为 infeasible。脚本不会从“通常”“建议”或领域默认值创造阈值，也不会替 Agent 做科学语义判断。
