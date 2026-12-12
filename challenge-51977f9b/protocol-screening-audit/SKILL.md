---
name: protocol-screening-audit
description: 系统性文献综述的前瞻协议与双人筛选质控 Skill。适用于需要冻结可执行检索和纳排规则、保存题录/全文两阶段原始判定、计算双人一致性、裁决分歧、审计规则变更重筛及逐维度质量评价的任务；能发现筛选后改规则和漏重筛。不用于只润色综述、只做单篇翻译或不需保留筛选过程的快速问答。examples 全部使用合成记录。
---

# Protocol Screening Audit

## 核心责任

本 Skill 的重心是**先冻结规则，再证明规则被一致执行**。它从两位判定者的原始记录计算一致性、生成裁决后的纳入集、检查阶段流向，并把协议修改映射到必须重筛的记录。完整综述仍需来源阅读、证据提取和综合，但不以哈希登记账或通用重放器代替筛选质控。

不负责论文润色、单篇翻译；不把两次 Agent 通道夸大为人类独立评审；不把 Cohen’s $\kappa$ 当成筛选正确性的证明。

## 输入、路径与状态

- 读取 `/input/case.json`、`/input/task.md` 和实际案例材料；在 `/app/work` 处理，在 `/app/output` 交付。
- 正式 Skill 根目录为 `/skills/weekly-skill`，设 `SKILL_DIR=/skills/weekly-skill`；本地运行设为 bundle 根目录。
- 使用 Python 3 标准库。PDF 按实际文件用 `pdftotext`/`pdftoppm` 或环境已有 OCR，不假定已有答案文本。
- `/app/output/result.json` 必须保留 `case_id` 和原案例 `output_contract` 的全部字段。`complete` 仅用于完整执行且质控通过；覆盖不全、材料缺失或无法裁决时写 `partial`，说明限制；无法产出写 `failed`。

## 操作流程

### 1. 保底并固定研究问题

```bash
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/screening_audit.py" scaffold \
  --case /input/case.json --task /input/task.md --out /app/output/result.json
```

把研究问题写为概念块：对象、干预/暴露、对照、结局、研究类型及其他实际约束。明确本案例是实时数据库检索、给定题录集筛选，还是二者结合；材料范围之外的检索不能写成已执行。

### 2. 前瞻写协议并冻结

按 `references/protocol-schema.md` 写 `/app/work/protocol.json`：

- 每个数据库/平台分别保存检索式原文、字段、概念块意图、同义词/受控词、日期、语言和时间限制、执行状态及真实命中数。候选但未运行的检索式标 `not_executed`、`hits: null`。
- 纳排标准逐条编号、给出可判定定义、适用阶段和全局限定；`priority` 列出全部代码，规定一篇多理由时如何选择主理由。
- 指定两个判定通道与裁决者。若均由同一 Agent 完成，协议写 `reviewer_mode: two_agent_passes`，第二通道先独立阅读并判定，再查看第一通道；报告为内部重复筛检一致性。若案例要求真人双人且只有一名评审，则标 partial，不伪造第二人。
- 预先指定研究设计适用的质量维度。质量评价不使用无依据的总分替代逐维度依据。

冻结：

```bash
python3 "$SKILL_DIR/scripts/screening_audit.py" lock \
  --protocol /app/work/protocol.json --out /app/work/protocol_lock.json
```

冻结后才产生筛选判定。任何协议文本变化都会使旧锁失效，不能只更新锁文件继续运行。

### 3. 两轮成对筛选

每位判定者对每条记录写一行 `/app/work/decisions.jsonl`，字段见参考文档。要求：

1. **题录阶段**：依据题名/摘要作 include/exclude/unclear；排除或不确定使用已冻结条款码并写具体理由。信息不足不可强行排除。
2. **全文阶段**：只有裁决后题录通过的记录进入；全文排除必须增加页码/章节定位。全文不可得要明确标记，按前瞻条款处理并纳入覆盖限制。
3. 两通道在提交前不得互相改写原始行；分歧保留，由 `adjudications.jsonl` 记录最终决定、条款、裁决者和理由。不能删除少数意见来制造一致性。
4. 同一研究的多篇报告建立关联，避免重复计入；去重后记录数才进入本脚本的流程计数。

