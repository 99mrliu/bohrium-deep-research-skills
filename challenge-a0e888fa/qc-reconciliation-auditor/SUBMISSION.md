# QC Reconciliation Auditor 提交说明

## 好任务

清洗结果最常见的交付风险不是缺少一段转换代码，而是漏处理、重复组误删、缺失/QC 计数分母错误以及报告与表格互相矛盾。本作品把科研汇总表清洗变成可逐条验收的“操作—候选—独立断言”流程，专门让这些偏差在交付前暴露。

## 好作品

Agent 读取正式 case、字典和 cleaning workorder，将每个有依据的动作写成唯一 ID 的 operations；`scripts/reconcile_qc.py` 生成 candidate、精确重复排除表、冲突 quarantine、observations 和 review queue。随后 `scripts/audit_assertions.py` 不导入执行器、不信任 observations，从原始表与 operations 重算缺失、单位、QC、区间/pm、重复成员、行守恒、报告计数、哈希和 output contract。

缺失与无效值不插补，零值不自动是哨兵，单位缺失零值必须 review；冲突重复全部保留。最终 `result.json` 含真实 case_id、全部 contract 字段、来源、不确定性、变化和 success/partial/failed 状态。脚本只依赖 Python 3 标准库，遵守 `/input`、`/app/work`、`/app/output`。

## 好效果

另一套独立合成示例已真实运行：11 条输入生成 10 条 candidate 和 1 条精确重复排除，2 条冲突记录保留，单位哨兵零值与冲突组形成 2 个 review；独立审计 31/31 断言通过。篡改一个候选转换值后，审计实际发现数值与哈希两类失败并将 result 降为 failed。示例 partial 是有意的未决状态，审计 PASS 仅表示内部一致。

本次未宣称官方分数或未实际运行的基础 Agent 对照增益；固定三案例效果由平台评测。操作 schema、独立断言矩阵、复核协议和合成正负例可复用。
