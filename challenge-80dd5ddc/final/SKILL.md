---
name: format-native-evidence
description: 将异构本地科研资料规范化为可精确复核的原生证据坐标，并审计问题覆盖、答案到论断/来源/版本的逐项回链；适用于多文件检索、跨格式引用、证据覆盖检查、冲突与缺证提示的科研知识库问答任务。
---

# Format Native Evidence：格式原生证据规范化

## 1. 目标与边界

本 Skill 的中心不是生成貌似合理的答案，也不是通用 BM25 问答流水线，而是把不同格式的资料变成**可回链、可逐字审计、可识别陈旧来源的证据单元**。词法检索只用于发现候选单元；最终引用必须落到文件相对路径、SHA-256 和该格式自己的坐标。

可处理：UTF-8 TXT/Markdown、CSV、TSV、JSON、JSONL/NDJSON、PDF、DOCX、XLSX。PDF 仅在本机已有 `pdftotext` 时抽取；其余抽取仅使用 Python 标准库。脚本不访问网络、不读取账号或凭证、不修改原始资料。

### 适用

- 多目录、多格式、含重复副本或历史版本的本地科研资料库。
- 需要“论断—原文—原生坐标—文件哈希”逐项对应的问答或交接。
- 需要区分无匹配、无文本、权限失败、格式不支持、解析失败和证据冲突。
- 需要保留案例元数据、行政说明和显式版本关系，而不是按文件时间猜版本。

### 不触发或不能单独完成

- 纯网页研究、必须联网获取资料、必须访问私有文献账号的任务。
- 扫描件 OCR、图片文字识别、语义蕴含证明、科学结论真实性评审。
- Office 排版编辑、幻灯片渲染、取证目录鉴定、哈希链日志或通用答案生成。
- 需要公式重算、Excel 日期格式还原、Word 批注/修订完整重建的任务。
- 用户明确要求绕过权限、跟踪未知符号链接或读取受限凭证时；应拒绝并记录限制。

## 2. 不可违反的规则

1. **先写部分结果**：读取 `/input/case.json` 后立即 bootstrap `/app/output/result.json`，再开始耗时索引。
2. **读实际文件**：不得根据文件名、领域标签或扩展名猜正文；根 `case.json`、`task.md` 只作案例上下文，不进入材料证据单元。
3. **坐标不统一抹平**：行范围、CSV 行列、JSON Pointer、JSONL 行号、PDF 页/段、DOCX 段/表格单元格、XLSX 工作表/单元格必须保留。
4. **引用逐字**：`quote` 必须是所引索引单元 `text` 的连续、精确、非空白子串。不得擅自改变大小写、空白、标点、数字或换行。审计会计算 `char_start`/`char_end`；若草稿提供则必须一致。
5. **版本不猜**：不得用 mtime、文件名中的“new/final”或目录先后推断当前版本。优先遵循案例元数据的明确规则和带引用的行政说明；冲突时并列记录。
6. **哈希不等于版本新旧**：SHA-256 只标识字节内容和发现陈旧引用；相同哈希只说明内容相同，不证明哪份是新版。
7. **错误不掩盖**：单文件失败不能中止其他文件；最终必须保留错误、跳过和恢复建议。无证据时明确“没有检索到足够依据”，不得补造。
8. **审计不冒充语义证明**：通过只表示引文字符串、定位与哈希检查通过，不表示证据在语义上支持答案。
9. **原始字段不丢**：最终 `result.json` 必须含 `case_id` 和原始 `output_contract` 的每个字段；缺失字段保留为 `null`，并降为 `partial`。
10. **论断回链**：每个 evidence 型 answer 都必须保留非空 `question`、`answer` 和 `claims`；claims 写 `citation_indices`，引文可写 `claim_ids`，两者若同时出现必须一致。每个 claim 至少有一条通过审计的来源。
11. **冲突并列**：冲突必须在 `conflicts` 中保留双方文本和引用。已解决要有明确规则与选中方；未解决的 `resolution` 自身要写具体的 `reason` 或 `uncertainty`，并在 answer/顶层 uncertainty 明示，不能静默选版本。
12. **逐题覆盖**：若 `case.json` 显式声明 `questions`（或在 metadata/task/workorder/input 中声明 `questions`/`requested_questions`/`queries`），保留其 `id` 与原文；answer 用 `question_ids` 或 `question_id` 回指并在 `question` 复述。不得遗漏声明的问题、伪造未知 question ID，或从 task 自由文本猜题。

