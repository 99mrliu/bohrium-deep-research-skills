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

## 6. 数值声明核验与阻断 QC

`finalize` 读取 Agent 声明的 `claims`，从 `analysis.json` 重算 LOO 点绝对偏离、
配对精确 p/均值差/split 数、series 特征或 QC code。声明值与计算值在明确容差内
一致才记 verified；文本看起来合理不能代替数值一致。核验结果保存在
`result.verification`，不生成新的科学数据。

单位冲突、同 series 跨组、重复 series-x、非法/缺失 x/y、重复/缺配对行、非法
估计器集合与非法审计参数进入 `blocking_qc_codes`，阻止 success。这样避免分析
本身有结构性问题却只靠限制说明获得完成状态。显式饱和、重复不足和未评估饱和
不属于自动阻断项，但必须由 Agent 在结论中披露其解释边界。
