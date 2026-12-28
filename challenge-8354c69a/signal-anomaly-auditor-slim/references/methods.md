# 定量方法与解释边界

本文件定义 `scripts/signal_audit.py` 的计算，不提供任何正式案例的预定结论。

## 1. 观测与逐 series 描述

tidy observations 的必需列是 `series_id,x,y`；`x,y` 必须能解析为有限浮点数才进入数值计算。空 `y` 与非法 `y` 分开记 QC。每 series 同时保留 `n_rows` 和有效 `n`，避免只报有效数而隐藏缺失。

- 单位集：该 series 非空 `unit` 的去重排序集合；多个单位触发 `unit_conflict`。本列视作 y/response 单位，不能臆测为 x 单位。
- 起止变化：在最小和最大 x 都只有一个有效观测时计算 `end_y-start_y`，否则为空。
- OLS：拟合含截距的 `y=a+b*x`，报告 `b` 与 `R²=1-SSE/SST`。`n<2`、x 无变异或 R² 分母为零时相应结果为空；不把 slope 当因果效应。
- 峰值：最大有效 y；并列时 `peak_x` 取最小 x。
- 梯形面积：按 x 排序求 `Σ(x[i+1]-x[i])*(y[i+1]+y[i])/2`。有重复 series-x 时该 series 面积为空并记 QC，不任意选一条重复记录。

## 2. 完全共同 x 网格上的留一曲线包络

若有 `group_id`，每个组独立计算；没有组时只做跨全部 series 的描述性筛查，不能称为组内对照。有重复 x 或无有效点的 series 不进入网格 cohort。

把每个 series 的完整排序 x 元组作为网格指纹，选择包含 series 数最多的指纹 cohort；并列时按网格数值确定性选择。其余 cohort 全部列出。入选数必须至少 4，因此每次留一至少有 3 条训练曲线。不会用逐点交集把缺失曲线悄悄变成“完整曲线”。

对 held-out series `s` 和共同网格每个 x：

1. 取其他 series 在该 x 的 y，计算中位数 `m[-s](x)`。
2. 计算未乘一致性常数的 `MAD[-s](x)=median(abs(y[j](x)-m[-s](x)))`。
3. 下/上包络为 `m±k*MAD`，默认 `k=3.0`，可由 `case.audit.mad_multiplier` 改为正有限数。脚本记录每点的 median、MAD、绝对偏离和是否越界；上下界可直接由记录值复算。
4. `MAD>0` 时报告 `abs(y-m)/MAD`；`MAD=0` 时该值始终为 JSON `null`。零 MAD 点数、非零偏离数及位置单独列出。判定仍按绝对偏离 `>k*0`，但不产生伪 `inf` z。
5. 每条 held-out curve 记录最大绝对偏离及 x；非零 MAD 点另记录最大 scaled deviation。最大绝对偏离不伪装成标准化效应量。

这里的 k 是稳健筛查参数，不是仪器、药物或实验接受阈值。越界只表示相对其他曲线的观测偏离。

## 3. 单 series 特征的留一筛查

对 `peak_y`、`peak_x`、`trapezoid_area`、`start_end_change`、`ols_slope`、`ols_r2` 分别在原分组内筛查。某特征至少有 4 个非空 series 值才计算。held-out 值与由其他值得到的 median/MAD 比较，仍使用同一 k 和零 MAD 规则。

该步骤不是曲线包络的替代品：它可发现峰值或面积异常，也可能看不到彼此抵消的局部偏移。peak_x 与 peak_y 不共享单位；结果不与领域限混用。不同 `group_id` 永不合并成“组内”参考。

## 4. 按 split 配对的精确符号翻转

 paired CSV 必须恰好出现两个 estimator 名称。为消除输入行顺序影响，按 estimator 名称排序，差值方向固定为“排序第一 estimator 减排序第二 estimator”，并写入结果。仅使用每 split 都有两个唯一、有限 metric 的完整对；重复和缺对进 QC。

令差值为 `d[i]`，观测统计量 `T=mean(d)`。`1<=n<=16` 时枚举全部 `2^n` 个 `sign∈{-1,+1}^n`，每个翻转统计量为 `T*=mean(sign[i]*d[i])`，双侧精确：

