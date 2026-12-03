---
name: omission-cause-lab
description: >-
  当用户给出显式已知参考集、逐查询 hits/原始 Crossref、EuropePMC、publisher 响应或组织方本地 source-index/import snapshots，要求复算覆盖率、逐遗漏逐查询做反事实归因、或在本地快照验收定向修复探针时触发。也适用于核查标识冲突、时间窗、字段范围、术语、来源存在性和结果截断证据。近邻非触发：系统综述全文纳排、临床建议、实时或最新文献检索、无本地材料的远程补检、论文复现、泛化写作，以及声称证明远程数据库完整覆盖的请求。
---

# Omission Cause Lab：遗漏归因与本地修复验收

## 目标与边界

本 Skill 把“检索没有返回”转化为可复核的下游过程质量控制：

1. 用**显式 known reference set**冻结分母，以规范 DOI、PMID、PMCID、arXiv、显式 `reference_id` 做严格命中。
2. 对每条 baseline omission 的**每个 baseline query**留下查询、来源、字段、时间窗、证据和探针。
3. 按透明优先级区分 `observed` / `inferred` / `unknown`，允许多标签，但不把推断写成确定事实。
4. 只在材料内的 organizer-local snapshots 执行修复探针，验收真实身份匹配，报告 before / after / residual 和未被证伪支持的残余不确定性。

不联网，不补造文献、响应、权限或数据库状态。标题、作者、年份近似只进入人工身份复核，绝不自动算命中。缺失快照不等于来源未收录；未返回不等于不相关。此流程不替代全文纳排。

## 强制执行顺序

### 1. 真实文件优先

- 先读取实际 `/input/case.json`、`/input/task.md` 及递归发现的 JSON、JSONL、CSV；不得按文件名猜内容，也不得使用本 Skill 的合成数据代替正式输入。所有实际输入文件（包括 PDF、task.md/txt）都登记 `path`、SHA-256、字节数、格式和解析状态。
- PDF 仅登记为 `format=pdf`、`parse_status=not_parsed` 的本地来源，并披露“未读取 PDF 全文”；不实现 PDF 解析，不把 PDF 登记当作远程证据或全文证据。
- 从实际任务提取 `case_id` 和原始 `output_contract`。常见形式包括 `properties`、`fields`、`required_fields`、直接 dict 和 list。
- 识别显式参考集、query observations、每查询 hits、可选 source-index/local snapshots/incremental import states。原始响应、retained reference graph 和 workflow 可以嵌套；脚本同时做结构识别与显式 `record_type` 识别。
- 不修改 `/input`。所有中间归一化材料放 `/app/work`，最终结果放 `/app/output`。

### 2. 先运行脚本，尽早保存 complete/partial/fatal 产物

```bash
python3 /skills/weekly-skill/scripts/counterfactual_audit.py \
  --input /input \
  --work /app/work \
  --output /app/output
```

在本 bundle 内的等价调用为：

```bash
python3 skill/scripts/counterfactual_audit.py --input /input --work /app/work --output /app/output
```

`result.json` 的 `status` 是人类可读字符串 `complete` / `partial` / `fatal`，另设数值 `exit_code`；CLI 退出码仍分别为 `0` / `2` / `3`。所有 output_contract 中名为 `status` 的字段映射同一字符串，`exit_code` 字段映射数值。非零退出不是丢弃已有文件的理由；脚本仍尽量写全六份结果和 work manifest。

加载 documents 并识别 `case_id/output_contract` 后、材料提取与任何计算前，脚本先写早期 `status=partial`、`exit_code=2` 的六份输出和 manifest，占位 uncertainty 明示“尚未完成”。早期 result 保留原始 `output_contract`，映射 `case_id/status/exit_code/sources/uncertainty/change_log`，其余契约字段为 `null` 并逐项披露；完整结果随后覆盖。只有真正未捕获运行异常才由 main 覆盖为 `fatal/3`。

无显式参考集属于材料缺失，使用 `partial/2`，绝不从结果反推分母。无快照但有参考集和查询时，baseline 仍完整计算，遗漏修复标为未验证，状态为 `partial/2`。无法映射的契约字段保留 `null`，同时写入 uncertainty 并保持诚实 `partial`；身份冲突、输入解析错误和查询缺失同样保持 `partial`。

若真实结构未自动映射，可在 `/app/work/normalized_input/` 生成下述 canonical JSON/JSONL/CSV，再以该目录作为 `--input` 重跑；必须在 `change_log` 记录归一化，不得改变原始事实。

### 3. 再审查 unknown 与冲突

- 先查 `query_evidence.csv` 中的 `unknown`、多标签和 `identity_review_required=true`，再对照 `omission_attributions.json` 的 source file 与 JSON path/CSV row locator 回查原材料。
- 相似标题但 DOI/PMID 冲突的记录只能人工复核；不能把相似度提升为命中。共享强标识但非空规范化标题不一致的 constituent 会合并披露 `identity_conflicts` 和全部 constituent locators，但 baseline 与 repair 均拒绝给它严格命中信用，候选只留 review。无新增材料时，不把 `unknown` 提升为确定原因。
- 本地正证据可排除该有界快照下的 `source_absent`；本地负证据只支持 `inferred` 的 bounded absence。没有该来源快照时，source presence 必须是 `unknown`。
- 若人工修订任何结果，同步更新 result、attributions、repair evaluation、报告和 `change_log`，并保留修订理由。不得只改叙述而不改结构化证据。

