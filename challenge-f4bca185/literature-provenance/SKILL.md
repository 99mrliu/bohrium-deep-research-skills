---
name: literature-provenance
description: >-
  原文证据裁决门：阅读真实文献与逐行抽取记录，将确认、纠错、上下文冲突和未报告判断绑定到可验证 quote、来源 SHA-256、定位、原始行哈希与规则，再生成可统计表、冲突表、复核队列、变更记录和覆盖报告。适用于文献数据清洗标准化、来源追溯、单位换算审计、缺失/冲突处置；不用于无来源自动补值或跨实验条件合并。
---

# Literature Provenance：原文证据裁决门

本 Skill 的核心不是通用“行谱系”或大单位字典，而是 **Agent 语义裁决 + 脚本证据门控**。每个输入行独立裁决；原文不支持就不发布规范值。

## 触发

满足任一情形时使用：

- 用户要求清洗文献抽取表，同时保留原文 quote、页码/段落/图表/字段定位、行级来源和变更记录。
- 需要逐行区分“确认、可解释纠错/换算、上下文或科学冲突、未报告/未知单位”。
- 需要可统计数据表与 conflict register、review queue、evidence coverage 一起交付。
- 需要检查摘录是否真在所引来源、单位换算是否保留 raw value/rule/formula/precision。

## 不触发 / 停止自动裁决

- 只做一般文献综述、无逐行抽取记录或无来源回溯要求。
- 只做格式美化、翻译或摘要，不涉及数据值裁决。
- 要求根据相似物质、相邻条件、单位一致或数值接近来补值/合并。
- 要求把不同温度、压力、样品、实验组、来源上下文合成一个“代表值”。
- 要求用单位换算选择科学冲突的赢家，或猜未知单位、把缺值当 0。
- 无可用原文/精确提取文本时，不声称 quote 已验证；交 honest partial。

## 默认运行契约

平台默认：

- 原始输入：`/input/case.json`；原始任务：`/input/task.md`。二者及 `/input` 中实际论文/表格才是事实依据，不能从领域标签或示例猜答案。
- 支持嵌套 JSON、CSV、TSV 原始记录。JSON case 会保留其 `case_id`/`output_contract`，并按路径排序补读同目录 CSV/TSV（排除 work/output）；也可用 `--case` 显式指定单表并用 `--case-id` 提供输入标识。来源注册表用 `--sources`。
- 中间文件：`/app/work`，尤其是 Agent 编写的 `/app/work/reconciliation.json`、可选 `/app/work/sources.json` 和行身份 manifest。
- 最终文件：`/app/output`，必须含 `result.json` 及下列可审计 artifacts。
- 脚本位于本 Skill 的 `scripts/reconcile.py`，仅 Python 3 标准库、无网络、无第三方依赖。所有参数都有显式 CLI 形式。
- 不把示例当正式答案；`examples/` 全部为合成材料。

## 必须执行的流程

### 1. 先读实际材料并立即落 honest partial

读取 `/input/task.md`、`/input/case.json` 和其引用的实际文件。确认 output_contract、记录边界、字段/目标单位、来源与实验条件。设 `SKILL_DIR` 为当前安装的 Skill 根目录，然后先运行：

```bash
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/reconcile.py" \
  --case /input/case.json \
  --task /input/task.md \
  --reconciliation /app/work/reconciliation.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --manifest /app/work/input_row_manifest.json
```

若 reconciliation 尚未存在，脚本仍写出 partial `result.json`、逐行空值、review_queue 和 validation，退出 2；这是预期接管点，不是成功，也不要停在无产物状态。若输入本身无法解析，立即在 `/app/output/result.json` 保留 case_id（若已知）、`status="partial"`、原因、sources、uncertainty、change_records、artifacts、unresolved，再人工修复输入路径或格式；不得编造记录。

### 2. 建立可验证来源文本

优先使用 case 内 `sources/materials/documents` 的 source_id、原始 path、sha256 与 content/text。若原论文是 PDF/图像等，Agent 应使用环境已有的实际读取/OCR 工具获取**逐字文本**，在 `/app/work/sources.json` 登记：

```json
{
  "sources": [
    {
      "source_id": "paper_a",
      "path": "paper_a.pdf",
      "sha256": "<原始文件的64位小写SHA-256>",
      "text": "<包含所有引用句的精确提取文本>"
    }
  ]
}
```

相对 path 以 `--source-root`（默认 case 所在目录）解析。原始文件可读时，脚本重算其 SHA-256；纯文本内嵌来源以 UTF-8 文本计算哈希。提取文本只是验证载体，不是预制的科学答案。quote 匹配只做 Unicode 字符串的空白归一化，不做模糊/语义匹配。无法获得原文或可靠提取文本就保留 partial 与人工接管项。

