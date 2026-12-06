---
name: constraint-ledger
description: 面向“实验参数优化建议”的上游科研来源证据账本与固定候选精确可行域/成本审计。适用于已有论文或设备材料、明确 parameter_domains、resource_contract 和若干 candidate_plans，需要逐条来源定位并拒绝越界、错算、超预算或约束冲突方案时；不用于纯图形复现、泛化写作或无约束的序贯寻优。
---

# Constraint Ledger：来源证据与候选约束审计

## 1. 目标与边界

将实际 `case.json`、`task.md`、原始 PDF/文本和组织方的受限优化合同，转化为**可复核的规划与算术审计产物**。核心贡献只有两项，且彼此不可冒充：

1. **上游来源可追溯**：逐条 claim 对应原始相对路径、SHA256、页/节/行及精确引文；无支持者保持 `unknown`。
2. **候选包络可重算**：使用 `Decimal` 检查枚举、网格、成本、时间、预算、期限和跨参数约束，不用浮点近似修补候选。

`status="complete"` **仅表示规划/审计产物完整**，不表示科学验证、湿实验安全/伦理批准、真实供应商报价、设备预约、未来响应或实测结果。机器可行不等于科学最优。响应关系没有实际数据时必须写 `unknown`。

### 触发

- 研究目标需要比较给定候选，参数域为有界 range/enum。
- 有可读取的科研材料，以及成本、资源、预约/期限等 prospective contract。
- 用户要求“核对参数是否可行”“逐候选比较并给出修订”“审计成本与依据”。

### 非触发与停止边界

- 纯图像/figure 复现、泛化论文润色、没有事实材料的通用写作。
- 需要真实贝叶斯/序贯优化并消耗新实验轮次的任务；本 Skill 只做固定候选审计加有记录的有限修订。
- 要求执行湿实验、绕过安全审批、虚构数据或将输入 prospective price 声称为真实报价时，不执行；仅保留规划与确认项。

## 2. 依赖与可移植性

- Python **3.9+**，仅标准库；无网络、无第三方 Python 包、无 `eval`。
- PDF 仅调用系统 `pdftotext -layout`。无 PDF 时不需要该程序；缺工具是 `source_inability`，不是“材料不存在”。PDF 命令失败或超时是 `source_extraction_failure`。
- 所有脚本以 `__file__` 定位资源。设 `SKILL_DIR` 为本 Skill 的安装根目录（平台通常安装为 `/skills/weekly-skill`），不要依赖示例文件回答正式案例。
- 默认只读 `/input`，写 `/app/work` 和 `/app/output`；绝不修改 `/input`。显式路径参数可覆盖默认值。

## 3. 正式运行时流程

### 第一步：立即引导并保存诚实部分结果

```sh
python3 "$SKILL_DIR/scripts/ledger.py" bootstrap \
  --input /input --work /app/work --output /app/output
```

即使之后失败，也应已有 `/app/output/result.json`、`sources.json` 和 `evidence_spec.template.json`。引导程序递归发现 UTF-8 文本和 PDF，记录 SHA256、字节数、提取位置、截断阈值及错误；PDF 每份限 45 秒，每来源默认保留前 2,000,000 字节并显式记录截断。可用 `--max-chars`、`--pdf-timeout` 明确调整，不得隐藏截断。

随后由 agent **实际阅读** `case.json`、`task.md`、`sources.json` 及 `/app/work/materials/` 中提取文本。不得按文件名或领域标签补造论文结论。图片没有可定位文本时，记录无法判断或转人工，不编造 OCR。

### 第二步：agent 编写证据规格，而非直接照抄模板

```sh
cp /app/work/evidence_spec.template.json /app/work/evidence_spec.json
# agent 根据实际 case 与原始材料编辑上述 JSON；示例规格不能代替本步骤。
```

必须填写：`hypotheses`、`variables`、`controls`、`parameter_choices`、`response_metrics`、`steps`、`resources`、`time_breakdown`、`risks`、`exceptions`、`expert_confirmations`、`candidate_revisions`、`revised_plan`、`search_strategy`、`stop_criteria`、`uncertainties`。每条响应指标必须包含 `name/unit/method/acceptance`。修订应从实际候选出发，记录参数、成本、天数、理由和 `basis_claim_ids`。

