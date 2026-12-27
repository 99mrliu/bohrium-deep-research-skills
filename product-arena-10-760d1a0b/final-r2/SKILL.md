---
name: graph-release-gate
description: 当任务需要把首篇论文图谱作为基线、把次篇作为受控增量，并在发布前处理稳定 ID、显式合并/不合并/冲突事务与查询回归时使用。边界：本 Skill 负责过程质量控制和发布门，不替代 Agent 阅读原文做实体关系抽取，不按名称自动合并，不把不同样品、模型实例、条件或数值压成单一结论，也不是另一方向的证据管道变体。
---

# Graph Release Gate

## 目标与触发

把“首篇基线图 → 次篇增量图 → 可发布图”当作一次可审计事务，而不是一次性抽取演示。适用于需要保留旧节点/边编号、解释每个增量节点的去向、让冲突关系共存，并证明旧查询在发布后仍可用的任务。

脚本**不做论文理解、实体识别或语义同一性判断**。Agent 必须实际阅读输入论文，填写事务文件；引擎独立执行精确证据检查、确定性 ID 分配、图事务、查询和发布门。不得根据领域标签、根 DOI/title/authors 推断第二篇内容；位置是输入的 JATS `paragraph_id`，不得虚构 PDF 页码。

## 运行契约（平台路径）

- 输入：`/input/case.json`、`/input/task.md`，以及实际的 `material.json`、`primary-material.json`、`secondary-material.json`。只把实际材料中的 `source_id + paragraph_id + text` 作为可核验文本。
- 工作：`/app/work/graph-release-gate`；产物：`/app/output`。不得写入其他案例或 Skill 的目录。
- 总预算：最多 **64 次模型请求、900 秒**，单次响应还受平台限制。先 init 写 partial，再阅读/填表，最后 release；不要在最后一步才保存。
- 仅用 Python 3 标准库，无安装、网络、外部服务、二进制资源或跨方向运行时共享。

```bash
python3 /skills/weekly-skill/scripts/release_engine.py init \
  --input-dir /input \
  --work-dir /app/work/graph-release-gate \
  --output-dir /app/output
```

`init` 首先根据 `case.json` 原样写 `case_id`，按 `output_contract` 补齐所有字段，并尽早保存 `/app/output/result.json`（`status=partial`）。支持 `fields` 为 list/dict、object JSON Schema、直接字段 dict、contract list。然后解析三份实际材料，生成：

- `evidence_catalog.json`：实际段落索引；
- `base_graph.json`：首篇基线节点/边模板；
- `incoming.json`：次篇增量节点/边模板；
- `decisions.json`：逐增量节点处置模板；
- `queries.json`：至少三个查询的模板；
- `context.json`：本案例契约和路径，不与其他方向共享。

init 成功也只表示“等待 Agent 事务”，不是 complete。材料缺失或不可解析时仍保留 partial 和错误，退出非零。

## Agent 的语义职责

1. **读首篇，建立基线**：从 primary 的真实正文抽取有实质意义的节点与有向边。节点与边共用全局唯一 ID（跨类也不得重名）；节点写 `label/type/aliases`，边写 `source`、`target`、`type`、`conditions`、对象型 `assertion` 和来源特定属性。每个节点/边都写 `evidence`（原文精确短引）。
2. **读次篇，独立建立增量**：使用独立 `I_...` 局部 ID；不要预先把次篇节点写成首篇 ID。第二篇的样品、实验条件、数值和结论仍属于第二篇。
3. **逐节点决策**：每个 incoming 节点必须恰好一次 `add`、`merge`、`keep_distinct` 或 `defer`。
   - `merge`：显式 `target_id` 必须已经存在于 baseline；写具体身份理由和跨两篇的精确证据，且两侧证据分别至少命中一个目标/增量节点实际使用的 `source_id + paragraph_id`。通用术语同名、标签相同或共现不是理由。不同物理样品、模型实例、数据实例或条件不得因同名合并；身份键同时检查 `attributes` 和 `source_attributes`。
   - `keep_distinct`：同名但身份不同、证据不足或来源对象需分离时使用，引擎分配新 ID。
   - `add`：首篇没有对应对象的新概念；`defer`：当前证据不能处置，相关边不发布，结果必须保持 partial。
