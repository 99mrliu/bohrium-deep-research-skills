# 五段结论写作规范（interpretation-guide.md）

本文件规定 Agent 如何把 `analysis.json` 的描述性计算与真实材料阅读，写成题面要求的五段可检查结论，外加 `experimental_plan / evidence_and_risks / confirmations`。它只规范写作与证据回链，不新增任何脚本拒绝门槛；`finalize` 的校验规则以 `schemas.md` 为准。

所有数值必须来自 `analysis.json` 的可重跑输出或原始文件回查，不得手算关键统计量后冒充脚本结果，不得编造湿实验测量、重复数、设备型号或机理。

## 0. 统一证据定位格式

每条结论的 `evidence` 至少给一个可回查定位，并带显式 `threshold`：

- 表格：`<文件名>::<sheet>::<列名或单元格范围>` + 行号，例 `samples.xlsx::Sheet1::force_N!B3:B21`。
- 曲线：`<文件名>::<series_id> @ x=<值>`，例 `observations.csv::curve_D @ x=4`。
- 配对：`<文件名>::split=<id>,estimator=<名>`，例 `paired.csv::split_3/estimator_a/estimator_b`。
- 脚本输出：`analysis.json::<JSON 路径>`，例 `analysis.json::curve_envelope.groups[0].held_out_series[3].max_absolute_deviation`。
- 论文：`<文件名> p.<页码>`（页码须用实际提取核对）。
- 每个判定附 **方法 + 阈值 + 命中位置**，例 `(绝对偏离 5 > 3×MAD=3, curve_D@x=4)`。
- 纯定性来源（论文上下文、设备记录）`threshold` 可填 `"not_applicable"`，但必须给 page/sheet/locator；数据结论不得用该值逃避计算阈值。

## 1. 结果趋势（trends）

必备要素：
1. 走势方向（升/降/平/单峰）与量化幅度：OLS slope、起止值与变化量/百分比、峰值。直接引用 `series_summary[*].trend_text` 的方向、slope、R²、区间与起止变化。
2. 所依据区间 `[x_min,x_max]`、对照（同组其他 series 或留一参考）与拟合方式（含截距 OLS 的 R²）。
3. 拟合质量解读：R²≥0.99 近完美线性；0.9–0.99 强线性；0.5–0.9 中等线性、需检查分段；<0.5 弱线性、单一全局线可能掩盖分段结构（如 curve_D 的 R²≈0.8897 正是中段偏移所致）。
4. 多指标/多 series 时逐条给方向与幅度，再给组级共性，不用全段均值掩盖分段。

禁止写法：读数复述（"第 1 点 12.3、第 2 点 13.1…"）；只写"整体上升"而无 slope/区间/拟合；把 slope 当因果效应。

## 2. 异常点（anomalies）

必备要素：
1. 定位到对象维度：series_id，并尽量回链 batch/channel/孔位/时间点（若材料提供）。
2. 异常程度：绝对偏离、scaled deviation（偏离/MAD）、相对包络 `[median−k·MAD, median+k·MAD]` 的位置。引用 `curve_envelope` 的 `max_absolute_deviation` 与逐点记录。
3. 判定阈值与命中方法：`mad_multiplier`、留一 MAD、是否越界；特征筛查命中也列出。
4. **区分真偏移与零 MAD 筛查伪影**：`flag_kind="scaled_outlier"` 才是有尺度意义的越界（如 curve_D 偏离 5=5×MAD）；`flag_kind="zero_mad_only"` 表示该点训练曲线重合、MAD=0、scaled deviation 无定义（如 curve_B/C 在端点的偏离 1/2），只能写"零 MAD 筛查标记，需回查"，不得当成真实异常或与 scaled_outlier 同等排序。
5. 与对照/重复的偏离关系：同组其他 series 在该 x 的范围 vs 该点；先报正常波动（MAD/包络宽度），再说超出多少倍。

禁止写法：把包络内或零 MAD 波动报成真实异常；只写"row 57 异常"而不定位对象；曲线级越界直接断言"这条曲线测错了"。

## 3. 可能原因（cause_candidates）

