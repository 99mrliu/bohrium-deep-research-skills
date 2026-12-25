# 完全合成示例（非正式案例）· layout-ledger 2.0

本目录中的 XHTML 文本、论文标题、参考文献、任务合同、glossary、中文译文和 naive baseline 全部为人工构造的合成文本，只验证程序；不来自正式案例，不是预制答案、基础 Agent、平台白板或平台成绩。

## 输入设计

`two_column.txt` 是文本型 pdftotext 风格 bbox-layout XHTML（使用支持的 `.txt` 资源扩展名），共两页、每页双栏、14 个非空 block，包含：

- 重复页眉、标题、摘要标签、正文和图注；
- 一个跨页段落候选，不自动合并；
- 公式及编号、表题、表头、引用和参考文献；
- 可独立负测的 `25 °C`、`https://example.org/ledger`、`10.1234/synthetic.2026.01`。

`translation_map.json` 为每个不同 source 提供完全合成译文、逐单元依据和备注。`glossary.csv` 含五条完全合成规则，覆盖标题、正文、图注、页眉；演示默认大小写不敏感、逐行大小写敏感和竖线分隔禁用变体。`case.json` 含合成 case_id 及额外 `contract_extension`。

## 一键真实运行

从技能根目录执行：

```bash
python3 -B examples/synthetic/run_example.py
```

只依赖 Python 标准库，直接 XHTML 路径不需要 PDF。脚本依次真实执行并验证：

1. 在 output/result.json 提前写 partial；
2. 调用 extract_layout.py，填标准 JSON 数组 sheet 的四个可写字段，不改 ledger；
3. 调用 batch_sheet.py，以每批 4 单元切成 4/4/4/2 四批并 merge，验证 roundtrip 字节一致；
4. 复制批次分别制造漏项、乱序、source 篡改，验证 merge 返回 2 且不写结果；
5. 用同一实际合成 glossary 审计 final，要求 14/14 complete、术语/锚点错误 0；
6. 在同一 final 译文上构造 naive synthetic baseline：漏一项、一个页眉禁用变体（同时缺锁定译名）、删 `[1]`；用相同审计和 glossary 生成 baseline 报告与 comparison_report.json；
7. 实测缺项、重复、乱序、source 篡改、术语失败、大小写不敏感禁用变体，以及 DOI/URL/带数单位/公式体四类锚点负例；
8. 实测公式空白等价仍为 complete，缺项 clean 有显式 unit/page/bbox 占位；
9. 验证 final clean 与有序译文精确一致，无 source_sha256/document_sha256/rationale/译法依据/bbox=/单元标题；
10. 验证哈希、字段、kind、跨页候选、重复组、动态合同字段和 UTF-8，写 result/example_checks，成功后移除空 work。

临时批次和负例均自动清理。重复运行覆盖 output 中同名文本产物，不留缓存或空 work。

## 实测合成结果

| 指标 | naive synthetic baseline | final |
|---|---:|---:|
| 状态 | partial | complete |
| 完整覆盖 | 13/14（0.928571） | 14/14（1.0） |
| 失败术语检查 | 1 | 0 |
| 原子术语问题 | 2（缺 target + 禁用变体） | 0 |
| 锚点错误 | 1（citation） | 0 |
| 完整性错误 | 0 | 0 |

baseline 仅由上述三处受控变异构成，不是 Agent 对照。final − baseline 为完整覆盖 +1、失败术语检查 −1、锚点错误 −1。批次 roundtrip `byte_identical=true`；批次漏项/乱序/篡改全部拒绝；四类新增锚点负例均为 partial。

## 输出（12 个文本文件）

- `layout_units.json`
- `translation_sheet.json`
- `intake_report.json`
- `bilingual.md`
- `translation_zh.md`
- `translation_clean.md`
- `coverage_report.json`
- `baseline_translation_sheet.json`
- `baseline_coverage_report.json`
- `comparison_report.json`
- `result.json`
- `example_checks.json`

`comparison_report.json` 明确标记 `synthetic=true`、`baseline_type=naive_synthetic_baseline`，记录相同审计/glossary 哈希和实际增减。上述数字只证明合成 fixture 的结构和字面 QA 行为，不是语义质量、正式案例结果或平台增益。
