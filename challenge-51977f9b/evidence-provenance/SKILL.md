---
name: evidence-provenance
description: >-
  面向系统性文献综述的上游题录身份核验与原文证据回链。用于多来源题录的 DOI 规范化与冲突审计、基于真实文件名和页码/字符位置的逐字证据验证，并在检索、两轮筛选、质量评价和综合结论中显式限制摘要、全文缺失及元数据冲突的证据强度。
---

# evidence-provenance

## 目的与边界

本 Skill 解决两类上游可信度问题：**文献是否确为所声称的来源**，以及**关键论断能否回到真实原文的确定位置**。题录身份审计不以模糊题名自动合并；evidence unit 必须包含 `source_id`、真实文件名、页码或字符位置及逐字 `quote`，由脚本执行精确子串验证并计算 offsets。

Agent 仍须根据平台实际案例完成研究问题拆解、可执行检索协议、题录与全文两轮筛选、质量评价、冲突分析和综合结论。脚本只核查身份、文字位置、结构和证据链接，**不会生成或改写科研事实，也不证明 DOI 已注册、研究质量高或结论为真**。不得使用预制正式案例答案。

### 触发

- 系统性文献综述、证据综合、系统筛选、研究趋势或选题评估，且需要多来源题录整理与引用定位。
- 用户要求 DOI 去重/冲突检查、原文 quote 回链、证据矩阵或结论强度受全文可得性约束。

### 近邻不触发

- 单篇论文翻译、摘要改写、一般精读，且不要求系统检索或证据矩阵。
- 论文润色、语法校对、格式排版、单纯引用样式转换。
- 与文献证据无关的数据分析或一般写作。

若仅需单篇 quote 定位，可复用验证脚本，但不要伪装成已完成系统综述。

## 平台运行契约

平台将本 Skill 安装于 `/skills/weekly-skill`。实际运行时：

- 输入：`/input/case.json` 与 `/input/task.md`；原始论文、题录和其他材料以平台实际提供为准。
- 工作：`/app/work` 存放提取文本、中间审计与筛选表。
- 交付：`/app/output/result.json`、`/app/output/review.md` 及其他可编辑结果。
- 脚本：`/skills/weekly-skill/scripts/`；仅使用 Python 标准库，不联网、不依赖个人路径。
- 原始 PDF 是事实依据，不能从文件名或领域标签猜内容。可用平台已有 `pdftotext -layout input.pdf /app/work/source.txt` 提取；工具不可用、扫描件无文本层或权限失败均须如实记录。

先阅读全部输入并清点材料，再立即创建 partial 保底：

```bash
python3 /skills/weekly-skill/scripts/result_tool.py init \
  --case /input/case.json \
  --output /app/output/result.json
```

`output_contract` 可能是字段名列表、字段规范对象、JSON Schema 或嵌套包装。脚本递归提取字段并报告无法识别的结构。`case_id` 与所有契约字段都会保留；未知字段先以 `null` 占位，Agent 后续必须依据实际产物填写，或填“不适用”及理由，**不得悄悄删字段**。已有结果不会被默认覆盖。

## 基本链路

详细字段见 `references/provenance-schema.md`，操作细则见 `references/review-protocol.md`。

### 1. 拆解问题并预设纳排规则

按主题拆解对象/人群、干预或暴露、比较、结局、设计、时间和场景。写入有编号、可判定、具优先级的纳入与排除条款；区分全文不可得、方法质量不足与不符合研究问题。筛选中修改条款必须说明理由并重新检查受影响记录。

### 2. 记录可执行检索协议

逐数据库记录实际名称/接口、检索日期、字段、完整检索式、同义词与受控词、布尔逻辑、过滤器、时间/语言限制、命中数及检索意图。计划未执行就标“计划”；没有命中记录就不能声称已覆盖核心文献。空检索、超时和补检索按协议留痕。

### 3. 审计多源题录身份

将实际题录整理为 `records.json` 后运行：

```bash
python3 /skills/weekly-skill/scripts/identity_audit.py \
  --records /app/work/records.json \
  --output /app/work/identity_audit.json
```

脚本规范化 DOI，并检测：

1. 同 DOI 的题名、年份、期刊、作者或类型冲突；
2. 同规范化题名但 DOI 不同或缺失的候选冲突。

冲突记录须人工查出版社、原文或权威题录，保留核验依据。近似题名和缺失字段均不构成自动合并理由。审计退出码 2 表示存在冲突或 DOI 错误，不能据此进入 `complete`。

### 4. 完成两轮筛选

- 第一轮逐条记录 `record_id`、决定、条款、理由、判定人；信息不足标 `uncertain`，不得在筛选途中静默放宽标准。
- 第二轮记录真实来源文件、全文可得性、决定、条款、理由、判定人。重复题录只有身份依据明确时才去重，并保留 record_id 链接。
- 核对去重前、第一轮排除、第二轮评估/排除、全文不可得、未决与最终独立研究数。每条排除理由须前后一致。

### 5. 建立来源目录并验证 evidence unit

在 `sources.json` 登记每个 `source_id` 的真实 `file_name`、实际 `text_path`、`availability` 与 `metadata_status`。若原文为 PDF，`file_name` 保持 PDF 真名，`text_path` 指向提取文本；不得把模型摘要冒充原文文本。

