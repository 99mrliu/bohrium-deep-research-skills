---
name: screening-adjudicator
description: 面向系统性文献综述的双人独立筛选、协议版本冻结、分歧仲裁、Cohen's kappa 与 PRISMA 重算质量控制；用于需要可追踪多人纳排决策和条款变更审计的任务。
---

# Screening Adjudicator：双人筛选与仲裁质量控制

## 1. 能力边界与触发

当任务要求系统性综述、系统筛选、题录/全文双阶段纳排、两名评审一致性、独立仲裁、纳排条款版本管理或 PRISMA 流程计数时触发。核心价值是控制**筛选过程质量与多人决策一致性**：条款先冻结，判定由 Agent/研究者作出，脚本只验证角色、条款、决策依赖与计数。

以下近邻任务不单独触发：仅核验来源身份、DOI 或元数据；仅定位原文精确 quote；单篇论文翻译、摘要或精读；只做全文重放、哈希账本或运行日志；论文语言润色；没有筛选决策的一般性文献推荐。若这些任务是系统综述的一部分，可调用本 Skill 的筛选环节，但不要把来源核验或 quote 核验冒充双评审。

本 Skill 不做哈希账本、全流程 replay，也不以精确 quote 核验为核心。脚本绝不从标题、摘要或全文自动发明纳排判断，不以仲裁脚本替代独立仲裁者，不把一致率当成科学正确性。

## 2. 安装与运行契约

评测器将实际 bundle 安装为 `/skills/weekly-skill`。脚本仅使用 Python 3 标准库，无第三方依赖。正式运行读取：

- `/input/case.json`：实际案例、材料说明、角色与 `output_contract`；`case_id` 是必需标识（初始化脚本兼容 `id`/`caseId`，最终统一写 `case_id`）。
- `/input/task.md`：实际任务全文、研究问题和限制。必须读取，不得根据文件名或领域标签猜内容。
- 案例所列原始题录、摘要、全文与数据库结果：这些是事实依据；全文不可读、缺失或权限不足时如实标记。
- `/app/work`：中间工作文件、独立评审草稿、协议基线副本、契约字段列表。
- `/app/output`：最终 `result.json`、筛选与仲裁产物、可编辑综述及证据矩阵。

资源模板位于 `/skills/weekly-skill/references/`，合成示例位于 `/skills/weekly-skill/examples/`。不得把示例数据用于正式案例。案例未预先给出两名 reviewer 时，由 Agent 在**未查看另一评审判定**的条件下分别完成两轮独立判断；保持 `/input/case.json` 不变，将其实际内容复制为 `/app/work/case.runtime.json`，仅在该工作副本的 `screening_roles` 中登记两名 reviewer 与独立 arbitrator，后续 `--case` 均指向此副本。不得更改 `case_id`、研究问题、材料或 `output_contract`。同一模型可模拟不同独立角色，但必须隐藏另一角色判定，且不能把角色分离表述成真实人类独立评审。

### 2.1 首先写 partial 保底

