---
name: citation-evidence-graph
description: 构建并校验“原子主张—引文—来源版本—证据”图谱，用六维语义对齐核查引用支持、事实、方法、统计、论证链和学术规范；强化引文身份与原文回链、唯一字符/行定位、数字证据回链、facet–finding 一致性与可复核报告，适用于引用核验、证据可追溯性、来源版本/撤稿可靠性及需要严格区分 supported、partially_supported、unsupported、indeterminate 的审阅任务。
---

# 引用与事实核验：Citation–Evidence Graph

## 核心边界

本 Skill 的对象不是“页码处是否出现一句话”，而是：**哪个原子主张由哪条引文支持、引文指向哪个来源版本、来源中的哪段原文提供证据，以及两者在六个维度上是否一致**。

- Agent 必须阅读实际 manuscript 和可获得的 cited-source 全文，再填写图谱。Python 只做材料准备、哈希、精确文本匹配、结构/逻辑检查，**不做也不声称完成语义 entailment**。
- 分开判断：(1) 来源是否存在且有可校验快照；(2) 来源身份与版本是否核实；(3) 原文是否语义支持主张。三者不可互相替代。
- 只有标题、引用字符串或检索结果时，不得据此判 `supported` 或 `partially_supported`。仅摘要可用时，只能对摘要直接、完整陈述且有界的主张作 medium/low-confidence 判断，填写 `evidence_scope_note` 并保留开放不确定性；未报告的方法或限定不得推定成立。取不到可用文本通常判 `indeterminate`。
- 不得把 exact substring 校验误当成语义支持证明；quote 只证明文字存在，语义判断及其理由由 Agent 负责。
- 四条机械回链缺一不可：稿件定位中的引文标签 → 评估的 `source_id`；`source_id` → 声明的材料快照；身份/版本声明 → `identity_evidence`；原文 quote → 同时一致的起止字符偏移与起止行号。

## 运行契约

标准运行目录：

- `/input/case.json`：案例元数据、材料/来源声明和动态 `output_contract`。
- `/input/task.md`：用户任务与范围。
- `/input/` 内其余实际 PDF/UTF-8 文本：manuscript、cited sources、补充材料。
- `/app/work/`：快照、提取文本、Agent 填写的 `graph.json` 和运行日志等中间文件。
- `/app/output/`：最终 `result.json`、`graph.json`、`report.md`、`qc.json`、运行日志及证据快照/提取文本。

准备：

```bash
python3 -B /skills/weekly-skill/scripts/prepare_case.py --input /input --work /app/work --output /app/output
```

若 `case.json`、task、manuscript 或 cited source 缺失，脚本仍尽早写出 `result.json`，状态为 `partial` 或 `blocked`；退出码 2 表示核心材料不足。PDF 提取优先调用外部 `pdftotext`，未安装或提取失败时明确保留 `full_text_status=unavailable`，不得猜内容。

## 工作流程

### 1. 机械准备并检查早期结果

1. 阅读 `case.json`、`task.md` 和 `/app/work/run_log.jsonl`。
2. 检查 `/app/output/result.json` 中的 `materials`、`sources`、`uncertainties`、SHA256、快照与提取状态。
3. 先保留缺失材料、未知版本和提取失败记录；不要为了得到完成态而删除这些问题。
4. `case.output_contract` 是动态的。准备脚本会尽量保留全部原始字段并按声明类型初始化；Agent 必须补齐所有 required 字段，不能只填示例中出现的字段。

### 2. 拆分原子主张并绑定引文

在 `/app/work/graph.json` 中填写：