## 3. 固定运行契约

- 输入根：`/input`
  - `/input/case.json`：案例标识、元数据、`output_contract`；必须解析。
  - `/input/task.md`：原始任务说明；必须阅读。
  - 其余递归常规文件：材料；全部进入 inventory，包括不支持或不可读文件。
- 工作目录：`/app/work`
  - 推荐索引：`/app/work/native_index.json`
  - 推荐检索：`/app/work/search-*.json`
  - 推荐草稿：`/app/work/draft.json`
  - 推荐审计：`/app/work/audit.json`
- 最终目录：`/app/output`
  - 必须有 `/app/output/result.json`。
  - 可交付的其他可编辑清单也放这里；本 Skill 不创建渲染件，不虚构 PDF/PNG。
- 安装路径：所有命令以 `/skills/weekly-skill` 为 Skill 根目录。
- 运行环境：Python 3；除可选 `pdftotext` 外无第三方依赖。

## 4. 精确工作流

### 步骤 A：读取合同并尽早建立部分结果

先读 `/input/task.md` 与 `/input/case.json`，识别实际问题、指定版本规则、必需输出字段和证据范围。然后执行：

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/evidence_audit.py bootstrap \
  --case /input/case.json \
  --output /app/output/result.json \
  --reason "已读取案例合同；资料索引、答案与引文审计尚未完成"
```

bootstrap 会保留合同字段并写入 `status: partial`。若案例 JSON 不可读，它仍尝试写出带 `case_id: null` 和错误的部分结果并返回非零；不得因此删除该文件或声称完成。

### 步骤 B：建立原生证据索引

```bash
python3 /skills/weekly-skill/scripts/native_index.py \
  --input /input \
  --output /app/work/native_index.json
```

只有明确知道 CSV/TSV 第一行不是表头时才加 `--csv-header never`。默认把首个逻辑行当表头，同时仍把表头自身索引为证据。

PDF 可指定已有工具和单文件超时：

```bash
python3 /skills/weekly-skill/scripts/native_index.py \
  --input /input \
  --output /app/work/native_index.json \
  --pdf-tool pdftotext \
  --pdf-timeout 60
```

索引器返回 0 表示流程写完索引，**不表示所有文件抽取成功**。必须检查：

- `case.metadata`、`case.output_contract`、`case.task_text`；
- `inventory[*].path/type/size/permissions/read_status/sha256/extraction_status/skip_reason`；
- 目录容器同样进入 inventory（`kind: directory`、`skip_reason: directory_container`）并计入 `stats.directories`，不生成证据单元；
- `errors`、`stats`、`duplicates`；
- `units[*].evidence_id/text/locator/sha256`。

`status: partial` 时继续处理可读文件，同时把不可用范围带入答案不确定性。返回 2 才是输入根、参数或输出写入等致命失败；此时保留早期部分结果并报告无法索引。

### 步骤 C：先查行政说明和版本规则，再查问题

行政说明若是材料文件，会与正文一样成为证据。先检索“版本、有效、作废、替代、current、supersede、release”等实际相关词，再检索各问题实体与同义词。不得因某文件较新而覆盖明确说明。

示例命令（把占位词换成当前案例的实际词）：

```bash
python3 /skills/weekly-skill/scripts/evidence_search.py \
  --index /app/work/native_index.json \
  --query "明确的行政版本关键词" \
  --query "问题中的实体或精确短语" \
  --limit 20 \
  --per-path-limit 3 \
  --output /app/work/search-main.json
```

可按需缩小范围：

```bash
python3 /skills/weekly-skill/scripts/evidence_search.py \
  --index /app/work/native_index.json \
  --query "待查短语" \
  --path-contains "目录或文件名片段" \
  --format json --format jsonl \
  --limit 20 \
  --output /app/work/search-filtered.json
