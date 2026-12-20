# 研究方法与统计审查：synthetic-statistical-audit-001

- 运行状态：**partial**
- 确认问题：7；待复核：0

## 总体判断

合成示例检出主要推断与数值一致性问题：治疗效应未以组间变化差估计，组内配对 p 值无法复算；样本量取整和图1标称值亦不一致。以下为流程演示，不是正式案例结论。

## 检查面覆盖

| 检查面 | 状态 | 实际检查与边界 |
|---|---|---|
| 研究设计 | issues_found | 核查随机分组、对照和主要结局；分配隐藏未报告已构成局部证据缺口，主要因果推断问题见F002/F006。 |
| 变量定义 | issues_found | 核查收缩压变化方向、单位、测量时点与分析集；缺失处理见F005。 |
| 统计方法 | issues_found | 核查配对结构、组间 estimand 与多重性；见F002/F007。 |
| 样本量与检验效能 | issues_found | 全部计划参数明确，S002复算；见F003，未把失访未预留夸大为critical。 |
| 结果报告 | issues_found | 复核p、CI、分析n和次要结局；见F001/F007；S004另复核安全性结局的RR、OR及CI，均与2×2表一致。 |
| 事实核验 | issues_found | 对照正文与图1标称值，见F004。 |
| 引用支持 | not_applicable | 合成稿只有一条演示性背景文献，无外部事实主张需实质全文核验；未声称读过该虚构文献。 |
| 论证链 | issues_found | 比较组内结果与优效、推广结论，见F006。 |
| 学术规范 | partially_checked | 可核查图表编号和引用位置；合成短稿未含伦理、注册、数据可用性部分，无法评价这些项目。 |

## 逐条审查单

### F001：所报配对 t 检验 p=0.031 与同句给出的均值差、差值 SD 和 n 不自洽。

- 检查面：result_reporting；类型：factual_error；严重度：major；状态：confirmed
- 位置：结果，干预组配对分析
- 原文：> 干预组的平均变化差为 -8.0 mmHg，个体内差值 SD=12.0 mmHg，n=34，配对 t 检验报告 p=0.031，95% CI [-12.1, -3.9]。
- 判断依据：S001 按双侧配对 t 检验复算，df=33，p 约为 0.00046，超过 0.0005 的绝对容差；同句 CI 在 0.1 mmHg 容差内与复算一致，支持 p 值需专项核对。
- 修改建议：回查原统计分析输出，报告正确的 t 值、df、精确 p 值，并确认 CI 与检验对应同一分析。
- 关联复算：S001

### F002：组内配对检验不能直接估计随机试验的组间治疗效应，现有报告不足以支持干预优于对照的结论。

- 检查面：statistical_method；类型：evidence_insufficient；严重度：major；状态：confirmed
- 位置：方法，统计分析；讨论
- 原文：> 对每组基线与 12 周测量进行配对 t 检验，报告组内 p 值；未描述缺失值处理，也未报告组间变化差的回归模型。
- 判断依据：平行随机试验的比较目标是两组变化差；干预组显著而对照组信息不足并不等价于组间差异显著。
- 修改建议：报告两组变化差及其 95% CI 和双侧 p 值，说明调整变量与分析集；如采用 ANCOVA，应以 12 周值为结局并调整基线。

### F003：按所列正态近似参数，样本量结果每组 34 例与复算的 36 例不一致。

- 检查面：sample_size；类型：factual_error；严重度：minor；状态：confirmed
- 位置：方法，样本量
- 原文：> 样本量按双侧 alpha=0.05、power=0.80、组间均值差 8 mmHg、共同 SD 12 mmHg、1:1 分配估算，得每组 34 例，未考虑失访。
- 判断依据：S002 使用双侧 0.05、80% 把握度和共同 SD 的常规两独立均值公式，向上取整为每组 36 例；该判断仅限这一明示公式。
- 修改建议：给出样本量软件和公式，核对取整过程；若采用其他方法，说明方法差异及参数。
- 关联复算：S002

