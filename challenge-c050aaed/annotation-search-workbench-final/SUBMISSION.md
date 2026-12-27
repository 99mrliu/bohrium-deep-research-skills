# 好任务

科研批注真正难用之处，不只是文本没有抽出，而是问题来了以后无法解释“哪份原文、哪个字段、哪个版本、哪段上下文支撑了这个回答”。重复下载与旧版本又会放大误读。本作品选择“下游证据浏览渲染工程 + 真实问题检索验收”：把真实全文和元数据做成离线证据工作台，逐题运行查询、保留上下文与屏蔽轨迹，并把检索和语义作答分离。它解决的是证据可用性、可访问性和可复核性，不冒充扫描件物理修复或自动科研判断。

# 好作品

`annotation-search-workbench` 仅依赖 Python 3 标准库。`inspect` 盘点来源与问题；`build` 抽取 Markdown/TXT/CSV/JSON/JSONL/HTML，可选显式调用 pdftotext，生成 `documents.jsonl`、`annotations.jsonl`、`knowledge_cards.jsonl`、实际倒排 `index.json`/`index_manifest.json`、逐题 `search_report.json`、哈希链 `change_records.jsonl`、early-partial `result.json` 和无外链的 `workbench.html`。

批注定位先原样、再规范化匹配，保留 quote、类型/标签、字符/行/列、JSON pointer 与来源 hash；定位失败、声明哈希不符或来源未抽取只记 `needs_review` warning，记录和知识卡片继续保留，不整批硬门控。每张卡片回链批注和原文，答案 evidence 继承批注/卡片 ID；HTML 展示原文偏移、声明 locator、上下文和双向回链。`query --library-dir` 校验库产物哈希后可只读复用检索，支持字段/标签/实体/路径/日期过滤，库内内容不变；查询记录延续已有哈希链。`change_records.jsonl` 以 sequence、previous_hash、event_hash 构成确定性 SHA-256 链。

HTML 支持字段过滤、精确/分词/CJK bigram、透明同义词扩展、snippet、重复与旧版屏蔽开关、查询轨迹、零命中扩展建议及覆盖矩阵；动态 DOM 使用 textContent，嵌入数据转义，包含键盘和读屏语义。Agent 必须实际审读 snippet 后提交 supported/unanswered 答案；finalize 只接受本题可见 hit 的 snippet 引用并校验制品哈希，定位警告不阻断定稿，且动态保留 case_id、dict/list output_contract 和 draft 值。正式工作流使用 `/input`、`/app/work`、`/app/output`，900 秒内先交付 honest partial 再改进。不使用 SQLite，不把关键词命中自动写成事实。

# 好效果

只报告本地**合成示例/非官方案例**的实际验收，不声称官方分或基础 Agent 对照增益。示例含 7 份可抽取文本记录、6 个真实运行问题，覆盖中英文、CJK bigram、randomized/randomised 显式扩展、完全重复、v1/v2 声明版本、注入探针和零命中；bundle 不含 PDF，PDF 失败分支由测试在临时目录动态创建。

当次 build 实际运行 6 题，其中 `q-zero` 零可见命中并保留 tried_forms/broadening；颜色、分配方法、中文颜色与显式开启的旧版人数问题均返回相应合成文档。示例的 4 条批注生成 4 张卡片：2 条可定位，1 条 quote 未命中、1 条声明旧哈希，均由 warning 保留而不阻断运行。定稿由 Agent 根据实际 snippet 写 4 个 supported、2 个 unanswered；扫描问题虽有普通 `annotation` 单词误命中，仍诚实未答。两个未答问题使最终 overall 保持 partial。20 组本地测试另检查 HTML 无外部资源与转义、伪造证据引用非零、显式 PDF 失败、动态合同、源哈希不变、异常来源卡片保留、只读 query、哈希链续接和重复运行/定稿稳定；生成的页面还经本机 Chrome 真实渲染并目检，查询控件、批注上下文、卡片回链、屏蔽提示、来源哈希和 snippet 均正常显示。上述数字仅是本地合成运行结果，不是官方案例效果。
