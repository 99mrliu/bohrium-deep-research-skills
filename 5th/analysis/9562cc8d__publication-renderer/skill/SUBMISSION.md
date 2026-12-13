# 科研数据可视化提交：Publication Renderer

## 好任务

科研图完成分析后仍常因物理栏宽、缩图字号、灰度不可辨、字体缺失或导出规格错误而返工。仅检查“文件已保存”不能发现低分辨率、字体未嵌入、SVG 文字轮廓化或中文豆腐块。本作品聚焦下游出版渲染与导出后预检，适用于需要正式报告或投稿图件的表格/SQLite 案例；不修改科学结论，也不把自动文件检查冒充完整的出版商验收。

## 好作品

Skill 安装到 `/skills/weekly-skill` 后运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --case /input/case.json --input /input --output /app/output
```

程序在导入绘图库前写入 `partial`，读取实际任务与数据，保留原 `case_id`、原始 `output_contract` 及其全部字段。它完成真实清洗和描述统计，再按 89/183 mm 成品尺寸设置不小于 7 pt 的文字与不小于 0.6 pt 的轴线。类别除 Okabe–Ito 颜色外还使用点形或纹理；图面标注样本量、面板字母和误差定义。默认导出 600 dpi PNG、请求嵌入 TrueType 的 PDF 与保留活文本的 SVG。

导出后程序逐块检查 PNG CRC、像素与 pHYs DPI，检查 PDF 字体流标记和 SVG 可解析活文本，并从主 PNG 生成 150 dpi 彩色与灰度预览。CJK 字体缺失时用稳定代码替换图内非 ASCII 标签，中文图注与映射保留并披露限制。`preflight.json`、`figure_spec.json`、`run_manifest.json` 和实际代码支持复核；失败保留真实部分产物并标 `partial` 或 `unable_to_determine`。

规范见 `references/export_profiles.md` 与 `references/visual_qa.md`；`examples/` 为明确标注的合成示例。依赖仅为 Python 3、NumPy 和 Matplotlib。

## 好效果

25 行合成示例真实运行后移除 1 个完全重复行，保留缺失而不插补，生成 183×84 mm、600 dpi 的双面板图。自动预检确认 PNG 物理 DPI、PDF 字体流标记和 SVG 活文本；彩色与灰度缩图已目检，未见明显裁切，类别在灰度下仍可由点形与纹理区分。同一输入两次运行的统计、图件规格和输出哈希一致。无 CJK 字体的 89 mm 单栏测试以代码映射避免豆腐块；空表测试返回 `unable_to_determine`。

新增整数类别合成测试正确选择 `class` 为分组、`feature_a` 为响应，保留列表形式合同字段的原生 JSON 类型。上述证据来自合成示例与文件级预检，未冒充平台固定案例结果；尚需平台的基础 Agent/Skill Agent 对照来评价实际相对增益。
