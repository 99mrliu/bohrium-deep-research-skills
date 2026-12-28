# Result contract

`result.json` 始终包含 `case_id`、`status`、`contract_status`、`sources`、`uncertainty`、`change_log`、`output_contract`。原契约字段同时出现在顶层；`output_contract[field]` 是 `{status,value,reason,artifact}`。

证据数组保存在独立 JSON 文件中，契约解析值指向这些产物。未知字段为 null + unknown + 原因，不能伪装为空数组或完成。

`source_only` 表示只在所给快照的一个来源中出现，不表示全球仅该库收录。引用计数、实时覆盖、最新发表与真实引用状态均不在本 Skill 的能力范围内。
