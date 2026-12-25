---
name: layout-ledger
description: "PDF 长文逐单元翻译的不可变坐标台账；模型只读证据 packet、只写紧凑 answers，安全合并后执行术语、覆盖与阻断锚点审计。"
---

# Layout Ledger 3.0：证据与答案分离

## 核心契约与适用范围

用于科研 PDF 或 bbox XHTML 的全文/范围翻译、双语定位、跨页跨栏检查和漏译审计；不用于摘要或无来源写作。
每个源块保留 `unit_id/page/bbox/column/kind/source/source_sha256/locator`，跨页候选不自动拼接，重复块不自动删除。
**模型不再编辑完整行：只读 `packet_NNN.json`，只改 `answers_NNN.json`；绝不复述 source/page/kind，更不得输出 bbox/hash/locator。**
merge 从原始完整 sheet 深拷贝每行并自动恢复全部 source/provenance/hash/locator；格式统一为 `3.0`，旧标准 JSON sheet 可读，v2 manifest 不兼容。
三个脚本仅需 Python 标准库；PDF 另需已安装的 Poppler `pdftotext`。字段和异常细节见 `references/`。

## 正式主路径（依次执行）

### 1. 读 case/task，立即保存 partial

读取 `/input/case.json` 与实际 `/input/task.md`，以真实材料路径、目标语言、范围和附加任务为准，不猜案例。
中间文件放 `/app/work`，最终交付放 `/app/output`；先深复制完整 `output_contract`（含未知扩展），写 `/app/output/result.json`：
`case_id` 用真实值，`status=partial`，summary 明确抽取、翻译和 QA 未完成；每个阶段后更新，按合同原类型填字段。

### 2. extract 建立不可变台账

```bash
python3 /skills/weekly-skill/scripts/extract_layout.py \
  --input /input/实际论文.pdf --outdir /app/work/ledger --work /app/work/pdftotext
```

已有 bbox XHTML 可直接作为 input。检查 intake 的文档哈希、工具诊断、页/栏/块、低文本、重复块、接续候选和人工接管。
`layout_units.json` 是来源基线；不得手改 source、坐标、unit_id 或哈希，抽取错误应在 work 留诊断后重新抽取。

### 3. 翻译前建立本案例实际 glossary

必须创建 `/app/work/ledger/glossary.csv`，后续审计必须带 `--glossary`，不得复用合成示例代替真实术语表。
从当前任务、源文和可用领域依据确定锁定译名、禁用变体及依据；不确定项交人工复核，不臆造官方译名。
表头严格为 `source,target,case_sensitive,forbidden_variants,note`，至少一条真实规则；详细 CSV 规则见 references/format.md。

### 4. 保留原 sheet 并 split

```bash
cp /app/work/ledger/translation_sheet.json /app/work/original_translation_sheet.json
python3 /skills/weekly-skill/scripts/batch_sheet.py split \
  --sheet /app/work/original_translation_sheet.json --outdir /app/work/batches --batch-size 8
```

每批产生两个文件：`packet_001.json` 仅含 `unit_id/page/kind/source`，是只读翻译证据；`answers_001.json` 是模型唯一可编辑文件。
answers 每项默认且必须含 `unit_id/translation/status/rationale`，仅可另选 `notes`；packet 字节不得改变，manifest 记录其初始 SHA-256。
模型输出形状如下；unit_id 只作对齐键，其余来源证据一律不复制：

```json
[
  {
    "unit_id": "p0001-b0002-example",
    "translation": "完整译文",
    "status": "translated",
    "rationale": "本单元的术语、限定与锚点处理依据"
  }
]
```

### 5. 按批只填 answers，周期性 merge

逐批阅读 packet 并完整翻译对应 source，把结果写入同批 answers；不要生成或编辑任何完整 sheet 行、packet 或 manifest。
`translated/untranslated/needs_review` 是唯一允许状态；空译与状态的逻辑一致性由后续 audit 判定，rationale 写本单元具体译法依据。
标题、正文、图注、表格文字、公式说明、参考文献和重复页眉均不得省略；公式体及编号、引用、DOI/URL、数字和带数单位须保留。
跨页/跨栏只借上下文理解，两个单元仍分别翻译；不通过删块、并块或复制旧项制造覆盖率。

