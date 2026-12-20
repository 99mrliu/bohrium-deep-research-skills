# source-audited-graph 提交说明

## 好任务

文献图谱真正难在“这句话是谁在哪篇论文、哪个段落、以什么语气说的”，而不只是抽出两个名词和一条边。跨篇阅读还会出现缩写同一、同名异物、作者结果与前人转述混杂、实验条件被拼接等问题。本作品聚焦**上游来源真实性与段落级证据可判定性**：让节点、关系、合并、冲突和查询结果都能回到独立论文的具体 JATS 段落，同时明确未报告和无法判断。它不扩展到增量发布质量门。

## 好作品

独立 bundle 位于 `skill/`，仅依赖 Python 3 标准库，无网络、安装或个人文件依赖。

1. `prepare` 在扫描前先写带原始 `case_id` 和全部 `output_contract` 字段的 partial `result.json`；随后哈希真实输入，提取 manifest/material/primary/secondary 与 JATS-like 段落，写 `paragraphs.jsonl` 和 `source_inventory.json`。
2. Agent 只负责科研语义：在 work 中写实质 `nodes/edges/alignment_decisions/conflicts/result_overrides` 和至少三个查询。第二篇只使用自己的元数据；合并概念不合并样品、条件和数值。
3. `finalize` 对每个节点/边检查 `source_id + paragraph_id + 精确原文子串`，并检查 dangling edge、方向、条件、证据语气、跨篇 merge/keep_distinct/uncertain、冲突保留和声明哈希。共现、背景、解释和推测不能冒充作者直接事实。
4. 脚本在最终图上执行 `find/neighbors/path/evidence`，输出 `graph.json`、`queries.json`、`evidence_report.md`、`validation.json`、`result.json`。零结果带 unknowns/explanation；任何门禁错误都保留产物、状态 partial、退出 2，全通过才 complete/0。

`skill/SKILL.md` 给出固定案例可直接执行的命令、64 请求/900 秒预算下的保存顺序和自查；`references/` 给出字段 schema、证据强度映射、查询接口、输出契约兼容形式与异常矩阵。

## 好效果

以下仅为本次实际运行的**合成测试与脚本门禁**，不是官方分数，也不是基础 Agent 对照：

- 从非脚本当前目录执行 `skill/scripts/run_example.sh all`，runner 总退出码为 0。成功路径的 prepare 提取 2 个独立 source、9 个去重段落；finalize 退出 0，`validation.json` 为 complete、0 errors。
- 成功图含 8 个实质节点、5 条边、2 个跨篇对齐决定和 1 个保留冲突。Luma-7/L7 依据两篇各自的 SSQ-42 定义合并；Orion 显微镜与 Orion 同名细胞系保持不同节点；2.6/2.4 GPa 两条冲突边均保留。
- 实际执行 5 个查询，覆盖 find、neighbors、path、evidence：4 个有结果并返回子图和证据，1 个零结果返回 unknowns/explanation；因此 nonempty_queries=4 是预期行为而非缺失查询。
- 目检来源清单确认 synth-b 保留自己的 DOI、两名合成作者和 secondary 文件 SHA256，没有继承根/synth-a 元数据；两篇声明哈希均与实际文件匹配。
- 失败路径由运行器把首条节点引文替换为不存在文本。被测 finalize 实际退出 2，`bad_quote_output/validation.json` 为 partial 且含 `bad_quote`，五类输出仍保留；运行器确认这些条件后自身返回 0。

正式双论文若缺文、无法抽取、身份不明或源内未报告，流程会保留 partial 或 uncertainty；合成结果不能外推为正式案例效果。
