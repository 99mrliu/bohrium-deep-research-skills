# SYNTHETIC 端到端运行记录

> **合成示例，非 P01，不用于估计分数。** 所有文本和数值均为虚构，手工 verdict 不是任何正式案例的答案。本记录没有运行固定案例或公共 P01。

## 输入与手工裁决

- `normalized_case.json`：已规范化的合成输入，11 个候选，覆盖定义、条件/否定、方法顺序、测量互证、比较、强调、因果、管理建议、伦理价值、结论边界和重复连接。
- 原契约继承测试：`output_contract.required_fields` 除基础路径外，额外要求 `result.editorial_note` 与顶层 `delivery_note`；对应最终值放在 `contract_values`。
- `verdicts.partial.json`：由 scaffold 生成，11 项 verdict 均为 `null`，仅用于工作阶段。
- `manual_verdicts.json`：手工完成 7 个 `应保留` 与 4 个 `应修改`，每项均有候选逐字证据和具体保护/清理边界；SYN-002、SYN-003 为锁定项。
- `run_metadata.json`：实际命令、环境、结果和限制，含可见 `SYNTHETIC` 标签。

## 实际运行命令

在本文件所在的上一级 `skill/` 目录执行；所有脚本 `--input` 均为 `normalized_case.json`：

```bash
python3 -B scripts/verdict_audit.py scaffold \
  --input examples/normalized_case.json \
  --output examples/verdicts.partial.json \
  --result-output examples/result.json

python3 -B scripts/verdict_audit.py audit \
  --input examples/normalized_case.json \
  --judgments examples/verdicts.partial.json \
  --output examples/partial.audit.json --allow-partial

python3 -B scripts/verdict_audit.py audit \
  --input examples/normalized_case.json \
  --judgments examples/manual_verdicts.json \
  --output examples/audit.json

python3 -B scripts/verdict_audit.py finalize \
  --input examples/normalized_case.json \
  --judgments examples/manual_verdicts.json \
  --audit-output examples/audit.json \
  --output examples/result.json
```

scaffold 先把 `examples/result.json` 写成诚实 partial，最后一步严格成功后才覆盖为 success。正式 Harness 中对应结果路径为 `/app/output/result.json`，规范化输入路径为 `/app/work/normalized_case.json`。

## 实际观察

- partial 审计：`state=partial`、11/11 覆盖、二元完整率 0%、错误 0；符合工作脚手架语义。
- 严格审计：`state=pass`、11/11 覆盖、二元完整率 100%、7 个应保留、4 个应修改、错误 0、警告 0。
- 最终化：`result.json` 状态 `success`；五基础外层字段齐全，主结果位于 `result.judgments`，全部 verdict 为中文。
- 最终证据只含规范化输入 SHA-256、源 locator、候选数和审计定位等元数据；没有完整 input、原稿 sections 或候选清单回抄。
- 两个原案额外路径 `result.editorial_note` 与 `delivery_note` 均在 scaffold partial 和最终结果中保留。
- 运行元数据保留 `synthetic=true` 和 SYNTHETIC 标签；`semantic_correctness_validated_by_script=false`。

## 新增契约断言

实际运行：

```bash
python3 -B tests/contract_selftest.py
```

断言全部通过：

1. 五基础字段存在，`result.judgments` 存在且没有旧主结果列表，全部 verdict 严格属于 `应保留`/`应修改`。
2. 每项含 `candidate_id`、`observed_feature`、`verdict`、`contextual_function`、`evidence`、`handling_direction`。
3. 最终不含完整 input 回抄；证据源文档不含原稿 sections/text，哈希与候选数可核对。
4. 嵌套和顶层额外 required paths 均按 `contract_values` 保留。
5. scaffold 的 `--result-output` 是五基础字段齐全、`status=partial`、全 null verdict 且有未完成不确定性的诚实 partial。
6. 临时删除额外 `contract_values` 后，finalize 返回 1、报告 `E_CONTRACT_VALUE_MISSING`，并逐字节保留已有 partial；测试临时目录自动删除。

