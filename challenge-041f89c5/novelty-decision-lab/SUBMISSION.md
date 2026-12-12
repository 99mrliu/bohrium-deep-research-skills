# Submission: Novelty Decision Lab

## 好任务

选题评估的下游决策常把“换了应用场景”写成方法创新，又用一句“技术路线可行”跳过关键资源约束。本作品将创新陈述和可行性前提变成可反证对象：任何最近邻都可能覆盖所述增量，任何关键前提都可能否决当前设计。目标不是生成分数，而是明确继续、附条件继续或修改设计的理由。

## 好作品

Agent 读取 `/input` 的实际 case 和论文，在 `/app/work/decision.json` 定义可证伪问题、真实检索范围、逐最近邻五维比较以及关键资源约束。`scripts/decision_gate.py assess` 对方法、数据、场景、评价、结论分别采用 `same/different/unknown`，识别场景迁移误报方法创新、指定范围内覆盖和未决差异。

资源门覆盖数据、算力、设备、时间与人员。已支持条件必须有材料定位；假设和未知项必须有最小验证及停止条件；关键条件违反直接触发 `no_go_as_designed`，不被其他条件平均抵消。脚本生成逐最近邻与逐约束的 JSON/Markdown 报告，`verify-result` 独立检查当前案例全部 `output_contract` 字段、case_id、诚实状态和变更记录。

运行只需 Python 3 标准库，结果与可编辑决策模型写 `/app/output`。技能不预置正式答案，不推断全球优先权或实验成功概率；五维科学关系仍由 Agent 读原文判定，机器负责一致执行边界与否决规则。

## 好效果

`examples/` 是完整标注的合成示例，已通过 `bash examples/run_example.sh` 实际运行。同一次运行生成并目检了以下结果：

- 仅场景不同的“方法创新”被归为 `context_transfer_not_method`；数据维度差异仅被表述为 `residual_difference_in_scope`。
- 未验证的关键数据权限触发 `conditional_go` 和优先验证测试；已违反的关键访问条件触发 `no_go_as_designed`。
- 非法关系 `unique` 被定位到具体最近邻和维度，脚本退出 1。
- 列表形式的动态 output contract 和带不确定性的 partial 结果通过检查。

这些是确定性功能测试，不是与基础 Agent 的平台对照或虚构基准提升。可验证的新增价值在于将创新类型纠偏、逐最近邻判断与关键资源否决门联动，并对相同输入稳定复现。
