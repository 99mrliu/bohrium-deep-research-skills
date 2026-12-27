# 保真协议与复核清单（r2）

## 记录级证据

每个输入单元在 `source_cells.jsonl` 中有 `(source_row, column, raw)`；每个受规则约束的单元在 `cell_ledger.jsonl` 中有 raw、action、解析/换算元数据、LOD 限值、QC 和 review。`source_row` 是解码后 CSV 的 1-based 记录序号（表头为 1）；完全空记录被跳过并计入 `blank_records_skipped`，不改变其他行的序号。原始字节哈希先于任何解码记录，不能用清洗后的哈希替代。`run_manifest.json` 另存输入前 16 字节、换行计数、编码/分隔符证据、规则与脚本 SHA-256、未配置列和规则注释。

## 可逆与不可逆的边界

CSV 序列化、BOM 移除和 Decimal 单位换算会改变表示形式；可逆性通过 raw 字面、原始字节 SHA-256、scale/offset 和逐单元台账保留，而不是声称整个文件字节可逆。科学计数法的指数、Decimal tuple 指数和有效位只作表示证据，不代表增加测量精度。未知编码、单位、日期语义、数值分组或缺失含义时不做“大概率修复”。

## 缺失、异常、重复的决策表

| 情形 | 默认动作 | 必须留下 |
|---|---|---|
| 字典声明的缺失 token | 派生值为空并分类 | 原 token、原因、字段和行号 |
| 真值 0 | 作为观测值解析 | 原字面和 Decimal 值 |
| 数值 0 但单位缺失/哨兵 | 进入 review，不当目标单位零 | 原单位、原值和错误原因 |
| 规则声明的 `unit_column` 不在表头 | 结构失败（2），不猜目标单位 | 错误信息、failed result |
| `<0.25` LOD | 标记 below_lod，限值换算到目标单位另存 | 原 token、raw 限值、换算后限值；不插补 |
| `<LOD` 符号限值 | 标记 below_lod，限值保留 `LOD` 字面 | 原 token、符号限值；不生成数值或 LOD/2 |
| 非有限/非法数值 | 派生值为空，review | 错误原因和原值 |
| QC 越界（inclusive 界限内不标） | flag，保留记录 | 转换值、界限、flag |
| 精确或规范等价重复 | 按原始记录哈希选代表，归档其余 | 规范化 key、组 ID、source_row、保留行、payload 哈希 |
| 工单允许的规范化/容差内重复 | 归档冗余表示，保留原始字面证据 | 目标单位、差异列、显式容差、代表哈希 |
| 主键缺失 | 不互相去重，全部保留并 review | 原 key、source_row、组 ID |
| 冲突重复 | 全部保留并 quarantine | 组 ID、payload 差异、review |

## 单位与仿射规则

- 绝对量的中心值、区间端点：`value*scale+offset`。
- `±` 不确定度（pm）、`quantity_kind: pm` 整列（含裸标量）与显式 `quantity_kind: difference/delta` 的宽度：只乘 `scale`，不加 `offset`，并记录 `offset_ignored_for_interval_or_pm`。
- 区间倒置、负 pm 进入 review；LOD 限值按绝对量换算且不应用 QC。
- 目标单位一致才可恒等；除此之外每个已见单位必须有规则中的显式换算。单位列（或固定 `unit`）缺失/哨兵时数值 0 也进入 review。
- `compare_normalized:true` 时：数值用 Decimal 规范化比较；作为 `unit_column` 的列按派生目标单位比较；缺失按 status/reason；LOD 按限值/字面；其他列完全一致。近似容差只作用于显式列出的数值列。

## 统计与图表的最低声明

已发表 aggregate 表的行不自动等于独立实验单位。`analysis_readiness.json` 只报告可用单元数、目标单位、QC/ review 行数和假设限制；不计算总体参数。图表选择优先展示字段级缺失、QC 和转换计数；分布图、误差条和统计检验必须另行有观测单位、误差语义和独立性的依据。`chart_spec.json` 是可复核的规格，不是渲染图或虚构数据。

## 交付前人工/Agent 检查

1. 对照 workorder 逐项检查 rules 中每一列、单位、缺失 token、LOD 前缀、QC 界限、quantity_kind 和主键，无法定位依据的项目删除并写 review。先运行 `inspect_case.py` 读实际输入，再运行 `check_rules.py` 看单位/哨兵/预跑 review。
2. 检查 `quality.json` 的 `input_rows = cleaned_rows + archived_exact_duplicate_rows`（后者含明确规范化等价冗余），且 quarantine 不再加到总行数；所有 cleaned/archive 的 `__source_row` 非空且唯一，并与 `source_cells.jsonl` 一致；`blank_records_skipped` 与 manifest 一致。
3. 抽查至少一个前导零 ID、一个真值 0、一个缺失、一个数值 LOD 与一个符号 LOD、一个科学计数法和一个单位换算单元；核对 raw 与派生列。`<LOD` 不得变成 0 或 LOD/2。
4. 若有温度/温差/不确定度，确认 interval/absolute 应用 offset、difference/pm 不应用 offset；区间不倒置、pm 非负；若交换输入行顺序，科学行内容和组计数不变。
5. 运行独立 verifier（当前 28 项），确认单元计数、行血缘、仿射算术、LOD 语义、单位/类型一致性、QC、重复处置及规范化等价重算、质量报告/分析准备度对账、输入/规则哈希全部通过；篡改任一候选值必须使 verifier 非零。
6. 回读 result，确认 case_id、contract 全字段非空、来源、不确定性、变化、摘要和真实 status；`verify PASS` 不等于科学真实性，也不证明原始发表数据正确。

## 失败复现

以下均应退出 2、写 `status=failed` 的 result，并清除同目录旧的成功表格/质量/ledger 文件：输入哈希不符、规则 JSON 损坏、规则含未知键、规则引用不存在列或 `unit_column`、空表/仅表头、重复或空表头、参差行、不可严格解码或解码后含 NUL/U+FFFD/非法控制字符。未知单位、非法数值、缺单位零、倒置区间、负 pm 不中止其他字段，但进入 review、整体 partial（退出 0，verifier 检查产物）。
