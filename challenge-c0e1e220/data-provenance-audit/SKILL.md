---
name: data-provenance-audit
description: 审计 CSV/SQLite 的上游数据来源、哈希、结构、缺失、精确重复、异常值和清洗变更；适用于数据溯源、清洗策略审计、CSV 与数据库一致性核对及质量台账交付。不适用于统计检验选择、因果结论、假设检验、效应量或置信区间计算。
---

# 上游数据溯源与清洗审计

## 触发与边界

当任务要求追踪数据从哪里来、核对原始文件或 SQLite、解释缺失/重复/异常值、审计清洗是否改变数据、生成质量台账或可复现清洗副本时使用。附近但不触发：要求选择 t 检验/回归、计算 p 值、效应量、置信区间，或仅做统计建模而没有来源与清洗审计要求；这些字段必须标为 `not_applicable`，不可编造。

## Agent 操作约定

1. 只依据 `/input/case.json`、`/input/task.md` 及声明或发现的 CSV/SQLite 工作；不要假定存在预制官方答案。读取方法合同 `references/data-quality-contract.md`。
2. 运行：
   ```bash
   python3 /skills/weekly-skill/scripts/provenance_pipeline.py \
     --input-dir /input --work-dir /app/work --output-dir /app/output
   ```
   仅当自动发现不符合明确材料清单时，重复添加 `--source /绝对/路径`。核心仅使用 Python 3 标准库；不可恢复失败返回非零。
3. 流水线在读取输入合同后立即保存早期 `partial` 结果。最终状态只能是 `complete`、`partial`、`failed`；任何错误都要保留已有产物，不得把失败伪装成完整。
4. 核查 `result.json` 包含 `case_id` 和 `output_contract` 列出的全部字段。未识别字段保留为 `null` 并写入限制；范围外推断字段明确写 `not_applicable`。
5. 核查每个来源的绝对路径与 SHA256、原始行数、模式和异常；缺失不得静默变为 0。精确重复默认保留，只有 case 的约束/策略明确配置才移除；1.5×IQR 异常值只标记、不删除。
6. 交付并人工检查：`cleaned.csv`（及其他数据集的清洗副本）、`report.md`、`quality.svg`（UTF-8 文本）、`sources.jsonl`、`quality.jsonl`、`changes.jsonl`、`result.json`。统计值仅在文档给出单位时携带单位；未知单位保持 `null`。
7. 用 `python3 examples/run_example.py` 做本地合成验证；示例会真实生成临时 SQLite、执行成功/部分/失败路径并刷新文本示例输出，不会把二进制数据库放入 bundle。
