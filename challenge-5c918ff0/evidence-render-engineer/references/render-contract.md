# 渲染与输入适配契约

## 1. 唯一数据源与重建

`evidence_explorer.html` 是生成物，不是编辑界面。其卡片、计数、状态和 provenance 来自本地 case/material JSON 与可选 annotations。任何决定变化都写入 annotations 后重新运行 `scripts/evidence_render.py`；不得直接修改 HTML、Markdown、SVG 或 evidence cards 来“修复”显示。

重渲染以 `work/id_map.json` 的持久绑定为准。已有合法 `E<digits>` 规范化为至少三位数；自动 ID 的 fingerprint/record key 来自题名、作者、标识符、identity 及去 pointer 的 provenance，不包含记录数组 pointer、状态文件名、screening/annotation 或过程历史，provenance 顺序也规范化。重排、前插后优先复用同 fingerprint 的旧 ID；新记录不能抢占保留的旧 ID。同一输入、work id map 和 annotations 产生相同卡片 ID 与 record key。语义完全相同的重复 occurrence 无法凭内容互相区分，各自仍是未去重 occurrence，复核应提供显式 record key。

## 2. 输入发现与优先级

`--input` 接受 case JSON 文件或其目录。目录形式要求其中存在 `case.json`。所有发现均限于 case 所在目录树，默认最多 200 个 JSON、50 MiB；symlink JSON 不进入发现。

1. **Merged**：`format` 以 `evidence-merged` 开头，或有 `identities` 数组；无 format/schema 时才以文件名完整 token `merged` + `records` fallback。`unmerged`/`not-merged` 文件名永不判 merged，显式 candidate format/schema 优先于文件名。接受 `identity_id` 作为上游输入事实，`identity_status=merged_input`，`dedup_status=upstream_merged_identity_accepted_not_recomputed`。不会重新去重。
2. **Candidate**：无 merged 时，读取 `evidence-candidates-v1`、`candidates` 数组或明确的 candidate records。所有卡片标记 `unmerged_input` 与 `not_performed_no_merged_identity`。
3. **Raw**：无前两者时适配原始快照。每条快照记录都是 occurrence；即使 DOI/标题完全相同也不合并。

若同一优先级有多个可能状态文件，未选择时产生 `ambiguous_active_materials` error、零张 active cards 和 partial，不串联 baseline/current。`case.active_materials` 或 CLI `--material`（可重复）/`--active-materials` 显式选择，CLI 覆盖 case；显式多文件才允许串联。原始 snapshots 即使未用于卡片，也用于 source/query 注册和 locator 解析。

## 3. Canonical merged/candidate 最小形状

```json
{
  "format": "evidence-merged-v1",
  "sources": [{"source_id": "crossref", "name": "Crossref", "snapshot": "crossref.json"}],
  "queries": [{"query_id": "q1", "source_id": "crossref", "text": "actual query"}],
  "records": [
    {
      "evidence_id": "E001",
      "identity_id": "upstream-id",
      "title": "Record title",
      "authors": ["A. Author"],
      "year": "2025",
      "venue": "Journal",
      "identifiers": {"doi": "local DOI string"},
      "decision": "pending",
      "screening_reason": "Reason if already decided",
      "relevance_reason": "Case-specific relevance basis",
      "provenance": [
        {"source_id": "crossref", "query_id": "q1",
         "raw_locator": {"file": "crossref.json", "json_pointer": "/message/items/0"}}
      ]
    }
  ]
}
```

candidate 使用 `candidates` 替代 `records`，不要求 `identity_id`。也接受记录级 `screening.decision/reason/relevance_reason`。`provenance` 可为数组；字符串 source、`source_refs` 和记录级 source/query/raw_locator 只做最小兼容，不推断缺失值。

Raw locator 支持：

- 对象：`{"file":"snapshot.json","json_pointer":"/path/0"}`；
- 字符串：`"snapshot.json#/path/0"`；
- 只有 `"/path/0"` 时，以当前记录所在 JSON 为默认文件；
- 对象中的空 `json_pointer:""` 是指向整个文件的有效 RFC 6901 根 pointer；完全未提供 locator 则是 MISSING，不等同于根 pointer。

路径必须留在 input root 内。pointer 支持对象 key、数组 index、`~0` 和 `~1` 解码。pointer 必须针对未修改的原始 disk JSON 能解析；adapter 私有 response/source/query metadata 另存，不写回 disk document。locator 文件还必须属于该 source 注册的 snapshot 或 raw adapter origin，否则 `source_locator_mismatch` error，不得标 verified。路径逃逸是 exit 3；磁盘不存在或 pointer 不可解析是 QC error。

Query registry 以 `(source_id, query_id)` 为 key；不同 source 可复用 qid，同 source 同 qid 文本冲突才报 `query_registration_conflict`。raw snapshot 没有 query metadata 时保持 missing，不根据“全局只有一个 query”猜关联。

## 4. Raw 最小适配

### Crossref

