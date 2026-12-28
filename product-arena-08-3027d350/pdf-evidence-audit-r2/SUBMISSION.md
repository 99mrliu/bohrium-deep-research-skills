# pdf-evidence-audit 1.3 提交说明

## 好任务

原生科研 PDF 的文字层不等于可靠阅读顺序：双栏可能串读，章节边界可能误折叠，跨页表格可能错列，结构化答案也可能引用并不存在的引文。本作品把原生字符、栏序、前置结构、表格、图形和公式候选映射到页码、包围盒与稳定 ID，聚焦原生 PDF 的完整性、阅读顺序和可核验性，不执行 OCR。

## 好作品

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

依赖为 Python 3 与 PyMuPDF。输出 `blocks.jsonl`、`reading_order.md`、`tables.json`、`figures.json`、`formulas.json`、`document.json`、`audit.json`；页面 PNG 只写入 work。Agent 必须回答原始问题、填写全部 `output_contract` 字段，再运行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

1.3 在正式 72.6667 基线方向上的高置信修复：

- 修复 PyMuPDF 1.x `Table.cells` 列优先顺序导致的行列转置；改用 `Table.rows` 行优先，并记录 `cell_order_policy`。
- 文本回退表格忽略空白单元，要求几乎所有行列被占用，避免稀疏正文对齐被误判为表格。
- 非空类型拒绝 `null`；布尔/数值占位符保持契约类型。
- 每个证据 `quote` 必须是所引用 block/line/span/cell/formula 原文的精确子串；ID、页码、bbox 正确也不能掩盖伪造引文。
- 产物时间使用 `SOURCE_DATE_EPOCH`（默认 0），同路径重复运行字节一致。

## 好效果

官方回执确认 attempt 174893 为 72.6667，方向是原生 PDF 几何、表格、公式与证据抽取。本版尚未正式提交，不声称新的官方分数。

本地完全合成测试：

- 发布门禁 6/6：重复运行 8 个文本产物字节一致；非空类型、布尔占位、稀疏正文拒绝、伪造引文拒绝、完整适配收尾均通过。
- 两页双栏夹具保持字符守恒，阅读顺序、公式、图形和真实 3×3 表格通过；修复后第 2 页不再产生稀疏伪表。
- 前置结构与 3 组跨页表格回归通过：重复表头去重仅作用于逻辑视图，显式续表不删数据行，无证据续表不合并。
- 已生成并目检两页 source/layout PNG；表格呈正确行列方向，双栏顺序和题注/表格关联可复核。

以上只证明合成 fixture 上的软件行为，不是正式案例准确率、相对基础 Agent 增益或得分承诺。
