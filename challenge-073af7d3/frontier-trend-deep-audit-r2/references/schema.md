# 输入、计算与输出契约

本文是实现契约，不提供任何领域预制答案。正式运行只从当前案例材料抽取记录与结论。

## 1. 命令与文件

```sh
python3 /skills/weekly-skill/scripts/temporal_audit.py \
  --case /input/case.json \
  --records /app/work/records.json \
  --analysis /app/work/analysis.json \
  --task /input/task.md \
  --outdir /app/output
```

`--task` 可省略；提供时只校验 UTF-8 并记录 SHA-256，不会从题面自动生成研究发现。脚本不访问网络，不写输入文件，可用相对或绝对参数从任意当前目录运行。所有 JSON 必须是 UTF-8；重复 JSON 键会被拒绝，以免静默覆盖证据。

成功完成计算返回 0，答案状态另为 `ok`/`partial`。输入或证据结构校验失败返回 2，未预期异常返回 3；失败时尽量在输出目录写入 `status=blocked` 的 `result.json`。`partial` 不是进程异常，而是必须向用户披露的材料或字段限制。

## 2. case.json

必需语义：

- `case_id`：字符串；缺失时使用 `unknown_case` 且状态为 `partial`。
- `output_contract`：对象。其全部顶层字段动态保留到 `result.json`，不能只输出脚本内置字段。

可选计算配置：

| 字段 | 取值/默认 | 含义 |
|---|---|---|
| `question_date_basis` | `online`（默认）、`print`、`preprint`、`first_public` | 问题所问日期口径 |
| `date_priority` | 由 `online/print/preprint/first_public` 组成的非空数组 | 显式字段优先序列；未列字段按基准默认序列补上；优先于 `first_public` 的特殊最早日期规则 |
| `as_of_date` / `question_date` / `evidence_cutoff_date` | 年、年月或年月日 | 判断最近年右截断；按此顺序取第一个 |
| `complete_through_year` | 整数年份 | 数据完整覆盖截止年；最近观察年晚于它时触发右截断标记 |
| `small_sample_threshold` | 正整数，默认 5 | 年度/阶段记录数小于该值时警戒 |
| `frontier_min_recent_records` | 正整数，默认 2 | 最近三个日历年内的最低 distinct canonical 记录数 |
| `frontier_min_active_years` | 1–3，默认 2 | 最近三个日历年内的最低活跃年数 |
| `synthetic` | 布尔值 | 仅演示数据设为 true；真实案例不要设为 true |

## 3. records.json

顶层可为记录数组，也可为 `{ "records": [...] }`。每条记录：

| 字段 | 必需性 | 说明 |
|---|---|---|
| `record_id` | 必需 | 当前抽取记录的唯一非空字符串；证据矩阵通过它溯源；缺失或重复会返回 2 |
| `title` | 可缺但记 `partial` | 原始标题；用于规范化和近似重复候选 |
| `doi` | 可选 | 原 DOI 保留；支持 `doi:`、`https://doi.org/`、`https://dx.doi.org/` 等输入形式 |
| `dates` | 可缺但未知年记 `partial` | 对象，键为 `online/print/preprint/first_public`；也兼容顶层这些键或 `*_date` |
| `year` / `publication_year` | 最后回退 | 仅当四种日期均无有效值时使用；保留原值 |
| `topics` / `themes` | 可缺但记 `partial` | 字符串数组（单字符串也接受）；多主题记录有多个主题指派 |
| `citations` / `citation_count` | 可缺但记 `partial` | 有限、非负数值；不是布尔值；缺失不等于 0 次真实引用 |
| `source_locator` / `locator` / `evidence_locator` | 可选但强烈建议 | 来源内的页码、段落、表图、URL 片段或材料定位 |
| `provenance` | 可选但强烈建议 | 来源、抽取方式、引用快照时间等；不得伪造 |

日期只接受 `YYYY`、`YYYY-MM`、`YYYY-MM-DD`，并校验实际月日。非法非空值列入 `date_audit.invalid_or_incomplete_fields`；`null` 和空字符串按缺失处理。`normalized_records.jsonl` 同时保存 `date_values_original`、解析值、所选字段、所选原值、所选年份和来源版本，不能用规范值覆盖原值。

### 日期口径

