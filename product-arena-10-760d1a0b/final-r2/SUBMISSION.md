# graph-release-gate 提交说明

## 好任务

论文图谱加入第二篇材料时，真正困难的不只是“再抽一些节点”：旧 ID 是否稳定、同名对象是否被误并、相反结论是否被覆盖、旧查询是否仍然有效，决定图能否作为持续维护的研究资产。本作品选择**过程质量控制与发布门**这一明确问题，把首篇作为基线、次篇作为增量，以可审计事务控制 merge / add / keep_distinct / defer 和冲突共存。它不复用或改造另一方向的证据管道，所需证据核验、查询和事务逻辑均在本 bundle 独立实现。

## 好作品

完整 Skill 位于本目录，只用 Python 3 标准库：

1. `init` 读取实际 case/task 和三份材料，第一时间写含原 case_id 与全部 output_contract 字段的 partial result；随后生成真实段落证据目录和 base_graph、incoming、decisions、queries 模板。
2. Agent 阅读两篇原文后，分别构造首篇基线和次篇增量，逐节点给出显式处置、合并目标、理由和证据，并设计至少三个查询。
3. `release` 保留所有基线 ID，用 SHA-256 命名空间确定性分配新 ID；merge 仅追加 aliases/evidence/source_attributes，不覆盖来源属性；同名不同对象保持独立；冲突边共存并登记。
4. 引擎对 baseline 和 release 实际执行 find/neighbors/path/evidence 查询，返回子图、证据、before/after 数量和 preserved 判定，再检查契约、精确证据、图结构、悬空边、全处置、稳定 ID、实际且有用的查询、冲突记录和回归门。
5. 无论成功失败都写 release_graph、change_log、query_results、quality_gates、release_report、result；只有全门通过才 complete/0，否则 partial/2。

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
bash scripts/run_example.sh
python3 tests/test_release_engine.py
```

2026-12-27 在 macOS arm64、Python 3 环境中实测：

- good：init 退出 0；release 退出 0，`status=complete`，12/12 质量门通过。发布图 4 节点、4 边；完成 CalorX 与 ductility 的显式 merge，同名 ABX 的 A-17/B-04 物理样品 `keep_distinct`，1 组相反 effect 断言共存及 conflict record。
- 查询：实际执行 4 个不同查询（find、neighbors、path、evidence），每个都在 baseline/release 各跑一次，全部 preserved。前后 nodes/edges 分别为 1/0→1/0、3/2→4/4、3/2→3/3、0/0→1/0；最后一个是新节点证据查询，baseline=0 有明确解释。
- bad：故意把同名 ABX 样品坏合并且不给 merge 证据；init 退出 0，release 退出 2，`status=partial`。证据门和全处置门失败，坏合并未写入目标，关联边延期；六类产物仍齐全。
- 第二轮从 74 分 GitHub `6a848552` 原树恢复，只修正六类已复现漏洞：跨节点/边 ID 冲突、边缺 assertion、merge 证据只对来源不对定位、顶层身份键被忽略、冲突记录未校验精确证据、三个全空查询被误接受。修正并入原有 12 个发布门，没有新增门或顶层报告字段。
- 失败复现先在原引擎运行，6 个新增测试全部错误返回 complete/0；修正后 7/7 测试通过，good 仍 complete、bad 仍 partial/2。
- 脚本总退出 0 表示“good 成功且 bad 被预期拒绝”的测试编排成功，并不掩盖内部 bad release 的退出 2。

真实生成物位于 `skill/examples/synthetic/generated/good/output/` 和 `.../bad/output/`，可逐项复核。合成文本和结果不是科学事实或正式答案。当前限制是轻量单机图发布：Agent 仍负责语义抽取与身份判断，path/neighbors 有深度上限，没有大规模图数据库、自动科学冲突裁决或官方效果对照。
