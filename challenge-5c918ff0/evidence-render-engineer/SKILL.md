---
name: evidence-render-engineer
description: 将案例已有的多数据库 merged/candidate JSON 或 Crossref、Europe PMC、publisher 本地快照渲染为可访问、可深链、可打印的静态证据浏览器，并执行来源、查询、原始定位、契约字段与哈希 QC；仅处理方向 B 的下游证据呈现，不执行远程检索、身份评分或去重。
---

# Evidence Render Engineer（方向 B）

## 边界与目标

把**已经存在的本地证据**变成可审阅、可复核、可机器读取的交付物。不要执行上游身份评分管线，不要重新判定论文身份，不要把未合并 occurrence 假装为已去重作品，不要发起网络请求。

本 Skill 的完成只表示“本地输入已适配、视图已生成、契约已解析且没有阻断 QC 错误”，不表示数据库检索已经穷尽，也不表示所有人工筛选均已完成。`pending` 可以留在 review queue 中并明确显示。

## 固定运行路径

- 只读实际输入：`/input/case.json`、`/input/task.md`，以及案例实际提供的本地 JSON 快照。不要按文件名臆测内容。
- 中间数据、独立 annotations：`/app/work/`。
- 最终可交付结果：`/app/output/`。
- 安装后的脚本：`/skills/weekly-skill/scripts/evidence_render.py`。
- 实现仅使用 Python 3 标准库；无安装步骤、无远程资源、无 JavaScript 包。

## 调用契约

先检查 `/input/case.json` 的 `case_id`、`output_contract`、可选 `contract_map`，再检查输入材料。输出契约也可位于 `/input/output_contract.json`；外部映射可位于 `/input/contract_map.json`。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/evidence_render.py \
  --input /input/case.json \
  --work /app/work \
  --output /app/output
```

脚本发现 `/input` 下同目录树中的 JSON，并按以下优先级选择卡片输入：

1. `evidence-merged-v1` 或明确的 merged schema：接受上游已合并身份，但不重新计算或背书其身份评分；
2. 若无 merged，则读取 candidate records：每张卡是未合并 occurrence；
3. 若前两者均无，则最小适配原始 Crossref `message.items`、Europe PMC `resultList.result`、publisher `records/articles/items` 快照：仍不去重。

分类以 `format`/schema 为主，文件名仅作完整 token fallback；`unmerged` 与 `not-merged` 永远不会判成 merged。若同级存在 baseline/current 等多个可能状态文件且未选择，运行明确 partial，不串联、不虚构 active state。用 `case.active_materials=["current.json"]` 或重复 `--material current.json`（也支持 `--active-materials current.json`）显式选择；CLI 覆盖 case。

原始快照始终可用于 source/query/raw locator 核验。所有适配器统一支持 `response` wrapper、wrapper 内 metadata 和 publisher records，pointer 保留 `/response` 前缀。repo 中原始 disk JSON 不被 adapter metadata 污染。字段缺失必须保留为 unknown/MISSING 并进入 QC，不得补造。

### 独立 annotations（可选）

Agent 只可把人工筛选增量写入独立 JSON，不改 HTML，不改原始输入。例如写入 `/app/work/annotations.json`：

```json
{
  "annotations": [
    {
      "evidence_id": "E002",
      "decision": "exclude",
      "screening_reason": "依据案例标准排除的具体原因",
      "relevance_reason": "与科研问题不相关的具体依据"
    }
  ]
}
```

然后重渲染：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/evidence_render.py \
  --input /input/case.json \
  --annotations /app/work/annotations.json \
  --work /app/work \
  --output /app/output
```

annotation 可用 `evidence_id`、`identity_id` 或 `record_key` 定位，必须恰好匹配一条；同时给出多个 target 时必须共同匹配同一卡。失败会成为 QC error。合法决定为 `include`、`exclude`、`pending`。来源优先级是显式 `--annotations` > `/app/work/annotations.json`（实际为指定 work 下的该文件）> input `annotations.json`；多处并存只应用最高优先级并给 warning。run state 记录实际逻辑路径、可用路径和数量，卡片显示 annotation index/source。

自动 E### 使用排除数组 pointer、状态文件名和评审历史的语义 fingerprint；`work/id_map.json` 持久化 `evidence_id/fingerprint/record_key` 绑定，重排或前插仍复用旧 ID。对自动 ID 只写 `evidence_id` 的 annotation，必须与既有持久 fingerprint 核对；首次无法核对时不会仅凭当前位置套用，需改用 `record_key` 或在 id_map 持久化后重跑，否则 QC error。

## 输出

每次成功适配后生成：

- `evidence_explorer.html`：自包含静态 HTML，稳定 `E###` 锚点、`#E###` deep links、文本检索、决定筛选、无 JS 可读、打印 CSS；状态均有文本，不依赖颜色。
- `evidence_explorer.md`：包含同等筛选理由、相关性依据和 provenance 的 Markdown fallback。
- `evidence_cards.json`：真实卡片、输入模式、身份策略和真实计数。
- `coverage.svg`：按卡片真实计数生成，含 `<title>` 与 `<desc>`；不是数据库覆盖率或全球新颖性图。
- `review_queue.json`：pending 项和存在阻断 card QC 的项，含 deep link；全局错误另列。
- `process_ledger.json`：顶层 reference graph、query ledger、incremental/iteration、quality/import states、active material 与 annotation audit、全部 raw locators；HTML/Markdown 有对应可审阅 section。
- `render_manifest.json`：输入及六个主输出（含 process ledger）SHA-256、字节数、contract field mapping、重渲染说明。
- `qc_manifest.json`：错误/警告、missing provenance、dangling query/source/raw locator 和 contract field checks，以及非递归哈希范围内的输入/输出 SHA-256。
- `result.json`：`case_id`、`status`、`sources`、`uncertainty`、`change_log`、`output_contract`，以及原契约字段的顶层值、QC 摘要和 artifact hashes。

