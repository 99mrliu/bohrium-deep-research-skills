---
name: source-span-synthesis
description: >-
  用于需要证据定位、逐字引文回查、claim–evidence 审计、冲突可比性分析与有边界综合的深度研究、文献综述、系统/前瞻筛选、多来源检索、趋势分析和受限选题评估；尤其适用于固定 PDF/文本语料与补充检索结合、要求结论逐条回链原文的任务。不用于无研究问题的单篇精读、元数据或方法学专项审查、全文翻译、纯写作润色、凭标签臆测文献内容，也不把固定语料未命中当作全球无研究或完成实验的证明。
---

# Source-span synthesis

目标不是堆叠引文，而是让每条材料事实与综合结论都能回查到一个真实文本片段，并让推断、冲突、筛选和空白保留各自边界。

## 1. 触发后先固定接口

平台输入为 `/input/case.json`、`/input/task.md` 及实际材料；工作目录 `/app/work`，交付目录 `/app/output`。先读题面、`case_id`、原 `output_contract` 和材料清单，再决定任务模式。不得根据文件名或领域标签补造内容。

立即运行（脚本路径以实际安装目录为准）：

```bash
python3 /skills/weekly-skill/scripts/bootstrap.py \
  --input-dir /input --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```

bootstrap 会先写 `/app/output/result.json` 诚实 partial，再枚举真实文件、计算 SHA256、抽取文本并生成模板。全程保留原 `case_id` 与 contract 字段；之后每完成一个可交付阶段都更新结果。若 bootstrap 非零，读取 partial 和 `source_catalog.json`：继续处理可用来源，不绕过失败。

## 2. 先写前瞻协议，再按问题取证

编辑 `/app/work/protocol.json`：

1. 将问题写成可回答的研究句，明确对象、比较、结局、时间、场景和允许的来源范围；选 `review/screening/trend/proposal/mixed`。
2. 把子问题拆成可独立取证项，以 `depends_on` 标依赖，不以换关键词冒充拆解。
3. 在任何追加检索前填写来源、纳排规则与停止规则；检索式、实际返回、空结果、限流、重试和偏差写入 `search_protocol`。固定语料任务可令 `queries=[]`，但须记录实际文件枚举，不能声称检索了未访问的数据库。
4. 多来源检索时保存可访问 URL、检索日期、查询参数和返回摘要。网页/外部全文若用于逐字证据，将真实文本保存到 work，并在 `source_catalog.json` 追加新 source；不得手造 SHA256 或抽取成功状态。

## 3. 建立证据最小单元

只从已成功抽取的实际文本填写 `evidence.json`。每条 evidence 必须有：

- 唯一 `evidence_id`、已存在 `source_id`、原文逐字 `quote`；
- `locator` 中至少一种定位：真实 `page`、按空行分段的 1 基 `paragraph`，或规范化全文的 0 基左闭右开 `char_start/char_end`；
- `applicability`：人群、干预/暴露、比较、结局、随访、方法及其他限制中实际已知者。

引文可以规范化连续空白，但不能改字、改写标点或拼接不相邻句子。PDF 有 form-feed 页映射时同时填页码；纯文本没有页码就不虚构页码。数值、方向、样本、时间和否定词逐项回看上下文。

## 4. 将观察、推断和未知分开

填写 `claims.json`：

- `observation`：材料直接报告的事实，至少一条 evidence。
- `inference`：综合或外推，至少一条 evidence，并在 `premises` 明列前提；结论强度不得超过前提。
- `unknown`：无法确定时说明 `missing` 到底缺哪项数据、检索或方法信息；不得用空泛借口代替缺口。

正文中的材料事实与综合结论先成为 claim，再写入答案。`answer.claim_ids` 必须覆盖 claims 文件中的全部 ID。审计能验证结构和引文，不能代替你检查自由文本是否混入未登记事实。

## 5. 冲突必须并置，不做多数票

发现方向、大小、显著性或解释不一致时填写 `conflicts.json`，至少关联两条 claims 和两条 evidence。逐项比较 `population/intervention/comparator/outcome/followup/method`，每项给 `comparability` 和 `comparison`，说明差异能否解释冲突。

只允许 `unresolved`、`conditional_synthesis` 或 `methodological_explanation` 三类处置，并写 `bounded_conclusion`。不得按研究数量投票，也不得用“尚有争议”结束分析；无可比性时保留不同结论及各自适用条件。

## 6. 按任务模式补齐边界

- **筛选**：`screening.json` 对每条记录保留 `include/exclude/unclear` 及具体 `reason`。重复文献仍留记录，以 `duplicate_of` 和共同 `report_family_id` 表示多报告关系，不静默删记录。
- **趋势**：先界定时间窗、来源覆盖和指标口径，再比较同口径观察；检索量不等于研究质量，单年波动不等于稳定趋势。
- **选题评估**：建议只是受证据约束的候选，不写“首次”“必然创新”“已验证”。同时给出关键前提、不可行条件、所需新数据和停止条件。
- **研究空白**：`gaps.json` 必须区分 `supplied-corpus-not-found`（仅固定语料未找到）、`search-gap`（已记录检索仍未覆盖）和 `evidence-limitation`（已有研究设计/数据限制）。固定语料未命中绝不扩张为全球无研究。

## 7. 填答案、审计并保存失败现场

按 `references/schemas.md` 填 `answer.json`。`contract` 必须含原 `output_contract` 的每个字段，值非空且类型一致；主结果、证据矩阵、不确定性与 change records 不省略。然后运行：

```bash
python3 /skills/weekly-skill/scripts/audit.py \
  --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```

audit 验证跨引用、规范化逐字引文、可用的页/段/字符定位、冲突六维、筛选关系、空白类型、contract 完整性与类型，并生成：

- `/app/output/result.json`：原 case_id、原 contract 全字段、诚实状态，以及无条件存在的 research_output、sources、uncertainty、change_records、证据、claims 和变更记录；
- `/app/output/evidence_matrix.csv`：逐条 evidence 的定位、适用条件、关联 claim 与审计状态；
- `/app/output/synthesis.md`：可审阅综合、冲突、空白和筛选记录；
- `/app/output/audit.json`：错误、警告和计数。

退出码 0 才表示结构审计 success。非零时仍会保留 partial 与矩阵；阅读错误并修复，不得把缺失 contract 字段静默当成功，也不得伪造正式结果。若无法修复，保留非零诊断、可用产物和明确限制。

## 8. 交付前人工核查

确认答案没有超出证据范围，所有 claim/conflict/gap ID 已进入 answer，阴性与冲突结果未被删掉，筛选理由可逐条复查，外部检索记录与实际调用一致。脚本仅使用 Python 3 标准库；PDF 回退依赖运行环境已有 `pdftotext`，优先使用 `.parser/<原名去.pdf>.jsonl` 或同名 parser JSONL。无网络、权限不足、解析失败均如实记录，不重试成虚构成功。
