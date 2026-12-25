# SUBMISSION · layout-ledger 2.0

## 好任务：解决什么真实问题

科研 PDF 长文翻译容易在分页、双栏、图注、公式和参考文献之间漏块、重块或错位；即使每段都有中文，也仍可能使用未授权术语、丢失 DOI/URL/引用/带数单位或改变公式。只看流畅译稿难以回到原页逐项复核。

本作品聚焦**坐标级不可变来源台账 + 分批翻译 + 覆盖/术语/锚点质量闭环**。每个源块都有页、bbox、推断栏、原始块序、source SHA-256 和 locator；译文只写独立 sheet/批次，所有 Markdown 由同一 ledger 和同一完整 sheet 派生。跨页候选不自动合并，重复块不自动删除，任何检查都不自动改译文。

## 好作品：方案、流程、输入输出与适用条件

### 2.0 实质升级

- `extract_layout.py`：标准库解析 bbox XHTML；PDF 调用已安装 pdftotext，临时转换只进指定 work。输出来源台账、标准 JSON 数组 sheet 和 intake 诊断。
- `batch_sheet.py`（新增，stdlib-only）：split 按指定单元数生成小批 JSON + manifest；merge 以原始完整 sheet 和 manifest 双重约束，校验唯一性、顺序、缺失/重复/未知项、字段集合和所有不可变字段。只允许 `translation/status/rationale/notes` 变化，未编辑 roundtrip 字节一致。
- `audit_coverage.py`：新增 `--glossary` CSV。源文命中术语时要求锁定译名存在、禁用变体不存在，默认大小写不敏感；逐单元保存标题/正文/图注/页眉等证据。任何术语失败均为 partial。
- 保留性从引用/数字/公式编号扩展到 DOI、URL、常见带数单位和 formula 公式体空白规范化。报告给 unit/category/expected/actual/evidence/manual_action；未解决差异阻断 complete，结构篡改仍 invalid。引用/编号/DOI/URL/单位内数字不重复算 generic number，公式不重复跑通用 token 检查。
- 新增 `translation_clean.md`：只按台账顺序连接有效译文，不含逐单元 rationale、哈希或坐标；缺译/无效项保留显式定位占位。
- 格式版本 `2.0` 保留坐标身份和标准数组核心；旧逐行工作文件仅为迁移兼容读取，不生成该格式。

### 正式流程

1. 读取真实 case/task，深复制完整 output_contract，提前写 partial result；中间文件在 `/app/work`，最终文件在 `/app/output`。
2. 抽取并检查页/栏/低文本/重复/接续诊断，ledger 成为不可变基线。
3. **翻译前从实际任务和源文建立本案例 glossary.csv**，不能拿示例代替。
4. 保留原始完整 sheet，split 小批逐单元翻译，周期性 merge 成完整 sheet；缺项、乱序、篡改会被拒绝。
5. 每次审计都带 `--glossary`；人工消除缺译、术语和锚点问题后重跑。只有覆盖完整、术语错误 0、锚点错误 0、其他 QA 清零才 complete。
6. 交付 result、ledger、完整 sheet、intake、glossary、bilingual、translation_zh、translation_clean、coverage_report 和任务其他产物。

核心命令：

```bash
python3 scripts/extract_layout.py --input INPUT.pdf --outdir WORK/ledger --work WORK/pdftotext
python3 scripts/batch_sheet.py split --sheet WORK/original_translation_sheet.json --outdir WORK/batches --batch-size 8
python3 scripts/batch_sheet.py merge --sheet WORK/original_translation_sheet.json --manifest WORK/batches/manifest.json --output WORK/ledger/translation_sheet.json
python3 scripts/audit_coverage.py --ledger WORK/ledger/layout_units.json --sheet WORK/ledger/translation_sheet.json --glossary WORK/ledger/glossary.csv --outdir OUTPUT
```

依赖为 Python 3 标准库；PDF 模式另需 Poppler pdftotext，直接 XHTML 不需外部包。完整规则见 `SKILL.md`、`references/format.md` 和 `references/method.md`。

