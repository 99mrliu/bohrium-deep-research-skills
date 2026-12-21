# pdf-evidence-audit 提交说明

## 好任务

原生科研 PDF 的文字层并不等于可靠的阅读顺序：双栏内容可能串读，重复页眉可能混入正文，表格单元格和公式上下标可能在纯文本中失去结构。本作品处理这一上游版面问题，把原生字符、栏序、表格、图形和公式候选统一映射到页码、包围盒与稳定 ID，供后续问答、翻译和结构化提取复核。

## 好作品

在 `/input/case.json` 和实际 PDF 到位后运行：

```bash
python3 /skills/weekly-skill/scripts/pdf_audit.py \
  --case /input/case.json --input-dir /input \
  --work /app/work --output /app/output
```

依赖为 Python 3 与 PyMuPDF 2.x。脚本先写诚实 partial，再生成 `blocks.jsonl`、`reading_order.md`、`tables.json`、`figures.json`、`formulas.json`、`document.json` 和 `audit.json`；页面 PNG 与标注图写入 `/app/work/previews`。核心方法包括跨栏阻断与纵向空白分栏、重复页眉页脚识别、原生表格单元格及合并区域恢复、位图/矢量图形定位、原始公式 span 与字符坐标保留，以及逐字符守恒审计。

Agent 必须读取原始任务和 `output_contract`，从这些证据中选择答案并填写 `/app/output/result.json`，而不是把全文转写当作最终回答。缺字、乱码、图像型表格、扫描页和不确定栏序均明确报告；本方向不执行 OCR，不猜补文字或公式。

## 好效果

本地仅使用明确标注的合成软件夹具验证，未接触正式案例或白板。最终端到端测试真实生成并解析两页双栏 PDF：52 个原生 span、1,446 个字符全部完成一次性归属，源字符流与分区字符流 SHA-256 一致；恢复一个 3×3 表格、一个含希腊字母与独立上标 span 的公式候选、一个带题注链接的矢量图形候选，并排除重复页眉和页码。两次独立生成的 PDF 逐字节一致，保证示例中哈希型证据 ID 可复现。四张源页/标注页 PNG 已生成并目检。

缺失 PDF、损坏 case、无扩展名 PDF 发现等分支另行测试；失败返回非零状态并保留可诊断结果。上述结果证明合成夹具上的执行与结构检查，不构成正式案例的准确率、效率增益或基准分数。公开代码、确定性合成生成器和完整文本示例可供第三方复跑。
