# SUBMISSION · layout-ledger 3.0

## 问题与 77 分后的升级理由

科研 PDF 长文翻译既要避免分页、双栏、图注、公式和参考文献之间的漏块，也要控制长 JSON 中间表示带来的重复输出与元数据误改风险。
当前正式得分为 **77**，81 目标尚未达到；没有足够证据定位官方失分原因，因此不声称此次升级针对任何已知官方扣分项。
3.0 针对的是可观察、可测试的协议层执行负担：2.0 每批要求模型编辑完整行，重复 source/page/kind/bbox/hash/locator，并扩大不可变字段被误改的表面。
本次改进是**协议层面的可验证改进**，不是正式效果或得分提升承诺。所有运行效果数字均来自包内完全合成 fixture。

## 方案：不可变台账 + packet/answers 分离 + QA 闭环

每个源块保留页、bbox、推断栏、原始块序、source SHA-256 和 locator。模型只读证据 packet，只写 compact answers；merge 从原始完整 sheet 恢复完整行。
跨页候选不自动拼接，重复块不自动删除，任何检查不自动改译文。三个 Markdown 均由同一 ledger 与同一 final sheet 派生。

### 3.0 实质变化

- `batch_sheet.py split`：每批生成 `packet_NNN.json` 与 `answers_NNN.json`。packet 仅含 `unit_id/page/kind/source`，answers 默认仅含 `unit_id/translation/status/rationale`，可选 `notes`。
- manifest 记录 original sheet 哈希、每批 packet/answers 路径、offset/count/unit_ids 和 packet 初始 SHA-256；格式版本 3.0，不兼容 v2 manifest。
- `batch_sheet.py merge`：先验证 packet 字节哈希，再严格校验 answers 的字段、ID、顺序、数量、唯一性、缺失、未知项与状态。
- merge 对原始行 deepcopy，仅应用允许答案字段，自动恢复全部 source/provenance/hash/locator 和扩展字段；answers 携带 source 或其他额外字段即拒绝。
- packet 篡改、answers 漏项/重复/未知/乱序/额外字段均返回 2 且不写输出；未编辑 roundtrip 与原 sheet 字节一致，成功输出完整标准 JSON 数组。
- `extract_layout.py`、`audit_coverage.py` 和示例报告统一 schema 3.0；旧标准 JSON sheet 兼容。
- 保留已验证的实际 glossary、字面锁定译名/禁用变体检查，以及 citation/number/equation label/DOI/URL/带数单位/formula body 阻断锚点。
- 保留 `translation_clean.md`：仅按台账顺序连接有效译文；缺译/无效项保留显式定位占位。
- `SKILL.md` 收缩正式主路径，把字段和异常细节移至 references；900 秒/64 请求段明确要求按批写 answers、绝不重写完整元数据。

## 正式流程与命令

1. 读取真实 case/task，深复制完整 output_contract，提前写 partial result；中间文件在 `/app/work`，最终文件在 `/app/output`。
2. 抽取并检查页/栏/低文本/重复/接续诊断，ledger 成为不可变基线。
3. 翻译前从实际任务和源文建立本案例 glossary.csv，不能拿合成示例代替。
4. 复制 original sheet 并 split；模型按批只读 packet、只填 answers，周期 merge 成完整 sheet。
5. 每次审计带实际 `--glossary`；人工消除缺译、术语和锚点问题后重跑，QA 全零才 complete。
6. 交付 result、ledger、完整 sheet、intake、glossary、bilingual、translation_zh、translation_clean、coverage_report 和任务其他产物。

```bash
python3 scripts/extract_layout.py --input INPUT.pdf --outdir WORK/ledger --work WORK/pdftotext
cp WORK/ledger/translation_sheet.json WORK/original_translation_sheet.json
python3 scripts/batch_sheet.py split --sheet WORK/original_translation_sheet.json --outdir WORK/batches --batch-size 8
python3 scripts/batch_sheet.py merge --sheet WORK/original_translation_sheet.json --manifest WORK/batches/manifest.json --output WORK/ledger/translation_sheet.json
python3 scripts/audit_coverage.py --ledger WORK/ledger/layout_units.json --sheet WORK/ledger/translation_sheet.json --glossary WORK/ledger/glossary.csv --outdir OUTPUT
```

