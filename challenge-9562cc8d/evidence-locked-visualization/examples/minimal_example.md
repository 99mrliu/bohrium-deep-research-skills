# 最小合成示例

本目录数据全部为**合成示例**：18 行自造观测、3 个合成组和 3 个数值变量。它不属于 UCI，不是任何正式案例，也不包含正式案例答案。Skill 内不保存运行生成的 PNG/PDF/SVG。

## 从任意目录调用

把 `SKILL_DIR` 换成 Skill 的实际位置，把 `RUN_DIR` 换成用户选择的可写位置；命令不依赖当前工作目录：

```bash
SKILL_DIR=/path/to/evidence-locked-visualization
RUN_DIR=/user/chosen/example-run
mkdir -p "$RUN_DIR/work" "$RUN_DIR/output"
python3 "$SKILL_DIR/scripts/run_case.py" \
  --case "$SKILL_DIR/examples/case.json" \
  --input-dir "$SKILL_DIR/examples" \
  --task "$SKILL_DIR/examples/task.md" \
  --work "$RUN_DIR/work" \
  --out "$RUN_DIR/output" \
  --width-mm 89
```

## 应检查的真实结果

- `result.json` 的 case_id 为 `synthetic-example-evidence-lock-v1`，原始 output_contract 完整保留，动态字段 `analysis_summary`、`evidence_files`、`review_notes` 和嵌套 quality 字段存在（占位字段不代表已有科学结论）。
- `source_audit.json` 给出 CSV 的实际 SHA256、UTF-8 编码、18 行和 4 列；本例没有 SQLite，所以不产生伪造对账。
- `analysis_plan.json` 精确定位 group、dose_mg_L、response_index 的任务文本证据，x/y 不凭空交换。
- `statistics.json` 有 3 个数值列的 n/mean/SD/SEM/median/Q1/Q3/min/max、group 频数与逐组统计。
- `figures/` 包含分布、分组箱线散点 mean±SD、任务散点线性+log x、Pearson 热图；每图均有 PNG/PDF/SVG。
- `figure_data.json` 保存每个面板的行索引、精确 x/y 或直方计数/边界、箱线组汇总和热图逐对 n/r。
- `verification.json.status` 应为 `passed`，所有独立复算 check 为 true。
- `captions.md` 解释 n、单位、1.5 IQR 箱须、mean±SD、不过滤异常及对数轴；response_index 单位为 null，不能编造单位。

本例无缺失、无完全重复，length_mm 的 22.8 可能由 IQR 规则标记为异常，但只报告、仍参与统计与绘图。dose_mg_L 全正且右偏，因此应出现明确标注的 log10 x 面板。

## 输出后复跑

```bash
python3 "$RUN_DIR/output/reproduce.py" \
  --input-dir "$SKILL_DIR/examples" \
  --work "$RUN_DIR/rework" \
  --out "$RUN_DIR/reoutput"
```

复跑会比较同一来源的新快照并重新生成图，而不是复制示意答案。
