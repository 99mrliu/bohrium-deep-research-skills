# 好任务

本 Skill 面向“从已有 matplotlib 作图脚本生成符合期刊技术规范、且预检证据可复核的单页科研图”。典型输入是 12 字段 JSON 要求与定义 `make_figure()` 的脚本；输出是目标 TIFF/PDF/EPS、实测 `preflight.json`，以及满足动态 `output_contract` 的 `result.json`。它值得做，因为预览正常并不代表文件属性合格，而改 dpi 标签、直接去 alpha、把 Type 3 当嵌入字体或省略结果契约都会造成假通过。

不处理科学数据分析、任意绘图库、多页文件、PDF/X、CMYK PDF、未知 TeX 环境或外部软件转换；原始位图分辨率不足时不会编造细节。

# 好作品

入口 `export_artwork.py` 可直接被评测器执行；`artwork_core.py` 完成确定性规范化与文件实测；`result_contract.py` 发现真实 `case_id` 与动态 `output_contract` 并生成 `result.json`。流程为：冻结要求 → 隔离调用作图脚本 → 按白底等效公式拼合 alpha（含线对象、色条、colormap、uint8 RGBA 图像）→ 加粗细线 → 精确尺寸与排版完整性门禁 → TIFF 真实高 dpi 渲染或 PDF/EPS 矢量导出 → 字体嵌入/转曲 → 再读文件逐项测量 → 校验结果契约与真实文件存在性。PDF 仅删除解码后全部样本为 255 的冗余软蒙版，真实半透明蒙版不会隐藏。

字体嵌入通过 TrueType Type 42 实现；转曲使用 Matplotlib 布局信息和 TextPath。预检读取 TIFF 标签与像素、PDF 字体描述符/ExtGState/SMask/位图 bbox/描边并实际渲染、EPS 边界框/字体/线宽/字形操作与“图像矩阵 × 当前 CTM”的有效位图尺寸，不把要求值当测量值。`scripts/validate_bundle.py` 另外检查纯文本提交契约。

复用只需替换要求 JSON 和作图脚本；若平台另行提供 `case.json`/`input.json`，入口会保留其中 `case_id` 并适配其 `output_contract`。公开题面与两份公开示例的实际运行记录在工作区 `inputs/`、`outputs/`、`validation/`，不进入纯文本提交包。

# 好效果

先编写并运行失败复现：R2 基线在成功导出后缺少 `result.json`，且 EPS 内嵌位图缺少有效 DPI 检查；两项测试均实际失败，证据为 `validation/failure-r2-before.log`。修复后 19 项回归全部通过，覆盖三种格式、字体嵌入/转曲、alpha 白底等效公式、uint8 RGBA、colormap alpha、低分辨率位图如实拒绝、动态结果契约与未知字段诚实降级、文件大小拒假、非法输入和确定性。

公开示例 A（85 mm、600 dpi、RGB、LZW TIFF）和 B（89 mm、300 dpi、PDF 嵌入字体）均 `all_pass=true`。新高分辨率合成 PDF 实测位图 906.437 dpi、合成 EPS 实测 423.714 dpi，均通过；动态 `output_contract` 案例保留 `case_id=synthetic-r2-dynamic`，四个声明字段全部存在且状态为 `complete`。公开 A/B 与两种合成图件的图文件、`preflight.json`、`result.json` 独立重复运行均逐字节一致。

实际查看了公开 TIFF、公开 PDF 和合成 PDF 渲染：曲线、白底等效阴影、数学单位、图例、坐标轴、双子图与 RGBA 面板完整，无裁切或重叠。EPS 已做结构、字体、线宽、单页尺寸和有效 DPI 实测；本机允许库不能直接栅格化 EPS，未声称外部排版软件兼容。

限制：低分辨率原始位图会如实不通过，没有用插值放大伪装合规；没有运行未公开案例或官方 Harness，不报告正式得分。
