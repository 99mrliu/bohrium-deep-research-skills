# Evidence-Aligned Synthesis 提交说明

## 好任务

多文档比较最常见的失败不是“没有总结”，而是把不同指标、对象、方法或条件下的数值放进同一张表，再给出一个看似确定的总结论。本作品聚焦“对得齐、说得清、查得回”：用统一 estimand 字段逐篇对齐，保留未报告值，并把共识、分歧和差异归因分别绑定到可回查的原文证据。

## 好作品

完整契约见 `SKILL.md`、`references/runtime-and-schemas.md` 与 `references/synthesis-and-alignment.md`。生产环境读取 `/input/case.json`、`/input/task.md`、`/input/comparison-workorder.json` 和全部语料；Agent 在 `/app/work/estimands.json` 中写入规范化记录、字段级证据链接、限制卡和主题级 claim，然后运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/compare_estimands.py --input /input --work /app/work --output /app/output
```

脚本输出：

- `comparison-matrix.md`：全语料覆盖、共同字段、字段证据覆盖、主题对齐、差异解释、限制与精确引文；
- `comparison-operations.md`：DESCRIBE/DIRECTION/RANK/TRANSFORM/POOL 的允许或阻断理由，以及综合可核验性摘要；
- `synthesis-report.md`：限定范围内的共识、部分共识、分歧和未解决边界；
- `evidence-cards.jsonl.txt`：每条 claim 和差异解释的机器可读证据卡；
- `result.json`：精确 `case_id` 加原始动态 `output_contract`，诚实保留 `success/partial`、来源、不确定性与变更记录。

该实现只使用 Python 标准库，不联网、不安装依赖。精确引文、来源文档、段落 ID 和字段路径都会被校验；未知值不会被补造，数值相同不会自动变成可比，POOL 仍须额外证明强可交换性。

## 好效果

本包只报告明确标注的合成示例。示例包含 3 篇合成论文、3 个规范化 estimand、6 条 claim、4 条差异解释和 4 张限制卡；脚本正确得到 1 个方向共识、1 个部分共识，同时保持 A/B RANK 与 POOL 阻断、A/C 精确时间转换后 RANK 允许。22 项回归全部通过，独立失败复现脚本按预期复现伪池化、非精确引文、缺失综合主题和无解释分歧。相同输入重复运行所得 5 个结果文件逐字节一致。

这些是本地可复现的工程与合成数据检查，不是正式案例得分、基础 Agent 对照或真实科研结论。