### 4. 计算一致性与裁决后流程

按研究设计写 `/app/work/quality_appraisals.json`，每个纳入研究覆盖协议中的全部维度，给出判断、原文依据与位置、总体判断及其对综合权重的影响。然后运行：

```bash
python3 "$SKILL_DIR/scripts/screening_audit.py" audit \
  --protocol /app/work/protocol.json --lock /app/work/protocol_lock.json \
  --decisions /app/work/decisions.jsonl --adjudications /app/work/adjudications.jsonl \
  --appraisals /app/work/quality_appraisals.json --out-dir /app/work/screening-audit
```

生成：

- `agreement.json`：两阶段观察一致率与 Cohen’s $\kappa$；unclear 在一致性计算中按非纳入处理，但原始三类判定仍保留。
- `disagreements.csv`：每个分歧的两通道意见及是否裁决。
- `consensus.jsonl`：一致或裁决后的最终决定。
- `flow_counts.json`：由最终判定计算的筛选、全文与纳入计数，范围是去重后的记录。
- `screening_audit.json`：结构错误、漏裁决、阶段倒流和质量评价缺口。

错误必须回到原始判定或协议处理；不能手改计数使表面一致。$\kappa$ 很低时检查条款定义与培训，不自动推翻所有判定；$\kappa$ 很高也不证明检索充分或结论正确。

### 5. 协议变更影响审计

规则、检索或字段定义改变时：

1. 在 `change_records` 记录 from/to 版本、原因、日期和受影响条款；不得覆盖旧协议。
2. 写 `changes.json`，对旧版本每条受影响判定逐一标 `rescreen` 或 `not_affected` 及理由；需重筛者必须有新版本的两通道判定。
3. 运行：

```bash
python3 "$SKILL_DIR/scripts/screening_audit.py" change-audit \
  --changes /app/work/changes.json --decisions /app/work/all_decisions.jsonl \
  --out /app/work/change_audit.json
```

4. 为新版本生成新锁，并对当前版本判定重新运行主 audit。保留旧版本原始记录；只有确属不受影响的记录可沿用旧判定。

### 6. 提取、综合与最终检查

对纳入研究提取对象、干预/暴露、对照、结局、效应或主题、时间点及原文页码，形成 `/app/output/evidence_matrix.csv` 或 JSON。综述至少覆盖问题拆解、检索覆盖、筛选与质量、综合结论、冲突证据和研究空白。每条实质性结论引用具体 `source_id` 与页码/表号，并区分材料事实、合理推断和无法确定。

冲突结果按研究设计、对象、测量和偏倚解释；无法解释就保留冲突。质量评价用于限定结论强度，不能只挑低偏倚研究而隐去不利结果。研究空白限定于已执行检索与纳入证据，不宣称绝对新颖性。

将协议、检索日志、筛选日志、agreement、质量评价、证据矩阵、sources、uncertainty 和 change_records 映射进 `result.json`，并原样复制最新 `screening_audit.json.summary` 到 `audit_summary`：

```bash
python3 "$SKILL_DIR/scripts/screening_audit.py" check-result \
  --case /input/case.json --result /app/output/result.json \
  --audit /app/work/screening-audit/screening_audit.json
```

检索失败、全文不可得、单个评审或无法裁决时保留全部已完成产物并标 partial；明确哪些结论受影响。预算中断时先保存 result 骨架、协议锁和原始 JSONL，再改进综述正文。

## 最小合成示例

以下仅为**合成示例**，不冒充正式测试或真实科研结论：

```bash
SKILL_DIR=/skills/weekly-skill
bash "$SKILL_DIR/examples/run_example.sh" /app/work/protocol-example
```

示例真实执行 scaffold、lock、双人筛选审计、变更覆盖审计和 result 合同检查，并用冻结后被修改的协议验证失败路径。字段定义见 `references/protocol-schema.md`，判定与综合规则见 `references/screening-method.md`。
