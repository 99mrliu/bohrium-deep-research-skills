---
name: source-audited-graph
description: >-
  当用户要求从一篇或多篇科研论文构建可查询知识图谱、做跨篇实体/别名对齐、抽取有关系方向与条件的结论，或要求节点边逐条回查原文证据时触发；尤其适用于 corpus-manifest.json、material.json、primary-material.json、secondary-material.json 与 JATS 段落。边界：只依据实际输入构建来源可审计图谱，不做增量发布质量门，不凭常识补实体关系，不把共现/推测写成直接事实，不把 JATS 段落号冒充 PDF 页码，也不把根论文元数据套给第二篇。
---

# Source-audited graph

把论文变成“每个实质节点/边都能回到具体论文段落”的图，并在最终图上执行查询。Agent 负责科研语义；脚本负责哈希、定位、证据子串校验、图完整性和查询执行。

## 固定运行接口

平台路径为 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。先运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_graph.py prepare \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

`prepare` 在扫描材料**之前**写出 `result.json` 的 `status=partial` 骨架，原样保留 `case_id` 并覆盖 `output_contract` 字段。随后读取：

1. `/app/output/result.json`：确认契约字段和早期限制；
2. `/app/work/source_inventory.json`：逐来源 DOI/title/authors/license、文件 SHA256、段落数；
3. `/app/work/paragraphs.jsonl`：实际可引用的 `source_id + paragraph_id + text`。

再创建 `/app/work/graph.json` 和 `/app/work/queries.json`，最后运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_graph.py finalize \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

无需安装、网络或第三方包。自定义路径可用三个参数覆盖；失败时 finalize 退出 2，全部通过才退出 0。退出 2 仍会保留产物，应读 `validation.json` 修正后重跑，不得把 partial 改写成 complete。

## Agent 必须完成的语义工作

- 读真实正文，按论文内对象建立 `nodes` 与 `edges`；名称出现不等于实体成立，共现不等于关系成立。
- 每个节点/边附至少一条原文短引；从 `paragraphs.jsonl` 复制**连续精确子串**，不要改写引号内文字。每条边明确 `type`、方向、条件和 `claim_type/evidence_mode`。
- 区分作者直接结果、作者解释、转述前人工作和背景。未直接测量、假设或共现只能保留其真实语气，不能升级为 `direct_fact`。
- 跨篇合并需两篇精确定义/同一性证据；同名异物用 `keep_distinct`，证据不足用 `uncertain`。概念合并不合并物理样品、模型实例、数据集、条件或数值。
- 冲突两边都留在图中，并在 `conflicts` 引用；未报告、缺材料、解析不确定写入 `uncertainty`，不得编造。
- 根 `case.json` 的 DOI/title/authors 只属于第一篇。第二篇只用自己的 article-local 或 manifest 匹配元数据。
- 在 `result_overrides` 填任务要求的答案和 `output_contract` 占位字段；`case_id/status/sources/uncertainty` 等保留字段由脚本管理。
- 至少写 3 个真实查询，覆盖任务问题；推荐使用 `find`、`neighbors`、`path`、`evidence` 四种模式。零结果不是科学否定，脚本会返回 `unknowns/explanation`。

字段和可复制骨架见 [references/graph_schema.md](references/graph_schema.md)。提取规则、异常矩阵和输出契约见 [references/operations.md](references/operations.md)。

## 预算内先 partial、后完善

总预算为 **64 次模型请求、900 秒、每次响应 16384 tokens（含推理）**。不要等待完美图才保存：prepare 后立即有部分结果；随后按“第一篇证据节点边 → 第二篇 → 跨篇对齐/冲突 → ≥3 查询 → overrides”的顺序写文件并 finalize。优先保证证据可判定性和任务关键对象，不用请求预算追求无证据的全覆盖。

## 交付与自查

最终 `/app/output` 必须有：

- `graph.json`：实质节点、边、对齐、冲突与不确定性；
- `queries.json`：至少 3 个已执行查询及其子图、相关节点边、证据；
- `evidence_report.md`：来源哈希、逐节点/边引文、条件、对齐和冲突；
- `validation.json`：逐项错误、警告、计数与状态；
- `result.json`：原始 `case_id`、全部契约字段、状态、来源、不确定性、变更记录。

提交前检查：第二篇元数据未继承第一篇；所有 quote 精确；无 dangling edge；直接事实没有使用解释/共现证据；跨篇 merge 与 keep_distinct/uncertain 有理由；冲突未删除；查询确已执行且零结果有解释；`validation.json.errors=[]` 才接受 complete。

## 可运行合成示例

`examples/synthetic/` 全部明确标为 **SYNTHETIC / 合成示例**，不是正式答案。任意当前目录执行：

```bash
/skills/weekly-skill/scripts/run_example.sh all
```

成功路径生成 `examples/synthetic/generated/output/`；脚本还注入坏 quote，验证 finalize 退出 2、状态 partial 且产物保留。仅跑成功或失败路径分别用 `--success-only`、`--bad-quote-only`。
