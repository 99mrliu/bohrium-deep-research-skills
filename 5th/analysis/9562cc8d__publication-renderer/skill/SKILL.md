---
name: publication-renderer
description: 面向论文下游渲染工程的真实数据清洗、描述统计、物理尺寸排版、无障碍编码、PNG/PDF/SVG 导出与导出后预检；适用于需要可发表图件、独立图注、视觉 QA 或导出失败诊断的案例。
---

# publication-renderer

## 目标与边界

你负责**下游出版渲染**，不是只给绘图建议。必须读取实际任务与数据，产出清洗表、真实统计、图件、可编辑代码、独立中文图注和预检证据。不得套用预设官方案例答案，不作任务未要求的因果或显著性断言。

本 Skill 安装于 `/skills/weekly-skill`。案例位于 `/input/case.json`，任务与材料位于 `/input/task.md`、`/input/materials`（也可能直接位于 `/input`）。中间工作使用 `/app/work`，交付写入 `/app/output`。只依赖 Python 3 标准库、numpy、matplotlib。

## 一条命令独立执行

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input /input --output /app/output
```

可选覆盖：`--profile single|double`、`--dpi 600`。脚本默认 183 mm 双栏、600 dpi；PNG 请求值会限制在 300–1200 dpi。退出码 0=success，1=partial 或 unable_to_determine，2=案例无法读取；退出码不能替代读取 `result.json`。

## 执行顺序

1. 先读 `/input/task.md` 和 `case.json`，保留原 `case_id`。理解任务单位、目标变量、分组和交付合同，不假设文件名或列名。
2. 立即确认 `/app/output/result.json` 已存在且初始状态为 partial。脚本在导入 numpy/matplotlib 前写它，并为 `output_contract` 的全部顶层字段建立 list/dict/scalar 兼容占位；最终也绝不删除这些字段。
3. 自动递归发现 CSV、TSV、JSON、SQLite（`.db/.sqlite/.sqlite3`）。JSON 支持记录数组、常见 `data/rows/records/items/observations` 包装及等长列对象；SQLite 只读并选记录最多的表。多数据源选择记录最多、并列时数值列更多的主表，其余来源与不确定性如实报告。类别可以是文本，也可以是任务或字段语义明确的低基数整数编码（如 `class=1/2/3`）；编码类别不再作为普通测量特征选择。
4. 检查清洗报告和统计，而非只看图。完全重复行去重；有限数值占非缺失值至少 80% 才识别为数值列；无效数值转缺失；不插补。输出样本标准差、标准误、正态近似区间、分位数、分类计数和可用的分组统计。
5. 阅读 `figure_spec.json`、`caption.md`、`preflight.json`，并打开 `figure_01_preview_150dpi.png` 与灰度预览做人工检查。自动预检通过不等于出版视觉验收通过。
6. 最终核验 `run_manifest.json` 中的输入哈希、版本、主表、列选择与输出哈希。重复运行使用固定布局和无随机状态抖动；若数据、代码或字体环境改变，不声称字节级完全一致。

## 出版硬约束

- 单栏 89 mm，双栏 183 mm；在**最终物理尺寸**检查，基础字不小于 7 pt，轴线不小于 0.6 pt。
- Okabe–Ito 色彩之外，类别必须还有不同点形和/或线型、纹理；灰度不能抹掉身份。当前分组图使用点形+纹理，通用线图扩展也必须加线型。
- 禁用饼图和双纵轴误导默认。标明轴变量与已有单位、误差定义、n、面板标签；没有色条时记录 `colorbar: null`，有色条时必须标范围和单位。
- PNG 至少 300 dpi 且含 pHYs 物理 DPI 元数据；PDF 请求 Type 42/嵌入 TrueType 并检查字体流标记；SVG 保留 `<text>` 活体文字。
- 检测 CJK 字体。若没有，图内中文列名/类别改成英文代码并保留映射，中文图注不得删除，且明确记录标签可读性不确定性。不能输出豆腐块后仍宣称通过。

详细规范见 `/skills/weekly-skill/references/export_profiles.md`，人工验收见 `/skills/weekly-skill/references/visual_qa.md`。

## 结果与失败处理

`status` 只能是：

- `success`：主表已实际分析，PNG/PDF/SVG 均生成且自动预检通过；缺失、小样本等分析限制仍列入 uncertainty。
- `partial`：已有真实产物，但某格式失败、预检失败，或合同字段无法可靠映射。保留成功部分和错误详情。
- `unable_to_determine`：没有可用记录、案例不可读或运行中断，无法形成可靠结果。不得编造图表或统计。

类别过多时，仅图形将最高频 7 类之外的类别合并为 Other，清洗表保留原值。小样本 n=1 不计算标准差/区间，n<20 明确提示区间近似。单种格式导出失败不会阻止其他格式与预检落盘。所有导出异常写入 `preflight.json` 和 uncertainty。

## 标准交付

`/app/output` 至少应有适用子集：`result.json`、`cleaned_data.csv`、`cleaning_report.json`、`numeric_stats.csv`、`categorical_stats.csv`、`group_stats.csv`、`figure_01.png/.pdf/.svg`、`figure_spec.json`、`caption.md`、`preflight.json`、`run_manifest.json`、`code/run_case.py`、`code/publication.py`，以及 150 dpi 彩色/灰度自检图。

合成演示与预期文本见 `/skills/weekly-skill/examples/README.md`；演示数据不是任何官方案例答案。
