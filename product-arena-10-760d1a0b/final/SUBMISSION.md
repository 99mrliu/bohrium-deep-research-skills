# graph-release-gate-final 提交说明

## 好任务

论文图谱加入第二篇材料时，真正困难的不只是“再抽一些节点”：旧 ID 是否稳定、同名对象是否被误并、相反结论是否被覆盖、旧查询是否仍然有效，决定图能否作为持续维护的研究资产。本作品选择**过程质量控制与发布门**这一明确问题，把首篇作为基线、次篇为增量，以可审计事务控制 merge / add / keep_distinct / defer 和冲突共存。

本次从已获 74 分的 `graph-release-gate` 基线恢复，不采用 73 分修改版，也不混用未获分的 `source-audited-graph`。优化只围绕三个可复现弱点：逐节点/边证据覆盖、跨篇 merge/keep_distinct 决策证据、查询回归结果可读性。

## 好作品

完整 Skill 位于 `skill/`，只用 Python 3 标准库：

1. `init` 读取实际 case/task 和三份材料，第一时间写含原 case_id 与全部 output_contract 字段的 partial result；随后生成真实段落证据目录和 base_graph、incoming、decisions、queries 模板。
2. Agent 阅读两篇原文后，分别构造首篇基线和次篇增量，逐节点给出显式处置、合并目标或同名比较节点、理由和精确证据，并设计至少三个查询。
3. `release` 保留所有基线 ID，用 SHA-256 命名空间确定性分配新 ID；merge 仅追加 aliases/evidence/source_attributes，不覆盖来源属性；同名不同对象保持独立；冲突边共存并登记。
4. 引擎对 baseline 和 release 实际执行 find/neighbors/path/evidence 查询，返回子图、证据、前后 ID、新增/删除 diff、可读摘要和 preserved 判定。
5. 发布门新增逐对象 `evidence_coverage`、`cross_paper_decisions_evidenced`、`at_least_3_evidenced_query_results` 和 `query_regression_readable`。同名 keep_distinct 必须明确比较基线节点并覆盖双来源；三个可执行但全空的查询不再被当作合格回归。
6. 无论成功失败都写 release_graph、change_log、query_results、quality_gates、release_report、result；只有全门通过才 complete/0，否则 partial/2。

平台调用：

```bash
python3 /skills/weekly-skill/scripts/release_engine.py init --input-dir /input --work-dir /app/work/graph-release-gate --output-dir /app/output
# Agent 阅读真实论文并填写 /app/work/graph-release-gate 中四个事务文件
python3 /skills/weekly-skill/scripts/release_engine.py release --work-dir /app/work/graph-release-gate --output-dir /app/output
```

事务/schema 和回归规则见 `skill/references/`。总运行预算按 64 次模型请求、900 秒设计，先保存 partial。无依赖、网络、二进制、符号链接或跨方向运行时资源。

## 好效果

只报告本次实际执行的 **SYNTHETIC / 合成示例**，不声称官方对照、基础 Agent 增益、正式案例成绩或评分。

从任意 cwd 运行：

```bash
bash skill/scripts/run_example.sh
```

2026-12-27 在 macOS arm64、Python 3 环境中实测：

- 失败复现：74 分原始引擎对“keep_distinct 无决策证据”和“三个查询全空且零证据”均错误返回 complete/0；新版分别被跨篇决策证据门和带证据查询门阻断。
- good：release 退出 0，`status=complete`，16/16 质量门通过；发布图 4 节点、4 边；18 个 baseline/incoming/release 节点/边证据对象全部通过；3 个跨篇决策全部有精确来源覆盖；4 个查询全部返回非空 release 证据；1 组相反 effect 断言共存。
- 查询可读性：每个查询都有 before/after node/edge ID、added/removed diff、readable_summary；报告逐查询列出 release 侧 source_id/paragraph_id/quote。
- bad_merge：同名坏合并且缺证据，release 退出 2、`status=partial`，坏合并不发布，关联边延期。
- bad_keep_distinct：同名 keep_distinct 缺比较节点和证据，release 退出 2、`status=partial`。
- bad_empty_queries：三个查询均可执行但全部零结果零证据，release 退出 2、`status=partial`。
- 确定性：good 独立运行两次，全部输出文件逐字节一致；脚本计算并打印产物树 SHA-256。

真实生成物位于 `skill/examples/synthetic/generated/`，可逐项复核。合成文本和结果不是科学事实或正式答案。当前限制仍是轻量单机图发布：Agent 负责语义抽取与身份判断，path/neighbors 有深度上限，没有大规模图数据库、自动科学冲突裁决或官方效果对照。
