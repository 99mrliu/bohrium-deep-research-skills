# 证据综合：SYNTHETIC-SPAN-001

- 审计状态：**success**
- 本文件由 audit.py 生成；成功状态不代表全球检索完备。

## 按原 output_contract 交付

### review

C01：合成纪要 A 在 20 名成人中报告 12 周评分平均降低 4 分；C02：合成纪要 B 在 36 名成人中报告 24 周评分差为 0 分。X01 将两者按人群、干预、对照、结局、随访和方法并置。C03 仅在各自设计与时间点内综合，不作普遍疗效裁决。

### evidence_matrix

四条证据 E01–E04 均回链至 S001/S002 的逐字引文、真实 form-feed 页码和段落；逐条纳排理由见 R01/R02。

### uncertainty

C04 指出长期效果和安全性未知；G01 是安全性证据限制，G02 仅为固定双文本未找到可比重复验证，不能外推到未检索文献。

## Claims

- **C01 / observation**：合成纪要 A 报告：20 名成人中干预甲在 12 周时较干预乙使评分平均降低 4 分。  
  evidence_ids=['E01']
- **C02 / observation**：合成纪要 B 报告：36 名成人中两种干预在 24 周时的评分差为 0 分。  
  evidence_ids=['E02']
- **C03 / inference**：两项结果只能按各自随访与设计并置，不能据此判定干预甲普遍有效或无效。  
  evidence_ids=['E01', 'E02', 'E04']
  前提：['两项观察的随访分别为 12 周与 24 周', '研究分别为单中心随机试验和开放标签交叉研究', '来源明确提示跨设计直接比较受限']
- **C04 / unknown**：干预甲相较干预乙的长期效果与安全性无法由本语料确定。  
  evidence_ids=['E03', 'E04']
  缺口：缺少相同可比设计下的长期随访、完整不良事件记录及适用人群重复验证

## 冲突并置与可比性

### X01

- claims：['C01', 'C02']
- evidence：['E01', 'E02']
- population：{
  "comparability": "similar",
  "comparison": "均为成人受试者，但样本分别为 20 与 36，其他基线未提供。"
}
- intervention：{
  "comparability": "similar",
  "comparison": "均称干预甲，但剂量和实施细节未提供。"
}
- comparator：{
  "comparability": "similar",
  "comparison": "均称干预乙，具体对照实施未提供。"
}
- outcome：{
  "comparability": "unknown",
  "comparison": "均报告评分差，但评分工具、最小重要差异和方差未提供。"
}
- followup：{
  "comparability": "different",
  "comparison": "A 为 12 周，B 为 24 周，时间点不能直接等同。"
}
- method：{
  "comparability": "different",
  "comparison": "A 为单中心随机试验，B 为开放标签交叉研究。"
}
- 处置：conditional_synthesis
- 有边界结论：只分别保留 12 周随机试验的组间差与 24 周交叉研究的零差结果；不合并为统一疗效方向。

## 研究空白与限制

- **G01 / evidence-limitation**：现有合成材料的安全性报告不足。；缺少：完整不良事件定义、分母和随访窗口。；下一步：获取同一报告的安全性表及长期随访。
- **G02 / supplied-corpus-not-found**：所供双文本未提供相同设计、相同时间点的直接重复验证；该判断仅限固定语料。；缺少：外部数据库检索与可比研究全文。；下一步：按预设纳排条件检索外部来源并记录返回。

## 筛选记录（不去除重复报告）

| record_id | decision | source_id | report_family_id | duplicate_of | reason |
|---|---|---|---|---|---|
| R01 | include | S001 | SYNTHETIC-A |  | 符合成人、干预甲与干预乙及评分结局的前瞻纳入条件。 |
| R02 | include | S002 | SYNTHETIC-B |  | 符合相同比较与结局条件，作为不同设计的独立记录保留。 |

## 审计诊断

- 无错误；无警告。
