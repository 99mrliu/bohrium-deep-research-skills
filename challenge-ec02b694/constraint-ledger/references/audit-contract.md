# 审计与交付接口

## 命令接口

```text
ledger.py bootstrap [--input DIR] [--work DIR] [--output DIR]
                    [--max-chars N] [--pdf-timeout SEC]
ledger.py verify    [--input DIR] [--work DIR] [--output DIR]
                    [--spec FILE]
```

默认分别为 `/input`、`/app/work`、`/app/output`。bootstrap 必须在 verify 前成功执行；input 只读。输出采用 UTF-8 JSON/Markdown/SVG。正常 complete 退出 0，其余非零类别见 SKILL.md。

## 文件职责

| 路径（相对 OUTPUT） | 内容 |
|---|---|
| `result.json` | 动态合同结果，早期即创建；状态与 blocker 一致 |
| `sources.json` | 输入盘点、SHA256、提取路径、限制及失败分类 |
| `evidence_spec.template.json` | 待 agent 填写的骨架，不是完整计划 |
| `evidence_ledger.json` | 每个 claim 的声明状态、机器核验状态和定位 |
| `revised_plan.json` | agent 提交的修订原值及精确十进制字段 |
| `plan.md` | 假设、变量、对照、指标、步骤、资源、成本、风险、搜索与确认项 |
| `validation.json` | domain、候选、修订、证据、章节、材料和动态字段检查 |
| `feasibility.svg` | 固定候选与修订的可行性/成本/时间审计图 |

WORK 中另存 `source_inventory.json`、`materials/*.txt`、可编辑 `evidence_spec.json`、`evidence_ledger.json`、`revised_plan.json`、`validation.json` 和 SVG。示例只交付 OUTPUT 文本，未把临时 WORK 缓存当资源。

## 结果状态

`complete` 的必要条件：

1. case_id 一致，参数域定义本身合法；
2. revised plan 的全部检查通过，base 引用按候选统一身份解析且没有重复 ID 歧义；
3. 至少一条 supported claim 精确定位通过，修订依据全部指向 verified claim；
4. 所有规划章节非空，响应指标四要素齐全；
5. 所有相关 PDF/UTF-8 材料均已提取或没有材料错误；
6. 原始 output_contract 中每个动态字段均存在，未知字段有显式 output_fields 值。

输入候选失败会被逐项记录，但不阻断一份合法修订的审计完成。complete 的 scope 固定为 `planning_and_arithmetic_only`，`scientific_validation="not_performed"`。

任一必要条件不满足则为 partial；blocker 不为空。对于缺 spec 的早期结果，允许尚无候选检查，但 failure_category 必须明确为 missing_material。

## 动态字段示例

输入：

```json
{"output_contract":{"required_fields":["case_id",{"name":"custom_note"}]}}
```

已填：`evidence_spec.output_fields={"custom_note":"基于当前材料的明确说明"}`。
未填：`result.json.custom_note={"status":"partial","field":"custom_note","value":null,"reason":"..."}`，且总状态 partial。

## 可复核性与限制

- `result.candidate_assessment[*].checks` 给出实测输入字符串对应的 Decimal expected/actual、grid index、余额和期限余额。
- `sources.json` 的 extracted/truncated 表示机器实际读取范围；哈希用于复核材料版本，不隐含论文许可或质量评价。
- 文本定位验证的是逐字包含关系，而不是自然语言语义真实性。
- 无响应观测时不构建代理模型、不给出统计置信度、不声称收敛。
- SVG 是文本图，可在浏览器检查；包内不承诺二进制 PNG。主流程输出目录由平台保留运行时产物。
- 示例 runner 会覆盖 `examples/output` 同名合成审计文件；不会写入 `examples/input`。
