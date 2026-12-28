# SUBMISSION.md — challenge-8354c69a 实验结果解释与异常分析

作品：`signal-anomaly-auditor`（Signal Anomaly Auditor）。本文件说明好任务、好作品、好效果。所有本地验证均基于明确标注的合成示例，未运行任何正式固定案例，未声称任何官方分数；正式三案例由平台统一运行并对照基础 Agent。

## 好任务

一轮实验跑完，科研人员手上是一批读数、曲线、图谱和设备日志，真正要回答的是四个问题：这批数据说明了什么趋势、哪个点确实异常且离正常有多远、异常可能由什么导致且凭什么这样判断、下一步该复核什么与补做什么实验。这类解释高度依赖经验，也最容易出错：趋势被写成读数复述、正常波动被当成异常、异常归到错误样本/批次、原因只给一个没有排除过程的机理猜测、复核步骤写成"检查数据质量"这类无法执行的话。

本题把这一真实、高频、可检查的任务做成可复跑的 Skill：输入输出固定、过程可复核、关键证据可回链、失败可定位。一段读起来通顺的解释，若无法回溯到原始数据行、无法说明判定阈值、无法让第二个人按记录复算，就不能作为实验结论使用。

## 好作品

一个仅依赖 Python 3 标准库的确定性信号审计 Skill，三阶段运行：

1. `init`：先写诚实 `partial` 骨架，保留原 `case_id` 与完整 `output_contract`。
2. `analyze`：计算逐 series 描述（n/缺失/单位/起止/OLS slope 与 R²/峰值/梯形面积，并生成可读 `trend_text`）、完全共同 x 网格的留一曲线包络（median/MAD/包络/绝对与 scaled 偏离，区分 `scaled_outlier` 与 `zero_mad_only`）、组内特征留一筛查、按 split 配对的精确符号翻转检验（n≤16 枚举全部 2^n，n=5 最小非零双侧 p=0.0625），以及结构化 QC 与可读 `qc_summary`。
3. `finalize`：合并 Agent 阅读真实材料后撰写的五段结论（trends/anomalies/cause_candidates/recheck_steps/next_experiments）与 experimental_plan/evidence_and_risks/confirmations，逐条校验证据回链与阈值，诚实 success/partial。

适用条件：有观测表、曲线或 split 指标的实验结果解释。不适用：纯文献综述、无观测数据的机制讨论或因果设计。输入适配三个固定案例族（弯曲 traces、Iris 分裂×估计量、Cefixime workbook）见 `references/case-adapters.md`；五段写作规范见 `references/interpretation-guide.md`；算法与边界见 `references/methods.md`；字段与合同见 `references/schemas.md`；最小合成示例见 `example/`。

关键设计：把观测信号、显式阈值与解释分开；默认 MAD 倍数只是可配置筛查参数，不是领域接受限；零 MAD 不产生伪 inf；不从观察极值反推饱和限；不把曲线数伪称重复数；原因结论必须另有真实材料证据。

## 好效果

本地可核验记录（均为合成示例，非正式案例结果）：

- 端到端：合成示例 init→analyze→finalize 成功，`case_id` 与原合同保留，五段与 plan/evidence/confirmations 非空且相互一致。
- 数值正确：curve_D 在 x=4 留一 median=18、MAD=1、绝对偏离=5、包络[15,21]、scaled=5；curve_B/C 的端点越界被标为 `zero_mad_only`（MAD=0、scaled 无定义），与真实偏移分开。配对均值差 0.05，32 个符号翻转中 2 个同样极端，双侧精确 p=0.0625。
- 内容增量相对 72.67 基线：新增逐 series `trend_text`、富上下文包络 finding（median/MAD/包络/scaled/flag_kind）、`qc_summary`、逐 split 差值、趋势 finding，以及加厚的五段示例与写作/适配规范；20 项合成回归中 9 项内容缺口测试在基线失败、在最终版通过，11 项行为守卫在两版均通过，证明未新增任何拒绝门槛、未改变数值方法。
- 确定性：连续两次完整运行的 `result.json` 与 `analysis.json` 逐字节相同。
- 公平对照：质量与增益以平台固定三案例、基础 Agent 与加载 Skill 的对照运行及可核验记录为依据；文字自述不替代实际运行证据。

GitHub 公开作品链接见提交目录根 `GITHUB_URL.txt`（指向 `challenge-8354c69a/signal-anomaly-auditor-final`）。提交包仅含 UTF-8 文本文件，无二进制、无符号链接，不含任何账号凭证或 API Key。
