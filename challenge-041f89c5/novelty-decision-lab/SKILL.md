---
name: novelty-decision-lab
description: 将科研选题陈述转成可反证决策的创新边界与可行性压力测试技能。当 /input 提供 case.json、task.md、论文和明确提案，要求研究问题定义、最近邻比较、创新点识别、研究空白或有条件可行性判断，并向 /app/output 写 result.json 时使用；其特色是逐最近邻比较方法/数据/场景/评价/结论五维关系，识别把场景迁移误称为方法创新，并用数据、算力、设备、时间与人员约束触发 go、conditional 或 no-go 决策门。不适用于无具体提案的泛领域趋势写作，也不把有限文献内差异声称为全球首创。
---

# Novelty Decision Lab

把“有什么新意、能否推进”改写为一组可能失败的命题。重点不在给创新打分，而在指出哪个最近邻已经覆盖所述增量、哪个前提尚未验证，以及什么结果应使项目修改或停止。

## 输入、输出与预算

1. 读取实际 `/input/task.md`、`/input/case.json`、材料和可用资源说明。`case_id` 与 `output_contract` 以当前 JSON 为准；论文内容必须读实际文件，不从标签推断。
2. 中间稿、提取文本和决策模型放 `/app/work`；最终结果放 `/app/output`。尽早写 `/app/output/result.json`，保留契约全部原始字段及 `case_id`、`status`、`sources`、`uncertainty`、`change_records`。终态为 `success`、`partial` 或 `failed`，部分完成必须列限制。
3. 在 64 次模型请求和 900 秒预算内，优先保存问题模型、最近邻比较、约束门和契约完整的结果，再补叙述。不用虚构评分、检索命中或运行状态。
4. 脚本仅依赖 Python 3 标准库。安装后路径为 `/skills/weekly-skill`，示例可用相对路径运行。

## 决策流程

### 1. 建立可证伪问题

把研究对象、干预/关键变量、比较基线、结局指标和可证伪测试写进 `question`。可证伪测试必须规定观察到什么会否定预期，不能只写“验证性能”。若字段不足，优先要求澄清；无法澄清则保留并标记问题模型不完整。

### 2. 固定检索与可比范围

记录实际检索源、完整检索式、时间窗、语言、纳排标准和停止条件。选择最近邻的依据是共享任务、机制、数据、评价或结论，而非标题相似。分别记录无法比较的维度。所有“未见”都附加给定来源、查询和日期边界。

### 3. 拆解创新并逐最近邻施压

在 `/app/work/decision.json` 中为每条 `novelty_claims[]` 写：

- `claimed_type`：`method`、`data`、`context`、`evaluation`、`conclusion` 或 `combination`；
- 一项明确的 `discriminating_test` 与 `falsification_condition`；
- 一个或多个 `nearest_works[]`，每项给真实材料定位 `evidence_refs`，并对 `method`、`data`、`context`、`evaluation`、`conclusion` 五维标 `same`、`different` 或 `unknown`。

关系必须来自逐条阅读，不可为了让项目显得新颖而填 `different`。若提案声称方法创新，但最近邻 `method=same` 且仅 `context=different`，脚本将其归为场景迁移；五维全同则在本输入范围内覆盖；关键维度未知则不强行判新或判旧。模式与决策口径见 `references/novelty-rules.md`。

### 4. 给资源前提设置否决门

逐项登记数据、算力、设备、时间、人员和其他必要条件：

- `supported`：当前材料直接支持可用性，须有 `evidence_refs`；
- `assumed`：尚未验证，须有最小 `validation_test` 与 `stop_condition`；
- `unknown`：无法判断，同样须给验证和停止条件；
- `violated`：已知要求不满足，写明影响与替代路径。

`critical=true` 表示该条件失败足以否决当前设计。脚本不因多数条件满足而平均掉一个关键失败。完整字段见 `references/decision-schema.md`。

运行：

```bash
python3 /skills/weekly-skill/scripts/decision_gate.py assess \
  --model /app/work/decision.json --out /app/output/decision_audit
```

检查 `assessment.json` 和 `assessment.md`：逐最近邻结论、创新类型纠偏、关键假设、验证顺序和最终门。全部创新被覆盖时门为 `revise_novelty_claims`，创新依据未决时为 `novelty_unresolved`。`no_go_as_designed` 不是永久否定选题，而是要求修改设计或补足条件；`go_within_stated_scope` 只表示仍有范围内残余差异且已知关键前提均获支持，不代表全球新颖或实验必然成功。

### 5. 综合交付

`result.json` 的主结论必须同时含：

1. 可检验问题及其否定条件；
2. 最近邻比较表和不可直接比较的原因；
3. 每条创新的范围内覆盖/残余差异/未决结论，及必要的类型纠偏；
4. 数据、算力、设备、时间、人员的前提表、最小验证和停止条件；
5. 冲突证据、检索边界、偏倚和研究空白。

保存 `decision.json`、`decision_audit/assessment.json/.md`、`search_protocol.md`，并写清来源定位与不确定项。使用脚本检查动态契约：

```bash
python3 /skills/weekly-skill/scripts/decision_gate.py verify-result \
  --case /input/case.json --result /app/output/result.json \
  --report /app/output/result_check.json
```

若 decision audit 退出非零，先修结构，不能将结果标为成功。若存在未验证关键假设或冲突，保留 `partial` 或在结果中明确条件，不能因 JSON 校验通过提升结论强度。

## 异常与边界

| 情况 | 处置 |
|---|---|
| 提案表述含糊 | 返回待澄清字段和最保守的可检验版本，决策标为需修正 |
| 找不到相近工作 | `nearest_works` 留空，交付检索日志和范围内未决结论；门为 `novelty_unresolved`，不宣布首创 |
| 五维信息不全 | 用 `unknown`，登记需要补读的原文，不自动等同于 `different` |
| 证据相互冲突 | 在 `conflicts` 保留双方定位、适用范围和处置；未解决冲突限制决策 |
| 关键资源被违反 | 输出 `no_go_as_designed`、修改条件和可行替代，不用平均分抵消 |
| 工具或权限失败 | 保存已完成的独立部分，结果 `partial/failed` 并列出受影响范围 |
| 时间不足 | 优先完整保存关键约束和最近邻表，省略非必要长文，不伪造完成态 |

## 合成最小示例

`examples/` 使用完全虚构的提案、来源和约束。`bash examples/run_example.sh` 真实运行普通条件决策、关键条件违反后的 no-go、非法关系拒绝和动态输出契约检查。详见 `examples/minimal_example.md`；这些结果不是平台正式案例结果或基准得分。
