---
name: evidence-integrity
description: 审计多论文比较中的来源身份、版本关系、PDF页段锚点和逐字段原文证据；适用于需要可回查共同字段、明确not_reported并保留task/metric/units/material/pollutant/budget六维可比性的任务。
---

# Evidence Integrity

## 目标与边界

本 Skill 把**真实来源绑定与原文证据审计**放在语义比较之前。它防止论文串引、文件改名后 ID 漂移、预印本/扩展版混用、PDF 引文无法回页，以及把 not_reported 写成事实。比较门控只保留题目要求的 `task`、`metric`、`units`、`material`、`pollutant`、`budget` 六维；不引入其他总分门控。

`prepare_sources.py` 只做文件发现、声明确认、SHA256、真实文本抽取和稳定锚点；**官方 DeepSeek Harness 的 Agent 负责阅读实际论文并语义抽取七组字段、身份、版本关系、relation 和 comparability**。脚本不会替代 Agent 生成语义答案，也不会自动求平均、换算后汇总、排名或拼接不可比值。

适用：同一问题的多篇论文、技术报告或其多版本材料。材料不足时仍交付可接管的 partial，而不是补造内容。

## 固定路径与工具

- 只读输入：`/input/case.json`、`/input/task.md`、`/input/comparison-workorder.json` 以及递归包含的真实论文。PDF 没有预抽取答案层。
- 中间工作：`/app/work`，保存 `prepared-sources.json`、`prepare-report.json` 和 Agent 写入的 `agent-semantic-ledger.json`。
- 最终输出：`/app/output/comparison-matrix.md`、`source-audit.md`、`evidence-ledger.json`、`result.json`。
- Python 3 脚本仅使用标准库，不安装依赖。PDF 文本由环境预装的 `pdftotext -layout` 读取。版式、图、表或公式影响语义时，Agent 还须使用平台 PDF 渲染/读取工具查看真实 PDF 对应页；不能只看文件名、标签或本说明猜内容。

## 调用流程

### 1. 先读契约并保留现场

阅读 `/input/task.md`、`case.json`、`comparison-workorder.json`，记录精确 `case_id`、`output_contract` 全部键和 workorder 声明的精确 `source_document_id`。不要从文件名生成或清洗 ID。

```bash
python3 /skills/weekly-skill/scripts/prepare_sources.py \
  --input-dir /input \
  --work-dir /app/work
```

脚本递归发现所有非控制文件。根目录三个任务文件以及 `resources.yaml`、`environment/resources.yaml` 是控制元数据；每个论文文件必须由 workorder（或补充的 case 声明）以精确 ID + 相对路径绑定。未声明、声明缺失、ID 冲突、不支持类型和抽取失败都会记录，不会静默忽略。PDF 按页和空行块生成 `pPPPP-bBBBB-hash`，文本/Markdown 生成 `aNNNN-hash`，并记录 SHA256。成功返回 0；有准备错误仍写清单并返回 2。

若返回 2，立即阅读 `/app/work/prepare-report.json` 和 `prepared-sources.json`。扫描 PDF 无文本时，用平台 OCR/渲染工具接管，把忠实 UTF-8 转录写到 `/app/work/recovered/`；换页用 form-feed (`\f`)、段落之间用空行。随后执行下列命令，将恢复文本绑定到原 ID 和原文件 SHA256；`r` 锚点与恢复哈希会保留，且仍须对照原页抽查：

```bash
python3 /skills/weekly-skill/scripts/recover_source.py \
  --corpus /app/work/prepared-sources.json \
  --source-id '精确source_document_id' \
  --transcript '/app/work/recovered/paper.txt' \
  --output /app/work/prepared-sources.json
```

无法恢复的内容在 ledger 中明确 `not_reported` 或 `unknown` 并写检索范围，最后保留 partial。不得删除未声明文件来让检查通过，也不得把 OCR 恢复层称为直接 PDF 抽取。

### 2. Agent 写语义 ledger

按 `references/field-schema.md` 创建 `/app/work/agent-semantic-ledger.json`。对每篇已声明论文都填写：

- `identity.title`、`identity.doi`、`identity.version_relation`：有证据则 `reported`，否则 `unknown` + `search_scope`；版本关系不得凭相似标题推断。
- `fields` 下七组：`research_object`、`data_source`、`method`、`conditions`、`metrics`、`conclusions`、`limitations`。
- `reported`：非空 `value`，且至少一条属于该论文的 `{source_document_id, paragraph_id, quote}`。quote 必须是该锚点段落中的精确连续原文，只允许排版空白归一；不可跨段拼接或用省略号补洞。
- `not_reported`：`value: null`，并写实际查过的章节、页、表、图或段落范围。证据不足与文献未报告不可混成零值。
- `relations`：支持 `consistent`、`partially_consistent`、`conflicting`、`not_comparable`、`insufficient_evidence`，逐篇保留支撑 quote。
- `comparability`：六维逐项独立判断并保留证据，不折叠成可比总分。任一维不可比不妨碍其他字段完整交付。

Agent 应先写覆盖全部文档的初版 ledger 并尽早运行审计，再修复具体错误；这样预算中断也已有可接管产物。

### 3. 审计并输出

```bash
python3 /skills/weekly-skill/scripts/audit_evidence.py \
  --case /input/case.json \
  --workorder /input/comparison-workorder.json \
  --corpus /app/work/prepared-sources.json \
  --ledger /app/work/agent-semantic-ledger.json \
  --output-dir /app/output
```

审计器核对论文集合、七字段、身份/版本、每条 quote 的归属和连续子串、relation、六维 comparability。它输出四个文件并回写原 `case_id` 与 `output_contract` 全部键，显式映射 `status/sources/uncertainty/change_records/matrix/evidence/comparability/conflicts`。未识别的契约键按模板留空、加入 uncertainty，且 `status=partial`；不得编造映射。

### 4. 状态与退出规则

- 验证通过且契约键均可映射：`success`，退出 0。
- 七字段完整、引文真实，但一维或多维 `not_comparable`：仍可 `success`，退出 0；不可比值原样分列，禁止自动汇总。
- `not_reported` / 身份 `unknown` 有完整检索范围：可以 `success`，但必须进入 uncertainty。
- 错引、错 source、错段落、漏字段、缺检索范围、缺六维、来源抽取失败等：`partial`，四个输出仍写盘，退出 2。按 `source-audit.md` 的精确 JSON 路径接管。
- 仅存在未识别 output_contract 键：对应值留空、`partial`、记 uncertainty；若证据本身无错误，退出 0。

## 合成示例与本地验证

`examples/` 内三篇论文、数值、DOI 和结论全部明确标注 **SYNTHETIC / 合成示例**，不是正式案例或预写答案。运行：

```bash
python3 /skills/weekly-skill/examples/run_example.py
python3 -B /skills/weekly-skill/tests/test_negative.py
```

示例真实执行 prepare → Agent ledger 边界 → audit，并生成 `examples/generated/output/` 四个文件。负向测试证明错 quote、错 source、漏 limitations 均返回非零且留下 partial；正面对照证明 complete + noncomparable 可 success。测试不产生 `__pycache__`。

完整字段、输出契约及异常代码见 `references/field-schema.md` 与 `references/exception-handling.md`。
