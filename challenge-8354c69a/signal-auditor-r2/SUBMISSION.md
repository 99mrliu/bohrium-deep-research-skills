# Signal Anomaly Auditor — optimized local bundle

## 好任务

趋势、异常和原因必须分开：曲线偏离其他曲线不等于设备故障，五个 split 的配对差异也不能绕过离散分辨率直接声称显著。本作品面向有观测表、曲线或 split 指标的解释任务，提供可复算的描述性审计和证据闸门。

## 好作品

`skill/SKILL.md` 定义 init/analyze/finalize 三阶段；`skill/scripts/signal_audit.py` 仅依赖 Python 3 标准库，执行共同网格留一 median/MAD 包络、组内特征筛查、精确配对符号翻转和单位/缺失/重复/饱和 QC。Agent 阅读真实材料后填写五段结论、计划、风险与确认；脚本保留原 case_id/output_contract 并拒绝空合同字段。

本版新增 `claims` 数值声明重算：LOO 点、配对检验、series 特征和 QC 存在性都必须与 `analysis.json` 一致，结果进入 `verification`。单位冲突、series 跨组、重复 x、非法数值、重复/缺配对和非法审计参数进入阻断 QC，不能获得 success。

## 好效果与证据边界

本地 10 组回归全部通过，包含重复运行字节确定性、真假数值声明、单位/分组冲突、非法参数、坏合同、饱和、重复配对与未知 claim。`failure-reproduction.txt` 记录修改前 8 类失败；`trace.jsonl` 记录实际工作。未运行平台固定案例，未声称优化后的官方分数。

`GITHUB_URL.txt` 是已公开的独立 signal-anomaly-auditor 方向链接；按本次工作约束未推送 GitHub，因此当前 r2 字节与该公开目录的旧版本不相同。本地 bundle 可提交，但公开链接加分是否按“本次提交版本”认定需由提交者知悉。
