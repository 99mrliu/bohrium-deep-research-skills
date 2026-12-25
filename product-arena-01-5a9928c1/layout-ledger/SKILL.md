---
name: layout-ledger
description: "面向 PDF 文献逐段完整翻译的坐标级不可变来源台账：保留页、栏、块坐标与 SHA-256，以真实术语表、分批 sheet、保留性锚点和覆盖审计闭环派生可复核结果。"
---

# Layout Ledger 2.0：先锁定来源，再逐单元翻译

## 何时使用

当输入是科研 PDF 或 `pdftotext -bbox-layout` 生成的 XHTML，且任务要求全文/指定范围翻译、双语对照、页码定位、跨页跨栏检查、术语一致性或漏译审计时使用。本技能先固定实际抽取块，再让每块译文回指原页坐标；完整翻译、术语和锚点 QA 共同决定完成状态。

`unit_id` 由页、原始块序号和源文哈希构成，栏与阅读次序是独立几何记录。跨页候选不会自动拼成新的“固定段”，原始块身份、源文哈希和坐标不可变。即使接续判断被人工否定，也不重写来源台账。

不适用于只需大意摘要、用户明确不要求定位的短句翻译或没有可核验来源的凭空写作。即使只交付中文，也保留台账和双语核验产物。

## 依赖、脚本与版本

- Python 3；三个流程脚本均只使用标准库。PDF 输入另需已安装的 Poppler `pdftotext`，参数固定含 `-bbox-layout -enc UTF-8`。
- `scripts/extract_layout.py`：生成 `layout_units.json`、标准 JSON 数组 `translation_sheet.json`、`intake_report.json`。
- `scripts/batch_sheet.py`：把完整 sheet 切成小批及 manifest；依据原始完整 sheet 安全合并，拒绝漏项、重复、未知项、乱序、增删字段和 source/provenance 篡改。
- `scripts/audit_coverage.py`：校验结构与覆盖，执行可选术语表及保留性锚点检查，派生 `bilingual.md`、`translation_zh.md`、`translation_clean.md`、`coverage_report.json`。旧逐行工作文件仅为迁移兼容读取，绝不生成该格式。
- 格式版本 `2.0`：保留 1.x 的坐标身份、标准 JSON 数组和单一事实源，新增术语闭环、DOI/URL/带数单位/公式体保留检查、安全分批合并及 clean 中文视图。
- 方法、字段、CSV 规则与退出码见 `references/method.md` 和 `references/format.md`。

## 正式运行契约（必须执行）

### 1. 读真实输入，不猜案例

1. 读取 `/input/case.json` 和实际 `task.md`（通常 `/input/task.md`），以任务说明限定范围、目标语言、附加问答和输出类型。
2. 从 `case.json` 取得真实 `case_id`、材料路径及完整 `output_contract`，定位真实 PDF；不能根据示例、文件名或领域标签猜论文内容。
3. 中间转换、批次、诊断和临时 XHTML 放 `/app/work`；最终结果放 `/app/output`。不要把临时文件写进技能目录。
4. 正式输入、原论文和 `task.md` 是事实依据。未报告、无法判断、材料冲突分别记录，不补造科学数据、术语依据或测评分数。

### 2. 昂贵处理前写 partial `result.json`

先创建 `/app/output` 并立即写 `status=partial` 的 `/app/output/result.json`，说明覆盖、术语和锚点审计尚未完成。每完成抽取、分批翻译、合并、审计一个阶段就更新。

**动态深复制全部 `output_contract` 字段**，包括未知扩展，不使用固定键白名单：

```python
import copy, json
from pathlib import Path
case = json.loads(Path('/input/case.json').read_text(encoding='utf-8'))
contract = case.get('output_contract', {})
result = copy.deepcopy(contract) if isinstance(contract, dict) else {}
result['case_id'] = case['case_id']
result['status'] = 'partial'
result['summary'] = '已开始；来源台账、逐段翻译、术语或锚点审计尚未完成。'
Path('/app/output').mkdir(parents=True, exist_ok=True)
Path('/app/output/result.json').write_text(
    json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
```

按合同原类型更新 `summary/sources/uncertainties/artifacts/change_records` 等字段。最终逐键核对合同、`case_id` 和真实产物路径；合同不是对象时记录实际限制，不伪造兼容成功。

### 3. 建立不可改写的来源台账

```bash
python3 /skills/weekly-skill/scripts/extract_layout.py \
  --input /input/实际论文.pdf \
  --outdir /app/work/ledger \
  --work /app/work/pdftotext
```

