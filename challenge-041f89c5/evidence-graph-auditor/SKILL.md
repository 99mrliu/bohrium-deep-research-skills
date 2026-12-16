---
name: evidence-graph-auditor
description: 面向科研选题、创新性评估和多源文献综述的材料清点与逐条证据审计技能。当 /input/case.json、task.md 与论文或记录材料要求问题拆解、前瞻或已执行检索协议、已有工作比较、创新边界、可行性判断、冲突证据或证据回链，并须向 /app/output 交付 result.json 时使用；它先清点真实文件，再把材料身份、逐字引文、支持/反驳关系和四类决策结论连接成可机检图谱，防止重复计数、给计划检索编造结果、无原文引证及遗漏关键判断。不适用于没有可定位来源的纯头脑风暴，也不替代全文语义审读或全球新颖性检索。
---

# Evidence Graph Auditor

先清点实际材料，再证明“哪份材料的哪一处支持哪句话”，最后完成选题判断。脚本审计结构、身份、协议和逐字定位；Agent 负责语义支持、最近邻选择与综合论证，二者不得互相冒充。

## 运行契约

1. 先读 `/input/task.md`、`/input/case.json` 与可用的 `environment/resources.yaml`，并枚举材料文件名；从 `case.json` 逐字取得 `case_id` 和 `output_contract`。不看文件名猜论文内容，不采用输入领域标签替代原文。
2. 原文件保持不变。在 `/app/work` 写提取文本、检索日志、证据账本和中间稿；最终可复核产物放 `/app/output`。
3. 立即建立结果骨架和真实材料清单：

   ```bash
   python3 /skills/weekly-skill/scripts/evidence_audit.py init-result \
     --case /input/case.json --out /app/output/result.json

   python3 /skills/weekly-skill/scripts/case_inventory.py \
     --input-dir /input --case /input/case.json \
     --work-dir /app/work --out /app/work/inventory
   ```

4. 阅读 `inventory/inventory.json` 与 `evidence.draft.json`，随后阅读实际全文。脚本对 UTF-8 文本直接建索引，对 PDF 仅调用环境已有的 `pdftotext -layout`，全部 PDF 的默认自动提取总时限为 60 秒（可用 `--pdf-budget-seconds` 调整）；空白文本、超时和未就绪文件必须用可用 PDF/OCR 工具继续处理并登记限制。标题、DOI、文献身份和记录与作品的关系由 Agent 阅读原文后填写，清单脚本不作猜测。
5. `result.json` 必须含输入 `case_id`、`output_contract` 声明的全部原始字段，以及 `status`、`sources`、`uncertainty`、`change_records`。终态只用 `success`、`partial`、`failed`。缺失材料、证据不足和工具失败分别记录；`partial` 必须明确限制。
6. 脚本使用 Python 3 标准库，无网络依赖；`pdftotext` 是可选加速器，不是必须安装项。路径以已安装 Skill 为基准，不依赖作者机器。

## 执行流程

### 1. 固定问题与检索边界

在证据账本 `question` 中写研究对象 `object`、关键变量 `variables`、比较基线 `comparator`、结局指标 `outcome` 和可证伪条件 `falsification_condition`。指标或基线缺失即为待解决问题，不用“提升性能”代替研究问题。

按实际任务选择 `search.mode`：

- `material_inventory`：只清点给定材料；`executed`：确实运行过查询；`prospective`：任务要求未来检索/筛选方案；`mixed`：二者兼有。
- 每条 `search.entries[]` 记录渠道、`planned/executed` 状态、原样查询或清点规则、命中数和可选执行日期。**planned 的 `hits_observed` 必须为 null，也不能写检索到的论文、执行日期或“零结果”。**
- 记录时间窗、语言、纳排规则、去重和停止原因、未检索来源。只允许写“本次已执行范围内未检出”，不得写“无人研究”；前瞻协议本身不能证明研究空白。

将机器可读协议写入 `/app/work/evidence.json`，同时保留人读 `/app/work/search_protocol.md`。详细口径见 `references/protocol-and-assembly.md`。

### 2. 建立材料身份与逐字证据

