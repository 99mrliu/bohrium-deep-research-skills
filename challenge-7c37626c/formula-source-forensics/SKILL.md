---
name: formula-source-forensics
description: 对论文出版商 MathML 做结构保真解析、来源 ID/页段定位、变量定义证据核验与派生公式目录完整性审计；材料缺失时诚实报告，不做 SI 数值审计或自动推导。
---

# Formula Source Forensics

## 何时触发

用户给出论文 XML/MathML、`publisher-source.xml` 原样副本或其公式节点派生子集，并要求公式转 LaTeX、结构/符号清单、来源定位、变量定义证据、公式目录缺漏/重复/孤儿审计时触发。正式任务读取 `/input/case.json` 与 `/input/task.md`，写 `/app/work` 和 `/app/output`。

## 何时不触发

只有公式截图/PDF 而无 MathML、主要需求是数值单位复算、符号推导、科学计算或视觉 OCR 时，不声称本 Skill 能完成这些任务；可按材料给出 `partial`。本 Skill 不用图片“看起来正确”替代 XML 证据，不把 MathML 标识符 token 当成变量定义。

## 调用流程

以下命令使用 Python 3.9+ 标准库；设置 `PYTHONDONTWRITEBYTECODE=1`，不安装依赖，不联网。正式运行使用默认路径，也可显式传入示例路径。

1. **先 bootstrap，后读公式。** 立即建立目录并写 early `result.json`：

   ```bash
   python3 -B scripts/bootstrap.py \
     --input-dir /input --work-dir /app/work --output-dir /app/output
   ```

   输出 `/app/work/bootstrap_manifest.json`。脚本只解析 `case.json` 的 `artifacts`/`materials` 中显式声明且实际存在的路径；不根据学科标签或文件名猜内容。early result 已有 `case_id`、契约全部 required fields、合法状态、sources、uncertainties、change records。

2. **提取并审计：**

   ```bash
   python3 -B scripts/mathml_forensics.py \
     --manifest /app/work/bootstrap_manifest.json
   ```

   读取 `/app/work/formula_catalog.json`。其中每条公式含 source ID、公式编号、精确 XPath、源文件 SHA256、LaTeX、tokens、完整 tree、符号出现清单、annotations 和原始 MathML 节点。publisher/derived 角色由严格结构超集关系判定，而非文件名。无 ID 时只允许唯一精确结构哈希匹配；不做位置或模糊匹配。

3. **Agent 阅读真实 `task.md`、源 XML 上下文与 catalog，在 `/app/work/analysis.json` 写作分析。** 按 `references/formula_schema.md` 填变量定义、逐公式解释、推导/复算（任务和证据允许时）、uncertainties 与 `contract_payload`。精确定位到页、段、字段或 XPath。`origin` 只能是 `source_explicit`、`context_inferred`、`common_knowledge`、`not_reported`。原文未给定义时明确 `not_reported`，可给“公式出现位置”，但不得伪装成定义位置。

4. **校验并完成：**

   ```bash
   python3 -B scripts/finalize.py \
     --manifest /app/work/bootstrap_manifest.json \
     --catalog /app/work/formula_catalog.json \
     --analysis /app/work/analysis.json
   ```

   输出 `/app/output/result.json`、`formula_report.md`、`formula_catalog.json`、`provenance_ledger.json`。finalize 检查变量/公式引用、定位、来源出处与 `not_reported` 规则，保留所有 required fields。验证错误会写失败结果并非零退出；缺定义/缺解释等完整性问题使结果 `partial`。

## 状态律

- `success`：材料可解析，任务所需解释与证据齐全；发现派生子集缺项本身可以是成功审计结论。
- `partial`：只有部分材料、角色无法无歧义判定、定义/解释覆盖不全，或只能完成任务的一部分；写明人工接管点。
- `insufficient_evidence`：可解析声明材料中没有公式表示。第三案这种无公式/原始数据情形必须用它（若契约不支持则 `partial`），不得反推公式、编造变量定义或把未知填 0。
- `failed`：XML 解析错误、输入/引用/定位验证失败。提取器非零退出，同时保留 early/final 的 `partial` 或 `failed` result。
- 实际状态值必须属于 `output_contract.status_enum`（也兼容 JSON Schema 的 `status.enum`）；不支持 `insufficient_evidence` 时回退 `partial`。

## 限制

只确认 XML/MathML 中存在的结构，不做无依据视觉确认。LaTeX 是结构化转写，不保证任意 TeX 宏包可直接排版；不可见算子以显式 `InvisibleTimes`/`ApplyFunction` 等写法保留。未知节点生成 warning 和显式占位表达，不静默丢弃。严格超集配对不适用于无法区分的同规模文件或复杂多文件合集；此时报告 `partial`。本 Skill 的唯一重心是来源与结构取证，不是 SI 数值审计或推导引擎。

## 可运行合成示例

```bash
TMPDIR=/path/to/writable/temp KEEP_SYNTHETIC_OUTPUT=1 \
  sh examples/run_synthetic_example.sh
```

示例含两条有 ID 的 publisher 公式，派生子集故意漏 `eq-energy`；主公式含 `mfrac`、`msubsup`、`msqrt` 和不可见乘号。脚本真实执行 bootstrap→extract→finalize→contract assert，还测试 malformed XML 非零分支与无公式 `insufficient_evidence` 分支。所有示例输出标记 `SYNTHETIC`，不代表官方案例、增益或成绩。详见 `examples/SYNTHETIC.md`。
