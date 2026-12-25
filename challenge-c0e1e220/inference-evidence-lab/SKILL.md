---
name: inference-evidence-lab
description: >-
  当任务需要围绕 /input/case.json、task.md 和 CSV/TSV/TXT/SQLite 科研数据，完成独立两组或多组数值结局的均值差估计、Welch 区间/omnibus、效应量、多重性校正、原始点图形、证据卡和跨产物一致性复核时触发；尤其适用于要求 result.json、report.md、可复现来源与诚实 partial 的统计分析与结果解读。近邻不触发：配对/重复测量/聚类设计的正式推断、回归/预测建模、实验设计或样本量估算、论文代写、单纯数据格式转换、只做题库固定答案、上游谱系/文件血缘审计，以及以正态性或方差齐性 p 值门控自动选检验的流程；这些情形仅在能诚实降级为描述性 partial 时辅助，不冒充已完成目标分析。
---

# Inference Evidence Lab：估计目标—证据—解释的一致性

## 核心立场

先声明估计目标，再计算，不根据分布诊断或哪个 p 更小切换主分析。独立两组的主目标是**算术均值差（比较组−参照组）及 Welch 95% CI**；三组及以上给 Welch 异方差 omnibus，并给全部两两 Welch 均值差与 Holm 校正。Mann–Whitney/Kruskal–Wallis 只作秩分布目标的敏感性分析，不能冒充均值差，也不参与“择优”。

每个 omnibus/两两分析都有稳定 `evidence_id`，将原始组均值、估计、效应量、区间、检验、来源、SVG 锚点及自然语言绑定。报告必须同时写差值、单位、CI、效应量与不确定性；不把区间跨 0 写成等效，不把组间关联写成因果。

## 输入与优先级

运行时读取真实文件，不根据 Concrete、Iris、Wine 等名称猜答案：

- `/input/case.json`：输入声明、`case_id`、约束/数据字典和输出合同。
- `/input/task.md`：当次科学问题、明确字段、比较方向及交付约束。
- `/input` 下声明或发现的 `.csv/.tsv/.txt/.sqlite/.sqlite3/.db`。CSV/TSV/TXT 依次尝试 UTF-8 BOM、UTF-8、GB18030、Big5、Latin-1；TSV 固定制表符，其余用 Python parser 推断分隔符。根据首行与后续列的类型结构检测表头；无表头首行保留为数据，优先按 case 数据字典顺序补字段名，字典不足时仅在列数及 Iris/Wine/Concrete 实际结构吻合时使用对应 UCI 字段模式。所有补名只改字段标签，不补数据或答案，并写入 `sources[].parser` 和 `uncertainty`。
- SQLite 通过 URI `mode=ro` 打开并设置 `PRAGMA query_only=ON`；数据表只执行只读 `SELECT * FROM "table"`，记录表名、查询及失败。
- 分组与结局优先级：`case.json` 的 constraints/analysis/data dictionary > `task.md` 明确字段 > 自动推断。自动推断会写入 `uncertainty`；不会把连续变量静默切成组。声明字段不存在时失败，而非悄悄换字段。字段角色/任务匹配支持唯一、明确的下划线分段，例如 `age`→`age_days`、`strength`→`compressive_strength_mpa`。
- `reference_group/control_group` 决定参照，`comparison_group/treatment_group` 决定比较组；未声明时按排序并显式提示方向不确定。

建议声明：

```json
{
  "case_id": "your-case",
  "data_file": "observations.csv",
  "constraints": {
    "design": "independent groups",
    "group_column": "arm",
    "outcome_column": "response",
    "reference_group": "control",
    "comparison_group": "treatment",
    "outcome_unit": "mg/L"
  },
  "output_contract": {
    "required_fields": ["case_id", "cleaning", "descriptive", "hypothesis_test", "effect_size", "confidence_interval", "interpretation", "limitations", "sources", "uncertainty"]
  }
}
```

## 在平台运行

在 `/app/work` 工作，最终结果写到 `/app/output`。依赖 Python 3.10+ 与平台已有的 numpy、pandas、scipy、matplotlib；**不要联网或安装依赖**。准确命令：

```bash
mkdir -p /app/work /app/output
MPLCONFIGDIR=/app/work/mplconfig PYTHONDONTWRITEBYTECODE=1 \
python3 /skills/weekly-skill/scripts/evidence_pipeline.py \
  --case /input/case.json \
  --task /input/task.md \
  --materials /input \
  --output /app/output \
  --preview-dir /app/output/previews \
  --seed 20261225
python3 /skills/weekly-skill/scripts/evidence_lint.py --output /app/output
```

管线退出码 0 表示流程执行完成（仍须看 `status` 和 lint），2 表示已写入诚实的 failed 产物；lint 退出码 1 表示跨产物不一致，不能作为完成品交付。PNG 仅用于目检，SVG 是带锚点的规范图。若安装路径不同，把 `/skills/weekly-skill` 换为本 Skill 根目录，参数不变。

本地开发实测环境为 Python 3.12.14、numpy 2.5.3、pandas 3.1.1、scipy 1.18.1、matplotlib 3.11.2；这不是对平台版本的假定。每次运行的 `reproducibility.json` 记录实际版本、命令、输入 SHA-256 与随机种子。Hedges g 等基础计算不依赖新版 SciPy 的 `equal_var` 参数。

## 执行顺序

