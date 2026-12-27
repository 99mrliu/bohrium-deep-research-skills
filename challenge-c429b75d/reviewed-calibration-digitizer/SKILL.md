---
name: reviewed-calibration-digitizer
description: 科研曲线图片的数据恢复与可编辑重绘。Agent 先读取 PNG/JPG、meta.json 与 case.json，目检并确认像素标定；脚本随后只做可验证的坐标映射、按声明颜色分离、data.csv 导出、活文本/真实矢量 figure.svg 生成和动态 result.json 合同校验。用于二维线性横轴、线性/对数/比例纵轴的折线或竖棒图；不用于把位图包进 SVG、伪造原始测量或处理严重遮挡。
---

# Reviewed-Calibration Digitizer

恢复值是图片像素的估读，不是遗失的实验记录。主线是**先由 Agent 核对坐标系，再让确定性脚本标定和导出**；不要让脚本在不可信坐标框上继续复杂识别。

## 固定入口与输入

Skill 挂载为 `/skills/weekly-skill`，本地目录下根入口和兼容入口都必须可用：

```bash
python3 "$SKILL_DIR/digitize.py" IMAGE META.json OUTPUT_DIR
# 等价兼容入口：
python3 "$SKILL_DIR/scripts/digitize.py" IMAGE META.json OUTPUT_DIR
```

平台案例通常在 `/input/case.json`，图片和 `meta.json` 由 case 引用。`digitize.py` 会自动读取图片目录下的 `case.json`、`output_contract.json` 和可选 `calibration.reviewed.json`，也接受 `DIGITIZE_CALIBRATION` 环境变量。不要只根据文件名猜图；先读 case、meta 和实际图片。

## Agent 执行步骤

1. **建立早期结果。** 读取 `/input/case.json`、`task.md`、全部引用文件，记录真实 `case_id`、图像尺寸、轴名称/刻度/范围和系列名称/颜色/类型。先运行：

   ```bash
   python3 "$SKILL_DIR/scripts/run_case.py" --case /input/case.json \
     --input-dir /input --work /app/work --out /app/output
   ```

   适配器会先写真实 `case_id` 的 `partial/result.json`，再定位图片与 meta，调用同一个根入口。若采用题面直接命令，也必须检查 sibling case 合同已被读取。

2. **生成并目检标定。** 运行自动建议：

   ```bash
   python3 "$SKILL_DIR/scripts/calibrate.py" IMAGE META.json /app/work/calibration.auto.json
   ```

   打开原图，核对自动建议的 `plot_box`（绝对像素 `[left,top,right,bottom]`）、`x_ticks`/`y_ticks`（`[数值,像素]`）以及 `legend_boxes`。自动框不可信时必须在 `/app/work/calibration.reviewed.json` 中改正；坐标系、单位和轴类型以 meta 为准，像素位置以目检原图为准。至少两条刻度且覆盖轴端。标定文件格式见 `references/runtime-contract.md`。

3. **只做确定性恢复。** 用审核后的标定运行：

   ```bash
   DIGITIZE_CALIBRATION=/app/work/calibration.reviewed.json \
   python3 "$SKILL_DIR/digitize.py" IMAGE META.json /app/output
   ```

   脚本校验图像 SHA256、标定顺序与轴范围，在线性/log10 空间拟合刻度；仅按 meta 声明颜色取图内像素。折线按列取颜色支持的中位像素，竖棒按连续色带取中心与离基线更远的值边。它不读取任何真值文件，不生成看似合理但图中没有的数据。

4. **检查真实产物。** `/app/output` 必须至少有 `data.csv`、`figure.svg`、`result.json`，另有 `calibration.json`、`recovery_qc.json`、`uncertainty.json`、`style.json`、`svg_manifest.json`。CSV 表头逐字为 `series,x,y`；SVG 必须含活 `<text>`、逐系列 `<g>`、真实 `<path>`/`<rect>`/`<line>`，不得含 `<image>`。

5. **目检与合同收束。** 重新打开 SVG，核对轴方向、刻度、轴名、图例、颜色、折线/竖棒形状以及有无图例像素误入数据。然后运行：

   ```bash
   python3 "$SKILL_DIR/scripts/audit_output.py" /app/output
   python3 "$SKILL_DIR/scripts/finalize_result.py" /input/case.json /app/output \
     --fields /app/work/result_fields.json --status complete
   ```

   `result_fields.json` 由 Agent 按案例实际合同填写；常见产物字段脚本可自动映射，未知必需字段不得编造。缺图、系列无数据、标定哈希不符或合同字段未满足时保持 `partial/failed`。

## 平台命令与限制

若 case 不叫 `case.json`，用 `--case` 指定。退出码：`0` 完整，`2` 可用部分结果，`3` 致命失败。脚本仅依赖 Python 3、NumPy、Pillow；不调用网络、OCR、Matplotlib、SciPy 或 OpenCV。

支持二维折线/竖棒、线性横轴、线性/对数/按框高比例纵轴、多颜色系列和审核后的图例区域。不处理双轴、三维/透视、无可见基线堆叠柱、同色不可区分多线、严重遮挡或元数据与图片冲突。无法唯一恢复时输出已能辨认的数据并明确 `partial`，不要用原 PNG/JPG 冒充矢量。
