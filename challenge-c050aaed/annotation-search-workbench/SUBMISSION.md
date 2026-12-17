# 好任务

科研批注真正难用之处，不只是文本没有抽出，而是问题来了以后无法解释“哪份原文、哪个字段、哪个版本、哪段上下文支撑了这个回答”。重复下载与旧版本又会放大误读。本作品选择“下游证据浏览渲染工程 + 真实问题检索验收”：把真实全文和元数据做成离线证据工作台，逐题运行查询、保留上下文与屏蔽轨迹，并把检索和语义作答分离。它解决的是证据可用性、可访问性和可复核性，不冒充扫描件物理修复或自动科研判断。

# 好作品

`annotation-search-workbench` 仅依赖 Python 3 标准库。`inspect` 盘点来源与问题；`build` 抽取 Markdown/TXT/CSV/JSON/JSONL/HTML，可选显式调用 pdftotext，生成 `documents.jsonl`、实际倒排 `index.json`/`index_manifest.json`、逐题 `search_report.json`、`change_records.jsonl`、early-partial `result.json` 和无外链的 `workbench.html`。

HTML 支持字段过滤、精确/分词/CJK bigram、透明同义词扩展、snippet、重复与旧版屏蔽开关、查询轨迹、零命中扩展建议及覆盖矩阵；每个候选新增字段/词项/tf/df/IDF/exact/覆盖加分的 `score_explanation`，页面也可展开查看，明确它不是答案置信度。动态 DOM 使用 textContent，嵌入数据转义，包含键盘和读屏语义。Agent 必须实际审读 snippet 后提交 supported/unanswered 答案；finalize 只接受本题可见 hit 的 snippet 引用，并核验 documents/index/search_report 哈希、源字段精确切片、locator 与确定性 snippet ID，再动态保留 case_id、dict/list output_contract 和 draft 值。正式工作流使用 `/input`、`/app/work`、`/app/output`，900 秒内先交付 honest partial 再改进。不使用 SQLite，不把关键词命中自动写成事实。

# 好效果

只报告本地**合成示例/非官方案例**的实际验收，不声称官方分或基础 Agent 对照增益。示例含 7 份可抽取文本记录、6 个真实运行问题，覆盖中英文、CJK bigram、randomized/randomised 显式扩展、完全重复、v1/v2 声明版本、注入探针和零命中；bundle 不含 PDF，PDF 失败分支由测试在临时目录动态创建。

当次 build 实际运行 6 题，其中 `q-zero` 零可见命中并保留 tried_forms/broadening；颜色、分配方法、中文颜色与显式开启的旧版人数问题均返回相应合成文档。定稿由 Agent 根据实际 snippet 写 4 个 supported、2 个 unanswered；扫描问题虽有普通 `annotation` 单词误命中，仍诚实未答。两个未答问题使最终 overall 保持 partial。测试另检查 HTML 无外部资源与转义、伪造证据引用非零、显式 PDF 失败、动态合同、源哈希不变和重复运行稳定；生成的页面还经本机 Chrome 真实渲染并目检，查询控件、屏蔽提示、来源哈希和 snippet 均正常显示。上述数字仅是本地合成运行结果，不是官方案例效果。

# 本次精进与可复跑证据（2026-12-17）

审读发现原 finalize 只检查 snippet ID 是否属于 hits，未防止攻击者直接改写 `search_report.json` 中该 ID 对应的正文。现新增认证文档身份、精确标准化源切片、locator 和确定性 ID 的硬校验，并把 search_report 纳入 manifest 哈希；测试特意同步篡改报告哈希，仍按合同退出 2。另一个可见性缺口是原命中只保留最佳字段词项且没有逐项权重理由；现可见 hit 同时保留全字段 `kind:term` 与最佳片段词项，可见/屏蔽候选均增加可复核算术解释，原评分公式和 snippet ID 生成算法未改，原命令与动态合同保持兼容。

新增 `scripts/selfcheck.py`，真实执行而不是 mock。最终本地自检输出 `/tmp/annotation-improve/selfcheck/verification_summary.json` 与 `logs/`：4/4 用例通过、5 条命令、0 失败；正例 5 文档/5 问题，4 supported、1 unanswered、1 零命中、1 个重复组、1 个版本组，12 个可见/屏蔽候选均有评分解释，源哈希不变。伪造 ID 与篡改 snippet 两条 finalize 均实际退出 2；缺失 pdftotext 的 build 退出 0 并记录 `scan.pdf` extraction_failed、overall partial，PDF 未进入 documents，其他文本仍可检索。完整示例 `bash examples/run_example.sh` 退出 0（7 文档、6 问题、4 supported、2 unanswered）；`python3 tests/run_tests.py` 退出 0，共 16 组，包括新增源切片篡改负例。以上均为本机合成验收，不声称官方分数提升或基础 Agent 对照增益。

本次最终 HTML 另由本机 Google Chrome headless 实际渲染（退出码 0），生成 1440×1200 截图与 dump-dom。目检确认英文 auto 查询显示 1 条可见命中和 2 条屏蔽，来源 SHA-256、snippet、全字段 `kind:term` 与“字段、匹配项与权重理由（不是答案置信度）”控件正常；该目检不等同真实科研语料效果验证。
