---
name: source-integrity-review
description: 系统性文献综述的来源真实性与论断证据链 Skill。适用于需要核验题录身份、保存原文快照、逐页核对摘录、绑定综述论断与证据、显式处理冲突结论的多源综述任务；也处理重复 DOI、全文缺失和元数据未核实。不用于只做论文润色、单篇翻译或没有来源核查要求的概括。examples 中全部材料均为合成示例。
---

# Source Integrity Review

## 目标与边界

本 Skill 的重心是**来源身份、原文定位和论断校准**。完整综述仍需经过问题拆解、检索、两轮筛选、质量评价与综合，但任何综合结论必须能回到实际材料的页码与原文摘录。脚本只做确定性核查，不代替 Agent 判断纳排、偏倚或科学意义。

不负责单篇精读翻译、语言润色，不把来源存在误当作来源可靠，不宣称未执行的数据库检索或外部元数据核验已经完成。

## 运行契约

- 正式输入：`/input/case.json`、`/input/task.md` 以及案例实际提供的题录、PDF 或其他材料。
- 中间文件：`/app/work/`；最终可编辑结果：`/app/output/`。
- 正式安装路径：`/skills/weekly-skill`。设 `SKILL_DIR=/skills/weekly-skill`；本地运行时设为当前 bundle 根目录。所有脚本均从该目录定位，不依赖当前工作目录。
- Python 3 标准库；PDF 使用环境已有 `pdftotext`，需要版面目检时使用 `pdftoppm`。不得假设存在预提取答案层。
- `/app/output/result.json` 必须含输入 `case_id` 和原 `output_contract` 声明的全部字段。状态只能是 `complete`、`partial` 或 `failed`；材料缺失、无法判断和运行失败分别记录，禁止补造。

## 执行顺序

### 1. 读取合同并尽早保底

先读案例与任务正文，列出实际材料及缺失项。立即运行：

```bash
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/source_audit.py" scaffold \
  --case /input/case.json --task /input/task.md --out /app/output/result.json
```

保留骨架中的 `run_context`，后续逐步替换占位内容。解析 `output_contract` 时不得丢弃未知字段。

### 2. 前瞻定义问题、检索与纳排

在筛选前写 `/app/work/protocol.md`：

- 用 PICO、PEO 或案例适用的结构定义对象、干预/暴露、对照、结局和研究类型；不要把所有主题强塞进 PICO。
- 每个数据库分别记录检索式原文、字段、受控词/同义词、布尔逻辑、时间与语言限制、检索日期、执行状态和命中数；解释每个概念块的意图。未实际执行时写 `not_executed`，命中数留空。
- 纳排条款编号并指定优先级；题录与全文阶段分别使用 `TA`/`FT` 理由码。全文不可得是可见状态，不得静默删除。
- 冻结协议后再筛选。后续修改写入 `change_records`，说明原因、影响范围并重筛受影响记录。

### 3. 建立来源登记与原文快照

每篇候选来源分配稳定 `source_id`。题录身份与全文身份分开处理：

1. DOI 统一为小写并去掉 `https://doi.org/` 前缀；无 DOI 时比较规范化题名、作者和年份。疑似重复不得直接当独立研究。
2. 元数据只标 `provided`（案例所给）、`resolved`（已从可靠外部记录核对）或 `unverified`。外部查询失败不能写成 resolved，不得凭文件名补作者、期刊或 DOI。
3. 对实际 PDF 执行 `pdftotext -layout input.pdf /app/work/sources/S1.txt`，保留换页符；扫描件无文本层时用可用 OCR，并在不确定性中标记。对 HTML 或其他材料保存实际读取的 UTF-8 文本快照。
4. 按 `references/evidence-schema.md` 写 `source_registry.input.json`，再冻结哈希：

```bash
python3 "$SKILL_DIR/scripts/source_audit.py" freeze \
  --registry /app/work/source_registry.input.json --out /app/work/source_registry.json
```

同一研究的多个版本须用 `duplicate_of` 或独立的 `study_id` 说明关系；不能把重复报告当作独立证据重复计数。

### 4. 两轮筛选与质量评价

逐条保存题录级和全文级判定：`record_id`、阶段、决定、条款码、简短理由、判定者、协议版本。全文排除需有页码/章节依据；全文不可得记为检索覆盖限制，不与方法学排除混为一谈。