每条候选证据填写 `evidence_id`、`claim_id`、`claim_strength`、`source_id`、`source_file`、逐字 `quote` 和 locator，然后运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_verify.py \
  --sources /app/work/sources.json \
  --evidence /app/work/evidence_input.json \
  --output /app/work/evidence_verified.json
```

验证采用精确连续子串，不做空白归一化、翻译或拼接。输出 Unicode 码点 offsets（0 基、end 开区间）和由换页符确定的页码。重复 quote 须以 start/page 消歧。验证失败时保留报告，修正 locator 或改用真实原文；不得修改事实使文本配合论断。

### 6. 质量评价与综合

按研究设计选择量表或自定义维度，每项写判断、依据位置和对综合的影响，禁止只写“质量较高”。区分材料事实、合理推断与无法确定项；冲突证据并列呈现，不做无依据的多数表决。

论断强度最低受以下约束：

| 来源状态 | 允许强度与处理 |
|---|---|
| 全文可得且身份清晰 | 可依据直接性和质量判断是否 `strong`；quote 通过本身不足以支持强因果结论 |
| 仅摘要可得 | 只能 `qualified` 或 `hypothesis`，并把全文方法、数据和偏倚不可判断写入 uncertainty |
| 全文与摘要均不可得 | 不形成 verified evidence，不断言其内容；记录获取尝试和筛选影响 |
| `metadata_conflict` | 冲突解决前只能 `qualified`/`hypothesis`，并登记身份不确定性；最终 `complete` 仍要求身份冲突已解决 |

可将 Agent 实际填写的 `review_input.json` 排版为综述；该步骤保持 partial：

```bash
python3 /skills/weekly-skill/scripts/build_review.py \
  --case /input/case.json \
  --review-input /app/work/review_input.json \
  --sources /app/work/sources.json \
  --identity-audit /app/work/identity_audit.json \
  --evidence /app/work/evidence_verified.json \
  --result /app/output/result.json \
  --patch /app/work/result_patch.json \
  --review /app/output/review.md
```

`--patch` 用于自定义契约字段，不能覆盖 `case_id` 或 `status`。若输出结构不同，可由 Agent 直接填写结果，但仍须通过下一道校验。

### 7. 最终校验与状态提升

```bash
python3 /skills/weekly-skill/scripts/result_tool.py validate \
  --case /input/case.json \
  --result /app/output/result.json \
  --evidence /app/work/evidence_verified.json \
  --identity-audit /app/work/identity_audit.json \
  --review /app/output/review.md \
  --checks-output /app/output/checks.json \
  --promote
```

校验器检查 contract coverage、case_id、每条 evidence 的 source/locator/status、真实 offsets、结论证据链接、review 中回链、来源登记、摘要/冲突不确定性、身份审计和 partial/failed 限制说明。`--promote` 仅在全部检查通过时把结果写为 `complete`，否则保留 partial 并输出机器可读 checks。不要手工把失败结果改成 complete。

## 异常与诚实状态

| 情形 | 必要处理 |
|---|---|
| 空检索 | 检查语法与字段、按协议扩展并记录实际命中；仍为空则报告证据空白，通常保持 partial，不编造纳入研究 |
| 数据库/接口超时或限流 | 保存已完成部分，分批或缩小时间窗；未执行范围标未知。部分结果用 partial，完全无法执行核心任务用 failed |
| 全文缺失 | 与排除、质量差分开；可验证摘要时降级，无法获取内容时仅登记来源与限制 |
| 元数据冲突 | 保留全部候选及差异，人工核验；未解决时进入 uncertainty，禁止 complete |
| 纳入证据互相冲突 | 不静默统一；列出相反 evidence_id、方法/质量差异，降低综合强度。若 quote 均通过且冲突已披露，可有边界地完成 |
| quote 不匹配/多次出现 | 验证器非零；回到原文修正，不通过改写科研事实或模糊匹配消除错误 |
| 材料缺失与无法判断 | 分别写缺什么、尝试何种获取，以及哪一维度因何无法判断；不能混写为阴性结果 |
| 权限不足、文件不可读、PDF 无文本层 | 记录具体文件和操作；尝试平台允许的合法方式。核心证据不可得则 partial/failed，不伪造 OCR 或访问成功 |
| 契约无法识别或自定义值未知 | 保留显式占位和警告，填写实际值或“不适用+原因”；不得省略字段或声称 complete |

`partial` 表示已有可交付内容但证据范围或必要检查受限；`failed` 表示核心任务无法执行或输入/权限故障使其不成立。两者都须在 `uncertainty`/`limitations` 说明原因、影响和未完成项。运行失败不能包装成研究空白，材料缺失也不能包装成方法质量差。

## 脚本退出码与合成示例

脚本通常以 0 表示成功，1 表示输入/读写等运行错误，2 表示已生成报告但核验或最终检查未通过。所有标准输出/错误中的摘要均为 JSON。

运行完全虚构的正负例：

```bash
python3 /skills/weekly-skill/examples/run_example.py \
  --output-dir /app/work/example-run
```

正例覆盖嵌套契约、自定义字段、同 DOI 一致题录、全文与摘要分层、精确 offsets 和 complete 提升。负例包含错误 quote、同 DOI 元数据冲突及同题名不同 DOI，runner 断言非零退出。示例均显著标注“合成示例 / synthetic, illustrative”，不代表真实研究结论。
