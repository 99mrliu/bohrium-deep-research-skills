# 接口与格式 · translation-final 2.1

所有交付资源为 UTF-8 文本；JSON 使用两空格缩进。`translation_sheet.json` 与批次文件都是标准 JSON 对象数组。2.1 在 77 分 2.0 基线之上增加显式句段对齐、全局禁用变体检查、数值关系/区间、行内公式和排版等价规范化；保留坐标身份、source 哈希、实际术语表、安全批次和 clean 视图。

## 命令行

### 抽取

```bash
python3 scripts/extract_layout.py \
  --input SOURCE.pdf --outdir WORK/ledger --work WORK/pdftotext \
  [--tool pdftotext] [--low-text-chars 40] [--low-text-words 8]
```

- PDF 或已有 bbox XHTML；PDF 临时 XHTML 只进入 `--work`。
- 生成 `layout_units.json`、`translation_sheet.json`、`intake_report.json`，schema `2.1`。
- 每个单元新增不可变 `source_sentences` 和可写 `sentence_alignment`。
- 低文本只预警不删除；成功返回 0，读取/转换/XML 失败返回 2 并留下失败诊断。

### 分批与安全合并

```bash
cp WORK/ledger/translation_sheet.json WORK/original_translation_sheet.json
python3 scripts/batch_sheet.py split \
  --sheet WORK/original_translation_sheet.json --outdir WORK/batches --batch-size 8
python3 scripts/batch_sheet.py merge \
  --sheet WORK/original_translation_sheet.json \
  --manifest WORK/batches/manifest.json --output WORK/ledger/translation_sheet.json
```

manifest 为 `schema_version=2.1`，记录原 sheet SHA-256、批次偏移、unit_ids 和初始批次哈希。可写字段仅：

- `translation`
- `status`
- `rationale`
- `notes`
- `sentence_alignment`

其他字段（含 `source_sentences`）必须完全不变。merge 拒绝漏项、重复、未知、乱序、字段增删和 provenance 篡改；失败返回 2 且不写输出。未编辑 roundtrip 直接复制原 sheet 字节。

### 覆盖、术语、句段和锚点审计

```bash
python3 scripts/audit_coverage.py \
  --ledger WORK/ledger/layout_units.json \
  --sheet WORK/ledger/translation_sheet.json \
  --glossary WORK/ledger/glossary.csv --outdir OUTPUT
```

`--glossary` 在通用 CLI 中可选，但正式运行必须提供本案例实际术语表。complete/partial 返回 0；invalid 或不可处理返回 2。即使 partial/invalid 也尽量生成全部视图。审计绝不自动改 ledger、sheet 或译文。

## `glossary.csv`

表头必须恰好为五列（顺序不限，UTF-8 BOM 可读）：`source,target,case_sensitive,forbidden_variants,note`。

- `source` 在单元原文出现时，`translation` 必须含 `target`。
- 禁用变体在**任何**非空译文中出现都失败；源文没有 source 时使用 `FORBIDDEN_VARIANT_PRESENT_WITHOUT_SOURCE`。
- 英文/数字 token 使用 ASCII 边界；中文按字面匹配。
- 默认大小写不敏感；`case_sensitive=true/false/yes/no/1/0`。
- 禁用变体以 `|` 分隔；含逗号按标准 CSV 引号书写。
- 至少一条真实规则；空术语、重复规则、非法布尔值、目标包含禁用变体会拒绝。

每个适用 unit-term 保存 source/target 命中次数、禁用变体、页/bbox、note 和人工动作。没有可用译文的单元标 `not_checked`，缺译由覆盖检查负责。

## `layout_units.json`

顶层：`schema_version=2.1`、`source_file`、`document_sha256`、`extraction_mode`、`unit_count`、`units`。

每个单元至少包含：

| 字段 | 含义 |
|---|---|
| `unit_id` | `p页-b原始块序号-源文哈希前十位` |
| `page/bbox/column/kind` | 页、坐标、推断栏、类型 |
| `source/source_sha256` | 原始抽取文本及其 UTF-8 SHA-256 |
| `source_sentences` | 不可变源句数组：`sentence_id`、`text` |
| `translation/status` | 抽取时为空/untranslated；只写 sheet |
| `sentence_alignment` | 可写紧凑句段映射；单句单元有默认 1:1 |
| `locator` | 文档哈希、页、bbox、栏、块序、阅读次序、坐标系 |
| `rationale/notes` | 译后依据和备注 |
| `reading_order/column_span` | 推断阅读次序及 full/column/single |