1. 读取 case/task、数据字典和来源；保留解析、SQLite 查询和选择记录。
2. 默认或显式 `duplicate_policy=dedupe/remove` 时，完全相同的整行仅保留首次；显式 `mark_only/retain/report_only` 时不删除任何完全重复，保留并在 `cleaned_data.csv` 标记，在 `result.cleaning` 与报告中记录检测、删除和保留数量。仅对本次分组与结局做完整案例分析。非数值结局转缺失并计数，绝不当 0。组内 Tukey 1.5×IQR 只标记异常，主分析保留；`cleaned_data.csv` 给逐行纳入/排除理由。
3. 给 n、均值、SD、中位数、Q1/Q3、极值和异常标记数；单位不换算时保持原单位。
4. 在分布诊断前固定 Welch 主分析。两组计算均值差、Welch–Satterthwaite df/CI/t/p 与 Hedges g 近似 CI；多组计算 Welch omnibus、普通方差分解 ω² 及固定组 n 的 400 次组内 bootstrap CI，再给所有两两 Welch 比较和 Holm p。
5. Shapiro、偏度与原始点图只描述分布。Mann–Whitney/Kruskal 作为敏感性并注明不同估计目标，不根据诊断或有利 p 改主结论。
6. 画 `distribution.svg`（所有纳入的原始观测点+箱线图）和 `pairwise_forest.svg`（每个差值+CI、0 参考线、evidence_id 锚点）。两两区间是单个 95% CI，Holm 调整的是 p；不得声称这些区间经 Holm 同时校正。
7. 写结构化结果、证据卡、报告和 tidy 数值表，再运行 lint。具体统计定义见 `references/`。

## 输出合同

`/app/output` 至少包含：

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、真实 `status`、原样 `output_contract`、主结果及所有 required_fields |
| `evidence_cards.json` | 每个估计目标的证据卡与来源/图形锚点 |
| `report.md` | 估计、效应量、CI、检验、局限与不确定性的自然语言报告 |
| `analysis_values.csv` | 每个 evidence_id 一行的机器可读数值与方向 |
| `distribution.svg` | 原始观测点分布；异常标记仍保留 |
| `pairwise_forest.svg` | 比较−参照差值和 Welch CI |
| `reproducibility.json` | 实际版本、命令、随机种子、来源与输入哈希 |
| `cleaned_data.csv` | 原始字段、来源行号、纳入状态和排除理由 |

无论合同是否逐项列出，`result.json` 都有实质内容的 `cleaning/descriptive/hypothesis_test/effect_size/confidence_interval/interpretation/limitations/sources/uncertainty`。`output_contract` 可为字段 list，也可使用 `required_fields`、`required`、`fields` 或 `properties`；支持一层嵌套 schema，嵌套字段展开为点路径。合同字段动态保留：安全别名映射到真实产物；没有安全语义的字段标为 `not_explicitly_modelled` 并把状态降为 `partial`，绝不编造。pipeline 与 lint 使用相同展开规则，点路径字段持续检查非空。

`evidence_lint.py` 检查：合同字段、标准字段、case_id/evidence_id、result 与卡片等价、CSV/报告数值、正负方向、CI 包含对应估计、原始/校正 p、来源哈希、SVG 锚点与产物哈希，以及合成示例标签。它不是检验选择审计。

## 状态、边界与异常

- `completed`：声明的独立组主分析均可估计且产物已写出；仍需 lint 通过才交付。
- `partial`：检测到配对/重复测量而当前不支持、某组 n<2、零方差导致 Welch/效应量不可估计、或合同字段未安全建模。保留描述和可支持的证据，明确未做什么，**不硬算**。
- `failed`：case/task 不可读、无可用数据、所有解析/查询失败、声明字段缺失或无法确定分组等。尽量写 failed JSON/报告，不伪造数字。
- 缺失比例高不会静默触发删除更多列/行；极端值不因 p 而删。零方差、样本量不足、未知单位和多候选字段都需人工确认。
- 不适用于配对、重复测量、聚类、复杂抽样、非数值结局、等效性检验或因果效应。多表 SQLite 的表关系不会猜测；声明表优先，否则字段匹配/任务相关性选表并保留选择不确定性。
- 本方向不做上游谱系审计、实验设计、样本量估算或论文写作。

## 预算与恢复

平台预算是 64 次模型请求、900 秒和每次 16384 tokens；脚本本身不用模型请求。先运行并保存完整产物，再阅读 lint 修复，避免把预算耗在手工重算。多组 bootstrap 固定 400 次，SQLite 最多读取 30 张表。超大表、多几十组或高缺失数据可能超出时间/图形可读性边界：保留 failed/partial 与日志，不静默抽样原始点、减少比较或改随机种子追求结果。失败后用相同命令与 seed 复跑；不要删除上一次失败证据。

## 合成示例（非正式答案）

`examples/run_example.sh` 现场生成两组/三组的带缺失、重复、非数值和异常值数据，运行管线与 lint，并做正例断言及“更高→更低”“更低→更高”两个方向的报告篡改负例断言（可用方向均检查，三组例强制覆盖两者）。所有示例输入和输出都醒目标注“合成示例”。未显式设置 `MPLCONFIGDIR` 时，脚本使用可写临时目录，不在 Skill 内生成 `.mplconfig`。

```bash
MPLCONFIGDIR=/app/work/mplconfig PREVIEW_DIR=/app/work/example-previews \
  bash /skills/weekly-skill/examples/run_example.sh
```

真实运行日志在 `examples/run_output.txt`；这些结果不对应组织方正式案例，不是预制答案，也不是平台分数。
