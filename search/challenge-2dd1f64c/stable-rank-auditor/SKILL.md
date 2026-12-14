---
name: stable-rank-auditor
description: 用于固定候选文献集的可复算智能排序与 top-k 复核。将语义评级、显式权重、版本家族选择、完整平局块、五种留一维度敏感性和边界复核队列交付为可运行结果，适合关键文献必须靠前、预印本/正式版本不能重复占位、顺序与 k 值需要独立复算的任务；不用于数据库召回评估、研究质量评分或把扰动稳定性解释为筛选准确率。
---

# stable-rank-auditor：排序稳定性与复核队列

## 任务边界与重心

本 Skill 解决“关键文档排在哪里、这个顺序是否稳定”的下游问题。它不采用第一套工作的 facet 闸门数据模型，也不做字符偏移工程。Agent 对每条题录给出整体角色与五个优先级维度，脚本完成版本归并、透明计分、显式 top-k、平局审计、留一维度扰动和复核队列。所有候选始终保留，范围仅限有限输入快照。

## 输入、环境与产物

- 实际输入：`/input/case.json`、`/input/task.md` 和任务提供材料。不得将 fixture 标注当作相关性答案。
- 中间文件：`/app/work/ratings.json`；最终文件：`/app/output/result.json` 与 `/app/output/priority_audit.md`。
- 仅依赖 Python 3 标准库；安装后的脚本通常为 `/skills/weekly-skill/scripts/priority_audit.py`。
- `result.json` 回显实际 `case_id`，并覆盖原 `output_contract` 的每一个字段。不能生成的字段显式为 `null` 并使状态为 partial。

## 运行步骤

先不调用模型生成全记录 pending 的保底结果、模板及可审计报告：

```bash
python3 /skills/weekly-skill/scripts/priority_audit.py \
  --case /input/case.json --work /app/work --output /app/output
```

阅读研究问题、任务里的 k 值与全部题录，按 `/app/work/ratings.template.json` 和本 Skill 的合成示例填写 `/app/work/ratings.json`。通常一次批量评级即可；必须读完所有候选后再确定 k、家族与分数。先阅读 `references/ranking-contract.md` 中 0–3 维度、角色修正、版本和敏感性定义，避免凭标题词面给高分。

```bash
python3 /skills/weekly-skill/scripts/priority_audit.py \
  --case /input/case.json --ratings /app/work/ratings.json \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/priority_audit.py \
  --case /input/case.json --work /app/work --output /app/output --validate
```

时间不足时保留第一阶段 partial，不得把示例 ratings 复制到正式案例。

## Agent 判定要求

1. 每条记录给 `direct`、`indirect`、`none` 或 `unclear`，并指定 `core_evidence`、`method_reference`、`background` 或 `unassigned`。直接核心证据与间接方法参考必须通过类别与角色双重区分。
2. 五维只反映本研究问题的阅读优先级。0–3 的每个非常规取值在 rationale 中解释；摘要未写不能反推研究未做。
3. 每条记录保留自身 title/abstract 的逐字引文和理由。引文无效时不补造，复核队列会显式提示；脚本不会把引文存在误称为语义正确。
4. 先根据 DOI、标题、作者、摘要及输入关系建立 `families`，再选 canonical。预印本和正式版本只占一个独立 top-k 席位，但所有版本仍出现在完整结果。
5. `k` 从用户/任务复制；未指定才可用默认 3 并注明来源。不得看到结果后调 k 或权重以迎合预期论文。
6. 对敏感性变化和截断边界记录进行第二轮人工阅读（由当前 Agent 执行，不宣称外部人工评审）；有证据才修改 ratings，然后完整重跑。

## 结果内容

`result.json` 包含：全记录 `screened_records`、完整 `ranking`、`top_k`、显式 `k_policy`、归一化权重、版本家族、同分块、五情景 `sensitivity_report`、复核队列、来源登记、汇总、状态、不确定性、变更和遗漏说明。`priority_audit.md` 是便于直接阅读的排序表与扰动清单。

排序不是单一线性分数：先按 direct keep、indirect keep、pending、exclude、duplicate_version 分层，再按公开公式、reporting、元数据完整度和 record_id 确定性排序。相同层与分数构成 `tie_groups`，即使通过后续键呈现先后仍保留并列事实。

## 异常与诚实状态

- 无 ratings：所有输入记录均有占位项，状态 partial；top-k 为空，不以任意默认排序冒充语义完成。
- 缺失/重复 record_id、未知家族成员、家族重叠或已评级记录缺少有效题录引文：登记错误并保留可计算部分，状态 partial。
- 空候选、摘要/年份缺失、接口或权限异常：仅声明实际限制，不生成文献或元数据；有限快照之外不作召回保证。
- k 大于独立 keep 数：输出全部合格代表并报告空位；重复版本不补位。
- 大量同分：公开 tie_groups 和确定性 tie-break，不把微小随机差伪装为相关性差。
- 审计失败时退出非零；修复 ratings 后重跑，不直接编辑结果中的分数。

## 自查与解释边界

通过条件：audit PASS；输入数等于唯一输出 record_id 数且等于完整 rank 数；每个分数按公开权重复算一致；top-k 无重复版本；每个契约字段存在；相同 case/ratings 重跑产物逐字节一致。`top_k_stability_ratio` 只总结五种指定扰动，不是准确性或统计置信度。`examples/` 为完全合成的功能示例，其排序、敏感性数值和理由均不是正式案例结果或对照实验。
