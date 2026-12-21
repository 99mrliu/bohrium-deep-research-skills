---
name: layout-ledger
description: "面向 PDF 文献逐段完整翻译的坐标级来源台账与覆盖审计：使用 pdftotext -bbox-layout 保留页、栏、块坐标和 SHA-256，预警跨页接续、低文本页及重复块，并从未改写台账派生可复核双语结果。"
---

# Layout Ledger：先锁定来源，再逐单元翻译

## 何时使用

当输入是科研 PDF 或 `pdftotext -bbox-layout` 生成的 XHTML，且任务要求全文/指定范围翻译、双语对照、页码定位、跨页跨栏检查或漏译审计时使用。本技能解决的是**来源完整性和坐标证据**：先固定实际抽取到的块，再让每一块译文回指原页坐标。

本技能不是预先规定语义段号的方案。`unit_id` 由页、原始块序号和源文哈希构成，栏与阅读次序是独立的几何记录；跨页候选不会被自动拼成新的“固定段”。这样即使接续判断以后被人工否定，原始块身份、源文哈希和坐标仍保持不变。

不适用于：只需大意摘要、用户明确不要求定位的短句翻译、没有任何可供核验来源的凭空写作。即使任务只要求中文，也保留台账和双语核验产物。

## 依赖与文件

- Python 3，脚本只用标准库。
- PDF 输入需要镜像中已安装的 Poppler `pdftotext`；调用参数固定含 `-bbox-layout -enc UTF-8`。直接 XHTML 输入不需要外部 Python 包。
- `scripts/extract_layout.py`：生成 `layout_units.json`、`translation_sheet.json`、`intake_report.json`；sheet 是标准 JSON 数组，每个元素对应一个单元。
- `scripts/audit_coverage.py`：读取上述 JSON 数组，校验缺失、重复、未知单元、乱序、源文/定位篡改，派生 `bilingual.md`、`translation_zh.md`、`coverage_report.json`；为迁移旧工作文件，仍兼容旧版 JSON Lines 输入，但不会生成该格式。
- 格式版本为 `1.1`：相对 `1.0`，默认 sheet 从逐行 JSON 文本迁移为 `translation_sheet.json` 标准数组，坐标身份、审计规则和 Markdown 派生原则不变。
- 方法细节见 `references/method.md`，字段和退出码见 `references/format.md`。

## 正式运行契约（必须执行）

### 1. 读真实输入，不猜案例

1. 读取 `/input/case.json` 和题目提供的 `task.md`。通常路径为 `/input/task.md`；若平台把 `task.md` 放在当前工作目录，读取实际提供的那个文件。以实际任务说明限定翻译范围、目标语言、附加问答和输出类型，不能根据文件名或领域标签猜论文内容。
2. 从 `case.json` 取得**真实 `case_id`**、材料路径及完整 `output_contract`。定位实际 PDF；平台提供的是原 PDF，不假定有预抽取答案层。
3. 所有中间转换、诊断和临时 XHTML 放在 `/app/work`。所有最终结果与可编辑产物放在 `/app/output`。不要把临时文件写到技能目录或系统临时目录。
4. 正式输入、原论文和 `task.md` 是事实依据。未报告、无法判断、材料冲突分别记录，不能补造科学数据、软件状态或测评分数。

### 2. 在昂贵处理前写 partial `result.json`

先创建 `/app/output`，然后立即写 `/app/output/result.json`，状态为 `partial`，说明“已开始、尚未完成覆盖审计”，列出已确认来源和当前不确定性。之后每完成抽取、翻译、审计一个阶段就更新它。这样超时或模型请求中断时仍有诚实、可检查的结果。

**动态复制全部 `output_contract` 字段**，不要只写一份硬编码字段清单，也不要丢未知扩展字段。可按实际字段类型填值，下面仅是保留键的写法：

```python
import copy, json
from pathlib import Path
case = json.loads(Path('/input/case.json').read_text(encoding='utf-8'))
contract = case.get('output_contract', {})
result = copy.deepcopy(contract) if isinstance(contract, dict) else {}
result['case_id'] = case['case_id']       # 不使用示例 ID
result['status'] = 'partial'
result['summary'] = '已开始；来源台账、逐段翻译或覆盖审计尚未完成。'
Path('/app/output').mkdir(parents=True, exist_ok=True)
Path('/app/output/result.json').write_text(
    json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
```

