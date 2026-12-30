---
name: fluorescence-panel-final-r3
description: 将多页 16 位 TIFF、OME-XML 或同名 JSON 元数据确定性编译为可投稿荧光显微组图。适用于 1–4 样品、1–4 通道、8.3/17.1 cm 版宽；按发射波长排序、跨样品统一线性显示范围、规定伪彩 Merge、逐样品物理比例尺，并输出 SVG/PDF/300 dpi PNG、figure_info.json、result.json 与可核验 render_manifest.json。R3 保留 OME IFD 与通道页映射修复，补全 case_id 及 output_contract 顶层字段、严格键集合和诚实 partial。不裁剪、不旋转、不翻转、不伽马、不分割、不计数，也不替代人工图像目检。
---

# Fluorescence Panel Final

这是**脚本优先、证据可核验**的荧光显微组图 Skill。平台 Agent 的职责是核对输入、运行固定入口、执行独立审计并打开成品目检；不要让 Agent 临场重写图像处理脚本。

## 1. 适用输入

输入目录包含：

- `figure.json`：`width_cm` 为 `8.3` 或 `17.1`；`samples` 为 1–4 项，按数组顺序从上到下排版，每项有 `name` 和 `file`。
- 每个样品一个多页 16 位灰度 TIFF，每页一个通道。
- 元数据二选一：
  - OME-TIFF：TIFF tag 270 中的 OME-XML；读取 `Pixels` 的 `PhysicalSizeX`、`PhysicalSizeXUnit`、`SignificantBits` 和 `Channel` 的 `Name`、`EmissionWavelength`。`PhysicalSizeXUnit` 省略时按 µm；支持 `&#181;`。
  - 普通 TIFF + 同名 JSON：文件名去掉 `.ome`/`.tif` 后加 `.json`；所有键名大小写不敏感。
- 物理像素尺寸单位支持 `nm`、`µm`、`μm`、`um`；有效位深 12–16，缺省 16。

同一组样品的通道名和发射波长必须一致。OME 的 `TiffData FirstC/IFD` 用于把逻辑通道映射到实际 TIFF 页；**省略 `IFD` 时按 OME 规范取 `0`，绝不能取 `FirstC`**。普通 TIFF 的 `Channels` 列表按页顺序解释；若导出器额外提供 `IFD`/`Page`/`PageIndex` 则采用该显式页号。最终列顺序始终按发射波长升序，而不是文件页顺序。脚本会扫描所有 TIFF 页的 tag 270 寻找 OME-XML，并校验页号唯一、`SizeX/SizeY` 与真实页尺寸一致。

## 2. 唯一运行入口

在本 Skill 根目录执行：

```bash
python -X utf8 make_figure.py <输入目录> <输出目录>
```

例如：

```bash
python -X utf8 make_figure.py /input/example /app/output
```

脚本仅依赖预装的 `numpy`、`matplotlib`、`Pillow`，不使用 `tifffile`、`scikit-image`、OCR、网络或生图模型。

## 3. 确定性规则

1. **完整视野**：每幅图只调用一次 `imshow`，`interpolation='none'`、`origin='upper'`、等比例显示；不裁剪、不翻转、不旋转、不拉伸。
2. **通道对应**：先按元数据名映射页，再按发射波长升序排；跨样品通道集合或波长不一致时失败。
3. **统一显示范围**：对每个通道，把所有样品原始像素合并；统一使用 `[0, ceil(合并像素 99.9 百分位)]` 的线性范围。该上限不低于 99 百分位，所有样品记录完全相同的原始灰度范围。
4. **灰度与 Merge**：灰度图是中性 RGB；Merge 将各通道归一化后按波段颜色相加并截断到 `[0,1]`。`<490 nm` 蓝，`490–560 nm` 绿，`560–640 nm` 品红，`>=640 nm` 灰白。禁止红绿配色。
5. **比例尺**：每个样品使用自己的 `PhysicalSizeX`。在 `1/2/5×10^n` 中选择占图宽 8–40% 且最接近 20% 的值；小于 1 µm 时标注为 `nm`，否则标注为 `µm`。使用无描边填充矩形，使可见长度等于数据空间长度。
6. **版式**：一行一样品、一列一通道；通道数 ≥2 时末列加 Merge，单通道不加。所有文字 7 pt；长通道名自动换行，避免窄栏重叠。
7. **位图分辨率**：SVG 嵌入原分辨率位图；PNG 以 300 dpi 导出。`svg.fonttype='none'` 保持活文字。

