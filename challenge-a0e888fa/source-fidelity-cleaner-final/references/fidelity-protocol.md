# 保真协议与复核清单

## 记录级证据

每个输入单元在 `source_cells.jsonl` 中有 `(source_row, column, raw)`；每个受规则约束的单元在 `cell_ledger.jsonl` 中有 raw、action、解析/换算元数据、QC 和 review。`source_row` 是解码后 CSV 的 1-based 行号（表头为 1）。原始字节哈希先于任何解码记录，不能用清洗后的哈希替代。

## 可逆与不可逆的边界

CSV 序列化、BOM 移除和 Decimal 单位换算会改变表示形式；可逆性通过 raw 字面、原始字节 SHA-256、scale/offset 和逐单元台账保留，而不是声称整个文件字节可逆。科学计数法的指数、Decimal tuple 指数和有效位只作表示证据，不代表增加测量精度。未知编码、单位、日期语义、数值分组或缺失含义时不做“大概率修复”。

## 缺失、异常、重复的决策表

| 情形 | 默认动作 | 必须留下 |
|---|---|---|
| 字典声明的缺失 token | 派生值为空并分类 | 原 token、原因、字段和行号 |
| 真值 0 | 作为观测值解析 | 原字面和 Decimal 值 |
| 数值 0 但单位缺失/哨兵 | 进入 review，不当目标单位零 | 原单位、原值和错误原因 |
| `<` LOD | 标记 below_lod，保存限值 | 原 token、限值；不插补 |
| 非有限/非法数值 | 派生值为空，review | 错误原因和原值 |
| QC 越界 | flag，保留记录 | 转换值、界限、flag |
| 精确重复 | 按原始记录哈希选代表，归档其余 | 规范化 key、组 ID、source_row、保留行 |
| 工单允许的规范化/容差内重复 | 归档冗余表示，保留原始字面证据 | 目标单位、差异列、显式容差、代表哈希 |
| 主键缺失 | 不互相去重，全部保留并 review | 原 key、source_row、组 ID |
| 冲突重复 | 全部保留并 quarantine | 组 ID、payload 差异、review |

## 统计与图表的最低声明

已发表 aggregate 表的行不自动等于独立实验单位。`analysis_readiness.json` 只报告可用单元数、缺失/QC 状态和假设限制；不计算总体参数。图表选择优先展示字段级缺失、QC 和转换计数；分布图、误差条和统计检验必须另行有观测单位、误差语义和独立性的依据。`chart_spec.json` 是可复核的规格，不是渲染图或虚构数据。

## 交付前人工/Agent 检查

1. 对照 workorder 逐项检查 rules 中每一列、单位、缺失 token、QC 界限和主键，无法定位依据的项目删除并写 review。
2. 检查 `quality.json` 的 `input_rows = cleaned_rows + archived_exact_duplicate_rows`（后者含明确规范化等价冗余），且 quarantine 不再加到总行数；所有 `__source_row` 必须非空且唯一。
3. 抽查至少一个前导零 ID、一个真值 0、一个缺失、一个 LOD、一个科学计数法和一个单位换算单元；核对 raw 与派生列。
4. 若有温度/温差/不确定度，确认 offset 只用于绝对量、区间不倒置、pm 非负；若交换输入行顺序，科学行内容和组计数不变。
5. 运行独立 verifier，确认单元计数、派生值、仿射算术、QC、重复处置、输入/规则哈希全部通过；篡改任一候选值必须使 verifier 非零。
6. 回读 result，确认 case_id、contract 全字段、来源、不确定性、变化和真实 status；verify PASS 不等于科学真实性。