## Canonical schema

单文件 JSON 的最小完整形态如下；键名匹配不区分大小写并忽略常见连字符/空格变体。所有字段值来自实际材料，不要凭空补齐。

```json
{
  "case_id": "actual-case-id",
  "known_reference_set": [
    {
      "reference_id": "R1",
      "doi": "10.xxxx/actual",
      "pmid": "123456",
      "title": "Actual title",
      "authors": ["Actual Author"],
      "publication_date": "2021-03-02",
      "abstract": "Actual abstract",
      "keywords": ["actual term"]
    }
  ],
  "query_observations": [
    {
      "query_id": "Q1",
      "source": "Crossref",
      "query_string": "title:\"actual phrase\" after:2020-01-01",
      "fields": ["title"],
      "time_window": {"start": "2020-01-01", "end": "2021-12-31"},
      "hits": [{"doi": "10.xxxx/returned", "title": "Returned title"}],
      "returned_count": 1,
      "total_results": 8
    }
  ],
  "source_snapshots": [
    {
      "snapshot_id": "organizer-import-state-1",
      "source": "Crossref",
      "records": [
        {"local_record_id": "L1", "reference_id": "R1", "doi": "10.xxxx/actual", "title": "Actual title"}
      ]
    }
  ],
  "output_contract": {
    "properties": {"case_id": {}, "baseline_coverage": {}, "omissions": {}},
    "required": ["case_id", "baseline_coverage", "omissions"]
  }
}
```

通用提取规则：

- 参考集语义键：`known_reference_set`、`known_references`、`reference_set`、`retained_references`、`retained_reference_graph`、`reference_nodes` 等。
- 查询语义键：`query_observations`、`baseline_queries`、`search_queries`、`queries`、query/iteration workflows；具有 query text 与 query id/hits/count 的嵌套 dict 也会被识别。
- hits 可在 `hits`、`results`、`returned_records`、Crossref `message.items`、EuropePMC `resultList.result` 等结构中；独立 hit rows 用 `query_id` 关联。
- 快照语义键：`source_snapshots`、`local_snapshots`、`source_index`、`local_index`、`incremental_import_states` 等。来源优先取容器 `source`，否则取记录 `source`。
- CSV/JSONL 可用 `record_type`（或 `entity_type`/`material_role`）显式声明：`known_reference`、`query`、`query_hit`、`source_snapshot`。CSV 查询行与 hit 行通过 `query_id` 关联；数组型 hits 应使用 JSON/JSONL。
- 不依赖文件名。递归读取子目录；每条记录保留 `source_file`、`json_path`，CSV 另留含表头的 `row_number`。
- JSONL 仅作为运行时输入兼容格式；为通过 Skill 资源预检，随包示例及脚本生成的 attribution/trial 产物统一使用 `.json` 数组。

## 命中与覆盖口径

- 分母是显式参考集经共享严格标识符去重后的 canonical references；绝不从检索结果构造。
- 分子是至少一个 baseline query 的 hit 与参考记录共享规范严格标识符的唯一参考数。
- DOI 去 DOI URL/`doi:` 前缀并转小写；PMID 必须为数字；PMCID、arXiv 和显式 `reference_id` 采用各自规则。
- 相同标识符合并重复参考；相似题名/作者/年但标识不合并不命中，生成 identity review。若共享强标识的 constituent 有多个不同的非空规范化标题，合并记录必须带 `identity_conflicts`，baseline covered 与 `strict_ref_for_snapshot` 都排除该 ref，repair 候选仅供 review。
- 无参考集是材料缺失，状态为 `partial`、`exit_code=2`，不得输出由结果反推的 100% 覆盖；`fatal/3` 只用于真正未捕获运行异常。无查询时参考集仍保留，但无法逐查询归因，状态为 `partial/2`。

## 反事实归因与证据

逐 omission × query 执行，详细语义见 [references/probe_semantics.md](references/probe_semantics.md)。优先级如下：

| 优先级 | 标签 | 提升为该标签所需的核心材料 |
|---|---|---|
| 1 | `record_identity_anomaly` | 非法标识符为 observed；相似题名/作者/年但严格标识不合为 inferred、待复核 |
| 2 | `source_absent` | 该 query source 的本地快照存在且无严格匹配；只作 bounded inferred |
| 3 | `time_window` | 可解析窗口与真实出版日期直接冲突；为 observed |
| 4 | `field_scope` | 本地记录存在、时间合格，词项在范围外字段出现而未满足显式字段范围 |
| 5 | `terminology` | 本地记录存在、时间合格，查询词项/短语在可用 title/abstract/keywords 文本均不匹配；缺失字段另列 |
| 6 | `result_truncation` | `total>returned`，且本地合格记录满足可用时间与词项约束但未返回 |
| 7 | `unknown` | 以上证据均不足；保留 unknown，不作泛泛猜测 |