```

`--per-path-limit N` 用于避免同一文件或历史副本占满 `--limit`，让高排名结果覆盖更多文件；`selection` 会记录返回路径计数和“匹配但未返回”的数量。输出保留 `total_matching_units`，因此限额不等于隐藏其他匹配。

每个命中都带 `locator` 和原始 `text`。检索额外使用与 quote 分离的 `search_context`（标题栈、CSV 行上下文、JSON 祖先字段、DOCX 表格行、XLSX 工作表/行上下文）以及原生字段名，因此查询表头、JSON 字段名或中文短语也能发现候选；`text` 仍保持可逐字引用。`matched_fields` 说明命中了哪些检索字段；文档侧与查询侧使用一致的中文 bigram 形式，`matched_cjk_bigrams` 解释非字面短语命中的中文二元组。bigram 只帮助候选排序和召回，不能作为逐字引文。

召回不足时依次使用：精确短语、实体同义词/缩写、`--match all` 要求全部词项、`--exclude-path` 排除明确无关目录。英文保守词形与中文 bigram 只用于候选发现，不放宽 quote 审计。`status: empty`、`results: []` 是诚实结果，不是命令错误；换一个由资料内容支持的查询词，仍为空则说明缺什么。不得把词法得分当作置信度、语义相似度或正确答案概率。

### 步骤 D：组织草稿并保留案例合同字段

将答案写到 `/app/work/draft.json`。除原始合同字段外，推荐结构如下；以下只是接口形状，不是任何正式案例的答案：

```json
{
  "case_id": "从案例元数据复制",
  "summary": "由实际证据支持的简要结论；缺证时明确说明",
  "answers": [
    {
      "question_ids": ["可选：声明问题的 id；单题也可用 question_id"],
      "question": "原始问题",
      "answer": "只写证据允许的论断",
      "citations": [
        {
          "evidence_id": "ev_从索引复制",
          "quote": "从该单元 text 连续复制的原文",
          "locator": "可直接从索引复制完整对象，或省略后由审计附加",
          "claim_ids": ["claim-1"]
        }
      ],
      "claims": [
        {"id": "claim-1", "text": "这一条关键论断", "citation_indices": [0]}
      ]
    }
  ],
  "status": "complete",
  "sources": [],
  "uncertainty": ["缺证、冲突、解析范围或语义判断限制"],
  "errors": [],
  "change_records": [
    {"action": "draft", "detail": "实际执行过哪些检索、取舍和恢复"}
  ]
}
```

每条关键论断至少有一条直接原文引用；一条引用不要强行支撑多个不同论断。引用版本规则时，给出行政说明材料的 evidence ID 和逐字 quote。若案例根元数据本身规定版本，可另加 `case_metadata_refs`，每项含 `path: "case.json"`、RFC 6901 `pointer` 和精确 `quote`；它不是材料 evidence ID，不能冒充材料引文。

发现冲突时不要只留有利版本。在 answer 的 `conflicts` 中为每方写 `id/text/citation_indices`，`resolution.status` 为 `resolved` 时还要写 `rule`、`selected_side_id` 与 `rule_citation_indices`，用有效引文支持裁决规则；`unresolved` 时在 `resolution` 中写具体 `reason` 或 `uncertainty`，并保留 answer/顶层 uncertainty。只有无关的全局免责声明而没有冲突专属原因会被拒绝。审计检查双方引用、回链和解决规则，最终生成 `conflict_report`。没有依据时，答案写“在已索引且可读的资料中未找到依据”，并使用 `status: "no_evidence"`、`citations: []` 和 `evidence_gap`。`evidence_gap.missing` 说明缺哪类材料或字段，`evidence_gap.searched` 列出已查范围或空检索记录；不得为满足引文数量而伪造 citation。也可用 `insufficient_evidence`、`unanswerable` 或 `abstained` 表示同类状态。空白缺口/检索说明、缺证却带 citations、或 evidence 型 answer 缺 question/answer/claims，审计均失败。

### 步骤 E：逐字、定位与陈旧性审计

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py audit \
  --index /app/work/native_index.json \
  --draft /app/work/draft.json \
  --report /app/work/audit.json
```

