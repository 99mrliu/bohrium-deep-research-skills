# 筛选—质量—综合操作协议

## 1. 角色与独立性

开始前列出恰好两名 reviewer 和至少一名 arbitrator，角色 ID 不得交叉。两人分别阅读相同冻结协议与材料，在独立文件中判定；一人未完成前不要向另一人展示答案。若实际由同一 Agent 模拟两个角色，必须明确这只是流程模拟，不能声称真实人际一致性。

仲裁者查看分歧材料、两条理由和条款后独立给出 final；不得因为脚本预测、标题相似或多数票自动仲裁。仲裁记录应回应冲突点，而非仅写“同意某方”。

## 2. 检索和记录准备

1. 从研究问题构造可执行检索式，保存数据库、字段、完整布尔逻辑、受控词/同义词、时间与语言限制、检索日期及意图。
2. 保存来源记录和去重关系；空结果不补造记录。
3. 给每条记录稳定 record_id，核对全文状态。接口失败与文献不存在是不同结论。
4. 在任何筛选决定之前冻结 protocol 和基线副本。

## 3. TA 与 FT 双阶段

### TA

两名 reviewer 按题录/摘要判定 include、exclude 或 unclear。排除引用 TA exclusion 条款。只有两人一致或独立仲裁形成 TA final；两人同为 exclude 但主条款/理由码不同也须仲裁。TA final exclude 后停止该记录后续筛选；TA final include 只意味着寻求全文，不意味着纳入。

### 全文获取

记录 available 或 not_retrieved。接口超时、权限不足、文件损坏与全文确不存在应分别说明。not_retrieved 不进入 FT 判定或最终纳入；不得根据摘要把全文评价补齐。

### FT

两名 reviewer 对 available 全文重新独立判定，排除引用 FT exclusion 条款。缺任一人判定、分歧未仲裁或仲裁角色不独立时，流程失败而非默认纳入。最终只有 FT final include 进入研究和质量评价集合。

## 4. 质量评价

按研究设计选择工具并说明理由。每项评价至少包括：

```json
{
  "record_id": "R01",
  "tool": "synthetic domain-appropriate checklist v1",
  "dimensions": [
    {
      "dimension": "selection",
      "rating": "low concern",
      "justification": "合成依据摘要",
      "evidence_location": "synthetic full text, methods, paragraph 2"
    }
  ],
  "overall_rating": "moderate",
  "impact_on_conclusions": "降低确定性并参与敏感性解释"
}
```

这是**合成示例 / synthetic, illustrative**。正式评价不能用“质量较高”一句替代维度、依据和定位，也不能由脚本生成评级。质量等级可影响结论确定性、敏感性解释或分层展示；若排除低质量研究，须是事先协议的一部分，不能筛选后临时添加。

## 5. 证据矩阵

每个 evidence_id 连接一个已纳入 record_id、已登记 source_id、source_locator 和 comparable_fields。比较字段依研究问题而定，可含设计、样本、干预/暴露、对照、结局、效应值、区间、随访与限制。材料没有报告的字段写“未报告”，不补零或猜值。

`result.sources` 是非空来源注册表。每项含唯一 source_id 和实际可访问位置；位置可为案例文件路径、原始 URL 或其他可复核 locator，record_ids 可限定该来源对应的题录。证据引用未登记 source_id、来源缺少可访问位置或纳入研究没有证据记录时，最终校验失败。

来源定位可使用页码、章节、表图、段落、题录结果编号等可用坐标。本 bundle 关注筛选决策链；引用定位用于支持质量与综合，不实现精确 quote 自动核验，也不将其作为 kappa 或 final 的输入。

## 6. 综合结论、冲突与研究空白

每条 claim 区分：

- `material_fact`：材料直接报告的事实；
- `inference`：基于一条或多条证据的推断，写 uncertainty；
- `bounded_proposal`：受约束的后续建议或方案，不冒充已完成实验，写 uncertainty。

所有 claim 至少链接一个 evidence_id 和相同 record_id。多证据结论可列多个链接；证据冲突不得只保留支持方。冲突部分说明研究层面差异、质量、测量或情境是否可能解释冲突；无法解释时直说无法确定。

研究空白须限定在检索范围与纳入证据内，例如“在本检索范围内未见某人群的全文证据”，不能据此断言全球没有研究。结论应反映质量评价与全文缺失可能造成的偏倚。

## 7. 自查清单

- [ ] 检索式可执行且有日期、字段、限制和意图。
- [ ] 协议在判定前冻结，条款定义、优先级和 reason_code 完整。
- [ ] 两名 reviewer 独立文件齐全；仲裁者未兼任 reviewer。
- [ ] TA 排除未进入 FT；全文缺失未纳入；available 全文无漏判。
- [ ] 每条排除有主理由和 criterion_id；每条 final 有两条原始决定及必要仲裁。
- [ ] 分歧矩阵逐条可读，TA/FT kappa 与边际分布同时报告，null 有解释。
- [ ] PRISMA 由 final 重算，数量与纳入 ID 一致。
- [ ] 每项纳入研究有分维度质量评价及结论影响。
- [ ] 每条结论回链证据矩阵；每条证据回链已登记 source_id，所有纳入研究均有证据；冲突、空白、偏倚和不确定性明确。
- [ ] included_record_ids、成对数、混淆矩阵、边际分布与 kappa 均可由 final decisions 重算。
- [ ] result.json 覆盖原 contract，complete 仅由最终校验通过产生；synthesis.md 的状态与 result 一致且包含可读回链。
