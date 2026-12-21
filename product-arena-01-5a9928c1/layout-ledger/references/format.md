# 接口与格式

本格式版本为 `1.1`。所有 JSON/Markdown 都是 UTF-8 文本；JSON 使用两空格缩进。`translation_sheet.json` 必须是标准 JSON 数组，每个数组元素是一个单元对象，不允许把逐行 JSON 对象简单改后缀。

`1.1` 相对 `1.0` 的变更仅是 sheet 容器与对应诊断命名：抽取和示例统一写标准数组，覆盖审计统一报 `SHEET_PARSE_ERROR`；为迁移已有工作文件，审计仍兼容旧版 JSON Lines 输入，但不生成或交付该格式。单元字段、坐标身份、哈希算法、覆盖状态和退出码不变。示例目录中的全部内容均为合成数据。

## 命令行

### 抽取

```bash
python3 scripts/extract_layout.py \
  --input SOURCE.pdf \
  --outdir WORK/ledger \
  --work WORK/pdftotext \
  [--tool pdftotext] [--low-text-chars 40] [--low-text-words 8]
```

- `--input`：PDF，或已存在的 `pdftotext -bbox-layout` XHTML。扩展名为 `.pdf` 或文件头为 `%PDF` 时走 PDF 路径，否则按 XHTML 解析。
- `--outdir`：三份抽取产物的目录。
- `--work`：PDF 转换 XHTML 的指定工作目录。脚本不调用系统临时目录。
- `--tool`：已安装的 pdftotext 命令或路径；默认值 `pdftotext`，通过 PATH 查找。
- 低文本阈值是预警阈值，不是删除阈值。每页满足“非空白字符数低于阈值 **或** 空格分词数低于阈值”即预警。
- 成功抽取返回 0，即使 intake 是 `warning`。转换、读取或 XML 解析失败返回 2，同时尽可能留下 `status=failed` 的 intake、空 ledger 和空 sheet。

PDF 实际调用为：

```text
pdftotext -bbox-layout -enc UTF-8 INPUT.pdf WORK/DOCUMENT_HASH_PREFIX-bbox.xhtml
```

XHTML 输入不会假装调用过 Poppler，`extraction.mode=xhtml`、`tool=direct-xhtml`。

### 覆盖审计

```bash
python3 scripts/audit_coverage.py \
  --ledger WORK/ledger/layout_units.json \
  --sheet WORK/ledger/translation_sheet.json \
  --outdir OUTPUT
```

- complete / partial：返回 0。
- invalid、输入无法读取或结构无法处理：返回 2。
- 即使 partial 或 invalid，也尽量生成三份检查产物；缺译占位不是译文。

## `layout_units.json`

顶层字段：

| 字段 | 含义 |
|---|---|
| `schema_version` | 当前为 `1.1` |
| `source_file` | 调用时输入路径，不声称是规范绝对路径 |
| `document_sha256` | 原始输入文件字节的 SHA-256；PDF 模式哈希 PDF，不是转换后的 XHTML |
| `extraction_mode` | `pdf` 或 `xhtml` |
| `unit_count` | `units` 数量 |
| `units` | 按推断阅读次序排列的来源单元 |

每个单元至少包含：

| 字段 | 类型与约束 |
|---|---|
| `unit_id` | `p页-b原始块序号-源文哈希前十位`；是坐标/内容身份，不是预设语义段号 |
| `page` | 从 1 开始的 XHTML 页序 |
| `bbox` | `{xMin,yMin,xMax,yMax}`，数值来自 block 属性 |
| `column` | 从 1 开始的几何推断栏号；通栏块也保留此字段，并另看 `column_span` |
| `kind` | `title/abstract/heading/paragraph/caption/table_caption/table_header/formula/reference/header/footer` 等启发式类别 |
| `source` | 原 XHTML word 文本按物理行加空格、再按行加空格连接；不润色、不纠错、不摘要 |
| `source_sha256` | 对上述 UTF-8 `source` 字符串计算的 SHA-256 |
| `translation` | 抽取时为空；翻译只在 sheet 填 |
| `status` | 抽取时为 `untranslated` |
| `locator` | 文档哈希、页、bbox、栏、通栏状态、原始块序号、阅读次序、坐标系说明 |
| `rationale` | 抽取时为空；翻译后必须给具体译法依据 |
| `notes` | 抽取/翻译备注；数组是示例实现的常用类型 |
| `reading_order` | 页内推断阅读序，单独保存，不改变原始块序号 |
| `column_span` | `full`、`column` 或 `single` |

