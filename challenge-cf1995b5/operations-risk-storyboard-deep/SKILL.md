---
name: operations-risk-storyboard
description: 当用户要求“把实验方案排成设备和人员不冲突的时间表”“比较停机前后何时做哪一步”“给出相对分钟 run sheet、预约日历和基线/扰动甘特图”，或要求补强参数依据、证据回链、耗材库存、风险责任人与优化建议时触发；把已有科研方案细化为带依赖交接、资源可用窗、精确增量成本、参数决策、证据账本和确定性优化探针的可执行 DAG runbook。邻近但不触发：仅做状态机/故障决策分支仿真、报价溯源或候选表格修复、真实设备预约、无具体任务的通用实验设计。
---

# Operations Risk Storyboard

把**已读到实际输入的科研方案**变成可执行、可复核的相对时间运行表。核心新增能力是：确定性 DAG 资源约束排期、设备/操作员互斥、可用窗与预约槽、依赖交接、逐步精确成本、停机/固定延迟 what-if、双面板甘特图，以及参数决策账本、逐字证据回链、耗材库存审计、执行检查清单和带假设性探针的优化报告。它不是状态图、决策分支仿真、报价修复器或真实预约系统。

## 何时使用与边界

适用于已有三个候选方案、资源/价格/预约合同和科研材料，需要比较或细化成 run sheet 的任务。所有时间都是相对计划分钟；`est_days` 只与 `deadline_days` 做日历日审计，**绝不换算成某一步的分钟数**。排期结果是前瞻计划，不是实测性能、真实资源预留、科学有效性证明、安全或伦理批准。

缺少资源型号、价格或日历时，保留 `proposed`/`unknown` 并加入确认项；不得编造。资源无法容纳任务、依赖未知/成环、任务未排入时必须报错，不能静默省略。

## 标准运行流程（平台）

安装后 Skill 位于 `/skills/weekly-skill`。所有命令均可显式覆盖路径；不要假设材料的内容或格式。

```bash
export SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/bootstrap.py" \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

1. **先读早产出**：检查 `/app/output/result.json`、`candidate_assessment.json` 和 `/app/work/material_sources.json`；再读 `/app/work/schedule_spec.json`。Bootstrap 实际读取 case/task/materials，以 canonical `version`、range `min/max/step`、enum `values` 审计三个候选，并核对精确成本、`resource_contract.budget_cap/deadline_days`，立即保存 partial 结果。输入缺失或不可读时尽量写出 `blocked` 的 result.json，而不是只留下 traceback。
2. **作者化而非照抄模板**：根据原 case、task、材料抽取文本和 `resource_contract` 填写 spec。完整科学要素包括可证伪假设、操作变量、绑定混杂因素的对照、步骤/资源/参数、精确成本/时长、判读标准、可观测风险触发/停止/contingency，以及 uncertainty/change_log/confirmation_items。`selected_parameters` 必须覆盖全部 canonical 域；每个参数还要写 `parameter_decisions`（单位、依据类型、理由、备选值、权衡、失败模式、确认状态、证据引用）。保留 bootstrap 的来源路径、状态和 SHA-256。按 `references/runbook_schema.md` 与 `references/quality_and_optimization.md` 填写 DAG、证据账本和库存。
3. **编译**：

```bash
python3 "$SKILL_DIR/scripts/compile_runbook.py" \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/schedule_spec.json \
  --work /app/work --output /app/output