- 返回 0：`pass`，所有证据型答案的引文检查通过；合规的 no-evidence 回答也可通过，并在 `summary.abstained_answers` 计数。
- 返回 1：`fail`，存在未知 evidence ID、quote 不匹配、纯空白 quote、字符跨度/locator 不匹配、claim 回链不一致、冲突结构无效、缺引文、来源不可读或 SHA-256 已变化。
- 返回 2：参数、索引/草稿读取或报告写入等致命错误。

`stale_evidence` 表示当前源文件哈希不同于索引哈希。此时不要继续引用旧单元：重新索引，复制新 evidence ID/原文/定位，再审计。若原文件已不存在或变成符号链接，明确报告无法复核。

### 步骤 F：最终收尾

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py finalize \
  --index /app/work/native_index.json \
  --draft /app/work/draft.json \
  --output /app/output/result.json \
  --audit-report /app/work/audit-final.json
```

finalize 会重新审计、附加原生 locator 与字符跨度，生成 `sources`/`verified_sources`、`claim_source_links`、`conflict_report`、`coverage_report`、`question_coverage_report` 和 `case_metadata_ref_report`，并保留合同字段。coverage 报告逐文件列出证据单元数、已引用单元数和抽取状态，并给出目录清单、逐 answer 的 `answer_coverage`、冲突/证据缺口计数和显式问题覆盖；保留整数 `answers` 计数以兼容既有读取方。未引用文件只表示覆盖观察，不自动推断为遗漏。

- 返回 0 且 `status: complete`：合同字段非空、审计通过、索引无错误且没有空/不可读的支持格式材料。
- 返回 1 且 `status: partial`：缺字段、无效/陈旧引文、草稿错误、空证据、支持格式材料不可读或抽取不完整等；结果仍已落盘，应读取 `finalization_issues` 修复后重跑。
- 返回 2：索引或草稿读取等致命问题；脚本仍尽可能写出部分结果。

不能为追求 `complete` 删除错误、虚构字段或删去不确定说明。若时间不足，保留可复核的部分结果比无依据的完整叙述更好。

## 5. `output_contract` 的鲁棒处理

脚本支持两种常见形状：

```json
{"output_contract": {"summary": "说明", "answers": "说明", "uncertainty": "说明"}}
```

```json
{"output_contract": ["summary", "answers", {"name": "uncertainty"}]}
```

也支持 `{"fields": [...]}` 或 `{"fields": {...}}`，列表项可用 `name`、`field`、`key` 或 `id`。无论草稿是否遗漏，bootstrap/finalize 都建立全部字段和 `case_id`；缺失值设为 `null` 并触发 `partial`。无法识别的合同项会记录为错误，不会静默改名。

## 6. 原生坐标与抽取状态

| 格式 | 定位核心 | 重要限制 |
|---|---|---|
| TXT/Markdown | `line_start`、`line_end`、`heading_context` | 仅 UTF-8；按空行和 ATX 标题组织单元 |
| CSV/TSV | 逻辑 `row`、`column`、`header`，另有物理行范围 | 默认首行是表头；引号内换行由 CSV 解析器处理 |
| JSON | RFC 6901 `pointer` | 字符串为解码后的值；数字保留源词形；重复对象键报错 |
| JSONL/NDJSON | 物理 `line` + `pointer` | 单行错误被记录，其他行继续 |
| PDF | `page` + `paragraph` | 依赖 pdftotext；无 OCR；阅读顺序受原文和工具影响 |
| DOCX | 正文 `paragraph`，或 `table/row/column/paragraphs` | 仅主 document.xml；不覆盖页眉、脚注、批注和修订 |
| XLSX | `sheet`、`cell`、行/列 | 读取存储值/共享或内联字符串；不重算公式、不还原显示格式 |

完整定义见 `references/native_locators.md`。目录容器也在 inventory 中记录路径、权限和 `directory_container` 跳过原因，但不产生引文；不支持类型仍有大小、权限和 SHA-256，但 `extraction_status: skipped`；符号链接不跟随。空文件、JSONL 部分失败、PDF 无文本和工具缺失各有显式记录。

## 7. 权限、不确定性与恢复

- 权限失败：记录 `permission_denied` 或 `read_error`，不 chmod、不提权、不尝试替代账号；继续其他文件。
- 符号链接：记录 `symlink_not_followed`，需要其内容时说明必须由输入方提供常规文件。
- 不支持：记录扩展名和跳过原因；若它可能是必需证据，最终说明覆盖缺口。
- PDF 工具缺失：记录 `tool_unavailable`；无文本记录 `no_text`，不得把无文本等同于无内容。
- JSON/OOXML 损坏：记录具体文件和解析错误，继续其他资料；可请求有效副本。
- 重复文件：在 `duplicates` 按 SHA-256 分组，但不自动删除、不自动指定主版本。
- 版本冲突：引用显式说明，记录冲突和采用规则；没有规则则不判断新旧。
- 空检索：保留查询与空结果，说明只代表当前索引和词法方法没有命中。
- 不确定性至少区分：材料缺失、文件不可读、文本未抽取、证据未命中、证据互相冲突、语义尚未由人确认。

## 8. 最终自检

提交结果前逐项确认：

- [ ] `/app/output/result.json` 存在，`case_id` 正确，原始合同字段一个不少。
- [ ] 早期部分结果没有被无输出的长时间运行所取代。
- [ ] inventory 覆盖所有常规材料；不支持、符号链接、权限和解析失败均有状态。
- [ ] 根 `case.json`、`task.md` 未混入材料 units，但元数据和任务已阅读。
- [ ] 关键答案都有精确 quote、evidence ID、原生 locator 和文件 SHA-256。
- [ ] 每个 evidence 型 answer 保留非空 question/answer 与 claims；每条 claim 都有 `citation_indices`，回链与引用一致；quote 字符跨度可复核。
- [ ] 冲突双方均保留引用；已解决冲突有规则和选中方，未解决的 `resolution` 有具体原因且 answer/顶层 uncertainty 明示。
- [ ] 显式声明的问题全部回答，`question_ids`/`question_id` 只引用已有问题；`question_coverage_report` 无 missing/unknown。
- [ ] 根元数据版本规则使用 `case_metadata_refs` 且 quote 与目标标量完全一致。
- [ ] 行政版本说明已作为证据引用；没有用 mtime 或“final”文件名推断版本。
- [ ] 无效、陈旧、缺失引文已修复或使状态保持 `partial`。
- [ ] 空检索、无文本和缺证没有被改写成肯定结论。
- [ ] `evidence_audit.semantic_entailment.checked` 保持 `false`，未宣称机械审计证明科学正确性。
- [ ] `change_records` 反映实际操作，未编造分数、官方对照、软件状态或科学数据。

## 9. 本地合成自检

`examples/` 只生成标注为 SYNTHETIC 的假数据，不含正式案例答案。示例会生成真实最小 DOCX/XLSX，并测试索引、空/非空检索、有效审计与 finalize、无效引文失败。显式指定独立演示根，不能指向 `/input` 或正式 `/app/output`：

```bash
sh /skills/weekly-skill/examples/run_example.sh /app/work/format-native-evidence-synthetic
```

演示根已有非空内容且无安全标记时，生成器会拒绝覆盖。详见 `examples/minimal_example.md` 和 `references/answer_contract.md`。

完整回归使用：

```bash
python3 /skills/weekly-skill/scripts/selfcheck.py --root /app/work/format-native-evidence-selfcheck
```

该入口实际调用示例和全部 CLI，验证字段/中文 bigram 召回排序、每路径限额、目录 inventory、显式逐题覆盖、answer 正文/claim 必填、冲突专属原因、claim 与元数据回链、空白引文和检索范围、字符跨度、陈旧哈希恢复、重复文件、TSV、真实文本 PDF、坏 JSON/JSONL 与权限失败隔离，并比较重复运行的索引/结果 SHA-256。目标根保留 `verification_summary.json`、逐用例日志和 SYNTHETIC 产物。它不声称官方案例结果或语义正确性。
