---
name: evidence-graph-auditor
description: 面向科研选题、创新性评估和多源文献综述的逐条证据审计技能。当 /input/case.json、task.md 与论文或记录材料要求问题拆解、前瞻或已执行检索、已有工作比较、创新边界、可行性判断、冲突证据或证据回链，并须向 /app/output 交付 result.json 时使用；它将材料身份、逐字引文、支持/反驳关系和核心决策连接成可机检图谱，防止重复计数、计划检索编造结果、无原文引证、核心决策未交付及冲突证据被静默省略。不适用于没有可定位来源的纯头脑风暴，也不替代全文语义审读或全球新颖性检索。
---

# Evidence Graph Auditor

先证明“哪份材料的哪一处支持哪句话”，再作选题判断。脚本审计结构、身份、协议、逐字定位和交付闭合；Agent 负责语义判定、相近工作选择与综合论证，二者不得互相冒充。

## 运行契约

1. 先读 `/input/task.md`、`/input/case.json`、全部材料与可用的 `environment/resources.yaml`。从 `case.json` 逐字取得 `case_id` 和 `output_contract`；不看文件名猜论文内容，不采用输入领域标签替代原文。
2. 原文件保持不变。在 `/app/work` 写提取文本、检索日志、证据账本和中间稿；最终可复核产物放 `/app/output`。PDF 须从实际 PDF 提取并保存逐页文本；无文本层时使用可用 OCR，并标记 OCR 限制。
3. 立刻建立结果骨架：

   ```bash
   python3 /skills/weekly-skill/scripts/evidence_audit.py init-result \
     --case /input/case.json --out /app/output/result.json
   ```

4. `result.json` 必须含输入 `case_id`、`output_contract` 声明的全部原始字段，以及 `evidence_sha256`、`status`、`sources`、`uncertainty`、`change_records`。终态只用 `success`、`partial`、`failed`。缺失材料、证据不足和工具失败分别记录；`partial` 必须明确限制。
5. 本技能只用 Python 3 标准库，无网络依赖。路径以已安装 Skill 根目录为基准，不依赖作者机器。

## 执行流程

### 1. 固定问题与检索边界

在 `/app/work/evidence.json` 的 `question` 中填写 `object`、`variables`、`comparator`、`outcome` 和 `falsification_condition`。指标或基线缺失即为待解决问题，不用“提升性能”代替研究问题。

按实际任务选择 `search.mode`：

- `material_inventory`：只清点给定材料；`executed`：确实运行过查询；`prospective`：未来检索/筛选方案；`mixed`：二者兼有。
- 为 `search` 分配稳定 `protocol_id`。每条 `search.entries[]` 记录真实渠道、`planned/executed` 状态和原样查询或清点规则。只有 `executed` 条目可写非负整数 `hits_observed`；`planned` 条目的该字段必须为 `null`，且不得写执行日期、命中记录、筛选结果或“零结果”结论。
- 在 `search` 中明确 `time_window`、`languages`、`inclusion`、`exclusion`、`deduplication`、`stopping_rule` 和 `unsearched_sources`。`prospective` 的顶层同样不得加入执行日期、总命中或筛选汇总。只允许写“本次已执行范围内未检出”，不得写“无人研究”；前瞻协议本身不能证明研究空白。

另存人读 `/app/work/search_protocol.md`，内容必须与机器可读协议一致。详细口径见 `references/judgment-rules.md`。

### 2. 建立材料身份与逐字证据

- 每个输入记录分配稳定 `source_id`；按 `references/evidence-schema.md` 记录 `text_file`、原 `artifact_file`、DOI、题名、年份。DOI 只作身份归一，不因格式合法就宣称文献真实。
- 逐字复制支持或反驳结论的最短充分片段到 `passages[].quote`，保留非空页码、章节、表图或行号定位。规范化文本必须与 `text_file` 对应；哈希由脚本计算。
- 在 `comparisons[]` 为每个最近邻建立比较卡：`comparison_id`、拟议贡献 `proposal`、`nearest_source_id`、`nearest_passage_id`，以及 `task`、`method`、`data`、`baseline`、`outcome_definition`、`units`、`nearest_result`、`limitations`、`comparability_status`、`comparability_reason`、`shared_component`、`residual_difference`。最近邻引文必须属于该来源且逐字匹配；未报告就写 `unreported`，不可比就写阻断差异。
- 每条 `claims[]` 标成 `fact`、`inference` 或 `unknown`，并给出 `decision_areas`：`prior_work`、`novelty`、`feasibility`、`conflict`、`research_gap` 或 `background`。事实与推断都须连接支持性 `passage_id`；推断另写 `reasoning`，未知项写 `reason`。原文只提供背景时用 `context`，不能充当支持证据。
- 至少覆盖 `prior_work`、`novelty`、`feasibility` 和 `research_gap`；问题定义由 `question` 承担。没有冲突时，在结果中明确“给定范围内未登记冲突”，不得为通过检查虚构冲突。
- 非未知创新论断须填 `comparison_id`、`nearest_source_id`、`shared_with_nearest`、`residual_difference` 和 `novelty_status`，并有最近邻原文支持；共享部分、残余差异和最近邻来源必须与比较卡一致。状态只用 `covered_in_scope / residual_difference_in_scope / unresolved`。无法确定时以 `unknown + unresolved` 交付并降级，不指定虚构最近邻。
- 同一论点的 `supports` 与 `contradicts` 必须同时保留，并以 `adjudication` 解释对象、设计、指标或证据强度差异；无法取舍时明说。

