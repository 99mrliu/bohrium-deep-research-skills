# 验收矩阵与诚实性边界

| 契约 | 实现 | 文件证据 |
|---|---|---|
| 根目录入口与三参数调用 | `export_artwork.py` | CLI 实际运行 |
| TIFF/PDF/EPS 真格式、单页 | magic、Pillow/pypdf/PyMuPDF/EPS 头 | preflight format + measurement |
| 宽度 ±0.5 mm、高度上限 | 精确 figsize；文件实测 | width_mm/height_mm |
| TIFF 300–1200 dpi 且真实像素 | 目标 dpi 光栅化后保存 | pixels + dpi |
| RGB/CMYK/Grayscale、LZW | Pillow 模式转换和 TIFF tag 259 | color_mode/compression |
| PDF/EPS 非 Type 3 嵌入、文字可提取 | Type 42；字体描述符递归检查 | fonts + measurement.fonts |
| PDF/EPS 全文字转曲 | 新旧 Matplotlib 布局记录 + TextPath；Tick 数据位置判定刻度可见性 | 无字体/文字后置断言 + 刻度保留回归 |
| 每条描边不低于下限 | 绘制前加粗，文件读取实际线宽 | min_line_width_pt |
| 禁止 alpha/透明通道 | 白底等效拼合；PDF ExtGState/SMask、TIFF 透明信息 | transparency |
| PDF 位图有效 dpi | 像素数 / 实际 bbox | dpi + measurement.bitmaps |
| EPS 位图有效 dpi | 像素数 /（图像矩阵 × 当前 CTM 的实际放置尺寸） | dpi + measurement.bitmaps |
| 矢量不被整体栅格化 | 后端保留路径；PDF 实际渲染检查 | render_pixels + drawings |
| 文件大小 MB=1024² | 实际字节数 | file_size_mb |
| 文字与内容完整 | 越界文字门禁；实际图像目检 | 失败即非零 + 目检记录 |
| 可复现 | 固定 PDF 时间戳/EPS CreationDate | 三格式双运行字节比对 |
| result.json 动态契约 | case_id 原值、required/required_fields/fields/properties/直接映射全字段、真实文件存在性；提前失败仍保留契约 | result.json |

## 不允许的“假合规”

- 只改 TIFF dpi 头，不按目标 dpi 渲染。
- 把 `alpha` 直接删掉而不做白底等效合成。
- 把 Type 3 或未嵌入字体报告成 embed。
- 把低分辨率位图插值放大后声称恢复细节。
- 将配置要求值复制为 `measured`。
- 省略 `result.json`、丢弃动态 `output_contract` 字段，或把未知字段伪造成成功值。
- 未在外部软件打开却声称期刊系统已验证。

## 已知限制

本实现只使用 matplotlib、numpy、Pillow、PyMuPDF、pypdf 和标准库。低分辨率原始位图会如实不通过；EPS 在本机不做像素渲染；复杂/未知 TeX、外部字体授权、PDF/X 与 CMYK PDF 不支持。文件通过技术预检不等于科学内容正确，也不保证任何未测试期刊系统的接受。
