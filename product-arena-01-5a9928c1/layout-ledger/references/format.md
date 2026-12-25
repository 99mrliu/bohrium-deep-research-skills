# 接口与格式 · layout-ledger 2.0

所有交付资源为 UTF-8 文本；JSON 使用两空格缩进。`translation_sheet.json` 与批次文件都是**标准 JSON 对象数组**，不是逐行拼接对象。示例目录全部内容均为合成数据。2.0 保留 1.x 的坐标身份、source 哈希和标准数组，新增真实术语表、阻断式锚点 QA、安全批次合并和 clean 中文派生视图。旧逐行 sheet 只由审计器为迁移兼容读取，所有新生成文件均为数组。

## 命令行

### 抽取

```bash
python3 scripts/extract_layout.py \
  --input SOURCE.pdf --outdir WORK/ledger --work WORK/pdftotext \
  [--tool pdftotext] [--low-text-chars 40] [--low-text-words 8]
```

- `--input` 为 PDF 或已有 `pdftotext -bbox-layout` XHTML；扩展名 `.pdf` 或文件头 `%PDF` 走 PDF 路径，否则按 XHTML 解析。
- PDF 临时 XHTML 只进入 `--work`。实际调用为 `pdftotext -bbox-layout -enc UTF-8 INPUT WORK/HASH_PREFIX-bbox.xhtml`。
- 直接 XHTML 模式记录 `tool=direct-xhtml`，不假装调用 Poppler。
- 低文本阈值只预警不删除；每页非空白字符数或空格分词数低于对应阈值即预警。
- 成功返回 0（intake 可为 warning）；读取、转换或 XML 失败返回 2，并尽量留下 failed intake、空 ledger、空 sheet。

### 分批与安全合并

先保留完整原始 sheet，再 split：

```bash
cp WORK/ledger/translation_sheet.json WORK/original_translation_sheet.json
python3 scripts/batch_sheet.py split \
  --sheet WORK/original_translation_sheet.json \
  --outdir WORK/batches --batch-size 8
```

- `--batch-size` 必须为正整数，指定每批最大单元数。
- split 生成 `batch_001.json` 等完整小批数组及 `manifest.json`。空数组可形成零批 manifest。
- manifest 记录 `schema_version=2.0`、原 sheet SHA-256、总记录数、批大小、批次路径/起止索引/unit_ids/初始哈希、四个可写字段和 merge 政策。
- 原 sheet 自身有重复或无效 unit_id 时拒绝 split。

翻译若干批后 merge：

```bash
python3 scripts/batch_sheet.py merge \
  --sheet WORK/original_translation_sheet.json \
  --manifest WORK/batches/manifest.json \
  --output WORK/ledger/translation_sheet.json
```

merge 同时以原始完整 sheet 与 manifest 为依据，逐批、逐全局位置验证：

1. 原 sheet 文件哈希与 split 时一致，manifest 描述和批次偏移完整；
2. 每批都是对象数组，unit 非空且唯一，批次路径不重复、不越出 manifest 目录；
3. 批内及全局 unit 顺序与原 sheet 完全一致，无缺失、重复、未知或额外项；
4. 每项字段集合不变；除 `translation/status/rationale/notes` 外所有值（含 source、source_sha256、page、bbox、locator 和其他扩展字段）完全相同；
5. 输出不得覆盖原 sheet、manifest 或批次。

无编辑 roundtrip 直接复制原 sheet 字节，因此即使原 JSON 使用非规范排版也字节一致；有合法编辑时以两空格缩进标准数组写出。任何校验失败返回 2、 stderr 带机器可读错误代码且不写合并结果；成功返回 0。

### 覆盖、术语和锚点审计

```bash
python3 scripts/audit_coverage.py \
  --ledger WORK/ledger/layout_units.json \
  --sheet WORK/ledger/translation_sheet.json \
  --glossary WORK/ledger/glossary.csv \
  --outdir OUTPUT
```

