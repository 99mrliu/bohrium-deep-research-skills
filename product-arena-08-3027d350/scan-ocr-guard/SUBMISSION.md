# scan-ocr-guard 提交说明

## 好任务

扫描论文、弱文字层和乱码 PDF 不能把“没有可靠文字”直接当作“文中未报告”。本作品处理像素到证据的恢复过程：按页判断文字层状态，只对缺失、薄弱或乱码页面执行渲染与 OCR，并把识别文本、坐标、置信度和待复核区域一并交付，避免无依据的拼写修复和数值猜补。

## 好作品

运行命令：

```bash
python3 /skills/weekly-skill/scripts/scan_ocr_guard.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

主程序使用 Python 标准库和 Poppler `pdftotext`/`pdftoppm`；OCR 优先使用 Tesseract，在 macOS 可回退到随附的 Swift/Vision 文本脚本。默认 200 DPI。输出包括逐页 TXT/TSV/JSON、`blocks.jsonl`、`ocr_text.md`、`review_queue.json`、`audit.json`、`manifest.json` 和早期 partial `result.json`。PNG 只写入 `/app/work/rendered`。

Agent 根据真实问题填写原始 `output_contract` 的全部字段，逐项目检复核队列，再运行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

若存在尚未目检的复核项，不能以 `success` 收尾；部分完成应使用 `--status partial`。收尾脚本检查 `case_id`、契约字段和引用 block ID，并重算 manifest，但不宣称证明语义正确性。缺工具、加密/损坏 PDF、空页和低置信文字均保留明确失败或不确定性记录。

## 好效果

本地真实测试使用运行时生成的合成图像型 PDF，不包含正式案例答案。Swift/Vision 后端在 200 DPI 渲染页上识别出全部 5 行，包括 `Observed value: 42.6 units` 与 `Missing result: not reported`；渲染 PNG 已目检。合成答案引用两个实际 OCR block ID，并通过契约、引用和 manifest 收尾检查。健康原生页跳过 OCR、`--force` 全页 OCR、缺失/损坏输入和无 OCR 后端等异常路径也已测试。

本地方案没有运行 Linux Tesseract 后端，因此该后端仅完成实现而未做本地端到端验证；Vision 的 token 置信度继承自行候选，不能解释为独立词级校准。上述结果是合成软件测试，不是与基础 Agent 的正式对照，也不是官方分数。公开仓库提供全部脚本、后端选择规则、异常说明和可复跑合成示例。
