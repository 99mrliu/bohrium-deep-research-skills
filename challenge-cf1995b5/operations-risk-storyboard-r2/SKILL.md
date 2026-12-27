---
name: operations-risk-storyboard-r2
description: 当用户要求“生成、比较或修正实验方案”“把研究目标落成可执行步骤”“检查设备、耗材、预算、工期与风险”“给出有限修改建议”时触发。先审计实际输入与候选方案，再做高置信度、可确认的最小修正；资源足够且步骤明确时才排期。不触发：纯文献综述、与实验方案无关的数据分析、真实设备预约、安全或伦理审批。
---

# Executable Plan Review and Risk Storyboard

 把**实际读到的科研目标、材料和资源合同**变成一份可执行、可复核的实验方案。重点不是多写报告，而是让实验人员知道：每一步做什么、用什么、花多久、怎样判读、失败后停在哪里、哪些事实仍待确认。

## 工作原则

 1. **先事实，后方案**：读取 `/input/case.json`、`/input/task.md` 和实际材料；不得从文件名、领域标签或候选摘要补造内容。
 2. **先审计，后选择**：核对三个候选的 canonical version、参数域、精确成本、预算和工期。候选选择必须指向实际存在且审计通过的版本；不能把失败候选静默修补成“通过”。
 3. **先可执行，后排期**：每个任务写具体 `procedure`，不能只有步骤名。缺少资源、证据或判读标准时保留 `unknown` 和确认项，不编造型号、价格、库存、日历或科学结论。
 4. **做减法**：优先修正最影响执行的缺口，最多给五条 `revision_actions`。每条必须有问题定位、具体动作、预期作用、确认人和 `proposed` 状态；不得输出泛泛的“优化实验”。
 5. **风险可观察**：触发条件、停止规则和替代路径必须能执行；未经资源负责人、实验负责人、安全或伦理审查确认的建议不是批准意见。
 6. **保持可复核**：来源路径、状态和 SHA-256 随方案保留；相同输入与 spec 重复运行必须得到相同产物。

## 平台运行流程

 安装后 Skill 位于 `/skills/weekly-skill`：

 ```bash
 export SKILL_DIR=/skills/weekly-skill
 python3 "$SKILL_DIR/scripts/bootstrap.py" \
   --case /input/case.json --task /input/task.md \
   --work /app/work --output /app/output
 ```

 ### 1. 读取早产出并审计

 读 `/app/output/result.json`、`candidate_assessment.json` 和 `/app/work/material_sources.json`，再读 `/app/work/schedule_spec.json`。Bootstrap 已读取实际输入、审计三个候选并保存 partial checkpoint。材料无法读取时只能引用其哈希，不能引用正文。

 ### 2. 作者化最小可执行方案

 基于原 case/task/materials 填写 spec，不照抄模板：

 - `hypotheses`：可证伪假设；`variables`：操作定义、测量、单位、范围；`controls`：每个对照排除哪个混杂。
 - `tasks`：具体 `procedure`、依赖、时长、精确增量成本、参数、资源、可观察记录和交接。不得把候选 `est_days` 换算成任务分钟。
 - `resources`：合同资源原样保留并绑定 `source_ref`；提议资源标 `proposed`，未知资源标 `unknown` 并进入确认项。
 - `inventory`/`consumptions`：涉及有限试剂或耗材时，写明可用量、单位和逐任务消耗；库存不足必须阻断，不能假设无限供应。
 - `acceptance_criteria`：可观察量、比较符、阈值和单位。
 - `risks`：可观察触发、停止规则、替代路径。
 - `revision_actions`：最多五条高置信度修正；未确认前状态为 `proposed`。
 - `sources`、`uncertainty`、`change_log`、`confirmation_items` 不得为空；没有事实就写明确的 open item。

 字段契约见 `references/runbook_schema.md`。

 ### 3. 编译

 ```bash
 python3 "$SKILL_DIR/scripts/compile_runbook.py" \
   --case /input/case.json --task /input/task.md \
   --spec /app/work/schedule_spec.json \
   --work /app/work --output /app/output
 ```

 ### 4. 复核，不只看退出码

 读 `validation.json`、`schedule.json`、`runbook.md` 和 `result.json`，并查看 `comparison.svg`/`comparison.png`：

 - 任务是否有真实 procedure、记录和交接；资源/库存是否足够；有无冲突或未排入任务。
 - 候选选择是否真实且通过审计；参数是否在 canonical 域内；预算/期限是否满足。
 - 修正建议是否具体、最多五条、确认人明确；来源是否仍对应当前输入哈希。
 - 未知 organizer 字段保留显式 partial，不伪造映射。

 `complete` 仅表示计划和排期产物完整，不表示真实预约、科学有效性、安全或伦理批准。`partial` 表示有产物但预算/期限等约束未满足；`blocked` 表示科学要素、DAG、资源或库存错误导致不能安全执行。编译 blocked 返回 2，否则返回 0。

 ## 输入与输出

 **输入**：`/input/case.json`（`case_id`、三个候选、`parameter_domains`、`resource_contract`、动态 `output_contract.required_fields`）、`/input/task.md`、实际材料文件。Agent 编写的 spec 是工作文件，不是预制答案。

 **输出**：`/app/output` 中保留 `plan.json`、`runbook.md`、`schedule.json`、`booking_sheet.md`、`validation.json`、`comparison.svg`、`comparison.png`、`candidate_assessment.json`、`result.json`。`result.json` 包含 `case_id`、动态必需字段、sources、uncertainty、change_log 和 confirmation_items。

 所有时间均为相对计划分钟；空日历只表示未施加排期限制，不表示已确认 24/7 可用。调度是确定性 serial-SGS，不声称全局最优。停机/延迟 what-if 是前瞻重排，不是实测性能。

 ## 最小示例与自查

 ```bash
 cd /skills/weekly-skill
 PYTHONDONTWRITEBYTECODE=1 bash examples/run_example.sh
 ```

 示例真实运行 bootstrap 与 compile，断言：三个候选审计、九项可执行任务、有限库存、两条有限修正建议、基线 480 分钟、停机 570 分钟、精确成本 176、无资源重叠、动态字段、SVG/PNG，以及未知依赖、成环、无可行槽、未知资源等负例。示例为合成软件演示，不是正式案例答案、科研结论或比较分数。
