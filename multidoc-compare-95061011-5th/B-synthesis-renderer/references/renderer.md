# 语义 Schema 与渲染说明

## 1. 责任分界

`synthesis.json` 是 Agent 阅读实际 PDF/工单后形成的**语义记录**，也是唯一的科学内容输入。`render_synthesis.py` 只做 JSON 读取、结构与引用校验、安全转义、证据编号和展示。它不会：

- 从 PDF、文件名或标题提取研究结论；
- 计算均值、合并效应量、跨论文排序或补齐数字；
- 将 `not_reported` 当成 0，将 `unclear` 当成事实；
- 因“不可比”而判运行失败；
- 覆盖原 `output_contract` 的键集。

Schema 文件：`semantic-schema.json`（JSON Schema 2020-12）。运行器用标准库实现同等的核心检查，因此运行不需要 JSON Schema 第三方包；外部校验器可作为额外审阅工具，但不是依赖。

## 2. 顶层记录

| 字段 | 含义与填写规则 |
|---|---|
| `case_id` | 必须与实际 `/input/case.json` 一致。 |
| `generated_by` | Agent 名称、语义版本和 `actual_files_read / partial_file_access / not_read`；不得把未读写成已读。 |
| `quantitative_synthesis` | 仅允许 `status: not_performed`，reason 说明不做自动池化/定量合并。 |
| `documents` | 覆盖工单声明的全部论文；不可漏、不可多、不可重复。 |
| `comparability` | 每两篇论文恰有一对，六维完整；总体为可比、部分可比、不可比或证据不足。 |
| `relations` | 至少覆盖每篇论文对，可按不同主题有多张关系卡。 |
| `uncertainty` | 额外不确定性，字符串数组。未报告/不清楚单元格也会自动汇入 result。 |
| `review_queue` | Agent 自定义复核项；渲染器会追加验证、冲突、缺失/含糊项。 |
| `change_records` | 阅读、修订、重新定位等语义变更；渲染器追加本次 render 记录。 |

## 3. 七字段与逐格证据

每篇 `documents[i].fields` 必须具有下列七个数组，每个数组至少一格。多格用于分开不同实验、指标或限制，避免把多个来源塞入一段不可审计文本。

| 键 | 统一口径 |
|---|---|
| `research_object` | 研究对象/问题边界，不从论文标题猜测。 |
| `data_source` | 数据集、样本、实验原料及其版次/来源。 |
| `method` | 模型、实验或分析方法与对照设置。 |
| `conditions` | 会影响解释的温度、pH、浓度、剂量、时长、划分等。 |
| `metrics` | 指标原名、定义、单位和适用条件；数字仅作为原文记录，不做跨条件计算。 |
| `conclusions` | 原文主张的方向、强度及范围，保留限定语。 |
| `limitations` | 作者声明的局限；未见声明时标 not_reported，不自创局限。 |

每格结构：

```json
{
  "status": "reported",
  "value": "原文语义的忠实简短表述",
  "source_document_id": "DOC-A",
  "paragraph_id": "p03-para02",
  "quote": "支持此格的逐字短引文",
  "locator": "第 3 页，Methods，第 2 段"
}
```

- `source_document_id` 必须等于该格所属文档，且在工单声明中。错来源是 error。
- `paragraph_id` 是稳定段落锚；`locator` 是人工可找的位置，两者不能互相替代。
- `quote` 必须逐字、足够支持 value，不用省略号拼接改变含义。渲染器无法验证 quote 是否真在 PDF 中，因此人工抽查不可省略。
- `not_reported` 的 value 必须为 null。quote/locator 应定位实际查阅的相关章节或检索范围，例如“第 5–6 页 Limitations 全节；未见作者报告……”，而非伪造一句“本文没有报告”。
- `unclear` 可保留观察到的原文表述为 value，同时在 uncertainty/review_queue 解释歧义。

## 4. 六维可比性

每对文档的 `dimensions` 都有六个对象：`status + rationale + evidence[]`。