4. **保留来源差异**：合并节点只累计 aliases/evidence/source_attributes；不要把不同来源的数值、样本或条件合成一个结论。不同关系断言使用不同边。冲突边以 `conflicts_with` 指向明确边 ID，并写 `conflict_rationale`；冲突记录必须引用两条不同且存活的边，状态为 `coexisting_unresolved`，并含非空理由和双方精确证据。不要删除较弱或较旧的断言。
5. **设计回归查询**：至少三个 `find` / `neighbors` / `path` / `evidence` 查询，至少一个标记 `regression: true`；至少三个查询在 release 侧实际返回节点或边，不能靠三个全空查询凑数。同时覆盖旧结果保留和新增能力；新节点可用 `incoming_node_id`，其 baseline=0 合法但必须有解释。
6. **适配任务字段**：把 `output_contract` 中额外业务字段的实质答案写入 `decisions.json` 顶层 `result_overrides`；`case_id/status/sources/uncertainty` 等运行字段由引擎保护，不能覆盖。

详细字段与规则见 `references/graph.schema.json`、`references/transaction-and-queries.md`。

## 发布与产物

```bash
python3 /skills/weekly-skill/scripts/release_engine.py release \
  --work-dir /app/work/graph-release-gate \
  --output-dir /app/output
```

release 总是尽力写以下产物，即使门失败：

- `release_graph.json`：基线 ID 原样保留、增量处置后的发布图及冲突记录；
- `change_log.json`：逐操作 `before / after / rationale`（含拒绝合并、延期边）；
- `query_results.json`：每个查询在 baseline 和 release 各执行一次的子图、证据、数量、零结果解释和 `preserved`；
- `quality_gates.json`：契约字段、精确证据、图结构/无悬空、全处置、稳定 ID、至少三个实际且有用的查询、冲突记录完整、回归保留及运行错误；
- `release_report.md`：可读发布摘要；
- `result.json`：原 case_id、所有契约字段、真实状态、来源、不确定性和产物索引。

全部质量门通过才 `status=complete`、退出 0；双来源未分离或存在任何 defer 均不能 complete。否则仍写产物、`status=partial`、退出 2。不要用人工改状态绕过门。

## 异常与限制

- **坏合并/缺证据**：拒绝该 merge，节点不映射，相关边延期；来源 ID 相同但原文定位不对应对象，或顶层身份键冲突，同样拒绝。报告具体失败门，非零退出。
- **冲突**：两条边共存并生成 conflict record；引擎不裁决科学真伪、不多数投票。
- **查询零结果**：返回空子图及原因；新节点 baseline=0 不自动算回归破坏，但发布后仍须符合查询意图。
- **缺材料、坏 JSON、重复/未知 ID、悬空边**：保留 partial 和可接管位置；坏 JSON 的对应输入按空事务继续产出门报告。
- **性能**：path 限深 10、neighbors 限深 8；这是可审计最小发布引擎，不是大规模图数据库，也不提供实体抽取模型。
- **语义边界**：身份冲突键能阻止部分明显坏合并，但不能替代 Agent 对论文身份和条件的判断。

## 可运行合成示例（非正式答案）

从任意 cwd：

```bash
bash /skills/weekly-skill/scripts/run_example.sh
```

开发目录中可运行 `bash scripts/run_example.sh`，回归测试可运行 `python3 tests/test_release_engine.py`。脚本真实生成 `examples/synthetic/generated/`：good 路径含明确 merge、同名 `keep_distinct`、冲突共存和 4 个前后查询；bad 路径故意提交同名且缺证据的坏合并，预期 release 退出 2。测试另覆盖跨类 ID 冲突、缺 assertion、错定位 merge 证据、顶层身份键、坏冲突记录和三个全空查询。所有示例文本和输出均为 **SYNTHETIC / 合成示例**，不是正式案例答案、官方对照或科学结论。