识别 `message.items` 或 `response.message.items`。提取首个 title、author、issued 年、container-title、DOI、URL、type。自动生成 locator 到实际 item，wrapper 情况保留 `/response` 前缀。metadata 可在顶层、response 或二者的 `metadata` 对象中显式提供：

```json
{"source_id":"crossref","query_id":"q1","query":"actual query","message":{"items":[]}}
```

### Europe PMC

识别 `resultList.result` 或 `response.resultList.result`。提取 title、authorList.author、pubYear、journalTitle、doi、pmid/id、pmcid、pubType。未适配字段不伪造。

### Publisher

识别 `format` 以 `evidence-publisher` 开头，或文件名含 `publisher` 且实际 response/document 有 `records/articles/items` 数组。支持 `response.records/articles/items` 与 response metadata。记录字段按 canonical 最小规则读取，locator 指向对应数组项并保留 `/response` 前缀。

所有 raw 类型若没有 query metadata，就保留 missing query QC；不得编造“实际检索式”。默认 source id 来自快照 `source_id/database`，否则使用适配器名 `crossref`、`europepmc` 或 `publisher`。

## 5. Annotations

支持数组、`{"annotations":[...]}` 或以 evidence ID 为 key 的对象。每条可提供 `evidence_id`、`identity_id`、`record_key`，多个 target 取交集且必须恰好匹配一条卡片。自动分配 ID 若仅用 evidence_id 定位，必须匹配 `work/id_map.json` 中同 fingerprint 的既有绑定；否则报 `annotation_evidence_id_unverified`，不套用决定，调用者应使用 record key 或持久化后重跑。

```json
{"annotations":[{"evidence_id":"E002","decision":"include",
  "screening_reason":"specific reason","relevance_reason":"specific basis"}]}
```

只覆盖显式提供的 decision/reason 字段。决定规范化为 include/exclude/pending；非法值保留 pending 并报 QC error。空理由仍是缺失。Annotation 应用事实、索引和来源显示在卡片中。来源优先级为显式参数 > 指定 work 下 `annotations.json`（标准路径 `/app/work/annotations.json`）> input annotations；多处并存给 `annotation_sources_coexist` warning，只应用最高优先级。run state/process ledger 记录路径、可用来源和实际数量。

## 6. 过程信息与呈现

记录级 `references`、`reference_assertions`、`citation_edges`、`ranking`、`score`、`conflicts`、`screening_history`、`import_status/import_state`、`iterations/iteration`、`change_records` 和 quality 字段按明确 allowlist 复制到卡片 `extensions`，不任意吞入私有字段。顶层 `reference_graph`、`query_ledger`、incremental/iteration、quality/import states 以 `{file,json_pointer,value}` 保存在 `process_ledger.json`，另含 active material、annotation audit 与逐卡 raw locators。HTML 和 Markdown 都有 Process ledger sections。过程链接只按显式 evidence_id/identity_id，不根据标题、DOI、引用文本或数组顺序推断身份。

## 7. HTML / Markdown / SVG 可访问性

- 每张卡片有稳定 `id="E###"` 和自身 `#E###` 链接；Markdown 链接到同一 HTML anchor。
- 服务端生成完整卡片；无 JavaScript 时全部内容仍可读。JavaScript 仅隐藏/显示既有卡片，不取远程数据。
- include/exclude/pending、identity、dedup、source/query/locator verification 都有英文文本；颜色只是补充。
- 筛选按钮暴露 `aria-pressed`，可见数量使用 `role=status`/`aria-live`，搜索有显式 label，键盘 focus 可见。
- 打印 CSS 隐藏控件、避免卡片分页破碎并显示被筛选隐藏的卡片，避免打印遗漏。
- Markdown 重复决定、两类理由、source/query/raw locator、过程信息与 QC，不依赖 HTML 才能审查。动态内容转义 `&<>`、Markdown 结构字符和控制换行，禁止注入 raw HTML；HTML 动态内容保持 HTML escaping，文档 `lang` 来自合法 case locale/language/lang，否则 `en`。
- SVG 的 title/desc 和文本标签包含真实 total/include/exclude/pending；零记录不除零。这里 coverage 是“本次卡片决定分布”，不是数据库覆盖率。

## 8. 输出文件

| 文件 | 内容 |
|---|---|
| `evidence_explorer.html` | 静态可访问 explorer |
| `evidence_explorer.md` | 文本 fallback |
| `evidence_cards.json` | schema、case、mode、identity policy、counts、cards |
| `coverage.svg` | 真实决定计数图 |
| `review_queue.json` | pending 或 card error 项与全局 errors |
| `process_ledger.json` | 顶层过程图/ledger/states、active materials、annotation audit、raw locators |
| `render_manifest.json` | 输入/六个主输出 hashes、contract mappings、重建说明 |
| `qc_manifest.json` | QC checks/issues、contract states、hashes |
| `result.json` | 运行状态、契约解析、来源、不确定性、变化与 artifacts |

`work/normalized_records.json` 和 `work/qc_precheck.json` 是中间数据；`work/id_map.json` 持久化稳定 ID 绑定；`work/run_state.json` 保存真实状态、annotation 路径/数量和 result hash。它们不是正式答案，也不应替代输出。
