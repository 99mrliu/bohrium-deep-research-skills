# 可运行最小示例（合成）

本例全部节点和关系均为合成内容，不代表科学结论。`synthetic_source.svg` 故意把 `Receptor → Kinase` 画反，权威计划要求改回并转成 3:4 竖版。

1. 将 `synthetic_source.svg` 用可用渲染器转成 PNG，作为图像编辑工具的参考图。
2. 校验计划：

```bash
python3 ../scripts/validate_repair_plan.py \
  --plan synthetic_plan.json --report plan_report.json
```

3. 调用实际图像编辑工具，参考原图，保留三个精确标签和两条关系 `Receptor → Kinase → Response`，仅修正反向边并改为竖向排列。保存真实返回图片为 `candidate.png`，不得用原图重命名冒充编辑结果。
4. 打开 `candidate.png`，按 `synthetic_audit.template.json` 另写 `precanvas_audit.json`，记录实际像素、节点框和整条边路径。若存在工具附加带，目测量其高度并确认带内没有科学内容。
5. 本次开发所用合成返回图为 1086×1510，底部实测有 62 px 工具附加带，主体为 1086×1448。对该特定图片运行：

```bash
python3 ../scripts/finish_canvas.py --input candidate.png --output finished.png \
  --crop-bottom 62 --confirm-tool-watermark --aspect 3:4 \
  --audit-in precanvas_audit.json --audit-out finished_audit.json \
  --report canvas_report.json
```

其他图片不得照抄 62。脚本会变换审计坐标并强制要求重新目检。打开 `finished.png`，逐条复审后更新 `finished_audit.json` 的尺寸、水印和状态字段。
然后将审计绑定到当前图片字节：

```bash
python3 ../scripts/seal_visual_audit.py --audit finished_audit.json \
  --image finished.png --confirm-visual-reaudit --report seal_report.json
```

只有布局、全部节点、全部边、水印和问题清单均已复审通过时才使用 `--confirm-visual-reaudit`。复制或转码图片后必须重新封存。
6. 定稿并检查可编辑源：

```bash
mkdir -p delivery
cp finished.png delivery/corrected.png
python3 ../scripts/finalize_delivery.py \
  --case synthetic_case.json --plan synthetic_plan.json \
  --audit finished_audit.json --image delivery/corrected.png \
  --output-dir delivery --require-complete
```

预期真实生成 `corrected.png`、`editable_layout.svg`、`edit_manifest.json`、`visual_audit.json`、`modification_notes.md` 和 `result.json`。重新打开最终 PNG，并用可用 SVG 渲染器检查 `editable_layout.svg`：节点、活文本和箭头应可分别编辑，方向与审计一致。

本地开发已用实际生成图完成上述裁带、比例、逐边路径和 SVG 渲染回归。提交包不收二进制图片，因此只保留文本输入、模板和命令；正式运行时必须在当前案例上重新执行生图与审计。

## 一键合成回归

```bash
python3 ../scripts/regression_test.py
```

该命令在临时目录真实渲染带工具带的合成候选图，执行裁带、精确尺寸适配、SHA256 封存、定稿和 SVG 生成，并检查过期审计、第三节点穿线、契约类型与确定性。需要 Pillow；它不会读取隐藏案例，也不会把合成结果当作正式科学结论。
