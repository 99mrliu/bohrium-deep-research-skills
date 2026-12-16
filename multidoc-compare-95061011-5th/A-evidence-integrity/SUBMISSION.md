# challenge-95061011：evidence-integrity

## 好任务

多论文比较的可信度不仅取决于字段是否对齐，更取决于一个值是否真的来自它所标注的论文、版本和原文位置。文件改名、预印本与扩展版并存、PDF 多栏分页、跨段拼接引文，都可能让表面完整的比较表失去证据基础。本作品聚焦这个上游问题：保留精确来源身份和版本关系，为 PDF 页内块与文本段落建立稳定锚点，逐字段验证连续原文，并把未报告、未知和不可比明确保留下来。它解决的是科研阅读中可复核、可接管的真实需求，而不是替 Agent 预写任何正式案例答案。

## 好作品

提交根目录即 Skill bundle，入口为 `SKILL.md`；无 README，无第三方 Python 依赖。

1. `prepare_sources.py` 递归发现输入材料，按 workorder/case 声明绑定精确 `source_document_id`，计算 SHA256；PDF 用 `pdftotext -layout` 按物理页和空行块建立锚点，Markdown/文本建立稳定段落锚点。未声明文件、缺失声明和抽取失败不会被静默忽略。
2. 官方 DeepSeek Harness Agent 阅读真实论文并写七组共同字段、标题/DOI/版本关系、跨文档 relation 和六维 comparability 的语义 ledger。脚本不承担语义抽取。
3. `audit_evidence.py` 验证每条 reported 值的论文归属、段落归属和精确连续 quote，检查 not_reported/unknown 检索范围，并独立保留 task、metric、units、material、pollutant、budget 六维。它不自动汇总不可比值。
4. 输出 `comparison-matrix.md`、`source-audit.md`、`evidence-ledger.json`、`result.json`。result 保留精确 case_id 和原 output_contract 全键；验证失败仍写 partial 并非零退出，完整但 noncomparable 可 success。

正式运行接口、命令和状态规则见 `SKILL.md`；完整字段见 `references/field-schema.md`；异常与人工接管见 `references/exception-handling.md`。示例输入、论文、数值、DOI 和结论均明确标注 SYNTHETIC / 合成示例。

本地复现命令（在本提交根目录执行）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_negative.py
```

## 好效果

这里只报告实际本地测试，不宣称官方 Harness、固定案例、基础 Agent 对照或平台分数效果。

- 一键合成示例真实完成 prepare → Agent ledger 边界 → audit：3 篇 Markdown 来源全部声明并抽取成功，共 24 个稳定段落锚点，验证错误 0，`result.json` 状态为 success。
- 示例覆盖 21 个共同字段，其中 20 个 reported 均有本论文连续引文，1 个 limitations 为带检索范围的 not_reported；另有 1 个 DOI unknown。三条跨文档 relation 和六个 comparability 维度均保留。
- 示例中 pollutant 与 budget 为 not_comparable，material 为 partially_comparable，但完整结果仍为 success；85%、92%、78% 保持逐论文原值，没有平均或排名。
- 本地 unittest 共 10 项全部通过：完整但不可比的正面对照，以及错 quote、错 source、漏 limitations 三类负向用例；三类负向用例均退出 2、写出四个 partial 产物并给出对应错误码。另有未声明文件、资源元数据豁免、OCR 恢复重绑定与幂等、合同别名、未知契约键和 bytecode 缓存检查。未知契约键确认按类型留空、记录 uncertainty、status=partial 且证据有效时退出 0；`Comparison-Matrix`、`Run Status` 与 `answer` 别名均有实际映射测试。
- 另用临时生成的两页真实 PDF 调用本机 Poppler `pdftotext 25.01.0` 做 smoke test：精确保留含斜杠/冒号的 source_document_id，识别 2 页、生成 4 个页内块锚点，重复运行锚点完全一致；临时 PDF 未留在提交包。
- 已目检生成的比较矩阵、来源审计、evidence ledger 和 result；case_id、来源 SHA256、段落锚点、不确定性和六维结果可见。

未进行官方模型效果比较，未访问或提交 GitHub/平台，未声称 URL 已公开可访问。真实扫描 PDF 的 OCR 与复杂图表语义仍依赖运行时平台工具和 Agent；无法恢复时必须保留 partial。