```bash
python3 /skills/weekly-skill/scripts/batch_sheet.py merge \
  --sheet /app/work/original_translation_sheet.json \
  --manifest /app/work/batches/manifest.json \
  --output /app/work/ledger/translation_sheet.json
```

完成若干批即可周期 merge 并保存完整工作 sheet；但 merge 要求所有批 answers 齐全，未翻译批保留 split 生成的空答案即可。
merge 先验证 packet 哈希，再校验 answers 的 ID、顺序、数量、唯一性、缺失、未知项、字段和状态，任何失败返回 2 且不写输出。
合并输出始终是完整标准 JSON 数组；未编辑 roundtrip 与原 sheet 字节一致。不得覆盖原 sheet、manifest、packet 或 answers。

### 6. 带实际 glossary 审计并修正

```bash
python3 /skills/weekly-skill/scripts/audit_coverage.py \
  --ledger /app/work/ledger/layout_units.json \
  --sheet /app/work/ledger/translation_sheet.json \
  --glossary /app/work/ledger/glossary.csv --outdir /app/output
```

每轮 merge 后可重跑审计；先修缺译、术语和阻断锚点，再润色。脚本绝不自动改 ledger、sheet 或译文。
结构/来源篡改、重复/未知/乱序或字段矛盾为 invalid；缺译、待复核、缺 rationale、术语或锚点问题为 partial；QA 全零才 complete。
锚点保留方括号引用、独立数字、编号、DOI、URL、常见带数单位和公式体；所有差异须人工对照处理，详见 references/method.md。

### 7. 交付净译文和 result

审计派生 `bilingual.md`、`translation_zh.md`、`translation_clean.md`、`coverage_report.json`，均来自同一 ledger 与完整 sheet。
clean 仅按台账顺序连接有效译文，不带逐单元 rationale/hash/bbox；缺译或无效项保留显式 unit/page/bbox 占位。
将 ledger、完整 sheet、intake、实际 glossary 等合同所需真实产物复制到 `/app/output`，逐键核对 output_contract 和路径。
result 取保守状态：关键产物不可用为 failed/invalid；任何未决 QA 或附加任务未完为 partial；只有实际 glossary 审计 complete 才 complete。
附加问答在关键结论后附 unit_id/page/bbox；审计通过不证明语义或视觉阅读顺序绝对正确，限制写入 result。

## 900 秒 / 64 请求

总预算为 **900 秒、64 次模型请求，每次含推理最多 16384 tokens**；开始即写 partial，给最终 merge、带 glossary 审计和 result 留余量。
长文减小 batch-size，**按批只写 answers，绝不重写完整元数据**；不要为每批重新输出 source/page/kind，更不能输出 bbox/hash/locator。
每批前检查剩余预算并持久化 answers，定期 merge/audit；接近上限时停止美化，未译答案保持空，交付带定位占位的 partial，不删单元。
工具失败重试必须基于新诊断，不反复无差别 OCR、渲染或请求；抽取、术语、审计、人工接管的细节均在 references。

## 合成验证（不得外推）

`examples/synthetic/` 全部为人造数据；从技能根目录运行 `python3 -B examples/synthetic/run_example.py`。
它真实执行空 sheet 抽取、复制 original、4 批 split、按 packet+translation_map 填 answers、merge final、带 glossary audit，并保留负例和受控 baseline。
本次合成实测 final 14/14 complete、术语/锚点 0，roundtrip 字节一致；packet 篡改和 answers 漏项/乱序/重复/未知/非法状态/额外 source 均拒绝且不写输出。
完整 final sheet 为 15,388 字符，四个 answers 合计 2,461 字符，减少 12,927 字符（84.01%）。这是 **characters**，不是 token、时间或正式效率。
baseline 为 13/14 partial、1 个失败术语检查、1 个引用错误；证据见 output/comparison_report.json 和 example_checks.json，不声称正式得分提升。
