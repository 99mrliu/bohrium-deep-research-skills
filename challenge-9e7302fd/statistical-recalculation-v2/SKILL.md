---
name: statistical-recalculation
description: 对论文、科研报告及其统计摘要做研究方法与统计审查；将稿件中实际给出的 n、均值、标准差、比例、效应量、置信区间和 p 值结构化后独立复算，并把数值不一致、方法不匹配、报告不全与建议分层定位。适用于含统计结果或样本量信息的论文质量审查，不适用于代写审稿决定、语言润色、查重或在缺少参数时猜造复算结果。
---

# 统计复算与结论校准

## 目标与边界

本技能深查**数值能否由稿件所报参数独立重现**，同时完成研究设计、变量定义、统计方法、样本量、结果报告五个核心面及事实、引用、方法、统计、论证、规范六个通用面的审查。复算只回答“所报数值是否自洽”；分布、独立性、测量层级和研究设计是否支持所选模型，必须由 Agent 结合原文另行判断。脚本不得把 `mismatch` 自动扩展为“整个研究无效”。

不替作者补造原始数据，不把未报告当作已做错，不把不显著解释为等效，不把统计显著解释为临床或实际重要。无法取得全文、表格或必要参数时保留 `partial`/`not_evaluable`。

## 运行契约

- 安装目录：`/skills/weekly-skill`；所有脚本仅依赖 Python 3 标准库，数值分布函数使用运行环境已有的 SciPy。无 SciPy 时正态近似项目仍可算，其余项目标为 `not_evaluable`，不得伪称完成。
- 输入：`/input/case.json`、`/input/task.md` 和实际论文/补充材料。支持 UTF-8 的 MD/TXT/TeX/CSV/JSON 文本；PDF 用 `pdftotext -layout` 抽取。非法 UTF-8、DOCX、扫描件或抽取为空时登记限制，不用替换字符冒充成功抽取。
- 工作目录：`/app/work`；最终目录：`/app/output`。初始化立即写保底 `result.json`；最终必须含 `/app/output/result.json` 和 `review_report.md`。
- `result.json` 保留原 `case_id`，包含 `output_contract` 的**全部原始字段**；列表取字段名，字典优先读取 `fields`/`required`/`properties`，否则取键。未知字段写 `null` 且在 `null_reasons` 说明，绝不静默省略。
- 最小示例均为合成数据，不是正式案例，也不是预设答案。

## 执行流程

设 `SKILL=/skills/weekly-skill`（本地示例改为本 bundle 路径）。

### 1. 初始化并保存可恢复的部分结果

```bash
python3 "$SKILL/scripts/audit_workflow.py" init \
  --input-dir /input --work-dir /app/work --out-dir /app/output
```

先读 `/input/task.md`，再读 `/app/work/extracted/` 中的真实全文。`inventory.json` 记录来源哈希、抽取状态和页码标记。抽取失败不妨碍保底结果落盘。

### 2. 建立审查与复算输入

复制并填写 `/app/work/review.template.json` 为 `/app/work/review.json`，按 `references/review_protocol.md` 逐面检查。每条 finding 至少填写：

`id, facet, category, severity, location, original_text, claim, evidence, revision, status, computation_ids`。

`original_text` 从抽取文本逐字复制；位置写章节/表图号/页码（已知时）。缺陷类型限 `factual_error`、`evidence_insufficient`、`normative_issue`、`suggestion`；严重度限 `critical`、`major`、`minor`、`suggestion`。证据不足的条目通常用 `evidence_insufficient`，不能写成事实错误。没有问题的检查面也要记录实际查过的材料和理由。

在同一 `review.json` 的 `task_requirements` 中逐条登记当前 `task.md` 的具体要求，每项填写 `id, task_quote, source_file, facets, status, notes, finding_ids`。`task_quote` 必须逐字锚定到任务原文；`facets` 使用本技能的检查面 key；`issues_found` 至少关联一个已登记 finding，`checked_clean` 不得同时关联 finding。缺登记、重复 ID、无效或悬挂关联、未锚定引文及未完成状态都会触发 `partial`。通用九面清单不能替代这一步。

把可复算参数写入 `/app/work/statistics.json`。只录入原文明确报告或有确定换算关系的参数，并给每项 `check_id/type/location/source_quote`。支持类型与字段见 `references/statistics_schema.md`。p 值若原文为 `<0.05`，使用 `reported_p_text`，不可擅自改为 `0.05`。容差应来自报告精度；未指定时脚本使用公开的默认容差并记录。

### 3. 可选：图形重建与数值对账

