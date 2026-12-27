# Source Fidelity Cleaner 提交说明

## 好任务

已发表汇总表转录件的缺失哨兵、单位/编码差异和重复记录会改变下游分析输入；直接均值填补、静默转型或多数票去重会把存储问题误当作科学现象。本作品解决“按正式字典和工单清洗，同时能逐字段还原原值、量纲和记录身份”的可复核问题。

## 好作品

Agent 先读取 `/input/case.json`、`task.md` 和实际数据字典/unit/QC/workorder，将明确规则写成 `rules.json`，再运行 `scripts/fidelity_clean.py`，最后运行 `scripts/verify_fidelity.py`。执行器保留所有原列，追加 Decimal 数值、目标单位、缺失/LOD/QC、有效位、区间/pm 和重复状态派生列，输出 cleaned、archive、quarantine、逐单元 ledger、质量报告、分析准备度和 chart spec。

单位换算区分绝对量、区间端点和 pm 不确定度；缺失不插补，QC 不盖帽，冲突重复不选赢家。新增缺单位零防护、整数类型检查、倒置区间/负 pm 校验、至少 50 位 Decimal 精度与无声舍入拦截、非空 source_row 血缘、显式规范化/容差去重和逐组决策报告。`result.json` 含真实 case_id、原 output_contract 全字段、来源、不确定性、变化和 honest status。脚本只用 Python 3 标准库，运行时遵循 `/input`、`/app/work`、`/app/output` 契约。

## 好效果

本地合成示例已真实执行并由独立回读检查 17/17 通过；11 组回归全部通过，覆盖 UTF-16 输入、前导零、缺失/LOD、科学计数法、千分位、单位转换、温度 pm/区间、精确/冲突/规范化/近似/缺主键重复、缺单位零、整数类型、区间/pm 校验、空表失败、错误哈希、失败重跑清除陈旧产物、候选篡改、跨目录字节确定性和行重排科学不变性。示例是有意包含冲突组的 partial，不把内部 PASS 当作科学正确性或平台分数。

本次未宣称基础 Agent 对照提升或官方 benchmark 得分；平台固定案例的实际效果由正式评测产生。公开代码、规则 schema、保真协议和合成示例可复跑并用于复核。
