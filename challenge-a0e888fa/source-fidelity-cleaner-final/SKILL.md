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

## 标准调用

先从正式材料把明确规则转录为 `/app/work/rules.json`（schema 见 `references/rule-schema.md`），不要复制示例中的科学值。随后运行：

```bash
python3 /skills/weekly-skill/scripts/fidelity_clean.py \
  --case /input/case.json \
  --table /input/ACTUAL_TABLE.csv \
  --rules /app/work/rules.json \
  --work /app/work \
  --output /app/output
python3 /skills/weekly-skill/scripts/verify_fidelity.py \
  --case /input/case.json --table /input/ACTUAL_TABLE.csv \
  --rules /app/work/rules.json --output /app/output
```

第二步是独立回读检查；任一检查失败，不能声称 success，应修复规则或将状态降为 partial/failed 并说明原因。不要用手工编辑覆盖机器生成的表格或质量计数。

## 必须遵守的处理顺序

1. **冻结与解码**：保存输入字节数、SHA-256、case/rules 哈希。严格 UTF-8；UTF-16 BOM 或强 NUL 分布可自动识别并记录，解码后再次检查 NUL、U+FFFD 和非法控制字符。GB18030/Big5 只有 `allow_legacy_decode: true` 才允许尝试。编码、分隔符、参差行无法确定时保留原值并 partial/failed，不静默修补。
2. **字段级缺失**：只识别该字段 `missing_tokens` 中精确声明的 token；空白只有 `blank_missing: true` 才归类。区分未检测、低于检出限、录入缺失和真值 0。缺失派生值为空，原 token 不动；不把 0 当缺失，也不把哨兵变成 0。
3. **数值与 LOD**：用 Decimal 解析普通、小数、科学计数法和显式千分位；不经过二进制 float，不主动四舍五入。保留 raw、有效位、Decimal 指数和科学计数法指数。`<LOD` 只按声明前缀标记，限值另存，不用 LOD/2 等估计值替换。
4. **单位与仿射安全**：只使用规则中明确的 scale/offset。绝对量执行 `value*scale+offset`；区间宽度与 `±` 不确定度只乘 scale，**绝不加 offset**。区间端点按绝对量换算，pm 单独留列。未知单位、非有限数和非法分组进入 review，不猜换算。`mg/L` 与 `μg/mL` 等等价关系也必须有规则依据。
5. **文本、ID 与类型**：trim/NFKC/casefold 等只写派生 normalized 列；ID 原样保留，前导零不因数值化丢失。文本规范化顺序在规则中显式声明。`data_type: integer` 拒绝非整数值；未知/哨兵/空白单位即使数值为 0 也进入 review，绝不冒充目标单位零。
6. **重复**：按真实主键的规范化值分组；组 ID 由规范化 key 计算，不依赖输入行顺序。缺主键的行不互相去重。默认只有原始 payload 完全一致才归档；只有工单明确 `compare_normalized: true` 时才比较派生值/目标单位，近似值只按 `near_duplicates` 中写明的绝对/相对容差判定。完全相同或明确规范等价的组按原始记录哈希选代表，其余进 `duplicate_archive.csv`；冲突组所有行留在 cleaned 并复制到 `quarantine.csv`，不按多数票选赢家。`dedupe_report.json` 逐组记录成员、保留行、差异列、容差和理由；`__source_row` 是每行必有且非空的原始行定位。
7. **QC 与下游准备**：转换后的 Decimal 才按物理/QC 上下限标记；QC 只 flag，不默认删除、盖帽或“修复”。输出 `analysis_readiness.json`，说明聚合数据的统计假设限制；`chart_spec.json` 只给基于质量计数的图表选择，不冒充渲染图。
8. **质量报告与契约**：从实际写入的 cleaned/archive/quarantine 和 cell ledger 重算质量计数，分母明确为原始行；quarantine 是 cleaned 的非加法子集。报告数字不得手写。填齐 contract；不能映射的字段为 null 并列不确定性，诚实 partial。

## 产物

- `cleaned.csv`：原列原字面 + 派生值/单位/状态/QC/血缘列，可直接用于后续统计。
- `duplicate_archive.csv`、`quarantine.csv`：分别保存冗余精确重复和冲突组；后者不是额外行数。
- `dedupe_report.json`：逐重复组的成员、保留行、差异列、显式容差和归档/保留理由。
- `source_cells.jsonl`、`cell_ledger.jsonl`：逐原始单元和逐处理单元的 raw/action/单位因子/有效位/LOD/QC/review 证据。
- `quality.json`、`quality_report.md`、`run_manifest.json`：字段级计数、行列守恒、编码/分隔符证据、版本与哈希。
- `analysis_readiness.json`、`chart_spec.json`：下游分析边界和图表选择依据。
- `result.json`、`verification.json`：完整运行契约与独立机械检查。

## 失败与时间预算

空表、重复/空表头、行列数不一致、哈希不符、未知规则键、不可解码输入和缺失规则均返回非零并保留 failed/partial 结果。未知单位或未决数值不会阻断其他字段，但会进入 review 并令结果 partial。Decimal 默认至少 50 位精度；任何不指示的舍入/溢出都会转 review，可通过明确的 `decimal_precision` 提高精度。区间倒置和负 pm 也转 review。时间不足时优先保留 result、源哈希、原始单元快照和已核验表格；未完成字段不得猜值。`verify_fidelity.py` 从产物独立重算单元计数、行血缘、仿射算术、QC、重复处置和哈希；PASS 只表示产物内部一致，不证明原始发表数据科学上正确。

## 合成示例

`examples/synthetic/` 是明确标注的**合成示例，非正式案例**，含 UTF-16、前导零 ID、哨兵缺失、LOD、科学计数法、温度仿射、`±` 和区间、精确重复与冲突重复。`tests/test_regression.py` 还实际复现缺单位零、缺主键、规范化/近似重复、整数类型、倒置区间、负 pm、篡改检测、跨目录字节确定性和行重排科学不变性。运行命令和真实产物见该目录 README 与 expected；示例数值不能迁移到正式案例。