如果合同里已有 `summary`、`sources`、`uncertainties`、`artifacts` 或 `change_records`，按它们原有类型更新，不把对象强改成数组。最终仍须逐键检查：合同的每个键都存在，`case_id` 来自当前案例，所有路径指向 `/app/output` 的真实产物。若合同不是对象，保留平台要求的实际结构并明确记录限制，不能伪造兼容成功。

### 3. 建立不可改写的来源台账

在 `/app/work` 下创建本次运行目录，执行：

```bash
python3 /skills/weekly-skill/scripts/extract_layout.py \
  --input /input/实际论文.pdf \
  --outdir /app/work/ledger \
  --work /app/work/pdftotext
```

已有 bbox XHTML 时，把 `--input` 指向该 XHTML；仍显式指定 `/app/work` 内的工作目录。PDF 转换产生的 XHTML 只能进入 `--work`。脚本失败也会留下失败状态的 intake/空台账，返回非零，不得把失败当成功。

马上检查：

- `document_sha256`、页数、单元数、工具版本与命令；
- 每页 `column_count_by_page`、块数和低文本状态；
- `continuation_candidates`：只作为带两端坐标的候选，**不可自动合并**；
- `duplicate_groups`：页眉页脚重复可以合理，正文重复必须看渲染页；
- `manual_takeover` 和错误诊断。

将这三份抽取产物复制到 `/app/output` 的可检查位置（或最终审计后一并复制），并在 result 的 change record 里记录来源文件哈希和工具。`layout_units.json` 一旦作为本次基线交付，就不手改其中的 `source`、坐标、`unit_id` 或哈希。发现抽取错误时，保留旧诊断，在 `/app/work` 重新抽取新版本并记录原因；不要在译文阶段偷偷修原文。

### 4. 真正逐段完整翻译，不用摘要代替

只编辑 `translation_sheet.json` 数组元素中的 `translation`、`status`、`rationale`、`notes`。每个元素对应台账一个单元，保持台账顺序及以下字段完全不变：`unit_id/page/bbox/column/kind/source/source_sha256/locator`。保存时必须是标准 JSON 数组，不能写成逐行拼接的 JSON 对象。

- 对任务范围内**每个单元逐块完整翻译**，不得只译摘要、每节首段或“关键内容”。标题、章节名、图注、表题、表头/表内文字、公式说明、公式编号、文内引用、参考文献条目均在覆盖范围内。页眉页脚等重复单元也保留并逐项标记，不能靠删除制造覆盖率。
- 公式可原样保留公式体，并在 `translation` 中保留其编号；有周边解释时完整翻译解释。文献作者标识、编号、年份、DOI 等不得擅自改写。图表为图片时，不声称已经读取不可见文字。
- 跨页/跨栏候选的译文可携带前后文理解指代和语法，但两个单元仍分别翻译、分别给依据，不把后块文字塞进前块，也不删除任一块。
- `rationale` 写本单元的具体译法依据：术语选择、否定/限定范围、指代、公式/编号保护、专名处理等。只写“直译”通常不够；不确定处写依据和疑问，`status=needs_review`，不得含糊通过。
- `status=translated` 仅在译文完整且非空时使用；`untranslated` 对应空译文；`needs_review` 可保留候选译文但表示仍需人工确认。宁可 `partial`，不要填与原文无关的句子凑齐。
- 若任务另有问答，在回答每个关键结论后附对应 `unit_id`、页码和 bbox；翻译覆盖报告不能替代题目要求的其他答案。

长文按台账顺序小批翻译，并周期性把完整 sheet 保存为 JSON 数组。每批完成都运行审计，优先保证剩余单元有诚实占位和定位，再优化措辞。不能为节省上下文而改写 source 或丢数组元素。

### 5. 从台账派生并审计

```bash
python3 /skills/weekly-skill/scripts/audit_coverage.py \
  --ledger /app/work/ledger/layout_units.json \
  --sheet /app/work/ledger/translation_sheet.json \
  --outdir /app/output
```

