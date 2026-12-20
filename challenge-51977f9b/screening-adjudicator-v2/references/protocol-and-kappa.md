# 协议版本、变更审计与 Cohen's kappa

## 1. 冻结协议的最小结构

```json
{
  "protocol_id": "synthetic-protocol",
  "protocol_version": "1.0.0",
  "status": "frozen",
  "frozen_at": "2026-01-01T08:00:00Z",
  "conflict_rule": "先按 priority，再按预先声明的冲突规则",
  "criteria": [
    {
      "criterion_id": "TA-DESIGN",
      "stage": "TA",
      "criterion_type": "exclusion",
      "definition": "可判定的合成定义",
      "priority": 20,
      "reason_code": "E-DESIGN"
    }
  ]
}
```

以上仅为**合成示例 / synthetic, illustrative**。正式研究应写清对象、设计、干预/暴露、结局、时间、语言、全文可得性及歧义处理。定义需要让另一位评审面对同一材料能作判断；“不相关”“质量差”这类未定义措辞不合格。

稳定 criterion_id 不随措辞微调而复用为另一概念。priority 为整数，越小越优先。每个 reason_code 应固定映射到主排除原因；一条 final exclude 指定一个主条款，其他原因可另记，但不代替主理由。

## 2. 变更记录

协议基线和当前文件都显式传给引擎，引擎直接比较 JSON 语义对象和 criterion 内容；这不是哈希账本或 replay。若两者不同，当前版本号必须改变，并提供一条覆盖本次基线到当前版本的 change_record：

```json
{
  "change_id": "CHG-001",
  "old_protocol_version": "1.0.0",
  "new_protocol_version": "1.1.0",
  "authorized_by": "protocol_owner",
  "changed_at": "2026-01-02T08:00:00Z",
  "rationale": "发现定义歧义（合成示例）",
  "impact_scope": "R02 与 R04 的 TA 判定需要重筛",
  "changed_criterion_ids": ["TA-DESIGN"],
  "affected_record_ids": ["R02", "R04"],
  "affected_stages": ["TA"],
  "rescreening_required": true
}
```

`changed_criterion_ids` 必须与语义比较得到的新增、删除或修改条款集合一致。影响范围须具体到记录和阶段；受影响记录/阶段必须有两名 reviewer 在新版本下各一条判定。旧判定可留作历史，但不能充当重筛。未受影响记录继续使用旧版本。

若 TA 条款变化可能改变进入 FT 的记录集合，应把 TA 和必要的 FT 都列入 affected_stages，并重做下游判定。当前最小引擎不自动推断影响范围，以防脚本代替研究者作影响判断；范围遗漏必须由人工审查预防，语义审计只能验证已声明范围与重筛是否存在。

## 3. kappa 计算

每个阶段使用两名 reviewer 的成对分类判定，类别为 include、exclude、unclear。令观察一致率为 $P_o$，由两名评审各类别边际比例得到的期望一致率为 $P_e$：

$$
\kappa = \frac{P_o-P_e}{1-P_e}
$$

输出同时保留 `n_pairs`、混淆矩阵、双方 marginals、观察/期望一致率和 kappa。最终校验器从 final decisions 内嵌的两条原始判定重新计算这些字段，而非只检查 kappa 是否存在；任何不一致均保持 partial。kappa 用于描述扣除偶然一致后的一致性，不是纳排准确率、研究质量分数或仲裁依据。

### 必须为 null 的情况

- 无成对判定：n=0，所有比率和 kappa 为 null，并解释没有可计算数据。
- 无边际变异使 $P_e=1$：分母为零，kappa=null，并解释原因。例如两名 reviewer 对全部记录都判 include，观察一致率为 1，但 kappa 不可定义；不得写成 1。
- 其他分母数值近零情形需谨慎报告，观察一致率与边际分布不可省略。

一个评审完全没有类别变异并不总意味着分母为零；应依据实际 $P_e$ 判断，而不是看到边际单一就随意置 null。报告 null 不是失败掩饰，而是数学定义要求。

## 4. PRISMA 计数边界

- identification_records：输入去重题录清单大小。
- records_screened_ta：TA final 数。
- records_excluded_ta：TA final exclude 数。
- reports_sought_for_retrieval：TA final include 数。
- reports_not_retrieved：TA final include 且 retrieval_status=not_retrieved。
- reports_assessed_for_eligibility_ft：FT final 数。
- reports_excluded_ft：FT final exclude 数。
- studies_included：FT final include 数。

除题录清单和全文获取状态外，这些计数均从 final decisions 计算。不能把 reviewer 的单方 include、TA include 或缺失 FT 判定计入 studies_included。
