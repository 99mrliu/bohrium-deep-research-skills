# ocr-evidence-ledger 2.0 提交说明

## 好任务

扫描论文、弱文字层和乱码 PDF 不能把“没有可靠文字”直接当作“文中未报告”。本作品处理像素到证据的恢复：按页选择 OCR，保留原始识别文本、词框与置信度，用双遍分割一致性排队复核，并把人工目检回执绑定到实际渲染图哈希。它聚焦文本/OCR 保真，不与原生版面解析 bundle 共享代码或资源。

## 好作品

```bash
python3 /skills/weekly-skill/scripts/scan_ocr_guard.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

主程序仅用 Python 标准库、Poppler 和 Tesseract；提交包不含 Swift 或其他不支持扩展名。健康原生页默认跳过 OCR，缺失/薄弱/乱码页以 200 DPI 渲染。每个 OCR 页分别执行 PSM 3 与 PSM 6，原始文字不改写，逐行记录 `consensus_score`、对端文本与复核原因。含数字 token 在低置信或低共识时强制复核，常见 0/O、1/l、5/S 混淆只给建议，不自动替换。

Agent 完成真实任务后，对非空复核队列写 `review_resolutions.json`，每条包含稳定 `review_id`、处理动作、目检说明和当前 PNG 的 `image_sha256`，再运行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success --reviews-resolved
```

收尾门禁检查非空契约类型、OCR 引文精确子串、页码/像素框、全部复核 ID 与图片哈希，并刷新 manifest。它不证明语义正确。

## 好效果

本地使用运行时生成的合成图像型 PDF，不包含正式案例答案：

- Tesseract PSM 3/6 均识别出全部 5 行，包括 `Observed value: 42.6 units` 和 `Missing result: not reported`；5 行双遍共识均为 1.0。
- 提高阈值到 0.99 后产生 5 条明确复核项；逐条记录实际渲染图 SHA-256 后，完整合成答案通过收尾，open reviews=0。
- 5 项回归通过：健康原生页跳过 OCR、`--force` 显式 OCR、损坏 PDF 保留失败产物、缺失 PDF 保留 case_id、篡改复核图哈希被拒绝。
- 5 项发布检查通过：同路径重复运行 9 个文本产物字节一致、无 `.swift`、双遍共识字段齐全、严格非空类型、伪造 OCR 引文被拒绝。
- 已实际目检 200 DPI 渲染 PNG，确认五行文字与数值；PNG/PDF 只在运行时生成，不进入 Skill 包。

以上是合成软件测试，不是与基础 Agent 的正式对照、官方准确率或分数承诺。
