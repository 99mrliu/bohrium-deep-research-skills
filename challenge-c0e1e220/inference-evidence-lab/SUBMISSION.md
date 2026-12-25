# challenge-c0e1e220｜inference-evidence-lab 提交说明

## 好任务

科研分析最常见的缺口不是“不能再算一个 p 值”，而是均值差、效应量、区间、检验、图和文字结论彼此脱节：报告只说显著/不显著，秩方法与均值方法被择优，不显著被误写成等效，跨文件的数字和方向无法追踪。本题把这些高频问题收敛为可执行的**下游推断估计、证据呈现与跨产物一致性**任务。

作品面向独立两组/多组数值结局，先声明估计目标，以 Welch 为主分析，保留原始观测和异常标记，同时用秩方法做不同目标的敏感性分析。每项结论都有 evidence_id，来源、原始估计、效应量、CI、检验、SVG 锚点和解释可被复核。这与“正态性/方差检验门控后自动选检验”或上游谱系审计不是同一重心。

## 好作品

### 使用

平台把 Skill 安装到 `/skills/weekly-skill` 后，读取 `/input/case.json`、`/input/task.md` 和 `/input` 下真实数据，在 `/app/work` 工作并输出到 `/app/output`：

```bash
mkdir -p /app/work /app/output
MPLCONFIGDIR=/app/work/mplconfig PYTHONDONTWRITEBYTECODE=1 \
python3 /skills/weekly-skill/scripts/evidence_pipeline.py \
  --case /input/case.json --task /input/task.md --materials /input \
  --output /app/output --preview-dir /app/output/previews --seed 20261225
python3 /skills/weekly-skill/scripts/evidence_lint.py --output /app/output
```

只依赖 Python 3.10+ 和已有的 numpy/pandas/scipy/matplotlib，无需安装或联网。支持声明/目录发现的 CSV、TSV、TXT、多编码/分隔符和 SQLite 表；CSV/TSV/TXT 检测有无表头，无表头首行保留，字段补名来源写入 sources/uncertainty。SQLite 使用 URI `mode=ro`、`PRAGMA query_only=ON` 和 `SELECT *`。字段优先取 constraints/数据字典和 task.md，自动推断会标不确定性。

### 关键流程

1. 显式记录完全重复、分析变量完整案例、非数值结局和 Tukey 异常标记；默认/显式 dedupe/remove 保留首次，mark_only/retain/report_only 不删重复并逐行标记；异常不自动删除，逐行 ledger 可查。
2. 两组给比较−参照均值差、Welch CI/t/df/p、Hedges g 及近似 CI；多组给 Welch omnibus、普通方差分解 ω²与固定组 n 的 bootstrap CI、全部两两 Welch 与 Holm p。
3. Shapiro/偏度/原始点图只作分布诊断；Mann–Whitney/Kruskal 是不同秩目标的固定敏感性，不按有利 p 选主结论。
4. 分布 SVG 保留原始点，forest SVG 显示每个差值和 CI。报告同时给原始尺度、标准化效应、区间、检验和限制。
5. 动态保留 output_contract 字段；支持 list、required_fields、required、fields/properties 和一层嵌套 schema，pipeline/lint 点路径口径一致；无安全语义的字段显式未建模并 partial。配对/重复测量不硬算。
6. lint 检查 ID、合同、数字方向、CI 包含估计、CSV/报告/卡片一致、来源与图哈希及 SVG 锚点。

输出包括 `result.json`、`evidence_cards.json`、`report.md`、`analysis_values.csv`、`distribution.svg`、`pairwise_forest.svg`、`reproducibility.json` 和 `cleaned_data.csv`。方法定义、适用边界、异常与预算详见 `SKILL.md` 和 `references/`。

## 好效果

### 实际本地验证（不是平台测评）

在 macOS arm64 本地以 Python 3.12.14、numpy 2.5.3、pandas 3.1.1、scipy 1.18.1、matplotlib 3.11.2，固定 seed=20261225 执行了 `examples/run_example.sh`。脚本现场生成两个醒目标注“合成示例”的输入：

- 两组案例：含完全重复、分组缺失、结局缺失/非数值和极端观测；生成 1 张 Welch pairwise 证据卡，好例断言与 lint 通过。
- 三组案例：同类数据质量问题；生成 1 张 omnibus + 3 张 pairwise 证据卡，Holm 与区间断言、好例断言和 lint 通过。
- 篡改负例同步更新报告 SHA-256 后仍被语义方向 lint 拒绝，而不是只靠文件哈希发现；三组例实际覆盖“更高→更低”和“更低→更高”两个方向。
- 在指定 inbox 运行小型合成无表头 Iris-like/Wine-like：两者均保留 6/6 行，首行 `_source_row=1`，分别识别 `species/petal_length` 和 `class/alcohol`，命名来源为 `uci_iris_structure/uci_wine_structure` 且写入 sources/uncertainty，均 completed 且 lint 通过。另验证数据字典顺序优先、Concrete 的 `age_days/compressive_strength_mpa` 与 age/strength 分段匹配。
- 在 inbox 验证 `mark_only/retain/report_only` 均保留 5 行、标记 1 个完全重复、删除 0 行；显式 `dedupe/remove` 均保留 4 行、删除 1 行；五种结果均 lint 通过。list/required_fields/required/fields/properties/一层 schema 的合同展开在 pipeline/lint 一致。
- SQLite 声明表查询和 GB18030 TSV 回归均 completed 且 lint 通过，SQLite 来源查询仍为 `SELECT * FROM "measurements"`。配对案例仍为 partial、零推断卡且 lint 通过。两组 Welch t/p 和多组 Welch F/p 分别与当前 SciPy 的独立实现交叉核对一致（相对容差 1e-10）。
- `examples/run_output.txt` 是真实标准输出/错误日志；示例产物均为文本。PNG 预览另行生成到指定 inbox，不进入提交 bundle。

这些检查证明了本地合成数据上的端到端执行和所测一致性属性，**不证明正式 Concrete/Iris/Wine 案例表现，不声称平台分数，也不虚构基础 Agent 对照或相对增益**。组织方固定案例、白板和同权限对照应由平台产生。

### 已知限制

当前不实现配对/重复测量、聚类、复杂抽样、回归、等效性或因果推断；遇到配对/重复测量会降级为描述性 partial。Hedges g 区间是正态近似，多组 ω²是普通方差分解且 bootstrap 覆盖为近似；两两 CI 不是 Holm 同时区间。多表 SQLite 关系、未声明单位和自动推断字段仍需研究者确认。
