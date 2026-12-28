# 增量身份与窗口判定规范

## 1. 时间与状态

窗口统一为 UTC 半开区间 $[start,end)$。只有来源入库或导入时间位于该区间，记录才参与本窗新增判定。日期粒度的值按该日 UTC 起点解析，并在原始证据中保留粒度；没有时区的日期时间不被静默解释为 UTC。

下一窗的 `start` 必须等于上一窗的 `end`。晚入库定义为 `published_at < start <= indexed_at < end`，其事件是对订阅的新发现，不是新发表。抓取时间、文件修改时间和本次运行时间不能替代来源入库时间。

只有所有声明来源均完成且待复核项得到处理后，才可推进生产水位。失败来源需要使用相同窗口重试；成功来源的幂等身份键避免重复提醒。

## 2. 身份归一化

- DOI：去 resolver/`doi:` 前缀，小写化，去末尾标点。
- arXiv：基号与 `vN` 分离，基号用于身份，版本用于变化判定。
- 来源 ID：以来源命名空间隔离，避免不同数据库的相同整数串互撞。
- 标题：NFKC、casefold、去非字母数字字符；必须再与首位归一化作者联合使用。
- 显式关系：保留 `relation/update-to` 原文，用于审查，不把关系目标当成当前记录自身 DOI。

簇 ID 优先取正式或已有 DOI，其次 arXiv 基号，最后取标题/定位散列。所有身份键和来源指针一并保留，因而可以审查合并是否过宽。

## 3. 判定优先级

1. 当前簇存在显式撤稿、撤回或更正标记：`retraction_or_correction`。
2. 基线簇存在预印本且当前存在非预印本：`preprint_to_published`。
3. 基线存在且当前/基线版本集合不同：`version_update`。
4. 基线存在且无上述变化：`duplicate_noise`，不提醒。
5. 基线可用且无身份匹配：`new_publication`。
6. 基线不可用：`first_seen_without_baseline`，不宣称真正新增。
7. 入库时间缺失或非法：`needs_review`。

窗外记录进入 `excluded`；同簇多条当前来源只形成一个工作事件，原始证据不丢失。字段冲突按字段保留全部不同值。

## 4. 提醒与回放

提醒 ID 对 `case_id/window/cluster/event/version` 的规范 JSON 做 SHA-256。文件生成是 `prepared_not_sent`，不等于外部投递成功。重复运行不得产生新 ID。

独立回放需要：订阅与窗口、原始输入及 SHA-256、上一快照、每条身份键、来源指针、事件与版本、排除原因、提醒 ID 和脚本算法版本。`result.json` 的 `replay` 与 `audit.json` 提供这些信息。审计文件是 `{"case_id", "window", "records": [...]}` JSON 容器，避免使用平台不支持的 `.jsonl` 扩展名。

标题/首位作者只是弱身份证据：若两个强身份组件各自含互不重叠的显式 DOI，弱链接不得把它们合并。预印本转正式版仍可在基线预印本无 DOI、当前正式版有 DOI 时成立。版本集合只比较窗内当前记录与基线；窗外高版本不得制造版本更新。显式撤稿和更正分别写入 `notice_subtype=retraction/correction`，前者为 `critical`，后者为 `high`。

## 5. 可验证的效率量

`source_records_current` 是原始当前记录数，`current_records_collapsed` 是因跨源身份簇而减少的重复审查单元，`notifications_prepared` 是本地提醒数。它们只描述本次输入，不能未经同条件对照解释为相对基础 Agent 的增益。