若题面要求图形核验，按 `references/figure_schema.md` 写 `/app/work/figure_spec.json`，从论文图、表或正文提取已标出的数值。执行：

```bash
python3 "$SKILL/scripts/figure_audit.py" \
  --spec /app/work/figure_spec.json --out-dir /app/work/figure
```

脚本生成 `reconstruction.png` 和 `comparison.json`。重建图是依据摘要数值生成的核验图，不冒充论文原图。若有原图，Agent 必须用渲染工具查看原图并比较变量、组序、单位、误差棒、样本点和标称值；仅凭像素接近不能证明数据一致。无 matplotlib 时保留 JSON 对账并诚实记录图像未生成。

### 4. 复算、证据锚定、覆盖检查与最终渲染

```bash
python3 "$SKILL/scripts/audit_workflow.py" finalize \
  --work-dir /app/work --out-dir /app/output \
  --review /app/work/review.json \
  --statistics /app/work/statistics.json \
  --figure-comparison /app/work/figure/comparison.json
```

不存在的可选参数不要传。最终脚本会：

1. 对任务要求、每条 finding 和每个复算项的引文做空白归一化锚定；失败项降级并保留原因。
2. 调用 `statistical_checks.py` 重算并保留输入、假设、公式标识、计算值、报告值和差异。
3. 检查任务要求、五个核心面和六个通用面是否全部登记；缺失面或未完成任务要求强制 `partial`。
4. 检查 finding 引用的 `computation_ids` 是否存在；不复核通过的证据不支持 `confirmed`。
5. 将任何 `pending_review` finding 纳入总状态门控，不得输出总体 `complete`。
6. 保留所有原始契约字段，输出任务覆盖矩阵、逐条可回复的 Markdown 审查单与结构化 JSON。

## 判定纪律

- **数值不符**：先排除单位、百分点/百分比、单侧/双侧、连续性校正、Welch/Student 方法和四舍五入差异。不能解释且超出容差时，定位为数值不一致；如需原始数据才能定责，写待复核。
- **p–CI 不一致**：只对同一效应、同一方向、同一显著性水平和兼容尺度作比较。对数尺度的 RR/OR/HR 不直接套raw-scale公式。
- **多重比较**：有共同检验族且只报告未校正 p 值时，指出错误风险与需补正的族定义；不要因为出现多个 p 值就一律要求 Bonferroni。
- **样本量**：区分事前估算、事后效能和实际精度。缺少效应量来源、标准差、分配比或失访预留是报告缺口，不自动证明样本不足。
- **模型适配**：重复测量、聚类、配对、删失、计数和有序结局需相应结构。稿件信息不足时提出具体问题，不武断指定替代模型。
- 严重度依据对主要结论的潜在影响，而非缺陷数量；完整矩阵见 `references/review_protocol.md`。

## 输出与异常

`result.json` 另含 `task_requirements`、`coverage`、`statistical_audit`、`figure_audit`、`validation`、`null_reasons`。`coverage` 的每面状态仅取 `checked_clean/issues_found/partially_checked/unable_to_check/not_applicable`，`not_applicable` 必须有原文依据。

- 缺 `review.json`：保留初始化部分结果并退出非零，不渲染空审查为完成。
- 非法 JSON、未知复算类型、非法参数：写入明确错误并非零退出；已存在的保底结果不删除。
- 单个复算项缺参数或 SciPy 不可用：该项 `not_evaluable`，其余项继续。
- 任务要求缺失或引文未锚定、finding 引文锚定失败、任何 finding 为 `pending_review`、缺失覆盖面、计算引用无效或契约字段无说明地为 `null`：自动降级为 `partial`。
- 所有结构化写出均为 UTF-8 JSON/Markdown；数值顺序由输入顺序确定，不写时间戳，重建图仅记录相对文件名，便于同一输入在不同工作目录字节级重跑。

## 资源与自检

- `scripts/audit_workflow.py`：输入盘点、保底、证据门、覆盖门、契约对齐与报告。
- `scripts/statistical_checks.py`：独立统计复算库及 CLI。
- `scripts/figure_audit.py`：可选图形重建与数值对账。
- `references/`：方法学严重度、统计输入、图形输入规范。
- `examples/`：明确标注的合成输入、Agent 中间文件及真实生成的示意输出。
- `tests/test_workflow.py`：合成回归，覆盖任务要求门控、待复核状态、非法 UTF-8 和跨目录确定性。

最小端到端命令见 `examples/README.md`。另可运行 `python3 "$SKILL/scripts/statistical_checks.py" --self-test` 验证配对均值、两比例、Holm 校正和错误输入的降级行为；运行 `PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL/tests/test_workflow.py"` 执行工作流回归。