`result.json.output_contract[field]` 始终是含 `status/value/reason/mapping` 的解析记录。无法得到值的字段使用 `status="unknown"`、`value=null` 和明确 reason；有值但证据 QC 阻断的字段使用 `status="partial"`。partial 根据解析后的 mapping source 是否来自 evidence cards/document 判断，而非输出字段名；`no_evidence_records` 也使这些映射 partial。公开 aliases 包括 `evidence_cards_document`、`review_queue_document`、`render_manifest_name`、`qc_manifest_name`、`evidence_html_name`、`evidence_markdown_name`，以及 `process_ledger/process_ledger_document/process_ledger_name`。原契约的非保留字段也出现在 result 顶层；unknown 不会被伪装成空字符串或空数组。

记录级 `references/reference_assertions/citation_edges/ranking/score/conflicts/screening_history/import_status/iterations/change_records` 等仅按 allowlist 保存在卡片 `extensions`。过程链接只使用显式 `evidence_id/identity_id`，不从标题、DOI 或顺序推断身份。Markdown 动态文本会转义 raw HTML、控制换行和 Markdown 结构；HTML 继续转义，并按 case `locale/language/lang` 设置文档语言。

HTML 只能从数据重渲染，**禁止手修 HTML**。修正输入适配或 annotations 后重新执行同一命令。

## 状态、退出码与 partial 优先

脚本在适配前先写 `status="partial"` 的 `result.json`，所有尚未解析契约字段显式为 unknown；完成后才允许改成 complete。

- 退出 **0**：`status="complete"`。所有原输出契约字段已 resolved，且无 QC error。可有明确 warnings 或 pending 人工项。
- 退出 **2**：`status="partial"`。存在缺失 provenance、dangling 引用、缺失纳入/排除理由、非法决定、未解析/部分解析字段等；仍保留可用视图和队列。
- 退出 **3**：契约无法执行，例如 case/JSON 不可读、output_contract 缺失或含非法 item、契约映射结构无效、locator 逃逸、输入越界或输出写入失败。`result.json` 保持 partial，`contract_status="failed"`，并尽量写 failure QC；`work/run_state.json` 仍记录 `result_sha256`。

不要因为命令返回 2 而删除产物；它是有意保留的 honest partial。返回 3 时不得声称完成。详细规则见 `references/qc-contract.md`。

## Agent 工作顺序

1. 阅读实际 case、task 和材料；记录哪些是 merged、candidate、raw snapshot。若没有 merged identity，明确“不去重”。
2. 立即运行渲染器，得到 partial/complete 初版，不等待完美人工筛选。
3. 阅读 `/app/output/qc_manifest.json`、`review_queue.json` 和 Markdown；逐项处理能由本地证据支持的缺口。没有依据就保留 unknown/pending。
4. 如需筛选，只新增独立 annotations，再完整重渲染。
5. 核对所有契约字段的状态、E### deep links、source/query/raw locator、输入/输出 SHA-256；不要手写分数或覆盖率。
6. 最终保留 `/app/work/run_state.json` 的真实 exit code 与 result hash，并保留所有最终输出，即使为 partial。

## 范围、声明与预算

- 不声称可访问远程数据库覆盖，不声称全球新颖性、latest publication、完整召回、全文阅读、引用状态或真实科学结论。
- 不绕过权限，不联网，不把材料发送到未批准服务；无 API Key 或账号凭证需求。
- 上游 merged 身份仅按输入展示；本 Skill 不做身份正确性评分、模糊匹配或合并优先级消解。
- 默认输入预算：最多 200 个 JSON、合计 50 MiB；可用 `--max-input-files`、`--max-input-bytes` 调整并记录。
- 总体 Agent 执行遵守平台预算：64 model requests、900 秒、每次响应 16384 tokens（含推理）。脚本本身不消耗模型请求；应先写 partial，再增量改进。
- Skill bundle 遵守最多 50 个 UTF-8 文本文件、单文件 500KB、总计 2MB、无 symlink；不要生成 `__pycache__`。

## 合成示例与自测

`examples/synthetic/run/` 是明确标为合成的 merged + 三源 snapshots + annotations + reference graph + incremental/iteration 过程数据的真实运行副本，退出 0；`examples/missing-provenance/run/` 是缺失 provenance 的 negative path，退出 2。它们都不是官方案例答案。命令、真实计数和限制见 `examples/README.md`。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/tests/test_evidence_render.py
```

自测包含 27 条合成集成路径，覆盖 complete/partial/exit 3、稳定 ID 重排前插与 annotation 防错绑、文件名分类、联合 provenance、response wrappers、过程 ledger、active materials、mapping-source partial、annotations 优先级、动态转义和哈希边界。
