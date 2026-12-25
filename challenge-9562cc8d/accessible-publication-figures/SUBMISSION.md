# Accessible Publication Figures 提交说明

## 好任务

科研图件在数值正确之后仍可能无法投稿：89 mm 栏宽下标签越界、灰度或色觉模拟后组别混淆、PNG 分辨率元数据缺失、PDF 未嵌入字体、SVG 文本被轮廓化。仅声明“发表级”不能发现这些问题。本作品聚焦下游渲染工程，把物理尺寸、可读性和导出规格转化为实际渲染器及文件级预检，并保留自动修复前后的证据。

## 好作品

`SKILL.md` 给出完整调用方式，入口为 `scripts/accessible_publication_figures.py`：

```bash
python3 /skills/weekly-skill/scripts/accessible_publication_figures.py \
  --case /input/case.json --input-dir /input --task /input/task.md \
  --work /app/work --out /app/output --width-mm 89
```

运行仅依赖 Python 3 标准库、NumPy 和 Matplotlib。脚本独立完成数据读取、缺失/重复/IQR 留痕、描述统计、SEM、分类频数、分组统计和 Pearson 分析，再生成全数值分布、分组箱线散点及 mean±SD、关键散点和完整相关矩阵。图内采用稳定 ASCII 变量与组代码，中文图注保存原始字段、单位、样本量、统计定义及映射；颜色同时由形状冗余编码。

核心交付是三层预检。`layout_audit.json` 使用 Agg renderer 的真实文本边界检查画布越界、同轴 tick 重叠和裁剪，并记录修复前后；`accessibility_report.json` 计算相对亮度、文本对比、灰度及 protanopia/deuteranopia 模拟距离，不把诊断宣称为普适可分；`export_audit.json` 重新读取 PNG pHYs、PDF 字体程序和 SVG XML，检查 300 dpi、字体嵌入标记、活文本和 89 mm 物理宽度。硬预检失败会产生非零退出和 honest partial，不能被图件存在所掩盖。

适用于单主表的描述性发表图件。复杂实验设计、多表建模、显著性推断、空间或网络专用图不在范围内；色觉与灰度模型是筛查工具，最终投稿仍需遵循目标期刊规范并目检。

## 好效果

以下结果均来自明确标注的合成示例，不是正式案例结果或平台得分。

- 三组最小合成示例端到端退出 0，37 行全部保留，1 个缺失值和 1 个重复记录如实留痕；4 个图页均生成 PNG/PDF/SVG。
- 渲染器实际发现 2 处横轴标越界，自动修复后降为 0，未降低字号；主流程目检确认分组图、散点和热图无裁切。
- 独立文件审计测得 PNG 为 299.9994 dpi（整数 pHYs 换算），PDF 含字体程序标记，SVG 保留活文本且宽度为 89 mm。
- 九连续变量压力测试生成 3 个上三角热图块，61 个显示单元覆盖所有不重复变量对，并另存完整 81 单元矩阵；布局、无障碍硬检查和导出检查均通过。
- 无可用数据测试保留动态 `case_id`、原始契约和 uncertainty，状态为 partial，退出码为 4。

与只生成图片的基础流程相比，新增价值是渲染后仍可机器核验的布局、条件化无障碍诊断与独立导出审计。平台基础 Agent 对照和正式评分由组织方生成，本提交不虚构增益数值。详见 `references/validation.md`。