证据数组中的 `observed` 描述直接事实；cause 的 `evidence_strength=inferred` 表示由这些事实支持的有界解释。复杂嵌套、NOT 或混合 AND/OR 查询的内置词项求值会保持 unknown，而不猜测布尔语义。

## 本地修复验收

归因后生成定向探针：精确标识符、精确标题、扩展字段、扩展时间窗。所有 trial 明示：

- `probe_query`、`target_ref`、`scope`、`based_on_query_id`；
- `matched_local_record_ids`、`accepted` / `rejected`、`reason`；
- `validation_scope=organizer_local_snapshot`、`live_remote_retrieval=false`；
- `falsified` 或 `inconclusive`，防止把材料不足写成假设被否定。

`accepted` 必须匹配此前 baseline miss 的本地记录并严格对齐参考身份。精确标题找到但身份不能协调时仍 rejected、待复核。after 使用唯一 reference ID 集；重复探针命中只留审计轨迹，不重复增加覆盖。`repair_evaluation.json` 另列 falsified probes、残余遗漏和 `attribution_coverage = 有证据支持的遗漏数 / 遗漏总数`。

## 产物与契约

必须保留：

| 文件 | 内容 |
|---|---|
| `/app/output/result.json` | `case_id/status/exit_code/sources/uncertainty/change_log`、原始 `output_contract`、全部契约字段、coverage、omissions、trials、evaluation 等；status 为字符串，exit_code 为 0/2/3 |
| `/app/output/coverage_report.md` | 可读的口径、逐遗漏主因、多标签、before/after/residual 与限制 |
| `/app/output/omission_attributions.json` | JSON 数组，每个遗漏一个元素；内含每个 baseline query 的证据和 probe |
| `/app/output/repair_trials.json` | JSON 数组，每次本地探针执行一个元素，含验收和去重标记 |
| `/app/output/repair_evaluation.json` | before/after/residual、accepted/rejected/falsified、attribution coverage |
| `/app/output/query_evidence.csv` | 每遗漏 × 查询一行，完整 query/source/field/window/query_string/evidence/probe 和定位 |
| `/app/work/input_snapshot_manifest.json` | 输入文件 SHA-256、字节数、格式、提取计数和错误 |

契约字段自动映射常见名称，如 `baseline_coverage`、`coverage_rate`、`omissions`、`repair_trials`、`query_evidence`、`candidates`。不能安全映射的字段保持 `null`，不编造值。

## 失败处理

- 输入不可读/解析失败：记录文件和异常；能提取的参考集仍计算，结果为 `partial/2`。无显式参考集也为材料缺失 `partial/2`，不是运行异常。
- 真正未捕获运行异常：由 main 的 fatal handler 尽量覆盖六份输出和 manifest，写 `status=fatal`、`exit_code=3`，CLI 返回 3。
- 无快照：不判 `source_absent`，修复未验证；有遗漏时 `partial`。
- 空 hits：正常计算遗漏，但不据此推断不相关或未收录。
- 标识冲突/近似候选：保留双方标识和 locator，进入人工复核；冲突 ref 不增加 baseline 或 after coverage，并使结果保持 `partial/2`。
- PDF/其他非结构化实际输入：保留来源 hash 和 `parse_status=not_parsed`；PDF 另披露未读全文，不因此把普通完整 JSON 例降为 partial。
- 缺日期：时间窗影响为 unknown；年份精度不足以判断部分窗口时不强行分类。
- 来源名不一致：不擅自合并来源；只有明确同源字符串才共享快照证据。
- 权限、接口、远程覆盖或全文状态未在材料中出现时，明确未知，不联网验证。

## 合成示例与自查

合成输入在 `examples/input/case.json`，所有题名均为 Synthetic，全部输出标注“合成示例，非正式案例结果”。实际生成物在 `examples/run/output/` 与 `examples/run/work/`；复跑：

```bash
python3 skill/scripts/counterfactual_audit.py \
  --input skill/examples/input \
  --work skill/examples/run/work \
  --output skill/examples/run/output
python3 skill/scripts/self_check.py
```

示例说明见 [examples/EXAMPLE.md](examples/EXAMPLE.md)。自查覆盖：字符串 status 与数值 exit_code、无参考集 partial/2、无快照不归因 `source_absent`、日期窗外、七种查询级标签、共享 DOI 不同标题的冲突阻断、PDF/task 登记、早期占位及覆盖、注入未捕获异常后的 fatal/3 handler、accepted/rejected 探针、契约字段完整，以及递归 CSV+JSONL。

## 预算

优先一次脚本运行和少量针对性审查：先保存六份输出，再处理 unknown/冲突，最后复跑 self-check。900 秒总预算下避免手工重算大矩阵；模型请求用于检查真实结构和异常，不用于生成看似完整的缺失数据。所有运行保持离线、确定性和可复算。
