---
name: translation-final
description: "科研文献句段级双语翻译与保真审计：不可变坐标来源台账、实际术语表、显式句段对齐、数字单位公式引用核验和诚实 partial 交付。"
---

# Translation Final 2.1：句段对齐 + 术语 + 保真审计

## 何时使用

当输入是科研 PDF、`pdftotext -bbox-layout` XHTML 或可定位的论文文本，任务要求全文/指定范围翻译、双语对照、术语统一、跨页跨栏完整性或译文核验时使用。本技能先固定真实来源块与源句，再逐单元翻译，最后用同一 sheet 派生双语、句段对照、clean 译文和可复核报告。

不适用于只需大意摘要、无来源的自由写作或用户明确不要求定位的短句翻译。即使只交付中文，也保留来源台账、句段映射和审计产物。

## 依赖与版本

- Python 3 标准库；PDF 输入另需已安装的 Poppler `pdftotext`。
- `scripts/extract_layout.py`：生成不可变 `layout_units.json`、初始 `translation_sheet.json`、`intake_report.json`。
- `scripts/batch_sheet.py`： split/merge 完整 JSON 数组；只允许 `translation/status/rationale/notes/sentence_alignment` 变化。
- `scripts/text_fidelity.py`：确定性断句、数字/单位/公式/引用排版规范化。
- `scripts/audit_coverage.py`：覆盖、术语、句段、锚点审计；派生全部交付视图，绝不改译文。
- 格式版本 `2.1`。字段、错误码和退出码见 `references/format.md`；方法边界见 `references/method.md`。

## 正式运行契约（必须执行）

### 1. 读真实输入并提前写 partial

1. 读取 `/input/case.json` 和实际 `task.md`（通常 `/input/task.md`），以任务说明限定范围、目标语言、附加问答和输出类型。
2. 从 `case.json` 取得真实 `case_id`、材料路径及完整 `output_contract`；不能根据示例、文件名或领域标签猜论文内容。
3. 中间转换、批次、诊断、临时 XHTML 放 `/app/work`；最终结果和可编辑产物放 `/app/output`。
4. 立即创建 `/app/output/result.json`，状态 `partial`，动态深复制全部 `output_contract` 字段（含未知扩展），加上真实 `case_id`。不要使用固定键白名单。
5. 每完成抽取、翻译、合并、审计一个阶段就更新 result。材料缺失、无法判断和运行失败分别说明，不补造科学数据、术语依据或分数。

### 2. 抽取不可变来源台账

```bash
python3 /skills/weekly-skill/scripts/extract_layout.py \
  --input /input/实际论文.pdf \
  --outdir /app/work/ledger \
  --work /app/work/pdftotext
```

已有 bbox XHTML 时把 `--input` 指向它。马上检查文档哈希、页数、单元数、工具版本、每页栏数、低文本、重复块和 `continuation_candidates`。`layout_units.json` 成为基线后不得手改 `source/source_sentences/unit_id/坐标/哈希`；抽取有误时保留诊断并在 work 中重新抽取新版本。

每个单元包含不可变 `source_sentences`：`sentence_id=unit_id:sNN`、源句文本。跨页/跨栏候选不自动合并，两块仍分别翻译。

### 3. 翻译前建立本案例实际术语表

每次正式运行必须从实际任务、源文和可用领域依据创建 `/app/work/ledger/glossary.csv`，不能省略 `--glossary`，不能拿合成示例代替。

```csv
source,target,case_sensitive,forbidden_variants,note
```

- 源文出现 `source` 时，译文必须含锁定 `target`。
- 任一译文中出现 `forbidden_variants` 都失败，即使该单元源文没有出现 source；这样可抓住错插术语和跨章节漂移。
- `case_sensitive` 空值默认 false；多个禁用变体用 `|` 分隔。
- 至少一条真实规则；冲突、重复、非法布尔值或空术语会拒绝审计。
- 术语失败只能人工修译文后重审，不得自动替换。

### 4. 分批翻译并显式映射句段

```bash
cp /app/work/ledger/translation_sheet.json /app/work/original_translation_sheet.json
python3 /skills/weekly-skill/scripts/batch_sheet.py split \
  --sheet /app/work/original_translation_sheet.json \
  --outdir /app/work/batches --batch-size 8
```

逐批翻译 `batch_001.json` 等数组。除五个可写字段外，所有字段必须原样保留。完成若干批后：

```bash
python3 /skills/weekly-skill/scripts/batch_sheet.py merge \
  --sheet /app/work/original_translation_sheet.json \
  --manifest /app/work/batches/manifest.json \
  --output /app/work/ledger/translation_sheet.json
```

merge 拒绝漏项、重复、未知、乱序、字段增删和 source/provenance 篡改；未编辑 roundtrip 字节一致。

#### `sentence_alignment` 必填规则

`source_sentences` 已由抽取器固定。译者按**目标译文实际句子**填写紧凑映射：

```json
"sentence_alignment": [
  {"source_sentence_ids": ["p0001-b0004-xxxxxxxxxx:s01"], "target_sentence_indexes": [1]},
  {"source_sentence_ids": ["p0001-b0004-xxxxxxxxxx:s02"], "target_sentence_indexes": [2, 3]}
]
```

- 目标句序号从 1 开始，按 `translation` 的确定性断句结果计数。
- 所有源句 ID 必须恰好覆盖一次且顺序不变；所有目标句序号必须恰好覆盖 `1..N` 一次且顺序不变。
- 允许一句对多句、多句对一句；多句对一句时重复使用同一目标句序号。
- 单源句/单目标句可使用抽取器预填的默认映射；多句单元必须显式核对。
- 不得用映射掩盖漏译：源句没有译入 `translation` 就不能映射。无法确认时用 `needs_review` 并在 rationale/notes 说明。