```

4. **复核结果**：读 `validation.json`、`quality_report.json`、`optimization_report.json`、`schedule.json` 和 `result.json`。Compile 每次都按当前 case 重算候选审计，并核对来源清单与当前文件哈希；旧 result 不会提供候选结论。检查 unscheduled、冲突、deadline/budget、库存短缺、动态 required_fields 的 partial 映射、来源和确认项；查看 `comparison.svg` 与真实 `comparison.png`。只有 artifact 完整时才可为 `complete`；其含义仅限计划/排期产物完整。

本地/示例覆盖参数：`--case examples/case.json --task examples/task.md --materials examples/materials --spec examples/runbook.json --work WORK --output OUT --spec-out WORK/schedule_spec.json`。脚本使用 Skill 相对导入，不依赖作者机器路径。

## 输入契约

- `/input/case.json`：`case_id`、`output_contract.required_fields`、三个 canonical candidates、`parameter_domains`、`resource_contract`、deadline/budget 等。常见包装层可识别，但找不到的事实保持 unknown。
- `/input/task.md` 与实际材料：文本直接读取；PDF 在存在 `pdftotext` 时以 `-layout` 抽取，否则明确记录“仅哈希、未读取正文”。其他不支持格式也明确降级，绝不按文件名臆测。
- Agent 编写的 runbook JSON：完整科学部分、任务 DAG、资源 provenance、可选 disruptions。字段和示例见 `references/runbook_schema.md`。

## 深度质量门槛

1. **可执行任务**：每个任务必须有 `owner_role`、`duration_basis`、非空 `preconditions`、有序 `procedure`、`safety_controls`、`postconditions` 和 `evidence_refs`。只写“准备—检测—分析”会被阻止。
2. **参数依据**：`parameter_decisions` 必须与 canonical 参数域一一对应，说明为什么选该值、考虑过什么备选、牺牲了什么、什么情况下失败，以及是否需要专家确认。域内合法不等于科学最优。
3. **证据回链**：`evidence` 中每条记录包含真实 `source_path`、当前 SHA-256、`locator`、逐字 `quote`、`claim_refs` 和限制。JSON 材料用 RFC 6901 pointer；文本/PDF 抽取文本用 1-based 行号。 claim 的 `evidence_refs` 与证据的 `claim_refs` 必须双向一致，引文必须是源字节切片中的精确子串。
4. **资源与库存**：资源要写 `criticality`、`substitute_ids`、必要的 `qualification_required`；耗材用 `inventory` 声明现有量、单位、补货点、提前期和确认状态，任务用 `consumptions` 声明精确消耗。库存不足会 blocked，不能用“应该有”掩盖。
5. **风险责任**：风险必须有 owner、检测阶段、严重度、恢复时长和升级路径；停止规则必须可观察、可执行。
6. **优化建议**：`optimization_report.json` 给出 deadline/budget 余量、资源瓶颈、参数权衡、风险动作和确定性的 hypothetical probes。探针只改变副本，不自动改基线，也不声称全局最优或科学有效。

详细字段、正反例与复核顺序见 `references/quality_and_optimization.md`。

## 排期语义（必须一致）

- Kahn 字典序拓扑排序；未知依赖、重复 id、成环均为错误。按该优先级用 serial schedule generation：每个任务放到当前最早的连续可行区间；不声称全局最优。
- 同一设备、操作员或额外 resource id 的占用区间不得重叠。后继最早释放时间为所有前驱 `end + handoff_minutes` 的最大值。
- `working` 任务必须同时落入全局工作窗（若给出）以及每个资源的 availability/booking 窗；`elapsed` 任务开始后连续计时，可跨全局工作窗，但仍受所占用资源的可用窗、预约槽和互斥约束。
- 空 availability/booking 表示未施加排期限制，不代表现实中已确认 24/7 可用。区间端点为 `[start_minute, end_minute)`，不允许跨空隙执行任务。
- 扰动从原始 spec **独立重排**：resource unavailable 从可排区间扣除，fixed task delay 只推迟该任务释放时间，不偷改 duration。不是实测结果。
- `deadline_minutes = deadline_days * 1440`；成本、预算/期限和场景成本差采用精确有理数运算并转回有限 Decimal，不受 40 位上下文舍入影响。货币两位小数只用于展示。canonical 合同上限不可被 authored planning 放宽，较严值优先且放宽冲突会 blocked。
- 给出 dependency-only critical path；资源限制下的 backtracked chain 明确标为近似，不冒充真实 resource critical path。

更多区间细节见 `references/scheduling_semantics.md`，候选审计边界见 `references/candidate_audit.md`。

## 输出

`/app/output` 中保存：

- `plan.json`、`runbook.md`：完整科学方案、参数、记录、交接、风险与来源。
- `schedule.json`：baseline、每个独立 scenario、逐任务起止/资源/成本、unscheduled、比较、依赖关键路径与近似说明。
- `booking_sheet.md`：按资源分组的“谁在何时使用哪台设备”、可用窗、预约槽和依赖交接；仍非真实预约。
- `validation.json`：科学完整性、DAG/资源错误、互斥、deadline/budget、输出字段检查。
- `quality_report.json`：参数决策覆盖率、任务可执行字段、证据引文/双向回链检查。
- `parameter_decisions.json`、`evidence_ledger.json`：便于独立复核的参数依据与证据账本。
- `execution_checklist.md`：按任务展开的前置条件、有序操作、安全控制、后置条件和记录清单。
- `optimization_report.json`、`optimization.md`：约束余量、瓶颈、风险动作、参数权衡和假设性优化探针。
- `comparison.svg`、`comparison.png`：同一相对时间轴的 baseline/disruption 双面板甘特图。SVG 保留 Unicode；纯 stdlib PNG 的内置位图字体只支持 ASCII，非 ASCII id 在 PNG 中退化为 `?`，完整文字仍在 SVG/JSON。
- `result.json`：`case_id` 和每个动态 `output_contract.required_fields`；已知字段映射产物或科学内容，未知映射为显式 `{status: partial, value: null, reason}`，另有 sources/uncertainty/change_log/confirmation_items。

`complete` = 计划与排程 artifact 完整且深度质量门槛通过；`partial` = 有可交付物但 deadline/budget 等约束未满足；`blocked` = 科学要素、证据、任务可执行性、DAG、资源或库存错误导致无法安全排期。未知 organizer 自定义字段本身不伪造值，仍在该字段显式标记 partial；它不单独改变整体 artifact 状态。编译进程在 blocked 时返回 2，否则返回 0；调用者必须同时读 validation，不能只看退出码。输出不写 wall-clock 时间，便于相同输入逐字节复现。

## 最小合成示例与自查

```bash
cd /skills/weekly-skill
PYTHONDONTWRITEBYTECODE=1 bash examples/run_example.sh
```

示例有 3 个明确合成的候选、9 个任务、并行分支、共享设备/人员、影响排期的设备可用窗和停机扰动，另有 8 条逐字证据、23 个双向回链 claim、3 个参数决策和 1 个耗材库存项。脚本真实运行 bootstrap+compile，断言精确起止/成本、无资源重叠、动态字段与状态，另测固定任务延迟，并运行未知依赖、成环、无可行槽、未知资源负例。`examples/example_run.md` 记录实际结果和限制；合成数据不是科研结论或比较分数。
