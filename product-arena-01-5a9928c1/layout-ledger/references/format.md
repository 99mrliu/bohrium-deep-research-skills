# 接口与格式 · layout-ledger 3.0

所有资源均为 UTF-8 文本；JSON 使用两空格缩进。完整 sheet、packet 和 answers 都是**标准 JSON 对象数组**。
3.0 保留坐标身份、source 哈希、实际 glossary、阻断式锚点 QA 和 clean 派生；模型不再编辑完整批次行，只写 compact answers。
旧标准 JSON 完整 sheet 仍可作为 split/merge 与 audit 输入；旧逐行 sheet 仅由审计器为迁移兼容读取。v2 manifest 不受兼容支持。

## 命令行

### 抽取

```bash
python3 scripts/extract_layout.py \
  --input SOURCE.pdf --outdir WORK/ledger --work WORK/pdftotext \
  [--tool pdftotext] [--low-text-chars 40] [--low-text-words 8]
```

- `--input` 为 PDF 或已有 `pdftotext -bbox-layout` XHTML；扩展名 `.pdf` 或文件头 `%PDF` 走 PDF 路径，否则按 XHTML 解析。
- PDF 临时 XHTML 只进入 `--work`，实际调用含 `-bbox-layout -enc UTF-8`；直接 XHTML 模式记录 `tool=direct-xhtml`。
- 低文本阈值只预警不删除；成功返回 0（intake 可为 warning），读取、转换或 XML 失败返回 2，并尽量留下失败诊断。

### split：packet 与 answers 分离

先复制初始完整 sheet 作为 original，再执行：

```bash
cp WORK/ledger/translation_sheet.json WORK/original_translation_sheet.json
python3 scripts/batch_sheet.py split \
  --sheet WORK/original_translation_sheet.json --outdir WORK/batches --batch-size 8
```

`--batch-size` 必须为正整数；原 sheet 有重复/无效 unit_id、无效 status 或非字符串 translation/rationale 时拒绝 split。
每批生成：

- `packet_001.json`：模型只读证据，每项**恰好**为 `unit_id/page/kind/source`；没有 bbox、locator、hash、译文或 provenance 扩展。
- `answers_001.json`：模型唯一可编辑文件，每项默认**恰好**为 `unit_id/translation/status/rationale`；初始值复制原 sheet 的这三个答案字段。
- `manifest.json`：`schema_version=3.0`、原 sheet SHA-256、总记录数、批大小、答案必填/可选字段、合法状态和 merge 政策。

每个 manifest batch descriptor 记录 `batch_index`、`packet_path`、`answers_path`、`offset`、`count`、`unit_ids`、`initial_packet_sha256`。
空数组可形成零批 manifest；新生成文件名使用三位编号。packet 必须保持字节不变，模型无需也不应复述 source/page/kind。

answers 行必填 `unit_id/translation/status/rationale`，仅可另加 `notes`；`source` 及其他任何字段都是拒绝项，而不是被忽略的字段。

### merge：认证、严格校验、原行恢复

```bash
python3 scripts/batch_sheet.py merge \
  --sheet WORK/original_translation_sheet.json \
  --manifest WORK/batches/manifest.json \
  --output WORK/ledger/translation_sheet.json
```

merge 读取原始完整 sheet、manifest、所有 packet 和 answers，并依次执行：

1. 校验原 sheet 文件 SHA-256 与 manifest 相同，manifest 版本、总数、批数和答案字段契约合法；v2 manifest 返回 2。
2. 校验输出不覆盖 original、manifest、packet 或 answers；artifact 路径必须是 manifest 目录内不重复的直接 `.json` 子文件。
3. **每批先验证 packet 当前字节 SHA-256 与 initial hash 相同**，再检查 packet 字段集合及其 page/kind/source/unit_id 与原 sheet 一致。
4. 校验 descriptor 的 offset/count/unit_ids 连续覆盖原 sheet；再校验 answers 数量、非空 unit_id、唯一性、未知项、缺失及全局顺序。
5. 每个 answer 必须含四个默认字段，除可选 notes 外不得有其他键；translation/rationale 必须为字符串，status 只接受 `translated/untranslated/needs_review`。
6. 对原始完整行 `deepcopy`，只应用 `translation/status/rationale` 和显式出现的 `notes`；unit_id 以及全部 source/provenance/hash/locator/扩展字段来自原行。
7. 只有全部 packet 和 answers 通过后才创建输出目录或写文件；任一失败返回 2，stderr 带错误代码，不写合并输出。

merge 不判断 translation 与 status 的非空逻辑关系，也不判断术语或锚点质量；这些由后续 audit 检查。notes 未出现时保留原值。
未编辑 roundtrip 直接复制 original 字节，因此即使原 JSON 排版非规范也字节一致；有合法编辑时输出两空格缩进的完整标准 JSON 数组。

### 覆盖、术语和锚点审计

```bash
python3 scripts/audit_coverage.py \
  --ledger WORK/ledger/layout_units.json \
  --sheet WORK/ledger/translation_sheet.json \
  --glossary WORK/ledger/glossary.csv --outdir OUTPUT
```

- `--glossary` 是通用 CLI 可选项，但**正式运行必须提供本案例实际术语表**。
- complete/partial 返回 0；invalid、输入无法读取或配置无法处理返回 2。
- 即使 partial/invalid，也尽量生成 `bilingual.md`、`translation_zh.md`、`translation_clean.md` 和 `coverage_report.json`。
- 审计绝不自动改 ledger、sheet 或译文。

## `glossary.csv`

表头必须恰好包含五列（顺序不限，UTF-8 BOM 可读）：