| 维度 | 要比较的定义 |
|---|---|
| `task` | 科学任务、目标与对照是否相同。 |
| `metric` | 指标定义、计算口径、数据划分是否一致，不只看名称。 |
| `units` | 单位、基准、归一化方式是否一致；脚本不自动换算。 |
| `material` | 材料身份、制备、批次、版本是否足够一致。 |
| `pollutant` | 污染物/目标物是否相同；不同染料不可因同为降解任务而合并。 |
| `budget` | 剂量、样本/计算预算、反应时长、资源限制等是否一致。 |

每维状态为 `comparable / not_comparable / unclear`，且至少一条 citation。总体 `overall` 是 Agent 在六维基础上做出的范围判断，不是脚本投票结果。总体不可比并不删除矩阵或证据，也不妨碍 `status: success`。

## 5. 结论关系与条件解释

`relationship` 只允许：

- `consistent`：同一主题和限定范围内方向/主张一致；
- `partially_consistent`：部分范围一致，但条件、强度或限定不同；
- `conflict`：在明确主题上主张相抵触，须同时展示两侧证据；
- `noncomparable`：任务、对象、污染物或口径差异使关系判断没有共同基础；
- `insufficient_evidence`：现有定位证据不足以判断，不得猜测。

`rationale` 解释判断；`evidence` 至少一条，通常包含双方；`condition_differences` 逐项写 `dimension + explanation + evidence`。解释只能来自材料。条件差异可以是相关背景，不能被写成已证明的因果机制，除非原文明确支持。

## 6. 输出合同映射

键名先转小写并删除非字母数字字符，再映射：

| 合同键族（含别名） | 值 |
|---|---|
| `status`, `state`, `run_status`, `result_status` | success 或 partial |
| `sources`, `source_list`, `references`, `documents` | 工单声明的来源对象数组 |
| `uncertainty`, `uncertainties`, `unknowns` | 不确定性字符串数组 |
| `change_records`, `change_log`, `provenance` | 语义与渲染变更记录 |
| `html`, `html_path`, `report_html`, `comparison_html` | `comparison.html` |
| `matrix`, `matrix_path`, `comparison_matrix`, `comparison_table` | `comparison-matrix.md` |
| `answer`, `report`, `comparison_report`, `synthesis`, `main_result` | `comparison-matrix.md` |
| `review`, `review_path`, `review_queue` | `review-queue.md` |
| `evidence`, `evidence_path`, `evidence_index` | `evidence-index.json` |
| `comparability`, `comparability_results` | 原始六维记录数组 |
| `conflicts`, `contradictions`, `conclusion_conflicts` | relationship=conflict 的原始关系数组 |
| `artifacts`, `output_files`, `deliverables` | 五个实际输出的相对文件名数组 |

完整别名以实现中的 `field_kind()` 为准。直接键值模板和带 `properties` 的 object JSON Schema 均可读取。若模板声明 `type` 或给出具体字符串/数组/对象类型，已知值会做有限类型适配。未知键不猜含义：按模板类型留空、加入 uncertainty 与 review queue，并标 partial。`result.json` 的顶层只有 `case_id` 加原合同键；没有合同或合同为空时使用默认十键生成可接管的 partial，同时记录验证错误并非零退出。

## 7. 渲染与安全

- 所有语义文本进入 HTML 文本或属性前都用 `html.escape(..., quote=True)`；Markdown 也转义 `< > &` 和表格竖线。
- HTML 不插入语义 JSON 到 script，不使用 `innerHTML`；JS 只读取静态 data 属性、设置 hidden 和 aria-pressed。
- 无网络请求、无 CDN、无外部字体；HTML 单文件可移动和归档。
- 搜索与全量/冲突/待复核只是视觉筛选，不删除 evidence-index 或其他输出。
- 无 JS 时控件不显示，全部记录默认可见；证据 details 是浏览器原生可访问控件。
- 相同引文在不同判断语境中可形成不同证据 ID，这是有意保留审计路径，而非去重遗漏。