- 每个输入记录分配稳定 `source_id`；按 `references/evidence-schema.md` 填 `text_file`、原 `artifact_file`、DOI、题名、年份。DOI 只作身份归一，不因格式合法就宣称文献真实。输入记录数、唯一作品数和相同文件数分别报告。
- 逐字复制支持或反驳关键结论的最短充分片段到 `passages[].quote`，保留页码、章节、表图或行号。PDF 提取须保留页边界；OCR 或版面错误写入限制。
- 每条 `claims[]` 标成 `fact`、`inference` 或 `unknown`，并指定 `decision_area`：`prior_work`、`novelty`、`feasibility`、`conflict`、`research_gap` 或 `background`。事实与推断须连接支持性 `passage_id`；推断另写 `reasoning`，未知项写 `reason`。`context` 不能充当支持证据。
- 同一论点的 `supports` 与 `contradicts` 必须同时保留，并以 `adjudication` 解释对象、设计、指标或证据强度差异；无法取舍时明说。
- 优先建全**改变决策的关键链路**：问题、最近邻、每条创新陈述、关键资源前提和改变结论的冲突。不要为平均铺陈背景引文而遗漏四项核心评估。

把账本写为 `/app/work/evidence.json`，运行：

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py audit \
  --ledger /app/work/evidence.json \
  --material-root /app/work --case /input/case.json \
  --out /app/output/evidence_audit
```

逐条修复结构错误、计划查询结果污染和引文失配，再重跑。`audit` 退出码 1 时不能标记 `success`。问题字段、最近邻/创新/可行性覆盖或检索边界缺失会使审计 `partial`，必须补齐或明确保留限制。

### 3. 在已审计图谱上作四项判断

- **问题定义**：将可证伪条件关联到比较指标；明确研究对象、变量、基线和结局。
- **已有工作比较**：逐最近邻列任务、方法、数据、基线、指标定义、单位、结果和限制；不可比时写明阻断差异，不能跨结局排名。
- **创新识别**：每条创新对指定最近邻写共享部分、残余差异及类型（方法、数据、场景迁移、评价或结论修正），给 `covered_in_scope / residual_difference_in_scope / unresolved`。范围内差异不证明全球首创。
- **可行性**：数据、算力、设备、时间与人员前提逐项接证据或标为假设；关键假设附最小验证、失败影响和停止条件，给定场景约束不冒称已完成实验。

主结果同时登记冲突证据、覆盖空白和候选研究空白。每条判断回指 `claim_id`，每条 `claim_id` 回指已审计 `passage_id`。最终内容清单见 `references/protocol-and-assembly.md`。

### 4. 交付与封板

至少保留 `result.json`、`inventory/inventory.json`、`evidence_audit/audit.json`、`evidence_audit/audit.md`、`search_protocol.md`；将最终证据账本复制到 `/app/output/evidence.json`。官方契约字段内必须有实质内容，不能只写附件路径。`sources` 填实际来源及定位，`uncertainty` 汇总冲突、偏倚、覆盖空白和不可确定项，`change_records` 记录纠错及范围变化。

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py check-result \
  --case /input/case.json --result /app/output/result.json
```

预算不足时先保存有全部核心判断的较小图谱和诚实 `partial`，不要用无来源背景段落补齐篇幅。校验通过后仍须通读：机器只能确认引用存在、字段完整和图谱闭合，不能确认语义支持或选题价值。

## 异常处置

| 情形 | 必须采取的动作 |
|---|---|
| 已执行检索为空或文献很少 | 输出实际检索式和覆盖限制；不给全局新颖性结论，可交付 `partial` |
| 任务只要求前瞻协议 | planned 条目只写方案；不生成命中、筛选结果或“未发现”结论 |
| PDF 无文本、缺少工具或权限不足 | 保留受影响文件与错误；用其他可用工具，无法处理的范围明确排除 |
| 引文不完全匹配 | 回原文修正，禁止改写 quote 凑匹配；不得把 paraphrase 放入 quote |
| DOI/题名或文件重复 | 保留记录别名，区分版本后归并身份，不按多篇独立作品计 |
| 证据冲突 | 双向列出并解释适用范围；无裁决依据则保留 unresolved |
| 关键可行性前提为假设 | 明确标为假设，附最小验证与停止条件，不用“技术路线可行”带过 |
| 输出字段无法确定 | 保留原字段并填 `null`，在 uncertainty 说明；不得删除契约字段 |

## 合成最小示例

`examples/` 全部为合成内容，不对应平台正式案例。运行 `bash examples/run_example.sh` 会真实清点材料、审计含冲突证据和检索协议的正常账本、拒绝伪造引文与 planned 查询污染，并校验动态 `output_contract`。命令、输入和产物解释见 `examples/minimal_example.md`。
