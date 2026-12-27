---
name: bilingual-terminology-evidence
description: 建设或维护有原文证据的中英科技术语库，尤其适用于多孔材料气体吸附与孔结构表征中的概念对齐、同义归并、上下位关系、旧表清理和补证。以双语概念同一性、来源身份、逐字引文行定位、关系证据与维护闭环为收录门槛；不用于整篇翻译、无来源的术语猜测或仅做 JSON 格式转换。
---

# 双语术语证据图谱

## 任务边界

面向已声明领域内的中英术语建设、审核与版本维护。正式表只收录概念对应、定义和使用边界均有可回查依据的条目；证据不足、来源不可读或概念冲突的候选进入待补证表。脚本验证引用和关联，Agent 负责语义判断；结构通过不等于学术核验通过。

最近邻的非触发任务是普通双语润色、论文全文翻译、没有术语交付物的文献综述。

## 运行契约

- 输入挂载为 `/input`，优先读取 `input.json`，其次 `case.json`；材料路径相对于该文件所在目录。
- 中间文件写入 `/app/work`，最终文件写入 `/app/output`。不得修改 `/input`。
- 开始前创建 `/app/output/result.json`，使用真实 `case_id`、`status="partial"`，并保留输入 `output_contract` 的**每一个字段**。无法填写的字段用 `null` 或空容器，并说明原因。
- 只使用任务提供的离线材料，不联网。引用来源卡与 `sources.json` 是同一材料的两种表示，不重复计数。
- 每条证据必须声明 `quote_span`（来源卡中从 1 开始的行号），脚本同时核对整卡引文和声明行范围；`locator` 保留给人回查的章节、页码或段落名。
- 正式术语之间用 `relations` 表达上下位、类型、方法用途、计算依赖等关系；同义表达必须合并为一个稳定 `term_id`，不得用 synonym 关系掩盖重复条目。
- 维护任务的 `changes` 必须写 `subject_ids`；合并另写 `lineage`。脚本将 before 与冻结旧表逐字段比对，并检查请求目标、稳定 ID、合并去向、旧词形保留和最终 after。
- 最终至少包含 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md` 和 `result.json`；另输出 `validation.json`。概念关系放在 `terms.json` 顶层，旧证据原样保留在 `evidence.json` 的 `baseline_evidence`。
- 预算接近上限时保存当前 `curation.json`，将 `incomplete` 设为 `true`、写明 `partial_notes`，再执行 `finalize`，不得将未完成写成完成。

## 标准调用

以下命令中的 `SKILL_DIR` 是已加载技能所在目录，所有脚本只依赖 Python 3 标准库：

```bash
python3 SKILL_DIR/scripts/evidence_library.py init \
  --input /input --work /app/work --output /app/output

# Agent 阅读材料并编辑 /app/work/curation.json 后：
python3 SKILL_DIR/scripts/evidence_library.py check \
  --input /input --work /app/work --output /app/output

python3 SKILL_DIR/scripts/evidence_library.py finalize \
  --input /input --work /app/work --output /app/output