- `online`：`online → first_public → preprint → print`。
- `print`：`print → online → first_public → preprint`。
- `preprint`：`preprint → first_public → online → print`。
- `first_public` 且未自定义 `date_priority`：在四类有效日期中取实际最早值，同日按 `first_public → preprint → online → print` 决胜。
- 四种字段都无有效日期才回退到 `year/publication_year`；再缺失则 `year=null`，列入 `unknown_year_record_ids`。

完全重复簇内保留逐版本日期。canonical 的计数日期按同一口径从**簇内所有版本**重选；同一优先字段有多个值时取最早有效值。因此 canonical 元数据来自哪条记录，与计数日期来自哪个版本分别记录于 `record_id` 和 `selected_date_source_record_id`。

`date_basis_sensitivity.csv` 对同一 canonical 集合分别按四种口径重算逐年计数，给出 `selected_count`、四口径计数、极差、逐年证据 ID 和 `record_ids_by_basis`。选择规则与主口径一致：先字段优先级、再同字段最早日期；`first_public` 未自定义优先级时取簇内最早有效公开日期。显式 `date_priority` 对所有口径生效。`audit.json/date_audit/date_basis_sensitivity.record_shifts_from_selected_basis` 列出相对年份移动的记录；未知年不进入计数。该表说明口径敏感性，不判定哪一种日期“更真实”。

## 4. 去重与计数

### 完全重复与 canonical

1. DOI 经 Unicode NFKC、URL 解码、去 `doi:`/DOI 解析器前缀、去 query/fragment、去外围空白与末尾句读、casefold 后比较。
2. 相同非空规范 DOI 自动合并。完全相同的规范标题也可合并，但标题不能把两个互不相同的非空 DOI 桥接成一组。
3. 簇内 canonical 依次偏好：有 DOI、有有效年份、标题/主题/定位较完整且有引用数，最后按 `record_id` 字典序决胜。
4. 每条原记录写入 `canonical_record_id`、`duplicate_status` 和 `duplicate_of`；`audit.json` 写 `duplicate_groups`。
5. 年度、主题、阶段及结论证据统计只计 canonical；重复源 ID 在结论中可解析到 canonical，同时保留 `source_evidence_record_ids`。

### 近似标题只作候选

标题经 NFKC、casefold、标点/空白规范化。canonical 两两比较：双方规范标题均至少 12 个字符，序列相似度 `SequenceMatcher >= 0.88`，且英文/数字词与 CJK 字组成 token 后的 Jaccard `>= 0.45`，写入 `near_duplicate_candidates`。候选**不合并、不减少计数、不自动判断版本关系**，必须人工复核。达到上述长度与相似度条件的相同标题但 DOI 冲突记录也会作为候选留下。

## 5. 年度、主题和拐点

### 年度 CSV

- 只使用有有效年份的 canonical。
- 从最早到最近观察年逐日历年补零。
- unknown year 不进入任何年度或阶段计数，在结果与审计中逐条列出。
- 每行附 `evidence_record_ids`、小样本标记、最近年标记和右截断标记。
- 最近观察年总有 `most_recent_observed_year_potentially_incomplete=true`，提醒检索/索引滞后；`right_truncation_flag=true` 则需 `as_of` 年份不晚于最近年，或最近年晚于 `complete_through_year`。

### 主题年度 CSV

某年某主题计数 = 当年具有该主题的 canonical 数。占比：

```text
assignment_share_within_year
= 当年该主题 canonical 数 / 当年全部主题指派数
```

多主题记录贡献多个指派，也重复进入分母；无主题记录既不进入分子也不进入分母，另行列示。它不是“占当年全部论文数”的比例，不能混用分母。CSV 同时给出 denominator 和证据 ID。

### 拐点候选（不是显著性检验）

对具有前后各三个日历年的内部年份 `t`：

```text
before_mean = mean(count[t-3:t])
after_mean  = mean(count[t:t+3])
delta       = after_mean - before_mean
threshold   = max(2, 0.5 * (before_mean + 1))
```

当 `abs(delta) >= threshold` 且全样本 canonical 至少 6 条时列出候选，附窗口、均值、差值、相对量和窗口证据 ID。没有候选不等于没有变化；候选不证明突变、因果、预测或统计显著性。

### 主题轨迹

`topic_trajectories.csv` 为每个出现过的主题补齐完整年份序列，包含零值年、活跃年、首末活跃年、峰值年、近三个日历年记录数和每格证据 ID。`record_share=该主题记录数/当年canonical总数`；`assignment_share` 仍沿用主题指派分母。零值只表示本输入没有该主题标注，不证明领域内不存在。

