# Downstream report contract

`result.json` 的原契约字段必须全部出现。`output_contract[field]={status,value,reason,artifact}`；顶层同名字段是对应 value。未映射字段为 null/unknown。

覆盖分成两层：

1. **Record coverage**：上游记录声明的来源并集。
2. **Query coverage**：输入 query ledger 实际声明的数据库并集。

两者都需与 `required_sources` 比较。记录覆盖不能证明查询发生过；查询发生过也不能证明记录已正确合并。

provenance 检查是联合检查，不是“文件存在即通过”：输入根边界、文件 SHA-256、JSON Pointer、target type 与 DOI/title/expected_value 均需一致。Pointer 转义与数组索引按 JSON Pointer 规范校验；`expected_value` 同时比较 JSON 类型和值，避免 `true` 与 `1` 误判相等。重复 record key 或 evidence ID 记为 QC error，防止 annotation 歧义和重复 HTML 深链。
