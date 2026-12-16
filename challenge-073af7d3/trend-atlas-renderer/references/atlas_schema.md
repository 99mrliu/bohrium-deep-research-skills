# atlas.json 接口与一致性约束

## 1. 定位

`atlas.json` 是事实核验与统计完成后的**下游渲染接口**。渲染器不会替上游抽取文献事实、去重、日期版本归一、统计趋势、判断语义演化或裁决研究空白。所有记录引用都指向本文件的 `evidence`，不是任意外部网址。

顶层必须为对象：

| 字段 | 类型 | 必需 | 含义 |
|---|---|---:|---|
| `schema_version` | string | 建议 | 接口版本，示例为 `1.0` |
| `case_id` | string | 建议 | 若提供，必须等于 case.json 的 `case_id` |
| `status` | `ok` / `partial` | 否 | 默认 `ok`；上游不完整时必须用 `partial` |
| `title` | string | 是 | 报告标题，按纯文本安全转义 |
| `research_context` | object | 是 | 研究问题、材料范围、日期口径、实际检索与纳排规则；缺字段降为 partial |
| `render.trend_mode` | `grouped` / `stacked` / `line` | 否 | 默认 `grouped`，只改变绘制方式 |
| `themes` | array | 是 | 主题定义 |
| `stages` | array | 是 | 已完成的阶段定义 |
| `annual_stats` | array | 是 | 已统计的年度—主题整数计数 |
| `annual_totals` | array | 是 | 独立提供的年度总数，用于守恒核对 |
| `evidence` | array | 是 | 已核验证据记录 |
| `transitions` | array | 是 | 已确定的阶段—主题有向连接，可为空 |
| `representative_works` | array | 是 | 已选择的分阶段代表作 |
| `gaps` | array | 是 | 已裁决且有界的空白 |
| `conclusions` | array | 是 | 已写好的结论 |
| `global_uncertainty` | string array | 否 | 全局限制 |
| `result_fields` | object | 是（合同非空时） | 与 output_contract 同键的动态交付值 |

数组顺序就是展示顺序；年份轴和年度数表按数值年份排序。渲染不写时间戳，也不把输入绝对路径带入产物。

## 1.1 研究问题与实际范围

`research_context` 含五个非空字符串：`research_question`、`material_scope`、`date_basis`、`search_protocol`、`inclusion_exclusion`。它们显示在 HTML 与 review 的“研究问题、范围与纳排协议”部分。只提供语料时，`search_protocol` 应写明未执行外部检索及实际全量阅读范围；缺字段不会阻断已有图形的渲染，但状态降为 `partial`，渲染器不补写研究历史。

## 2. 主题和阶段

```json
{
  "themes": [{"id": "theme-a", "label": "主题甲"}],
  "stages": [
    {
      "id": "P1",
      "label": "阶段一",
      "start_year": 2020,
      "end_year": 2021,
      "record_ids": ["R1"]
    }
  ]
}
```

- `id` 在各自数组中唯一且非空，`label` 非空。
- `start_year`、`end_year` 必须已经是整数，且起年不晚于止年。
- 阶段不能重叠；每个统计年份必须恰好落入一个阶段。渲染器不会拆分、合并或重新划分。
- 阶段的 `record_ids` 可选；一旦提供就必须全部解析到 `evidence`。

## 3. 年度统计与图数守恒

```json
{
  "annual_stats": [
    {"year": 2020, "theme_id": "theme-a", "count": 2},
    {"year": 2020, "theme_id": "theme-b", "count": 1},
    {"year": 2021, "theme_id": "theme-a", "count": 3},
    {"year": 2021, "theme_id": "theme-b", "count": 0}
  ],
  "annual_totals": [
    {"year": 2020, "total": 3},
    {"year": 2021, "total": 3}
  ]
}
```

- `year`、`count`、`total` 必须为整数，计数不得为负；布尔值不算整数。
- 每个出现的年份必须具有每个主题的恰好一个单元。真实零计数由上游显式写 `0`，渲染器不推断缺单元是 0。
- `annual_totals` 的年份集合必须与 `annual_stats` 相同，每年只出现一次。
- 每年必须满足 `sum(该年所有主题 count) == total`。任一失败即为 `COUNT_NOT_CONSERVED`，退出 2。
- HTML 和 review 在图下同时列出每年、每主题精确整数、主题和、输入 total 和核对结果。manifest 另记单元数与总计。
- 这些核对只是守恒与渲染一致性，不是增长率、显著性、预测或其他趋势统计。

## 4. 证据记录与锚点

```json
{
  "id": "R1",
  "title": "记录题名",
  "claim": "上游已核验的材料陈述",
  "source": "来源说明",
  "locator": "页码、段落、表格或其他精确定位",
  "stage_ids": ["P1"],
  "theme_ids": ["theme-a"]
}
```