- `--glossary` 是通用 CLI 的可选项，但**正式运行必须提供本案例实际术语表**。
- complete/partial 返回 0；invalid、输入无法读取或配置无法处理返回 2。
- 即使 partial/invalid，也尽量生成 `bilingual.md`、`translation_zh.md`、`translation_clean.md` 和 `coverage_report.json`。
- 审计绝不自动改 ledger、sheet 或译文。

## `glossary.csv`

表头必须恰好包含以下五列（顺序不限，UTF-8 BOM 可读取）：

| 列 | 规则 |
|---|---|
| `source` | 非空源术语；原文出现即触发检查 |
| `target` | 非空唯一锁定译名；译文中必须出现 |
| `case_sensitive` | 空值默认 false；支持 true/false、yes/no、1/0 |
| `forbidden_variants` | 多个禁用变体以 `|` 分隔，可为空 |
| `note` | 本案例依据、上下文或人工审校说明，可为空 |

匹配采用字面量，不执行正则；英文/数字 token 两端使用 ASCII 边界，避免把 `map` 匹配到 `mapping`。同一 `case_sensitive` 策略控制源术语、锁定译名和禁用变体。默认大小写不敏感。CSV 含逗号时使用标准引号；竖线保留为变体分隔符，不支持字面竖线变体。

至少一条规则。空 source/target、非法布尔值、重复源规则、重复禁用变体或目标本身包含禁用变体会拒绝审计。每条源文命中的规则形成逐单元证据，所有 kind 一视同仁，包括标题、正文、图注和页眉页脚。没有可用非空译文的单元标记 `not_checked`，其缺译由覆盖检查负责，避免把同一缺项重复算成术语错误。

术语失败代码：

- `LOCKED_TARGET_MISSING`：源文出现 source，但译文无 target；
- `FORBIDDEN_VARIANT_PRESENT`：译文出现一个或多个禁用变体。

同一 unit-term 可含两个代码，但只算一个 `glossary_errors` 失败检查；`glossary_violations` 另计原子问题数。两者都为 0 才可能 complete。

## `layout_units.json`

顶层字段：

| 字段 | 含义 |
|---|---|
| `schema_version` | 当前 `2.0` |
| `source_file` | 调用时输入路径，不声称规范绝对路径 |
| `document_sha256` | 原始输入字节 SHA-256；PDF 模式哈希 PDF |
| `extraction_mode` | `pdf` 或 `xhtml` |
| `unit_count` / `units` | 单元数及按推断阅读次序排列的单元 |

每个单元至少包含：

| 字段 | 类型与约束 |
|---|---|
| `unit_id` | `p页-b原始块序号-源文哈希前十位`，不是预设语义段号 |
| `page` | 从 1 开始的 XHTML 页序 |
| `bbox` | `{xMin,yMin,xMax,yMax}`，沿用 block 属性 |
| `column` | 几何推断栏号；通栏另看 `column_span` |
| `kind` | title/abstract/heading/paragraph/caption/table_caption/table_header/formula/reference/header/footer 等 |
| `source` | XHTML word 按物理行加空格连接，不纠错、不摘要 |
| `source_sha256` | UTF-8 source 的 SHA-256 |
| `translation/status` | 抽取时分别为空和 `untranslated`；翻译只写 sheet/批次 |
| `locator` | 文档哈希、页、bbox、栏、块序、阅读次序、坐标系 |
| `rationale/notes` | 抽取时为空/抽取备注；译后写具体依据和备注 |
| `reading_order/column_span` | 页内推断次序及 full/column/single |

source 哈希检验单元字符串自一致性，document 哈希绑定 locator。若攻击者同时重写所有来源与哈希，单次审计不能替代外部签名或重新抽取。

## `translation_sheet.json` 与批次

初始 sheet 是 ledger `units` 的完整数组复制。译者只允许改变：

- `translation`：字符串；
- `status`：`translated`、`untranslated`、`needs_review`；
- `rationale`：字符串，完整翻译必须非空；
- `notes`：备注，建议数组。

