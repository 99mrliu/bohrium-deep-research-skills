# 发布事务与查询回归规则

本文件规定过程语义；字段结构另见 `graph.schema.json`。所有示例均为 SYNTHETIC / 合成示例，不是正式答案。

## 1. 两阶段事务

### 基线

首篇 primary 是唯一基线来源。基线节点/边 ID 是公共契约：发布时不得重编号、删除或用新对象替换。合并目标可以追加 aliases、evidence、source_attributes 和 merge_history，但其来源特定属性不得被次篇覆盖。未涉及合并的基线对象保持原内容。

### 增量

次篇 secondary 先形成有独立局部 ID 的 incoming 图，再映射到发布图。不得依据同名预先复用基线 ID。每条 incoming 边仍携带自己的方向、条件、断言和证据；即使关系类型相同，也不把两篇的边压成一个“平均”或统一数值结论。

### 节点处置

| action | 映射与发布行为 | 必须记录 |
|---|---|---|
| `add` | 分配新稳定 ID，发布节点 | incoming_node_id、理由 |
| `merge` | 只映射到显式 baseline target_id | 目标、身份理由、覆盖两篇身份的精确证据 |
| `keep_distinct` | 分配新稳定 ID，保留同名不同对象 | 不合并理由；同名时必须有 `comparison_node_id` 和双来源精确证据 |
| `defer` | 不发布节点，不建立映射；发布保持 partial | 未决原因；关联边自动延期 |

每个 incoming 节点恰好一个有效决策。缺决策、重复决策、未知节点、未知动作、无效 merge 都使发布失败。所有非 defer 决策都必须有非空精确证据；merge 证据至少应分别命中目标和 incoming 节点的来源集合。若首篇存在与 incoming 规范化标签相同的节点，`keep_distinct` 必须用 `comparison_node_id` 明确指向其中一个基线节点，并以双来源精确证据说明为何不合并；标签相同本身既不构成 merge 证据，也不构成省略比较对象的理由。

引擎还检查 `sample_id`、`specimen_id`、`physical_sample(_id)`、`model_instance(_id)`、`dataset_instance_id`、`condition_id`。双方已有非空值冲突时拒绝 merge。此检查只是护栏，不证明未冲突的对象就是同一对象。

merge 只执行集合式追加和去重：

- aliases：加入 incoming label/aliases；
- evidence：保留双方精确 locator/quote；
- source_attributes：以来源记录追加，不按键覆盖；
- incoming 顶层 attributes：转成带来源记录隔离保存，baseline attributes 不被覆盖。

### 新 ID

`add` 和 `keep_distinct` 使用：

`N_ + uppercase(first16hex(SHA256("graph-release-gate\\0" + action + "\\0" + incoming_node_id)))`

新边使用相同命名空间，action 为 `edge` 且输入 incoming edge id。若与任何基线/已分配节点或边 ID 冲突，逐步增加摘要长度。相同输入和事务重复执行得到相同 ID，不依赖时间、随机数或目录顺序。

### 边与冲突

- 两端均成功映射才发布 incoming 边；任一端 defer/merge 拒绝，则边延期并写 change_log，不产生 dangling edge。
- 每条发布的 incoming 边获得新 ID，baseline 边不覆盖。
- 显式冲突：incoming edge 的 `conflicts_with` 可列 baseline edge id 或 incoming edge id；`conflict_rationale` 说明差异。
- 自动护栏：映射后的 `[source,type,target,conditions]` 相同但 `assertion` 不同，也登记冲突。条件不同的显式冲突仍允许，因为 Agent 可识别来源结论张力；条件文本不会被删除。
- conflict record 包含两个 surviving edge id、`coexisting_unresolved` 状态、理由和双方证据。两个边必须同时存在；引擎不择一、不改值、不静默覆盖。

change_log 对 merge/add/keep_distinct/defer/reject_merge/add_edge/defer_edge/record_conflict 逐条记录 before、after、rationale、evidence。拒绝操作的 after 可以表达未发布状态，不得伪造成功。

### 逐对象证据覆盖

引擎分别审计 baseline、incoming 和 release 的每个节点/边，输出 `evidence_coverage`：期望来源、实际来源、缺失来源、证据数量、locator 列表和是否通过。merge 后的 canonical 节点必须保留基线和次篇双方证据；新增节点/边必须保留其 incoming 来源证据。该报告同时写入 `quality_gates.json` 和 `release_report.md`，避免只验证“某处有证据”而看不到每个对象的覆盖情况。

## 2. 查询语义

所有查询均对 baseline 和 release 各实际执行一次，返回完整结果子图和从选中节点/边收集的证据。

- `find`：`match` 支持 `id`、`type`、`label`（大小写不敏感等值）、`label_contains`（label/aliases 大小写不敏感包含）、`alias`；多个谓词取交集。
- `neighbors`：`node_id` 或 `incoming_node_id`；`direction=in/out/both`，`depth=1..8`。返回起点、范围内经过的边及端点。
- `path`：`start_id/end_id`，新增端点可用 `incoming_start_id/incoming_end_id`；`direction=out/both`，`max_depth=1..10`。返回所有限深简单路径的并集，不暗示未选路径不存在。
- `evidence`：`node_id`、`incoming_node_id` 或 `edge_id`。节点返回节点证据；边同时返回两端节点和边证据。

零结果不是异常吞没：结果含 `zero_result_explanation`，用于区分未命中谓词、端点缺失、方向/深度内无路径等。新节点 incoming 引用在 baseline 不存在是预期零结果；release 仍为空时需由 Agent 检查查询意图，不能伪造证据。

## 3. 回归判定

对查询 Q：

- `before` 和 `after` 分别记录 node/edge/evidence 数量；
- `result_ids` 分别列出前后节点/边 ID，`diff` 列出新增/删除 ID 和新增证据数量；
- `readable_summary` 给出一行可读回归摘要；`release_report.md` 逐查询展示 ID、差异、零结果原因和 release 侧精确引文；
- `preserved = before_node_ids ⊆ after_node_ids AND before_edge_ids ⊆ after_edge_ids`；
- 新节点查询允许 before=0，但其解释和 `new_node_zero_baseline_allowed` 必须明确；
- 至少三个不同 ID 的实际查询、至少一个 `regression: true`；任何查询执行错误或 preserved=false 都阻断发布；
- 至少三个 release 查询必须返回非空子图和证据记录，三个“可执行但全空”的查询不再算合格回归。

集合保留不是“结果完全不变”：发布可以增加节点、边和证据，但不能让旧查询命中的基线 ID 消失。语义是否仍符合原问题由 Agent 结合返回子图、方向、条件和证据目检。

## 4. 发布门和退出

契约字段、双来源分离、证据精确、逐对象证据覆盖、跨篇决策证据、图结构/无悬空、全处置、稳定 ID、实际查询、至少三个带证据查询、查询回归可读性、冲突未丢、回归保留、无延期和无运行错误全部通过才 complete/0。任何 defer 都表示显式未决，不能标 complete。额外业务契约字段由 `decisions.json` 顶层 `result_overrides` 填入，运行保护字段不可覆盖。任何失败均保留 release_graph、change_log、query_results、quality_gates、release_report、result，状态 partial、退出 2。失败产物用于人工接管，不表示可发布。
