# 好任务

本 Skill 面向“从已有 matplotlib 作图脚本生成符合期刊技术规范、且预检证据可复核的单页科研图”。典型输入是 12 字段 JSON 要求与定义 `make_figure()` 的脚本；输出是目标 TIFF/PDF/EPS 和 `preflight.json`。它值得做，因为预览正常并不代表文件属性合格，而改 dpi 标签、直接去 alpha 或把 Type 3 当嵌入字体都会造成假通过。

不处理科学数据分析、任意绘图库、多页文件、PDF/X、CMYK PDF、未知 TeX 环境或外部软件转换；原始位图分辨率不足时不会编造细节。

# 好作品

入口 `export_artwork.py` 可直接被评测器执行；`artwork_core.py` 完成确定性规范化与文件实测。流程为：冻结要求 → 隔离调用作图脚本 → 按白底等效公式拼合 alpha（含线对象和色条继承透明度）→ 加粗细线 → 精确尺寸与排版完整性门禁 → TIFF 真实高 dpi 渲染或 PDF/EPS 矢量导出 → 字体嵌入/转曲 → 再读文件逐项测量。PDF 仅删除解码后全部样本为 255 的冗余软蒙版，真实半透明蒙版不会隐藏。

字体嵌入通过 TrueType Type 42 实现；转曲使用 Matplotlib 布局信息和 TextPath，正确处理 DPI、旋转、对齐、多行和数学公式。预检读取 TIFF 标签与像素、PDF 字体描述符/ExtGState/SMask/位图 bbox/描边并实际渲染、EPS 边界框/字体/线宽/字形操作，不把要求值当测量值。`scripts/validate_bundle.py` 另外检查纯文本提交契约。

复用只需替换要求 JSON 和作图脚本。公开题面下载与两份公开示例的实际运行记录在工作区 `inputs/`、`outputs/final/public_A`、`outputs/final/public_B`，不进入纯文本提交包。

# 好效果

先编写并运行失败复现：入口不存在时合成 PDF 用例按预期非零退出，证据为项目 `validation/failure-before.log`。实现后公开示例 A（85 mm、600 dpi、RGB、LZW TIFF）和 B（89 mm、300 dpi、PDF 嵌入字体）均 `all_pass=true`。

14 项回归全部通过：RGB/LZW/CMYK/未压缩/灰度 TIFF、PDF 嵌入与转曲、EPS 嵌入与转曲、alpha 白底等效公式、线对象 artist alpha 拼合、低分辨率位图如实拒绝、原生高分辨率位图通过、转曲几何边界、三种格式重复运行字节一致、文件大小超限和非法要求拒绝。

实际查看了公开 TIFF 与 PDF、含热图合成 PDF，以及同几何的转曲 PDF 预览：标题、上下标、图例、坐标轴标题和色条完整；目检中发现并修复了转曲字形 DPI 变换和视野外刻度误转曲问题。EPS 文件已做结构/字体/线宽/单页尺寸实测，但本机允许库不能直接渲染 EPS，未声称外部软件兼容。

限制：合成 PDF 热图原生仅 16×12 像素，实测约 26 dpi，`dpi` 诚实判为不通过；没有用插值放大伪装合规。没有运行未公开案例或官方 Harness，不报告正式得分。
