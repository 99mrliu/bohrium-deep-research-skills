# Reconciliation 复核协议

## 三层证据分工

- **原始层**：case、表格字节、数据字典和 workorder；只读并哈希。
- **候选层**：candidate、excluded、quarantine 和派生字段；可以接受下游检查，但不把执行器的 observations 当作独立证明。
- **断言层**：audit_verdict 中每一条 expected/observed/pass；任一失败必须回到规则或候选层排查。

## 必查不变量

1. `candidate + excluded` 的 source_row 集合恰好等于原始数据行；quarantine 的 source_row 是 candidate 子集。
2. 所有原始列逐字不变，前导零 ID 和原始缺失 token 仍可回查。
3. 每个声明缺失 token 都有对应原因；没有声明的 `0`、`0.0` 不得被记为缺失。单位缺失/哨兵不能因数值是 0 而被转换为目标单位的可用零。
4. 数值转换使用 Decimal；LOD 的 value 为空且 limit 保留；`±` 部分不加 offset，区间端点按绝对量转换。
5. QC flag 由转换值和界限重算，不能由执行器日志直接复制；flag 不意味着删行。
6. 重复组 key 只由规范化 key 决定，与输入排列无关；精确副本和冲突组采用不同成员策略，冲突不得静默多数票。
7. quality 的每个计数能从实际 CSV/review queue 重算，result 的 artifacts 哈希与文件一致，contract 声明字段全部存在。

## 复核记录怎么写

每个 review 项至少给出 operation、source_row 或 group_id、column（如适用）、raw 和 issue。报告须区分“已完成且有 QC flag”和“未完成/需人工确认”。不要用“数据已清洗干净”代替逐项证据；不要用 hash/audit PASS 证明原始科学结论。

## 统计与图表交付

本 Skill 只输出 `analysis_contract.json`：说明 aggregate 行的观察单位未被假定、未插补、未做总体推断，并建议从 quality.json 绘制缺失/QC 计数条形图。若正式任务另要求统计或图，Agent 应在候选表和工单允许的范围内另算，记录观察单位、缺失处理、QC 排除规则和不确定度语义；不能用本 Skill 的质量计数冒充实验结果。
