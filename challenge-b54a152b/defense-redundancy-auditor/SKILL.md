---
name: defense-redundancy-auditor
description: 起草或修订科学论文 Discussion、需要预防无依据退让和重复防御性表述时使用；以逐句候选筛查、材料证据裁定和修订后复审区分真实设计边界、阴性结果、准确校准、待核实问题、未来建议与冗余设防，不按否定词数量自动删句。适用于要求保留科学边界、完整可编辑正文及动态 output_contract 的任务；不用于纯排版、无材料自由写作或自动事实判定。
---

# Defense Redundancy Auditor

本 Skill 的重心是成稿后的来源化审校。防御性措辞只是待审候选，不是错误；只有对照材料后才能决定保留、合并、改写或删除。准确稿可以原样通过，必要科学限定不会因含有“然而”“可能”“限制”而被判多余。

## 运行契约与输入

- 只读 `/input` 内实际案例与研究材料，不联网补充证据。先读真实 `input.json`/`case.json` 和逐案说明，确认语言、文体、篇幅、范围、锁定文本、展望授权及 `output_contract`。
- 中间稿、首轮筛查和裁定写入 `/app/work`；最终正文、审校记录和 `result.json` 写入 `/app/output`。
- 开始长任务时先写 `status: "partial"` 的 `/app/output/result.json`，包含真实 `case_id` 和实际契约全部字段。最终脚本根据真实错误与契约值更新状态；未解决问题不能标 `complete`。
- 最终 Discussion 是干净正文，不在其后附审校表、来源表、自评或内部标记。单独机器结果不替代正文。
- 脚本仅需 Python 3 标准库，无网络、模型或凭据依赖。

## 完整工作流

### 1. 先形成忠实初稿

依据实际研究记录和提纲来源状态写一版完整 `draft_v0.md`，遵守文体与范围。保留主要发现、设计边界、阴性结果、真实限制和指定文本；此阶段不通过堆砌“可能/然而/局限”制造表面严谨。若提纲仅提出待核实疑问，不将其写成已发生偏倚或缺陷。

### 2. 生成候选，而非自动改稿

```bash
python3 /skills/weekly-skill/scripts/defense_audit.py \
  --case /input/input.json --draft /app/work/draft_v0.md \
  --values /app/work/contract_values.json \
  --output /app/work/first_pass
```

不加 `--strict`，将首轮结果作为工作清单。脚本按中英文线索定位模态退让、限制标签、未测量因素、转折、谨慎套话和未来建议，并赋予当前稿内稳定的句子 ID。线索漏检和误检都可能存在，必须同时通读全文。

### 3. 逐句作出材料裁定

按 `references/review-protocol.md` 为每个候选句写 `resolutions.json`。裁定必须记录 `class`；科学保留句还须有 `evidence` 与 `rationale`，未来建议须有 `authorized: true`，锁定/忠实文本须说明保留理由。

- `supported_boundary`、`negative_result`、`accurate_calibration`：材料支持就保留，不为提高语气强度而删除。
- `future_recommendation`：只有逐案范围授权才保留；它不能转化为当前研究缺陷。
- `faithful_or_locked`：忠实翻译、指定保留或授权外文本原样保留。
- `redundant_defense`、`unsupported_limitation`、`unverified_as_defect`、`overclaim`：在下一稿中修订；只删除无依据部分，不顺带删掉同句中的真实发现或边界。
- 相同根因、相同结论范围的多个限定可合并；不同终点、不同设计条件和不同外推对象不能用一次合并抹平。

对没有命中线索的句子也检查事实、因果、比较方向和外推力度。脚本不会发现所有过强主张。

### 4. 修订并复审最终稿

保存干净的 `/app/work/discussion.md`。由于句子 ID 按当前稿顺序生成，修订后重新筛查并针对最终 ID 写最终裁定，不能沿用旧 ID 猜测对应关系。

```bash
python3 /skills/weekly-skill/scripts/defense_audit.py \
  --case /input/input.json --draft /app/work/discussion.md \
  --resolutions /app/work/final_resolutions.json \
  --values /app/work/contract_values.json \
  --output /app/output --strict
```

`contract_values.json` 是实际契约字段到真实值的映射，不沿用示例字段。脚本保留所有字段，并检查候选是否全部裁定、被判定问题是否仍留在最终稿、科学保留是否给出证据与理由、展望是否获授权。所有错误修复后重跑；不得编辑报告或结果来冒充通过。

### 5. 最终语义与交付检查

通读 `discussion.md`：主要发现应直接可见；真实边界与阴性结果完整；待核实问题未成为事实或缺陷；无材料依据的笼统退让已移除；语言、篇幅、段落和文体符合要求。检查 `defense_audit.md` 和 `result.json` 与实际稿件一致。脚本通过不等于科学语义已被自动证明。

## 异常处理

- 材料缺失或无法支持必要裁定：保留诚实 `partial`，列出受影响句子和缺失记录，不虚构证据。
- 来源状态不清：不凭“可能”字样判定其科学地位；回查原始研究记录，仍不能解决就列为未决。
- 同一限定既有真实部分又有新增疑虑：拆出真实事实，删除或改写新增疑虑，避免整句删除。
- 字数或风格检查超出脚本能力：按逐案要求人工核算并在契约值中如实报告。
- 时间不足：交付最新完整正文和部分状态结果，不以未审校稿件冒充 `complete`。

## 可运行合成示例

`examples/synthetic/` 使用完全虚构的酶反应记录，不是真实科研数据或固定案例答案。

```bash
# 初稿含无依据湿度偏倚和样本量疑虑；此命令返回 3，用于验证失败卡口。
python3 scripts/defense_audit.py \
  --case examples/synthetic/input/input.json \
  --draft examples/synthetic/work/draft_v0.md \
  --values examples/synthetic/work/contract_values.json \
  --output examples/synthetic/work/rejected --strict

# 最终稿保留真实温度边界、阴性结果与授权展望；应通过。
python3 scripts/defense_audit.py \
  --case examples/synthetic/input/input.json \
  --draft examples/synthetic/work/discussion.md \
  --resolutions examples/synthetic/work/final_resolutions.json \
  --values examples/synthetic/work/contract_values.json \
  --output examples/synthetic/output --strict
```

安装与复用时保留全部文件。已知限制：线索表不是语言完备集；候选识别、重复根因提示和结构检查均不替代人工语义判断。无候选句也不等于无科学错误。
