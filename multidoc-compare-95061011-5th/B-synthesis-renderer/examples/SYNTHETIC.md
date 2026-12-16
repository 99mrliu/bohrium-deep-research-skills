# SYNTHETIC 合成示例声明

本目录中的 `paper-a.md`、`paper-b.md`、`paper-c.md`、case、task、workorder、`synthesis.json` 与生成输出**全部是人工构造的 SYNTHETIC 测试材料**。它们不是组织方正式案例、真实科研论文、白板、预写正式答案或平台测评结果。

三篇合成论文用于覆盖：

- DOC-A 与 DOC-B 的污染物浓度趋势冲突，并以 pH 和搅拌条件差异提示复核；
- DOC-A/DOC-B 与 DOC-C 因目标污染物不同而不可比；
- DOC-C 的 limitations 未报告状态；
- 七字段逐格证据、六维可比性、冲突/一致/不可比关系、筛选、复核队列与全部输出。

`run_example.py` 只调用同一标准库渲染器，不抽取论文、不计算综合数值。科学文本、引文和关系由示例 Agent 语义记录显式提供。