翻译规则：

- 范围内每个块完整翻译，包括标题、章节、摘要、图注、表题/表头/表内文字、公式说明与编号、引用、参考文献、重复页眉页脚；不得删块制造覆盖率。
- 公式体保留数学内容；只允许等价排版差异。周边解释仍需翻译。
- 作者标识、年份、DOI、URL、数字、单位、引用标记不得擅改；否定、限定、因果、让步和指代范围必须完整。
- `rationale` 写本单元具体依据：术语、句段拆分/合并、否定/限定、指代、公式/编号保护、专名等。
- `translated` 仅用于完整非空译文；`untranslated` 对应空译文；`needs_review` 保留候选但使状态 partial。
- 附加问答在关键结论后附 `unit_id`、页码和 bbox。

### 5. 带术语表审计并从同一 sheet 派生

```bash
python3 /skills/weekly-skill/scripts/audit_coverage.py \
  --ledger /app/work/ledger/layout_units.json \
  --sheet /app/work/ledger/translation_sheet.json \
  --glossary /app/work/ledger/glossary.csv \
  --outdir /app/output
```

每轮合并后可重复执行，优先消除缺译、句段、术语和锚点问题，再润色。审计绝不重写 ledger、sheet 或译文。

保留性检查覆盖：

- 方括号引用、独立数字、圆括号编号、DOI、URL；
- 常见带数单位与复合单位（如 `mg/kg`、`mmol/L`）；
- 数值区间和数值关系（如 `< 0.05`、`10–20`）；
- `$...$`、`\(...\)`、`\[...\]` 行内公式；
- `kind=formula` 的公式体与编号。

比较接受等价排版：千分位、数字格式、引用内空格、Unicode 上标/下标、减号/乘号、公式空白和数学定界符不会被误报为内容变化；数学内容、关系符号或单位变化仍阻断 complete。每类问题给 `unit/category/expected/actual/evidence/manual_action`，不得自动改译文。

状态优先级：

1. 结构、来源或 provenance 篡改、重复/未知/乱序、字段/状态矛盾 → `invalid`；
2. 缺项、空译、待复核、缺 rationale、句段未全覆盖、术语失败或锚点差异 → `partial`；
3. 覆盖完整且句段、术语、锚点、其他 QA 全清零 → `complete`。

complete/partial 返回 0，invalid 或不可处理返回 2。返回 0 的 partial 绝不是完成；`coverage_ratio=1.0` 也不能抵消 QA 错误。

### 6. 最终交付与 result 状态

至少确保 `/app/output` 含：

- `result.json`
- `layout_units.json`、`translation_sheet.json`、`intake_report.json`
- 本案例实际 `glossary.csv`
- `bilingual.md`、`bilingual_aligned.md`
- `translation_zh.md`、`translation_clean.md`
- `sentence_alignment.json`、`coverage_report.json`
- 任务要求的其他答案与可编辑产物

最终 result 取保守状态：invalid/关键产物不可用按合同为 failed/invalid；任何缺译、待复核、句段/术语/锚点问题或附加任务未完成均为 partial；只有任务全部完成且带实际 glossary 的审计 complete 才标 complete。列出人工接管位置，不把“脚本运行成功”写成“翻译语义正确”。

## 900 秒 / 64 请求预算

1. 开始即写 partial，按“抽取诊断 → 实际术语表 → 分批初译/周期合并 → 句段/术语/锚点审计 → 风险复核 → 润色”分配时间。
2. 每批前看剩余时间和请求数，至少保留最终 merge、审计及 result 更新；不要等最后才保存。
3. 长文减小 `--batch-size`，不删单元。接近预算时停止美化，保留显式占位、unit/page/bbox、源句 ID 和接续候选并写 partial。
4. 工具失败重试必须有新诊断；不反复无差别调用 OCR、渲染或模型。

## 异常与人工接管

- **无文字层/扫描件**：检查渲染页。OCR 是可追溯的新证据层，记录工具与人工确认；不可用则 partial/failed。
- **复杂多栏/阅读顺序可疑**：对照渲染检查跨栏标题、脚注、侧栏、浮动图注；不改 source 修序。
- **跨页接续**：确认连字符、句法、页眉插入与下一页首块；候选不是事实，不自动合并。
- **重复块**：页眉重复可合理，正文重复须看渲染；未经核验不去重。
- **公式/表格/图片为位图**：不猜不可见内容，记录页码和最近坐标，OCR/人工核验否则待复核。
- **断句歧义**：缩写、姓名首字母、图表标签、DOI 已做保守处理；仍须人工看 `sentence_alignment.json`，错误映射会阻断 complete。
- **参考文献不可解析**：保持条目和引用锚点，不补作者、刊名、DOI。
- **预算中断**：仍派生双语、句段对照、中文、clean 和报告，缺译含定位占位，result 指明续作 unit/source sentence。

## 完全合成示例

`examples/synthetic/` 中所有文本、译文、术语表、参考文献和 baseline 均为完全合成数据，不是正式案例、基础 Agent、平台白板或成绩。

```bash
cd /skills/weekly-skill
python3 -B examples/synthetic/run_example.py
```

示例真实执行抽取、4 批 split/merge、术语/句段/锚点审计、clean 检查、受控 naive synthetic baseline 和 13 项保真回归。当前实测 final 14/14 complete、术语/锚点/句段错误 0、roundtrip 字节一致、保真回归 13/13。细节在 `examples/synthetic/output/`，不得外推为正式案例质量、效率或平台得分。
