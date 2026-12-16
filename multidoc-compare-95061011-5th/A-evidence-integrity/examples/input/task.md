# SYNTHETIC / 合成示例任务

本任务仅验证 evidence-integrity Skill 的本地接口，不是组织方正式案例，不包含真实科研结论。

读取 `comparison-workorder.json` 声明的三篇合成 Markdown 论文，运行 `prepare_sources.py`，由 Agent 语义读取原文并写入 `agent-semantic-ledger.json`，再运行 `audit_evidence.py`。

输出七组共同字段、标题/DOI/版本关系、跨文档 relation，以及 task、metric、units、material、pollutant、budget 六维 comparability。保留 not_reported 与 unknown 的检索范围，不汇总不可比的去除率。

预期接口结果：验证可以通过；pollutant 与 budget 等不可比维度和所有不确定性仍须保留。该预期不代表任何官方测试效果。
