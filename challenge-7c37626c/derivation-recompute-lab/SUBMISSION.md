# Submission note

## 好任务

题目要求从论文 MathML 和 Agent 推导图出发，逐步回答“变换是否精确、定义域前提是否齐全、近似/极限证据能说明什么”。它把可严格判定的有理代数与只能数值见证的对象分开，并要求缺公式时诚实停在 insufficient/partial，避免把漂亮数值误当证明。范围聚焦推导图、guards、精确代数和有限见证，不走 SI 单位转换或残差账本路线。

## 好作品

Bundle 提供两个明确 CLI、独立安全表达式模块、schema/方法边界文档和可执行 SYNTHETIC fixture。实现仅依赖 Python 3.9+ 标准库：Fraction、稀疏多项式/有理式、精确叉乘相等、显式 guard、中间值采样和逐步来源/依赖。bootstrap 先落契约完整的 early result；checker 保留契约字段并产出机器 JSON 与可读 Markdown。科学违反与工具故障采用不同退出语义，未知数据不填零。

## 好效果（仅实际合成验证）

本地 `examples/run_synthetic_example.sh` 真实运行四个分支：仅保留 `s1`–`s4` 的全精确分支得到 4 个 `exact_verified`、整体 `complete`；混合推导得到 4 个 `exact_verified`、2 个 `numeric_witness`、1 个 `violated`、0 个 `blocked`，整体 `partial`；无 artifacts 分支得到 `insufficient_evidence`；删除 derivation case_id 的 malformed 分支按预期非零退出并留下 `failed` result。脚本还逐项断言 output_contract 必需字段、状态枚举、代入零值和报告文本。

这些结果只证明合成测试行为，不是两个官方案例的运行结果，不声称官方成绩、平台增益或论文结论正确。正式 MathML 仍需 Agent 忠实转录；函数恒等式、一般误差界、一般极限和复杂不等式蕴含不在自动证明范围内。
