# 数据溯源与清洗审计 Skill

## 好任务

科研统计的上游风险常发生在计算之前：CSV 与 SQLite 可能并非同一批观测，数值可能以 TEXT 存储，缺失标记可能被当作零，重复记录与极端值可能在无记录的情况下改变样本量。本作品把来源真实性、字段结构和清洗变更转化为可独立核查的文本证据，不越权给出统计显著性或因果结论。

## 好作品

核心入口为 `scripts/provenance_pipeline.py`，仅依赖 Python 3 标准库。平台运行时执行：

```bash
python3 /skills/weekly-skill/scripts/provenance_pipeline.py \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

程序读取 case、任务与输出合同，发现或接收 CSV/SQLite，记录来源路径、SHA256、模式与原始行数；SQLite 以只读方式查询。缺失不填零，精确重复默认保留且只在明确政策下去重，1.5×IQR 异常只标记。CSV/SQLite 在列名集合相同的前提下按规范化行多重集合核对，候选关系与不确定性均明示。交付包括清洗 CSV、描述统计、质量 SVG、来源/质量/变更 JSONL、报告与含 `case_id` 和全部合同字段的 `result.json`。未知字段保留 `null` 并诚实降级为 `partial`。

## 好效果

`examples/run_example.py` 真实生成合成 CSV 与临时 SQLite 并执行完整、部分、失败三条路径。主例 6 行中含 1 个缺失、1 个额外精确重复和 1 个 `value` IQR 异常；默认保留重复，CSV 与数值 TEXT 的 SQLite 规范化对照一致，数据库读取前后哈希不变。扩展测试覆盖外部输出合同、通用去重策略、损坏数据库、未知字段和无数据来源。所有断言、报告与 SVG 均在本地实际生成并检查；这些结果是合成示例验证，不是平台正式案例得分，也未声称已完成基础 Agent 对照实验。
