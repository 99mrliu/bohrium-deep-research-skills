---
name: evidence-gatekeeper-final
description: 面向固定候选文献快照的相关性筛选与可解释排序 Skill。把研究问题编译为人群、干预/暴露、方法、结局、时间判据，以逐条题录证据计算 keep/pending/exclude 与 direct/indirect/none/unclear；同时提供显式 top-k、稳定平局规则、版本族去重、字符级证据回链、冲突保留和确定性敏感性复核。适用于标题/摘要层面的全记录初筛，不用于实时数据库检索、全文系统综述或把自报标签当答案。
---

# evidence-gatekeeper-final：判据闸门与可解释排序

## 任务边界

只筛选实际输入的有限候选快照，逐条覆盖，不补造文献，不声称快照外召回。Agent 负责读懂研究问题和题录语义；脚本负责机械校验、标签计算、完整排序、版本族、top-k、冲突/不确定性记录和契约装配。`fixture_note`、查询词、冲突意见和预期标签说明均不得当作答案。

## 文件与调用

仅依赖 Python 3 标准库。读取 `/input/case.json`、`/input/task.md` 及实际材料；工作区 `/app/work`，最终 `/app/output`。脚本在安装后通常位于 `/skills/weekly-skill/scripts/criterion_gate.py`。

先运行无判定保底，立即得到全 pending 的 honest partial 与模板：

```bash
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --work /app/work --output /app/output
```

阅读模板、研究问题和每条题录，将完成的判据与全记录判定写入 `/app/work/assessments.json`，然后重跑：

```bash
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --assessments /app/work/assessments.json \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/criterion_gate.py \
  --case /input/case.json --work /app/work --output /app/output --validate
python3 /skills/weekly-skill/scripts/selftest.py
```

判定格式见 `examples/input/assessments.json`，语义规则见 `references/criterion-semantics.md`。通常一次批量语义判定即可；若逐条阅读，分批保存后合并为一次脚本输入，不为每篇重复生成全套输出。

## 判定与证据契约

1. 从实际问题编译 `required_facets`，只能使用 `population`、`intervention`、`method`、`outcome`、`timeframe`；不得添加未声明的年份、语言、期刊或设计限制。没有必需判据时不能产生 direct keep。
2. 每个 facet 使用 `match`、`mismatch`、`unknown`、`not_applicable`。前两者必须附本条 `title` 或 `abstract` 的逐字引文；脚本回写字段、字符起止偏移和 locator。引文存在不等于语义正确，`note` 必须解释映射。
3. 标签由规则计算：证据缺陷→pending；未解决冲突→pending；明确必需条件不匹配或显性排除→exclude；必需信息缺失→pending；direct 且全部必需条件匹配→keep；indirect 且至少一个必需条件匹配→keep，但不得冒充直接证据。自报 `relevance=none` 与已匹配必需条件矛盾时保持 pending。
4. 冲突使用 `conflicts` 列表，每项含 `issue`、`supporting_evidence`、`opposing_evidence`、`resolution`、`unresolved`；两条证据都必须是本题录的精确引文。无法在题录内解决时 `unresolved=true`，不宣称已完成人工裁定。
5. 每条输入恰好输出一次。无原生 ID 时生成稳定 ID；相同来源 ID 的后续实例使用 `~2` 等后缀，原元数据不改写。

## 版本族、排序与 top-k

- 可在 `families` 中显式列出同一研究的多个报道，必须给出至少两个已知 `record_ids`、`canonical_record_id`、`relation` 和非空 `basis`。不凭相似标题推断。
- 脚本还会机械识别“规范化 DOI + 规范化标题完全相同”的导出。代表优先 relevance、必需条件匹配数、发表阶段、元数据完整度和稳定 ID；预印本不会压过发表状态未知的记录。
- 重复导出不消失：保留原 `screening_label` / `screening_decision_basis`，`version_status=duplicate_version`，不占独立 top-k 名额。
- 全部记录按 keep/direct → keep/indirect → pending → exclude → duplicate_version 排序。优先级分数为必需 facet 的 `match=2, unknown=1, mismatch/not_applicable=0` 等权归一化；同分依次比较匹配数、置信度、必需证据覆盖率、record_id。分数只表示初筛关注顺序，不是研究质量、效应量或校准概率。
- k 依次读取实际案例的 `requested_top_k` / `top_k` / `k`，再读取 assessments 的 `k`；都未提供时 k=0，不发明截断。超量时钳制并记录 `unfilled_slots`。
- `sensitivity_report` 对每个必需 facet 做留一维排序扰动，标签和版本族固定；没有非空 k 时稳定性比率为 null。它不是准确率或基准分数。

## 输出与异常

- `/app/output/result.json`：实际 case_id、全记录筛选、判据、决策账、排名、top-k、k 策略、版本族、平局组、敏感性、复核队列、查询/来源、输入指纹、汇总、状态、不确定性、变更和遗漏说明，以及原 `output_contract` 的全部字段。
- `/app/output/criterion_ledger.json`：逐条判据、证据、冲突与来源账。
- `/app/output/screening_report.md`：可读的完整排名、敏感性和复核队列。
- `/app/work/assessments.template.json`：完整候选模板；保底运行也更新。`assessments.json` 不放入最终结果目录。

案例 JSON 不可解析时非零退出且不生成虚构结果。候选为空、材料缺失、接口/权限失败时保留已读部分并写明限制。判定缺失、未知/重复 record_id、无效引文、冲突未决、版本族缺陷和无法产出的契约字段都显式登记，并使状态为 partial。摘要缺失不等于排除；只有题录内可确认的冲突才终端排除。脚本的机械校验不替代最终逐条语义复核。

## 自查与限制

`--validate` 必须 PASS；候选数、唯一 record_id 数和排名数一致；所有 match/mismatch 引文可回到对应题录及字符偏移；unknown 与未解决冲突进入 pending；重复导出仍可见且不占 top-k；契约无静默缺字段；partial 未完成项可定位。`selftest.py` 覆盖正常路径、空集、保底、无效引文、冲突、矛盾标签、版本族、k、平局、乱序、确定性和坏 JSON。

本 Skill 只做有限快照的标题/摘要初筛，不执行数据库接入、全文数据提取、质量评价或正式系统综述。`examples/` 全部为合成接口示例，不是平台固定案例、标注白板或效果证明。
