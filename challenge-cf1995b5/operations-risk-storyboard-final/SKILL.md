---
name: operations-risk-storyboard
description: 当用户要求“把实验方案排成设备和人员不冲突的时间表”“比较停机前后何时做哪一步”“给出相对分钟 run sheet、预约日历和基线/扰动甘特图”时触发；把已有科研方案细化为带依赖交接、资源可用窗、精确增量成本和截止期检查的确定性 DAG 排期。邻近但不触发：仅做状态机/故障决策分支仿真、报价溯源或候选表格修复、真实设备预约、无具体任务的通用实验设计。
---

# Operations Risk Storyboard

把**已读到实际输入的科研方案**变成可执行、可复核的相对时间运行表。核心新增能力是：确定性 DAG 资源约束排期、设备/操作员互斥、可用窗与预约槽、依赖交接、逐步精确成本、停机/固定延迟 what-if，以及双面板甘特图。它不是状态图、决策分支仿真、报价修复器或真实预约系统。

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
2. **作者化而非照抄模板**：根据原 case、task、材料抽取文本和 `resource_contract` 填写 spec。完整科学要素包括可证伪假设、操作变量、绑定混杂因素的对照、步骤/资源/参数、精确成本/时长、判读标准、可观测风险触发/停止/ contingency，以及 uncertainty/change_log/confirmation_items。每个 task 必须写有序、可照做的 `procedure`（非空字符串或动作字符串列表），不能只用任务名代替操作。`selected_parameters` 必须覆盖全部 canonical 域；`candidate_selection` 只能填真实存在且当前审计为 `pass` 的候选，否则留空并在 uncertainty 说明。保留 bootstrap 的来源路径、状态和 SHA-256。按 `references/runbook_schema.md` 填写 DAG。
3. **编译**：

```bash
python3 "$SKILL_DIR/scripts/compile_runbook.py" \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/schedule_spec.json \
  --work /app/work --output /app/output
```

4. **复核结果**：读 `validation.json`、`schedule.json` 和 `result.json`。Compile 每次都按当前 case 重算候选审计，并核对来源清单与当前文件哈希；旧 result 不会提供候选结论。检查 unscheduled、冲突、deadline/budget、动态 required_fields 的 partial 映射、来源和确认项；查看 `comparison.svg` 与真实 `comparison.png`。`runbook.md` 的 Optimization review 只从现有候选、约束、瓶颈、what-if、风险和确认项生成有限建议；不得绕过 canonical 域、对照、资源来源或安全边界。只有 artifact 完整时才可为 `complete`；其含义仅限计划/排期产物完整。

本地/示例覆盖参数：`--case examples/case.json --task examples/task.md --materials examples/materials --spec examples/runbook.json --work WORK --output OUT --spec-out WORK/schedule_spec.json`。脚本使用 Skill 相对导入，不依赖作者机器路径。

## 输入契约

- `/input/case.json`：`case_id`、`output_contract.required_fields`、三个 canonical candidates、`parameter_domains`、`resource_contract`、deadline/budget 等。常见包装层可识别，但找不到的事实保持 unknown。
- `/input/task.md` 与实际材料：文本直接读取；PDF 在存在 `pdftotext` 时以 `-layout` 抽取，否则明确记录“仅哈希、未读取正文”。其他不支持格式也明确降级，绝不按文件名臆测。
- Agent 编写的 runbook JSON：完整科学部分、任务 DAG、资源 provenance、可选 disruptions。字段和示例见 `references/runbook_schema.md`。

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
- `runbook.md` 另含 Optimization review：候选依据、预算/期限余量、近似瓶颈、what-if 影响及有限风险/确认建议；不新增独立优化器或报告文件。
- `schedule.json`：baseline、每个独立 scenario、逐任务起止/资源/成本、unscheduled、比较、依赖关键路径与近似说明。
- `booking_sheet.md`：按资源分组的“谁在何时使用哪台设备”、可用窗、预约槽和依赖交接；仍非真实预约。
- `validation.json`：科学完整性、DAG/资源错误、互斥、deadline/budget、输出字段检查。
- `comparison.svg`、`comparison.png`：同一相对时间轴的 baseline/disruption 双面板甘特图。SVG 保留 Unicode；纯 stdlib PNG 的内置位图字体只支持 ASCII，非 ASCII id 在 PNG 中退化为 `?`，完整文字仍在 SVG/JSON。
- `result.json`：`case_id` 和每个动态 `output_contract.required_fields`；已知字段映射产物或科学内容，未知映射为显式 `{status: partial, value: null, reason}`，另有 sources/uncertainty/change_log/confirmation_items。

`complete` = 计划与排期 artifact 完整；`partial` = 有可交付物但 deadline/budget 等约束未满足；`blocked` = 科学要素/DAG/资源错误导致无法安全排期。未知 organizer 自定义字段本身不伪造值，仍在该字段显式标记 partial；它不单独改变整体 artifact 状态。编译进程在 blocked 时返回 2，否则返回 0；调用者必须同时读 validation，不能只看退出码。

## 最小合成示例与自查

```bash
cd /skills/weekly-skill
PYTHONDONTWRITEBYTECODE=1 bash examples/run_example.sh
```

示例有 3 个明确合成的候选、9 个任务、并行分支、共享设备/人员、影响排期的设备可用窗和停机扰动。脚本真实运行 bootstrap+compile，断言精确起止/成本、无资源重叠、动态字段与状态，另测固定任务延迟，并运行未知依赖、成环、无可行槽、未知资源负例。`examples/example_run.md` 记录实际结果和限制；合成数据不是科研结论或比较分数。
