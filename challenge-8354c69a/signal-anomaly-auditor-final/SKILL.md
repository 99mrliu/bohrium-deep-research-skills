---
name: signal-anomaly-auditor
description: "对实验趋势、曲线异常和配对估计器差异做可复核的定量信号审计；有观测表、曲线或 split 指标时使用，不用于纯文献综述或无数据的因果设计。"
---

# Signal Anomaly Auditor

## 边界

把观测信号、显式阈值与解释分开。输出是描述性复核，不把离群自动命名为设备故障，不在无数据时设计因果结论。纯文献综述、无观测数据的机制讨论或因果设计不要触发本 Skill。

核心检查是：**共同网格留一曲线包络、按 split 配对的精确符号翻转、逐字段样本量/阈值/单位审计**。不要退化为只报全局均值、未配对检验或通用统计流水线。

## 输入适配（先读真实材料）

官方运行材料位于 `/input/case.json`、`/input/task.md` 及其他真实文件。先盘点文件、表头、sheet、单位和缺失，再生成 tidy CSV；不要预制任何案例答案。三个固定案例族的逐族整理配方见 [references/case-adapters.md](references/case-adapters.md)。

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

`--paired` 可省略。`init` 必须首先写 `partial`；`analyze` 写 `/app/work/analysis.json` 和仍为 `partial` 的结果草稿；只有 `finalize` 合并 Agent 阅读真实材料后撰写的结论。字段语义与示例见 [references/schemas.md](references/schemas.md)，算法见 [references/methods.md](references/methods.md)，五段写作规范见 [references/interpretation-guide.md](references/interpretation-guide.md)，三案例族输入配方见 [references/case-adapters.md](references/case-adapters.md)。

`analyze` 的描述性产物除逐 series 统计、留一包络、特征筛查、配对精确检验、结构化 QC 外，还生成：每 series 可读 `trend_text`（方向/幅度/区间/拟合）、逐 series `trend:` 趋势 finding、富上下文包络 finding（median/MAD/包络/scaled 偏离与 `flag_kind`）、可读 `qc_summary`（按 code 计数 + notes）、配对 finding 的 `per_split_differences`。这些只描述观测，不给原因，也不新增任何拒绝门槛。

`conclusions.json` 的 `contract_fields` 必须填写题面规定的全部五段：`trends`、`anomalies`、`cause_candidates`、`recheck_steps`、`next_experiments`，并填 `experimental_plan`、`evidence_and_risks`、`confirmations`。趋势写方向、幅度、区间和拟合/对照；异常写对象、偏离量、阈值和重复/批次关系；原因按支持与反对证据排序且保留相关非因果风险；复核与后续实验写具体对象、动作、判据、变量、对照、资源和预期区分什么。未检出异常时用含 `status:"none_detected"`、筛查范围和证据的非空对象表示，不能编造异常；无专家确认时 `confirmations` 用非空说明对象表示。每段条目带可回查 evidence，不能仅把自动描述复制成原因结论。

## 五段结论写作与一致性（详见 interpretation-guide.md）

把 `analysis.json` 的描述性计算与真实材料阅读写成五段可检查结论，每段最低要素：

1. **trends**：方向 + 量化幅度（slope/起止变化/峰值）+ 区间 + 对照 + 拟合方式与 R² 解读；引用 `trend_text`，禁止读数复述。
2. **anomalies**：对象定位（series，尽量回链 batch/channel）+ 偏离程度（绝对/scaled/包络位置）+ 阈值 + 与对照/重复关系；按 `flag_kind` 把 `scaled_outlier` 与 `zero_mad_only` 分开排序，零 MAD 伪影不当真实异常。
3. **cause_candidates**：按证据强度与可检验性排序，每条含 support/opposition/causal_risk/evidence；至少两条并展示排除过程，候选仅限数据 + 材料明示信息，不编造机理。
4. **recheck_steps**：第二个人可执行的动作 + 对象（文件/sheet/行/series/x）+ 判据；禁止"检查数据质量"式空话。
5. **next_experiments**：改动 + 针对的原因候选/证据缺口 + 预期区分什么；配对分辨率不足时建议增加独立 split 而非声称已证普遍优劣。

`experimental_plan` 含 hypothesis/variables/controls/parameters/resources/steps/criteria；`evidence_and_risks` 含 assumptions/risks/thresholds；`confirmations` 含 items/note，无确认时写非空说明对象。

一致性自查（修订结论而非修改脚本门禁）：五段与 plan/evidence/confirmations 相互一致（原因引用的异常/趋势须出现在对应段、复核对象须存在于 sources、后续实验针对原因缺口）；所有数值与 `analysis.json` 一致；单位/缺失/重复 QC 引用 `qc_summary` 如实交代；保留 case_id 与原 output_contract、诚实 status、sources/uncertainty/change_records/limitations。

## 审计规则

- 每 series 报告有效 `n`、缺失、单位集、起止变化、OLS slope/R²、峰值、峰值 x 和梯形面积；缺单位就是未知，不补猜。
- 曲线 LOO 只选最大规模的**完整且完全相同 x 网格 cohort**，逐 held-out curve 用其余曲线逐 x 计算 median/MAD。默认 `mad_multiplier=3.0` 只是可配置的计算筛查阈值，不是领域接受限。MAD=0 时 `scaled_deviation=null`，单独报告非零偏离，绝不生成 inf。
- 特征筛查也在组内逐 series 留一，至少 4 个可用特征值。`group_id` 存在时不得跨组构造所谓组内对照。
- paired 数据仅接受两个 estimator、每 split 各一个有限 metric；`n<=16` 枚举全部 `2^n` 符号翻转，检验统计量为均值差，双侧按绝对值至少同样极端计数。`n>16` 不偷换渐近 p。
- 缺失、非法数值、重复 x、显式饱和限触达、单位冲突和 `replicate_id` 不足进入 QC。没有显式饱和限时写 `saturation_not_assessed`；没有重复列时写不可评估，不把曲线数伪称重复数。
- 每条 Agent 结论必须有非空 `evidence`：已声明 source file、列/series/x/split 或文档定位，以及 threshold。纯定性来源的 threshold 可填 `not_applicable`，但数据结论不能用该值逃避计算阈值。
- 保留原 `case_id` 和完整原始 `output_contract`。合同无法完整解析时保留原文并保持 `partial`。请求 `success` 时，任何合同字段缺失/空字符串/空数组/空对象都会使 `finalize` 非零退出并回退为 `partial`，不得假完成。
- `sources`、`uncertainty`、`change_records`、`limitations` 始终保留。`partial` 与 `unable_to_determine` 要说明缺口；`success` 只表示合同和证据校验通过，不表示异常已有因果解释。

`example/` 是“合成示例，非正式案例结果”，仅用于验证运行契约和数值方法，不可移作任何正式案例的答案。