## 6. analysis.json

顶层是对象，主要字段：

- `research_protocol`：对象，包含 `research_question`、`scope`、`sources_and_queries`、`inclusion_criteria`、`exclusion_criteria` 五个非空字段。值可为字符串或结构化 JSON，必须描述实际操作与材料；未执行外部检索就明确写全量读取所给语料。缺字段会使结果 `partial`，脚本不会补写检索历史。
- `research_protocol.frontier_definition`：说明前沿候选的判定口径、近期窗口、最低证据要求与适用边界；缺失时 `partial`。
- `phases`：可选数组。缺省时按观察年份范围最多三等宽划分，并明确标为数据分期而非学科史判断。显式阶段必须有不重叠的整数 `start_year/end_year`、唯一 `phase_id`、`rationale` 和 `evidence_record_ids`；证据必须位于阶段窗口内，未覆盖全部有日期 canonical 时 `partial`。
- `representative_selection.max_per_phase`：可选，1–10，默认 3。
- `trend_findings`、`evolution_findings`、`gap_statements`：数组；缺任一类会使结果 `partial`，不会自动编造叙事。

趋势和演化每项必须有：

```json
{
  "statement": "从当前材料得出的具体陈述",
  "evidence_record_ids": ["r1", "r2"],
  "analysis_basis": {"source": "annual_counts.csv", "years": [2020, 2021]},
  "scope": "适用范围",
  "limitations": "限制"
}
```

可用非空 `locator`/`evidence_locator` 代替 `analysis_basis`；两者至少一个。也可同时提供。空白项还**强制**要求非空 `scope` 和 `limitations`：

```json
{
  "statement": "在限定语料、时间和主题内，某类材料不足/尚未检出",
  "evidence_record_ids": ["r1"],
  "analysis_basis": {"source": "normalized_records.jsonl", "observation": "具体观察"},
  "scope": "语料、日期、主题、检索边界",
  "limitations": "未覆盖何物；未检出不等于全域不存在"
}
```

所有证据 ID 必须存在于 records，断裂引用返回 2。自定义 `finding_id` 必须是非空且在趋势/演化/空白间全局唯一的字符串；缺省时脚本按类别和顺序编号。脚本验证的是结构、引用可解析和依据存在，不独立证明叙事为真；矩阵明确标为 `traceable_references_resolved_narrative_not_independently_verified`。空白只允许“本范围内的不足/待核查”，不实现 gap 法庭、排除裁决或冲突配对。

### 数值依据对账

`analysis_basis` 可引用 `annual_counts.csv`、`topic_year_counts.csv` 或 `audit.json#/annual_audit/breakpoint_candidates`。给出 `years/counts` 时必须等长且与脚本重算值完全一致；给出 `candidate_year` 时，均值与差值也必须一致。`counts` 不能没有 `years`。依据引用的年份必须被该结论的 `evidence_record_ids` 覆盖。矛盾返回 2，不静默改写叙事。

证据覆盖不止检查年份：每个非零计数都必须有足够多、实际落在该年份（主题计数还须携带该主题）的 canonical 证据。仅有同年份但主题无关的记录不能支撑主题计数。

### 主题演化事件

`evolution_findings` 每条必须有 `when={start_year,end_year}` 与非空 `why`；`why` 可以是机制解释，也可以是“材料未说明机制，原因未确定”。至少一条证据必须落在 when 窗口内。

`evolution_events` 每项：

```json
{
  "event_id": "event-01",
  "event_type": "merge",
  "statement": "本输入中出现两条主题共同标注的汇合线索",
  "when": {"start_year": 2020, "end_year": 2022},
  "from_topics": ["主题A", "主题B"],
  "to_topics": ["联合评测"],
  "why": "因为具体记录在窗口内共同标注；材料未说明因果机制",
  "mechanism_status": "not_established",
  "evidence_record_ids": ["r7"],
  "locator": "material.pdf#p4",
  "alternative_explanations": ["标注口径变化"],
  "limitations": "不证明领域级主题合并",
  "supports_finding_ids": ["evolution-01"]
}
```

允许事件类型：`emerge/merge/split/decline/relabel/shift/persist`。`merge/split/relabel/shift` 必须同时给 `from_topics` 与 `to_topics`；主题必须存在于 records。事件证据必须在窗口内，`supports_finding_ids` 必须可解析。脚本生成 `evolution_events.csv` 并把事件 ID 回链到演化结论。

