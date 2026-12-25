# 合成示例，不是正式案例或成绩

本目录只演示接口与复核流程。`synthetic_groups.csv` 是人为构造的三组数据，含一个空响应和一对完全重复行；偏态组用于稳定演示非正态路由。它不代表 Concrete、Iris、Wine 或任何正式测试答案，也不提供 Benchmark 分数。

在 Skill 根目录运行：

```bash
python3 examples/run_synthetic.py --output /app/work/synthetic-output
```

或在本地指定一个空目录。脚本真实依次调用 `scripts/evidence_pipeline.py` 与 `scripts/verify_evidence.py`，生成清洗表、统计、PNG、绘图数据、报告、`result.json` 和 `verification_summary.json`。任何一步非零都会使示例脚本非零退出。正式运行必须由 Agent 阅读实际 task.md、case.json 与数据字典后显式另选模式、列和数据源，不能沿用这里的列名或结论。
