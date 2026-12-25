# 完全合成示例（非正式案例）· layout-ledger 3.0

本目录的 XHTML、论文标题、参考文献、任务合同、glossary、中文译文和 naive baseline 全部人工构造，只验证程序；不来自正式案例，不是基础 Agent、平台白板或平台成绩。

## 输入设计

`two_column.txt` 是文本型 pdftotext 风格 bbox-layout XHTML，共两页、每页双栏、14 个非空 block，包含重复页眉、标题、摘要、正文、图注、公式、表格和参考文献。
它包含一个跨页候选，以及可独立负测的 `25 °C`、`https://example.org/ledger`、`10.1234/synthetic.2026.01`。
`translation_map.json` 为不同 source 提供合成译文和 rationale；`glossary.csv` 含五条合成规则；`case.json` 含合成 case_id 和动态合同扩展。

## 一键真实运行

从技能根目录执行：

```bash
python3 -B examples/synthetic/run_example.py
```

只依赖 Python 标准库，直接 XHTML 路径不需要 PDF。脚本真实执行并验证：

1. 在 output/result.json 提前写 partial，再调用 extract 生成空完整 sheet 和不可变 ledger；
2. 复制 original sheet，以每批 4 单元 split 为 4/4/4/2 四批；
3. 检查 packet 仅含 unit_id/page/kind/source，默认 answers 仅含 unit_id/translation/status/rationale；
4. 未编辑 merge roundtrip 与 original 字节一致；
5. 根据 packet 和 translation_map 只填 answers 四字段，不写 source、page、kind、bbox 或 hash；
6. merge 生成 final 完整标准 sheet，验证全部来源、provenance、hash、locator 和扩展字段与 original/ledger 一致，packet 字节未变；
7. 用实际合成 glossary 审计 final，要求 14/14 complete、术语/锚点错误 0；
8. 分别制造 packet 篡改、answers 漏项、乱序、重复、未知项、非法状态、额外 source 字段，验证 merge 返回 2 且不写输出；
9. 在同一 final 上构造 naive synthetic baseline：漏一项、页眉禁用变体（同时缺锁定译名）、删 `[1]`，用相同审计和 glossary 对比；
10. 保留缺项、重复、乱序、source 篡改、术语、大小写、DOI/URL/带数单位/公式体及 clean 的全部既有负例和等价例；
11. 统计 final 完整 sheet 与全部 answers 的 JSON 字符数，并写 comparison_report.protocol_efficiency；
12. 验证哈希、kind、动态合同字段和 UTF-8，写 result/example_checks，成功后移除空 work。

临时 packet、answers 和负例自动清理。重复运行覆盖 output 中同名文本产物，不留缓存或空 work。

## 实测合成结果

| 指标 | naive synthetic baseline | final |
|---|---:|---:|
| 状态 | partial | complete |
| 完整覆盖 | 13/14（0.928571） | 14/14（1.0） |
| 失败术语检查 | 1 | 0 |
| 原子术语问题 | 2 | 0 |
| 锚点错误 | 1（citation） | 0 |
| 完整性错误 | 0 | 0 |

final − baseline 为完整覆盖 +1、失败术语检查 −1、锚点错误 −1；baseline 不是 Agent 对照。
四批未编辑 roundtrip `byte_identical=true`；packet 篡改、answers 漏项/乱序/重复/未知/非法状态/额外 source 全部返回 2 且不写输出。

### compact protocol 字符口径

- 完整 final sheet JSON：**15,388 characters**；
- 四个 answers JSON 合计：**2,461 characters**；
- 减少：**12,927 characters（84.01%）**。

使用 Python `len()` 读取 UTF-8 解码后的实际 JSON 文本，包含缩进和换行。它只表示此合成 fixture 的序列化字符差异，**不是 token、时间、正式效率或得分提升**。

## 输出（12 个文本文件）

- `layout_units.json`、`translation_sheet.json`、`intake_report.json`
- `bilingual.md`、`translation_zh.md`、`translation_clean.md`、`coverage_report.json`
- `baseline_translation_sheet.json`、`baseline_coverage_report.json`、`comparison_report.json`
- `result.json`、`example_checks.json`

`comparison_report.json` 标记 `synthetic=true`，记录受控 baseline、相同审计/glossary 哈希和 protocol_efficiency。所有数字不得外推为正式案例效果。
