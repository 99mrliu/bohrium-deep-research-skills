# 方法与审计不变量

## 1. 证据图分层

图中有四类身份/证据稳定节点：source（本地原始文件）、query/request（上下文）、observation（响应中的一条记录）、record（身份合并结果）。字段值不是脱离来源的字符串，而是 observation 上的 evidence edge。`reference_graph.json` 另有 record 与 unresolved reference target 节点，有向边只表示来源中的 reference assertion。

每条 evidence edge 包含：

- `source_path` 和原始文件 `sha256`；
- `source_id`、adapter、query_id、query 与 request_context；
- `record_pointer`、`field_pointer` 和 pointer 语法；
- `raw_value` 与 `normalized_value`；
- snapshot_at（只有输入提供才保留）。

JSON/JSONL 使用 RFC 6901 风格 pointer，根单 record 是空字符串。若 `wrapper.response` 是 JSON 字符串，record/field pointer 针对解析后的 response 根，原始 `wrapper_pointer` 单独保存；原始文件哈希仍覆盖完整 wrapper。HTML 没有 JSON 树，因此使用 `HTML-meta locator (not JSON Pointer)` 的明确标记，并区分 `@name` 与 `@property`。input root 内路径和 artifact 引用默认相对保存，root 外运行时输入则明确标为外部路径。

SHA-256 只证明后续复核针对相同本地字节；没有签名、证书或响应头证据时，不把它描述成上游服务器真实性的密码学证明。adapter 名称可以由清单声明或结构推断，结构成功解析会单独记录。

## 2. 身份候选与禁止事项

DOI 经过去除 `doi:` / DOI URL 前缀、NFKC 之外的稳定小写和尾标点处理，并检查基本 DOI 形态；PMID 只接受数字形态。无效值保留在 adapter warnings，不参与精确键。

候选证据：

1. DOI 或 PMID 精确交集；
2. Unicode NFKC、casefold、标点/空白归一后的标题 SequenceMatcher 相似度；
3. 逐作者 family + given/initial/name variants 对齐后的匹配覆盖率；给定 structured given/family 时 canonical `full_name` 统一生成，原始 fullName 另存 `raw_full_name`，不把全部别名汇入集合作 Jaccard；
4. 各语义日期的年份交集或最小年份差。

高置信模糊候选至少需要标题相似度 0.94、年份不冲突、作者信息不冲突，并有年份或作者支撑。阈值不是“真实概率”，所有分量都输出供复核。

以下情形绝不自动合并：

- 两边都有 DOI 或 PMID 且同种标识符集合不相交，即使另一标识符相同或标题完全相同；
- preprint/journal 明确相异，或一条 observation 自身版本提示为 ambiguous；
- 模糊证据低于阈值；
- 合并两个已有簇时，任一跨簇观察对没有独立的精确/高置信模糊支持，或存在冲突。这就是 complete-link 检查，用于阻断 A–B、B–C 高相似却 A–C 不成立的传递链。

open review 表示身份工作未完成，最终状态为 partial；不是把两条记录强行合成后再附一条警告。

## 3. 字段合并不是事实投票

每个 canonical field 按规范化值分组为 alternatives，保留每一个 raw value、origin、observation 和 source。`selected_value` 的排序只由支持观察数、adapter 展示优先级、内容完整性与稳定 JSON 序列化决定，目的是可重复显示，不表示“多数即真”或已裁决事实。

格式差异和实质字段冲突都进入 conflicts；开放身份/版本问题进入 review queue。DOI/PMID 冲突的记录不会进入同一 record，因此不会靠字段优先级被抹平。

日期按 `published_print`、`published_online`、`issued`、`first_publication`、`record_created`、`record_indexed` 等语义分别保存。年、月、日保留 precision；不能解析的日期进入 warning，不自动换年。

citation count 是某来源在某快照的观察。输出只有 `citation_counts[]`，`citation_aggregation=null`，没有跨源 sum/max/latest 的伪统一值。

撤稿仅根据显式断言生成 `retracted` 或 `not_retracted_reported`。没有断言时 `retraction_status=unknown`，不是 `false`。冲突断言会保留并进入 review。

Reference assertions 来自 Crossref `work.reference`、EuropePMC `referenceList.reference/references` 和 publisher `citation_reference`，observation 中保存 raw value、target identifiers 和原始 origin pointer。record 合并时 assertions 纳入 `content_hash`。有向图从 assertion 所在 record 出发：明确 DOI/PMID/PMCID 唯一匹配已知 record 时链接其节点及 content hash；无匹配或匹配歧义时建立 unresolved 节点并保留原因。所有边的 `citation_status=unverified_source_assertion`，不按标题猜 target，也不把 snapshot assertion 推断为真实引用状态。

## 4. 覆盖与 source-only 的边界

coverage 的分母是本地 observations 或 merged records，只回答“该快照中字段是否存在”。source-only 的分母是所给 source_id 集合，只回答“此身份簇是否仅有一个来源”。两者都不能推出数据库收录率、召回率、全球唯一性、全球新颖性或最新发表。

## 5. 增量与确定性

record 的 content hash 是合并记录（不含 content_hash 自身，包含 reference assertions）的 canonical JSON SHA-256。source 的增量 hash 是原始文件 SHA-256。observation ID 由 source、adapter 和稳定 record pointer 生成，不把 source content hash 混入 ID；state 另存 `observation_aliases` 与 `identifier_aliases`，让 record ID 与“首选 DOI/PMID”解耦。同一观察后续补 DOI 时继承历史 record ID，并因内容改变报告 changed，而不是 added + not observed。

- 新 record_id：added；
- 同 record_id、hash 改变：changed；
- 同 record_id、hash 相同：unchanged；
- 历史 record/source 本次未出现：分别在 records/sources 的 `not_observed_in_current_input` 中列出，只保留旧快照，不写 deleted。

无时间戳、随机数或运行次数进入结果，所以第二次及后续相同输入可重复。若改变原始字节、路径或 query context，字段 provenance 和 hash 可能合理改变。

## 6. 规模和降级

至多 1200 条 observations 使用 all-pairs；更大输入采用 DOI/PMID、标题 token 和 year/title-prefix blocking。token block 超过 500 时不做穷举，设置 `candidate_blocking_limit` 并 partial。这个限制防止常见词造成二次方爆炸，但也意味着该稠密 block 的模糊候选可能不完整。

JSONL 单行损坏仍处理其他行；文件完全 malformed 或未知 adapter 会记录错误并继续其他 source。内部异常尽力保留最近 partial；无法写 result 契约才返回 3。
