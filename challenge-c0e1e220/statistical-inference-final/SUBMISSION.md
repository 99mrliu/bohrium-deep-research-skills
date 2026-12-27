# challenge-c0e1e220｜statistical-inference-final

## 好任务

科研统计的常见失败不是少算一个 p 值，而是估计方向被静默调换、诊断被用来挑选更有利的方法、效应量区间与 alpha 不一致、相关/回归被误当组间检验，以及报告中的数字无法从原值和规则复算。本作品在保留原始行级谱系的基础上，把**预先固定的推断、估计目标、诊断、效应量、区间和自然语言解释**绑定成可独立审计的结果。

## 好作品

基线为 attempt **180904（70.00 分）**对应的 data-lineage-guard 版本：本地 25 个文件与公开 GitHub commit `16065dad51a6e7446a13acd446cd588f94d5e17d` 的 Git blob 逐项一致；未采用后续更低分或字节已变动的改版。本版本只沿“统计推断、结果解读与报告可信度”一个方向改进，不改变原始快照、行级 ledger、SQLite 只读和未知合同字段诚实降级的基线能力。

平台调用：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 /skills/weekly-skill/scripts/lineage_pipeline.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work /app/work --output /app/output --seed 20261225
python3 /skills/weekly-skill/scripts/lineage_check.py \
  --case /input/case.json --output /app/output
```

关键改进：

1. **方向与设计**：独立组优先采用 `group_order` 或 `reference_group`+`comparison_group`，未声明时才自然排序并写入不确定性；显式 x/y 字段支持 Pearson 相关和 OLS 回归，不把连续变量猜成组。
2. **推断与诊断**：Welch 主分析保持预先固定；补充 Shapiro–Wilk、Brown–Forsythe、偏度、样本 SD，以及 Mann–Whitney/Kruskal 的不同秩目标敏感性。诊断不用于择优。
3. **效应与区间**：Hedges g 使用精确 `J(df)` 校正，近正态区间水平跟随 alpha；Pearson 使用 Fisher-z 总体相关 CI；OLS 同时给常规与 HC3 斜率 CI、R²、残差和杠杆信息。
4. **报告与异常**：报告直接写设计、方向、估计、区间、诊断和解释；高缺失（>20%）、小组 n<5、零残差、不可靠卡方近似和缺失 x/y 明确 partial；无输入失败不造数字。
5. **独立复核**：checker 不导入主管线，重算哈希、描述、Welch、精确 J/CI、诊断、秩敏感性、Pearson/Fisher-z、OLS/HC3，并用数字边界检查报告方向，不能仅靠改哈希掩盖语义篡改。

输出仍为 `result.json`、`report.md`、`cleaned.csv`、`change_ledger.csv`、`source_manifest.json`、原始快照和 `distribution.svg`。相关/回归图使用散点，回归图标 OLS 拟合线。所有合同字段保留；未知字段不伪造。

## 好效果

以下均为**本地真实执行**，不是正式案例结果、平台分数或基础 Agent 对照：

- 先复现 70 分基线合成例：`AUDIT PASS: 12 passed, 0 failed`，cleaned 篡改按预期退出 1。
- 先写失败回归并实际观察到 3 项失败（Hedges CI 不接收 alpha、无 Pearson/回归函数、无诊断函数），修复后 3 项全部通过。
- `examples/run_example.sh` 完整端到端通过：两组正例、3 项统计回归、相关、回归、三组、零方差、高缺失、相关字段缺失、报告数字方向篡改和无数据失败。
- 每个可分析合成例均执行独立 checker；所有例的两次完整运行在去除文档化时间戳和临时路径后，科学结果投影逐字段一致。
- 报告数字方向篡改和 cleaned 行篡改都被拒绝；失败例仍保留全部合同字段与具体原因。
- SVG 已用 Chrome 原生尺寸渲染为 PNG 并目检：两组保留原始点和 IQR 异常；相关/回归为散点，回归显示拟合线。
- 本地实测环境：macOS arm64、Python 3.12.8、numpy 2.2.3、pandas 2.2.3、scipy 1.15.2、matplotlib 3.10.1；seed=20261225。实际运行版本以 `source_manifest.json` 为准。

真实日志、失败复现和预览位于本提交工作区的 `outputs/final/verification/` 与 `previews/`；bundle 内保留 `examples/run_output.txt` 和标明为合成示例的最小输入/输出。未执行 `--send`，未使用最后一次提交机会，未推送 GitHub，未声称超过 78.67。