按研究设计选择适用工具或明示的案例量表，逐维度记录判断、原文依据位置和信息缺口。不要把 RoB 2、ROBINS-I 或 JBI 维度压成无依据的总分；质量等级用于限定结论权重，不得机械删除不利结果。

### 5. 抽取逐页证据

写 `/app/work/evidence.json`。每条证据必须有原文 `quote`、`source_id`、页码和章节；比较字段按研究问题选择，至少保留对象、条件、结局/主题、效应或原文表述。数值、单位、分母和时间点不得从另一研究借来。

若同一 `outcome_group` 的结果方向不同，保留各自 `direction`，不得只挑支持预期方向的摘录。直接摘录是材料事实；跨研究解释是推断；无法裁决的方向是未确定项。

### 6. 建立原子论断并审计

写 `/app/work/claims.json`，每条只表达一个可核查判断，分为 `material_fact`、`inference` 或 `uncertain`。链接到具体 `evidence_id`，标明 supports/contradicts/context。事实需限定对象与条件；推断需写出推理；冲突结局需 `conflict_acknowledged: true` 和限定语。

```bash
python3 "$SKILL_DIR/scripts/source_audit.py" audit \
  --registry /app/work/source_registry.json --evidence /app/work/evidence.json \
  --claims /app/work/claims.json --out /app/work/source_audit.json
python3 "$SKILL_DIR/scripts/source_audit.py" export \
  --registry /app/work/source_registry.json --evidence /app/work/evidence.json \
  --claims /app/work/claims.json --out-dir /app/output
```

出现 `E_QUOTE`、`E_UNSUPPORTED`、`E_CONFLICT_GROUP` 或来源哈希错误时，回到对应来源修正；不能删除冲突证据来取得通过。

### 7. 综合与交付

从已审计 claims 生成 `/app/output/review.md`，至少覆盖：研究问题与范围、检索覆盖、纳入集、质量评价、综合结论、冲突证据、研究空白。每个实质性句群标 `[C#]`，通过 `claim_evidence.csv` 回链到证据与来源页码。综合遵循：

- 结果一致时也限定到实际人群、干预、结局、时间和研究设计。
- 结果冲突时比较设计、样本、测量和偏倚；证据不足就保留分歧，不计算无依据的“多数票”。
- 研究空白由本次检索覆盖和证据缺口支持，不宣称全球首创或绝对无研究。

把实际检索日志、筛选记录、质量评价、来源登记、claims 和审计摘要映射进 `result.json`。将 `audit_summary` 原样取自最新 `source_audit.json.summary`，最后执行：

```bash
python3 "$SKILL_DIR/scripts/source_audit.py" check-result \
  --case /input/case.json --audit /app/work/source_audit.json \
  --result /app/output/result.json
```

只有检索/筛选/质量评价/综合均已完成且 audit 通过时才置 `complete`。接口超时、全文不可得或证据不充分时保留可用产物并置 `partial`，在 `status_reason` 与 `uncertainty` 写明受影响范围。

## 异常处置

| 情况 | 必须动作 |
|---|---|
| 检索为空 | 保存原检索式、数据库、日期和 0 命中事实；给出去词/扩词建议但不改写成已执行结果。 |
| 数据库超时或权限不足 | 记录失败库和已完成覆盖，保留部分结果；不得虚构命中数。 |
| PDF 无文本层/OCR 不清 | 尝试渲染或 OCR；仍不可靠则标 partial，不引用无法核对的句子。 |
| DOI 重复或题录冲突 | 建立重复关系并核对是否同一研究；未解决前避免独立计权。 |
| 原文与题录结论不一致 | 以实际原文为事实依据，记录题录差异，不擅自修正原文件。 |
| 纳入结果互相矛盾 | 保留双向证据、质量评价和适用范围；必要时结论为无法确定。 |
| 预算中断 | 保留已有 result.json、登记、筛选和审计文件；恢复后从最近未通过检查的阶段继续。 |

## 最小合成示例

以下仅演示接口，全部是**合成示例**，不是正式案例结果：

```bash
SKILL_DIR=/skills/weekly-skill
bash "$SKILL_DIR/examples/run_example.sh" /app/work/source-example
```

脚本真实执行 scaffold → freeze → audit → export → check-result，并用错误页内摘录演示审计拒绝。输入字段与判定规则见 `references/evidence-schema.md`；完整综述方法见 `references/review-protocol.md`。
