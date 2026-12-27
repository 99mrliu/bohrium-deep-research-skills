# answer.json 与最终输出

Agent 在真实检索和综合后写 `work/answer.json`：

```json
{
  "case_id":"与输入一致",
  "status":"success 或 partial",
  "research_output":{
    "summary":"有边界的主结论",
    "evidence_matrix":[
      {"sq_id":"sq-effect","record_id":"R1","source":"...","locator":"...","decision":"include | exclude","fields":{"metric":"..."},"inclusion_reason":"...","supports":["结论 ID"]}
    ],
    "synthesis":[{"claim_id":"C1","statement":"...","record_ids":["R1"],"evidence_refs":[{"record_id":"R1","locator":"与 ledger 完全一致"}],"fact_or_inference":"material_fact | inference | unknown","premises":["推断必填"]}],
    "conflicts":[{"conflict_id":"X1","claim_ids":["C1","C2"],"evidence_refs":[{"record_id":"R1","locator":"..."},{"record_id":"R2","locator":"..."}],"dimensions":{"population":{"comparability":"comparable | partly_comparable | not_comparable","comparison":"具体比较"},"intervention":{"comparability":"...","comparison":"..."},"comparator":{"comparability":"...","comparison":"..."},"outcome":{"comparability":"...","comparison":"..."},"followup":{"comparability":"...","comparison":"..."},"method":{"comparability":"...","comparison":"..."}},"disposition":"unresolved | conditional_synthesis | methodological_explanation","bounded_conclusion":"保留各自适用条件"}],
    "research_gaps":[{"gap_id":"G1","sq_id":"sq-effect","type":"supplied-corpus-not-found | search-gap | evidence-limitation","basis":"具体记录、检索或设计依据","statement":"边界明确的空白","claim_ids":["C1"],"basis_refs":[{"kind":"record","record_id":"R1","locator":"与 ledger 完全一致"},{"kind":"event","event_id":"evt-query","action_id":"a-query"}]}],
    "protocol_or_recommendations":[]
  },
  "sources":[{"record_id":"R1","title":"...","locator":"...","access":"actual tool/file"}],
  "uncertainty":[{"type":"conflict | missing_material | cannot_determine | tool_failure","statement":"...","limits":["..."]}],
  "change_records":[{"timestamp":"真实时间","change":"...","reason":"..."}],
  "contract_values":{}
}
```

若输入 output_contract 还有其他顶层字段，在 answer 顶层或 contract_values 中提供同名值；finalize 会按原 contract 逐键保留，不会只输出四个固定字段。支持字段名数组、含 name/field/key 的字段对象数组、简单对象及 fields/properties/required 形式，并兼容 `outputContract` 别名。原 case_id 永远来自 case.json，answer 不一致会触发 partial。

## 内容边界

- 证据矩阵至少有 source、record_id、locator、decision、纳排理由；**所有** ledger 返回记录（eligible + screened_out）必须恰好出现一次，source/locator 逐字对应。include 行有非空比较字段和 claim 链接；exclude 行保留具体排除理由且不得支持 claim。
- `sources` 每条包含 record_id、source、title、locator、access；必须覆盖矩阵记录。claim 的 `record_ids` 与 `evidence_refs` 一致，矩阵 `supports` 与 claim 引用双向闭合。`material_fact` 至少一条证据；`inference` 必须列前提；`unknown` 必须写 missing。
- 冲突要并列各自来源、适用条件和可能原因，不能简单挑一方或只写“尚有争议”。研究空白须区分“本计划检索未发现”与材料本身报告的限制。
- 每个空白必须有非空 `basis_refs`。`record` 引用 ledger 中合格记录、逐字匹配 locator，且该记录映射到 gap 的 `sq_id`；`event` 引用已完成（success/empty）的查询事件，event/action ID 必须匹配，且该动作与事件都映射到 gap 的 `sq_id`。失败、限流或跨 SQ 的查询不能证明检索空白。`basis` 文本与这些引用必须一致，不能只写“文献不足”。
- 前瞻协议使用“拟检索/拟纳入/拟由两人筛选”等未来措辞，附数据库、日期、纳排和复核流程；不能伪造已完成实验、筛选人数或结果。
- 趋势只覆盖实际时间窗和材料；约束性选题建议写明资源、伦理、时间、数据或技术约束及待验证项。

finalize 输出 `/app/output/result.json`、`run_report.md`、`audit.json`、`reproducibility.json`。所有缺失、未饱和、未解决错误、输入变化、artifact 篡改、回链失败和降级限制进入 uncertainty；失败时退出 2 并保留 partial、audit 和可恢复 next_actions。`result.input_fingerprint` 绑定 case/task/materials 字节；`answer_audit` 给出记录、矩阵、claim、冲突计数和诊断。`reproducibility.json` 逐个绑定 materials、plan、answer、events 和全部 artifact 的字节数/SHA-256，并记录控制器版本、输入指纹、时钟模式及重放命令；`result.reproducibility` 指向该清单及其哈希。复跑前先核对这些哈希，再运行 status 重放。示例 answer 是 synthetic，不是正式测试答案。
