# 输入与发布契约

## Input

顶层必需字段为 `schema_version: "1.0"`、`case_id`、`operation`、`output_contract`。`operation` 是 C01/C02/C03。`output_contract` 是非空对象：键是要在 result 中出现的字段，值可写给调用者的说明。

- C01：`old_table` 为非空术语数组，`change_requests` 可表达审核维护要求。
- C02：`raw_materials` 为非空数组，每项有 `material_id`、`source_hint`、`actual_read_scope`、`text`。
- C03：`old_table` 提供旧版，`change_requests` 为非空数组。

请求格式：`request_id`、`operation`、`target_id`、`instruction`。请求 ID 是覆盖矩阵的连接键，不可在计划中遗漏或重复。

## Source 与 Evidence

Source 必需字段：`source_id`、`title`、`authors`、`year`、`doi`、`url`、`publication`、`accessed_on`、`record_type`、`synthetic`。真实来源至少存在 DOI 或 URL。DOI 比较前会去 `https://doi.org/` 前缀、转小写，防止同论文不同入口重复计数。

Evidence 必需字段：`evidence_id`、`source_id`、`quote`、`locator`、`read_scope`。短引文为 10–400 字符，必须能在该 DOI 对应的实际阅读文本中逐字找到。`locator` 应具体至摘要句序或章节；`read_scope` 应说明实际读到摘要、片段还是全文，不得扩张。

## Pending

每项含 `pending_id`、`zh`、`en`、`reason`、`needed_evidence`、`related_request_id`。pending 可以为空；非空时发布为 warning/partial，这是诚实状态而非失败。pending 不得同时偷偷进入正式术语表。

## Changes 与 Merges

计划 change 字段：`request_id`、`action`、`target_id`、`status`、`destination_id`、`rationale`。

- `action`: add/update/merge/deprecate/pending。
- `status`: applied/pending/rejected。
- merge 且 applied 时，`destination_id` 必须存在，并存在相同 from/into 的 term merge。
- pending 状态必须有相同 `related_request_id` 的 pending 项。
- merge 记录：`kind`（source/term）、`from`、`into`、`reason`。

编译输出 `changes.json` 包括：原始请求处理 `request_changes`、逐术语逐字段 `field_diff`、合并去向 `merges`。字段 diff 覆盖 added/changed/removed/unchanged，并保存 before/after。

## Result 与 Manifest

编译器按输入 `output_contract` 动态投影 result，而非使用固定键清单覆盖输入。当前内置生产者可填：`case_id`、`status`、`release_status`、`release_id`、`terminology`、`pending`、`sources`、`evidence`、`changes`、`release_report`、`manifest`、`errors`、`warnings`。未知键保留为 null 并警告。

Manifest 记录 input/plan 的规范化 SHA-256、release ID、每个发布文件的 SHA-256 和字节数。release ID 是输入与计划内容摘要的前 20 位十六进制，加 `REL-` 前缀；不是时间戳，也不表示来源质量评分。
