---
name: source-fidelity-cleaner
description: 对已发表 aggregate table 的转录件执行规则驱动、源字面保真的清洗；适用于附数据字典、逐指标 unit/QC 规则和明确 cleaning workorder，且需要 Decimal 数值、可逆单位/区间/±换算、缺失语义、重复归档和逐单元血缘的场景。不用于无规则的自由猜清洗、总体统计推断、缺失插补或 PDF 来源真伪鉴定。
---

# Source Fidelity Cleaner

## 责任边界与触发

本 Skill 的主问题是**把有故障的表安全地变成可分析的表，同时不丢失原始字面、量纲和记录身份**。先读真实 `/input/case.json`、`/input/task.md`、数据字典、unit/QC 规则和 workorder，再定位实际表格；文件名和列名不能凭经验假定。案例是已发表汇总表的转录件，不是个体观测：不把行当受试者，不计算总体均值、标准误、显著性，不插补缺失/无效值。

相近但不触发：只需要 PDF 页码与原文数值对照时，应做来源审计；只需要画图或假设检验时，本 Skill 只提供清洗后的输入和假设限制，不替代统计分析。

## 运行契约

平台将本包安装为 `/skills/weekly-skill`。原始输入在 `/input`，中间文件只在 `/app/work`，最终表格、报告、代码路径说明和 `result.json` 只在 `/app/output`。仅使用 Python 3 标准库，不联网、不安装依赖、不修改 `/input`。

每次运行先创建 `/app/output/result.json` 保底，再处理；脚本异常会保留 `failed` 结果。最终根级必须有真实 `case_id`、原 `output_contract` 声明的**每一个字段**、`status`（success/partial/failed）、来源、不确定性和变更记录。contract 支持直接字段 map、`properties`/`fields` 容器和字段描述 list；Schema 控制键不是业务答案字段。

## 最短可执行路径（先照这个顺序做）

1. **只读侦察实际输入**，不要先猜表名、编码、列名或缺失 token：

   ```bash
   python3 /skills/weekly-skill/scripts/inspect_case.py \
     --input /input --case /input/case.json --work /app/work
   ```

   它扫描 `/input`（不改输入），在 `/app/work/input_scan.json` 记录每个文件 SHA-256/字节数/前 16 字节、表的编码候选、分隔符、`repr(header)`、原始行号规则、每列 blank/非数值样例/高频值。同时亲自读 `task.md`、`case.json`、数据字典、unit/QC 规则和 cleaning workorder；确实缺文件或规则写 review，不能补造。

2. **把正式材料里的明确规则转录为 `/app/work/rules.json`**（schema 见 `references/rule-schema.md`，不可复制示例中的科学值）。逐项核对：实际表路径、编码/分隔符（若需显式声明）、每个数值字段的 `unit_column`/`target_unit`/`conversions`、逐字段 `missing_tokens`、`blank_missing`、`lod_prefixes`、`quantity_kind`、`data_type`、`qc`；以及 `dedupe.key`/`compare`/`compare_normalized`/`near_duplicates`。workorder 没写的因子、界限、容差不得猜。规则里的 `scale`/`offset`/QC 界限/容差用 JSON 字符串写 Decimal。

3. **预检规则**（所有预览只写 `/app/work/preflight*`，不是最终交付）：

   ```bash
   python3 /skills/weekly-skill/scripts/check_rules.py \
     --case /input/case.json --table /input/ACTUAL_TABLE.csv \
     --rules /app/work/rules.json --work /app/work
   ```

   检查 `/app/work/rules_check.json`：`coverage.unconfigured_columns` 是保持原样但未配置的列（确认是否应配规则）；`unmapped_or_missing_units` 为空才说明每个已见单位有明确换算；`unlisted_nonnumeric_tokens` 为空才说明没有漏掉缺失哨兵；`predicted_reviews` 是预跑将要进入 review 的具体行/列。若规则里有 typo（未知键）、缺 `unit_column` 或列名不符，会直接报错而不是静默忽略。

