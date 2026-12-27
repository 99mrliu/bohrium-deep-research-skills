# Operations Risk Storyboard

## 好任务

科研人员需要把已有实验方案变成能排期、能执行、能复核的 run sheet。通用 Agent 常只给出流程目录，缺少逐步操作、设备/人员互斥、参数域、精确成本、可观测风险触发与停止条件，也没有可重复的约束检查。本作品聚焦这一高频、可核验的任务。

## 好作品

`SKILL.md` 在读到实际 case、task 和材料后，引导 Agent 先审计三个候选与资源合同，再作者化假设、变量、对照、任务 DAG、逐步 procedure、参数、记录、风险和确认项。`bootstrap.py` 保存早期 partial 与来源哈希；`compile_runbook.py` 校验候选选择、canonical 参数、来源、DAG、资源窗、互斥、精确成本、预算和期限；确定性调度与 what-if 输出 plan、runbook、schedule、booking sheet、validation、SVG/PNG 和 result。

输入为实际 `/input/case.json`、`/input/task.md` 和材料；工作区为 `/app/work`，结果为 `/app/output`。所有排期是相对计划分钟，不是真实预约、安全/伦理批准、科学有效性证明或实测性能。材料缺失、未知映射、约束冲突和运行失败分别保留 partial、unknown 或 blocked 状态及原因。

## 好效果

作品新增可检查的执行步骤、候选依据审计、资源/人员排期、精确算术与有限优化复核。`examples/run_example.sh` 是可复跑合成软件示例，不是正式案例答案：九个任务基线 480 分钟、停机 what-if 570 分钟、精确成本 176，资源零重叠；另覆盖固定延迟、日历语义、参数越界、合同上限、来源变化与缺失输入。该示例证明软件行为，不冒充三个固定科研案例的实测分数或与基础 Agent 的正式对比。