开始检索或筛选前即运行：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 /skills/weekly-skill/scripts/init_result.py \
  --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```

此命令无论后续是否成功都先形成 `/app/output/result.json`（前提是输入可读且目录可写），状态固定为 `partial`。初始化器稳健提取列表、对象、属性映射、必填列表和嵌套 `output_contract`，在 `/app/work/contract_fields.json` 留下点路径清单。不要假定 contract 永远是字符串数组，也不要删去未知自定义字段。

若后续接口超时、全文缺失或评审未完成，持续更新该 partial 文件中的 `limitations`、`uncertainty` 和已有结果。只有双人筛选、必要仲裁、必要产物与最终校验全部通过，才可由 `finalize_result.py` 改成 `complete`。

## 3. 必需工作流

### 3.1 研究问题与可执行检索

先从 task.md 和实际材料拆解对象、干预/暴露、对照、结局、研究设计、时间与语言范围。为每个数据库保存可执行 `query`，同时记录 `database`、`fields`、`search_date`、`limits` 与每一段逻辑的 `intent`；不能仅写关键词串。按资源允许执行真实检索，记录命中、去重和获取失败。若使用原始题录而非在线数据库，明确数据源和覆盖边界，不声称全局完整或最新。

本步骤服务正式综述质量，但不得喧宾夺主：后续所有题录和全文筛选均进入双人一致性流程。

### 3.2 筛选前冻结 protocol

在任何 reviewer 判定之前建立协议基线。`protocol_version`、`status: frozen`、`frozen_at` 必填；每条 criterion 必须有：

- 稳定 `criterion_id`，不得复用于另一含义；
- 可判定 `definition`，写清观察条件、阈值与术语歧义处理；
- 适用 `stage`（TA 或 FT）、`criterion_type`（inclusion/exclusion）；
- 数值 `priority`（越小越优先）、唯一对应的 `reason_code`；
- 协议级 `conflict_rule`，处理多条条款命中和优先级。

题录排除用 TA 条款，全文排除用 FT 条款。`exclude` 必须有一个主理由、`rationale`、`criterion_id` 和匹配的 `reason_code`；不能把多个理由堆成无主理由的自由文本。保留次要理由时也不能替代主条款。

将最初协议保存为 `/app/work/protocol.baseline.json`，当前冻结协议保存在 `/app/work/protocol.current.json`。调用引擎时始终同时传入两者。详见 `references/protocol-and-kappa.md`。

### 3.3 两名 reviewer 独立判定

两名 reviewer 分别产生独立 JSONL，不在同一文件中混写。每条判定含 `decision_id`、`record_id`、`stage`、`reviewer_id`、`decision`、`protocol_version`、`rationale`、`decided_at`；排除还需条款字段。允许 reviewer 提交 `unclear`，但它不能直接成为 final include/exclude。

先完成 TA：TA final exclude 的记录不得出现 FT 判定；TA final include 且全文 `available` 的记录必须有两名 reviewer 的 FT 判定；全文 `not_retrieved` 的记录进入未获取全文计数，不伪造 FT 判定，也绝不进入最终纳入。

脚本不阅读标题后“猜测”决定。Agent 必须根据实际摘要/全文与冻结定义作出判断；材料不足时标 `unclear` 并说明缺失内容。

### 3.4 只通过一致或独立仲裁形成 final

两位 reviewer 判定一致且为 include/exclude 时可形成 final，但双方均为 exclude 时，`criterion_id` 与 `reason_code` 也必须一致；主排除理由不同属于需要仲裁的分歧，不能擅自采用某一方理由。final 保留两条原始判定对象及 ID。出现 include/exclude/unclear 分歧、排除主理由分歧，或两人同为 unclear 时，必须由登记的独立仲裁者给出：

- `arbitration_id` 与不兼任 reviewer 的 `arbitrator_id`；
- `final_decision`、非空 `rationale`、`criterion_id`、`reason_code`；
- 对应阶段与协议版本、精确的两条 `reviewer_decision_ids`、`decided_at`。

一致判定不得被仲裁覆盖，无对应分歧的仲裁会被拒绝。仲裁者身份分离不等于其判断必然正确；报告仍需展示原始分歧。

### 3.5 条款变更必须重筛

筛选后不得直接覆盖基线。若条款确需修订：

1. 提升 `protocol_version`，冻结新版本；旧文件保留。
2. 新建 `change_record`，含变更 ID、旧/新版本、授权者、时间、理由、影响范围、受影响记录与阶段、实际变化条款 ID。
3. 设置 `rescreening_required: true`；受影响记录/阶段必须有两名 reviewer 在新版本下的新判定，再按新分歧情况仲裁。
4. 未受影响记录保留旧版本判定。引擎用语义对象对比核对 `changed_criterion_ids`，不是哈希账本；变更记录缺失、版本不变、影响范围不全或重筛缺失均非零退出。

### 3.6 运行筛选仲裁引擎

```bash
python3 /skills/weekly-skill/scripts/adjudicate.py \
  --case /app/work/case.runtime.json \
  --records /app/work/records.jsonl \
  --baseline-protocol /app/work/protocol.baseline.json \
  --protocol /app/work/protocol.current.json \
  --reviewer reviewer_a=/app/work/reviewer_a.jsonl \
  --reviewer reviewer_b=/app/work/reviewer_b.jsonl \
  --arbitrations /app/work/arbitrations.jsonl \
  --output-dir /app/output
```

若存在条款变化，再加 `--changes /app/work/protocol_changes.jsonl`。输出：`final_decisions.jsonl`、`disagreements.jsonl`、`agreement_metrics.json`、`flow.json`、`protocol_audit.json`、`review.md`。任何缺失判定、越阶段判定、排除理由不全、角色混用、孤儿仲裁或协议静默变化均非零退出，而不是“尽量完成”。

引擎逐阶段计算两名评审的 Cohen's kappa，同时给观察一致率、期望一致率、边际分布与混淆矩阵。若期望一致率为 1（无边际变异导致分母为 0），或该阶段无成对判定，`kappa=null` 并写中文解释，绝不硬算 0 或 1。PRISMA 筛选、排除、全文评估与纳入计数由 final decisions 重算；识别总数来自记录清单，未获取全文来自 TA final 与获取状态的连接，数据来源单独标注。

### 3.7 质量评价、证据矩阵与综合

真实案例不能停在筛选计数。对每条 FT final include：

- 选择适合研究设计的质量工具，逐维度写 `rating`、`justification`、`evidence_location`，并给 `overall_rating` 与该等级如何影响结论；禁止只有“质量较高”。
- 建立非空 `sources` 来源注册表：每项含唯一 `source_id` 和可访问的 `location`（也接受 `path`/`url`/`uri`/`source_locator`）；可用 `record_ids` 声明来源与题录的对应关系。位置必须指向实际案例材料或可访问原始来源，不能只写“见文献”。
- 建立证据矩阵：稳定 `evidence_id`、`record_id`、已登记 `source_id`、原文位置 `source_locator`、可比较字段 `comparable_fields`。每条纳入研究至少有一条证据；这里要求可定位证据，不把精确 quote 自动核验作为核心。
- 每条综合结论写 `claim_id`、`statement`、`claim_type`（material_fact/inference/bounded_proposal 等）及 `evidence_links`，链接 record_id 与 evidence_id。推断和约束性建议必须写不确定性。
- 明确冲突证据、偏倚、研究空白、材料事实与无法确定项；结论不得超出检索、纳入研究和全文可得性的范围。

综述正文可引用生成的 `review.md`，但应补充质量、证据矩阵、冲突与研究空白，而非只报告 kappa。

### 3.8 最终校验与 complete

Agent 将正式综述和 contract 自定义字段写入 partial result，或用 `--values` 合并一个 JSON 对象，然后运行：

```bash
python3 /skills/weekly-skill/scripts/finalize_result.py \
  --case /app/work/case.runtime.json --output-dir /app/output \
  --values /app/work/result-values.json \
  --quality /app/work/quality_assessments.json \
  --claims /app/work/claims.json \
  --evidence-matrix /app/work/evidence_matrix.jsonl \
  --search-strategy /app/work/search_strategy.json
