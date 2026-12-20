---
name: evidence-calibrated-discussion-v2
description: 依据给定研究记录和带来源状态的讨论提纲起草论文 Discussion 时使用；在动笔前逐项区分已证实发现、设计边界、阴性结果、已报告限制、待核实问题、未来建议与锁定文本，并用主张—证据计划约束论断力度。适用于禁止联网、要求完整可编辑正文和动态 output_contract 的案例；不用于无研究材料的自由创作、补充外部文献检索或只做排版。
---

# Evidence-Calibrated Discussion

在起草前控制论断来源，而不是成稿后按否定词删句。目标是让主要发现清晰、解释与证据相称、真实边界完整，同时使待核实问题和未来建议不被写成研究已经存在的缺陷。

## 运行契约

- 输入位于 `/input`。先读实际 `input.json` 或 `case.json`、逐案说明及全部研究材料；文件名和字段名以实际输入为准。
- 中间文件写入 `/app/work`，交付写入 `/app/output`。不得把来源表、自评表或内部标记附在 Discussion 正文后。
- `/app/output/result.json` 必须含输入的真实 `case_id` 和实际 `output_contract` 的**全部字段**。字段含义与类型按契约填写，不用本 Skill 的示例字段替代。
- 长任务开始时先写 `status: "partial"` 的合法结果；完成后只依据真实检查更新为 `complete`。缺失材料、未解决冲突或未填契约字段必须保持 `partial` 并说明具体缺口。
- 只使用题目提供材料，禁止联网补证据。Python 3 标准库脚本不需要模型、凭据或网络。

## 必做流程

### 1. 建立真实输入基线

```bash
python3 /skills/weekly-skill/scripts/case_intake.py \
  --input /input --work /app/work --output /app/output
```

先读 `/app/work/intake.json` 的 `requirements`、`instruction_files` 和 `output_contract_fields`，再回到实际文件写 `/app/work/case_brief.md`：逐字记录交付语言、文体、字数或字符范围、段落/标题限制、必须保留文本、是否允许展望及全部契约字段。缺失项写“实际输入未规定”，不能用示例默认补齐。脚本发现 JSON 只负责定位与初始化；Agent 必须阅读研究记录和逐案说明本身。

### 2. 逐项处置提纲来源

在 `/app/work/claim_plan.json` 中为每个提纲项写一条 `outline_dispositions`。使用 `references/status-protocol.md` 的状态和动作，不以疑问号、委婉词或作者语气代替显式来源状态。

- 研究记录中的观察、设计边界、阴性结果和已报告限制进入正文计划；不可因它们听起来“不强势”而省略。
- `unverified_question` 只能排除，或在案例明确允许展望时保留为未来问题；不得改写为“本研究存在……缺陷”。
- `future_recommendation` 只在未来工作属于授权范围时写入，并保持建议语气。
- `locked_text` 原样保留；忠实翻译或授权外保留文本不按冗余设防处理。
- 同一根因的多个真实限定可合并成一句具体边界，但不得合并到丢失对象、条件或阴性终点。

### 3. 先计划主张，再写正文

在 `record_registry` 中登记实际记录 ID，在 `claims` 中列出拟写主张。每条包含 `claim_id`、`kind`、`text`、`evidence_ids` 和 `evidence_quotes`；后者以证据 ID 为键，复制支持该主张的**连续原文摘录**，不能用改写或拼接冒充引文。未来建议另填 `requested_by_scope: true`。若记录指向输入内文本文件，保留真实 `path`/`file`/`source_path`，脚本会在案例目录内读取并核对摘录。

按 `references/writing-protocol.md` 校准力度：观察不等于机制，关联不等于因果，未显著不等于等效，单组或特定条件结果不自动外推。必要的校准应具体说明证据能支持什么，避免叠加“可能、或许、谨慎、一定程度”等空泛退让。

正文优先呈现主要发现，再写材料支持的解释、阴性结果与适用边界，最后仅在授权时写意义或展望。准确且有依据的原句可以保持不变。

### 4. 语义回读与结构卡口

逐句回读全文并确认：

1. 主要发现未被连续限定语淹没，结论对象、条件和比较基准未漂移。
2. 每个事实或解释能由计划中的记录支持；未把待核实问题写成事实、缺陷或已证实机制。
3. 真实设计边界、阴性结果和限制仍在；未新增样本量、偏倚、外推性或机制方面的疑虑。
4. 语言、范围、字数和文体严格符合逐案要求；正文干净、完整、可继续编辑。

将实际契约字段的值写入 `/app/work/contract_values.json`，再运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_gate.py \
  --case /input/input.json --plan /app/work/claim_plan.json \
  --discussion /app/work/discussion.md \
  --values /app/work/contract_values.json \
  --output /app/output --strict
```

实际案例文件若不是 `input.json`，将 `--case` 指向 `intake.json` 记录的输入内相对 `case_path`。脚本检查提纲覆盖、状态—动作合法性、证据 ID 与逐字摘录、锁定文本、未来建议授权、未决项、常见内部标记、可解析篇幅和契约字段完整性。任何 `unresolved` 都阻止 `complete`。它**不证明摘录与主张之间的语义支持成立**；第 4 步人工语义回读不可省略。若脚本报错，修正计划、正文或契约值后重跑，不得修改报告伪造通过。

## 异常与降级

- 缺研究记录或记录不可读：不补造事实；保留可完成部分，`result.json` 标 `partial` 并列出缺失文件及受影响正文。
- 材料相互冲突：不擅自选择有利数值；在授权范围内如实表述冲突，否则保留未决项并标 `partial`。
- 提纲来源状态缺失：不能凭措辞推断为已证实；只采用能直接追溯至研究记录的内容，其余列入 `unresolved`。
- 字数口径未被脚本识别：按逐案说明人工计算并在契约值中如实填写；混合计数仅是辅助。
- 预算不足：优先保存完整正文与真实部分结果，不为追求 `complete` 删除真实边界。

## 合成最小示例

`examples/synthetic/` 是虚构材料，不是固定案例或真实科研数据。它包含正常计划、非法状态跃迁计划和篡改证据摘录计划。

```bash
python3 scripts/case_intake.py \
  --input examples/synthetic/input \
  --work examples/synthetic/work --output examples/synthetic/output
python3 scripts/evidence_gate.py \
  --case examples/synthetic/input/input.json \
  --plan examples/synthetic/work/claim_plan.json \
  --discussion examples/synthetic/work/discussion.md \
  --values examples/synthetic/work/contract_values.json \
  --output examples/synthetic/output --strict
# 负例应返回退出码 3，并指出待核实问题被错误写成研究限制：
python3 scripts/evidence_gate.py \
  --case examples/synthetic/input/input.json \
  --plan examples/synthetic/work/bad_claim_plan.json \
  --discussion examples/synthetic/work/discussion.md \
  --values examples/synthetic/work/contract_values.json \
  --output examples/synthetic/work/rejected --strict
# 将 --plan 改为 bad_quote_plan.json，也应返回 3，指出 R2 摘录不在原记录中。
```

安装时保留整个目录；从其他工作目录调用时使用 Skill 的安装路径。记录 ID 可来自顶层 `research_records`、`records`、`materials` 及计划中的真实 `record_registry`；提纲 ID 可来自 `outline`、`discussion_outline`、`outline_items`。无 ID 的列表项按顺序映射为 O1、O2…；完全非列表结构使用计划登记回退，并在报告中保留人工来源复核警告。任何回退都不允许编造来源映射。结构与逐字摘录检查不能替代科学语义判断。