`source_sentences` 与 source 一起受 provenance 保护。断句保守处理小数、URL、常见缩写、姓名首字母、Figure/Table 标签；跨页无终止符块仍保留为一句。

## `translation_sheet.json` 与批次

初始 sheet 是 ledger `units` 的完整数组复制。译者只能改五个可写字段。空译文必须配 `untranslated`；非空译文配 `translated` 或 `needs_review`；完整翻译必须非空 rationale。

### `sentence_alignment`

```json
[
  {"source_sentence_ids": ["unit:s01"], "target_sentence_indexes": [1]},
  {"source_sentence_ids": ["unit:s02"], "target_sentence_indexes": [2, 3]}
]
```

- 目标句序号从 1 开始，按 `translation` 的确定性断句结果计数。
- 源句 ID 必须恰好覆盖一次且顺序不变；目标句序号必须恰好覆盖 `1..N` 一次且顺序不变。
- 允许一句对多句、多句对一句；多句对一句重复同一目标句序号。
- 单源句/单目标句且映射缺失时可推断 1:1；多句缺失映射为 partial。
- 错误码包括 `SENTENCE_ALIGNMENT_MISSING/INVALID`、`SOURCE_SENTENCE_NOT_MAPPED/UNKNOWN/DUPLICATE/ORDER_MISMATCH`、`TARGET_SENTENCE_NOT_MAPPED/UNKNOWN/DUPLICATE/ORDER_MISMATCH`。

## 保留性锚点检查

`preservation_errors` 每项含 `unit_id/category/code/expected/actual/evidence/manual_action`，`resolved=false`。

| category | 规则 |
|---|---|
| `citation` | 方括号数字引用多重集；忽略引用内空格，统一 dash 排版 |
| `number` | 未被其他类别覆盖的独立数字；千分位、前导零、小数尾零等按数值规范化 |
| `equation_label` | 圆括号数字/多级编号多重集 |
| `doi` | 常见 DOI，大小写归一；URL 内 DOI 不重复计数 |
| `url` | http/https/ftp/www URL，保守去除句末标点 |
| `numeric_unit` | 常见单位与复合单位；数值和单位共同比较，空白/Unicode 上标等价 |
| `numeric_range` | 数值区间；`10–20`、`10-20`、`10 to 20` 等价，端点或区间类型变化失败 |
| `numeric_relation` | `< <= > >= ≠ ≤ ≥ ±` 与后续数值；关系符号翻转失败 |
| `inline_formula` | `$...$`、`\(...\)`、`\[...\]` 公式体规范化多重集 |
| `formula_body` | `kind=formula` 时比较公式体；Unicode/LaTeX 上标、下标、减号、乘号和数学定界符等价 |

generic number 排除引用、编号、DOI/URL、单位、区间、关系和行内公式内字符，避免同一差异重复计数。formula 单元只做 formula_body + equation_label。启发式不能证明语义等价；未清零仍 partial。

## 覆盖报告与派生产物

`coverage_report.json` 关键字段：

- `status=complete/partial/invalid`、`integrity_status`、`qa_status`；
- ledger/sheet/glossary SHA-256；
- `counts`：单元、完整翻译、缺项、未译、待复核、拒绝项、术语/锚点/句段错误、源句/目标句数；
- `coverage_ratio=fully_translated/ledger_units`；
- `preservation_errors`、`sentence_alignment_errors`、`glossary.checks/errors/unit_evidence`；
- `sentence_alignment.units`：逐单元源句、目标句、紧凑映射和展开 pairs。

派生文件：

- `bilingual.md`：完整 source、译文、rationale、notes、哈希、locator；
- `bilingual_aligned.md`：句段级表，源句 ID/文本对应目标句序号/译文；
- `translation_zh.md`：逐单元中文核验视图；
- `translation_clean.md`：仅有序有效译文；缺译/无效保留 unit/page/bbox 占位；
- `sentence_alignment.json`：机器可读句段映射与展开 pairs；
- `coverage_report.json`：总报告。

状态判定：完整性错误 invalid；否则任何覆盖、句段、术语或锚点问题 partial；全部清零才 complete。

## 正式 `result.json`

字段由 `/input/case.json` 的 `output_contract` 决定：深复制所有键和嵌套扩展，用真实 `case_id`，按原字段类型填主结果、路径、来源、状态、不确定性和变更记录。开始写 partial，阶段完成更新，最终逐键核对。只有带实际 glossary 的审计 complete 且任务其他要求完成，result 才为 complete。