### 包内资源

- `SKILL.md`：正式运行合同、实际术语表、分批/周期合并、QA 清零门槛、预算与人工接管。
- `scripts/`：三个 stdlib-only 可执行脚本。
- `references/`：2.0 格式与方法。
- `examples/synthetic/`：完全合成两页双栏 XHTML 文本、译文映射、五条术语 CSV、naive synthetic baseline、可执行验证器和真实输出。

## 好效果：只报告本次合成实测

执行：

```bash
cd /app/submission
python3 -B examples/synthetic/run_example.py
```

本次实际执行通过，终端最终摘要为：

```text
{"synthetic_example": "PASS", "units": 14, "coverage": "complete", "glossary_errors": 0, "anchor_errors": 0, "batch_byte_identical": true, "naive_synthetic_baseline": "13/14", "negative_tests": {"missing_entry": "partial", "duplicate_entry": "invalid", "out_of_order": "invalid", "source_tampering": "invalid", "glossary_failure": "partial", "case_insensitive_forbidden_variant": "partial", "anchor_doi": "partial", "anchor_url": "partial", "anchor_numeric_unit": "partial", "anchor_formula_body": "partial", "formula_whitespace_equivalence": "complete"}}
```

### 合成 final 与受控 naive baseline

baseline 是**同一合成 final 译文的三处受控变异**：漏最后一个参考文献数组项、把首个页眉改成禁用变体并失去锁定译名、删除跨页段的 `[1]`。它不是基础 Agent、平台白板或正式案例。

| 实测项 | naive synthetic baseline | final |
|---|---:|---:|
| 完整结构覆盖 | 13/14（0.928571），partial | 14/14（1.0），complete |
| 完整性错误 | 0 | 0 |
| 失败术语检查 | 1（含缺锁定译名、禁用变体两个原子问题） | 0 |
| 锚点错误 | 1（citation） | 0 |

final − baseline：完整覆盖 +1 单元，失败术语检查 −1，原子术语问题 −2，锚点错误 −1。相同 ledger、glossary 和审计脚本哈希记录在 `comparison_report.json`。

### 其他真实机器检查

- split 以 4 个一批形成 4/4/4/2 共 4 批，merge roundtrip 与完整 sheet 字节一致；批次漏项、乱序、source 篡改均返回 2 且不写合并结果。
- final 5 条实际合成规则形成 6 个适用 unit-term 检查，证据 kind 包含 title、paragraph、caption、header；术语错误 0。
- DOI、URL、带数单位、公式体四个独立负例均为 partial 且各只报对应类别；公式空白等价例 complete。引用负例无 generic number 重复计数。
- 缺项为 partial 13/14；重复、逆序、source 篡改为 invalid。术语失败即使结构覆盖 14/14 也为 partial；默认大小写不敏感的禁用变体实测命中。
- clean 文件与 14 条有效译文按序空行连接的预期文本完全相同，不含 `source_sha256/document_sha256/rationale/译法依据/bbox=/##`；缺项 clean 含 unit/page/bbox 占位。
- 两页均推断双栏，14 个非空块；1 个跨页候选保持 unmerged，1 个重复页眉组；标题、图注、公式、表题、表头、参考文献均覆盖。
- source/document/ledger/sheet/glossary 哈希核验通过，翻译和审计前后 ledger 不变，baseline/负例不改 final sheet。
- output 共 12 个 UTF-8 文本产物，成功后无 work 目录；示例 result 动态保留 output_contract 的额外 `contract_extension`。

机器结果见 `examples/synthetic/output/example_checks.json`，对照数据见 `comparison_report.json`，baseline 完整审计见 `baseline_coverage_report.json`。**以上只证明完全合成 fixture 的确定性代码行为，不是正式案例质量、科学内容正确性、效率、平台得分或相对基础 Agent 的增益；未声称 76→81 的正式提升。** 复杂 PDF 视觉顺序与翻译语义仍需渲染和领域人工复核。