事实性科学命题写入 `scientific_claims`：

```json
{
  "id": "C-01",
  "claim": "只写材料实际支持的命题",
  "status": "supported",
  "evidence": [{"source_path": "paper/main.pdf", "page": 3, "section": "Methods", "line": 12, "quote": "来自提取文本的逐字引文"}]
}
```

- 页码从 1 开始；`line` 是相应页内行号，无页码则为全文行号。引文必须逐字存在。若只要节定位，也仍以精确引文验证内容。
- `hypothesis` 是可检验假设，`unknown` 是缺证据；二者不得伪装成 `supported`。至少一条 `supported` 定位通过才允许 complete，`revised_plan.basis_claim_ids` 只能引用已核验的 supported claim。
- 来源审计不能证明命题为真，只能证明“该定位确实包含所引文字”。解释限度写入不确定性。
- 输入合同中的价格、资源和预约只是 **prospective**。具体 booking 含义若无结构说明，写入确认项，不擅自解释成 lead time 或已预约。

详细结构与约束语法见 `references/evidence-spec.md`。

### 第三步：统一审计并落盘

```sh
python3 "$SKILL_DIR/scripts/ledger.py" verify \
  --input /input --work /app/work --output /app/output \
  --spec /app/work/evidence_spec.json
```

`verify` 会重算所有输入候选以及修订，不寻找一个“看起来最好”的答案来掩盖其他候选。它生成：

- `result.json`：`case_id`、全部动态 `required_fields`、状态、不确定性、来源、修订与变更；
- `revised_plan.json`、`plan.md`：可编辑计划；
- `candidate_assessment`（位于结果内）及 `validation.json`：逐项检查和阻断原因；
- `sources.json`、`evidence_ledger.json`：来源哈希、提取限制及 claim 定位；
- `feasibility.svg`：确定性文本矢量审计图，含候选参数、精确成本/天数和通过/拒绝标记；不是科学效果图。

`output_contract.required_fields` 支持字符串数组、含 `name/field/key` 的对象数组或 map。已知字段由审计器填写；其他字段必须在 `evidence_spec.output_fields` 以同名键显式给出。缺值字段保留为 `{status:"partial", value:null, reason:...}`，整个结果保持 partial，绝不丢键。重复字段只处理一次，顶层始终保留 `_ledger` 诊断。

## 4. 精确审计口径

- `range`：要求有限十进制 `min<=max`、`step>0`，且 `(max-min) % step == 0`。候选必须满足 `min<=value<=max` 与 `(value-min)%step==0`；不枚举爆炸网格，不把 42.5 四舍五入到 40。
- `enum`：按 JSON 类型和值精确比较，避免把 `true` 当作 `1`。
- 成本：逐项 `subtotal == unit_price*quantity`，再比较 `total_cost == Σsubtotal`；匹配到资源时还核对 prospective 单价。未匹配项目标 `unknown`，不能声称核对了合同单价。
- 时间：比较 `est_days<=deadline_days`；若提供 `time_breakdown/time_items`，要求非负 `days` 精确求和等于 `est_days`。
- 合并：有效成本必须 `<=budget_cap`。任一参数、算术、预算、期限或跨参数检查失败即拒绝该候选，但继续审计其余候选。
- 候选身份统一按 `candidate_id`、`id`、`plan_id`、`version` 顺序解析，都无值时用 `candidate-N`；`base_candidate_id` 引用同一解析结果，assessment 仍保留原 `version`。解析后 ID 重复会使相关候选拒绝并产生明确 blocker，不把歧义身份静默授权为修订来源。
- 数值最多 512 位有效数字、指数绝对值最多 512；超限明确拒绝。内部精度按操作数位数扩展，无静默舍入。SVG 仅为视觉缩放，标签保留精确值。

输入候选被拒绝并不必然阻断最终 complete：若实际修订、来源、规划章节和全部动态字段完整，可完成“修订审计”。修订本身任何硬检查失败、来源引用失败或材料未读，则结果 partial。

