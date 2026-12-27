---
name: manuscript-evidence-final
description: >-
  依据真实科研材料完成可编辑学术论文或改稿，并把每条关键论断绑定到精确证据、论证桥梁、适用范围和限制；同时检查章节完整性、引用—参考文献对应、数值/单位、安全派生复算、因果措辞与逐条修改记录。用户要求基于研究材料写稿、改稿、核对事实与引用、复算结果、检查章节缺项或输出可复核 uncertainty/result.json 时使用。不用于无来源的通用写作、纯语法润色、文件哈希、文献元数据批量格式化或替代同行评审。
---

# Manuscript Evidence Final：论证先行的可复核学术写作

## 目标与边界

先写出满足任务体裁、受众、章节和格式的真实可编辑稿件，再使关键论断可以被逐条复核。本 Skill 的核心不是“引用出现次数”，而是**问题—论断—证据—论证桥梁—限制**是否一致，以及成稿在结构、语言和修改记录上是否可继续编辑。

脚本只证明声明的机械条件；quote 命中、数字一致或章节齐全都不证明语义蕴含、研究设计有效或科学结论成立。语义审查由 Agent 执行并在 ledger 中留下理由，最终仍需人工确认。

## 何时采用

- 从实验记录、观察材料、代码输出、表格或文献笔记生成/修改摘要、方法、结果、讨论或结论。
- 需要复核样本量、单位、误差、统计表述、图表数据、派生指标或引用是否真正支撑所在论断。
- 观察/相关证据出现“导致、证明、驱动、causes”等强措辞，或材料存在冲突、缺失和不可外推边界。
- 任务要求完整章节、引用与参考文献对应、双语/学科适配、可编辑主稿和修改留痕。

纯风格润色且无事实审计、只做提纲、检索文献、计算文件哈希、格式化书目或替代领域专家时不触发。

## 固定运行约定

1. 读取 `/input/case.json`、`/input/task.md` 和实际材料，确认 case_id、原 `output_contract`、受众、体裁、格式与材料版本。不得从文件名、领域标签或本包示例推测科学事实。
2. 中间稿、抽取文本和调试写 `/app/work`；真实可编辑产物、ledger、结构合同、审计和 `result.json` 写 `/app/output`。
3. 总预算 900 秒、64 次模型请求、单次响应含推理最多 16384 tokens。先保存 honest partial，再增量改进；不要因追求完整而超时丢失产物。
4. 主产物必须是完整成文而非提纲。若任务要求 Office、幻灯或独立可编辑图示，同时生成真实 PDF/PNG 预览；无法渲染须写限制。
5. `result.json` 保留 case_id 和原 `output_contract` 全部键。未知值写 `PENDING` 并保持 partial，不能用合理默认值补齐。
6. 不预制正式案例答案，不把合成示例改名后当正式结果，不编造平台分数、软件状态、文献或科学数据。

## 工作流

### 1. 建立材料与任务边界

列出实际读取的材料、抽取工具、页码/行号版本、任务必填章节和格式。PDF/扫描件使用平台真实工具抽取或 OCR，再人工核对；抽取失败写 gap，不把文件名当内容。材料冲突保留各方原文和口径，不折中造数。

### 2. 先写论证地图，再写成文

对每个核心问题写出：`问题 → 可检验论断 → 精确证据 → 论证桥梁 → 适用范围 → 限制/替代解释`。先保证结果能回答问题，再写引言背景；讨论必须回应结果与限制，不能引入结果段没有支持的新事实。

写作与语言规则见 [references/writing-and-limitations.md](references/writing-and-limitations.md)。

### 3. 交付完整可编辑主稿

按真实任务写 `/app/output/manuscript.md` 或规定格式。保留标题层级、图表编号、引用标记和声明字段；缺项显式标注。先完成一份可审计的 honest partial，再修订。不要只交台账、提纲或审计报告。

### 4. 建立论断—证据台账

为会改变科学理解的结果、比较、方法、限制和结论建立稳定 claim id。每条 claim 必须写：

- 正文 locator、匹配方式和出现次数；
- source path、逐字 quote、1-based 行区间；
- `support_type`、`strength`、`scope`、`evidence_mode`；
- `alignment.claim_component`、`evidence_component`、`inference`、`limitations`；
- direct 数值的 `numeric_checks`，derived 数值的公式、输入锚点、单位、期望值和容差；
- 需要外部文献的 `citation_keys`，与 `structure.json` 的引用登记一一对应。
- direct 的 `alignment.inference` 必须为 `direct_transcription`，derived 必须为 `arithmetic_derivation`；interpretation 不得冒用这两类推理。

完整约定见 [references/ledger-schema.md](references/ledger-schema.md)。台账存 `/app/output/claims.json`。

### 5. 编译章节与引用合同

按当前 case 写 `/app/output/structure.json`：实际必需章节、每章节最少论断数、引用登记和参考文献必填元数据。引用键如 `[R1]` 必须在被支撑的 claim 正文片段和 References 条目中同时出现，且条目须包含登记的作者、年份、题名、容器和 DOI/URL；无法核实的文献标 `unresolved`，不得伪装成已核实。章节覆盖按正文实际出现的 claim 标记/精确文本计数，不按 locator 声明计数。结构合同示例见 `examples/structure.json`。

### 6. 记录真实修改

`change_records` 每项包含 `change_type`、`location`、`before`、`after`、`reason`、`claim_ids`。记录因果降级、冲突保留、单位修正、章节补全、引用错配修复等实质改动；before/after 不得相同，after 必须出现在 location 的实际章节中，关联 claim 属于该章节且 claim_ids 只能含字符串。确实没有修改时用 `change_type=none` 和真实说明，不编造版本历史。

### 7. 机械审计并修订

```bash
python3 -B /skills/weekly-skill/scripts/audit_evidence.py \
  --case /input/case.json \
  --claims /app/output/claims.json \
  --structure /app/output/structure.json \
  --manuscript /app/output/manuscript.md \
  --fields /app/output/result_fields.json \
  --materials-root /input \
  --out-dir /app/output \
  --artifact-field manuscript_path \
  --artifact-field evidence_ledger_path \
  --artifact-field structure_contract_path \
  --strict
```

`--artifact-field` 按原合同重复。相对 source path 以 `--materials-root` 为根；相对 artifact path 以当前工作目录为根。仅依赖 Python 3 标准库。

脚本输出 `audit.md`、`audit.json` 和 `result.json`，检查精确引文/行区间、正文出现、当前 claim 内数字与单位、Decimal 安全复算、语义桥梁字段及推理类型、正文实际章节覆盖、引用登记/条目/元数据对应、强度词、修改记录质量和合同缺项。退出码：0 为 strict 无 partial；2 为审计/合同/产物问题或 causal/citation unresolved 导致 partial，仍保存输出；3 为输入、JSON、UTF-8 或 I/O 操作性错误。

优先修复来源锚点和正文错配，再修数值/单位/派生式，随后补章节、引用和修改记录，最后重跑并阅读 `audit.md`。非 strict 的退出码不能单独代表成功，必须同时看 `audit.json.status` 与 `result.json.status`。

## 自查与限制

- 运行 `python3 -B scripts/run_tests.py` 复现合成端到端、失败、回归和字节确定性测试。
- 最终人工核对：摘要与结果一致、方法可执行、图表与正文一致、讨论不过度解释、参考文献真实可查、修改记录可回放、`PENDING`/partial 范围诚实。
- 不自动验证 DOI 或文献真实性，不做 OCR、量纲分析、统计方法选择、研究设计优劣或因果识别；抽取文本和书目元数据仍需人工核对。
