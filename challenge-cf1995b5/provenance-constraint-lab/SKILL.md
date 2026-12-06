---
name: provenance-constraint-lab
description: >-
  当用户提供 /input/case.json、task.md、科研材料及 resource_contract，要求“生成并修订实验方案”“核验三个 versioned candidate_plans”“检查有限参数域、成本、预算与期限”或“给每项科学/合同依据定位”时使用；先准入逐字材料引文与 case JSON pointer，再编写完整计划并区分精确算术修正和最近有效网格修复。相近但不触发：只做文献综述、训练/分析数据模型、写论文，或要求真实采购预约、安全审批、通用日程图而没有 canonical case 候选审计。
---

# Provenance Constraint Lab

把 canonical 实验规划案例变成**证据可准入、候选可复核、约束冲突不可掩盖**的修订方案。核心不是给候选打“优化分”，而是回答：每项外部可检主张由什么支持、原候选错在哪里、哪些修改只是精确算术、哪些只是有限网格投影、哪些超预算/超期限必须保留并拒绝。

`complete` 只表示计划工件、动态字段、引文/指针、作者决策、Decimal 算术和渲染检查完整；**不表示科学有效性、实测成功、安全/伦理批准、真实报价、资源预约或科学优化**。资源合同始终是 prospective planning information。

## 固定接口与路径

- 安装位置：`/skills/weekly-skill`；脚本：`/skills/weekly-skill/scripts/evidence_plan.py`。
- 默认输入：`/input/case.json`、`/input/task.md`；材料根：`/input`（递归发现，精确排除 case/task）。
- 工作目录：`/app/work`；最终输出：`/app/output`。
- 唯一需要 Agent 编写的工件：`/app/work/plan_spec.json`。
- Python 3 标准库完成读取、验证、审计与 JSON/Markdown；不联网、不执行 `eval`。已有 `pdftotext` 才抽 PDF；已有 matplotlib 才同时生成 SVG 和真实 PNG，否则保留文本 SVG、警告并保持 partial。
- 所有脚本路径由命令显式给出；示例脚本自行定位 bundle，不依赖作者个人路径。

## 端到端调用

### 1. 首先 bootstrap，立即保留诚实 partial

```sh
python3 /skills/weekly-skill/scripts/evidence_plan.py bootstrap
```

它实际读取 case/task 和真实材料，而不是按文件名猜测内容。支持 UTF-8 的 `.txt/.md/.markdown/.csv/.json`；PDF 通过 `pdftotext -layout` 抽取，其他格式、读取失败、工具缺失均记录在 catalog，不得声称已读。

生成：

- `/app/work/source_catalog.json`：稳定 source ID、原始相对路径、sha256、抽取状态、文本路径和哈希；case/task 只登记为输入，明确不是外部科学证据。
- `/app/work/material_text/<SOURCE_ID>.txt`：实际抽取文本。
- `/app/work/plan_spec.template.json`：带全部计划区块和逐候选决策占位的编辑模板。
- `/app/work/bootstrap_audit.json` 与 `/app/output/result.json`：错误、警告、动态 required fields 和早期 partial。

可用覆盖参数保持可移植性：

```sh
python3 /skills/weekly-skill/scripts/evidence_plan.py bootstrap \
  --case /input/case.json --task /input/task.md --materials /input \
  --work /app/work --output /app/output --spec /app/work/plan_spec.json
```

### 2. 阅读真实材料并集中编写完整 spec

```sh
cp /app/work/plan_spec.template.json /app/work/plan_spec.json
```

先读 `source_catalog.json`，再读相关 `material_text`；选择能**逐字支持实际主张**的短引文，不要整篇堆砌。schema 与逐字段要求见 [references/spec_schema.md](references/spec_schema.md)，算法和判读边界见 [references/methods.md](references/methods.md)。

`plan_spec.json` 必须一次写全：

1. `research_goal`、选定参数；可证伪 hypotheses 及明确 falsification。
2. independent/dependent/controlled variables，各自有 `operational_definition/measurement/unit`。
3. controls 与每项排除的 confounders；不能只有笼统“设置对照”。
4. steps 绑定已声明资源、参数、记录、Decimal `duration_days` 和 `cost_items(unit_price,quantity,subtotal)`；`total_cost/est_days` 必须等于步骤精确合计。这里的时间模型是串行规划求和，不是预约日历。
5. equipment_materials 的真实规格、contract resource ID（如适用）及 replaceability；未知型号、量程、库存和替代性不得补造。
6. acceptance_criteria，及 risks 的 `observable_trigger/stop_condition/revision`。
7. `sources/uncertainty/change_log/confirmation_items` 和逐候选 `candidate_revision_decisions`；sources 按 external_material、case_contract_only、explicit_assumption 分组，每个证据 ID 恰好登记一次。

### 3. 三类证据准入，缺一不可混用

在 `spec.evidence` 中分别登记：

