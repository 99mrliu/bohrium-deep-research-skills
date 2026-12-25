# 操作工单与断言契约（方案 B）

`operations.json` 是由 Agent 根据正式材料编写的有序操作数组的包装对象。操作顺序就是执行顺序；`deduplicate` 必须最后。所有 scale/offset/min/max 都用 JSON 字符串。

```json
{
  "case_id": "与 case.json 相同",
  "input_sha256": "可选原始字节 SHA-256",
  "encoding": "auto",
  "delimiter": ",",
  "operations": [
    {"id": "id-text", "action": "normalize_text", "column": "sample_id", "using": ["trim", "nfkc"]},
    {"id": "value-missing", "action": "classify_missing", "column": "value", "tokens": {"NA": "not_reported", "-999": "instrument_sentinel"}, "blank": true},
    {"id": "value-unit", "action": "convert_units", "column": "value", "unit_column": "unit", "target_unit": "mg/L", "unit_missing_tokens": ["NA", "-999"], "conversions": {"mg/L": {"scale": "1", "offset": "0"}, "ug/L": {"scale": "0.001", "offset": "0"}}, "lod_prefix": "<"},
    {"id": "value-qc", "action": "flag_range", "column": "value", "min": "0", "max": "1000"},
    {"id": "key-dedupe", "action": "deduplicate", "key": ["sample_id"], "compare": ["sample_id", "value", "unit"], "normalize": ["trim", "nfkc", "casefold"]}
  ]
}
```

## 支持的动作

| action | 必要键 | 产生/检查 |
|---|---|---|
| `normalize_text` | `column`, `using` | `qc__列__normalized`；允许 trim/strip、nfkc、casefold、collapse_space |
| `classify_missing` | `column`, `tokens` | `qc__列__missing_reason`；可 `blank:true`、`strip:false` |
| `convert_units` | `column`, `target_unit`, `conversions` | `qc__列__value/unit/scale/offset/status`；可 `unit_column`、`unit_missing_tokens`、`lod_prefix`、`quantity_kind`、`thousands`、`decimal_comma` |
| `flag_range` | `column` | `qc__列__flags`；min/max 为转换后的 inclusive 界限 |
| `deduplicate` | `key` | 顺序无关组 ID、精确重复归档、冲突组 quarantine |

`convert_units` 接受 `a±b`、`a..b`、`a–b`、`a—b`。中心与区间端点是绝对量；pm 和 `quantity_kind=interval/pm` 只乘 scale。若单位转换含 offset，pm 也绝不加 offset。未知单位、缺失单位、非法数字和 stale `expected_raw` 进入 review，不填估计值。

## 独立断言覆盖

`audit_assertions.py` 为每个操作生成命名断言，并额外检查：case_id、contract 全字段、原始列不变、行守恒、quarantine 子集、精确重复/冲突成员、质量报告分母、产物哈希和状态诚实。断言的 expected 来自原始表与 operations，observed 来自实际 CSV，不来自 observations 的 after 字段。

`quality.json` 的 missing/QC 计数分母为所有原始行（candidate + excluded），quarantine 不另加；`review_count` 必须等于 review queue 长度。契约中无法映射的字段在 result 中为 null 并导致 partial。
