# SUBMISSION · translation-final 2.1

## 好任务：解决什么真实问题

科研 PDF 长文翻译不仅在分页、双栏、图注、公式和参考文献之间容易漏块、重块或错位，也会在“块非空”的情况下漏掉块内第二句、使用禁用术语变体、翻转数值关系或改坏行内公式。只看流畅译稿无法证明每个源句去了哪里。

本作品聚焦**坐标级不可变来源台账 + 显式句段对齐 + 术语/锚点保真闭环**。每个源块保留页、bbox、栏、原始块序、source SHA-256 和源句 ID；译文只写独立 sheet/批次，所有双语与审计产物由同一 ledger 和同一完整 sheet 派生。

## 好作品：方案、流程、输入输出与适用条件

### 基线核对

- 最高分基线：attempt 180897，77.00。
- 恢复来源：GitHub `99mrliu/bohrium-deep-research-skills` commit `ce83c5c1` 的 `product-arena-01-5a9928c1/layout-ledger`。
- Git tree：`46b1847a124ed224d707195073abb635770d6b24`。
- 恢复后 26 个文件与 commit 逐字节一致，原合成例端到端通过。
- 未使用未提交的 3.0 协议改版，未修改其他题目、`_platform` 或历史提交。

### 2.1 实质改进

1. **句段对齐**：抽取器固定 `source_sentences`；译者在 sheet 中写紧凑 `sentence_alignment`。审计要求源句与目标句均恰好覆盖一次且有序，支持一句多译、多句合译；新增 `bilingual_aligned.md` 和 `sentence_alignment.json`。
2. **术语一致性**：保留源术语命中时锁定译名检查；禁用变体改为在任何非空译文中都检查，抓住无源术语错插和跨章节漂移；报告增加源/译命中次数。
3. **数字/单位/公式保真**：新增数值区间、数值关系、行内公式检查；扩展复合单位；规范化千分位、数字格式、引用空格、Unicode/LaTeX 上下标、减号/乘号和公式定界符，减少等价排版误报。
4. **完整度**：多句单元不能再靠非空块译文掩盖句内漏译；源句未映射或目标句成孤儿都使 partial。
5. **工程保持**：继续使用标准 JSON 数组、实际 glossary、安全 split/merge、覆盖/术语/锚点审计、clean 视图和诚实 partial。

### 正式流程

1. 读真实 `/input/case.json` 与 `task.md`，立即写动态深复制 `output_contract` 的 partial `result.json`。
2. `extract_layout.py` 生成坐标台账、源句和初始 sheet。
3. 从实际源文建立 `glossary.csv`。
4. split 小批，逐块完整翻译并填写 `sentence_alignment`；周期 merge。
5. `audit_coverage.py --glossary ...` 审计覆盖、句段、术语和锚点；人工修译文后重审。
6. 交付 result、ledger、sheet、intake、glossary、双语、句段对照、中文、clean、句段 JSON 和覆盖报告。

依赖仅 Python 3 标准库；PDF 模式另需 Poppler `pdftotext`。

## 好效果：只报告本次合成实测

执行：

```bash
cd /app/submission
python3 -B examples/synthetic/run_example.py
```

本次实际执行通过：

```text
units=14
coverage=complete
glossary_errors=0
anchor_errors=0
sentence_alignment_errors=0
batch_byte_identical=true
fidelity_regression=13/13
naive_synthetic_baseline=13/14
```

失败复现先于修复运行：2.0 基线 13 项中 11 项失败（仅 2 项通过），分别为句内漏译未检出、无源术语禁用变体漏检、数值关系翻转漏检、行内公式改动漏检、公式排版等价误报、千分位/复合单位等价误报、引用空格等价误报、数值区间改动漏检、目标句孤儿漏检、源句字段篡改漏检、畸形句段映射未拦截。2.1 后 13/13 通过。

同一合成 final 上构造三处受控 naive synthetic baseline（漏一个单元、页眉禁用变体、删引用）。相同 ledger/glossary/auditor 实测 baseline 13/14 partial、1 个失败术语检查、1 个引用锚点错误；final 14/14 complete、术语/锚点/句段错误 0。baseline 不是基础 Agent、平台白板或正式案例。

其他真实机器检查：

- split 4/4/4/2 四批，merge roundtrip 字节一致；批次漏项、乱序、source 篡改均返回 2 且不写输出。
- DOI、URL、带数单位、公式体负例均 partial；公式空白等价 complete。
- 缺项 partial 13/14；重复、逆序、source 篡改 invalid。
- 句段回归覆盖源句漏映射、一句多译、禁用变体无源术语、关系翻转、行内公式改动及三类排版等价。
- clean 与有序有效译文精确一致；缺项 clean 保留 unit/page/bbox 占位。
- 动态 `output_contract` 扩展字段保留；ledger/sheet/glossary 哈希核验通过；示例成功后无 work/缓存目录。

机器结果见 `examples/synthetic/output/example_checks.json`、`fidelity_regression.json`、`comparison_report.json`。**以上只证明完全合成 fixture 的确定性代码行为，不是正式案例质量、科学内容正确性、效率、平台得分或相对基础 Agent 的增益；未声称超过 80.67。** 复杂 PDF 视觉顺序、断句歧义和翻译语义仍需渲染与领域人工复核。