运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py audit \
  --ledger /app/work/evidence.json \
  --material-root /app/work --case /input/case.json \
  --out /app/output/evidence_audit
```

逐条修复结构错误、协议污染和引文失配，再重跑。空图谱、空定位、缺失核心决策和引用不匹配均返回非零；`audit` 非成功时最终结果不得标为 `success`。冲突和未使用来源须进入不确定性或研究边界。

### 3. 在已审计图谱上作四项判断

- **问题定义**：将可证伪条件关联到比较指标；明确研究对象、变量、基线和结局。
- **已有工作比较**：按最近邻列任务、方法、数据、基线、指标定义、单位、结果和限制；不可比时写明阻断差异，不能跨结局排名。
- **创新识别**：逐条写共享部分和残余差异，分清方法、数据、场景迁移、评价设计和结论修正；范围内差异不证明全球首创。
- **可行性**：数据、算力、设备、时间与人员前提逐项接证据或标为假设。`premise_status: assumed` 时必须附 `minimal_test`、`failure_effect` 和 `stop_condition`，给定场景约束不冒称已完成实验。

主结果同时登记冲突证据、覆盖空白和候选研究空白。每条判断回指 `claim_id`，每条 `claim_id` 回指已审计 `passage_id`。

### 4. 交付与封板

至少保留 `result.json`、`evidence_audit/audit.json`、`evidence_audit/audit.md`、`search_protocol.md`；将最终证据账本复制到 `/app/output/evidence.json`。`sources` 填实际来源及定位，`uncertainty` 汇总冲突、偏倚、覆盖空白和不可确定项，`change_records` 记录纠错及范围变化。

`output_contract` 原始字段内必须有问题拆解、检索覆盖、证据回链、冲突证据、综合结论和研究空白的实质内容，不能只写附件路径。将账本的 `question` 原样放入正式字段的 `question_definition`，将 `search` 原样放入 `search_coverage`；每条创新判断（含 `unknown → unresolved`）须带一致的 `novelty_status`，并在正式字段中保留其完整比较卡。`prior_work`、`novelty`、`feasibility`、`research_gap` 的所有核心 `claim_id` 与所需 `comparison_id` 必须出现在原始字段中；另加索引不能替代正式字段。

审计完成后，把 `evidence_audit/audit.json` 中的 `ledger_sha256` 填为结果顶层 `evidence_sha256`，并将同一账本复制到 `/app/output/evidence.json`。任何一方随后改动，都必须重跑审计并更新哈希。

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py check-result \
  --case /input/case.json --result /app/output/result.json \
  --audit /app/output/evidence_audit/audit.json \
  --ledger /app/output/evidence.json \
  --out /app/output/result_validation.json
```

该命令同时检查 `case_id`、审计状态、未知 `claim_id/passage_id/source_id/comparison_id` 引用、核心决策是否进入正式字段，以及 `audit.ledger_sha256 == result.evidence_sha256 == canonical_sha256(evidence.json)`。它还按 JSON 类型逐值核对正式字段中的问题、协议、比较卡和创新状态；所有重复副本都必须一致，正确索引不能掩盖错误主结论。校验通过后仍须通读：机器只能确认引用存在、字段完整和图谱闭合，不能确认语义支持或选题价值。预算不足时先保存较小但完整的图谱与诚实 `partial`，不要用无来源段落补齐篇幅。

## 异常处置

| 情形 | 必须采取的动作 |
|---|---|
| 已执行检索为空或文献很少 | 输出实际检索式和覆盖限制；不给全局新颖性结论，交付 `partial` |
| 任务只要求前瞻协议 | planned 条目只写方案；不生成命中、筛选结果或“未发现”结论 |
| PDF 无文本或权限不足 | 保留错误与受影响文件；其他材料可先审计，明确缺失范围并交付 `partial` |
| 引文不完全匹配 | 回原文修正，禁止改写 quote 凑匹配；不得把 paraphrase 放入 quote |
| DOI/题名重复 | 合并身份、保留记录别名，重新计算结论依据，不按两篇计 |
| 证据冲突 | 双向列出并解释适用范围；无裁决依据则保留 unresolved |
| 关键可行性前提为假设 | 明确标为假设，附最小验证、失败影响和停止条件 |
| 输出字段无法确定 | 保留原字段并填 `null`，在 uncertainty 说明；不得删除契约字段 |
| 账本、审计或结果哈希不一致 | 以实际最终账本重跑审计，重新复制问题、协议、比较卡和哈希；不得复用同案旧审计 |

## 合成最小示例

`examples/` 全部为合成内容，不对应平台正式案例。运行 `bash examples/run_example.sh` 会真实执行 53 项合成回归，覆盖冲突与最近邻比较、前瞻协议污染、空图谱、畸形类型、结果删改和过期账本，并双跑比较字节一致性。命令、输入和产物解释见 `examples/minimal_example.md`。
