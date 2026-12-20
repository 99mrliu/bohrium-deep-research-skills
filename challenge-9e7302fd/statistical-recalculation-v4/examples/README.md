# 合成最小示例（非正式案例）

本例使用虚构的两组平行随机试验，演示真实复算、引文锚定、覆盖降级和图形数值对账。所有稿件、参数、结果与图值都是合成数据，不是平台正式案例答案。示意输出由下列命令真实生成；重建图直接记录相对路径 `reconstruction.png`，PNG 不放入文本 bundle。

## 文件

- `synthetic-input/`：`case.json`、具体任务和合成全文。
- `review.json`：模拟 Agent 阅读全文后形成的九面审查与 findings。
- `statistics.json`：从同句原文提取的配对检验、样本量、多重性和安全性 2×2 表参数。
- `figure_spec.json`：正文与图 1 标称值及重建系列。
- `synthetic-output/`：实际生成的 `result.json`、`review_report.md`、`figure_comparison.json`。

## 端到端运行

设 `SKILL_DIR` 为本 bundle 根目录，`RUN_DIR` 为可写临时目录：

```bash
python3 "$SKILL_DIR/scripts/audit_workflow.py" init \
  --input-dir "$SKILL_DIR/examples/synthetic-input" \
  --work-dir "$RUN_DIR/work" --out-dir "$RUN_DIR/output"

python3 "$SKILL_DIR/scripts/figure_audit.py" \
  --spec "$SKILL_DIR/examples/figure_spec.json" \
  --out-dir "$RUN_DIR/work/figure"

python3 "$SKILL_DIR/scripts/audit_workflow.py" finalize \
  --work-dir "$RUN_DIR/work" --out-dir "$RUN_DIR/output" \
  --review "$SKILL_DIR/examples/review.json" \
  --statistics "$SKILL_DIR/examples/statistics.json" \
  --figure-comparison "$RUN_DIR/work/figure/comparison.json"
```

实际预期：7 条 findings、4 项复算均可计算；S001 的 p 值比较和 S002 的样本量比较为 `mismatch`，S004 的 RR、OR 及其 CI 均为 `match`，FIG1-C1 相差 1.5 mmHg；7 条 finding 与 FIG1-C1 的引文全部锚定，F004 通过 `figure_comparison_ids` 关联该对账。合成短稿不含伦理、注册等材料，因此学术规范面为 `partially_checked`，最终诚实输出 `status=partial`，而非强行 complete。

## 数值与失败自检

```bash
python3 "$SKILL_DIR/scripts/statistical_checks.py" --self-test
PYTHONDONTWRITEBYTECODE=1 python3 "$SKILL_DIR/tests/test_statistical_regressions.py"
```

自检覆盖配对均值、两独立比例、Holm 校正和非法分母的 `not_evaluable`。新增回归覆盖 RR/OR 及其 CI、零单元格、log-ratio p–CI、两比例样本量、Unicode p 值不等号、统计与图文引文门控及图形相对路径。另行验证：初始化后不提供 review 而执行 finalize 会非零退出，初始化写出的 fallback `result.json` 哈希保持不变。

## 图像目检

`reconstruction.png` 的标题明确写有“数值重建，非论文原图”。当前示例比较正文干预组 -8.0 mmHg 与图 1 标注 -6.5 mmHg；图中柱和点用于直观显示这一差异。正式案例若提供 PDF 原图，必须先渲染并查看原图，再记录变量、组序、单位、误差棒与标称值比较，不能仅凭本重建图下结论。