按证据强度与可检验性排序的候选清单，每条含：
- `statement`：竞争性解释，不是已断言的原因。
- `support`：支持它的数据定位/统计结果（附证据）。
- `opposition`：排除或削弱它的证据，以及哪些候选被什么证据排除（这是与"只给一个机理猜测"的区别）。
- `causal_risk`：相关≠因果风险（如批次与操作员共变、时间漂移与处理共变）。
- `evidence`：可回查定位 + threshold。

候选来源仅限：数据证据 + 材料（论文/脚本/记录）中明示的设备、批次、方法信息。不得编造未出现的机理。至少给两条候选并展示排除过程；无足够证据时如实写"候选不足，留在 uncertainty"，不硬凑。

禁止写法：只给单一机理猜测无排除；把"设备故障"写成结论而材料无任何设备信息支撑。

## 4. 复核步骤（recheck_steps）

拆成第二个人可独立执行的核查动作，每条含 `action`（动作+对象）、`decision_criterion`（预期判据）、`evidence`。类型：
1. 回查具体文件与字段："打开 observations.csv，核对 curve_D 在 x=4/5/6 的 y=23/25/27 与 unit 列"。
2. 复算脚本输出："用同一输入重跑 analyze，核对 curve_D@x=4 的留一 median=18、MAD=1、绝对偏离=5、包络[15,21]"。
3. 核对批次/设备日志（仅当材料提供）："比对批次 B2 所有孔位是否同日同机测量"。
4. 加做对照/平行重复："对异常样本补 3 次平行，若新值落入包络内则原值判为操作误差"。

禁止写法："检查数据质量""复核原始数据"等无对象无判据的空话；步骤依赖材料未提及的仪器/记录。

## 5. 后续实验建议（next_experiments）

每条 = `change`（改动）+ 针对的原因候选/证据缺口 + `distinguishes`（预期能区分什么）+ `evidence`。方向：补对照、在变点/拐点附近加密采样、调参数范围远离饱和区、扩大重复数（当前功效不足处）、更换/校准设备（仅当有设备候选）。配对检验分辨率不足（n=5 最小非零 p=0.0625）时，建议预先增加独立 split 并保持配对，以提高分辨率，而非声称已证明普遍优劣。

禁止写法：与原因清单脱节的泛泛建议（"以后注意操作"）；不说明预期能区分/验证什么。

## 6. 方案/依据/确认三段

- `experimental_plan`：`hypothesis`、`variables`、`controls`、`parameters`（参数范围与默认阈值）、`resources`（设备/材料/时间成本，合成示例注明无湿实验资源）、`steps`、`criteria`（判读标准）。完成标准：实验人员可据此执行或明确知道缺什么。
- `evidence_and_risks`：`assumptions`（假设与边界）、`risks`（风险与异常处置）、`thresholds`（所用阈值与方法）。依据须可回链文献/设备/历史记录。
- `confirmations`：`items`（安全、伦理、设备可用性、专家确认项）+ `note`。无确认时写非空说明对象，不把未经确认的建议写成可执行事实，不声称脚本授予许可。

## 7. 六类要素回指与一致性自查

每条结论至少回指相关者：假设与变量 / 对照设置 / 设备与材料批次 / 时间与成本约束 / 参数范围 / 风险判断。涉及主观判断处写明参考答案、来源定位、可接受范围与不确定性。

提交前自查（不通过则修订结论，而非修改脚本门禁）：
1. 五段与 plan/evidence/confirmations 均非空且相互一致：原因引用的异常/趋势必须出现在对应段；复核对象必须存在于 sources；后续实验针对原因清单中的缺口。
2. 所有数值与 `analysis.json` 一致（偏离、MAD、包络、均值差、p、枚举计数），不四舍五入到改变结论。
3. 零 MAD 标记与 scaled_outlier 分开排序与表述；未检出异常用 `status:"none_detected"` + 筛查范围 + 证据的非空对象。
4. 单位/缺失/重复 QC 在结论中如实交代（引用 `qc_summary`），不把曲线数伪称重复数，不静默换算单位。
5. `case_id` 与原 `output_contract` 保留；诚实 `status`；sources/uncertainty/change_records/limitations 齐全。
