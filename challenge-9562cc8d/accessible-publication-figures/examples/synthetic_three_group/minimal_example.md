# 最小合成示例（非正式案例答案）

本例使用作者自造的三组、37 行数据，含一个缺失值、一个整行重复记录和正偏变量；长字段名用于压力测试布局。它没有使用 UCI、正式案例或任何预生成答案。Skill 内不附带生成后的 PNG/PDF/SVG，图件必须由命令现场产生。

## 从任意目录运行

先把 `SKILL_DIR` 设为本 Skill 的实际根目录；输入路径只引用该目录。`OUT_DIR` 与 `WORK_DIR` 由用户任意指定，下面默认在当前目录新建：

```bash
SKILL_DIR="/path/to/accessible-publication-figures"
OUT_DIR="$PWD/synthetic-example-output"
WORK_DIR="$PWD/synthetic-example-work"

python3 "$SKILL_DIR/scripts/accessible_publication_figures.py" \
  --case "$SKILL_DIR/examples/synthetic_three_group/case.json" \
  --input-dir "$SKILL_DIR/examples/synthetic_three_group" \
  --task "$SKILL_DIR/examples/synthetic_three_group/task.md" \
  --work "$WORK_DIR" \
  --out "$OUT_DIR" \
  --width-mm 89
```

只需 Python 3、NumPy、Matplotlib，不安装其他依赖。预期成功退出码为 0；如果任何硬预检失败，退出码为 3 且 `result.json` 必须保持 `partial`，不能忽略退出码把结果宣称为成功。

## 应现场生成的产物

- 全数值直方图、三组箱线图+散点+mean±SD、关键散点和 Pearson 分块热图，每张均有 PNG/PDF/SVG。
- `statistics.json`、`cleaning.json`、`cleaning/`、`figure_data/`、`captions.md`。
- `style_contract.json`、`accessibility_report.json`、`layout_audit.json`、`export_audit.json`。
- `run_manifest.json`、`result.json`、`reproduce.py`。

本例生物标志物轴应明确标出 log10；原始 CSV 不被修改，重复行仍保留。图内只有 V01/G1 等稳定 ASCII 代码，中文映射、单位、n、SD、1.5×IQR 箱须、色标和来源均在 `captions.md`。颜色距离是条件化诊断，不构成普适可分声明。

## 无数据失败路径（可选自测）

把 `--input-dir` 指向一个没有可读表格的目录，并提供仍存在且可读的 case/task。脚本应尽早写出带原 `case_id` 和完整 `output_contract` 的 `result.json`，状态为 `partial`，说明没有生成数据依赖结果，退出码为 4。目录不存在、输出无写权限等环境错误不能伪装成科学数据结论。
