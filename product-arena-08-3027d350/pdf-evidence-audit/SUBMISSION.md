# pdf-evidence-audit 1.1 提交说明

## 好任务

原生科研 PDF 的文字层并不等于可靠的阅读顺序：双栏内容可能串读，章节边界可能被错误折叠，粗体作者行或参考文献可能被误判为章节，跨页表格也容易失去续接关系。本作品把原生字符、栏序、前置结构、表格、图形和公式候选映射到页码、包围盒与稳定 ID，供后续问答、翻译和结构化提取复核。

本版是 attempt 174893（正式得分 72.6667）的定向迭代，不包含另一份 OCR 作品，也不依赖其资源。

## 好作品

运行：

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

依赖为 Python 3 与 PyMuPDF 2.x。脚本生成 `blocks.jsonl`、`reading_order.md`、`tables.json`、`figures.json`、`formulas.json`、`document.json` 和 `audit.json`，页面 PNG 与标注图写入 `/app/work/previews`。

1.1 的主要改进：

- 一级章节和跨栏几何共同构成阅读阻断，栏内归属改为水平重叠判定，避免窄章节标题和 gutter 中心对象被错误排到末尾。
- 新增标题续行、作者、单位、摘要、关键词和参考文献角色；粗体作者及参考文献不再污染章节栈。
- 修复文本回退表格被误标为 `lines_default` 的策略 provenance，非空表外 span 会触发警告。
- 仅在相邻页网格匹配且具有重复表头或显式续表题注时建立 `continuation_groups`。原片段不变，重复表头只在逻辑视图中去除，显式续表不删除任何数据行。
- 原生解析仅设置 `parse_status`；任务字段未适配时顶层状态保持 `partial`。

Agent 必须回答原始问题并填写全部 `output_contract` 字段，再执行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output --status success
```

收尾门禁检查 `case_id`、契约类型、任务适配记录和证据 ID/页码/包围盒，输出 `delivery_audit.json`。它拒绝“只解析未作答”的成功状态，但不宣称证明语义正确性。扫描件、乱码、图片表格和不确定结构仍明确报告，不执行 OCR 或猜补。

## 好效果

上一版正式结果为 72.6667；本版尚未获得新的官方评分，以下仅为本地可复跑测试。

原确定性双栏夹具重新跑通：52 个原生 span、1,446 个字符全部归属且哈希一致；第二页顺序修正为 Results 标题、左右栏结果、References、参考文献条目，表格题注与表格共同序列化。原生解析为 `parse_status=success`，任务保持 `partial`，适配后的结果通过契约和引用收尾检查。

新增独立合成回归真实生成并解析前置结构文档与三组跨页表格：标题续行、作者、单位、摘要、参考文献和附录角色全部通过；重复表头续表得到 5 行逻辑视图并记录一次表头去重，显式续表得到 6 行且不删除首行，无续接证据的表格不合并。每个原始片段均保留 3 行和双页 provenance。相关 PNG 已生成并目检。

这些结果证明合成夹具上的执行、结构与门禁行为，不构成新的官方准确率、效率增益或分数承诺。公开仓库提供全部代码、确定性生成器、回归脚本和文本示例，便于第三方复跑。