- `material_quotes`：`id/source_id/claim/quote`。编译器对原始材料和引文都做 Unicode 空白归一化（连续空白变一个空格、去首尾），再做逐字子串匹配；记录所有 normalized/raw offsets、起止行和 form-feed 页定位。改写、翻译后冒充原文、错误 source ID、材料变更均失败。
- `case_pointers`：`id/pointer/expected/claim`。指针按 RFC 6901 的 `~0/~1` 和数组索引解析，解析值必须与 expected 做类型严格相等；它支持合同、候选和任务事实，**不自动成为外部科学证据**。
- `assumptions`：`id/statement/rationale/confirmation_item`。凡材料与 case 不支持的科学内容、程序细节、工时分配、性能阈值等，必须显式列入，并指向真实确认项；不能用假设冒充已验证事实。

每个 research goal、hypothesis、variable、control、confounder、step、resource、acceptance criterion、risk 和 candidate decision 都必须有非空 `evidence: [...]`，引用上述已准入 ID。不要只给整节一个总引用。编译器还拒绝未替换的 `REPLACE_/TODO/WRITE_HERE` 等占位符。

### 4. 编译并检查所有工件

```sh
python3 /skills/weekly-skill/scripts/evidence_plan.py compile \
  --spec /app/work/plan_spec.json
```

compile 仍可用 `--case/--task/--materials/--work/--output` 覆盖默认路径。正常或验证失败均尽量写出：

- `plan.json`、`plan.md`：完整修订科学计划与候选决策。
- `evidence_matrix.json`、`evidence_matrix.md`：每条证据、实际 locator/offset、准入状态和每个计划节点的绑定。
- `candidate_audit.json`：逐候选原值、精确重算、case pointer、单位、错误、算术修正、最近网格建议和未解决冲突。
- `validation.json`：机器检查、错误和警告。
- `candidate_evidence_comparison.svg` 和真实 `candidate_evidence_comparison.png`：候选成本/天数及证据准入数量；数量不是质量分。
- `result.json`：`case_id` 和 `output_contract.required_fields` 的**全部字段**，含 status/sources/uncertainty/change_log/confirmation_items。

常见 required fields 会映射到实质工件；未知字段写成显式 `{"partial": true, ...}`，不能编造，也会使最终 status=partial。验证错误返回非零且 status=partial；仅看退出码不够，必须读 `result.json.status` 和 `validation.json.errors`。matplotlib 缺失可返回 0，但因缺真实 PNG 而保持 partial 和 warning。

### 5. 候选修订必须遵守的界线

- **精确算术修正**：只改错误的 `subtotal` 与 `total_cost`，公式分别为 `unit_price × quantity` 和修正后条目之和；不得顺手改单价或数量。
- **最近有效网格修复**：仅对 range 使用 `min+n×step` 的有限网格，精确有理数网格/索引与 Decimal 系数距离不受 40 位上下文舍入影响；等距选较小数值并保留原单位。越界会投影到最近边界网格。enum 不计算字符串“最近值”，只有唯一允许值时才给确定建议。
- 网格修复是 `proposal_only`、`scientific_optimization_claimed=false`，不证明科学等效或优越性。
- `over_budget/over_deadline` 始终进入 issues 和机械修复后的 remaining blocking codes；该候选必须 `reject`，或退回人工重订资源。不得通过降低申报价、改单价/数量、缩短申报天数或隐藏错误来制造可行。
- 单个候选 malformed 会隔离诊断，其他候选继续审计； malformed 候选必须 reject，最终可保持 partial。

完整动作兼容矩阵和结果字段说明见 [references/methods.md](references/methods.md)。

## 适用边界与失败处理

| 情况 | 必须行为 |
|---|---|
| case/task 缺失、JSON 无效、bootstrap 后输入变化 | blocked 或 partial，非零；修复真实输入，不伪造任务 |
| PDF 工具缺失、扫描/格式不可读、未知扩展 | catalog 记录 unavailable/unread/unsupported；不得引用未读内容 |
| 引文非逐字、指针不存在、expected 不符 | compile 非零、partial；修正引用而非放宽匹配 |
| 无材料支持的主张 | 添加显式 assumption 和确认项，或删除主张 |
| 修订计划本身超预算/期限、参数越域、算术不符 | 非零、partial；显式改计划，不能隐藏冲突 |
| 原候选有缺陷 | 保留原审计；用兼容 revision action，不把原始 issue count 清零 |
| 安全、伦理、SOP、设备可用性未知 | 保持 confirmation item 和 uncertainty；不得把 complete 解释为批准 |
| 900 秒/64 请求预算紧张 | 前 10% 内 bootstrap，集中编写 spec，尽早 compile；保留最后有效 partial 和错误，不为“完整”伪造内容 |

## 可复核的合成示例

```sh
/skills/weekly-skill/examples/run_example.sh
```

这是 **SMALL SYNTHETIC EXAMPLE**，不是正式案例或 benchmark。它包含五个真实执行的合成材料引文验证、三个版本候选、C1 算术错误、C2 等距网格平局、C3 越域/超预算/超期限，以及坏引文、坏指针、单候选损坏和未知动态字段负向测试。实际命令与结果见 [examples/example_run.md](examples/example_run.md)，保留的 `examples/output` 仅为文本/SVG 示意输出。
