# 最小可运行示例（全部合成数据）

`example_input/independent.csv` 是纯合成两组数据：control 为 1–5，treatment 为 2–6；另有一行完全重复和一个缺失结局。case 指定 `drop_beyond_first`，所以 Welch 分析恰好各用 5 个有效观测。`regression.csv` 满足斜率/截距已知为 2/1 的六点小样本。

## 1. 重新生成输入

从 bundle 根目录（包含 `SKILL.md` 的目录）执行：

```bash
python3 -B examples/generate_examples.py
```

生成/覆盖：`example_input/case.json`、`task.md`、`output_contract.json`、`independent.csv`、`regression.csv`。

## 2. 真正执行独立两组 CLI

```bash
python3 -B scripts/estimand_report.py \
  --case examples/example_input/case.json \
  --task examples/example_input/task.md \
  --data examples/example_input/independent.csv \
  --output-contract examples/example_input/output_contract.json \
  --work-dir examples/example_work \
  --output-dir examples/example_output
```

预期退出码 0。预期文件：

- `examples/example_output/result.json`
- `examples/example_output/report.md`
- `examples/example_output/analysis.svg`
- `examples/example_output/deduplicated.csv`（只应用重复政策的原值快照）
- `examples/example_work/partial_result.json` 和 `result.snapshot.json`

关键已知结果（报告保留更多精度）：

- `case_id = c0e1e220-synthetic-independent`，`status = complete`。
- 方向 `treatment - control`，均值差 = 1，SE = 1，Welch df = 8，t = 1。
- raw p ≈ 0.3465935071；95% CI 约为 `[-1.306004135, 3.306004135]`。
- Hedges g ≈ 0.571250158；单结局 `multiplicity.applied = false`。
- 完全重复 1 行并按政策删除 1 行；control 另有 1 个缺失结局被排除；没有异常值删除。

## 3. 一键端到端验证（含回归与诚实失败）

```bash
python3 -B examples/run_example.py
```

该命令不是静态检查：它通过 `subprocess` 真正调用 CLI，临时目录创建在 `examples/.validation-*` 内，结束后自动清理；代表性独立组结果仍写到 `examples/example_output`。它验证：

1. t/正态分布已知参考值及 Welch 的估计、SE、df、t、p、CI、g。
2. 所有 `output_contract.required_fields`、`case_id`、来源 SHA256。
3. report/SVG 与 result 使用相同数字，组图包含原始点与效应 CI。
4. 回归 CSV 路径的斜率 2、截距 1、斜率 SE/CI、R² = 70/74、SSE = 4，以及拟合线和残差 SVG。
5. 同一回归数据的只读 SQLite 路径、配对均值/dz、Pearson r/Fisher-z 区间。
6. 只有实际两个结局时触发 Benjamini–Hochberg。
7. 配对差值方差为零的边界仍写出严格 JSON，发散 t 以 `"Infinity"` 字符串保存，dz 明确为不可估计。
8. 三组数据返回退出码 2、保留三组描述统计但没有伪造整体检验；缺失数据文件返回退出码 1；两种非 complete 输出仍包含全部合同字段和报告。
9. 未知合同字段保留 `null` 并强制 `partial`，不会被初始化空数组或空对象掩盖。

预期最后两行状态为 `ALL TESTS PASSED` 和代表性输出目录。示例输出全是文本（JSON、Markdown、SVG、CSV），没有二进制数据或缓存。为便于公开复用，保存的示例 JSON/报告将来源路径规范化为 `examples/example_input/...`；数值与 SHA256 仍来自真实运行。