## 4. 输出契约

输出目录写入：

| 文件 | 内容 |
|---|---|
| `figure.svg` | 位图显微图像 + 可编辑文字；必需 `gid` 完整 |
| `figure.pdf` | 矢量文字版式 PDF |
| `figure.png` | 300 dpi 位图组图 |
| `figure_info.json` | 题面精确结构：样品顺序、像素尺寸、位深、按列顺序的通道与原始灰度显示范围 |
| `result.json` | 始终含真实 `case_id`；无契约时 `status="success"`，有契约时按字段填充情况使用 `complete` 或诚实 `partial`；声明的 `output_contract` 字段置于顶层 |
| `render_manifest.json` | 输入 SHA256、页映射、通道顺序/颜色、图像几何、比例尺数值与渲染政策 |

必需 `gid`：

- `img-<i>-<k>`、`merge-<i>`；
- `chlabel-<k>`、`chlabel-merge`；
- `name-<i>`、`scalebar-<i>`、`scalelabel-<i>`。

`i` 按 `figure.json` 样品顺序，`k` 按发射波长升序。

`result.json` 的契约字段支持列表、字段映射和 JSON Schema 风格声明。未知必填字段保留为空并将状态降为 `partial`；`additionalProperties=false` 时不添加契约外字段。具体映射见 `references/result-contract.md`。最小可运行示例见 `examples/README.md` 与 `examples/minimal_synthetic.py`，其像素明确标注为原创 synthetic；真实公开来源与调用方式也在该说明中列出。

## 5. 独立审计与目检

```bash
python -X utf8 scripts/audit_figure.py <输入目录> <输出目录>
python -X utf8 scripts/self_check.py <回归工作目录> --public <公开示例目录>
```

`audit_figure.py` 不信任 manifest 的结论：它重新读取 TIFF/元数据，逐像素比对 SVG 内嵌灰度与 Merge，检查跨样品显示范围、`figure_info.json`、`gid`、活文字、6–8 pt 字号、宽高比、嵌入分辨率、比例尺 8–40% 占比与 <1% 物理长度误差、PNG 300 dpi。它写 `audit_report.json`，失败返回非零。

`self_check.py` 生成原创合成案例，覆盖 1/2/4 通道、1/2/4 样品、OME 页乱序、OME 分块 `TiffData` 且省略 `IFD`、侧文件大小写、nm/µm/um、缺省单位与位深、非方形图、长短通道名、确定性、缺元数据、通道集合冲突、记录篡改、严格输出契约及未知必填字段的诚实 `partial`。

最后必须打开 `figure.png` 和 `figure.svg` 目检：样品顺序、通道标题、Merge 颜色、比例尺位置、文字是否重叠、图像是否完整。若失败，修正输入或脚本后重跑；不要手改 SVG/JSON 掩盖问题。

## 6. 失败与边界

- 缺少元数据、页数不足、非标量整数 TIFF、重复通道名、跨样品通道不一致、波长重复、非法单位/版宽/位深时返回非零，不伪造成功输出。
- 不支持 RGB/多通道同页 TIFF、Z/T 多维堆叠、非等比 X/Y 像素、需要裁剪或旋转的输入，也不执行细胞计数、分割、定量或诊断。
- 显示范围是全局线性对比度政策，不是逐细胞曝光校正；极亮饱和像素可能被显示上限截断，但原始 TIFF 不被修改。
- 公开示例与合成回归不等于官方隐藏评分；GitHub URL 仅为既定发布路径，本 Skill 不执行推送或正式提交。