已有 bbox XHTML 时把 `--input` 指向它，仍指定 `/app/work` 内工作目录。PDF 转换的临时 XHTML 只进入 `--work`。失败会留下失败 intake/空台账并返回非零。

马上检查：文档哈希、页数、单元数、工具版本与命令；每页栏数、块数、低文本状态；`continuation_candidates`（不可自动合并）；`duplicate_groups`；`manual_takeover`。`layout_units.json` 一旦成为基线，就不手改 `source`、坐标、`unit_id` 或哈希。抽取有误时保留诊断，在 work 重新抽取新版本并记录原因。

### 4. 先建立本案例实际术语表

**每次正式运行都必须在翻译前创建 `/app/work/ledger/glossary.csv`，不能省略 `--glossary`，不能直接拿合成示例术语表代替。** 从实际任务、源文和可用领域依据确定源术语、锁定译名与禁用变体；不确定项记录人工复核，不臆造“官方译名”。

CSV 表头严格为：

```csv
source,target,case_sensitive,forbidden_variants,note
```

- `source` 在单元原文出现时，`translation` 必须含 `target`，且不得含任一禁用变体；适用于标题、正文、摘要、图注、表题、页眉页脚等所有 kind。
- `case_sensitive` 留空即默认 `false`（大小写不敏感）；支持 `true/false`、`yes/no`、`1/0`。
- 多个禁用变体用竖线 `|` 分隔；含逗号时按标准 CSV 引号规则书写，竖线保留为分隔符，不支持字面竖线变体。`note` 记录本案例依据或审校说明。
- 至少一条真实规则；空 source/target、冲突目标/禁用变体、非法布尔值或重复规则会被拒绝。逐单元证据进入覆盖报告，术语错误必须人工修译文后重审，不能自动替换。

### 5. 分批翻译并周期性安全合并

保留一份完整原始 sheet 作为 merge 基线，再切批：

```bash
cp /app/work/ledger/translation_sheet.json /app/work/original_translation_sheet.json
python3 /skills/weekly-skill/scripts/batch_sheet.py split \
  --sheet /app/work/original_translation_sheet.json \
  --outdir /app/work/batches --batch-size 8
```

长文按台账顺序逐批翻译 `batch_001.json` 等数组。每批只改 `translation/status/rationale/notes`，保持数组项、unit 顺序和所有其他字段不变。完成若干批后周期性合并并保存完整工作 sheet：

```bash
python3 /skills/weekly-skill/scripts/batch_sheet.py merge \
  --sheet /app/work/original_translation_sheet.json \
  --manifest /app/work/batches/manifest.json \
  --output /app/work/ledger/translation_sheet.json
```

merge 对照原始完整 sheet 和 manifest 校验每批 unit 唯一性、全局顺序、数量、字段集合、source/provenance/hash；只允许四个可写字段变化。漏项、重复、未知、乱序或篡改返回 2 且不写合并结果。未编辑的 split/merge roundtrip 与原 sheet 字节一致。不能把 merge 输出指向原始 sheet、manifest 或任何批次。

翻译规则：

- 范围内每个单元逐块完整翻译，包括标题、章节、图注、表题/表头/表内文字、公式说明与编号、引用、参考文献和重复页眉页脚；不得删块制造覆盖率。
- 公式体原样保留，仅空白排版可变化；编号保留。周边解释需翻译，但公式类块的保留启发式可能要求人工复核。作者标识、年份、DOI、URL、数字和带数单位不得擅改。
- 跨页/跨栏候选可借助前后文理解指代，但两块仍分别翻译，不移动或删除文字。
- `rationale` 写本单元具体依据：术语、否定/限定、指代、公式/编号保护、专名等。`translated` 仅用于完整非空译文；`untranslated` 对应空译文；`needs_review` 保留候选但使状态 partial。
- 附加问答在关键结论后附 `unit_id`、页码和 bbox；覆盖报告不能替代其他答案。

### 6. 带术语表审计并从同一 sheet 派生

```bash
python3 /skills/weekly-skill/scripts/audit_coverage.py \
  --ledger /app/work/ledger/layout_units.json \
  --sheet /app/work/ledger/translation_sheet.json \
  --glossary /app/work/ledger/glossary.csv \
  --outdir /app/output
```

每批或每轮合并后可重复执行，优先消除缺译、术语和锚点问题，再润色。审计绝不重写 ledger、sheet 或译文。三个 Markdown 都由同一完整 sheet 和同一 ledger 派生：