事件证据必须实际承载至少一个 `from_topics/to_topics` 端点；每个已声明端点都要有窗口内记录支持，`emerge` 必须给 `to_topics`。产物新增 `topic_endpoint_evidence`（主题→证据 ID）和 `evidence_by_year`（年份→证据 ID）。事件回链的结论必须与事件共享至少一个证据年份和一个端点主题，防止“同窗口但无关证据”的假回链。

### 前沿候选筛查

`frontier_candidates` 每项必须有 `topic`、`rationale`、后续 `research_question`，建议给 `counterevidence_or_near_misses` 与 `limitations`，并给：

```json
{
  "near_miss_record_ids": ["r3"],
  "near_miss_records": [{"record_id": "r3", "why_not": "相关但缺少后续采用证据"}]
}
```

近失 ID 必须可解析；结构化近失记录必须有 `why_not`。脚本按最近三个日历年、最低 distinct 记录数与活跃年数计算 `recent_activity_supported_candidate` 或 `insufficient_recent_activity_evidence`，并输出 `recent_trajectory`（逐年计数、末年减首年、描述性方向）与 `screen_checks`（记录/活跃年门槛、近失引用、主题直接性）。近期计数方向不是显著性检验。后者或缺少有理由近失记录会令结果 `partial`；任何状态都不认证领域级新颖性、方法质量或研究空白。

### 空白的排除证据

空白可附：

```json
{
  "exclusion_evidence": {
    "queries": ["实际执行的查询或 provided-corpus 全量读取说明"],
    "near_miss_records": [{"record_id": "r3", "why_not": "相关但缺少所需比较字段"}]
  }
}
```

近失记录必须存在且 `why_not` 非空。缺失时不会伪造查询，只把该空白记为 `evidence_limited_or_unresolved` 并令结果 `partial`；即使齐全也只支持有界判断，不证明全域空白。

## 7. 分阶段代表作

每阶段先取得该年份范围内 canonical，再确定性贪心选取，默认最多 3 条：

```text
score = 0.45 * 阶段内引用分位
      + 0.40 * 新增主题覆盖增益
      + 0.15 * 证据定位完整度（有定位=1，否则=0）
```

引用分位为阶段内已知引用值中 `<= 当前值` 的比例；缺失引用按 0 参与该分量并触发不确定性，不宣称真实引用为 0。每轮选择后更新已覆盖主题，因此选择口径不是总引用排序。每阶段列出未覆盖主题、阶段样本数、小样本警戒、全体阶段证据 ID，以及每条代表作的分数和逐项理由。分数只用于本输入内选样，不是论文质量评分。

## 8. 输出与状态

固定生成：

- `normalized_records.jsonl`
- `annual_counts.csv`
- `topic_year_counts.csv`
- `topic_trajectories.csv`
- `date_basis_sensitivity.csv`
- `evidence_matrix.csv`
- `audit.json`
- `review_outline.md`
- `result.json`

`result.json` 含 `case_id`、状态、研究协议、统计、趋势、主题演化、阶段代表作、有界空白、证据矩阵、不确定性、限制、输入 SHA-256 和产物名。对 `output_contract` 中可识别字段填入对应结果；无法安全识别的字段保留原键、值置 `null`，列入 `unmapped_output_contract_fields` 并置 `partial`，绝不静默丢字段或把字段说明冒充答案。

深度版另生成 `topic_trajectories.csv`、`date_basis_sensitivity.csv`、`evolution_events.csv`、`frontier_screen.json`、`evidence_coverage.json` 和 `artifact_manifest.json`。manifest 记录十二份非自指产物的字节数与 SHA-256；`evidence_coverage.json` 分产品统计证据 ID、定位/依据和 when/why 覆盖，并明确“结构闭合不等于科学叙事独立核验”。证据矩阵同时收录趋势、演化、有界空白和前沿候选，共十三份产物。

无记录、unknown year、缺标题/主题/引用、无效字段、缺任一类结论、阶段覆盖不全、缺 output contract 或存在未映射字段都会留下明确 `partial_reasons`。输入损坏、必需 ID 缺失/重复、结论结构不完整、证据 ID 不存在等则 `blocked` 并非零退出。所有状态都不允许伪造材料、来源定位、日期、引用或结论。