依赖为 Python 3 标准库；PDF 模式另需 Poppler pdftotext，直接 XHTML 不需外部包。完整规则见 `SKILL.md` 和 `references/`。

## 包内资源

- `SKILL.md`：约 115 行正式主路径、compact 协议、预算和交付门槛。
- `scripts/`：extract、v3 packet/answers split-merge、带 glossary 的覆盖与锚点 audit，均 stdlib-only。
- `references/format.md`、`references/method.md`：字段、CSV、验证顺序、状态和人工接管细节。
- `examples/synthetic/`：两页双栏 XHTML 文本、译文映射、五条术语 CSV、真实工作流验证器和 12 个文本输出。

## 好效果：仅报告本次合成实测

执行：

```bash
python3 -B examples/synthetic/run_example.py
```

本次实际执行通过：14 单元，final complete，coverage 14/14（1.0），术语错误 0，锚点错误 0，完整性错误 0。
split 形成 4/4/4/2 四批；未编辑 roundtrip 字节一致。final 由 packet+translation_map 填 answers 后 merge 生成，不是直接编辑完整 sheet。
packet 篡改、answers 漏项/乱序/重复/未知/非法状态/额外 source 字段均返回 2 且不写合并输出；所有 final 不可变来源/provenance 字段与 original/ledger 一致。

### compact protocol 实测字符数

| 实测项 | characters |
|---|---:|
| 完整 final sheet JSON | 15,388 |
| 四个 answers JSON 合计 | 2,461 |
| 减少 | 12,927（84.01%） |

口径为 Python `len()` 对 UTF-8 解码后的实际 JSON 文本计数，含缩进和换行。该比较只描述合成序列化体积，**不是 token、运行时间、正式效率或得分数据**。

### 合成 final 与受控 naive baseline

baseline 是同一合成 final 的三处受控变异：漏最后一个参考文献、页眉使用禁用变体并失去锁定译名、删除跨页段的 `[1]`。它不是基础 Agent、平台白板或正式案例。

| 实测项 | naive synthetic baseline | final |
|---|---:|---:|
| 完整结构覆盖 | 13/14（0.928571），partial | 14/14（1.0），complete |
| 完整性错误 | 0 | 0 |
| 失败术语检查 | 1（两个原子问题） | 0 |
| 锚点错误 | 1（citation） | 0 |

final − baseline：完整覆盖 +1 单元，失败术语检查 −1，原子术语问题 −2，锚点错误 −1。相同 ledger、glossary 和审计脚本哈希在 comparison_report.json。

### 保留的机器检查

- final 5 条合成规则形成 6 个适用 unit-term 检查，证据 kind 包含 title、paragraph、caption、header。
- DOI、URL、带数单位、公式体四个独立负例均 partial 且只报对应类别；公式空白等价例 complete。
- 缺项 partial 13/14；完整 sheet 的重复、逆序、source 篡改均 invalid；术语失败即使覆盖 14/14 也 partial。
- clean 与 14 条有效译文按序空行连接完全相同，不含逐单元 rationale/hash/bbox；缺项 clean 含定位占位。
- 两页均推断双栏，1 个跨页候选保持 unmerged，1 个重复页眉组；source/document/ledger/sheet/glossary 哈希核验通过。
- output 共 12 个 UTF-8 文本产物，成功后无 work 目录；示例 result 动态保留 output_contract 扩展。

机器结果见 `examples/synthetic/output/example_checks.json`，对照与字符口径见 `comparison_report.json`。
**以上只证明完全合成 fixture 的确定性代码行为与 JSON 字符差异，不是正式案例质量、科学内容正确性、正式效率、平台得分或相对基础 Agent 的增益。**
