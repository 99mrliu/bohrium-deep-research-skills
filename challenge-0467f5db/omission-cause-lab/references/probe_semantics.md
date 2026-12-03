# Probe semantics and evidence rules

本文件定义 `counterfactual_audit.py` 的可复核语义。所有探针均为离线材料探针，不是实时数据库查询。

## 1. 三层事实状态

- **observed**：输入中可直接定位的事实，例如出版日期为 2018、查询窗口从 2020 开始、`total_results=25`、`returned_count=1`、本地快照中存在某 DOI。
- **inferred**：由 observed 事实支持的反事实解释，例如“若移除该时间窗，本地记录可匹配”或“该有界快照未出现目标”。推断不能改写成远程世界的确定事实。
- **unknown**：材料缺失、精度不足、身份未协调或语法无法安全求值。unknown 是有效审计结论，不是需要被填满的空白。

每条 attribution 必须包含 `query_id/source/field/window/query_string/evidence/probe`。evidence 中的 locator 回到 `source_file + json_path`，CSV 再加 row locator。

## 2. 反事实顺序与多标签

对一条 omission 的每个 baseline query 分别运行全部可用检查，再按以下顺序选该查询的 primary：

1. `record_identity_anomaly`
2. `source_absent`
3. `time_window`
4. `field_scope`
5. `terminology`
6. `result_truncation`
7. `unknown`

有独立证据的标签可以共存。例如，来源在有界快照中缺失与时间窗外可以同时成立；primary 只表示透明优先级，不删除其他标签。 omission 级 primary 是其查询级非 unknown 标签中优先级最高者；只有全部查询都无支持原因时才是 unknown。

### 2.1 Record identity anomaly

反事实问题是：**若严格标识一致，这条相似返回是否本来可以成为命中？**

- DOI 去掉 `doi:`、`https://doi.org/`、`http://dx.doi.org/` 等前缀，URL decode、转小写并去末尾句读；随后仍须符合 `10.<4-9 digits>/<non-space>`。
- PMID 仅接受数字；PMCID 仅接受 `PMC<digits>`；arXiv 忽略版本尾号；显式 `reference_id` 是输入内部的严格链接。
- 非法标识符是 observed anomaly。
- 题名相似度至少 0.92、年份相同、至少一个作者姓相同，但没有共享严格标识符时，只产生 inferred identity anomaly 和 `identity_review_required=true`。它不是 hit，不能提高 baseline 或 after coverage。
- 多个 constituent 共享强标识但具有不同的非空规范化标题时，可在同一 canonical ref 下保留合并结构，但必须写 `identity_conflicts`、各标题与全部 constituent locators。baseline covered 不接收该 ref，`strict_ref_for_snapshot` 同样排除它；精确标识符/标题探针候选仅保留 review，after 不增加覆盖，结果为 `partial/2`。

### 2.2 Source presence / source_absent

反事实问题是：**在该 query source 的组织方本地快照内，目标是否存在？**

- 有严格身份匹配：source presence 为 observed；排除该快照下的 `source_absent`。
- 该 source 有非空快照且目标无严格身份匹配：允许 `source_absent`，但 strength 必须是 inferred，并注明 bounded snapshot。样本 locator 用于复核快照范围。
- 无该 source 快照、来源名无法对齐或 query source 未指定：presence 为 unknown，不生成 `source_absent`。
- 不把本地负证据外推为 Crossref、EuropePMC、publisher 或任何远程服务的完整未收录结论。

### 2.3 Time window

反事实问题是：**仅移除时间限制，目标日期是否进入查询合格范围？**

支持结构化 `time_window/start/end`、`start_date/end_date`、year bounds，以及常见 `after:`、`before:`、`since:`、`until:`、`year:YYYY`、`year:[YYYY TO YYYY]` 等语法。边界按 inclusive；year-only 窗口扩展到完整日历年。

- 完整日期直接与窗口比较。
- 只有出版年份时，只有整年明确在窗外才判 `time_window`；若窗口落在该年的中间且精度不足，则为 unknown。
- 日期与窗口均直接可定位时，窗外标签 strength 为 observed。
- 日期缺失不猜测，不用检索年份替代出版年。

### 2.4 Field scope

反事实问题是：**保持词项不变，把字段从显式范围扩到 title/abstract/keywords，本地目标是否匹配？**

