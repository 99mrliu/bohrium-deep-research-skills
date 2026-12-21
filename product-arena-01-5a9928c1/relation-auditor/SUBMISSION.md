# relation-auditor 提交说明

## 好任务

科研译文的风险常不在“是否通顺”，而在一个数字、否定词、限定范围或因果方向被悄然改变后仍读起来合理。下游审校需要同时回答：硬事实是否完整保留，逻辑关系是否由能理解上下文的人/Agent 核验，以及每次修改能否回到原文证据。

relation-auditor 选择“译后语义保真审校与可追溯修订”这一明确问题，不扩张为版面分段工具。它把数字、范围、百分比、单位、公式、DOI/URL、文献编号、图表编号作为硬锚点，把否定、比较、排他限定、条件、因果、让步、指代交给带证据的 Agent 裁决，并实际执行 CSV 术语表。这正对应科研阅读中可复核、可人工接管的需求。

## 好作品

交付包含合法 frontmatter 的 `SKILL.md`、两个 stdlib-only Python 入口、完整格式/方法文档、10 项单元与集成测试，以及一组可独立复现的合成例。

使用链路：

1. Agent 按任务完整翻译并逐节保存带 locator 的标准 JSON 数组记录，不提供摘要式译文。
2. `audit_translation.py` 检查硬锚点和术语约束，产生稳定 finding_id、类别、严重度、source/target evidence 和定位；语义线索只生成待裁决项。
3. Agent 回原文填 semantic_reviews，对受影响段做针对性修订，写 before/after/rationale/source_evidence 台账；没有自动修复或全局盲替换。
4. `finalize.py` 强制重新审计、验证每个变化均有台账，再生成 bilingual.md、translation_zh.md、change_log.json、qa_report.json 和 result.json。
5. 真实 case_id 与动态 output_contract 全字段被保留；硬失败、待复核或合同缺字段均为 partial。900 秒/64 请求、提前 partial、逐节保存、PDF/图片/混合语言异常和人工复核边界均写入 Skill。

资源无第三方 Python 依赖、无凭证、无正式案例答案、无二进制文件。输入输出、异常和限制可直接用于新的科研文献，但术语表和人工判断仍需按学科维护。

## 好效果

本提交实际执行了 `baseline audit → final audit → finalize`，而不是只写示意输出：

- 5 条合成记录，含故意错误的 baseline 和 Agent 修订版；
- 覆盖图注、表号、LaTeX 公式、数字/范围/百分比/单位、DOI/URL、引用及八类语义关系中的代表性难点；
- baseline：21 个 findings，21 个 hard failures，0 个未决 review；
- final 独立 audit：0 个 findings，0 个 hard failures，0 个未决 review；
- finalize fresh audit：同样为 0，5 条变化全部通过台账校验，result.json 为 success；
- 可复算 finding reduction = 21，hard-failure reduction = 21；10 项测试通过。

这些数字**仅是该合成记录集上的缺陷发现数变化**，不冒充平台固定案例成绩、基础 Agent 对照增益、效率提升或人工质量保证。真实效果仍须由平台在三个固定案例、相同条件下测量。方法证据是公开可重跑的 records、报告、稳定 ID、修订台账和最终文件，而非自述分数。