`p = count(abs(T*) >= abs(T)) / 2^n`

实现仅用 `1e-12` 浮点比较容差；所有翻转（包括观测符号模式和零差值产生的重复统计量）都保留在枚举分母中。结果给枚举数、极端数、p 网格分辨率与最小非零双侧 p。

n=5 时共 32 个翻转，最小非零双侧 p=`2/32=0.0625`，所以该检验不可能得到 p<0.05。这是离散分辨率限制，不是效果不存在。n>16 时结果标为未计算，不自动换成 Monte Carlo、正态近似或非配对检验。

## 5. QC、阈值与因果边界

- 缺失/非法 x 或 y、重复 split-estimator、缺对均保留行号或 split。
- 只有 `case.audit.saturation` 显式给出 `min`/`max` 时才判 `y<=min` 或 `y>=max`；可给全局对象或按 series_id 的对象。没有配置就报告未评估，绝不从观察最大值反推饱和限。
- `replicate_id` 存在时，每 series 少于两个不同非空 ID 报 `replicate_insufficient`；该“2”只是此 QC 的最低可检查数，不是功效保证。无此列则报不可评估。
- 所有自动文本仅描述数值和位置，不断言设备故障、污染、机理或其他原因。Agent 的原因解释必须另有真实材料证据，否则留在 uncertainty/limitations。

## 6. 描述性可读产物（内容增量，不新增门禁）

以下产物只把已计算的数值转成可读文本与结构化摘要，供 Agent 引用；不改变任何数值方法，也不新增 `finalize` 拒绝门槛。

- **逐 series `trend_text`**：由 `series_summary` 已算字段确定性生成。方向按 OLS slope 正/负/零判 increasing/decreasing/flat；slope 为空写"不可计算（n<2 或 x 无变异）"。拟合质量按 R² 分档（≥0.99 近完美线性、≥0.9 强线性、≥0.5 中等线性需查分段、<0.5 弱线性可能掩盖分段、空为不可评估）。起止段给 start/end 的 x/y 与变化量；start_y 非零时附变化百分比；端点 x 不唯一时写起止变化不可计算。再给峰值 y@x 与梯形面积。QC 尾注列出缺失/非法行数、重复 x（面积留空）、单位冲突或单位未知。n=0 时只写"无有效点，趋势不可计算"。数值用 `%.6g`，空值写 `null`。
- **趋势 finding**：每 series 一条 `id="trend:<group>:<series_id>"`，text 即 `trend_text`，evidence 指向 observations 的 series 列，threshold 记 OLS 拟合方法与 slope/R²，注明"描述性拟合，无领域接受阈值"。`descriptive_findings` 顺序为趋势 finding + 包络 finding + 配对 finding；`anomalies` 仍只取 `envelope:` 前缀，趋势条目不混入异常。
- **富上下文包络 finding**：在原最大绝对偏离基础上，text 与 evidence.threshold 增加留一 median、MAD、包络上下界、观测值、scaled deviation、越界点数/总点数、零 MAD 点数。`flag_kind` 按最大偏离点的 MAD 分类：MAD=0 为 `zero_mad_only`（训练曲线重合、scaled 无定义，是筛查伪影），否则 `scaled_outlier`。零 MAD 时 text 写 `scaled deviation null (MAD=0)`，绝不产生 inf。
- **`qc_summary`**：镜像结构化 `qc` 列表，给按 code 的计数 `counts`、可读 `notes`（每条含 series/行/x/单位等定位）与 `total`。覆盖 saturation_not_assessed、replication_not_assessable、missing_unit、unit_conflict、duplicate_series_x、replicate_insufficient、explicit_saturation_limit_reached、缺失/非法 x/y、missing_series_id、series_group_conflict、配对相关 code。只复述 QC，不新增判定。
- **配对 finding 增补**：text 与 evidence 增加逐 split 差值 `per_split_differences`（split+difference）与差值方向；均值差、精确 p、极端/枚举计数与分辨率限制保持不变。