审计脚本从不重写台账或 sheet。Markdown 的顺序、source 和 locator 来自台账，只有校验通过的译文被采用；缺失或无效记录显示明确占位。`complete` 要求结构校验通过、全部单元有非空 `translated` 译文和译法依据。缺译/缺数组项/待复核为 `partial`；重复、未知单元、乱序、字段缺失、源文或 provenance 篡改为 `invalid`。脚本对 complete/partial 返回 0，对 invalid 返回 2；返回 0 的 partial 绝不是全部完成。

数字、文献标记、公式编号比较有额外启发式预警。它们需要人工回看，不代表语义正确，也不能用自动替换“修复”。

### 6. 最终交付与状态

至少确保 `/app/output` 含：

- `result.json`：真实 `case_id`、原 `output_contract` 全字段、主结果、证据定位、状态、不确定性、来源与变更记录；
- `layout_units.json`、`translation_sheet.json`、`intake_report.json`；
- `bilingual.md`、`translation_zh.md`、`coverage_report.json`；
- `task.md` 要求的其他实际答案或产物。

最终状态取保守值：覆盖报告 invalid 或关键产物不可用则 `failed`/`invalid`（按合同允许值）；有缺译、待人工确认或任务附加要求未完成则 `partial`；只有任务全部完成且审计 complete 才标成功/complete。列出未完成单元及人工接管位置，不把“脚本运行成功”写成“论文翻译正确”。

## 900 秒 / 64 请求预算

平台总预算是 **900 秒、64 次模型请求，每次响应含推理最多 16384 tokens**。三次案例与重复由平台调度，不虚构 native trace 或分数。

1. 一开始写 partial，随后按“抽取诊断 → 全单元初译 → 覆盖审计 → 风险复核 → 语言润色”分配时间；润色不得挤占完整覆盖。
2. 每批翻译前看剩余时间和请求数，保留至少一次最终审计和一次 result 更新。不要等待最后一步才保存。
3. 长文献优先减小单批单元数而非删单元。接近预算时停止非必要美化，保留未译占位、原因、页/bbox 和接续候选，更新 partial。
4. 工具失败的重试必须有新诊断依据；不要反复无差别调用 OCR、渲染或模型。实际服务暂停由平台记录，不能自行捏造。

## 异常与人工接管

- **无文字层/扫描件**：零块或低文本页时检查渲染页。可调用平台 OCR 时，将 OCR 作为新的、带来源说明的输入，人工核对页码与坐标；不能把 OCR 文本伪装成原始 bbox 层。OCR 不可用则 partial/failed，并列出页码。
- **版面混乱/多栏阅读顺序可疑**：几何栏号和阅读次序只是推断。对照页面渲染检查跨栏标题、脚注、侧栏、浮动图注；不要通过改 source 来“修序”。必要时人工重排翻译任务，但交付中保留原 ledger 顺序和明确的顺序风险。
- **跨页接续**：候选不是事实。确认连字符合并、句法延续、页眉插入和下一页首块；未确认也可分别直译，但 result 的 uncertainty 要指出。
- **重复块**：重复页眉通常保留；正文完全重复可能是抽取重复，也可能是真实重复。未经渲染核验不去重。
- **公式/表格/图片为位图**：文本层不含其内容时，不猜公式、单元格或图中文字。记录页码和最近块坐标，使用可用渲染/OCR并人工核验，否则标未译/待复核。
- **原文残缺、乱码、语言混杂**：保留源字符串与哈希，说明不可读区间；只译能确认的内容。未报告与材料冲突分开写。
- **参考文献无法解析**：保持条目原样和引用编号，能译标题再译；不补造作者、刊名、DOI。
- **任何预算中断**：最终仍提供 bilingual/中文/覆盖报告（缺译含占位）及 partial result，指出人工从哪个 `unit_id` 继续。

## 完全合成示例

`examples/synthetic/` 是唯一示例，全部文本、论文标题、参考文献和译文均为合成，不是正式案例。运行：

```bash
cd /skills/weekly-skill
python3 -B examples/synthetic/run_example.py
```

它真实执行两个脚本，先写 early partial，再完成两页双栏 14 块示例；还实测缺项、重复、乱序、源文篡改四类审计行为，负例 sheet 均为临时 `.json` 标准数组，成功后不留 work 目录。产物在 `examples/synthetic/output/`，其中 `result.json` 动态保留示例 `output_contract` 的额外字段。示例结果不能外推为正式 PDF 或平台增益。