4. **正式清洗到 `/app/output`**：

   ```bash
   python3 /skills/weekly-skill/scripts/fidelity_clean.py \
     --case /input/case.json --table /input/ACTUAL_TABLE.csv \
     --rules /app/work/rules.json --work /app/work --output /app/output
   ```

5. **独立回读复核**：

   ```bash
   python3 /skills/weekly-skill/scripts/verify_fidelity.py \
     --case /input/case.json --table /input/ACTUAL_TABLE.csv \
     --rules /app/work/rules.json --output /app/output
   ```

   第二步（verifier）不 import cleaner；任一检查失败，不能声称 success，应修复规则或将状态降为 partial/failed 并说明原因。不要用手工编辑覆盖机器生成的表格或质量计数。

6. **目检与诚实收尾**：读 `/app/output/result.json`、`quality_report.md`、`dedupe_report.json`、`quality.json`；确认 contract 全字段非空、`status` 与 `review` 一致、源列与 `source_row` 可回查。有未决单元/冲突组/未映射 contract 字段时如实 `partial` 并写不确定性；时间不足时保留已核验的表格、ledger 和 `result.json`。

## 必须遵守的处理顺序

1. **冻结与解码**：保存输入字节数、SHA-256、case/rules 哈希。严格 UTF-8；UTF-16 BOM 或强 NUL 分布可自动识别并记录，解码后再次检查 NUL、U+FFFD 和非法控制字符。GB18030/Big5 只有 `allow_legacy_decode: true` 才允许尝试；其他编码（如 cp1252）在 rules 中显式写 `encoding`。编码、分隔符、参差行无法确定时保留原值并 partial/failed，不静默修补。实际发生的解码、换行、表头记录序号、空记录数都写入 `run_manifest.json`。
2. **字段级缺失**：只识别该字段 `missing_tokens` 中精确声明的 token；空白只有 `blank_missing: true` 才归类。区分未检测、低于检出限、录入缺失和真值 0。缺失派生值为空，原 token 不动；不把 0 当缺失，也不把哨兵变成 0。
3. **数值与 LOD**：用 Decimal 解析普通、小数、科学计数法和显式千分位；不经过二进制 float，不主动四舍五入。保留 raw、有效位、Decimal 指数和科学计数法指数。`<0.25` 标记 `below_lod`，限值换算到目标单位另存 `__lod_limit`，派生数值留空；符号限值如 `<LOD` 也标记 `below_lod`，`__lod_limit` 保留 `LOD` 字面，不用 LOD/2 等估计值替换。空限值或像数值却解析失败的 LOD 进入 review。
4. **单位与仿射安全**：只使用规则中明确的 scale/offset。绝对量和区间端点执行 `value*scale+offset`（区间端点本身是绝对量）；`±` 不确定度、`quantity_kind: pm` 整列（裸标量也是不确定度）与显式 `quantity_kind: difference/delta` 的宽度只乘 scale，**绝不加 offset**，被忽略的 offset 记入 ledger。未知单位、空/哨兵单位（即使数值为 0）、非有限数和非法分组进入 review，不猜换算。`unit_column` 必须在实际表头存在；不存在时整次运行失败，绝不回退成目标单位。`mg/L` 与 `μg/mL` 等等价关系也必须有规则依据。
5. **文本、ID 与类型**：trim/NFKC/casefold 等只写派生 normalized 列；ID 原样保留，前导零不因数值化丢失。文本规范化顺序在规则中显式声明。`data_type: integer` 拒绝非整数值；未知/哨兵/空白单位即使数值为 0 也进入 review，绝不冒充目标单位零。
6. **重复**：按真实主键的规范化值分组；组 ID 由规范化 key 计算，不依赖输入行顺序。缺主键的行不互相去重。默认只有原始 payload 完全一致才归档；只有工单明确 `compare_normalized: true` 时才比较派生值/目标单位：数值按 Decimal 规范化比较（1.000 mg/L 与 1 mg/L 等价），作为 `unit_column` 的列按其服务字段的目标单位比较（即使该列本身配置为文本），缺失按 status/reason 比较；近似值只按 `near_duplicates` 中写明的绝对/相对容差判定。完全相同或明确规范等价的组按原始记录哈希选代表，其余进 `duplicate_archive.csv`；冲突组所有行留在 cleaned 并复制到 `quarantine.csv`，不按多数票选赢家。`dedupe_report.json` 逐组记录成员、保留行、差异列、容差和理由；`__source_row` 是每行必有且非空的原始 CSV 记录序号（表头=1，空记录跳过但计数在 `blank_records_skipped`）。
7. **QC 与下游准备**：转换后的 Decimal 才按物理/QC 上下限标记；QC 只 flag，不默认删除、盖帽或“修复”。输出 `analysis_readiness.json`，说明聚合数据的统计假设限制；`chart_spec.json` 只给基于质量计数的图表选择，不冒充渲染图。
8. **质量报告与契约**：从实际写入的 cleaned/archive/quarantine 和 cell ledger 重算质量计数，分母明确为原始行；quarantine 是 cleaned 的非加法子集。报告数字不得手写。填齐 contract（cleaned/table/data→cleaned.csv，quality/missing/anomaly/QC report→quality 对象，ledger/trace→cell_ledger.jsonl，dedupe/duplicate→dedupe_report.json，summary/conclusion→摘要对象）；不能映射的字段为 null 并列不确定性，诚实 partial。

