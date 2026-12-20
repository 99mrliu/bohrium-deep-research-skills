# 统计复算与证据核验

## 好任务

本 Skill 审查论文的研究设计、变量定义、统计方法、样本量和结果报告。它将稿件明示的统计参数转化为可复算输入，逐条保留原文位置、缺陷类型、严重度、判断依据和修改建议，避免把未报告、方法差异和数值错误混为一谈。

## 好作品

运行时读取 `/input/case.json`、`/input/task.md` 及实际论文材料，在 `/app/work` 保存抽取与审查中间件，向 `/app/output` 写出 `result.json` 和 `review_report.md`。完整命令见 `SKILL.md` 与 `examples/README.md`。

本次在既有统计复算核心上增加：二分类 2×2 表的 RR、OR 及 natural-log Wald CI 独立复算；RR/OR/HR 等正值比值的 log-scale CI–p 一致性核验；两独立比例的样本量、分配比和失访膨胀复算；`<`、`>`、`=` 及 Unicode 包含不等号的 p 文本比较；统计项与图文比较的逐字引文锚定；finding 到 `figure_comparison_ids` 的可验证关联。图形重建仅用于数值对账，不冒充论文原图。

## 好效果

`examples/` 是明确标注的合成示例，真实执行初始化、统计复算、图形重建和最终渲染。`tests/test_statistical_regressions.py` 的十三项合成回归全部通过，包含独立数值期望、非法输入、未锚定统计引文、未锚定图文证据及有效关联的正例。测试证明新增功能的本地行为，不代表平台正式案例得分；正式对照与评分由平台执行。
