---
name: evidence-gatekeeper
description: 面向固定候选文献快照的相关性筛选 Skill。先把研究问题编译成研究对象、干预/暴露、方法、结局、时间与显性排除判据，再以逐条题录证据计算 keep/pending/exclude 和 direct/indirect/none/unclear，特别适用于需要避免关键词误纳、区分摘要未报告与明确不匹配、保留逐 facet 复核依据的任务；不用于实时数据库检索、全文系统综述或已有人工标签的简单格式转换。
---

# evidence-gatekeeper：判据编译与语义闸门

## 核心任务

只对实际输入的有限候选集作全记录筛选。关键产物是 `criterion_set` 与逐 facet 决策账。脚本负责覆盖检查、证据存在性检查、确定性标签计算、简单排序与契约装配；Agent 负责研究问题解释和题录语义判断。不得把 `fixture_note`、冲突意见或预期标签说明当作答案。

## 输入、目录与依赖

- 读取 `/input/case.json` 和 `/input/task.md`，以及任务实际提供的材料；不可凭领域标签补造内容。
- 工作文件写入 `/app/work`，最终结果写入 `/app/output`。
- 仅依赖 Python 3 标准库。通过当前 Skill 的相对路径定位 `scripts/criterion_gate.py`，安装后通常为 `/skills/weekly-skill/scripts/criterion_gate.py`。
- `result.json` 必须含实际 `case_id` 和原 `output_contract` 的全部字段。已知语义别名由脚本映射；确实无法产出的字段保留 `null` 并在 `status.incomplete` 说明。

## 标准调用（先保底，后判定）

在 64 次模型请求、900 秒预算内，先用一次脚本生成全 pending 的 partial 与模板，不调用模型即可保底：

```bash
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --work /app/work --output /app/output
```

随即阅读 `/app/work/assessments.template.json`、实际研究问题和每条题录。将完成后的判据与全部候选判定写为 `/app/work/assessments.json`，格式与 `examples/input/assessments.json` 一致。通常一次批量语义判定足够；如逐条阅读更可靠，可分批写文件，最终合并为一次脚本输入，不要为每篇重复生成整套输出。

重跑并自动校验：

```bash
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --assessments /app/work/assessments.json \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --work /app/work --output /app/output --validate
```

## 判定契约

1. 先读 `references/criterion-semantics.md`，将用户明确限制编译成 `required_facets`、facet 定义和排除规则；禁止添加未声明的纳排条件。
2. 每条记录对每个 facet 使用 `match`、`mismatch`、`unknown`、`not_applicable`。前两者必须附该记录 `title` 或 `abstract` 的逐字子串及字段名，并另写语义说明。
3. 自报 `relevance` 不决定标签。明确必需条件冲突才 exclude；必需信息缺失进入 pending；direct 仅在所有必需条件明确匹配时成立；indirect 保留方法/机制等有限用途，不能混作直接证据。`none` 与已匹配必需条件并存时保留 pending 复核，不能据此静默排除。
4. 每条输入恰好输出一次。无原生 ID 时生成稳定 ID，重复来源 ID 用实例后缀区分，原元数据不覆盖。
5. 冲突在 rationale 与 uncertainty 中保留。没有证据支持的人工一致性、外部召回或全文结论不得写入。

## 简单排序与显式 top-k

排序固定为 keep/direct → keep/indirect → pending → exclude；组内按必需条件匹配数、Agent 置信度、稳定 record_id 排序，不计算研究质量或复合审计分数。只有案例或 assessments 明确给出整数 k 时才生成 `top_k`，且只从 keep 中取前 k 条；k 缺失时为 0，负值钳为 0，pending 不补位。每条 top-k 保留总体排名、判定依据、置信度和匹配条件的逐字证据。案例未要求 k 时不得自行补造截断。

## 输出

- `/app/output/result.json`：案例标识、判据、全记录 `screened_records`、`decision_ledger`、`ranking`、`review_queue`、查询与来源记录、汇总、状态、不确定性、变更和遗漏说明，以及契约要求的其他字段。
- `top_k` 与 `k_policy`：仅显式 k 下的可解释截断；`ranking_policy` 公开完整平局规则。
- `/app/output/criterion_ledger.json`：便于逐条复核的判据和证据账。
- `/app/work/assessments.template.json`：覆盖完整候选集的判定模板；生成保底结果时也会更新。
- `/app/work/assessments.json`：Agent 的实际语义判定，不放进最终结果目录。

## 异常与诚实 partial

- 案例 JSON 不可解析：脚本退出非零，不生成虚构文献；若题面仍可读取，应在结果中说明输入无法完成。
- 候选为空、材料缺失、接口或权限失败：保留空结果或已读部分，写明相应限制；不要拿示例填充。
- 判定文件缺失：全部 pending 且 `status.state=partial`。判定缺项、未知 record_id、重复判定、证据缺失均显式登记；未知 record_id 按稳定 ID 排序，保证跨进程字节确定性；case_id 不匹配时退出非零且不写结果。
- 判据为空、不是对象或 required_facets 不是列表：所有已提供判定保持 pending 并标记 partial，不能自动套用默认条件得到 keep。非法 facet 同样登记为判据缺陷；重复的合法 facet 只计一次。
- 摘要缺失不等于排除。能确认的直接冲突才排除；其余结果保留 pending 和具体未知 facet。
- 输出脚本对 `match` / `mismatch` 引文作机械存在性校验，但不宣称它已经验证语义解释；最终仍须逐条阅读 rationale。

## 适用范围与自查

适用于标题/摘要层面的有限候选相关性判断，不执行数据库接入、全文数据提取或正式系统综述。自查必须满足：脚本 validation PASS；候选数、唯一 record_id 数、ranking 数一致；所有终端决定可回到本题录证据；所有 unknown 均进入 pending；`output_contract` 无静默缺字段；partial 的未完成项可定位。`examples/` 是完全合成的接口示例，不是平台正式案例、标注白板或效果证明。

## 本地回归

```bash
python3 tests/test_gate.py
```

34 项标准库测试覆盖保底、空集、证据缺陷、缺失信息、明确冲突、空/畸形判据、矛盾标签、显式 k、平局、重复 ID、异常输入、跨哈希种子确定性、非法/重复 facet 和逐字节确定性。测试只使用合成数据，不代表正式案例准确率。