### F004：图1与正文的干预组平均变化相差 1.5 mmHg。

- 检查面：factual_verification；类型：factual_error；严重度：minor；状态：confirmed
- 位置：结果与图1
- 原文：> 图 1 中干预组柱高标注为 -6.5 mmHg；正文标称值为 -8.0 mmHg。
- 判断依据：合成图数值对账 FIG1-C1 在 0.1 mmHg 容差下为 mismatch，且两值针对同一组、同一时间点与同一单位。
- 修改建议：核对绘图数据表和正文结果，统一数值，并标明误差棒类型与样本量。
- 关联图文对账：FIG1-C1

### F005：随机化人数与完成者分析集不同，但未报告两例/组缺失的原因及敏感性分析。

- 检查面：variable_definition；类型：evidence_insufficient；严重度：major；状态：confirmed
- 位置：方法，统计分析；结果，分析集
- 原文：> 每组 36 例随机化，每组 34 例完成随访并进入配对分析。
- 判断依据：完成者分析可能改变组间可比性；现有文本无法判断缺失机制或对主要效应的影响。
- 修改建议：按组报告失访原因，明确主要分析集与缺失值处理，并给出合适的敏感性分析。

### F006：组内显著性被解释为组间优效，且单中心样本被无条件推广至所有人群。

- 检查面：argumentation；类型：factual_error；严重度：major；状态：confirmed
- 位置：讨论
- 原文：> 干预组内显著下降证明该干预优于对照，并可推广至所有高血压人群。
- 判断依据：组内检验不估计组间效应；样本来源和随访时长限制了外部有效性，结论强度超过现有证据。
- 修改建议：将结论限定于本研究人群和 12 周结局，并以正式组间效应及 CI 表述优效性。

### F007：三个次要结局被作为确证性结论，但未控制检验族错误率。

- 检查面：result_reporting；类型：normative_issue；严重度：major；状态：confirmed
- 位置：方法，次要结局；讨论
- 原文：> 三个次要结局的原始 p 值依次为 0.01、0.04、0.03，未进行多重性调整。
- 判断依据：S003 显示 Holm 调整后 p 值分别约为 0.03、0.06、0.06；按共同确证性检验族解释时，后两项不再达到 0.05。
- 修改建议：预先界定次要结局检验族并报告 Holm 调整结果，或明确标为探索性且收缩结论。
- 关联复算：S003

## 独立统计复算

以下结果只检验所报摘要数值的算术一致性，不单独证明模型选择正确。

### S001（paired_mean_difference）

- 状态：evaluated；位置：结果，干预组配对分析；证据：verified
```json
{
  "assumptions": [
    "summary statistics identify the stated analysis",
    "two-sided test and CI",
    "same effect direction as source"
  ],
  "ci_comparison": {
    "differences": [
      -0.08699793956022539,
      0.08699793956022406
    ],
    "reported_ci": [
      -12.1,
      -3.9
    ],
    "status": "match",
    "tolerance": 0.1
  },
  "confidence_interval": [
    -12.186997939560225,
    -3.813002060439776
  ],
  "df": 33.0,
  "effect": -8.0,
  "method": "paired mean difference",
  "p_comparison": {
    "difference": -0.030537238337015958,
    "reported_p": 0.031,
    "reported_p_text": null,
    "status": "mismatch",
    "tolerance": 0.0005
  },
  "p_value": 0.0004627616629840423,
  "standard_error": 2.057983021710106,
  "t": -3.8873012632302006
}
```

### S002（sample_size_two_means）

