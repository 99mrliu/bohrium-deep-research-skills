# 好任务

科研批注真正难用之处，不只是文本没有抽出，而是问题来了以后无法解释“哪份原文、哪个字段、哪个版本、哪段上下文支撑了这个回答”。重复下载与旧版本又会放大误读。本作品选择“下游证据浏览渲染工程 + 真实问题检索验收”：把真实全文和元数据做成离线证据工作台，逐题运行查询、保留上下文与屏蔽轨迹，并把检索和语义作答分离。它解决的是证据可用性、可访问性和可复核性，不冒充扫描件物理修复或自动科研判断。

# 好作品

`annotation-search-workbench` 仅依赖 Python 3 标准库。`inspect` 盘点来源与问题；`build` 抽取 Markdown/TXT/CSV/JSON/JSONL/HTML，可选显式调用 pdftotext，生成 `documents.jsonl`、实际倒排 `index.json`/`index_manifest.json`、逐题 `search_report.json`、`change_records.jsonl`、early-partial `result.json` 和无外链的 `workbench.html`。

HTML 支持字段过滤、精确/分词/CJK bigram、透明同义词扩展、snippet、重复与旧版屏蔽开关、查询轨迹、零命中扩展建议及覆盖矩阵；动态 DOM 使用 textContent，嵌入数据转义，包含键盘和读屏语义。Agent 必须实际审读 snippet 后提交 supported/unanswered 答案；finalize 只接受本题可见 hit 的 snippet 引用，并动态保留 case_id、dict/list output_contract 和 draft 值。正式工作流使用 `/input`、`/app/work`、`/app/output`，900 秒内先交付 honest partial 再改进。不使用 SQLite，不把关键词命中自动写成事实。

# 好效果

只报告本地**合成示例/非官方案例**的实际验收，不声称官方分或基础 Agent 对照增益。示例含 7 份可抽取文本记录、1 个纯文本伪 PDF 失败占位、6 个真实运行问题，覆盖中英文、CJK bigram、randomized/randomised 显式扩展、完全重复、v1/v2 声明版本、注入探针、零命中和 PDF partial。

当次 build 实际运行 6 题，其中 `q-zero` 零可见命中并保留 tried_forms/broadening；颜色、分配方法、中文颜色与显式开启的旧版人数问题均返回相应合成文档。定稿由 Agent 根据实际 snippet 写 4 个 supported、2 个 unanswered；扫描问题虽有普通 `annotation` 单词误命中，仍诚实未答。scan.pdf 默认跳过，最终 overall 为 partial。测试另检查 HTML 无外部资源与转义、伪造证据引用非零、显式 PDF 失败、动态合同、源哈希不变和重复运行稳定；生成的页面还经本机 Chrome 真实渲染并目检，查询控件、屏蔽提示、来源哈希和 snippet 均正常显示。上述数字仅是本地合成运行结果，不是官方案例效果。
