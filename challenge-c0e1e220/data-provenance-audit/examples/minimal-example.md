# 合成示例

本例是**合成示例**，仅用于验证来源审计与清洗行为，不含真实调查数据或官方答案。生成器会制造 6 行记录，其中有 1 个缺失值、1 个额外精确重复行和 1 个 IQR 异常值；SQLite 的数值列以 TEXT 存储，内容与 CSV 等价。数据库只在系统临时目录运行，bundle 中不保存二进制文件。

在 `skill/` 目录执行完整自测并刷新 `examples/example_output/`：

```bash
python3 examples/run_example.py
```

也可逐步复现（`/tmp/provenance-example` 可换成其他系统临时路径）：

```bash
python3 examples/make_synthetic.py --output-dir /tmp/provenance-example
python3 scripts/provenance_pipeline.py \
  --input-dir /tmp/provenance-example/input \
  --work-dir /tmp/provenance-example/work \
  --output-dir /tmp/provenance-example/output
```

预期产物：`result.json`、`report.md`、`quality.svg`、主数据集 `cleaned.csv`、SQLite 表 `cleaned_002_measurements.csv`、`sources.jsonl`、`quality.jsonl`、`changes.jsonl`。默认保留重复，因此清洗 CSV 仍有 6 行；`value` 缺失 1 行且标记 1 个异常值，CSV/SQLite 多重集合对照为 `match`。自测还断言：两个来源均有 64 位 SHA256、SVG 是文本、合同字段齐全；坏 SQLite 与好 CSV 并存时为 `partial`，完全没有数据来源时非零退出且为 `failed`。

`example_output/` 保存一次真实运行的文本副本及对应合成 case、task、CSV。result 中来源路径记录运行时临时绝对路径，这是溯源证据而非可复用输入路径；重新运行会刷新它们。