## 目检记录

逐项读取了手工裁决与生成结果，重点核对：

- SYN-001 的删除损失具体到三类可追溯对象及“非研究质量”的排除关系，不是复述定义规则。
- SYN-002、SYN-003 均为 `应保留`，处理方向明确“不作编辑”，锁定条件、否定范围和方法依赖未被清理。
- SYN-006 的修改理由落到“无疑”与相邻置信区间冲突；只清理评价强度，保留 0.4 与无差异阈值信息。
- SYN-007、SYN-008 分别限制因果与推广越界，没有删除相关对象、研究设计或前置评估条件。
- SYN-009、SYN-010 保护伦理权利优先级及人群/时间边界。
- 所有处理方向均未给替换稿，`scope_candidate_ids` 均为当前候选单元素数组。

## 独立失败测试与变异自检

失败夹具位于 `tests/failure/`，不参与也不覆盖以上正式示例输出。实际命令和断言见该目录 README；本次退出码为 1，恰检出两个预期保护错误。

另实际运行：

```bash
python3 -B tests/mutation_selftest.py
```

10 项全部通过：锁定项改判、非逐字引文、替换稿、越界 ID、第三 verdict、英文 verdict、旧复数特征字段、缺候选、泛化理由、缺额外契约值分别触发预期错误/警告。该自检不写文件。

## 追加：独立新鲜上下文的真实合成 DOCX 试运行

> 这是另一次已经完成的实际端到端运行，使用真实 DOCX 容器和全新合成文本，标签为 `SYNTHETIC`，**非 P01、非固定案、非提交时隐藏评测运行，不用于估计分数**。该运行发生在本次第三版文档改进之前，不能冒充对新增矩阵语义效果的 A/B 验证。这里只纳入文本记录和最终结果，未复制 DOCX 或任何其他二进制。

- 完整原记录：`fresh-docx-run.md`（即 `examples/fresh-docx-run.md`）；最终结果：`fresh-docx-result.json`（即 `examples/fresh-docx-result.json`）。二者从已完成试运行目录逐字复制并做字节一致性核验。
- 运行使用独立新鲜上下文，只读当时 Skill 的必要资源，没有读取或复制 Skill 的现成 examples。原始候选字段不是规范字段：实际显式完成 `original_text -> text`、`feature -> formal_trigger`，并从 DOCX XML 补齐 `source_id + locator + quote`，保留原 ID 和顺序，未扩列。
- XML 回退实际读得 **5 个正文段落、4 个黄色高亮段落**；每个候选均在唯一段落内被黄色高亮完整覆盖。scaffold、partial audit、严格 audit、finalize 和独立 verify 的实际退出码均为 0。
- 最终候选覆盖 **4/4（100%）**，中文二元完整率 100%；**2 个 `应保留`、2 个 `应修改`**。严格审计 **0 错误、0 警告**，最终状态 `success`。
- 四条候选锚点引文均从 `synthetic.docx` 对应 XML 段落独立逐字回查通过；保留项有具体删除损失，修改项有候选内形式无关缺陷、清理范围和不可损失信息。独立扫描无改写稿，finalize 前后 Agent 裁决内容一致。
- 该次原始输入、工作文件和 DOCX 的准确绝对路径保留在 `fresh-docx-run.md` 与 `fresh-docx-result.json` 中；这些路径是运行 provenance，不表示相应外部文件被纳入本 Skill。脚本仍只作确定性 lint，不证明语义或科学事实正确。

## 限制

未提供公共 P01 或 C01—C03 的正式 `/input/input.json + DOCX`，两次合成运行都不是这些案例，也未做 A/B 评分。原 11 项手工样例本身没有 DOCX；上述追加的新鲜上下文试运行已实际执行真实合成 DOCX 的 XML 高亮读取、严格审计与逐字回查，但文本框、修订删除内容或复杂嵌套高亮仍可能需要按实际 XML 补充映射。lint 与契约断言通过只表示可机检要求满足，不能证明 Agent 的语义判断或科学事实正确。
