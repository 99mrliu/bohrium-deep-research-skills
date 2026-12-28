---
name: signal-anomaly-auditor
description: "对实验趋势、曲线异常和配对估计器差异做可复核的定量信号审计；有观测表、曲线或 split 指标时使用，不用于纯文献综述或无数据的因果设计。"
---

# Signal Anomaly Auditor

## 边界

把观测信号、显式阈值与解释分开。输出是描述性复核，不把离群自动命名为设备故障，不在无数据时设计因果结论。纯文献综述、无观测数据的机制讨论或因果设计不要触发本 Skill。

核心检查是：**共同网格留一曲线包络、按 split 配对的精确符号翻转、逐字段样本量/阈值/单位审计，以及对数值声明的独立重算核验**。不要退化为只报全局均值、未配对检验或通用统计流水线。

## 输入适配（先读真实材料）

官方运行材料位于 `/input/case.json`、`/input/task.md` 及其他真实文件。先盘点文件、表头、sheet、单位和缺失，再生成 tidy CSV；不要预制任何案例答案。

1. **197 raw bending traces + workbook/MATLAB**：每条 trace 保留 `series_id,x,y`，把 workbook/MATLAB 中的批次、通道、单位和重复映射到可选列。记录原文件、sheet/变量和行号到来源说明；不能读取的专有格式要标为限制，不能猜测。至少 4 条完全同网格曲线才做 LOO 包络。
2. **5 split × 2 estimator Iris**：把每行整理为 `split,estimator,metric`，同一 split 的两个 estimator 才配对。恰好枚举 32 个符号翻转；明确双侧最小非零 p 为 0.0625，不能写成 p<0.05，也不能改成独立样本检验。
3. **Cefixime 12 sheet + paper**：逐 sheet 检查曲线、单位、重复与缺失，按实验结构设置 `group_id`，不 pooled 全局统计冒充组内对照。paper 只提供可定位的上下文或阈值；结论必须同时定位数据列/sheet/x 与论文页码（若使用），不把论文结论冒充本数据结果。

## 三阶段运行

脚本仅依赖 Python 3 标准库，所有路径均从命令行传入。工作目录为 `/app/work`，最终结果为 `/app/output/result.json`。

```bash
SKILL_DIR=/path/to/installed/skill
python3 "$SKILL_DIR/scripts/signal_audit.py" init \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output/result.json

python3 "$SKILL_DIR/scripts/signal_audit.py" analyze \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output/result.json \
  --observations /app/work/observations.csv \
  --paired /app/work/paired.csv

python3 "$SKILL_DIR/scripts/signal_audit.py" finalize \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output/result.json \
  --conclusions /app/work/conclusions.json
```

`--paired` 可省略。`init` 必须首先写 `partial`；`analyze` 写 `/app/work/analysis.json` 和仍为 `partial` 的结果草稿；只有 `finalize` 合并 Agent 阅读真实材料后撰写的结论。字段语义与示例见 [references/schemas.md](references/schemas.md)，算法见 [references/methods.md](references/methods.md)。

`conclusions.json` 的 `contract_fields` 必须填写题面规定的全部五段：`trends`、`anomalies`、`cause_candidates`、`recheck_steps`、`next_experiments`，并填 `experimental_plan`、`evidence_and_risks`、`confirmations`。趋势写方向、幅度、区间和拟合/对照；异常写对象、偏离量、阈值和重复/批次关系；原因按支持与反对证据排序且保留相关非因果风险；复核与后续实验写具体对象、动作、判据、变量、对照、资源和预期区分什么。未检出异常时用含 `status:"none_detected"`、筛查范围和证据的非空对象表示，不能编造异常；无专家确认时 `confirmations` 用非空说明对象表示。每段条目带可回查 evidence，不能仅把自动描述复制成原因结论。

另用顶层 `claims` 声明可由脚本重算的定量主张，例如 `{"kind":"loo_point","series_id":"curve_D","x":4,"expected_absolute_deviation":5.0}` 或 `{"kind":"paired_test","expected_two_sided_p":0.0625,"expected_mean_difference":0.05,"expected_n_splits":5}`。脚本把 claims 与 `analysis.json` 独立比对，结果写入 `verification`；不一致时禁止 success。还支持 `series_feature` 与 `qc_present`。没有 claims 不会伪造核验通过，只报告 `checked_claim_count: 0`。

## 审计规则

- 每 series 报告有效 `n`、缺失、单位集、起止变化、OLS slope/R²、峰值、峰值 x 和梯形面积；缺单位就是未知，不补猜。
- 曲线 LOO 只选最大规模的**完整且完全相同 x 网格 cohort**，逐 held-out curve 用其余曲线逐 x 计算 median/MAD。默认 `mad_multiplier=3.0` 只是可配置的计算筛查阈值，不是领域接受限。MAD=0 时 `scaled_deviation=null`，单独报告非零偏离，绝不生成 inf。
- 特征筛查也在组内逐 series 留一，至少 4 个可用特征值。`group_id` 存在时不得跨组构造所谓组内对照。
- paired 数据仅接受两个 estimator、每 split 各一个有限 metric；`n<=16` 枚举全部 `2^n` 符号翻转，检验统计量为均值差，双侧按绝对值至少同样极端计数。`n>16` 不偷换渐近 p。
- 缺失、非法数值、重复 x、显式饱和限触达、单位冲突和 `replicate_id` 不足进入 QC。没有显式饱和限时写 `saturation_not_assessed`；没有重复列时写不可评估，不把曲线数伪称重复数。
- 每条 Agent 结论必须有非空 `evidence`：已声明 source file、列/series/x/split 或文档定位，以及 threshold。纯定性来源的 threshold 可填 `not_applicable`，但数据结论不能用该值逃避计算阈值。
- 保留原 `case_id` 和完整原始 `output_contract`。合同无法完整解析时保留原文并保持 `partial`。请求 `success` 时，任何合同字段缺失/空字符串/空数组/空对象都会使 `finalize` 非零退出并回退为 `partial`，不得假完成。
- 单位冲突、同 series 跨组、重复 series-x、非法/缺失 x/y、重复或缺配对行、非法估计器集合和非法审计参数会进入 `blocking_qc_codes`，有任一项就不能声称 success。默认 MAD 参数只用于保留可检查的 partial 分析，不掩盖坏配置。
- `sources`、`uncertainty`、`change_records`、`limitations` 始终保留。`partial` 与 `unable_to_determine` 要说明缺口；`success` 只表示合同和证据校验通过，不表示异常已有因果解释。

`example/` 是“合成示例，非正式案例结果”，仅用于验证运行契约和数值方法，不可移作任何正式案例的答案。

## 自查与回归

```bash
python3 "$SKILL_DIR/tests/test_signal_audit.py"
```

回归覆盖成功与重复运行确定性、claims 真假值、单位/分组冲突、非法参数、坏合同、饱和、重复配对和未知 claim 类型。
