# Citation–Evidence Graph：引用与事实核验 Skill

面向论文质量审查的可运行 Skill：把原子主张、稿件引文标签、来源身份/版本、精确原文证据和六维语义判断连成可回查图谱。Python 只做材料准备、哈希、精确回链、数字重算与结构校验；语义支持判断由 Agent 阅读实际材料后给出。

## 快速开始

运行环境需要 Python 3.10+；PDF 全文提取需要 `pdftotext`。将本目录安装为 `/skills/weekly-skill` 后：

```bash
python3 -B /skills/weekly-skill/scripts/prepare_case.py \
  --input /input --work /app/work --output /app/output
# Agent 阅读 case.json、task.md、提取文本，填写 /app/work/graph.json
python3 -B /skills/weekly-skill/scripts/validate_graph.py \
  --input /input --work /app/work --output /app/output \
  --result-overrides /app/work/result_overrides.json
```

最终保留 `/app/output/result.json`、`graph.json`、`report.md`、`qc.json`、`run_log.jsonl`、`snapshots/` 与 `extracted/`。退出码 0=机械校验通过；1=图谱/结果失败或覆盖面不完整；2=核心输入无法装载。

## 关键机制

- **引文身份与回链**：检查本地标签出现在稿件定位行，显式解析到唯一来源，每个被引来源都有评估，且来源快照不能与其他材料偷换。
- **证据定位**：精确子串之外，行号、起止字符偏移与起止行号必须指向同一次出现；重复文本必须用偏移唯一化。
- **身份/版本**：`verified` 必须有非占位的观测/期望标识及匹配字段；撤稿、更正、版本不明继续保留相应状态。
- **数字一致性**：按声明的单位、比较符与容差重算；每个检查回链到精确 evidence，数字冲突或不可比状态必须连到 finding/开放 uncertainty，且不能给对应主张 `supported`。
- **报告可复核**：自动生成 findings、coverage、claim/evidence 索引与结构化 `finding_backlinks`，把判断、严重度、建议、原文定位和来源快照连在一起。
- **诚实状态**：`indeterminate` 是合法的已完成结论；材料缺失、PDF 解析失败、仅摘要和未检查面均明确保留，不伪装成功。

## 回归与示例

```bash
python3 -B tests/test_regression.py
bash examples/run_synthetic.sh /tmp/cbe96f01-example
```

35 项回归覆盖正常回链、错误标签、标签未出现在稿件定位行、重复评估、歧义标签、来源遗漏、快照替换、身份占位符/标识冲突、唯一证据定位、完整区间定位、百分数/分数换算、容差、数字证据回链、冲突追踪、facet–finding 一致性及报告回链。示例全部为显式 SYNTHETIC 材料，不是正式案例答案，也不代表平台评分。

## 边界

校验通过不证明 Agent 的语义解释天然正确；它证明声明自洽、引文/材料回链存在、原文 quote 与定位一致、数字声明可重算。不得把标题、检索片段或材料缺失当作支持证据，也不得编造撤稿检查或来源元数据。