- 状态：evaluated；位置：方法，样本量；证据：verified
```json
{
  "formula_inputs": {
    "allocation_ratio_n2_over_n1": 1.0,
    "alpha": 0.05,
    "effect": 8.0,
    "power": 0.8,
    "sd": 12.0
  },
  "method": "normal approximation for two independent means, two-sided alpha",
  "reported_n_per_group": 34.0,
  "required_n1": 36,
  "required_n2": 36,
  "status": "mismatch",
  "total_before_attrition": 72
}
```

### S003（multiplicity）

- 状态：evaluated；位置：方法，统计分析，次要结局；证据：verified
```json
{
  "alpha": 0.05,
  "method": "holm",
  "tests": [
    {
      "adjusted_p": 0.03,
      "label": "次要结局1",
      "p_value": 0.01,
      "significant_after_adjustment": true
    },
    {
      "adjusted_p": 0.06,
      "label": "次要结局2",
      "p_value": 0.04,
      "significant_after_adjustment": false
    },
    {
      "adjusted_p": 0.06,
      "label": "次要结局3",
      "p_value": 0.03,
      "significant_after_adjustment": false
    }
  ]
}
```

### S004（two_proportions）

- 状态：evaluated；位置：结果，安全性结局；证据：verified
```json
{
  "assumptions": [
    "independent groups",
    "two-sided test",
    "no continuity correction",
    "top-level CI concerns risk difference; RR and OR use separate natural-log Wald CIs",
    "zero cells do not receive an automatic continuity correction"
  ],
  "ci_comparison": {
    "reported_ci": null,
    "status": "not_reported"
  },
  "confidence_interval": [
    -0.06139977159776536,
    0.2966938892448242
  ],
  "method": "two-proportion z test without continuity correction; Wald risk-difference CI",
  "odds_ratio": {
    "ci_comparison": {
      "differences": [
        0.002603660932407048,
        0.0035054178880020714
      ],
      "reported_ci": [
        0.62,
        8.55
      ],
      "status": "match",
      "tolerance": 0.005
    },
    "confidence_interval": [
      0.622603660932407,
      8.553505417888003
    ],
    "effect": 2.307692307692308,
    "effect_comparison": {
      "difference": -0.002307692307692122,
      "reported_value": 2.31,
      "status": "match",
      "tolerance": 0.005
    },
    "method": "Odds ratio with natural-log Wald CI",
    "standard_error_log_scale": 0.6684271626698542,
    "status": "evaluated"
  },
  "p_comparison": {
    "reported_p": null,
    "reported_p_text": null,
    "status": "not_reported"
  },
  "p_value": 0.20322463464864363,
  "proportions": [
    0.23529411764705882,
    0.11764705882352941
  ],
  "risk_difference": 0.11764705882352941,
  "risk_ratio": {
    "ci_comparison": {
      "differences": [
        0.004359295217276848,
        0.000838466167333074
      ],
      "reported_ci": [
        0.66,
        6.02
      ],
      "status": "match",
      "tolerance": 0.005
    },
    "confidence_interval": [
      0.6643592952172769,
      6.020838466167333
    ],
    "effect": 2.0,
    "effect_comparison": {
      "difference": 0.0,
      "reported_value": 2.0,
      "status": "match",
      "tolerance": 0.005
    },
    "method": "Risk ratio with natural-log Wald CI",
    "standard_error_log_scale": 0.5622957145383871,
    "status": "evaluated"
  }
}
```

## 图形数值对账

- 状态：issues_found
- 重建图：reconstruction.png
- 数值比较：1 项；仅供与原图人工复核，不冒充原图。

- FIG1-C1：mismatch；差值 1.5；引文 verified

## 不确定性与未检查边界

- 本例全部为合成数据，仅验证流程；图形是数值重建而非论文原图。
- 样本量复算限定为常规正态近似，不排除作者使用未报告的其他方法。

## 变更记录

- init: source inventory and fallback result
- agent: review and explicitly sourced parameters supplied
- finalize: quotes anchored, coverage checked, statistics recalculated, result rendered
- agent: 按任务要求完成九面检查并记录合成示例边界