## 产物

- `cleaned.csv`：原列原字面 + 派生值/单位/状态/QC/血缘列，可直接用于后续统计。
- `duplicate_archive.csv`、`quarantine.csv`：分别保存冗余精确/规范等价重复和冲突组；后者不是额外行数。
- `dedupe_report.json`：逐重复组的成员、保留行、差异列、显式容差、payload 哈希和归档/保留理由。
- `source_cells.jsonl`、`cell_ledger.jsonl`：逐原始单元和逐处理单元的 raw/action/单位因子/有效位/LOD/QC/review 证据。
- `quality.json`、`quality_report.md`、`run_manifest.json`：字段级计数、行列守恒、未配置列、空记录数、编码/分隔符/换行证据、规则与脚本哈希、版本与来源。
- `analysis_readiness.json`、`chart_spec.json`：下游分析边界和图表选择依据。
- `result.json`、`verification.json`：完整运行契约、摘要、脚本路径与独立机械检查。

## 失败与时间预算

空表、重复/空表头、行列数不一致、哈希不符、未知规则键、缺 `unit_column`、不可解码输入和缺失规则均返回非零（2）并保留 failed result；失败路径会先清除旧的成功表格/质量文件，绝不让陈旧 cleaned.csv 留在 failed result 旁边。未知单位或未决数值不会阻断其他字段，但会进入 review 并令结果 partial。Decimal 默认至少 50 位精度；任何不指示的舍入/溢出都会转 review，可通过明确的 `decimal_precision` 提高精度。区间倒置和负 pm 也转 review。时间不足时优先保留 result、源哈希、原始单元快照和已核验表格；未完成字段不得猜值。`verify_fidelity.py` 从产物独立重算单元计数、行血缘、仿射算术、LOD 语义、单位/类型一致性、QC、重复处置、质量报告/分析准备度对账和哈希（当前 28 项）；PASS 只表示产物内部一致，不证明原始发表数据科学上正确。

## 合成示例与回归

`examples/synthetic/` 是明确标注的**合成示例，非正式案例**，含 UTF-16、前导零 ID、哨兵缺失、LOD（含符号限值与数值限值换算）、科学计数法、温度仿射、`±` 和区间、精确重复与冲突重复。`tests/test_regression.py` 实际复现 21 组检查：缺单位零、缺主键、规范化/近似重复、文本 unit 列的规范等价、整数类型、倒置区间、负 pm、符号/数值 LOD、区间仿射与 difference、未知规则键、缺 unit_column、空表、错误哈希、规则 JSON 损坏、失败重跑清除陈旧产物、空记录序号、候选篡改、跨目录字节确定性、行重排科学不变性，显式 GB18030 解码记录、未声明主键时不做伪去重，以及 inspect/preflight 工具。运行命令和真实产物见该目录 README 与 expected；示例数值不能迁移到正式案例。
