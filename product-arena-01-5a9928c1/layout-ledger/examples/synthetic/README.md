# 完全合成示例（非正式案例）

本目录中的 XHTML、论文标题、作者/参考文献、任务合同和中文译文全部为本技能人工构造的合成文本，只用于验证程序，不来自正式案例，不是预制答案，也不代表平台结果。

## 输入设计

`two_column.txt` 是文本型 pdftotext 风格 bbox-layout XHTML（采用平台支持的 `.txt` 资源扩展名），共两页、每页双栏、14 个非空 block，包含：

- 重复页眉（触发重复块预警）；
- 标题、摘要标签、正文和图注；
- 一个从第 1 页右栏到第 2 页左栏的跨页段落候选，候选不自动合并；
- 公式与编号、表题、表头、文内引用和参考文献条目。

`translation_map.json` 为上述每个不同 source 提供完全合成译文、逐单元译法依据和备注。`case.json` 给出合成 `case_id=synthetic-layout-ledger-001` 及带额外 `contract_extension` 的示例 `output_contract`。

## 一键真实运行

从技能根目录执行：

```bash
python3 -B examples/synthetic/run_example.py
```

脚本只依赖 Python 标准库，直接 XHTML 路径不需要 PDF 或外部 Python 包。它依次：

1. 在 `output/result.json` 提前写 partial；
2. 真实调用 `extract_layout.py`；
3. 将合成译文映射写入标准 JSON 数组 sheet 的译文/状态/依据/备注字段，不改 ledger；
4. 真实调用 `audit_coverage.py` 生成完整示例；
5. 在 work 下的临时目录中实测缺项、重复、乱序、源文篡改四种情况，负例临时 sheet 也全是 `.json` 标准数组；
6. 验证 14 单元、两页双栏、一个跨页候选、一个重复组、所有必填字段和 kind、来源/文件哈希、ledger 未变化、合同额外字段保留及 UTF-8；
7. 写最终 result 和 `example_checks.json`，并在成功后移除空 work 目录。

临时负例产物自动清理，成功后父级 `work/` 也通过 `rmdir` 移除，不留空目录或缓存。重复运行会覆盖 `output/` 中的同名文本产物，并清理旧版逐行 sheet 遗留文件，以便复核确定性行为。

## 输出

`output/` 包含：

- `layout_units.json`
- `translation_sheet.json`（格式 `1.1` 的标准 JSON 数组，不是逐行 JSON 文本）
- `intake_report.json`
- `bilingual.md`
- `translation_zh.md`
- `coverage_report.json`
- `result.json`
- `example_checks.json`

完整例预期 `coverage_report.status=complete`、`coverage_ratio=1.0`。负例预期：缺项是 partial；重复、乱序和 source 篡改均为 invalid。这里的 14/14 仅是该合成 fixture 的实测结构覆盖，不是翻译质量得分、正式案例结果或相对基础 Agent 的增益。