其他字段必须与 ledger/原 sheet 完全一致，也不能新增/删除键。空译文必须配 `untranslated`；非空译文配 `translated` 或 `needs_review`。批次与完整 sheet 都是数组，不复制旧项制造覆盖率。

审计优先解析标准数组；失败时才尝试旧迁移格式。数组诊断 `line` 是从 1 开始的数组索引，旧兼容模式表示物理行号。非对象项和解析失败以 `SHEET_PARSE_ERROR` 拒绝。

## `intake_report.json`

主要字段：`status=ok/warning/failed`；抽取模式、工具版本、命令、返回码、stderr、临时转换路径和哈希；页尺寸/块数/低文本状态；`column_count_by_page`；warnings；`duplicate_groups`；带两端 locator 且 `auto_merged=false` 的 `continuation_candidates`；`manual_takeover`。warning 表示需人工查看，接续候选不是已证明关系。

## 保留性锚点检查

`preservation_errors` 每项含 `unit_id`、`category`、`expected`、`actual`、`evidence`（页/bbox/kind及源/译匹配）和 `manual_action`，`resolved=false`。旧字段名 `preservation_warnings` 仅为兼容别名，2.0 中同样阻断 complete。

| category | 规则 |
|---|---|
| `citation` | 方括号数字引用多重集 |
| `number` | 未由其他类别覆盖的独立数字多重集 |
| `equation_label` | 圆括号数字/多级编号多重集（也可捕获年份供复核） |
| `doi` | 常见 `10.xxxx/...` DOI，大小写归一；DOI 位于 URL 内时不重复计 DOI |
| `url` | http/https/ftp/www URL，保守去除句末标点 |
| `numeric_unit` | 常见温度、长度、质量、时间、浓度、能量等带数单位；数值和单位共同比较 |
| `formula_body` | kind=formula 时，去掉尾部独立公式编号后删除全部空白再比较；编号另由 equation_label 检查 |

独立数字排除引用、圆括号编号、DOI/URL 和带数单位内字符；带数单位变化不会同时算 generic number。formula 单元只做 formula_body + equation_label，避免再对同一公式重复报数字/单位/引用。规则保守，复杂公式说明、合法数字格式转换或罕见单位可能需人工判断，但报告未清零前状态仍 partial，不能由脚本自动“修复”。

## 覆盖报告与 Markdown

`coverage_report.json` 关键字段：

- `status=complete/partial/invalid`、`integrity_status=pass/fail`、`qa_status=pass/open`；
- ledger/sheet/glossary 文件 SHA-256；
- `counts`：总单元、sheet 项、完整翻译、非空译文、缺项、未译、待复核、拒绝项、锚点错误/错误单元、术语适用检查/失败检查/失败单元/原子问题；
- `coverage_ratio=fully_translated/ledger_units`，不抵消术语或锚点错误；
- 缺项、未译、待复核、无效、重复、未知、乱序、source_tampering、missing_rationale、integrity_errors；
- `preservation_errors`；
- `glossary.checks/errors/unit_evidence`：逐单元、逐命中规则的 expected/actual、source/target/forbidden 证据、note 和人工动作。

状态判定：任一完整性错误为 invalid；否则任何覆盖缺口、needs_review、缺 rationale、术语失败或未解决锚点差异均为 partial；所有 QA 清零才 complete。

`bilingual.md` 和 `translation_zh.md` 按 ledger 顺序，缺译/无效记录显示 unit/page/bbox 占位。`translation_clean.md` 无标题和逐单元元数据，仅以空行连接有效译文；缺译/无效项用带定位的显式占位。三者均从同一 ledger + 同一 sheet 派生。

## 正式 `result.json`

字段由当前 `/input/case.json` 的 `output_contract` 决定：深复制所有键及嵌套扩展，用真实 `case.case_id`，按原字段类型填主结果、路径、来源、状态、不确定性和变更记录。开始写 partial，阶段完成时更新，最终逐键核对；最终文件位于 `/app/output`，中间文件位于 `/app/work`。只有带实际 glossary 的审计 complete 且任务其他要求完成，result 才为 complete。
