# 可复核算法与边界

## 1. 决策单位与事实范围

本实现不实际做实验，也不构造来源账本或状态机。每个 evaluation 是一条“参数点 + 响应 evidence basis + prospective evaluation cost/time + supplied round”。程序只验证算术、有限域、资源路径和明确决策规则。

候选身份只做确定性的接口规范化：按 `plan_id,candidate_id,id,version` 顺序解析，重复 resolved ID 拒绝；version-only 同时填充两个字段，ID-only 以 ID 作为 identity version。响应 map 和 observation 的 `plan_id` 均指 resolved ID，不猜测冲突别名。

事实优先级：

1. 实际 case/task/附件文件与其 SHA-256；
2. Agent 从文件读取并定位的方法、阈值、历史 measured 值；
3. 明示的 prospective assumption；
4. 未测 null；
5. synthetic 仅限回归例。

前两类中的 historical measured 仍由 Agent 正确转录；程序强制 source ref 和 hash，但不能代替语义评审。绝不会把第 3/4/5 类改写成实测。

## 2. 有限域与确定性子集

range 域大小为：

```text
q = floor((max-min)/step)
N = q+1
x_k = min + k*step, k=0...q
```

要求 `max>=min`、`step>0`，所有决策 Decimal 上下文精度为 60。max 不对齐时只保留不超过 max 的网格，max 本身不偷偷加入。

候选点必须在网格/enum 内。对每个域按名称排序，再构造 mixed-radix index。全域大小是各域 size 的积：

- `N <= cap`：按 index 0...N-1 完全枚举；
- `N > cap`：先保留三个候选 seed，再以 `[0,N-1]` 等分数位置选 systematic indices，重复后固定整数对角步长补齐并排序；
- cap、seed、选择方法、index list 的 SHA-256、examined/total 均进入 trace。

该策略有边界、可复跑并保留候选/覆盖位置，但不是低差异序列最优性证明，更不能从 capped subset 不存在可做点推出全域不存在。

硬约束以 AND 处理，支持 `==,!=,<,<=,>,>=,in,not_in`。违规点不进下一轮候选。候选逆约束不会被“修复”；安全冲突只报告和停，不自动放宽。

## 3. Decimal 成本和 resource path

单项校验：

```text
subtotal_i == unit_price_i * quantity_i
total_cost == sum_i subtotal_i
```

数量、价格、小計、成本、天数均有限且适用项非负，币种一致。没有 Float epsilon 代替精确相等；0.1+0.2 的 JSON float 表示也先经 `str` 转 Decimal，正式推荐字符串。

按 round、canonical parameters、observation_id 排序 evaluations。先基于**当前 admitted path**计算比较算术，再决定是否接纳：

```text
Wc_r = C_(r-1) + evaluation.total_cost
Wt_r = T_(r-1) + evaluation.est_days
admit = (Wc_r <= budget_cap) and (Wt_r <= deadline_days) and 无硬约束违规
C_r = Wc_r, T_r = Wt_r   若 admit=true
C_r = C_(r-1), T_r = T_(r-1)   若 admit=false
```

硬约束违规或资源超支的观测保留在 trace，带自身成本、`admitted=false`、`would_be_cumulative_*` 和排除原因，但不进入 selection，也不增加 planned cumulative cost/days 或扣减 remaining resources；后续较便宜的 evaluation 仍按未变的路径独立判断。全部已列比较的简单成本总和另记为 `all_listed_evaluations_would_be_cost`，不得解释为 planned expenditure。预算是规划路径而非实际支付；不能把耗尽说成最优收敛。同一点重复/replicate 每次只有在 admitted 时才累计，防止免费重复，也防止把被拒比较冒充支出。

新点还须满足 remaining budget/days 和 batch 中先前预留下一点成本/时间。若没有 per-point model，停止码为 `missing_evaluation_cost_model`，不是假设零成本。

## 4. 缺失响应与多目标 Pareto

只有 admission 成功且**所有 response metrics 都有数值**的 observation 才进入 response Pareto/utility。已接纳但不完整的观测仍累计资源并列在 `unranked_missing_responses`；被拒观测不累计资源。这样不会让低成本缺响应点凭缺省最优值压过真实点。

对响应 m、成本 C、时间 T 组成目标向量。每项有方向及 tolerance。A dominates B 当且仅当：

1. 对每个目标，A 不比 B 差超过 tolerance；
2. 至少一个目标 A 比 B 好超过 tolerance。

以 maximize 为例：若 `A_m < B_m - tol_m`，则 A 不可能 dominate B；若 `A_m > B_m + tol_m`，记严格改进。minimize 反向；成本/时间分别使用 scalarization 的 tolerance。

代码删除当前非支配层后迭代得到 Pareto layer 1、2……；`dominators` 显式记录每个点所有支配者。容差关系可能非传递，因此实现保留一个确定性 fallback，避免环导致无 frontier；该限制要求谨慎设 tolerance，不能把层号解释成统计置信度。

## 5. 显式归一化与 weighted regret

Pareto 不做隐藏加权和。为了从多个已给观测中给一条确定建议，另计算透明 utility。对当前所有 eligible observations，在每个目标的最小/最大实测或情景区间：