```

最终校验包括：原 `output_contract` 全部点路径覆盖、`case_id` 一致、final decision 双评审/仲裁可追溯、TA/FT 阶段关系、排除理由、PRISMA 与 `included_record_ids` 重算、从 final 内嵌双人判定重算成对数/混淆矩阵/边际分布/kappa、来源注册表及每条纳入研究的证据覆盖、质量字段、结论证据链接、检索式与 uncertainty。失败时返回非零并把 result.json 保持为 `partial`、写出 `validation_errors`；成功才写 `complete`。两种状态均确定性生成 `/app/output/synthesis.md`，以可读表格汇总研究问题、检索、筛选、质量、证据、结论、冲突、空白、限制和来源；该报告只渲染实际 result 字段，不生成科研判断。最终 result.json 必须含原 case_id、主结果、证据/来源定位、状态、不确定性以及 contract 的全部字段（含自定义嵌套字段）。

## 4. 异常与降级

| 异常 | 处理 |
|---|---|
| 空检索或 records 为空 | 保存检索式、数据库、日期与限制，result 保持 partial；不得虚构题录、kappa 或纳入结论。调整检索式属于新检索步骤，不静默修改筛选条款。 |
| 数据库/API 超时 | 记录已完成数据源、失败点、可恢复输入和覆盖缺口；先交付 partial。重试须遵守任务预算，不声称未返回的数据不存在。 |
| 全文缺失/不可读/付费墙 | 标 `not_retrieved`，记录原因；不进入 FT 合格性判定与最终纳入。仅凭摘要无法判断时使用 TA/FT 的 unclear 和仲裁，而非猜测。 |
| 评审分歧或双方 unclear | 展示分歧矩阵；缺独立仲裁、理由或条款定位即失败，不形成 final。 |
| 条款冲突/术语歧义 | 先按 priority 与 conflict_rule；定义本身不可判定时暂停并变更协议，完成影响分析与强制重筛。 |
| 条款被静默修改 | 引擎非零退出；恢复基线或补齐版本、change_record 与受影响双评审重筛。不得删除旧判定掩盖差异。 |
| reviewer 与仲裁者角色混用 | 拒绝 final；重新指定独立仲裁者。不得用同一人第二票冒充仲裁。 |
| 输出目录权限不足 | 不假装写入成功；在可用工作目录保留中间材料，并在可写 result 中说明缺失产物。若 `/app/output` 完全不可写，明确报告无法履行契约。 |
| 质量量表不适用或证据矛盾 | 说明量表选择限制，逐条保留冲突；不自动平均掉分歧，不生成超出证据的确定性结论。 |

## 5. 合成最小示例与自查

示例全部显著标注“**合成示例 / synthetic, illustrative**”，不代表真实研究结论。一键运行：

```bash
export PYTHONDONTWRITEBYTECODE=1
/skills/weekly-skill/examples/run_example.sh /app/work/synthetic-example-run
```

runner 调用上述真实脚本，向指定目录生成 final decisions、逐条分歧矩阵、kappa、flow、review.md、synthesis.md、result.json 和 checks.json。数据含一个 TA 分歧与一个 FT 分歧，均由独立仲裁解决；另含 TA 排除、全文未获取、FT 排除，用于检查边界。`examples/sources/` 提供两份可定位的合成全文，证据矩阵通过 source_id 回链。三个筛选负例分别缺少 FT 仲裁、静默修改协议、同为 exclude 但主理由码不同；`regression_tests.py` 另构造空来源注册表、未登记 source_id、included_record_ids 不一致、kappa 错值和畸形条目五个最终校验负例。runner 断言八者均非零，且五个最终校验负例的 result 与 synthesis 均保持 partial；任何负例意外成功都会使 runner 失败。

方法细节见 `references/decision-schema.md`、`references/protocol-and-kappa.md`、`references/operations.md` 与 `references/output-contract.md`。限制：kappa 受患病率与边际分布影响；双人一致不保证纳排正确；本 Skill 不证明检索全局完整，不替代领域专家、统计审查或真实的人类独立性声明。