- `claims`：一条主张只保留一个可核验命题；`text` 必须逐字来自 manuscript 提取文本，并记录 `manuscript_locator`。
- `citation_markers` 保留该主张所在原文行的本地标签（如 `S1`、`[2]`、`1,2`）。标签必须出现在定位行/显式 `line_end` 范围内，并恰好解析到一个来源；每个被引来源都需评估，同一主张–来源不得重复评估。数值标签顺序不能猜，须用来源的 `citation_label` 或图谱顶层 `citation_map` 显式映射。所有来源别名必须全局唯一，`citation_map` 的目标必须存在；`case.json` 声明的每个来源都必须在图谱中保留身份/版本记录，即使它最终未被用于支持任何主张。
- `assessments`：每个“主张 × cited source”一条记录，使用 `assessment_id`、`claim_id`、`source_id`、`evidence_ids` 连接。
- `evidence`：支持或反驳判断所需的完整相关原文；`quote` 必须是该来源提取文本的**精确子串**，locator 可含行号与字符偏移。不要只给页段锚点，不要 prefix/fuzzy 匹配。
- 证据 locator 至少给 `line_start` 或 `start_offset`；若给 `end_offset`，必须等于起点加 quote 字符数；若给 `line_end`，必须是 quote 末字符所在行。所有已声明定位字段必须指向同一次出现；同一 quote 或 claim 文本重复出现时，必须用字符偏移把目标 occurrence 唯一化。
- `sources`：保存 URL、retrieval date、snapshot path/SHA256、identity/version、version-or-retraction、全文状态和核查记录。
- `identity_evidence` 在 `identity_version_status=verified` 时必填，记录 `status=match`、`method`、`observed_identifier`、`expected_identifier`、`matched_fields`；`unknown/N/A/待定` 等占位符不接受。观测与期望标识中的 DOI/PMID/PMCID 不得相互矛盾。来源快照和提取路径必须与准备脚本登记的所属材料一致。
- 数值主张填写 `numeric_checks`：`check_id`、`claim_value`、`source_value`、`unit`、`comparison`、`status`、`evidence_id`。`evidence_id` 必须指向该主张所评估来源的精确证据，不能把别来源的数字回链到本主张。比较符支持 `equal/not_equal/greater_than/less_than/within_tolerance/approximately_equal`；容差可为非负数或 `{abs, rel}`。百分数按显式单位换算，声明与重算不一致会失败；任何数字冲突必须连到 finding 或开放 uncertainty，且不能同时给该主张 `supported`。`not_comparable` 同样阻止 `supported`。量化表述若未建数字检查，应写具体 `numeric_review_note` 说明为何不适用。

一个主张可有多个引文评估；一个来源也可服务多个主张。不要把多条主张合并后给一个笼统 verdict。

### 3. 做六维语义对齐

每条 assessment 的 `dimensions` 必须恰好包含：

1. `population`：物种、人群、年龄、疾病/条件、样本选择是否一致。
2. `intervention_or_exposure`：干预、暴露、剂量/强度、操作定义是否一致。
3. `comparator`：对照、基线、参照组是否一致；没有 comparator 时用 `not_applicable` 并解释。
4. `outcome`：终点、构念、测量工具与方向是否一致；替代结局不等于临床结局。
5. `time_or_condition`：随访、时间窗、场景、条件、版本前提是否一致。
6. `modality_certainty`：相关/因果、可能/确定、动物/人体外推、单研究/普遍建议及语气强度是否一致。

每维记录 `claim`、`source`、`match`、`rationale`。`match` 只允许 `aligned`、`partial`、`mismatch`、`not_reported`、`not_applicable`、`not_assessable`。维度判断是阅读后的 Agent 审阅，不是脚本自动分类。

### 4. 分开核验来源可靠性

对每个来源明确填写：

- `existence_status`：`verified` 必须有实际快照并通过 SHA256 校验；否则为 `declared_only` 或 `not_found`。
- `identity_version_status`：标题、作者/版本标识和快照内容一致时才用 `verified`；否则 `pending_review`、`mismatch` 或 `unavailable`。
- `version_or_retraction_status`：`current`、`corrected`、`retracted`、`superseded`、`pending_review`、`unknown` 或 `unavailable`。
- `url`（外部来源）、`local_identifier`（无 URL 的本地材料）、实际获取日期、本地 `snapshot`、`extracted_text_path` 和 `retraction_check`。本地文件入库时间不能冒充原始 retrieval date；若只能记录本次获取日期，应在来源说明中明确其含义。
- 有更正时确认所用版本；有撤稿、替代或版本不明时不得给实质性支持结论。外部核查做不到就保留未知，不编造“未撤稿”。

### 5. 分配四态 verdict

- `supported`：可用全文或摘要证据与精确原文可得，来源存在及身份核实，版本为 current/corrected；六维全部 `aligned` 或合理的 `not_applicable`，且至少一维 aligned；`support_relation=supports`。摘要证据须满足前述限定条件。
- `partially_supported`：满足同样的来源与文本门槛，至少一维 aligned，同时至少一维有 partial/mismatch/not_reported/not_assessable；`support_relation=mixed`。动物或相关证据被写成人类因果结论通常属于此态，而不是 supported。
- `unsupported`：可靠全文中的证据与主张矛盾或引文与主张无关；`support_relation=contradicts` 或 `irrelevant`。矛盾判断至少指出一个 mismatch。不得以“没找到”代替 unsupported。
- `indeterminate`：全文、来源存在、身份/版本、撤稿状态或证据不足，无法可靠作出实质判断；必须给 `indeterminate_reason`。即使文字表面吻合，版本待复核也不能越过此门槛。

校验器只检查这些声明是否自洽，不会从文本自动推出 verdict。

### 6. 覆盖六个审阅面

