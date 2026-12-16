# 提交说明：Evidence Render Engineer（方向 B）

## 好任务

多数据库检索的下游交付常把异构记录拼成长表：筛选决定与相关性理由脱节，来源库、查询和原始响应定位无法一起复核；缺失 provenance 又容易在美化视图时被隐藏。方向 B 解决的是这个具体的**证据渲染工程与过程质量门禁**问题，而不是另建上游检索或论文身份评分管线。

作品把案例已有的 merged/candidate JSON 或原始 Crossref、Europe PMC、publisher snapshots 变成统一的审阅视图。没有 merged identity 时，结果明确是 unmerged occurrences，不声称去重。这样，复核者可以沿“卡片—筛选理由—相关性依据—source—query—raw locator”检查每条记录，并把 pending 与 QC failure 留在明面。

## 好作品

入口是 `scripts/evidence_render.py`，只用 Python 3 标准库，离线运行：

```bash
python3 scripts/evidence_render.py --input /input/case.json --work /app/work --output /app/output
```

关键流程：先写所有契约字段均为显式 unknown 的 partial result；发现本地材料并按 format/schema 优先的 merged、candidate、raw 规则最小适配，多个 ambiguous state files 未选择时保持 partial；用持久 `work/id_map.json` 和去顺序噪声 fingerprint 分配稳定 E###；按显式参数、work、input 的优先级应用 annotations 并防止自动 ID 错绑；联合执行 source/query/raw locator 与 contract QC；最后从同一数据生成全部视图、过程 ledger、队列、SVG 和 manifests。

主要产物：

- 自包含 HTML evidence explorer 与 Markdown fallback；
- `evidence_cards.json`（含 allowlist 过程 extensions）、真实计数 `coverage.svg`、`review_queue.json`；
- `process_ledger.json`，保留 reference graph、query/incremental/iteration ledger、quality/import states、active material 和 raw locators，HTML/Markdown 有对应 sections；
- `render_manifest.json` 与 `qc_manifest.json`，记录输入/输出 SHA-256（含 process ledger）、contract field mapping 和 dangling/source-locator checks；
- 含必需运行字段和全部原输出契约字段的 `result.json`。

HTML 有文本状态、决定筛选、全文搜索、deep links、无 JavaScript 可读路径及打印 CSS，采用 Chrome 兼容原生 Web 平台能力且不能手修。Markdown 对动态内容执行 raw HTML/换行/Markdown 结构转义，HTML 按 case locale 设置 lang。Agent 可通过 annotations JSON 增加 include/exclude/pending 决定与理由，再完整重渲染。缺失或错配 source/query/raw locator、无效 annotation target、自动 ID 无持久 fingerprint 和未解析契约字段均不会静默消失。退出 3 的 run state 也保留 result hash。

退出码固定为 0 complete、2 partial、3 contract failure。partial 产物保留，不用虚假的 complete 掩盖缺口。输入格式、映射语法、哈希边界和 QC 分档见 `references/`。

## 好效果

本提交没有官方固定案例评分、基础 Agent 对照分或虚构增益数字。可复核的是随包合成运行和测试：

- `examples/synthetic/run/output/result.json`：真实运行退出 0、状态 complete，3 张上游 merged 卡片，include/exclude/pending 为 1/1/1；E002 的 exclude 来自独立 annotations；E003 保留两项人工理由 warning。三个 source 和全部 raw locators 均通过本地解析。主输入及输出含 reference graph 和 incremental/iteration 过程数据，`process_ledger.json` 已进入三级 hash/artifact 范围。
- `examples/missing-provenance/run/output/result.json`：真实运行退出 2、状态 partial；E002 的 missing provenance 是 QC error，进入 review queue，HTML/Markdown 明示 MISSING，证据契约字段为 partial。
- `tests/test_evidence_render.py`：27 个合成集成测试覆盖 complete、missing provenance、raw 不去重、response wrappers、稳定 ID 重排/前插与 annotation 防错绑、文件名分类、source-locator 联合校验、query scope/conflict、active material、过程 ledger/hash、公开 aliases、mapping-source partial、annotations 优先级、动态转义、explicit unknown、dangling references 和退出 3。

这些结果证明工程路径可执行和失败可见，不证明远程数据库覆盖、全球新颖性或正式案例效果。局限是最小字段适配不能识别任意私有 schema；上游 merged identity 只被展示而未被重新验证；语义完全相同的重复 occurrence 需显式 record key 才能长期区分；pending 仍需人工判断。没有进行正式 benchmark，因此 `SUBMISSION.md` 不报告分数或相对提升。

## 实际验证与交付预算

全部 27 个 unittest 退出 0；两个随包示例分别真实退出 0（complete）和 2（预期 partial）；三级 artifact hash 与 run-state result hash 已重算核对。生成的主 HTML 已由本机 Google Chrome headless 加载，退出 0，并核对 E001 和 process-ledger DOM。bundle 无 symlink、无 `__pycache__`、无机器绝对路径；当前 42 个文件，预留后续 1 个 `GITHUB_URL` 文件后也低于 50 文件与 2 MiB 总预算。