| 列 | 规则 |
|---|---|
| `source` | 非空源术语；原文出现即触发检查 |
| `target` | 非空锁定译名；译文中必须出现 |
| `case_sensitive` | 空值默认 false；支持 true/false、yes/no、1/0 |
| `forbidden_variants` | 多个禁用变体以 `|` 分隔，可为空 |
| `note` | 本案例依据、上下文或人工审校说明，可为空 |

匹配采用字面量，不执行正则；英文/数字 token 两端使用 ASCII 边界。同一 case policy 控制 source、target 和禁用变体，默认大小写不敏感。
CSV 含逗号时使用标准引号；竖线为变体分隔符，不支持字面竖线变体。至少一条规则；非法布尔、重复规则、目标含禁用变体等均拒绝。
每条源文命中规则形成逐单元证据，所有 kind 一视同仁。无可用非空译文时标 `not_checked`，由覆盖检查负责缺译，避免重复计数。

- `LOCKED_TARGET_MISSING`：原文出现 source，译文无 target；
- `FORBIDDEN_VARIANT_PRESENT`：译文出现一个或多个禁用变体。

同一 unit-term 可含两个代码，只算一个 `glossary_errors`；`glossary_violations` 另计原子问题。两者均为 0 才可能 complete。

## `layout_units.json`

顶层字段：

| 字段 | 含义 |
|---|---|
| `schema_version` | 当前 `3.0` |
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
| `translation/status` | 抽取时分别为空和 `untranslated`；翻译只写 answers 和派生完整 sheet |
| `locator` | 文档哈希、页、bbox、栏、块序、阅读次序、坐标系 |
| `rationale/notes` | 抽取时为空/抽取备注；完整翻译须有具体 rationale |
| `reading_order/column_span` | 页内推断次序及 full/column/single |

source 哈希检验单元字符串自一致性，document 哈希绑定 locator；同时重写所有来源与哈希不能替代外部签名或重新抽取。

## 完整 `translation_sheet.json` 与 compact answers

初始完整 sheet 是 ledger `units` 的数组复制。v3 模型只接触 packet 和 answers；merge 自动恢复完整 sheet，不要求模型携带元数据。
最终完整 sheet 中答案字段为：

- `translation`：字符串；
- `status`：`translated`、`untranslated`、`needs_review`；
- `rationale`：字符串，完整翻译必须非空；
- `notes`：可选答案备注；缺省时 merge 保留原值。

audit 要求空译文必须配 `untranslated`，非空译文配 `translated` 或 `needs_review`。该逻辑不在 merge 重复实现。
审计优先解析标准数组；失败时才尝试旧迁移格式。数组诊断 `line` 是从 1 开始的数组索引，旧兼容模式表示物理行号。

## `intake_report.json`

主要字段：`status=ok/warning/failed`；抽取模式、工具版本、命令、返回码、stderr、临时转换路径和哈希；页尺寸/块数/低文本状态；
`column_count_by_page`；warnings；`duplicate_groups`；带两端 locator 且 `auto_merged=false` 的 `continuation_candidates`；`manual_takeover`。
warning 表示需人工查看，接续候选不是已证明关系。

## 保留性锚点检查

`preservation_errors` 每项含 `unit_id`、`category`、`expected`、`actual`、`evidence` 和 `manual_action`，`resolved=false`。
旧字段名 `preservation_warnings` 仅为兼容别名，3.0 中同样阻断 complete。

| category | 规则 |
|---|---|
| `citation` | 方括号数字引用多重集 |
| `number` | 未由其他类别覆盖的独立数字多重集 |
| `equation_label` | 圆括号数字/多级编号多重集（也可捕获年份供复核） |
| `doi` | 常见 `10.xxxx/...` DOI，大小写归一；DOI 位于 URL 内时不重复计 DOI |
| `url` | http/https/ftp/www URL，保守去除句末标点 |
| `numeric_unit` | 常见温度、长度、质量、时间、浓度、能量等带数单位；数值和单位共同比较 |
| `formula_body` | kind=formula 时，去掉尾部独立公式编号后删除全部空白再比较；编号另由 equation_label 检查 |

独立数字排除引用、编号、DOI/URL 和带数单位内字符；formula 只做 formula_body + equation_label，避免重复报通用 token。
规则保守，合法数字格式转换或罕见单位可能需人工判断；未清零前仍 partial，不能由脚本自动“修复”。

## 覆盖报告与 Markdown

`coverage_report.json` 含 `schema_version=3.0`、`status=complete/partial/invalid`、`integrity_status`、`qa_status`、ledger/sheet/glossary 文件 SHA-256。
`counts` 记录总单元、sheet 项、完整翻译、非空译文、缺项、未译、待复核、拒绝项、锚点和术语各层计数。
`coverage_ratio=fully_translated/ledger_units`，不抵消术语或锚点错误；报告还列缺项、重复、未知、乱序、篡改、rationale 和逐项证据。
状态判定：任一完整性错误为 invalid；否则任何覆盖缺口、needs_review、缺 rationale、术语失败或锚点差异均为 partial；QA 全零才 complete。
`bilingual.md` 和 `translation_zh.md` 按 ledger 顺序；`translation_clean.md` 无标题和逐单元元数据，缺译/无效项用显式定位占位。

## 正式 `result.json`

字段由当前 `/input/case.json` 的 `output_contract` 决定：深复制所有键及嵌套扩展，用真实 case_id，按原类型填结果、路径、来源和限制。
开始写 partial，阶段完成时更新，最终逐键核对；最终文件位于 `/app/output`，中间文件位于 `/app/work`。
只有带实际 glossary 的审计 complete 且任务其他要求完成，result 才为 complete。
