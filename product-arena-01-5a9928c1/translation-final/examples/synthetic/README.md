# 完全合成示例（非正式案例）· translation-final 2.1

本目录中的 XHTML、论文标题、参考文献、任务合同、glossary、中文译文、句段映射和 naive baseline 全部为人工构造的合成文本，只验证程序；不来自正式案例，不是预制答案、基础 Agent、平台白板或平台成绩。

## 输入设计

`two_column.txt` 是文本型 pdftotext 风格 bbox-layout XHTML（使用支持的 `.txt` 资源扩展名），共两页、每页双栏、14 个非空 block，包含重复页眉、标题、摘要、正文、图注、跨页候选、公式及编号、表题、表头、否定句、引用和参考文献。可独立负测 `25 °C`、URL、DOI、公式体和引用标记。

`translation_map.json` 为每个不同 source 提供完全合成译文、依据和备注；运行器根据真实断句生成显式 `sentence_alignment`。`glossary.csv` 含五条合成规则。`case.json` 含合成 case_id 和额外 `contract_extension`。

## 一键真实运行

```bash
python3 -B examples/synthetic/run_example.py
```

只依赖 Python 标准库，直接 XHTML 不需要 PDF。脚本依次真实执行：

1. 提前写 partial `result.json`；
2. 抽取坐标台账、源句和标准 JSON 数组 sheet；
3. 应用合成译文并生成显式句段映射；
4. 每批 4 单元 split/merge，验证 4/4/4/2 与字节一致；
5. 制造批次漏项、乱序、source 篡改，验证返回 2 且不写结果；
6. 用实际合成 glossary 审计 final，要求 14/14 complete、术语/锚点/句段错误 0；
7. 生成 `bilingual_aligned.md` 与 `sentence_alignment.json`；
8. 运行 13 项保真回归并保存 `fidelity_regression.json`；
9. 构造同一 final 上的 naive synthetic baseline：漏一项、页眉禁用变体、删 `[1]`；
10. 实测缺项、重复、乱序、source 篡改、术语失败、大小写禁用变体、DOI/URL/单位/公式体负例和公式空白等价；
11. 核验 clean、哈希、kind、跨页候选、动态合同字段和 UTF-8，成功后移除 work。

临时批次和负例自动清理。重复运行覆盖 output 中同名文本产物，不留缓存或空 work。

## 实测合成结果

| 指标 | naive synthetic baseline | final |
|---|---:|---:|
| 状态 | partial | complete |
| 完整覆盖 | 13/14（0.928571） | 14/14（1.0） |
| 失败术语检查 | 1 | 0 |
| 原子术语问题 | 2 | 0 |
| 锚点错误 | 1（citation） | 0 |
| 句段对齐错误 | 0 | 0 |
| 保真回归 | — | 13/13 |

baseline 仅由上述三处受控变异构成，不是 Agent 对照。批次 roundtrip `byte_identical=true`；批次漏项/乱序/篡改全部拒绝。

## 输出（15 个文本文件）

- `layout_units.json`
- `translation_sheet.json`
- `intake_report.json`
- `bilingual.md`
- `bilingual_aligned.md`
- `translation_zh.md`
- `translation_clean.md`
- `sentence_alignment.json`
- `coverage_report.json`
- `fidelity_regression.json`
- `baseline_translation_sheet.json`
- `baseline_coverage_report.json`
- `comparison_report.json`
- `result.json`
- `example_checks.json`

所有报告明确标记合成性质。上述数字只证明合成 fixture 的结构、句段和字面 QA 行为，不是语义质量、正式案例结果或平台增益。
