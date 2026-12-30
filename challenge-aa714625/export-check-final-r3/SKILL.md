---
name: artwork-export-preflight
description: 按期刊技术要求从 matplotlib make_figure() 脚本导出 TIFF、PDF 或 EPS，并对实际文件执行尺寸、DPI、色彩、压缩、字体、线宽、透明度与大小预检。适用于给定 12 字段 JSON 规范和单页科研图稿；不负责科学数据分析、任意绘图库或 Ghostscript/Inkscape 转换。
---

# 规范导出与文件检查

## 运行契约

平台直接执行提交包根目录入口，不会等待 AI 现写脚本：

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

输出固定为 `file_name` 指定的图文件、`preflight.json` 和 `result.json`。`result.json` 保留真实 `case_id`，并动态适配要求 JSON 或同级 `case.json`/`input.json` 中的 `output_contract`（含 `required`、`required_fields`、`fields`、`properties` 或直接字段映射）；未知必需字段写 `null` 并降为 `partial`，绝不填造值。配置校验提前失败时也从原始 JSON 保留案例身份与契约字段。退出码：`0` 全部实测通过；`2` 已产出文件但有检查不通过；`1` 输入/布局/读取失败，并写诚实失败报告。

## 强制工作流

1. **校验 12 字段契约。** 文件名必须是无路径的 basename，扩展名与实际格式一致；尺寸、DPI、大小必须为正有限数；TIFF 必须有色彩模式；PDF/EPS 必须明确字体策略。
2. **隔离调用作图脚本。** 使用 Agg 后端，以独立模块名加载用户脚本，只调用 `make_figure()` 一次。导入时污染的 `savefig.bbox`、默认 dpi、Type 3 等 rcParams 在返回 Figure 后统一覆盖；不改写作图脚本文件。
3. **只做允许的规范化。** 目标宽度精确设为 `width_mm/25.4` 英寸；高度按原图宽高比计算并受 `max_height_mm` 限制。半透明对象按 `c_out = alpha*c + (1-alpha)*1` 逐个合成到白底；线宽低于下限的描边统一加粗；位图插值设为 `none`。不增删数据、标签、图例或坐标轴。
4. **重排与完整性门禁。** 禁用自动紧裁边，执行带内边距的布局；逐步缩小越界文字但保留全部文字。刻度可见性依据 Tick 数据位置和轴视图区间判定，不能把带向外 padding 的文字锚点误当成刻度位置；视野内刻度必须保留，视野外刻度不绘制也不转曲。仍有可见文字越界时非零失败，不输出伪成功。
5. **真实渲染。** TIFF 先按目标 dpi 光栅化，再转 RGB/CMYK/Grayscale 并按需 LZW 保存，绝不先低分辨率渲染再放大。PDF/EPS 保留矢量路径和文字；位图有效分辨率来自文件中的像素数与物理放置尺寸。
6. **字体策略。** `embed` 使用 TrueType Type 42 嵌入并保持文字可提取；`outline` 将每个可见 Text 的布局、旋转、对齐和数学公式转换为字形 Path，文件不得残留字体或文字。转曲同时兼容 Matplotlib 旧版四元组与 3.11 新版三元组布局记录；EPS 同样支持嵌入与转曲。
7. **再读文件测量。** TIFF 用 Pillow 读像素、dpi、模式、压缩标签与透明信息；PDF 同时用 pypdf/PyMuPDF 读页数、物理尺寸、字体描述符、ExtGState/SMask、位图 bbox、描边宽度并实际渲染。Matplotlib 偶发输出全不透明白色 SMask，只删除解码后所有样本均为 255 的软蒙版，非不透明蒙版保留并判失败；EPS 解析 HiResBoundingBox、字体程序、stroke/setlinewidth、glyphshow 与图像矩阵。任何测量异常都不能写成通过。
8. **写报告。** 必填键严格对应题面；`measured` 是文件实测，不是配置复述。位图不足时保留原像素并判 `dpi=false`，不得通过插值或伪造标签掩盖。文件大小按 1024² 字节计算。
9. **图像目检。** 交付前查看实际 TIFF 或 PDF 渲染；确认文字、上下标、图例、面板和色条无裁切/重叠。EPS 本环境只能用允许的库解析，不能声称已在外部排版软件中打开。
10. **收齐结果契约。** 入口自动写 `result.json`：优先使用要求中的 `case_id`/`output_contract`，其次读取同级案例 JSON，最后以要求文件名 stem 作为 case id。文件型契约字段必须指向输出目录中真实非空文件；缺字段或文件不存在时状态诚实降级。

## 报告规则

- 所有格式必有 `format`、`width_mm`、`height_mm`、`file_size_mb`。
- TIFF 必有 `dpi`、`color_mode`；LZW 时必有 `compression`。
- PDF/EPS 必有 `fonts`、`min_line_width_pt`；PDF 含位图时必有有效 `dpi`。
- PDF/EPS 含嵌入位图时均实测有效 `dpi`；EPS 同时计入图像矩阵与当前 CTM，不能把图像矩阵单独宽度当成 72 dpi。
- `transparency_allowed=false` 时必有 `transparency`。
- `all_pass` 严格等于所有必填检查的布尔与；顶层 `measurement` 保留哈希、像素、字体、位图等可核验证据。

## 文件分工与复用

- `export_artwork.py`：平台入口、暂存原子替换、退出码与报告。
- `artwork_core.py`：规范化、导出、文件实测和判定。
- `result_contract.py`：发现案例身份与动态 `output_contract`，生成并校验 `result.json`。
- `scripts/validate_bundle.py`：提交包纯文本、数量、大小、frontmatter 与目录契约检查。
- `tests/test_export_artwork.py`、`tests/test_r2_contract.py`：继承的端到端、对抗、契约和确定性回归。
- `tests/test_r3_regressions.py`：新旧 Matplotlib 转曲、视野内刻度保留、失败契约与 `required_fields` 回归。
- `examples/fig_hazards.py`：明确标记的合成复现 fixture，含 alpha、细线、热图、公式和多子图。
- `examples/PROVENANCE.md`：公开/合成来源标注与可运行最小命令。
- `references/contract.md`：验收矩阵与限制。

## 边界

仅支持题面约定的 matplotlib Figure、TIFF/PDF/EPS 和预装库。低分辨率原始位图无法恢复真实细节，会如实失败。未知 TeX 依赖、极端复杂布局、外部字体授权、PDF/X 或 CMYK PDF 转换不在范围内；不依赖 Ghostscript、Inkscape、网络或新装包。
