# 合成示例（不是官方数据）

本目录仅用于验证技能能否读取真实输入、保留行级来源并独立复算。`materials/synthetic.csv` 的 12 条记录全部是人工合成；其中故意包含两条完整重复记录、一个空 `value`、一个文本 `value=bad` 和明显的 IQR 离群观测。`case.json` 中的 `synthetic-unit` 也只是显式声明的测试单位，不代表现实测量。

安装后直接运行（输出目录可替换）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --input-dir /skills/weekly-skill/examples \
  --work /app/work --out /app/output
```

也可把 `case.json`、`task.md` 和 `materials/` 复制到隔离测试输入目录。不要在技能目录内生成输出或 `__pycache__`。

成功时应先阅读 `result.json` 和 `report.md`，再查看 `verification.json` 是否为 `passed`、`figure_data.json` 是否给出每个图形元素的行号，以及清洗表是否仍有 12 行。用 `figure_index.html` 检查来源回链，用 `chart_data.csv` 检查可编辑数值，用 `layout_audit.json`/`export_audit.json` 检查版式与导出。具体应观察到的文字性结论见 `expected.md`；它不是可复用于其他数据集的答案。

运行合成回归：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/regression_test.py
```
