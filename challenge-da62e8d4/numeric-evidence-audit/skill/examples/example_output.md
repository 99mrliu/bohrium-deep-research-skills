# 合成示例的实测输出摘要

本文件是由本地真实运行生成的摘要，**仅为合成示例**，不是平台正式案例、原作者代码运行、原始数据复现或独立数学 Oracle 结果。完整 JSON/Markdown 由 `run_example.sh` 生成到调用者指定目录。

- `case_id`: `synthetic-provenance-integration-001`
- `completion_status`: `complete`
- `status`: `partial`（材料与候选均为合成）
- 参数决策：两个命令均显式使用 `n=100`；保留默认 `n=12` 的冲突记录。

| candidate | actual integral | paper-like target | absolute error | frozen bound | comparison |
|---|---:|---:|---:|---:|---|
| trapezoid_n100 | 1.9998355038874434 | 2.0 | 0.00016449611255664465 | 0.00005 | mismatched |
| simpson_n100 | 2.0000000108245044 | 2.0 | 1.0824504403927904e-08 | 0.00005 | matched |

`result.json` 顶层包含 `case_id/status/sources/uncertainty/change_records` 以及 case 中声明的 `reproduction_summary/parameter_provenance/execution_evidence/metric_comparison/difference_attribution`。每个来源文件带 SHA-256，每个候选带实际 argv、退出码、stdout、stderr 和解析状态。
