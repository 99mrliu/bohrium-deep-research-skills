# 可运行最小示例（合成）

本例全部节点和关系均为合成内容，不代表科学结论。`synthetic_source.svg` 故意把 `Receptor → Kinase` 画反，权威计划要求改回并转成 3:4 竖版。

1. 将 `synthetic_source.svg` 用可用渲染器转成 PNG（本地可使用 CairoSVG），作为图像编辑工具的参考图。
2. 校验计划：

```bash
python3 ../scripts/validate_repair_plan.py \
  --plan synthetic_plan.json --report plan_report.json
python3 ../scripts/compile_edit_prompt.py \
  --plan synthetic_plan.json --out edit_prompt.txt
```

3. 调用实际图像编辑工具，参考原图，使用完整 `edit_prompt.txt`，要求保留三个精确标签和两条关系 `Receptor → Kinase → Response`，仅修正反向边并改为竖向排列。保存真实返回图片为 `corrected.png`。不得用原图重命名冒充编辑结果。若仅宽高比不符，可用 `python3 ../scripts/fit_canvas.py --input corrected.png --output fitted.png --aspect 3:4 --report canvas_report.json` 无裁切补边，并重新目检 `fitted.png`。
4. 打开 `corrected.png`，按 `synthetic_audit.template.json` 的字段另写 `visual_audit.json`。模板中的占位状态必须替换为实际观察；若图像模型未正确改图，就如实记失败并输出 `partial`。
5. 将本目录的 `synthetic_case.json`、计划、审计和图片路径传给结果生成器：

```bash
python3 ../scripts/finalize_delivery.py \
  --case synthetic_case.json --plan synthetic_plan.json \
  --audit visual_audit.json --image corrected.png \
  --output-dir delivery --require-complete
```

本地开发验证采用过一张实际生成并由人工目检的合成修正图；提交包不收二进制图片，因此只保留可复现的文本输入、模板和命令。正式运行时必须在当前案例上重新执行生图与审计，不能把本说明中的历史检查当作当前案例结果。