- 结构化 `fields`/`field_scope` 和 `title:`、`abstract:`、`keywords:`（含 `ti/ab/kw`）均记录范围。
- 每个词项或引号短语分别生成 title、abstract、keywords 探针，记录 `matched_scoped_fields` 与 `matched_outside_fields`。
- 只有本地来源存在、时间合格、显式范围未满足且范围外字段有匹配时，才支持 `field_scope`。
- 这表示字段策略解释有证据，不表示论文因此被自动纳入。

### 2.5 Terminology

反事实问题是：**在来源存在且时间合格的记录文本中，查询术语是否完全没有出现？**

- 对 title、abstract、keywords 做大小写折叠和空白/标点归一的词项或短语探针。
- 所有查询词项/短语在本地记录的可用文本中都不出现时，支持 inferred `terminology`；证据另列 `available_text_fields` 与 `missing_text_fields`，缺失元数据不得被描述成已阅读全文。三个字段都没有可用文本时保持 unknown。
- 只部分不匹配时保持谨慎；复杂嵌套、NOT、混合 AND/OR 不由简化解析器猜测。
- 记录文本缺失或本地记录不存在时，不得由“没返回”推断术语不相关。

### 2.6 Result truncation

反事实问题是：**目标满足已知来源、日期和词项条件，但是否落在已返回切片之外？**

必须同时具有：

1. query 直接报告 `total_results > returned_count`；
2. 本地快照有目标严格身份记录；
3. 目标时间合格；
4. 目标满足可安全解析的词项与字段约束；
5. 目标不在 baseline hits 中。

满足时为 inferred `result_truncation`，并保存 counts、local record ID、词项探针和 locator。只有总数大于返回数而缺少本地合格记录时，不提升此标签。

### 2.7 Unknown

若没有可支持标签，写 `unknown` 及缺失环节。不能用“数据库覆盖不足”“关键词不好”等无证据短语替代具体查询证据。

## 3. 修复探针执行语义

### exact_identifier

`scope.fields=["identifier"]`，窗口移除，在所有提供的本地快照中寻找相同规范标识符。候选必须与此前 omission 的 canonical reference 严格对齐，才 accepted。

### exact_title

对本地 title 做规范化精确匹配。匹配只是候选定位：仍需 DOI/PMID/PMCID/arXiv/reference_id 与目标严格协调。仅标题相同而身份不符或未决时 rejected，并进入人工复核。

### expanded_fields

保持 primary query 的词项，把范围改为 title/abstract/keywords；只在目标本地记录真实满足词项条件时 accepted。复杂布尔语义不执行猜测性验收。

### expanded_time_window

保持可安全解析的原字段与词项，移除窗口；只在目标本地记录真实满足剩余条件时 accepted。探针字符串会明确记录 `[window removed for local probe]`。

## 4. accepted、rejected、falsified、inconclusive

- `accepted=true`：有真实 `matched_local_record_ids`，目标是 baseline miss，严格身份协调成功，且满足该探针声明的字段/窗口规则。
- `rejected=true`：没有满足验收规则的匹配。`reason` 区分身份未决、目标本地缺失和字段/词项不匹配。
- `falsified=true`：目标确实存在于本地材料，但该定向探针未按预测匹配，或精确标题候选无法协调身份。这是对具体探针预测的反证，不是对远程世界的结论。
- `inconclusive=true`：目标不在任何提供的本地快照中，无法区分探针无效和材料不足；不列为 falsified。

每个 trial 都有 `validation_scope=organizer_local_snapshot` 和 `live_remote_retrieval=false`。材料没有快照时不能出现 accepted 本地修复。

## 5. Before / after / residual

- before：baseline 严格身份命中数 / 显式 canonical reference 数。
- after：baseline 命中 reference IDs 与 accepted 修复的此前遗漏 reference IDs 的**并集** / 同一分母。
- 一个目标被多个探针接受时保留所有 trial，但只给该 reference 一次覆盖信用；`accepted_new=false` 标出重复。
- residual：after 后仍未被本地验收修复的 reference IDs。
- `attribution_coverage`：至少一个查询具有非 unknown 证据支持标签的 omissions 数 / baseline omissions 总数。它不表示原因已被远程证实。

## 6. 人工复核边界

只有新增可定位材料才能改变证据等级。审查者可否决过强推断、保留多标签或把冲突留在 uncertainty；不可在缺乏严格身份时把相似候选变成命中，也不可把 inconclusive probe 写成修复成功。PDF 与 task.md/txt 的 hash 登记只是输入来源追溯；`parse_status=not_parsed` 的 PDF 必须披露“未读取 PDF 全文”，不能充当远程或全文证据。
