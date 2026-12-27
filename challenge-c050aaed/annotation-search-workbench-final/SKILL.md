---
name: annotation-search-workbench
description: Build and audit an offline, accessible HTML evidence-search workbench over real annotations and research notes; use for question-by-question explainable retrieval, field filters, duplicate/version visibility, snippets, coverage and Agent-supported answers. Not for catalog-to-SQLite pipelines, automatic keyword answers, OCR/physical PDF repair, or semantic claims without retrieved evidence.
---

# Annotation Search Workbench

## 何时触发 / 不触发

**触发**：用户给出科研批注、笔记、网页剪藏或元数据以及一组真实问题，要求离线浏览、证据检索、版本/重复区分、覆盖矩阵、可复核答案或 `result.json`。支持 UTF-8 Markdown/TXT/CSV/JSON/JSONL/HTML；PDF 只能走下方显式、可失败的 `pdftotext` 路径。

**不触发**：只做目录治理或长期归档；要求物理修复扫描件、手写 OCR、坐标校正；要求联网文献检索；要求从关键词自动生成事实答案；要求 SQLite FTS、catalogforge 式清单替代证据；没有任何材料却要求给出领域结论。本 Skill 不声称完成批注视觉锚点修复。

## 运行合同与 900 秒预算

正式运行只把 `/input` 当只读来源，把中间检查、问题改写和答案草稿放 `/app/work`，把最终结果放 `/app/output`。脚本安装后通常位于 `/skills/weekly-skill/scripts/workbench.py`。只依赖 Python 3.9+ 标准库；不使用 SQLite、第三方包或网络。PDF 的 `pdftotext` 是可选外部程序，必须显式启用。

建议时间分配：0–90 秒读合同、盘点并首次 build；90–300 秒审读每题 snippet、补跑必要扩展；300–500 秒写答案并 finalize；其余时间复核与改进。**先产出 honest partial，再完善**。`build` 一开始即写 `result.json` 和 `change_records.jsonl`，抽取失败、PDF 跳过、零命中和未答均不得改写成完成。总预算 900 秒；不要因追求额外格式而牺牲逐题证据审读。

## 必做流程

### 1. 从实际 case/task 找材料和问题

读取 `/input/case.json`、`/input/task.md`，查看实际文件与权限。`case.questions`/`queries`/`searches` 可以是内联列表或相对路径；也识别 `questions.json/jsonl/txt/md`，以及 task 中以列表项或编号书写并以 `?`/`？` 结尾的问题。不要用文件名臆测正文。若材料不在 `/input/materials`，把真实路径传给 `--materials-dir`；若问题未被识别，将原问题逐条整理为 `/app/work/questions.json`，不得增加预制答案。

先做只读盘点（输出必须显式指定）：

```bash
python3 /skills/weekly-skill/scripts/workbench.py inspect \
  --input-dir /input --materials-dir /input/materials \
  --case-file /input/case.json --output-dir /app/work
```

### 2. 尽早真实 build 全部问题

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/workbench.py build \
  --input-dir /input --materials-dir /input/materials \
  --case-file /input/case.json --output-dir /app/output --work-dir /app/work \
  --pdf-mode skip
```

如确需 PDF 文本且 `pdftotext` 可用，明确改为 `--pdf-mode pdftotext`；也可用 `--pdftotext /absolute/executable` 指定程序。单个 PDF 失败会进入 `failures`/`limits`，其他文本继续检索，最终状态保持 partial；没有任何可抽取文档时命令非零，但仍留 early partial。**不得把 PDF 文件名、OCR 猜测或失败占位写成已提取正文。**

Build 实际生成：

- `workbench.html`：内嵌 CSS/JS/真实数据，双击离线打开；无外链、无 CDN、无 SQLite。
- `documents.jsonl`：全文、元数据、来源绝对路径、SHA-256、版本/重复关系，以及 `annotation_ids` / `knowledge_card_ids` 回链。
- `annotations.jsonl` + `knowledge_cards.jsonl`：从输入 JSON/JSONL 中的 `note + quote/locator` 或可选外部批注（`--annotations`、case 的 `annotations` 相对路径、`/input/annotations.json` 或 `/input/annotations.jsonl`）生成。批注保留类型、颜色、标签、原文 quote、定位和来源哈希；卡片 claim 只复用原始短批注，不自动生成结论。
- `index.json` + `index_manifest.json`：真实 token/CJK bigram postings、文档字段长度、索引哈希与同义词组。
- `search_report.json`：每题查询计划、字段过滤、tried forms、命中/屏蔽、path/hash/field/matched terms/snippet、broadening、覆盖矩阵；初始答案全部为 `unanswered`。
- `change_records.jsonl` 和 early-partial `result.json`；变更记录以 `sequence`、`previous_hash`、`event_hash` 形成确定性哈希链（对去掉这三个封装字段后的事件做 canonical JSON SHA-256）。源路径与哈希在 build 前后必须一致，否则非零。

规则与门槛见 [references/search.md](references/search.md)。字段过滤和开关不会删除原文，只改变可见命中；被版本/重复策略屏蔽的候选另列。

批注定位优先取源抽取文本中的原样 quote，再尝试 NFKC+casefold+空白折叠后的匹配，并保留字符/行/列或 JSON pointer。**定位失败、声明的来源哈希不符或来源文件未抽取，只写入 `annotation_issues`/`limits` 并把批注/卡片标为 `needs_review`，不丢弃记录，也不阻断 build 或 finalize；** 此时不得把位置或 quote 声称为已核验。PDF 失败、未抽取来源的批注卡片仍可供人工排查。`located` 只表示在当前抽取文本中找到 quote，不等于语义正确或原始视觉坐标已修复。

### 3. Agent 必须实际打开 snippet 审读

逐题读取 `/app/output/search_report.json`，同时在 `workbench.html` 中检查交互、上下文和屏蔽命中。答案只能由 Agent 在审读后写，**搜索引擎不生成答案**。将 `/app/work/answers.json` 写成：

```json
{
  "answers": [
    {
      "question_id": "实际ID",
      "status": "supported",
      "answer": "仅概括 snippet 能支持的合成或实际文本内容",
      "evidence": ["该题 hits 中实际存在的 snippet_id"]
    },
    {
      "question_id": "零命中或证据不足ID",
      "status": "unanswered",
      "answer": "说明已尝试形式、限制或为何误命中不能作答",
      "evidence": []
    }
  ]
}
```

`supported` 必须有非空答案和该题**可见** hit 的 snippet ID；引用其他问题的、被屏蔽的或伪造 ID 都会使 finalize 非零。脚本只验证引用成员关系，语义正确性由 Agent 负责。即使某题有 hit，只要它只是在共享一个词（例如问扫描手写内容却命中普通 annotation），仍须 `unanswered`。零命中时阅读并保留 `tried_forms` 与 `broadening`，可在 work 中修改问题配置后重跑；不能把零命中解释为“不存在”。

同时检查 `search_report.json.annotation_issues`、`annotations.jsonl` 和 `knowledge_cards.jsonl`：答案 evidence 会带上 hit 的 `annotation_ids` / `knowledge_card_ids`。在 HTML 的命中卡片展开“批注与原文定位”和“知识卡片回链”，核对 quote、原文上下文、声明的页码/section、来源 path/hash；卡片区可反向回到原 quote 检索。`needs_review` 记录保留，但引用时应说明疑问，不能称为已核验。

### 4. 动态合同装配与定稿

```bash
python3 /skills/weekly-skill/scripts/workbench.py finalize \
  --case-file /input/case.json --answers /app/work/answers.json \
  --result-draft /app/work/result_draft.json --output-dir /app/output
