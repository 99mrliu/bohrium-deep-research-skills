# 好任务

科研批注真正难用之处，不只是文本没有抽出，而是问题来了以后无法解释“哪份原文、哪个字段、哪个版本、哪段上下文支撑了这个回答”。重复下载与旧版本又会放大误读。本作品选择“下游证据浏览渲染工程 + 真实问题检索验收”：把真实全文和元数据做成离线证据工作台，逐题运行查询、保留上下文与屏蔽轨迹，并把检索和语义作答分离。它解决的是证据可用性、可访问性和可复核性，不冒充扫描件物理修复或自动科研判断。

# 好作品

`annotation-search-workbench` 仅依赖 Python 3 标准库。`inspect` 盘点来源与问题；`build` 抽取 Markdown/TXT/CSV/JSON/JSONL/HTML，可选显式调用 pdftotext，生成 `documents.jsonl`、实际倒排 `index.json`/`index_manifest.json`、逐题 `search_report.json`、`change_records.jsonl`、early-partial `result.json` 和无外链的 `workbench.html`。新增 `query` 可对已沉淀资料库做哈希核验后的只读复用，支持 tag/entity/path/date 过滤。

本版重点不是增加字段，而是打通“结构化批注 → 原文 quote/定位 → 知识卡片 → 答案 evidence → 原文回链”：

- 只接受有 quote 与 note 的结构化批注；quote 必须在对应来源的标准化 body 中精确找到，声明来源 hash 必须一致，否则进入 `annotation_issues`/limits，绝不生成卡片。
- `annotations.jsonl` 保留 container JSON pointer、批注类型/颜色、quote、note、来源 path/hash、version，以及标准化字符起止、行号和可选 page/section。
- `knowledge_cards.jsonl` 的 claim 只复用原始 note，不自动扩写成结论；每张卡片带 card_id、annotation_id、source_document、quote、locator、sha256。
- 命中与答案 evidence 携带 annotation_ids/knowledge_card_ids；离线 HTML 展示卡片和回链，可跳回 quote、来源 hash 与字符/行位置。
- finalize 重新核验源文件 SHA-256、确定性 snippet ID、精确标准化源切片和卡片→批注→原文定位；同时验证 documents/index/search_report/annotations/cards 产物哈希。篡改 snippet 或卡片均非零，不是只检查引用成员。
- `change_records.jsonl` 记录 build、检索、源不变验证、卡片链接和定稿事件；同一输入重复 finalize 字节稳定，不无限追加重复日志。
- HTML 保留字段过滤、精确/分词/CJK bigram、同义词、snippet、重复/旧版屏蔽、查询轨迹、零命中建议与覆盖矩阵。动态 DOM 使用 textContent，CSP 禁止网络。Agent 必须审读 snippet 后写 supported/unanswered；搜索分数不是答案置信度。

正式工作流使用 `/input`、`/app/work`、`/app/output`，900 秒内先交付 honest partial 再改进。动态 output_contract 保持兼容，可装配 annotations/knowledge_cards。PDF 仅支持显式、可失败的 pdftotext；本 Skill 不声称恢复扫描件视觉锚点、手写内容或 PDF 坐标。

# 好效果

只报告本地**合成示例/非官方案例**的实际验收，不声称官方分或基础 Agent 对照增益。示例含 7 份可抽取文本记录、8 个真实运行问题，覆盖中英文、CJK bigram、randomized/randomised 显式扩展、完全重复、v1/v2、注入探针、零命中、tag 过滤 miss、结构化批注和知识卡片回链；bundle 不含 PDF。

当次 build 实际运行 8 题，其中 `q-zero` 零可见命中，`q-filter` 因显式不存在 tag 而无候选；finalize 得到 5 个 supported、3 个 unanswered，overall 保持 partial。示例中的一条 margin note 精确回到 `methods.json` quote，生成 1 条 annotation、1 张知识卡片；对应答案 evidence 与只读 `query` 返回同一 card_id。

`PYTHONDONTWRITEBYTECODE=1 python3 tests/run_tests.py --temp-dir /writable/inbox` 实际通过 21 组测试，包括完整 build/finalize、动态合同、重复运行字节稳定、saved-library 只读复用、伪造 citation、index 篡改、snippet 篡改、卡片篡改、quote 不匹配拒绝、显式 PDF 失败、损坏 JSON 部分成功、空输入非零、HTML 转义/无外链和 bundle 约束。上述均为本机合成验收，不是官方案例效果或分数预测。
