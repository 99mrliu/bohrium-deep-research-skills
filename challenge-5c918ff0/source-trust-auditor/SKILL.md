---
name: source-trust-auditor
description: 离线审计组织方提供的 Crossref、EuropePMC 与 publisher 快照，构建论文身份、字段值、原始来源和有向 reference assertion 证据图；用于 DOI/PMID 精确归并、标题/作者/年份模糊候选、冲突复核、字段级回溯与增量导入，不用于实时检索、查询规划、数据库覆盖率估计或真实引用状态认证。
---

# Source Trust Auditor（方向 A）

## 何时使用

输入是组织方已授权的本地 Crossref / EuropePMC / publisher 快照，而任务需要回答：哪些观察可能属于同一作品、每个字段的原始值来自哪里、哪些冲突不能自动裁决、增量导入发生了什么。支持 `wrapper.response` 或原始响应、JSON / JSONL、publisher `citation_*` HTML meta 或标准化 observations。

本 Skill **不是查询规划器，不发送网络请求，不绕过权限，不估计全球/实时覆盖率**。`coverage.json` 只统计所给快照内的字段存在性，`source_only.json` 只表示“仅见于所给来源”，均不是数据库召回、实时覆盖、全球新颖性或最新发表结论。上游名称是组织方输入声明；SHA-256 与结构解析验证本地字节和形态，不等于密码学认证上游服务器。

## 固定运行约定

- 原始输入：`/input/case.json`、`/input/task.md` 以及实际快照；先读实际文件，不按文件名或领域标签补造内容。
- 中间状态和持久增量状态：`/app/work`，其中 `import_state.json` 必须在重复运行间保留。
- 最终可编辑文本结果：`/app/output`，包括 `result.json`。不要写到输入目录。
- 实现版本：1.1.0；仅使用 Python 3 标准库，无安装、无凭据、无网络。

```bash
python3 /skills/weekly-skill/scripts/source_trust_audit.py \
  --input /input --work /app/work --output /app/output
```

若 Agent 明确获得契约映射，加 `--contract-map /input/contract-map.json`。也可重复传入 `--source crossref::/path/file.json`；优先使用 `sources.json` 清单，因为它能保存每个来源的 query/request context。清单和标准化 observations 结构见 `references/adapters.md`。

## 执行顺序

1. 读取 case 和 `output_contract`，立即先写包含核心字段及未解析附加字段的 `status=partial` 的 `result.json`，再处理数据。
2. 对每个文件计算原始字节 SHA-256；解析或推断 adapter。无法读取、解码、识别或解析的来源进入 `sources[].errors` 和 `uncertainty`，其他来源继续，绝不静默跳过。
3. 为每条 observation 保存 source path、SHA-256、record JSON Pointer、query/request context。JSON 文本形式的 `wrapper.response` 的 record/field pointer 以解析后的 response 为根（如 `/message/items/0`），原始位置另存 `wrapper_pointer=/response`；根单 record 的 pointer 是空字符串。HTML 使用明确标注的非 JSON meta locator，`property=` 与 `name=` 不混淆。输入根内 `source_path` 默认相对 input root，产物引用使用输出目录相对文件名；外部运行时来源保留明确绝对路径及 `path_scope=external_to_input_root`。
4. 生成 DOI/PMID 精确候选及标题、作者、年份模糊候选。作者按每位作者的 family、given/initial 和名称变体对齐，不把别名全集混入 Jaccard。矛盾 DOI/PMID 禁止自动合并；模糊自动合并采用 complete-link 跨簇检查，防止传递链。preprint/journal 版本疑义进入 review queue，保持分开。
5. 合并字段时保留全部 alternatives、raw_values、origins 和 field provenance。`selected_value` 仅是稳定展示值，不是已裁决事实。日期按 print/online/issued/indexed 等语义分开；citation counts 按来源和快照保留，不跨源求和或取最大；无撤稿断言时为 `unknown`，绝不默认 `false`。Crossref `work.reference`、EuropePMC `referenceList.reference/references` 和 publisher `citation_reference` 形成带原始 pointer 的 `reference_assertions`，写入有向 `reference_graph.json`；已知 record 仅按明确 DOI/PMID/PMCID 链接，未知或歧义 target 保留 unresolved 节点，不推断真实引用状态。
6. 写记录、覆盖矩阵、source-only、冲突、review queue、查询台账、证据观察、可读报告和增量状态。record `content_hash` 包含其 reference assertions，图节点和边保留相应 hash。状态保存 observation/identifier aliases；同一观察补充 DOI 继承 record ID 并报 changed。第二次相同输入应全部 `unchanged`；历史 records/sources 缺席只标 `not_observed_in_current_input`，不伪造删除。
7. 最后解析原始 `output_contract` 的全部字段。未知字段若没有明确 contract map，保留结构化 `unresolved` 并以 partial 结束，不猜字段语义；`field`/`select` 缺 key 同样 unresolved+partial，不写 null 冒充 complete。所有 partial checkpoint 都有 `partial_reasons`。

