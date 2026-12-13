# Recovery Search Indexer

## 好任务

资料修复的下游价值不仅是“文件已复制”，还包括能否按别名找到正确文件、打开恢复副本、核对答案出处并交接机器可读索引。本作品面向这一恢复—检索—交付链路：对真实文件建立可搜索索引，以确定性排序返回原文片段，将恢复哈希、查询覆盖、引用定位和目录链接纳入同一验证过程。分类、规范命名和描述性版本标记可通过工作目录中的整理配置补充；管理备注不被提升为出版事实，精确哈希去重也不冒充语义近重复识别。

## 好作品

```bash
python3 /skills/weekly-skill/scripts/recovery_search_indexer.py \
  --input /input --work /app/work --output /app/output
```

首次运行立即生成 partial，并将普通文档复制到 `documents/`，提取文本到 `text/`。Agent 阅读 `case.json`、`task.md` 与首轮目录后，可在 `/app/work/curated.json` 写入分类、规范文件名、别名、版本标记及必要的答案修订，再用相同命令重跑；不得修改 `/input`。答案修订必须给出实际文档 ID 和精确原文片段，否则非零退出。

输出包括 `result.json`、`catalog.json`、`catalog.csv`、`catalog.md` 和无外部资源的 `index.html`。内部验证逐项检查输入覆盖、恢复哈希、相对链接、片段字符区间、答案引用与全部 `output_contract` 键。结构验证通过但查询未答、提取跳过或自定义字段未解决时，状态仍为 partial。依赖 Python 3 标准库；PDF 使用已有 `pdftotext`，DOCX/PPTX 通过标准库解析 XML。模式与限制见 `references/`。

最小示例全部使用合成文件：

```bash
sh /skills/weekly-skill/examples/synthetic-minimal/run.sh /tmp/recovery-search-indexer-example
```

## 好效果

本地合成端到端测试恢复并索引 3 个文档，处理当前版、历史版、精确重复副本及别名，回答2个查询；5个返回片段均通过原文切片复核，全部目录链接与合同字段检查通过。另测得无效整理来源会非零退出并留下 `status: error`，无答案查询和未知自定义字段会保持 partial；常见合同字段与真实合成 PDF 索引回归测试通过。HTML 已用 Chrome 实际渲染并目检。上述结果仅适用于合成 fixture，不是正式案例结果或平台得分；相对基础 Agent 的质量和效率增益由平台固定对照评估。