```

`--result-draft` 可省略；若存在必须是 JSON object。定稿器动态读取 `output_contract`：object 的每个键都保留，list 可以是字段名列表或含 `field`/`name` 的对象列表，嵌套 dict/list 递归处理。已提供的 draft 标量、嵌套值及额外字段优先保留；未填写的已知字段从真实运行上下文装配，未知字段保持 `null`/空结构，不编造内容。`case_id` 始终以 case 实际值为准。详见 [references/result-schema.md](references/result-schema.md)。

最终 `result.json` 至少反映实际 case_id、状态、来源、逐题结果、证据、覆盖、变更、失败/跳过和不确定性；具体键由合同决定。只有所有问题均 supported 且无限制时总体才是 `complete`；否则保持 `partial` 并列出原因。

### 5. 可选：对已沉淀库做只读复用

```bash
python3 /skills/weekly-skill/scripts/workbench.py query \
  --library-dir /app/output --query "opaque envelopes" \
  --tag methods --since 2025-01-01 --output /app/work/query.json
```

`query` 先核验 manifest 中的 documents/index/annotations/knowledge_cards 哈希，再按同一检索规则支持 `--field`、`--tag`、`--entity`、`--path-prefix`、`--since/--until` 和版本/重复开关；原始来源文件此时不必存在。它**不写库内文件**，查询记录在输出的 `change_record` 中，若库内哈希链有效则延续 `previous_hash`/`sequence`，并附 `change_record_integrity`；链损坏只报告 warning，不阻止检索。`--output` 必须在库目录之外，否则非零。配置/失败/模型边界见 [references/result-schema.md](references/result-schema.md) 与 [references/limitations.md](references/limitations.md)。

### 6. 验收

- 确认全部输出（workbench、documents、annotations、knowledge_cards、index、index_manifest、search_report、change_records、result）存在且 JSON/JSONL 可解析，合同所有字段齐全，draft 值未被覆盖。
- 每题核对 visible/suppressed 数、答案状态和 evidence 数；覆盖矩阵必须与实际报告一致。
- 检查批注定位、卡片回链与 `needs_review`：在 HTML 展开批注上下文与知识卡片，核对 quote、来源 hash、原文偏移/声明 locator，以及卡片回链到原文；警告不应变成虚假核验。
- 检查 HTML 无外部资源，输入中的 `<script>` 等仅作为转义文本，渲染使用 `textContent`；打开页面运行至少一个精确、一个分词和一个 CJK 查询，并点击一个知识卡片回链。
- 检查零命中没有被伪造为答案，PDF 没有虚假提取声明，source verification 为 complete。
- 复算 `change_records` 每行的 sequence / previous_hash / event_hash；重复运行、重复 finalize（传相同 answers 与 result-draft）应产生相同文件内容。对只读 query 另核对库目录前后快照不变，查询记录延续哈希链。路径移动会合理改变绝对来源路径，但相对内容、索引与排序规则不变。

本地合成验收见 `examples/README.md`；接口和无障碍见 [references/interface.md](references/interface.md)，限制见 [references/limitations.md](references/limitations.md)。任何命令失败均返回非零；不要为了得到成功码而删除失败记录。