`source_sha256` 检验单元字符串自一致性；`document_sha256` 把 locator 绑到输入文件。若攻击者同时重写所有内容，单次审计不能替代外部签名或重新运行抽取，因此交付时保留原始文件哈希和运行记录。

## `translation_sheet.json`

初始 sheet 是 ledger `units` 的完整数组复制，顶层就是 `[...]`，顺序完全相同。译者只允许改变各数组元素中的：

- `translation`：字符串；
- `status`：`translated`、`untranslated`、`needs_review`；
- `rationale`：字符串，完整翻译必须非空；
- `notes`：备注，建议数组。

其他必填字段必须与 ledger 完全一致。不得新增虚构 unit 来代替缺译，也不得复制旧数组项制造覆盖率。空 `translation` 必须配 `untranslated`；非空译文必须配 `translated` 或 `needs_review`。

审计优先把输入解析为标准 JSON 数组；完整 JSON 解析失败时才尝试旧版逐行 JSON 对象格式，单个紧凑旧记录也走兼容路径。数组诊断中的 `line` 是从 1 开始的数组索引；兼容模式下它表示物理行号。非对象数组项和逐行解析失败均以 `SHEET_PARSE_ERROR` 拒绝。

## `intake_report.json`

主要字段：

- `status`：`ok`、`warning` 或 `failed`；
- `extraction`：模式、工具版本、实际命令、返回码、stderr、工作 XHTML 路径及相应哈希（适用时）；
- `pages`：页尺寸、块数、字符/词数、低文本布尔值；
- `column_count_by_page`：几何推断栏数；
- `warnings`：带 `code`、严重级别和定位的预警；
- `low_text_pages`：低文本页数组；
- `duplicate_groups`：相同 source 哈希的 unit、原文和 locators，绝不自动删除；
- `continuation_candidates`：`from_unit_id`、`to_unit_id`、page/column 边界、置信度、理由、两端 locator、`auto_merged=false`；
- `manual_takeover`：需要渲染、OCR 或人工判断的位置与动作。

`warning` 不表示翻译失败，而表示抽取结果必须检查。接续候选也不是已证明的段落关系。

## 覆盖报告与 Markdown

`coverage_report.json` 的关键字段：

- `status`：`complete`、`partial`、`invalid`；
- `integrity_status`：`pass` 或 `fail`；
- `ledger_file_sha256` / `sheet_file_sha256`：审计时文件哈希；
- `counts`：ledger 单元、sheet 数组项、完整翻译、非空译文、缺项、未译、待复核、无效拒绝数；
- `coverage_ratio`：`fully_translated / ledger_units`，只计有非空译文、`translated` 状态和非空 rationale 的有效行；
- 缺项、未译、待复核、无效、重复、未知 unit 的列表；
- `out_of_order`、`source_tampering`、`integrity_errors`；
- `preservation_warnings`：数字、方括号文献标记、圆括号公式/年份编号的启发式差异；
- `limitations`：结构覆盖不等于语义质量或视觉阅读顺序正确。

状态判定：

1. 任一 ledger/sheet 完整性错误、重复、未知、乱序、来源或 locator 不一致、状态矛盾等 → `invalid`。
2. 完整性通过但有缺失数组项、空译文、待复核或缺 rationale → `partial`。
3. 其他情况 → `complete`。

`bilingual.md` 和 `translation_zh.md` 始终按 ledger 顺序生成。缺失、空译文或无效记录显示带 `unit_id/page/bbox` 的占位。双语文件逐单元含 source、中文、rationale、notes、source SHA 和完整 locator。审计不会重写 ledger 或 sheet。

## 正式 `result.json`

字段由当前 `/input/case.json` 的 `output_contract` 决定，不能用本示例替代正式合同。实现应当：

1. 深复制合同对象的所有键和嵌套扩展值；
2. 用外层实际 `case.case_id` 填 `case_id`；
3. 按合同原字段类型写主结果、产物路径、来源、状态、不确定性和变更记录；
4. 开始时写 partial，阶段完成时更新，最终逐键核对；
5. 所有最终文件位于 `/app/output`，中间文件位于 `/app/work`。

合成示例特意包含 `contract_extension` 额外对象，`run_example.py` 验证它原样保留，以演示动态合同而非固定字段白名单。
