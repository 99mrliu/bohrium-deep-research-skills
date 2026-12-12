---
name: evidence-graph-auditor
description: 面向科研选题、创新性评估和多源文献综述的逐条证据审计技能。当 /input/case.json、task.md 与论文或记录材料要求问题拆解、已有工作比较、创新边界、可行性判断、冲突证据或证据回链，并须向 /app/output 交付 result.json 时使用；它将原始材料身份、逐字引文、支持/反驳关系和结论连接成可机检图谱，重点防止重复计数、无原文引证、检索未命中被写成首创以及冲突证据被静默省略。不适用于没有可定位来源的纯头脑风暴，也不替代全文语义审读或全球新颖性检索。
---

# Evidence Graph Auditor

先证明“哪份材料的哪一处支持哪句话”，再作选题判断。脚本审计结构、身份和逐字定位；Agent 负责语义判定、相近工作选择与综合论证，二者不得互相冒充。

## 运行契约

1. 先读 `/input/task.md`、`/input/case.json`、全部材料与可用的 `environment/resources.yaml`。从 `case.json` 逐字取得 `case_id` 和 `output_contract`；不看文件名猜论文内容，不采用输入领域标签替代原文。
2. 原文件保持不变。在 `/app/work` 写提取文本、检索日志、证据账本和中间稿；最终可复核产物放 `/app/output`。PDF 须从实际 PDF 提取并保存逐页文本；无文本层时使用可用 OCR，并标记 OCR 限制。
3. 立刻建立结果骨架：

   ```bash
   python3 /skills/weekly-skill/scripts/evidence_audit.py init-result \
     --case /input/case.json --out /app/output/result.json
   ```

4. `result.json` 必须含输入 `case_id`、`output_contract` 声明的全部原始字段，以及 `status`、`sources`、`uncertainty`、`change_records`。终态只用 `success`、`partial`、`failed`。缺失材料、证据不足和工具失败分别记录；`partial` 必须明确限制。
5. 本技能只用 Python 3 标准库，无网络依赖。路径以已安装 Skill 根目录为基准，不依赖作者机器。

## 执行流程

### 1. 固定问题与检索边界

将设想写为研究对象、干预或关键变量、比较基线、结局指标、预期方向和可证伪条件。登记实际检索源、逐条检索式、日期或时间窗、语言、纳排规则、去重规则和停止原因。另列未检索来源；只允许写“本次范围内未检出”，不得写“无人研究”。保存 `/app/work/search_protocol.md`。

### 2. 建立材料身份与逐字证据

- 每个输入记录分配稳定 `source_id`；按 `references/evidence-schema.md` 记录 `text_file`、原 `artifact_file`、DOI、题名、年份。DOI 只作身份归一，不因格式合法就宣称文献真实。
- 逐字复制支持或反驳结论的最短充分片段到 `passages[].quote`，保留页码、章节、表图或行号定位。规范化文本必须与 `text_file` 对应；哈希由脚本计算。
- 在 `claims[]` 中将每条内容标成 `fact`、`inference` 或 `unknown`。事实与推断都须连接支持性 `passage_id`；推断另写 `reasoning`，未知项写 `reason`。原文只提供背景时用 `context`，不能充当支持证据。
- 同一论点的 `supports` 与 `contradicts` 必须同时保留，并以 `adjudication` 解释研究设计、对象、指标或证据强度差异；无法取舍时明说，不强行统一。

把账本写为 `/app/work/evidence.json`，随后运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py audit \
  --ledger /app/work/evidence.json \
  --material-root /app/work --case /input/case.json \
  --out /app/output/evidence_audit
```

逐条修复结构错误和引文失配，再重跑。`audit` 退出码 1 时不能标记 `success`。冲突和未使用来源不必然是错误，但必须进入不确定性或研究边界。

### 3. 在已审计图谱上作四项判断

- **问题定义**：将可证伪条件关联到比较指标；指标或基线缺失即为待解决问题。
- **已有工作比较**：只在对象、任务、方法、数据和评价口径允许时比较；摘录原文结果，保留单位与限制，不能跨不可比结局排名。
- **创新识别**：逐条对照最近邻，而非对照整个宽泛领域。分清方法、数据、场景迁移和结论修正；“不同”只表示输入范围内有残余差异，不证明全球首创。
- **可行性**：数据、算力、设备、时间与人员前提逐项接 `fact` 证据或标为假设；关键假设须附最小验证与停止条件。

每条判断回指 `claim_id`，每条 `claim_id` 回指已审计 `passage_id`。详细口径见 `references/judgment-rules.md`。

### 4. 交付与封板

至少保留 `result.json`、`evidence_audit/audit.json`、`evidence_audit/audit.md`、`search_protocol.md`；将最终证据账本复制到 `/app/output/evidence.json`。`sources` 填实际来源及定位，`uncertainty` 汇总冲突、偏倚、覆盖空白和不可确定项，`change_records` 记录纠错及范围变化。

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py check-result \
  --case /input/case.json --result /app/output/result.json
```

校验通过后仍须通读：机器只能确认引用存在、字段完整和图谱闭合，不能确认一段话在语义上真的支持结论。

## 异常处置

| 情形 | 必须采取的动作 |
|---|---|
| 检索为空或文献很少 | 输出已执行检索式和覆盖限制；不给全局新颖性结论，可交付 `partial` |
| PDF 无文本或权限不足 | 保留错误与受影响文件；其他材料可先审计，明确缺失范围 |
| 引文不完全匹配 | 回原文修正，禁止改写 quote 凑匹配；确需省略时用完全相同的省略形式 |
| DOI/题名重复 | 合并身份、保留记录别名，重新计算结论依据，不按两篇计 |
| 证据冲突 | 双向列出并解释适用范围；无裁决依据则保留 unresolved |
| 预算不足 | 先保存已审计账本和诚实的 `partial` 结果，不用无来源段落补齐篇幅 |
| 输出字段无法确定 | 保留原字段并填 `null`，在 uncertainty 说明；不得删除契约字段 |

## 合成最小示例

`examples/` 全部为合成内容，不对应平台正式案例。运行：

```bash
bash examples/run_example.sh
```

脚本真实审计含冲突证据的正常账本，故意对错误账本返回非零，并校验动态 `output_contract`。命令、输入和产物解释见 `examples/minimal_example.md`。
