# Evidence-locked Visualization 提交说明

## 好任务

科研图件的错误往往不在渲染，而在来源、字段口径与图形元素之间失去了可追踪关系。CSV 与 SQLite 快照不一致、无序数值编码被当成连续测量、分页热图遗漏跨页变量对、对数轴未声明，都会使外观正常的图承载不可复核的结论。本作品聚焦上游数据真实性与图数一致性：先确定任务语义和权威来源，再生成统计与图件，并使每个面板能回查到源文件、源列和源行。

## 好作品

`SKILL.md` 给出平台调用契约，唯一入口为 `scripts/run_case.py`。在官方环境中运行：

```bash
python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input-dir /input --task /input/task.md \
  --work /app/work --out /app/output --width-mm 89
```

脚本仅依赖 Python 3 标准库、NumPy 和 Matplotlib。它读取实际 case、任务和数据字典，发现 CSV/TSV/JSON/SQLite，保存源快照与 SHA-256；对可配对的 CSV/SQLite 逐单元格对账，冲突时停止自动选边。`analysis_plan.json` 记录分组、关键变量、散点轴映射及选择理由。缺失、重复和 IQR 异常默认只标记，不插补、不删除。

输出包括描述统计、SEM、分类与分组频数、分布图、分组箱线散点及 mean±SD、关键散点、完整分块 Pearson 热图、中文图注和 300 dpi PNG/PDF/SVG。`figure_data.json` 保存逐面板源行与精确绘图值，`verification.json` 通过重新读取原始源独立复算；`reproduce.py` 是完整驱动的字节副本。`result.json` 保留实际 `case_id` 与全部 `output_contract` 字段，并填入实际 summary、figures、statistics、cleaning_report、sources 和 uncertainty。

适用于单主表的描述性科研可视化。复杂多表 JOIN、任意长宽表重塑、显著性检验和因果解释不在自动范围内；不能确定的语义或来源冲突会诚实保留为 partial。

## 好效果

本地测试全部使用明确标注的合成数据，不是平台正式案例，也不代表平台得分。

- 最小合成示例端到端退出 0，生成 4 个图页及 PNG/PDF/SVG，独立复算全部通过；热图和分组图经主流程目检，无裁切。
- 输出中的 `reproduce.py` 从另一个工作目录独立复跑成功，且与提交驱动逐字节一致。
- 九连续变量合成压力测试生成全部 4 个热图块、81 个矩阵单元和 3 个有关键选择依据的散点对；无序 `class` 未进入连续热图，也未出现 `class by class` 分组图。
- CSV/SQLite 一致快照通过对账；人为修改一个 SQLite 单元格的辅助测试定位该差异并以 partial 停止自动统计。
- 无可用数据测试保留动态契约和 `NO_USABLE_DATA`，状态为 partial，退出码为 2。

与仅调用绘图库的基础流程相比，新增价值是可执行的双源对账、行级图数绑定和独立复算，而不是增加图数。平台提供基础 Agent 对照与正式评分，本提交不预填或推测比较分数。详见 `references/validation.md`。
