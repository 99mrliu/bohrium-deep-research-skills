# 本地验证记录 · translation-final 2.1

本记录只描述**完全合成示例**和确定性代码测试，不是正式案例结果、平台白板、基础 Agent 对照或分数预测。

## 基线恢复

- attempt：`180897`
- 官方有效分：`77.00`
- GitHub commit：`ce83c5c1`
- Git tree：`46b1847a124ed224d707195073abb635770d6b24`
- 恢复后 26 个文件与 commit 逐字节一致；原合成例端到端通过。

## 失败复现

同一组 13 项合成回归先运行在精确 2.0 基线副本上：仅 2 项通过、11 项失败，覆盖句内漏译、无源术语禁用变体、数值关系翻转、行内公式改动、公式排版误报、千分位/复合单位误报、引用空格误报、数值区间改动、目标句孤儿、源句字段篡改和畸形句段映射。

## 2.1 实测

命令：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B examples/synthetic/run_example.py
```

结果：

- 14/14 单元 complete，`coverage_ratio=1.0`；
- glossary errors = 0；
- preservation/anchor errors = 0；
- sentence alignment errors = 0；
- fidelity regression = 13/13；
- split/merge 4 批（4/4/4/2），roundtrip 字节一致；
- 批次漏项、乱序、source 篡改均返回 2 且不写输出；
- naive synthetic baseline 为 13/14 partial、1 个失败术语检查、1 个引用锚点错误；
- 动态 `output_contract` 扩展字段保留；
- clean 输出与有序有效译文精确一致；
- 15 个示例输出文件连续运行两次 SHA-256 完全一致，`differences={}`；
- 复制到独立 clean-room 目录后再次端到端运行，15 个产物哈希与原目录完全一致；
- 成功后无 work、`__pycache__`、venv、node_modules、`.git`、dist、build、out。

最终示例审计文件哈希：

- `translation_sheet.json`：`d55a3373dc6abbdfbdccca997f028ecc4659f7f0e63979b1d2b829ae749ac838`
- `coverage_report.json` 与全部其他产物哈希见运行目录中的 `examples/synthetic/output/` 和 `_inbox/5a9928c1-baseline-recovery/determinism.json`（后者为本地中间证据，不进入 bundle）。

## 边界

这些测试证明合成 fixture 的确定性结构、句段和字面 QA 行为，不证明正式 PDF 视觉顺序、OCR、公式图片理解、中文语义忠实、正式案例增益或平台得分提升。
