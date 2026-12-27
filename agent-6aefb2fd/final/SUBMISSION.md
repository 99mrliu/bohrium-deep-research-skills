# Artifact Consistency 提交说明

作品公开地址：https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/agent-6aefb2fd/final

## 好任务

科研数据分析真正困难的不是单独算出一个 p 值，而是让导入、清洗、统计、作图、报告和最终契约共享同一份事实。常见失败包括无表头数据吞掉首行、CSV 与 SQLite 静默混用、重复/缺失/异常没有逐行交代、连续目标被硬套分组检验、报告数字与图表底层数据脱节，以及失败后无法判断哪些产物还可信。

本作品把多步骤分析做成可重算、可封验、可拒绝篡改的证据链，重点服务需要把结果交回科研人员复核的表格分析任务。

## 好作品

本版以 attempt 160987 的 72 分 `artifact-consistency` 为基线恢复，保留其单终点分组统计、图源 manifest、机器回填报告和 seal/verify 核心；没有改用后续低分改版。基线已与 GitHub commit `7b9e3ca89ef5719d5c9806ef7e8d1502b9739b14` 的 `agent-6aefb2fd/artifact-consistency` 逐文件比对一致。

在此基线上补齐四个直接相关缺口：

1. **连续结果建模**：新增 `continuous_workflow.py`，执行完整案例清洗、精确重复/IQR 问责、Pearson/Spearman（特征族内 Holm）、带截距的总体标准化 OLS、系数 Holm、VIF、残差诊断、leverage/Cook distance、逐行预测和三面板诊断图。
2. **真实输入形态**：共享导入层支持 CSV/TSV/JSON records、只读 SQLite、显式无表头列名和保守表头检测；全数值首行不再被吞掉。
3. **多源复核**：新增 `source_audit.py`，对 CSV 与 SQLite 的形状、列和逐单元格逻辑值对账，输出双方 SHA-256、差异计数和定位；不一致时要求显式主源决策。
4. **契约与清洗证据**：新增 `cleaning_log.json`、`outlier_flags.csv`、`exceptions.json`，扩展 `cleaning_log/outlier_flags/figures_manifest/code/exceptions` 与语义契约字段映射；verifier 从原始输入重算清洗、重复血缘、IQR 标记和连续模型。

正式运行遵循 `/input/case.json` + `/input/task.md` → `/app/work` → `/app/output`。分析开始即写 honest partial；最终 `result.json` 原样保留 `case_id` 和完整 `output_contract`，成功后才写 success。必须依次运行 analyze、seal、verify；verify 失败不得声称完成。

主要边界：不猜列角色、不按数据集名称填答案；配对、重复测量、聚类、多因素、因果识别和跨终点全局多重性未实现；IQR/Cook 标记不自动删除；多终点仍只做终点内 pairwise Holm，未实现全局 adjusted p。

## 好效果

所有效果证据均来自明确标注的 **SYNTHETIC / 合成示例**，不是正式案例结果或平台分数。

主会话从空目录真实执行 `examples/run_regression.py`，最终 **12/12 检查通过**：

- 分组清洗与 20 字段契约：26 行中保留 25 行，精确重复删除 1 行，IQR 标记 1 个单元格；analyze/seal/verify 通过。
- 无表头 6 行输入：首行保留为数据，n_total=6。
- 只读 SQLite 分组输入：analyze/seal/verify 通过。
- CSV×SQLite 对账：逻辑一致返回 0；修改一个数据库值后返回 2 并定位差异。
- 连续模型：40 行中保留 37 行，精确重复删除 1 行，IQR 标记 2 个单元格；R²=0.524150342769444，VIF=1.0623004659971909；20 字段契约与 verify 通过。
- statsmodels 独立交叉核对：R²=0.5241503427694439，标准化 OLS 系数与 p 值一致。
- 确定性：同一输入、同一输出路径重跑，14 个产物文件 SHA-256 完全一致。
- 篡改 `report.md` 后 verify 返回 1；恢复并重新 seal 后 verify 返回 0。
- 原双终点示例 run/verify 回归通过。
- 缺列、秩亏、SQLite 缺表三个分支均非零退出，`result.json` 保持 partial、保留原契约并记录具体错误。

另外，基线失败复现中的连续建模、无表头、SQLite 三个缺口在新版 `reproduce_gaps.py --final` 中全部返回 0。分组、连续和双终点 PNG 已实际渲染并目检：SYNTHETIC 标题、轴、散点/拟合、残差、误差棒和系数区间清晰可读。

本次没有运行平台基础 Agent 对照，也没有取得新版正式分数，因此不声称已证实的质量/效率增益或预测成绩。正式对照应由平台用相同案例、权限与重复次数产生。
