# 来源与论断数据结构

## source_registry.input.json

顶层为 `{"sources": [...]}`。每项：

- `source_id`：本次运行内稳定且唯一，例如 `S01`。
- `title`：实际题录或原文显示的题名；未知可留空，不得猜测。
- `doi`：无 DOI 用 `null`；不得使用疑似 DOI。
- `metadata_status`：`provided`、`resolved` 或 `unverified`。
- `text_path`：从真实材料生成的 UTF-8 文本快照。相对路径以登记文件所在目录解析。
- `duplicate_of`：可选；若同一 DOI 有多个来源记录，重复记录必须指向保留的来源。
- `study_id`：可选但推荐，用于区分“研究报告”与“研究”。

`freeze` 会写入实际文件 SHA-256。之后文本发生变化，`audit` 返回 `E_SOURCE_CHANGED`，需要说明版本变化并重新抽取，而不是只更新哈希掩盖变化。

## evidence.json

顶层为 `{"evidence": [...]}`。每条字段：

```json
{
  "evidence_id": "E1",
  "source_id": "S1",
  "locator": {"page": 1, "section": "Results", "table": null},
  "quote": "必须与指定页原文一致；空白字符可以折叠。",
  "population": "实际对象",
  "condition": "实际干预、暴露或主题条件",
  "outcome": "实际结局或主题",
  "effect_text": "原样的效应值、单位、分母或定性表述",
  "outcome_group": "用于跨研究对齐的可选结局组",
  "direction": "increase/decrease/no_effect/barrier 等实际方向"
}
```

页码按 PDF 文本快照的换页符计算。跨页长摘录应拆成两条；不得把不同段落拼成一条引文。表格数值需写表号/行名，图读数需注明图号并区分精确值与估读值。

## claims.json

顶层为 `{"claims": [...]}`：

- `claim_id`、`text`：原子论断及其 ID。
- `claim_class`：`material_fact` 直接转述材料；`inference` 跨证据解释；`uncertain` 无法确定。
- `evidence`：`[{"evidence_id":"E1","relation":"supports"}]`，关系可为 supports/contradicts/context。
- `scope`：材料事实必填，写明对象、条件、结局与时间范围。
- `reasoning`：推断必填，解释证据如何支持该推断。
- `uncertainty`：未确定项必填，说明缺少什么或冲突何在。
- `qualification`：有反证或冲突结局时必填，限制表述强度。
- `outcome_group` 与 `conflict_acknowledged`：论断涉及冲突结局组时使用；后者必须为 `true`。

审计通过仅表示结构、定位与引用关系通过机械检查，不证明研究质量高或推断正确。Agent 仍需判断证据是否真正支持语义、是否有更合适的反证和是否存在研究间双重计数。

## result.json 映射

- `review`：综述正文或结构化结论，论断标 claim ID。
- `evidence_matrix`：纳入证据及比较字段，不省略排除研究的筛选理由所在文件。
- `sources`：真实题录、原文文件与元数据状态。
- `uncertainty`：冲突、偏倚、全文缺口、检索缺口、OCR 风险和无法确定项。
- `change_records`：协议、判定、来源版本或人工修改的时间和原因。
- `audit_summary`：最新审计的 `summary` 原样复制。
- 原案例 `output_contract` 的其他字段：按题意填写，不能因模板未列出而删除。
