---
name: versioned-evidence-audit
description: 用于科研实验方案的上游证据真实性审查、逐版本 16 项可行性复核和引文可核验比较，尤其适合同一 case 含多个候选版本、设备/采购/样本/伦理材料及 output_contract 的任务。通过真实来源注册、原文 quote/JSON Pointer 校验、SHA256、六状态与硬门槛规则生成七类证据矩阵、逐版本 blocker/条件差异、audit_result.json 和完整 result.json；未报告不当作满足，不打总分、不按问题数量选最佳版本。
---

# Versioned Evidence Audit

## 目标与边界

把“某版是否可开工”落实为**可回到上游材料复核的判断**，再只根据同一检查项的状态与证据变化解释版本差异。重点不是再写一份通用实验设计清单，而是防止：引用不存在、把提取文本当 PDF 页图、把申请中当已批准、用领域惯例补阈值、只审最新版、或以条件数量排名。

适用于假设与变量、对照、设备材料、时间成本与样本、有限参数域、风险异常、伦理安全合法性约束的方案审查。本 Skill 不执行实验、不替专家作审批、不验证文献外部真伪、不声称上游文件内容真实，只验证**所引文字确在指定输入来源中且判断链被完整记录**。科学语义、算术和冲突含义由 Agent 按 case 材料审查。

## 输入、输出与运行约束

输入为 `/input/case.json`、`/input/task.md` 和实际材料；从 case 读取 `case_id`、`output_contract`、候选版本、有限参数域、资源/价格/预订合同及显式硬阈值。字段名不能只靠猜，需阅读实际结构。工作文件放 `/app/work`，最终文件放 `/app/output`。脚本仅用 Python 标准库，可从任意 cwd 调用。

预算为 900 秒/64 请求时，先保全 partial，再集中阅读与判定，避免反复逐条调用脚本：

1. 约 10% 时间读 task/case/契约、建立材料清单并 init；
2. 约 20% 提取与索引来源，固定版本顺序和 locator；
3. 约 45% 一次性逐版完成 16 项判断、算术及 contract_results；
4. 约 15% finalize 与修复校验错误；
5. 余量抽查证据、版本差异和最终字段。长材料优先索引相关章节，但不能把局部阅读写成全覆盖。

最终固定生成：

- `evidence_matrix.md`：每版完整七类/16 项、引文、gate、finding、显式开工条件；
- `version_comparison.md`：相邻版本同 check_id 的状态/证据差异、新增与解除 blocker、仍存条件、有证据的选择建议；
- `audit_result.json`：机读判断、有效 gate、来源 SHA256、比较和契约字段来源；
- `result.json`：原 output_contract 全字段，加 `case_id/status/sources/uncertainty/change_record`。

## 严格工作流

### 1. 先读契约并尽早写 partial

通读 task、case 和材料目录，识别版本 roster、契约字段类型、case 自己的 hard_gates/gate_overrides/hard_thresholds。不要把检查库或领域经验中的数值当普遍阈值。

```bash
mkdir -p /app/work/evidence-root /app/output
cp -R /input/. /app/work/evidence-root/
python3 /skills/weekly-skill/scripts/evidence_audit.py init \
  --case /input/case.json \
  --output /app/output
```

init 立即写 `status=partial` 的 result.json，含全部契约字段及诚实占位。后续异常时不能删除它或改成成功。

### 2. 建立来源清单与版本索引

在 `/app/work/audit.json` 先登记实际读取的 sources，再为每版建立章节、表行、参数域、资源记录和审批状态的 locator 索引。一个 `source_id` 只对应一条登记；path 必须在最终 `--input-root` 内。正式运行使用 `/app/work/evidence-root`：原始输入保持只读，只把实际材料复制到工作根；材料很多时可仅复制拟引用的原文件并保持相对路径。最终统一使用：

```text
--input-root /app/work/evidence-root
```

- **PDF**：用环境实际提供的 PDF 工具读取真实 PDF，将提取文本存为 `/app/work/evidence-root` 内可引用文本，不改写 `/input`；sources 项同时填 `extracted_from` 工作根内原始 PDF 副本的相对路径，locator 写 `page N`。保留 `=== Page N ===` 独立页标记可让脚本进一步核对页内 quote。提取文本不是原文页图，不据提取层虚构版面、印章或图像内容。
- **文本/JSON**：quote 必须逐字连续摘取；只允许连续空白差异。JSON Pointer 用 `/path/0/value` 或 `#/path/0/value`，quote 必须位于该指针值内。
- **来源不足**：不登记未读文件，不用网页摘要代替实际原文，不把方案自称的批件编号当成独立批准证明。脚本记录 SHA256 是为了固定本次审查字节版本，不等于外部认证。

若无法确定全部版本，回到 case 和材料索引核实；不可只审最新版。保留 case 中版本顺序，并在每版填 `readable` 与 `coverage_complete` 的真实值。

### 3. 逐版完成 16 项原子判断

