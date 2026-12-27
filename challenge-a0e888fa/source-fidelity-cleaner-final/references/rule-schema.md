# 规则文件契约（方案 A）

`rules.json` 是 Agent 从正式数据字典和 cleaning workorder 逐项转录的执行计划，不是自由推断的配置。所有数值因子和 QC 界限使用 JSON 字符串，避免 JSON 浮点先入为主。

```json
{
  "case_id": "与 case.json 相同",
  "input_sha256": "可选，原始字节哈希",
  "encoding": "auto",
  "allow_legacy_decode": false,
  "delimiter": ",",
  "decimal_precision": 50,
  "columns": {
    "sample_id": {"kind": "text", "normalize": ["strip", "nfkc"]},
    "value": {
      "kind": "decimal",
      "unit_column": "unit",
      "target_unit": "mg/L",
      "data_type": "number", "unit_required": true,
      "unit_missing_tokens": ["NA", "-999"],
      "quantity_kind": "absolute",
      "missing_tokens": {"NA": "not_reported", "-999": "instrument_sentinel"},
      "blank_missing": true,
      "lod_prefixes": ["<"],
      "thousands_separators": [","],
      "conversions": {
        "mg/L": {"scale": "1", "offset": "0"},
        "ug/L": {"scale": "0.001", "offset": "0"}
      },
      "qc": {"min": "0", "max": "100"}
    },
    "temperature": {
      "kind": "decimal", "unit_column": "temperature_unit",
      "target_unit": "K", "quantity_kind": "absolute",
      "conversions": {"degC": {"scale": "1", "offset": "273.15"}, "K": {"scale": "1", "offset": "0"}}
    },
    "temperature_error": {
      "kind": "decimal", "unit_column": "temperature_unit",
      "target_unit": "K", "quantity_kind": "pm",
      "conversions": {"degC": {"scale": "1", "offset": "273.15"}, "K": {"scale": "1", "offset": "0"}}
    }
  },
  "dedupe": {
    "key": ["sample_id"],
    "compare": ["sample_id", "value", "unit"],
    "compare_normalized": false,
    "near_duplicates": [{"column": "value", "absolute_tolerance": "0.0001", "relative_tolerance": "0"}]
  }
}
```

## 字段语义

- `kind` 只支持 `text` 与 `decimal`；未列出的源列仍原样保留。
- `data_type` 对 decimal 字段可为 `number`（默认）或 `integer`；非整数进入 review，不强制截断。文本字段只接受 `text/string`。
- `decimal_precision` 默认 50，最低也是 50；换算出现不指示舍入即 review，不能通过该配置关闭精度保护。
- `unit_normalize` 默认 `["strip","nfkc"]`；`unit_missing_tokens` 和空单位永远不能当观测零。`unit_required:false` 仅用于正式规则明确允许无单位文本，不代表数值零可绕过单位审核。
- `normalize` 的允许值为 `nfkc`、`strip`、`collapse_whitespace`、`casefold`，按数组顺序执行，结果写入 `<列>__normalized`。
- `missing_tokens` 是**该字段自己的**精确 token→原因 map；不同字段可以有不同的哨兵。`0` 不在其中时就是观测零。
- `quantity_kind`: `absolute`（默认）、`interval` 或 `pm`。对 interval/pm 只应用 scale，offset 会被记录为未应用；区间端点仍是 absolute。原始 `a±b` 解析为中心和 pm，`a..b`、`a–b`、`a—b` 解析为端点。
- `conversions` 的键必须等于规范化后的 unit 列值；值为 `{scale, offset}` 或 scale 字符串。目标单位相同可使用恒等规则。没有规则就不是可换算单位。
- `qc.min/max` 是转换后的 inclusive 界限；越界只写 `below_min`/`above_max`，不删除或盖帽。
- `dedupe.compare` 默认为所有源列；`compare_normalized` 只有在工单明确允许用派生值/目标单位比较时才设为 true。缺主键的记录全部保留并 review。`near_duplicates` 只许用于列明的数值列和显式容差，其他列仍须完全一致。冲突组所有记录保留；`dedupe_report.json` 记录每组决策依据。
- 可显式设置 `decimal_separator: ","`，否则逗号仅按 `thousands_separators` 处理；不规范分组不会猜测。

## 结果契约映射

`result.json` 总是保留 contract 原对象和全部声明字段。常见字段名映射到实际产物：`cleaned/table/data`→`cleaned.csv`，`quality`→质量对象，`report`→Markdown 报告，`ledger/audit`→单元台账，`chart`→图表规格，`analysis/statistic/assumption`→分析准备度。无法识别的字段为 null 并触发 partial；这不是用占位文本冒充答案。