```text
maximize benefit = (x-min)/(max-min)
minimize benefit = (max-x)/(max-min)
constant target benefit = 1
regret = 1-benefit
normalized_weight_j = raw_weight_j / sum(raw_weights)
utility = 1 - sum_j normalized_weight_j * regret_j
```

每个目标的 range、每个 observation 的每项 regret 和 utility 都写入 trace。最大 utility 胜出；并列按 cost、est_days、canonical point key、observation_id 决定。

限制：每轮新增极值可改变 normalization，因此跨轮 utility 比较只作明确启发式；权重由 Agent/用户给出，不是代码发现的科学重要性；Pareto front 与 utility winner 可能不同，二者都保留。

## 6. 下一轮 maximin

本实现不预测响应。下一批只从未出现过的、硬约束可行的、资源可负担的点选择。

range 因子：`(x-min)/(max-min)`；单值域为 0。enum 用排序后的 level index/(levels-1) 只作几何间距。两个坐标向量欧氏平方距离：

```text
d2(x,y) = sum_f (x_f-y_f)^2
score(x) = min_{a in anchors} d2(x,a)
```

anchors 为所有已列 observation 参数和本批先选点；最大 score 入选。完全无 anchors 时使用距归一化中心距离作为确定性初始规则。并列 canonical point key 最小。每选一点都加入 anchors，因此 batch 内也有空间填充，而非取同一个最大值点。

下一批 responses 表示为 `unmeasured_no_surrogate_prediction` 和 `unknown_until_actual_measurement`。没有 Gaussian process、随机 forest、线性模型或伪“预测最优值”，所以不需要虚构训练样本量、误差或不确定度。

## 7. Stopping 规则和意义

最终只能有一个 primary stop code，但 codes/reasons 可保留兼容列表。优先级大致为：

1. 无可行点：全域完全枚举时 `no_feasible_point`，否则 `no_feasible_point_in_bounded_subset`；
2. weighted best 的全部 measured targets 达到容差：`quality_targets_met`；
3. 最近 `stable_rounds+1` 个连续 supplied rounds 都可评分、best utility 极差 <= `min_utility_gain` 且 best basis 全 measured：`utility_stable`；
4. supplied last round >= `max_rounds`：`max_rounds_reached`；
5. 若前面未停，construct next batch；成功则 `awaiting_next_round`；
6. 成本模型缺失、budget/deadline 不足、全域/子集无未测点分别给明确 code。

prospective/synthetic 数值即使达到 target 也只会得到 scenario stopping，不是 measured `quality_targets_met`；也不会触发 measured stability。缺完整响应不会触发 utility 稳定。

`awaiting_next_round` 意味着需要返回新实测结果，不意味着失败；如果没有 measured eligible observation，result 仍 partial。`max_rounds_reached` 也不是统计收敛。

## 8. Result 状态和动态字段

完成只针对 planning/search artifacts。任何以下情况都强制 partial：

- synthetic fixture，或 eligible ranking 含 non-measured basis，或没有 measured best；
- 无可行点、下一点成本模型缺失、预算/deadline 阻断；
- PDF 抽取失败/空；关键假设、变量、对照、步骤、响应、批次协议、风险或确认仍有 TODO/EMPTY；
- source locator 未落地；
- 动态 required field 无已知 handler。

即使 `complete`，计划仍包含 `completion_scope=machine_checkable_planning_and_search_only_not_experimental_completion` 和 approval gate。

结果未知动态字段为：

```json
{"status":"partial","reason":"No handler for dynamic required field ...; not silently invented."}
```

避免 schema 漂移时漏字段，也避免编造语义。required fields 的字符串数组、`name/field/key` 对象数组和字段名 map 在 early partial 与最终 run 使用同一规范化，且都保留 `case_id` 与重复拒绝。

## 9. SVG 与复现

SVG 由字符串直接生成，无第三方绘图依赖：

- 左图：prospective cost 对第一个 response metric；颜色是 Pareto layer；虚线连 supplied chronological observations；垂直红线是 budget cap；
- 右图：各 supplied round 的 best weighted utility；
- 底部：stop、examined/total/feasible、next count、cumulative cost/cap；synthetic 有顶部大字警示。

缺值不绘制也不正常化为零。SVG 的显示 float 不影响 Decimal 决策。输出按 sort_keys、固定缩进、无当前时间戳生成；同输入/spec 下五个产物逐字节一致，与调用当前目录无关。来源在交付物中使用 basename、稳定材料根相对路径或规范中显式给出的便携 locator；`source_id`/`kind`/SHA-256 保持身份。运行时 `_resolved_path` 只用于后续哈希门禁并从交付物剔除，PDF 抽取文本路径也记为 work 相对路径。

## 10. 不可作的结论

- 不证明某参数是因果最优、机制成立、具有统计显著性或对未来批次可复现；
- 不宣称 capped subset 之外没有更优点；
- 不把 prospective 资源输入说成真实机时/物料到货/vendor quote；
- 不把 Pareto tolerance 当测量误差方程，不把 weights 当 uncertainty；
- 不从 enum 编号推断类别大小关系；
- 不自动解决复杂互斥、材料相容性、伦理、安全或设备故障；
- 不把 synthetic example 当正式 benchmark、增益证据或官方答案。
