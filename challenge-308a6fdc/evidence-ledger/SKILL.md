---
name: evidence-ledger
description: >-
  为科研写作建立“论断—精确证据—正文位置”语义台账，并审计 direct 数值/单位、derived 安全表达式复算、观察/相关证据的因果强措辞及 output_contract 缺项。用户要求依据研究材料写稿或改稿、核对论断是否有来源、复算派生指标、收敛论断强度、生成可复核 uncertainty/result.json 时使用。不用于文件哈希或行锚校验本身、纯语法润色、无来源的通用写作、文献元数据批量格式化、查重/词面相似度、统计模型选择或替代人工语义与同行评审。
---

# Evidence Ledger：论断、派生数值与强度审计

## 目标与边界

先完成用户要求的真实、可编辑稿件，再把稿件中的关键事实论断绑定到材料原文。核心对象是论断语义、证据范围、数值派生和强度是否匹配；**不是**文件哈希、行锚工程或词面共振评分。脚本只做可机械复核的检查，quote 命中不证明语义蕴含。

## 何时采用

- 从实验记录、观察表、代码输出或文献笔记生成/修改结果、讨论、摘要后，需要逐条回溯事实。
- 直接转写值、百分比/差值/比值等派生值、样本量和单位需要独立复核。
- 观察或相关材料被写成“导致、引起、causes、leads to”等强因果措辞时。
- 材料互相冲突、证据不足、正文缺论断或结果合同缺字段时，需要诚实输出 uncertainty 与 partial。

纯语言风格任务且没有事实/来源审计要求时不要强行建台账。需要全文科学有效性、实验设计优劣或因果识别判断时，本 Skill 只能给出复核线索，不能替代领域专家。

## 固定运行约定

1. 从 `/input/case.json` 与 `/input/task.md` 读取真实任务、case_id、原 `output_contract`、受众和格式；从实际提供的材料路径读取内容。不得依据文件名、领域标签或本包示例猜科学事实。
2. 中间稿、临时抽取与调试写 `/app/work`。最终真实可编辑产物、ledger、fields、审计报告和 `result.json` 写 `/app/output`。
3. 总预算 900 秒、64 次模型请求，单次响应含推理最多 16384 tokens。先保存可审计的 honest partial，再增量改进；不要因追求完整而超时丢失产物。
4. 真实产物优先：先写用户要求的稿件/改稿，再审计；不得把本 Skill 的示例改头换面当正式答案，不生成预制答案。若任务要求可编辑 Office、幻灯或图形产物，同时生成真实渲染 PDF/PNG 预览；无法渲染要写明限制。
5. `result.json` 必须含 `case_id` 和原 `output_contract` 的全部键。真实值由 Agent 写入 fields JSON；未知、无法读取或未完成项写 `PENDING` 并保持 partial，不能用看似合理的默认值补齐。
6. 平台记录模型、版本与原生轨迹；不得编造平台分数、对照提升、软件状态、文献或科学数据。

## Agent 工作流

### 1. 保存主产物与修改记录

按任务完成实际写作。将最终可编辑稿保存为 `/app/output/manuscript.md`（或任务规定格式），记录实际改动、未解决冲突、材料缺口和人工确认项。材料不足时保留结构并显式写限制，不补造。

写作规则见 [references/writing-and-limitations.md](references/writing-and-limitations.md)。

### 2. 编写 claims JSON

每个关键论断都要有稳定 id、正文 locator 与出现次数、source path/逐字 quote/1-based 行区间、support_type、strength、scope、evidence_mode 和 Agent 的 support_rationale。direct 数字填写 numeric_checks；derived 填写 expression、带来源的 inputs、expected、manuscript_number、单位与 tolerance。冲突和缺口放入顶层 uncertainties。

完整字段与示例约束见 [references/ledger-schema.md](references/ledger-schema.md)。将台账存为 `/app/output/claims.json`。

### 3. 编写 result fields JSON

按当前 case 的 `output_contract` 键填写真实值，存 `/app/output/result_fields.json`。路径必须指向真实存在的产物；不要先声明“完成”再补文件。缺少的键可以省略，审计器会在结果中写 `PENDING` 并报错；显式 `null`、空字符串和 `PENDING` 同样视为缺项。未知 fields 不会混入合同结果，会在 audit.json 中列出。

### 4. 执行机械审计

在平台安装路径下运行（路径名按实际合同字段调整）：

```bash
python3 /skills/weekly-skill/scripts/audit_evidence.py \
  --case /input/case.json \
  --claims /app/output/claims.json \
  --manuscript /app/output/manuscript.md \
  --fields /app/output/result_fields.json \
  --materials-root /input \
  --out-dir /app/output \
  --artifact-field manuscript_path \
  --strict
```

`--artifact-field` 可重复，用于要求指定 fields 点路径必须是现存文件。相对 source path 以 `--materials-root` 为根；相对 artifact path 以当前工作目录为根。只用 Python 3 标准库，无安装步骤。

输出：

- `audit.md`：人读逐论断状态、问题、uncertainty 和填入后的 result；
- `audit.json`：机读检查、错误、警告、缺项、限制；
- `result.json`：case_id、合同全键、真实 fields 值、顶层 `status=complete|partial` 与 `partial` 布尔值，以及 `_audit` 摘要。`sources` 和 `change_records` 即使不在原合同中也必须由 fields 提供；`uncertainty` 始终保留台账/审计发现，列表会合并去重。

退出码：0 为审计完成且 strict 下无 partial；2 为 strict 下发现论断/数值/出现/合同/产物错误或因果夸大导致的 partial（仍保存三份输出）；3 为输入 JSON、UTF-8、合同结构或输出 I/O 等无法正常运行的问题。非 strict 模式完成审计后可为 0，因此自动化必须同时看 `audit.json.status` 和 `result.json.status`，不能只信进程码。

### 5. 修正并保存 honest partial

优先修 quote/行区间、正文缺论断、数值单位、派生式和过强措辞，再重新运行。观察/相关的因果强措辞会产生 `CAUSAL_OVERSTATEMENT` 警告并进入 uncertainty；应改成关联表述或提供真正更强的证据。无法解决的问题不要隐藏：保留 uncertainty，并在主产物和 fields 中写明 partial 范围。机械通过只能写作“通过所声明检查”，不能写“科学结论已被证明”。