阅读 `references/checks.json` 和 `references/audit_schema.md`，对**每一版**填写 H1/H2、C1/C2、E1/E2、T1/T2/T3、P1/P2、R1/R2、S1/S2/S3。每条有全局唯一 `judge`（建议 `plan_id-check_id`）、`plan_id/check_id/status/finding/evidence`。

状态只能为：

- `satisfied`：证据明确满足本案要求；
- `violated`：证据明确违反本案要求或显式硬阈值；
- `missing`：在写明的方案检索范围内未报告；
- `unknown`：有相关内容，但材料不足以判定；
- `conflicting`：至少两处不同证据冲突；
- `not_applicable`：有证据证明不适用，而不是“没写”。

satisfied/violated/not_applicable 至少一条可定位引文，conflicting 至少两条；missing 填 `search_scope` 与 `absence_note`，unknown 填 `explanation`。所有非 satisfied/NA 都填 `condition.action/owner/acceptance_criterion`。missing/unknown 的条件不能只有“进一步确认”，要写成补哪份材料、由谁完成、达到什么可观察标准。

数值检查要保留复算过程：T1 列步骤与依赖，T2 列单价×数量及币种，T3 对样本量、重复、保存和批准时序，P1 对有限域**逐成员**判断，P2 对容差和参数依赖给出来源。脚本校验结构与引文，不替 Agent 证明算术或科学语义。

### 4. 比较证据，不打分排名

版本差异仅来自同一 check_id 的 status 与 evidence。注明硬 blocker 的新增/解除及仍存条件。文本变了但判定不变时写 `version_notes`，不要凭措辞变化制造“改善”。

如有版本选择建议，在 `recommendation` 填 `selected_plan_id/rationale/evidence_judges`，至少引用所选版的一条已核实 judge；不可推荐 infeasible/undetermined 版本。没有证据就留 null。未填时脚本只保守识别“唯一 feasible”版本，不按缺失数、风险数或总分选最佳。

### 5. 填契约并 finalize

按 case 的 output_contract 在 `audit.contract_results` 填精确字段和真实值，保留类型与嵌套结构。常见字段缺失时脚本可从审查结果安全映射，但明确值优先；无法映射的字段保留 null/[]/{} 并列 uncertainty，运行状态为 partial。详见 `references/verdict_rules.md`。

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py finalize \
  --case /input/case.json \
  --audit /app/work/audit.json \
  --input-root /app/work/evidence-root \
  --output /app/output
```

finalize 严格检查 source_id/plan_id/judge 唯一性、16 项×每版覆盖、证据数量、路径边界、quote 原文、JSON Pointer、PDF 页定位及契约类型。任一错误非零退出并保留失败原因；修复 audit 后重跑，不可绕过校验。版本为 infeasible 不代表运行失败：审查和契约完整时 result.json 可 success。方案不可读或覆盖不全则该版 undetermined、运行 partial。

## 异常分别处理

| 情形 | 正确做法 |
|---|---|
| 缺页、提取失败或方案不可读 | 受影响项 unknown/missing，记录页码范围与缺口；`readable=false` 或 `coverage_complete=false`，不得给 feasible。 |
| 超长文档 | 索引全部版本及七类相关章节，记录未覆盖页段；不能声称全文覆盖。必要时保留 partial。 |
| 参数缺失 | missing，并给具体参数表补件与验收条件；不套经验值。 |
| 设备型号/附件/精度/可用性不明 | E1 按实际为 missing 或 unknown；不能用通用设备名替代能力证据。 |
| 伦理审批未定 | S1/S3 不得 satisfied；区分未报告（missing）、已有申请但状态不足（unknown）、违反明示开工要求（violated）。 |
| 两处材料冲突 | conflicting，并列双方 quote/locator；不能悄悄选一个版本。 |
| 批次、流失、故障未覆盖 | R2 按检索结果 missing；有异常段但不足以判断是否覆盖本案时 unknown。 |
| finalize 失败 | 读 stderr 的具体 judge/evidence/contract 路径，修复后重跑；保留 partial，不制造成功。 |

## 最终自查

1. 读四个最终文件，确认每版 16 项、七类齐全，版本顺序与 case 一致；没有遗漏某版或重复 judge。
2. 抽查至少一条 satisfied、一条 violated/conflicting、一条 missing/unknown：引文强度、状态含义和 condition 是否一致；算术是否可复算。
3. 确认版本差异只由同 check_id 状态/证据产生，blocker 与 gate 一致，选择建议有 judge 支撑。
4. 递归核对 output_contract：无凭空默认值，无类型错配，契约占位均在 uncertainty；保留 case_id/sources/change_record。
5. 正式结果不得写“合成示例”，不得复制 examples 的方案、编号或结论，不得声称已验证正式案例或取得任何评分。

`examples/` 仅提供明确标注的合成两版接口示例；正式任务始终从实际 `/input` 重新审查。