详细方法与不变量见 `references/method.md`，结果结构见 `references/output-contract.md`。

## 输出

- `candidates.json`：身份候选对、相似度组成、精确标识符、决策和完整链接检查结果。
- `records.json`：合并记录、稳定 content hash、字段 alternatives/provenance、语义日期、来源级引用计数与撤稿断言。
- `coverage.json`、`source_only.json`：仅限输入快照的字段存在性和单来源记录。
- `conflicts.json`、`review_queue.json`：字段/标识符冲突及必须人工处理的版本或身份疑义。
- `query_ledger.json`、`evidence_observations.jsonl`：请求上下文和逐字段证据图；observation 同时保留 `reference_assertions`。
- `reference_graph.json`：有向 source-asserted reference edges、record/content hash、明确标识符解析结果和 unresolved targets；不是已验证真实引文网络。
- `report.md`：可读审计报告；`import_state.json`：本次增量快照及 observation/identifier aliases。
- `result.json`：核心状态、来源、不确定性、change log、compact artifact references，以及原始 output_contract 的全部字段。大数组默认在独立文件中，避免把同一证据复制到 result。

## 最小合成示例

`examples/input/` 是**明显标为“合成示例”的虚构输入**，不是正式答案。已真实生成 `examples/run/work` 与 `examples/run/output`。从 Skill 根目录运行：

```bash
python3 scripts/source_trust_audit.py \
  --input examples/input --work examples/run/work --output examples/run/output
# 开放的身份/版本 review queue 使该示例诚实返回 2（partial）。
```

相同命令连续运行时，第二次 6 条记录和 3 个来源均为 `unchanged`。主例真实生成 4 条 reference assertion edges（3 条按明确标识符解析、1 条 unresolved），总计 12 个输出文件。故意损坏的可恢复失败示例见 `examples/README.md`。

回归测试（全部合成夹具，使用临时目录）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

## 失败处理与退出码

- `0 complete`：所有输入可识别、契约字段均解析、没有开放身份/版本/撤稿复核项，也未触发大输入 blocking 限制。字段展示冲突仍会完整保留，不伪装成事实裁决。
- `2 honest partial`：malformed/unreadable/unknown source、未解析契约字段、开放 review queue 或候选生成限制。结果明确已完成与未完成部分；一个坏文件不阻止其他文件。
- `3 无法写契约`：无法创建/序列化/原子写入初始或最终 `result.json`；stderr 给出 `CONTRACT_WRITE_FAILURE`。内部异常也尽力先落 partial，若仍无法写则返回 3。

空结果不等于数据库无结果。未知不是 false，未获取不是 0，未观察到不是已删除。

## 预算与自查

平台预算为 64 次模型请求、900 秒、每次响应 16384 tokens；服务故障由平台另计。Agent 应一次读取必要文档、尽早运行脚本落 partial、优先复核冲突而不是重复检索，不消耗实时网络请求。不超过 1200 条 observation 时穷举候选对；更大输入使用标识符和标题 token blocking，超过 500 的稠密 block 会显式 partial，不声称模糊候选完备。

自查：确认所有输出可解析、每个 record 可沿 observation 到原始 path/hash/pointer、矛盾标识符和版本疑义未合并、citation 无聚合值、retraction unknown 非 false、第二次运行 unchanged 且无 `__pycache__`。