```

`check` 发现收录门槛、证据行定位、关系或维护闭环错误时退出 1；用法、IO 或 JSON 错误退出 2。`finalize` 将未过门槛的正式候选自动移入待补证表并追加变更记录，存在原始门禁错误时结果标为 partial，保留原始 `curation.json` 供审计。关系或维护错误不会伪造术语降级，但会使结果诚实标为 partial。不得为追求零错误而删除失败记录。

## 语义工作流

### 1. 读取与来源身份解析

1. 逐字记录领域、子方向、概念范围、数量目标、网络条件和实际输出契约。数量目标是上限约束而非凑数指标。
2. 读取 `sources.json` 及对应来源卡，记录实际阅读范围。未提供记 `missing`；存在但未读取记 `unread`；访问失败记 `access_failed`；仅当语境确实不对应时记 `concept_mismatch`。
3. 用规范化 DOI、PMID 或其他文献标识识别同一论文的不同入口。保留一个规范 `source_id`，其余入口以 `canonical_source_id` 指向它；证据只能引用规范来源。标题相似本身不足以合并。
4. 每条来源记录版本、材料类型、短摘录权利说明和本地卡片 SHA-256。没有全文时只声明实际读到的摘要、章节或卡片，不推断未读内容。

### 2. 建立候选概念，而非抽取词频

对每个主题寻找能够表达**定义、机制、分类或可辨识方法用途**的语境。一个候选至少记录中文、英文、子方向、定义、使用边界、别名和证据 ID。遵守 [adjudication.md](references/adjudication.md) 的概念同一性规则：

- 词形共现、上下义词、仪器输出与方法名称不能自动互译。
- 同一概念的全称、缩写和可接受变体归入一个稳定 `term_id`；合并必须保留去向和理由。
- 上下义词、相邻过程和仅材料特异的用法分别建条或进入待补证，不能为减少重复而合并。
- 对上下位、类型、方法用途和计算依赖建立有证据的关系边；关系目标必须存在，禁止同义双条和层级环。方法名、输出量与研究对象不得因主题相关而互连。
- 中文译名优先由中文原文核名；若只是整理者规范名或变体，必须明确标识，不得声称译名逐字出自未核读的中文文献。

### 3. 逐条建立证据边

每条证据包含 `evidence_id`、`term_id`（或 `term_ids`）、`source_id`、真实原文短引文 `quote`、具体 `locator`、`quote_span` 和实际 `reading_scope`。引文从来源卡逐字复制，不翻译、不凭记忆重写；脚本只允许 Unicode NFKC 与空白归一化，并验证引文确实位于声明的行范围。

证据必须共同支持条目定义与边界。仅能证明术语出现的引文不足以收录。对摘要-only、访问受限或概念有争议的对象，在 `pending` 写明缺少什么、下一步补什么；不得伪造页码、DOI、中文原句或全文阅读记录。

### 4. 三类公开任务

- **C01 旧表审核**：保留输入旧表及稳定 ID；逐项给出保留、修订、合并或待补证结论。不得把主办方模拟旧表写成自己的既有成果。
- **C02 原始材料建表**：从 `brief.json` 与来源卡形成候选，不假定存在标准答案表。离线运行不得声称已联网检索。
- **C03 维护**：读取旧表、旧证据和 `change-requests.json`；每项请求在 `changes.json` 记录 `subject_ids`、`before`、`after`、理由和证据。before 必须与冻结旧表一致，after 必须与最终产物一致；合并写 `lineage`，保留目标 ID、所有旧词形和被合并 ID 的去向。受限来源不得导致静默删除。旧证据逐条核验后原样保留，不把“引文存在”当作“旧中英对应正确”。

### 5. 门禁与交付

将语义结果写入 `/app/work/curation.json`，字段见 [schema.md](references/schema.md)。先运行 `check` 修复真实错误，再运行 `finalize`。检查输出中的计数、证据关联、待补证原因、来源去重、变更前后值和 `result.json` 契约字段。`summary.md` 只报告本次实际完成的范围与限制。

## 示例

- `examples/synthetic/`：**合成示例**，含重复来源、别名合并、稳定 ID 闭环和错误引文自动降级；不是实际文献成果。
- `public-task/`：实际离线公开建表任务，使用完整读取的 IUPAC 技术报告、两篇原始研究短摘录及中文核名材料；14 条正式术语、1 条待补证、10 条关系。新增孔、孔宽、H1 型回滞环和表面覆盖度，不使用字段堆凑增加覆盖。`input/` 是冻结输入，`work/curation.json` 保留语义整理，`output/` 是脚本真实生成结果。
- `maintenance-task/`：审核明确标注的模拟脏旧表及其内嵌真实证据，实际执行总孔容/微孔体积拆分、介孔重复行合并、单层容量中英纠错、回滞环新增、DOI 归并和 t-plot 补证提升；MP 法与缺少通用定义的孔径分布保留 pending。结果为 15 条正式、2 条待补证、11 条关系，9/9 请求及全部目标闭环，6/6 旧证据通过原文行定位核验。

两者都是在主办方数据集不可取得时建立的自备任务，不冒充官方 C01–C03 复跑。

本地重跑公开任务：

```bash
python3 scripts/evidence_library.py init --input public-task/input --work public-task/work --output public-task/output
python3 scripts/evidence_library.py check --input public-task/input --work public-task/work --output public-task/output
python3 scripts/evidence_library.py finalize --input public-task/input --work public-task/work --output public-task/output
```

回归与确定性检查：

```bash
python3 scripts/test_evidence_library.py
```

12 个测试覆盖错误行定位、未知关系目标、同义双条、层级环、关系证据、伪造 before、请求目标遗漏、请求动作未闭环、合并词形丢失、旧证据核验与保留、动态输出契约和重复运行逐字节一致。合成负例的 `check` 预期退出 1，`finalize` 预期为 partial 并自动降级。

## 异常处理

- 缺输入或 JSON 损坏：写出能确定的早期 `result.json`，报告阻断，不生成术语。
- 来源卡缺失、读取失败或引文不匹配：相关候选进入待补证；保留证据和失败原因。
- 同一 DOI 多入口但未指定规范来源：暂停相关收录，先修复来源身份。
- 术语表面重复：核对概念后合并并写变更，或说明并非同义；不得直接删行。
- 数量未达到目标：按实际证据交付，不补造条目。
- 人工修订：先保留原始 `curation.json`，另存修订版并在 `changes.json` 记录；当前示例未做未记录的人工覆盖。
