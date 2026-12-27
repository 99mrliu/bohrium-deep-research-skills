# 规则文件契约（方案 A，r2）

`rules.json` 是 Agent 从正式数据字典和 cleaning workorder 逐项转录的执行计划，不是自由推断的配置。所有数值因子、QC 界限和容差使用 JSON 字符串，避免 JSON 浮点先入为主。未知键、类型不符或缺列会在清洗前直接失败（2），不会静默忽略。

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
      "unit_normalize": ["strip", "nfkc"],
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
    "temperature_range": {
      "kind": "decimal", "unit_column": "temperature_unit",
      "target_unit": "K", "quantity_kind": "interval",
      "conversions": {"degC": {"scale": "1", "offset": "273.15"}, "K": {"scale": "1", "offset": "0"}}
    },
    "temperature_difference": {
      "kind": "decimal", "unit_column": "temperature_unit",
      "target_unit": "K", "quantity_kind": "difference",
      "conversions": {"degC": {"scale": "1", "offset": "273.15"}, "K": {"scale": "1", "offset": "0"}}
    }
  },
  "dedupe": {
    "key": ["sample_id"],
    "compare": ["sample_id", "value", "unit"],
    "compare_normalized": false,
    "near_duplicates": [{"column": "value", "absolute_tolerance": "0.0001", "relative_tolerance": "0"}],
    "notes": "可选注释，原样写入 run_manifest.rule_annotations"
  }
}
```

## 顶层键

- `case_id`（可选校验）、`input_sha256`（可选校验）、`encoding`（默认 `auto`；也可显式 `utf-8-sig`、`utf-16`、`gb18030`、`cp1252` 等 Python 严格解码器名）、`allow_legacy_decode`（仅自动模式失败后尝试 gb18030/big5）、`delimiter`（默认自动探测；歧义时须显式声明）、`decimal_precision`（默认且最低 50）、`columns`、`dedupe`。
- 以下键按注释处理、不参与计算：`comment(s)`、`note(s)`、`description`、`evidence`、`source(s)`、`source_ref`、`rationale`、`reasoning`、`workorder_quote`、`quote`，以及任何 `_` 开头的键。其他未知键一律失败。
- 也可用 `inspect_case.py` 生成的 `/app/work/input_scan.json` 核对实际表头、编码候选、分隔符、列类型与缺失样例；侦察脚本只读 `/input`。

## 字段语义

- `kind` 只支持 `text` 与 `decimal`；未列出的源列仍原样保留，并在 `quality.unconfigured_columns` 中列出。
- `data_type` 对 decimal 字段可为 `number`（默认）、`integer` 或 `float`（均用 Decimal 解析）；`integer` 出现非整数值进入 review，不强制截断。文本字段只接受 `text/string`。
- `decimal_precision` 默认 50，最低也是 50；换算出现不指示舍入即 review，不能通过该配置关闭精度保护。
- `unit_column`（可选）必须指向实际存在的源列，否则结构失败。没有 `unit_column` 时可用 `unit` 或 `target_unit` 声明整列固定单位；空单位/`unit_missing_tokens` 永远不能当观测零。`unit_required:false` 仅用于正式规则明确允许无单位文本，不代表数值零可绕过单位审核。`unit_normalize` 默认 `["strip","nfkc"]`，在查 `conversions` 和 `unit_missing_tokens` 前执行。
- `normalize` 的允许值为 `nfkc`、`strip`、`collapse_whitespace`、`casefold`，按数组顺序执行，结果写入 `<列>__normalized`。
- `missing_tokens` 是**该字段自己的**精确 token→原因 map（默认在 `strip` 之后匹配）；不同字段可以有不同的哨兵。`0` 不在其中时就是观测零。`blank_missing:true` 把空串归为 `missing:blank`。
- `lod_prefixes`：如 `<`。`<0.25` 标记 `below_lod`，转换后的限值存 `<列>__lod_limit`，`<列>__value` 留空；`<LOD` 等符号限值标记 `below_lod` 并把 `LOD` 字面存在 `__lod_limit`，不做数值估计。空限值或看似数值但解析失败的限值进入 review。LOD 的限值按绝对量做仿射换算；LOD 不应用 QC 界限。
- `quantity_kind`: `absolute`（默认）、`interval`、`pm`、`difference`（别名 `delta`）。`absolute` 的中心值和 `interval` 的区间端点是对量值，应用 `value*scale+offset`；`pm` 字段整列表示不确定度（即使只有裸标量）只乘 scale；`difference/delta` 的宽度只乘 scale；`a±b` 中的 pm 分量也只乘 scale。offset 不应用时记录 `offset_ignored_for_interval_or_pm`。`20..30`、`20–30`、`20—30`、`20 to 30` 解析为端点，`a±b`/`a+/-b` 解析为中心和 pm。
- `conversions` 的键必须等于规范化后的 unit 列值；值为 `{scale, offset}` 或 scale 字符串。目标单位相同可使用恒等规则。没有规则就不是可换算单位。scale 必须有限且非零，offset 必须有限。
- `thousands_separators` 只对显式分组 token（如 `1,200`、`1,234.5e2`）生效；`decimal_separator` 可为 `"."` 或 `","`；同时出现未声明的分隔符不猜。
- `qc.min/max` 是转换后的 inclusive 界限；越界只写 `below_min`/`above_max`，不删除或盖帽。LOD 不套 QC。
- `dedupe.key` 若声明，其中列须存在；未声明或为空表示不做重复检测，所有行 `__duplicate_status=not_checked`，不会把所有行误当一个冲突组。声明的 key 列须存在；规范化默认 `["strip","nfkc","casefold"]`，可用 key 列的 `normalize` 覆盖。缺 key（任一 key 规范化后为空）的行全部保留并 review，不互相去重。
- `dedupe.compare` 默认为所有源列。`compare_normalized:false` 时仅比较原始字面；`true` 时比较派生值：数值按 Decimal 规范化（`1.000` 与 `1` 等价），作为 `unit_column` 的列按其服务字段的目标单位比较（即使该列本身配置为 text），缺失按 status/reason，LOD 按限值。`near_duplicates` 只许用于列明的数值列和显式非负容差：`max(abs,max(rel)*largest_abs)`；其他列仍须完全一致。冲突组所有记录保留；`dedupe_report.json` 记录每组决策依据、保留行与 payload SHA-256。
- 顶层 `notes`/`comment`/`evidence`/`source` 等注释和 `_` 开头键不参与计算，写入 manifest 的 `rule_annotations`，便于把规则逐条回链到 workorder。

## 行定位与输出

- `source_row` 是解码后 CSV 的 **1-based 记录序号（表头=1）**，不是清洗后的行号；完全空记录被跳过并计入 `quality.blank_records_skipped` 和 manifest，原始数据行顺序保持。`__source_row` 在 cleaned 与 archive 中非空唯一，quarantine 是 cleaned 的子集副本。
- `run_manifest.json` 记录输入路径/字节数/SHA-256/前 16 字节、case/rules/脚本哈希、编码与换行证据、表头记录序号、未配置列、规则注释、Decimal 精度和 `skill_revision`。
- `result.json` 总是保留 contract 原对象和全部声明字段，并附加 `summary`、`provenance`、`sources`、`uncertainties`、`changes`、`quality_summary`、`analysis_readiness`、`artifacts`、`output_files`、`run`、`scripts`。失败结果含 `status=failed`、`stage`、`error_type`、`errors`。
- 常见字段名映射：`cleaned/table/data`→`cleaned.csv`；`quality/missing/anomaly/QC report`→质量对象；`report`→Markdown 报告；`ledger/audit/trace`→`cell_ledger.jsonl`；`dedupe/duplicate`→`dedupe_report.json`；`chart/figure`→chart spec；`analysis/statistic/assumption/readiness`→分析准备度；`summary/conclusion/findings`→摘要对象；`code/script`→脚本名。无法识别的字段为 null 并触发 partial；这不是用占位文本冒充答案。

## 预检工具

`check_rules.py --case ... --table ... --rules ... --work ...` 先校验键/类型/列，再在 `--work/preflight` 内真实预跑并返回 `preview_status`、`predicted_reviews`、`quality_counts`、字段计数，以及静态覆盖检查：`unconfigured_columns`、每字段 `units_seen`、`unmapped_or_missing_units`、`unlisted_nonnumeric_tokens`、`configured_missing_tokens_not_seen` 和主键重复/缺失概况。预检不写最终输出，最终仍须按 SKILL 步骤运行 cleaner 到 `/app/output` 并执行 verifier。
