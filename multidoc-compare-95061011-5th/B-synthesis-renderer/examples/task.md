# SYNTHETIC task — 多文档比较渲染

> 本任务仅用于本地合成演示，不是正式案例。

阅读 `papers/` 中三篇 SYNTHETIC Markdown 论文和 `comparison-workorder.json`。Agent 将研究对象、数据来源、方法、条件、指标、结论和局限性填入 `synthesis.json`，逐格保留文档、段落、quote 与 locator；比较 task、metric、units、material、pollutant、budget 六维并填写结论关系。

渲染全部五个输出。不得平均或合并不同污染物的去除率，不得把未报告写成 0。DOC-A/DOC-B 的浓度趋势冲突须保留双方与条件差异；DOC-C 与另两篇不可比仍应完整呈现。