## 5. 900 秒 / 64 次模型请求策略

以下是预算规划，不是已发生 trace：

| 时段 | 建议动作 | 模型请求上限 |
|---|---|---:|
| 0–120 s | 读合同，bootstrap，核对早期 result 与来源清单 | 4 |
| 120–420 s | 精读最相关原文，建立 claim-level 定位与 unknown 清单 | 20 |
| 420–650 s | 编写 evidence_spec，比较全部候选，运行 verify | 16 |
| 650–800 s | 只针对失败检查修订，保留变更记录 | 12 |
| 800–900 s | 检查动态字段、文件、限制和最终状态 | 6 |

合计最多 58 次，预留 6 次。不要为了润色而推迟首次落盘；遇到无关长文先保留 unknown，不要虚构“已通读”。脚本运行不需要模型请求。

## 6. 失败语义

| 情况 | 退出码 | 结果与分类 |
|---|---:|---|
| 规划/审计完整 | 0 | `complete`；仍非科学验证 |
| 缺 case/task/evidence_spec | 2 | 早期 `partial` 保持有效；`missing_material` |
| JSON 畸形、顶级类型错误或缺 inventory | 3 | `partial/blocked`；`malformed_input` 或 `execution_failure` |
| 候选修订不可行、引文不符、章节/动态字段不全 | 4 | `partial`；`audit_rejected_or_incomplete`，逐项列 blocker |
| 缺 `pdftotext` 导致 PDF 不可读 | 4 | `partial`；`source_inability`，不是没有 PDF |
| PDF 外部命令失败/超时或文本不可读 | 4 | `partial`；`source_extraction_failure` |
| 示例测试断言失败或进程中断 | 1 / 70 | 执行失败，不能改写成 complete |

缺失材料是输入没有提供；无法判断/缺少工具是 `inability/unknown`；命令或读写失败是 `execution_failure`。不得相互替换。无运行时 spec 时，不必也不应生成正式完整答案。

## 7. 最小合成示例与负向测试

在本 Skill 根目录执行：

```sh
sh examples/invoke.sh
# 等价：python3 scripts/run_example.py
```

 runner 真正依次执行 bootstrap 与 verify，并断言：

1. 正向运行退出 0，`S-A` 和修订可行，`S-B` 越界/错账，`S-C` 超预算/期限，两个 supported 引文通过；
2. 独立的临时修改夹具仅以 `version="C1"` 标识首候选，修订以 `C1` 为 base 后退出 0，且 assessment 保留 version；
3. 重复解析 ID 的独立夹具退出 4，相关候选、base 授权与 blockers 均明确拒绝；
4. 将修订总额从 170 改成 171 且破坏引文后，退出 4，两个错误都在 blockers 中；
5. 缺 evidence_spec 时退出 2，早期 partial 和动态字段占位仍存在。

实际生成文本位于 `examples/output/`、`examples/output/negative/`、`examples/output/early-partial/`；`run_report.json` 是实际运行记录。全部输入、来源、输出和 SVG 均标注 **SYNTHETIC**，不是正式案例答案、科学数据或测评结果。

## 8. 完成前自查

- [ ] `result.json` 的 case_id 与输入一致，原始 `required_fields` 一键不缺；未知字段为显式值或显式 partial。
- [ ] 所有原候选和修订均有 domain/subtotal/total/budget/deadline/cross-constraint 检查；未用 float 修复。
- [ ] 每条 supported claim 有核验定位；unknown 未被改写为事实，修订依据指向已核验 claim。
- [ ] 响应指标均有单位、方法、验收口径；没有实测时未给响应胜负或“最优”结论。
- [ ] `sources.json` 显示哈希、路径和截断/错误；没有读取的 PDF 不在证据链中。
- [ ] plan 中假设、变量、对照、步骤、资源、成本/时间、风险、异常、搜索和停止条件完整；专家确认项保留。
- [ ] status、退出码与 blocker 一致；无 blocker 才可写 `complete`，但 `scientific_validation` 必须仍为 `not_performed`。
- [ ] 正式运行没有读取 `examples/evidence_spec.json` 或合成结果；Skill 包无符号链接、二进制或个人绝对路径。