### 3. Agent 逐行裁决，而不是脚本猜科学含义

以 manifest 中每个 `row_id`、`input_row_sha256`、`source_id`、`raw_value` 为身份，写 `/app/work/reconciliation.json`。格式与条件约束见 `references/reconciliation.schema.json`，状态语义见 `references/semantics.md`。每行至少包含：

- `status`: confirmed / corrected / conflict / unreported。
- 完整行身份和原样 `raw_value`；`normalized_value` 键必须存在，不可确定即 null。
- `rule_id`：确认、纠错、冲突或未报告规则；case 有 rules 时必须命中其注册表。
- 非空 evidence：`source_id`、原文件 `source_sha256`、逐字 `quote`、具体 `locator`。confirmed/corrected/unreported 至少一条有效证据来自该行自己的 source。
- corrected 必须有 reason；换算另给 `conversion={from_unit,to_unit,factor,formula,precision}`，且 raw × factor 与规范值精确相等。不要把未经说明的四舍五入伪装成精确换算。
- conflict 必须至少两条有效证据，candidates 分别保留条件/定位，normalized=null，交人工领域复核。
- unreported 必须写 `unreported_reason`。`absent_in_scope` 仅对明确引用范围作未报告判断；`unknown_unit` 保留数字但规范值为 null。

不同条件或来源上下文不能错并；重复抽取和重复实验不可仅凭值相同合并。换算不能裁决科学冲突。缺值、不可读和未知单位均不得编造。

### 4. 证据门控、交付与诚实状态

重跑第 1 步同一命令。脚本逐项检查行覆盖、完整原始行哈希、source_id、raw value 类型和值、rule id、quote 空白归一化后的真实包含关系、source hash、locator、状态/null 约束及可选换算算术。

- 退出 0：所有行已完成有效裁决，运行 complete；仍可合法包含科学冲突、未报告和 review queue。
- 退出 2：已写 partial 输出，但 reconciliation 缺失/行遗漏/证据或契约校验失败。必须阅读 validation.json 并修复；无法修复则如实交付 partial，不能改称成功。
- 退出 1：致命输入、解析或 I/O 错误；argparse 参数错误也非零。不要用 shell 把失败强制改成 0。

最终 `/app/output`：

| 文件 | 内容 |
|---|---|
| `reconciled_rows.csv` / `.json` | 一行输入对应一行输出；raw_record/context 保留，仅 include_in_statistics=true 的确认/纠错行进入统计 |
| `evidence_ledger.jsonl` | 每条 quote 的 row/evidence/source/hash/locator、匹配与有效状态 |
| `conflict_register.json` | 候选、各自上下文与证据；resolution=null，不自动合并 |
| `review_queue.json` | 科学冲突、未报告/未知单位、缺漏和验证失败的人工动作 |
| `change_records.jsonl` | corrected 的 before/after、rule、reason、conversion、evidence；无效提议 applied=false |
| `evidence_report.md` | 状态计数、证据覆盖率、统计可用行与来源哈希 |
| `validation.json` | 行覆盖、全部机器可检问题、冲突与复核计数 |
| `result.json` | 原 output_contract 全字段、case_id、status、sources、uncertainty、change_records、artifacts、unresolved |

`output_contract` 支持 dict（含 fields/properties/required_fields 包装）、list（字符串或带 name/field/key/id 的对象）、string（JSON 字符串或换行/逗号分隔字段）。已知字段尽量按声明的 dict/list/string 类型填充。未知字段必须为 null，并列在顶层 `unresolved` 和 validation issues；不得编造结构。result 还必须有 `case_id`、`status`、`sources`、`uncertainty`、`change_records`、`artifacts`。

## 自查与边界

1. 对 output_contract 每个键检查 result 中同名键存在；未知值确为 null 且 unresolved 非空。
2. 任一 after 值都可沿 row_id → input_row_sha256/raw_record → rule_id → evidence_id → quote/source hash/locator 回溯。
3. 所有 conflict/unreported 的 normalized_value 都是 null；缺失 reconciliation 不被标成 unreported。
4. 相同输入与 reconciliation 重跑产物逐字节一致（无时间戳、随机数、网络结果）。
5. 合成示例运行方式见 `examples/RUN.md`。示例仅证明门控机制，不是官方案例、白板或正式分数。
6. 本工具不内置大单位字典、不解析 PDF、不判断科学等价、不聚合去重；这些是有意的边界。语义阅读由 Agent 完成，无法证据化的内容保持未决。
