# pdf-evidence-audit 1.2 提交说明

## 好任务

原生科研 PDF 的文字层并不等于可靠的阅读顺序：双栏内容可能串读，章节边界可能被错误折叠，粗体作者行或参考文献可能被误判为章节，跨页表格也容易失去续接关系。本作品把原生字符、栏序、前置结构、表格、图形和公式候选映射到页码、包围盒与稳定 ID，供后续问答、翻译和结构化提取复核。

本版是 attempt 174893（正式得分 72.6667，方向 A 原生几何/表格/公式/来源与字符守恒）的定向内容质量迭代，不包含另一份 OCR 作品，也不依赖其资源；不复用任何降分版本的实现。

## 好作品

运行：

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

依赖为 Python 3 与 PyMuPDF 2.x（本地另在 1.28 上复跑通过）。脚本生成 `blocks.jsonl`、`reading_order.md`、`tables.json`、`figures.json`、`formulas.json`、`document.json`、`audit.json`，以及新增的 `document_outline.md` 与 `audit_report.md`；页面 PNG 与标注图写入 `/app/work/previews`。

1.2 只做内容质量增量，不新增任何拒绝门槛或强制字段，收尾门禁与 1.1 完全一致：

- 章节/段落结构：每个章节记录 `content_block_ids`、`paragraph_block_ids`、`page_end` 与字符数；新增 `document_outline.md` 给出前置结构与带页码/包围盒/ID 的多级编号大纲。
- 表格单元格与表头对应：以 `table.rows` 的权威行主网格重建单元格（修复合并单元格在扁平 `cells` 下的错位），按几何识别 rowspan/colspan；数据 cell 带结构化 `header_context`（列头/行标候选及其 cell ID），`html` 渲染 `<th>` 与合并跨度；新增 `fill_ratio`/`structure_confidence` 如实标记低填充文本回退候选。
- 公式与符号保真：新增 `script_structure` 上/下标几何候选、逐 span/逐字符 `baseline_offset`、公式编号 `equation_number_bbox`，以及文档级 `symbol_inventory`（码位/Unicode 名/计数/页码）。原始字符与符号不做任何归一化或 LaTeX 转换。
- 图表 caption 回链：figure 记录带 `caption_text`，caption block 反向带 `figure_ids`，`reading_order.md` 在 caption 处内联 `<!-- figure: ... -->` 并附每页图形索引。
- 逐页来源与字符守恒：`audit.json` 增加逐页 disposition/字符数/守恒校验与页级源流哈希；新增人类可读 `audit_report.md` 逐页表格。`result.json` 增加 `document_index` 与 `page_provenance`，使主结果本身更完整可复核。

Agent 必须回答原始问题并填写全部 `output_contract` 字段，再执行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

收尾门禁检查 `case_id`、契约类型、任务适配记录和证据 ID/页码/包围盒，输出 `delivery_audit.json`。它拒绝“只解析未作答”的成功状态，但不宣称证明语义正确性。扫描件、乱码、图片表格和不确定结构仍明确报告，不执行 OCR 或猜补。

## 好效果

上一版正式结果为 72.6667；本版尚未获得新的官方评分，以下仅为本地可复跑测试。

先写失败复现：新增 `regression_content.py` 在 1.1 基线上运行得 1/9（仅 C0 解析有效性通过，C1–C8 内容缺口全部失败），证明缺口是内容而非解析失败。实现增量后同一夹具得 9/9；原 `regression_upgrade.py` 前置结构与三组跨页表格回归仍全部通过（无回归）。

确定性双跑：内容夹具与主示例各跑两次，14 个产物（含 PNG 预览）在仅归一化时间戳后逐字节一致。主示例 1,446 个原生字符全部归属、源/分区哈希一致；适配后的示例结果通过契约与引用收尾检查（5 个契约字段、引用 passed）。内容夹具标注 PNG 已目检：阅读顺序、合并表头、上下标（mc²、v_max、H₂O）、图形+caption 回链、页眉页脚排除均正确。

这些结果证明合成夹具上的执行、结构与门禁行为，不构成新的官方准确率、效率增益或分数承诺。公开仓库提供全部代码、确定性生成器、回归脚本和文本示例，便于第三方复跑。