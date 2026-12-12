# answer.json 与最终输出

Agent 在真实检索和综合后写 `work/answer.json`：

```json
{
  "case_id":"与输入一致",
  "status":"success 或 partial",
  "research_output":{
    "summary":"有边界的主结论",
    "evidence_matrix":[
      {"sq_id":"sq-effect","record_id":"R1","source":"...","locator":"...","fields":{"metric":"..."},"inclusion_reason":"...","supports":["结论 ID"]}
    ],
    "synthesis":[{"claim_id":"C1","statement":"...","record_ids":["R1"],"fact_or_inference":"material_fact | inference"}],
    "conflicts":[],"research_gaps":[],"protocol_or_recommendations":[]
  },
  "sources":[{"record_id":"R1","title":"...","locator":"...","access":"actual tool/file"}],
  "uncertainty":[{"type":"conflict | missing_material | cannot_determine | tool_failure","statement":"...","limits":["..."]}],
  "change_records":[{"timestamp":"真实时间","change":"...","reason":"..."}],
  "contract_values":{}
}
```

若输入 output_contract 还有其他顶层字段，在 answer 顶层或 contract_values 中提供同名值；finalize 会按原 contract 逐键保留，不会只输出四个固定字段。支持字段名数组、含 name/field/key 的字段对象数组、简单对象及 fields/properties/required 形式，并兼容 `outputContract` 别名。原 case_id 永远来自 case.json，answer 不一致会触发 partial。

## 内容边界

- 证据矩阵至少有 source、record_id、locator、纳排理由、比较字段及支持的结论；事实与推断分开。
- 冲突要并列各自来源、适用条件和可能原因，不能简单挑一方或只写“尚有争议”。研究空白须区分“本计划检索未发现”与材料本身报告的限制。
- 前瞻协议使用“拟检索/拟纳入/拟由两人筛选”等未来措辞，附数据库、日期、纳排和复核流程；不能伪造已完成实验、筛选人数或结果。
- 趋势只覆盖实际时间窗和材料；约束性选题建议写明资源、伦理、时间、数据或技术约束及待验证项。

finalize 输出 `/app/output/result.json` 与 `run_report.md`。所有缺失、未饱和、未解决错误和降级限制进入 uncertainty；partial 时另带可恢复 next_actions。示例 answer 是 synthetic，不是正式测试答案。
