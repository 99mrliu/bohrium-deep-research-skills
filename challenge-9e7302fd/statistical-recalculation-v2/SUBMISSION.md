# 研究方法与统计审查：统计复算与证据门控

## 好任务

本作品面向论文与科研报告的方法学质量审查。审查人需要逐条回答研究设计、变量定义、统计方法、样本量和结果报告是否支持稿件结论，并给出可回查的位置、原文、缺陷类型、严重度和修改建议。仅指出“方法不当”不足以支持作者回复；本作品将任务要求、稿件证据、统计复算和最终审查单关联起来，同时区分事实矛盾、材料不足、规范问题与建议。

## 好作品

Skill 安装于 `/skills/weekly-skill`。运行时读取 `/input/case.json`、`/input/task.md` 和实际论文材料，在 `/app/work` 保存抽取文本、任务要求、结构化审查与复算中间件，最终向 `/app/output` 写出 `result.json` 和 `review_report.md`。初始化立即生成诚实的 `partial` fallback；`result.json` 保留 `case_id` 和 `output_contract` 的全部字段，未知字段附 `null_reasons`。

执行步骤、完整命令与输入规范见 `SKILL.md`、`references/` 和 `examples/README.md`。核心流程为：

1. 盘点实际材料并记录文件 SHA-256、抽取方式和失败原因；PDF 使用 `pdftotext -layout`，非法 UTF-8 不再被静默标为成功。
2. 将当前 `task.md` 的具体要求登记为 `task_requirements`，逐字锚定任务原文并关联检查面与 findings。
3. 按九个并集检查面形成逐条审查单；只从原文明示参数生成统计复算输入，不补造原始观测。
4. 复算 Welch/配对均值、两比例、百分比、CI–p 一致性、两均值样本量、多重性和相关系数；必要时重建图形并对账标称值。
5. 对任务引文、稿件引文、计算引用、覆盖面和待复核状态执行门控，再确定性生成结构化结果与报告。

脚本以 Python 3 标准库为主；t 分布等数值函数使用环境已有的 SciPy，图形重建使用环境已有的 Matplotlib。缺依赖时相应项目标为 `not_evaluable` 或 `partial`，不伪称完成。本技能不负责文献综述、语言润色、查重或投稿决策。

## 好效果

`examples/` 提供明确标注的合成平行试验，包含任务要求台账、七条 findings、三项统计复算和一项图文数值对账。示例通过真实脚本生成，不用预制正式案例答案；因合成短稿缺少伦理和注册材料，最终状态保留为 `partial`。

`tests/test_workflow.py` 是本次定向改进的可复跑证据。五个合成回归在原基线上分别复现了：待复核 finding 仍可能总体 `complete`、任务要求可完全缺失、任务引文伪造未被识别、跨目录结果含绝对路径而不一致、非法 UTF-8 被标为成功。修复后五项均通过；其中确定性用例比较两个不同运行目录生成的 `result.json`、`review_report.md`、`comparison.json` 和 PNG 字节。统计库另有配对均值、两独立比例、Holm 校正和非法分母降级自检。

这些回归证明所述边界与可靠性修复，不代表或预测平台正式案例分数。正式案例、基础 Agent 对照和评分由平台独立执行。

公开作品目录：`challenge-9e7302fd/statistical-recalculation-v2`。