填写 `facet_reviews`，每个 facet 恰好一类且必须有 Agent 总结：

- `fact_checking`：数值、名称、方向、时间、事实陈述是否可追溯。
- `citation_support`：引文语义、六维对齐、来源可靠性和四态结论。
- `methods_design`：设计、随机化/对照、偏倚、样本、测量、可重复性。
- `statistical_reporting`：效应量、不确定区间、绝对/相对量、多重性、缺失数据、统计与因果措辞。
- `argument_chain`：前提、证据、推理跳跃、替代解释、结论是否越界；必要时填写 `argument_links`。
- `academic_integrity`：准确归属、版本/撤稿、选择性引用、合成/真实来源标识及利益或伦理信息（如适用）。

重点仍是引用语义与来源可靠性；其他面用于发现会影响主张—证据解释的问题，不另复制一套页段审阅流程。

### 7. 完成动态结果并校验

在 `/app/output/result.json` 中保留：

- `case_id`、原始 `output_contract` 及其声明的全部顶层字段；
- 诚实的 `status`：`completed`、`partial` 或 `blocked`；
- `sources`、`uncertainties`、`change_records`、`findings`；
- 案例动态要求的其他字段，例如 assessments、总结、建议或自定义审计字段。

每条 finding 必须含稳定 ID、六个 facet 之一、`issue_type`（`factual_error`/`insufficient_evidence`/`normative_issue`/`advisory`）、severity、明确判断、逐条建议，以及指向图谱 claim/evidence/source/assessment 的 `affected_ids`。`affected_ids` 必须能回链到稿件原文、来源证据或来源快照；只给 assessment 时，校验器会展开其 claim/source/evidence。审查后未发现问题时 `findings=[]` 是合法结果；不得为通过校验而制造问题。`coverage` 由六面审阅投影，`not_assessable` 进入 `unchecked_items` 并使结果为 `partial`。`issue_found` 必须有同 facet 的 finding，`no_issue_found` 不得同时存在该 facet 的 finding。

severity 按后果而非按数量分级：`critical` 用于伪造/错绑证据、撤稿或错版本被当作当前证据、以及直接改变主要结论的事实错误；`major` 用于关键主张仅部分支持、因果/外推越界、重要方法或不确定性缺失；`minor` 用于不改变结论的定位或元数据缺陷；`advisory` 用于可复现性与表达改进。每条建议必须能单独执行，并指向受影响 ID。

校验器会把 Agent 图谱中的 sources/assessments、数字审计、六面 coverage 与 finding backlinks 机械投影到结果并计算简单计数，但不会生成语义结论。可用 `--result-overrides` 合并 Agent 另存的审阅字段；`uncertainties` 和 `change_records` 会追加去重，其余字段按顶层替换。生成的 `report.md` 会逐条展示 finding、严重度、建议、稿件定位、精确原文、来源快照和 assessment 回链，并附 claim/evidence 索引。

```bash
python3 -B /skills/weekly-skill/scripts/validate_graph.py --input /input --work /app/work --output /app/output
```

退出码 0 表示机械检查通过且六面均可审；1 表示图谱/结果校验失败或存在 `not_assessable` 覆盖面；2 表示输入无法装载。失败或部分完成仍生成可识别的 `report.md` 和 `qc.json`，不得包装成成功。`indeterminate` 和开放不确定性可以是已完成审阅的诚实结论，不要求强行改成其他状态。

### 8. 最终质量门

结束前必须逐项确认，并把未解决项写入 `unchecked_items` 或开放 uncertainty：

1. `case.json` 声明的来源全部在图谱中；每个引文标签唯一解析，且每个被引来源都有 assessment。
2. 每条 finding 都能从 `affected_ids` 回到稿件定位、精确 evidence 或来源快照；报告中的 quote/locator 与图谱一致。
3. 每个数值判断都有 `evidence_id`；冲突或不可比状态没有伪装成 `supported`。
4. 六个 facet 的状态与 findings 一致；`not_assessable` 没有被删除或写成“无问题”。
5. 重新运行校验器后没有 fail；warning 已阅读并处理，开放不确定性仍保留。
6. `result.json` 保留全部动态 `output_contract` 字段，`report.md` 可由未参与审查的人按记录复核。

## 合成示例

`examples/synthetic/` 全部显式标为 SYNTHETIC，不对应真实文献。示例包含 supported、动物到人类因果越界的 partially_supported，以及来源版本待复核导致 indeterminate 的记录。

```bash
bash examples/run_synthetic.sh /path/to/final-output
```

脚本从 Skill 相对路径定位脚本和输入，可用第二个可选参数指定中间目录。详细字段和逻辑见：

- `references/graph-schema.md`
- `references/review-protocol.md`