`id`、`title`、`claim`、`source`、`locator` 必填。`stage_ids`、`theme_ids` 可选，但每个值必须能解析到已定义节点。记录按输入顺序得到稳定锚点 `evidence-001`、`evidence-002`……；CSV 的第二列给出 `atlas.html#...`。

证据矩阵的 `used_by` 由实际引用反向索引生成，覆盖 `stages`、`transitions`、`representative_works`、`gaps`、`conclusions`。未使用证据仍保留一行并写“未被引用”；不因此虚构用途。

## 5. 有向演化连接

```json
{
  "id": "TR1",
  "from_stage": "P1",
  "from_theme": "theme-a",
  "to_stage": "P2",
  "to_theme": "theme-b",
  "weight": 2,
  "status": "inference",
  "record_ids": ["R1", "R2"],
  "uncertainty": "只支持有限解释，未证明因果。"
}
```

- 四个端点字段必填且必须存在。每条输入 transition 绘为一条有向路径，输入/输出连接数写入 manifest。
- 不根据相邻阶段、相似标签、共现或零记录自动连边。`transitions: []` 就绘制无连接图。
- `weight` 是可选有限非负数字，只控制线宽；未提供时使用固定线宽，不计算权重。
- 每条连接都必须有非空、无重复、可解析的 `record_ids`，以及 `status` 和 `uncertainty`。

## 6. 代表作、空白与结论

代表作：

```json
{
  "id": "W1",
  "stage_id": "P1",
  "theme_id": "theme-a",
  "title": "代表作题名",
  "rationale": "上游选择理由",
  "status": "fact",
  "record_ids": ["R1"],
  "uncertainty": "代表性选择边界。"
}
```

空白：

```json
{
  "id": "G1",
  "stage_id": "P1",
  "theme_id": "theme-a",
  "statement": "有界空白陈述",
  "boundary": "明确适用与不适用范围",
  "status": "unresolved",
  "record_ids": ["R1"],
  "uncertainty": "尚未裁决的部分。"
}
```

`stage_id` 或 `theme_id` 可在空白中为 `null`，分别表示跨阶段或跨主题；非空时必须可解析。`statement` 和 `boundary` 都必填。渲染器只展示输入，不运行排除证据法庭、冲突配对或重新裁决。

结论：

```json
{
  "id": "C1",
  "text": "结论正文",
  "status": "inference",
  "record_ids": ["R1"],
  "uncertainty": "证据覆盖与解释限制。"
}
```

所有 transition、代表作、空白和结论都必须满足：

- `status` 只能是 `fact`（事实）、`inference`（推断）、`unresolved`（未决）；HTML 显示中文标识。
- `uncertainty` 必须是非空字符串。即使认为没有额外不确定性，也应写清已知边界，不得省略。
- `record_ids` 非空、无重复、全部能解析。缺引用和断链均退出 2。

## 7. output_contract 动态投影

假设 case.json：

```json
{
  "case_id": "case-x",
  "output_contract": {
    "trend": "时间趋势",
    "custom_report": "定制报告"
  }
}
```

atlas 至少提供：

```json
{
  "result_fields": {
    "trend": {"figure": "trend.svg", "table": "atlas.html#trend"},
    "custom_report": "atlas.html"
  }
}
```

`result.json` 保留 `trend`、`custom_report` 原键，值可以是任意 JSON 类型。渲染器还写 `case_id`、真实 `status` 和相对产物索引 `artifacts`。合同若自己含 `case_id` 或 `status`，也强制使用真实值。

缺少 `result_fields` 同名键时，不删除合同字段，不伪造研究答案：该字段写“未提供”，结果状态降为 `partial`，review 与 manifest 留警告。输入结构错误时合同字段写阻断说明，`status` 为 `blocked`，退出 2。

## 8. 安全、可访问和确定性

- 所有输入文本在 HTML/SVG 中均按文本或属性上下文转义；不能把 atlas 内容注入为标签、样式或脚本。
- 表格具有 caption、列表头和行表头；SVG 具有 `role="img"`、title/desc 和固定 `1200×720`（演化图 `1200×760`）尺寸/viewBox。
- HTML 内联两幅 SVG 和 CSS，不引用外部脚本、样式、字体或图像。内部证据链接以 `#` 开头。manifest 的外部依赖列表必须为空。
- JSON 使用 UTF-8、两空格缩进和末尾换行；CSV 使用标准转义与 LF；不写时间戳。同一输入字节在不同 cwd、不同输出目录产生相同七份产物。
- manifest 对自身以外的六份正式文本产物记录 SHA256 和字节数，并记录两个输入文件的 SHA256。自哈希被明确排除，避免递归哈希。
