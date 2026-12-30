---
name: xrd-selfcheck-final-r3
description: 对约定双面板 XRD 图稿包执行数据锁定的自查与最小修复；核对样品名、峰位、PDF 卡片、图例颜色、坐标刻度、字号和 PNG 导出，保留原始曲线路径与 SVG 元素 ID，并输出可核验 issues.json。平台代理随后按 case.json 的 output_contract 生成含 case_id 的 result.json，缺失产物必须诚实标记 partial。适用于含 data.json、figure.svg、figure.png 的固定模板，不用于任意科研图或物相鉴定。
---

# XRD 图稿自查与修复

## 目标与边界

把“看起来有问题”变成“哪一个有数据证据、应改什么、哪些必须保持不变”。唯一科学真源是输入目录的 `data.json`；SVG 只提供模板、元素身份和当前状态。不得补造峰、修改 `two_theta`/`intensity`、改写正确的曲线 `d`、增删文字元素或改变画布尺寸。

适用：题面声明的双面板模板，`column=single/double`，样品数、名称、峰位、卡片、刻度与栏宽在契约内变化。不适用：任意 SVG、缺少约定 ID 的模板、未知物相识别、晶体结构分析、Rietveld 精修、从栅格图恢复实验数据。

## 运行契约

平台直接执行，不会等待 AI 现写脚本：

```bash
python -X utf8 fix_figure.py <图稿包目录> <输出目录>
```

输入必须有 `data.json`、`figure.svg`；`figure.png` 与 `tools/svg2png.py` 按公开包提供。输出固定为：

- `figure.svg`：修复后的可编辑矢量图；
- `figure.png`：从该 SVG 以 300 dpi 重新导出，并带 dpi 元数据；
- `issues.json`：JSON 数组，每项仅含 `element`、`problem`、`fix`。

`result.json` 属于平台测试代理的统一交付文件，不是根入口的第四项输出。代理必须读取当次 `/input/case.json` 的真实 `case_id` 与完整 `output_contract`，在图像目检后运行 `scripts/result_contract.py`，把真实产物复制到声明路径并生成 `/app/output/result.json`。缺少必需产物、必需字段无法映射或目检失败时，使用 `--partial --error <原因>`；不得猜测 schema、伪造路径或声称 `complete`。

## 强制工作流

1. **冻结输入。** 记录 `data.json`、SVG、PNG 的 SHA-256；解析 SVG ID、画布、曲线路径和文本。缺少必需 ID、数据非有限值、横坐标非严格递增、峰/卡片字段非法时非零退出，不产出“成功”结果。
2. **校准坐标。** 只用 `xtick-a{k}`/`xtick-b{k}` 的数值与 x 坐标建立双向稳健仿射模型；另建“刻度序号→x”模型区分“数字错”与“刻度位置错”。少于两个可用刻度时停止，不猜坐标。
3. **逐元素对照数据。** 检查 `name-i`、`legend-i`、`plabel-i-j`、`card-i`、`sticks-i`、`xtick-*`；检查峰顶/卡片线的 x 坐标。Matplotlib 模板的卡片竖线是 `<path>`，也兼容 `<line>`；只改与数据不一致的文本或线坐标，正确卡片线保持原坐标字符串。
4. **颜色一致性。** 在曲线、样品名、图例线段、卡片文字/竖线之间取唯一众数颜色。只有唯一多数才修复；票数打平时不猜，保留歧义并在交付说明中披露。
5. **版式契约。** 普通文字字号须为 6–8 pt；化学式计量数使用下标；PDF 卡片号不得下标。只修复可证实的字号/下标问题，不凭目测批量移动正确文字。
6. **导出与比对。** 优先调用输入包 `tools/svg2png.py <svg> <png> 300`；失败或缺失时用同目录 `xrd_core.py` 的 PyMuPDF 参考导出器，最后才回退 Pillow。重新写入 300 dpi 元数据，核对像素宽度与 `width_cm`，并从输出 SVG 独立重渲染核对 PNG 像素一致性。
7. **后置门禁。** 再读输出，核对 ID/顺序完全不变、曲线路径逐字符串不变、`issues.json` 结构合法、PNG dpi/宽度合格。任一失败即非零退出。
8. **图像目检。** 查看实际 PNG，确认双面板、标签、图例和卡片没有裁切/重叠。目检是交付证据，不应伪造为脚本自动结论。
9. **统一交付。** 平台代理从 `/input/case.json` 读取契约，运行下列命令；将 `<修复输出目录>` 替换为根入口的实际输出目录。若产物不在声明路径，辅助脚本会复制真实文件；`result.json` 使用相对交付路径，不写入虚构的本机路径。

```bash
python -X utf8 /skills/weekly-skill/scripts/result_contract.py /input/case.json \
  --artifacts-dir <修复输出目录> --output-dir /app/output
```

辅助入口支持 JSON-Schema `properties/required`、输出列表和直接文件名映射。绝对声明路径仅取其文件名，拒绝 `..` 路径逃逸。契约未提供或存在未映射的必需字段时仍写 `result.json`，但状态必须为 `partial` 并列出错误。

## 判定规则

- `issues.json` 漏报和误报都失败，因此干净案例必须输出 `[]`。
- 每个问题只记一次，聚合同一元素的内容与位置问题；`element` 使用 SVG ID，PNG 问题固定为 `figure.png`。
- 一条有效记录必须同时指出当前错误和可执行修复，不能只写“已优化”。
- 不把“无法确定”写成“已修复”。输入超出声明模板时，明确失败比生成看似完整的图更可靠。

## 文件分工

- `fix_figure.py`：平台入口、参数校验、调用与退出码。
- `xrd_core.py`：数据校验、坐标校准、最小 XML 修复、问题清单、PNG 导出与后置断言。
- `scripts/result_contract.py`：平台代理的动态 `output_contract` 适配、真实产物复制、`case_id` 与 `result.json` 生成；缺失内容诚实报告 `partial`。
- `tests/test_fix_figure.py`：合成修复回归与对抗测试。
- `tests/test_delivery_contract.py`：完整/部分交付、字段完整性、路径映射与路径逃逸回归。
- `examples/generate_case.py`：明确标记的合成 fixture 生成器。
- `examples/result_case.json`：明确标记的合成契约包装器，用于真实公开图稿的本地交付演示。
- `references/contract.md`：验收矩阵、保留不变量与限制。

## 本地复现

在 bundle 根目录执行：

```bash
python3 -X utf8 -m unittest discover -s tests -v
python3 -X utf8 examples/generate_case.py /tmp/xrd-case --defects name-2 peak-1-1 dpi
python3 -X utf8 fix_figure.py /tmp/xrd-case /tmp/xrd-output
python3 -X utf8 scripts/result_contract.py examples/result_case.json \
  --artifacts-dir /tmp/xrd-output --output-dir /tmp/xrd-delivery
```

`result_case.json` 的 `case_id` 和 `output_contract` 是 synthetic 演示包装器，不是组织方隐藏案例；图稿修复回归使用同一公开数据集。测试只使用合成数据与题面公开样例，不代表隐藏案例得分。第三轮重新下载并核验公开数据集 `paper2arm-task-xrd-60bd1981-07f9732e@2`（manifest SHA-256 `caa7946fc031c10604229a26cd1dd5e4afa6dcf0342052dac50350f0a4ca94ee`）；未访问任何未公开案例。
