# 输入、结论与输出合同

## observations.csv

必需表头：`series_id,x,y`。可选表头：`group_id,batch,channel,replicate_id,unit`。一行是一个 series 在一个 x 的观测；空单元格不填 0。`unit` 是 response/y 单位，x 单位应留在来源或结论定位说明中。`group_id` 决定曲线和特征的筛查范围；不能用 batch/channel 代替而没有真实实验依据。

## paired.csv

必需表头：`split,estimator,metric`。每 split 应恰好两行、两个 estimator，metric 为有限数。示例：

```csv
split,estimator,metric
s1,estimator_a,0.81
s1,estimator_b,0.75
```

## case.json 中的审计配置

`case_id` 与 `output_contract` 原样进入结果。可选配置：

```json
{
  "case_id": "example-id",
  "audit": {
    "mad_multiplier": 3.0,
    "saturation": {
      "series-a": {"min": 0, "max": 4095}
    }
  },
  "output_contract": ["summary", "conclusions"]
}
```

也可把 saturation 写成单个全局 `{"min":...,"max":...}`。不设置就不判饱和。`mad_multiplier` 必须是正有限数，否则回退到显式记录的默认值 3.0。

## 支持的 output_contract 形态

以下形态都会提取有序、去重的字段名，同时 `result.output_contract` 保留完整原值：

1. 对象中的 `fields` 字符串列表：`{"fields":["summary","conclusions"]}`。
2. 对象中的 `fields` 对象列表：`{"fields":[{"name":"summary","required":true},{"field":"conclusions"}]}`；名称键支持 `name/field/key/id`，单键对象也可。
3. 直接列表：`["summary",{"name":"conclusions"}]`。
4. `required` 列表：`{"required":["summary","conclusions"]}`。
5. 字段字典：`{"fields":{"summary":{"type":"string"}}}`、`{"required":{"summary":{"type":"string"}}}`，或没有 fields/required 包装的直接字段字典 `{"summary":{"type":"string"},"conclusions":{"type":"array"}}`。

如果同一对象有 `fields` 和 `required`，以 `fields` 为字段清单，`required` 仍随原合同保留。任何无法识别的条目都会留下 `contract_parse_error`，状态保持 `partial`，不会丢弃原合同。成功时所有提取字段都按必填处理；空字符串、空数组、空对象和 null 都视为未完成。

## analyze 产物

`/app/work/analysis.json` 包含：

- `series_summary`：n、缺失、单位、起止、OLS、峰值、面积等；
- `curve_envelope`：共同网格 cohort、所有留一点、零 MAD 分开计数和最大偏离位置；
- `feature_screen`：逐组、逐特征的留一结果；
- `paired_test`：完整对、差值方向、枚举计数、精确 p 和分辨率；
- `qc`、`descriptive_findings`、`limitations`。

`result.json` 草稿嵌入同一 analysis，保留原 case_id/output_contract，并始终含 `sources/uncertainty/change_records/limitations`。源文件记录绝对传入路径、basename alias、角色和 SHA-256。自动内容只描述观测，不给原因。

## Agent conclusions JSON

`finalize` 的输入由 Agent 根据真实材料撰写：

```json
{
  "status": "success",
  "claims": [
    {"kind": "loo_point", "series_id": "series-a", "x": 4, "expected_absolute_deviation": 1.25},
    {"kind": "paired_test", "expected_two_sided_p": 0.0625, "expected_mean_difference": 0.05, "expected_n_splits": 5}
  ],
  "conclusions": [
    {
      "id": "observed-shift",
      "text": "A precise, descriptive statement.",
      "evidence": [
        {
          "source": "observations.csv",
          "columns": ["series_id", "x", "y"],
          "series_id": "series-a",
          "x": 4,
          "threshold": {"mad_multiplier": 3.0, "leave_one_out_mad": 1.0}
        }
      ]
    }
  ],
  "contract_fields": {
    "summary": "Agent-reviewed summary tied to the actual materials.",
    "trends": [{"statement": "Direction, magnitude, interval and fit/control.", "evidence": ["conclusion-id-or-explicit-source"]}],
    "anomalies": {"status": "none_detected_or_detected", "items": [], "evidence": ["explicit-screen-and-source"]},
    "cause_candidates": [{"statement": "Competing explanation, not an asserted cause.", "support": [], "opposition": [], "evidence": []}],
    "recheck_steps": [{"action": "Source-specific action and decision criterion.", "evidence": []}],
    "next_experiments": [{"change": "Control/variable/replication change and what it distinguishes.", "evidence": []}],
    "experimental_plan": {"variables": [], "controls": [], "resources": [], "steps": []},
    "evidence_and_risks": {"assumptions": [], "risks": [], "thresholds": []},
    "confirmations": {"items": [], "note": "No confirmation is inferred."}
  },
  "sources": [],
  "uncertainty": ["What remains unresolved."],
  "limitations": ["Scope limit."],
  "change_records": ["Reviewed source table and computed evidence."]
}
```

`contract_fields` 写入结果顶层；它不能覆盖原 `case_id`、`output_contract` 或请求状态。`conclusions` 本身直接成为结果字段，因此合同若要求 `conclusions` 无需在 contract_fields 重复。analyze 会对名称正好为 `analysis/analysis_json/quantitative_analysis/metrics`、`series_summary`、`curve_envelope`、`feature_screen`、`paired_analysis/paired_tests`、`qc/quality_control`、`descriptive_findings/findings` 的合同字段填入对应计算产物；其他语义字段必须由 Agent 填写。

每条 evidence 的 `source` 必须匹配已声明源的完整路径、basename 或 alias。至少给一个有效定位键：`column/columns/series_id/x/split/locator/page/sheet`；x=0 是有效定位。每条还必须有非空 `threshold`。论文等非定量证据可用 `"threshold":"not_applicable"`，并给 page/sheet/locator；定量结论应记录实际筛查规则、MAD、p 或显式领域阈值。

### 可重算 claims 与阻断 QC

`claims` 是独立于叙述的数值声明，由 `finalize` 直接从 `analysis.json` 重算：

- `loo_point`：`series_id`、`x`、`expected_absolute_deviation`；
- `paired_test`：`expected_two_sided_p`，可选 `expected_mean_difference`、`expected_n_splits`；
- `series_feature`：`series_id`、`feature`（六个受支持特征之一）、`expected_value`；
- `qc_present`：`code`。

每个 claim 产生 verified/failed 记录；任何不匹配、未知类型或不存在的定位都使本次
finalize 非零退出并保持 partial。`verification.checked_claim_count` 为 0 表示没有
数值声明被核验，不得解释为全部主张已通过。

`analysis.blocking_qc_codes` 收集单位冲突、series 跨组、重复 x、非法/缺失数值、
重复/缺配对行、非法估计器集合和非法审计参数。存在阻断 QC 时不能请求 success；
其他 QC（如显式饱和、重复不足、未评估饱和）仍须在结论和限制中如实说明。

`status` 只能是 `success/partial/unable_to_determine`。证据格式错误在任何状态下都非零退出并保持 partial。success 还要求 case_id、可完整解析的非空合同、至少一条结论、sources 和 change_records，并逐字段检查空缺。无论原合同是否重复列出，success 都要求五段 `trends/anomalies/cause_candidates/recheck_steps/next_experiments` 以及 `experimental_plan/evidence_and_risks/confirmations` 非空；未检出异常或无专家确认时，用带状态、范围和说明的非空对象表达，不虚构条目。失败时错误写入 `validation_errors`，结果仍可检查，退出码为 2。合同不可解析时不得声称 success；保留原文并输出 partial。