- `bilingual.md`：source、译文、rationale、notes、哈希与 locator；
- `translation_zh.md`：逐单元中文核验视图及依据；
- `translation_clean.md`：仅按台账顺序排列的有效译文，无逐单元 rationale、哈希或坐标元数据；缺译/无效项保留带 unit/page/bbox 的显式占位。

保留性检查覆盖方括号引用、独立数字、圆括号编号、DOI、URL、常见带数单位，以及 `kind=formula` 的公式体（去空白后比较）。报告逐项给 `unit/category/expected/actual/evidence/manual_action`。数字排除已由引用、编号、DOI/URL、单位覆盖的字符，公式不重复做通用 token 检查，避免明显重复计数。所有差异须人工对照修正，**不得自动改译文**。

状态优先级：

1. 结构、来源或 provenance 篡改、重复/未知/乱序、字段/状态矛盾等 → `invalid`；
2. 结构通过但有缺项/空译/待复核/缺 rationale，或任一术语失败、任一未解决锚点差异 → `partial`；
3. 只有完整覆盖且术语错误 0、锚点错误 0、其他 QA 全清零 → `complete`。

complete/partial 返回 0，invalid 或输入不可处理返回 2；返回 0 的 partial 绝不是完成。`coverage_ratio` 只表示结构有效译文比例，不能抵消 QA 错误。

### 7. 最终交付与状态

至少确保 `/app/output` 含：`result.json`、`layout_units.json`、`translation_sheet.json`、`intake_report.json`、`glossary.csv`、`bilingual.md`、`translation_zh.md`、`translation_clean.md`、`coverage_report.json` 及任务要求的其他答案。

最终 result 取保守状态：invalid 或关键产物不可用按合同为 failed/invalid；任何缺译、待复核、术语/锚点问题或附加任务未完成均为 partial；只有任务全部完成且带实际 glossary 的审计 complete 才标 complete。列出人工接管位置，不把“脚本运行成功”写成“翻译语义正确”。

## 900 秒 / 64 请求预算

平台总预算是 **900 秒、64 次模型请求，每次响应含推理最多 16384 tokens**。

1. 开始即写 partial，按“抽取诊断 → 实际术语表 → 分批初译/周期合并 → 覆盖/术语/锚点审计 → 风险复核 → 润色”分配时间。
2. 每批前看剩余时间和请求数，至少保留最终 merge、带 glossary 审计及 result 更新；不要等最后才保存。
3. 长文减小 `--batch-size`，不删单元。接近预算时停止美化，保留显式占位、unit/page/bbox 和接续候选并写 partial。
4. 工具失败重试必须有新诊断；不反复无差别调用 OCR、渲染或模型。

## 异常与人工接管

- **无文字层/扫描件**：检查渲染页。OCR 是可追溯的新证据层，记录工具与人工确认，不能伪装成原 bbox 层；不可用则 partial/failed。
- **复杂多栏/阅读顺序可疑**：对照渲染检查跨栏标题、脚注、侧栏和浮动图注；不改 source 修序，交付保留 ledger 顺序和顺序风险。
- **跨页接续**：确认连字符、句法、页眉插入与下一页首块；候选不是事实，不自动合并。
- **重复块**：页眉重复可合理，正文重复须看渲染；未经核验不去重。
- **公式/表格/图片为位图**：不猜不可见内容，记录页码和最近坐标，OCR/人工核验否则待复核。
- **乱码、语言混杂、原文残缺**：保留源字符串与哈希，说明不可读范围，只译能确认部分。
- **参考文献不可解析**：保持条目和引用锚点，不补作者、刊名、DOI。
- **预算中断**：仍派生双语、中文、clean 和覆盖报告，缺译含定位占位，result 指明续作 unit。

## 完全合成示例

`examples/synthetic/` 的文本、论文、参考文献、术语表、译文和 naive baseline 全部合成，不是正式案例、基础 Agent 或平台白板。运行：

```bash
cd /skills/weekly-skill
python3 -B examples/synthetic/run_example.py
```

它真实执行抽取、4 批 split/merge、带 glossary 审计、结构/术语/锚点负例、clean 检查和同一合成译文上的受控 baseline 对比。实测 final 14/14 complete、术语/锚点错误 0、roundtrip 字节一致；baseline 为 13/14 partial、1 个失败术语检查、1 个引用锚点错误。所有细节在 `output/comparison_report.json` 和 `output/example_checks.json`，不得外推为正式增益。
