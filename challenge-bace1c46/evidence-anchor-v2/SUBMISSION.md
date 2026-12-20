# 提交说明：evidence-anchor-v2

## 好任务

文献质量评价常见失败不是缺少一句“总体可靠”，而是评价维度、风险标签和原文证据无法逐条
对应。本作品把科研问题、候选筛选和研究质量判断连接到实际文本中的页码、行号、章节与连续
原文短句，同时保留无结果、缺失元数据、全文不可得和可能遗漏，降低复核者重新通读和猜测
判断依据的成本。

## 好作品

`SKILL.md` 规定 `/input`、`/app/work`、`/app/output` 的运行契约。`index_sources.py` 读取实际
TXT/HTML/PDF 文本层并生成稳定 passage 索引，同时从实际 Crossref/EuropePMC/publisher/引用图
JSON 建立候选台账：保留文件与 JSON Pointer、按强标识去重、列示元数据冲突和增量导入状态，
并先落盘结果骨架。Agent 按 `references/rubric.md` 和 `references/output_schema.md` 回填每条
候选的相关性与纳排决定，记录查询/筛选/迭代并完成逐检查点评价。`finalize_appraisal.py` 回查
每条引文及其连续性，检查全文和候选覆盖、四个核心维度，按公开规则重算总体风险并镜像全部
`output_contract` 字段。最终 `result.json` 与 `quality_report.md` 同时保留检索、筛选、原文和
遗漏；未知字段和不可评价项诚实保留为 `null`/`insufficient_evidence`，必要时输出 `partial`。

该方向只负责证据定位与量表驱动评价，不做旧作式的文件指纹/来源真实性台账，也不把一致性
指标当作质量证明。完全合成示例位于 `examples/`，可在无网络、仅 Python 3 标准库和可选
系统 `pdftotext` 的环境中运行。

## 好效果

本地已真实执行合成示例：1 个文档生成 14 个 passage，9 条引文全部通过回查，7 个检查点覆盖
四个核心维度，最终总体风险由脚本复算为 `some_concerns`。6 组合成回归均通过，覆盖台账去重与
冲突、候选漏筛、非连续引文、全文漏评、检索字段缺失、报告完整性和重复运行字节一致性；最小
示例连续两次生成的结果与报告逐字节相同。上述仅是合成接口/质量控制证据，不是平台三个正式
案例的分数，也不声称相对基础 Agent 的真实提升；正式效果由平台对照运行判定。

公开作品目录：`challenge-bace1c46/evidence-anchor-v2/`。
