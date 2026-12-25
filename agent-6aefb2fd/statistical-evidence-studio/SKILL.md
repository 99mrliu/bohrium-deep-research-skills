---
name: statistical-evidence-studio
description: 面向科研表格与 SQLite 的可复核统计决策、清洗证据、图形和自动报告工作流；在任务明确要求分组比较或连续目标关联/回归，并提供实际 case.json、task.md、数据字典与数据文件时使用。
---

# Statistical Evidence Studio

## 何时触发

当科研任务要求把 CSV、TSV 或 SQLite 表推进到**清洗—统计—可视化—报告—复核**的完整证据链，且属于以下一种设计时调用：

- `grouped`：一个明确分组变量，对一个或多个数值 feature 做独立组间比较；例如 Iris/Wine 的类别分组比较。
- `continuous`：一个明确连续 target，对一个或多个数值 feature 做 Spearman 关联、标准化多元 OLS 与诊断；例如 Concrete 的连续强度目标。

必须先读实际 `/input/task.md`、`/input/case.json`、数据字典及字段语义，再显式选择 `--mode`、`--data`、`--table`（SQLite 时）、`--group` 或 `--target`、`--features`。不得按文件名猜测科学设计、目标、分组或结论，不得把示例列名套到正式案例。

## 何时不触发

- 只做上游双源真实性/出处审计、论文溯源、网页检索，不做下游统计。
- 要求因果识别、随机试验因果效应、时间序列、配对/重复测量、生存分析、分类性能评测或复杂混合模型；本 Skill 不支持这些设计。
- 数据不是 CSV/TSV/SQLite，或任务没有足够信息确定科学列角色。
- 需要静默填补、自动删异常、手工写报告数字或预制正式答案。

材料缺失、无法判断和科学列角色不明不是同一件事：分别记录。无法确定设计时保留 `partial` 并说明，不靠猜测补齐。

## 运行契约与 900 秒预算

正式 Harness 中：

- 输入：`/input/case.json`、`/input/task.md` 和题目提供的实际材料。
- 中间探索：`/app/work`；不要把探索文件当最终交付。
- 最终产物：`/app/output`。`result.json` 必须保留原样 `case_id`，并包含 `output_contract` 声明的每一个字段，以及 `status`、`sources`、`uncertainty`、`change_records`。
- 总预算 900 秒。先运行管线，它会**先落 partial**，在清洗后、最终成功后增量更新；不要等全部完成才写结果。优先保证台账、结构化统计和可复核文件，再检查图与报告。

安装依赖（若环境已有 pandas/numpy/scipy/matplotlib 可跳过）：

```bash
python3 -m pip install -r /skills/weekly-skill/requirements.txt
```

### 分组比较

以下仅为命令形式；列名必须来自当前案例：

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/evidence_pipeline.py \
  --case /input/case.json \
  --data /input/actual_material.csv \
  --mode grouped --group ACTUAL_GROUP \
  --features FEATURE_A FEATURE_B \
  --missing complete --output /app/output
python3 /skills/weekly-skill/scripts/verify_evidence.py \
  --case /input/case.json --output /app/output
```

### 连续目标与 SQLite

```bash
python3 /skills/weekly-skill/scripts/evidence_pipeline.py \
  --case /input/case.json \
  --data /input/actual_material.sqlite --table ACTUAL_TABLE \
  --mode continuous --target ACTUAL_TARGET \
  --features FEATURE_A,FEATURE_B \
  --missing complete --output /app/output
python3 /skills/weekly-skill/scripts/verify_evidence.py \
  --case /input/case.json --output /app/output
```

`--features` 可空格分隔或逗号分隔。默认 `--missing complete` 只对选中的分析列执行完整案例删除。`--missing median` 仅对数值 target/features 填补观测中位数，并增加 `<column>__missing_indicator`、记录中位数和影响行数；缺失分组标签仍删除。完全重复行跨全部源字段识别并保留首次出现；IQR 只标记，绝不默认删除。

## 输出

`/app/output` 中生成：

- `cleaned_data.csv`：清洗后数据，`__source_row` 定位源表行。
- `cleaning_log.json`：来源字段画像对应的清洗配置、逐步 `rows_in/rows_out/affected_rows`、填补记录。
- `outlier_flags.csv`：IQR 长表标记及 `flag_only` 动作。
- `statistics.json`：字段画像、方法路由理由、描述统计、前提检验、omnibus、两两检验、效应量、Holm、连续模型和诊断。
- `figures/*.png`：Agg 后端、150 dpi；分组为箱线+确定种子原始散点，连续为散点/单变量可视化拟合及多元残差图。
- `figure_data/*.csv`、`figures_manifest.json`：图底数据、SHA256、轴、n、聚合和源哈希。
- `run_manifest.json`、`code/`：实际参数、Python/依赖版本和本次运行代码副本及 SHA256。
- `report.md`：由 `statistics.json` 经唯一模板自动渲染；禁止手改数字。分组任务另含按 omnibus 描述效应量排序的表格和横向条形图。
- `result.json`：状态、原始来源、变更、异常、不确定性和契约字段；`quality_evidence` 自动映射到清洗台账、IQR 标记、图底数据、图形清单、运行清单和代码目录。
- `verification_summary.json`：运行 verifier 后生成的逐项验证摘要。

`result.sources` 记录实际输入文件绝对路径和 SHA256（SQLite 另记表名）。`change_records` 记录重复删除、缺失删除或中位数填补。未知契约字段不伪造，置为不可用说明并把最终状态降为 `partial`。

## 统计口径

逐 feature 检查组 Shapiro（n>=3）与 Levene（median center）。所有组正态且方差齐用 classic ANOVA；正态但方差不齐用正确自由度 Welch ANOVA；否则 Kruskal–Wallis。两两方法随 omnibus 路由为 Student t、Welch t 或 Mann–Whitney。Omnibus 在 feature 家族内 Holm；两两在每个 feature 的组对家族内 Holm。详见 `references/statistical_decisions.md`。

连续模式给 Spearman、标准化 OLS（beta/se/t/p/95%CI/R²/adjusted R²）、VIF、残差 Shapiro 和 Cook distance 摘要。关联、拟合与组间差异都不作因果声称。样本不足、常数列/组、零方差、秩亏等给 `null + reason`，不崩溃、不伪造数值。

## 异常、边界与退出码

缺少依赖、空表、缺列、非数值 target/feature、全缺失无法中位数填补、SQLite 连接/表查询失败、编码错误、权限错误等均保留 `result.json` 的 `partial` 和 `exceptions`，管线非零退出。已成功写出的早期产物保留，但不声称下游完成。

- 管线 `0`：完整成功；`1`：运行/输入失败并保持 partial；`2`：分析完成但存在未识别 output contract 字段并保持 partial。
- verifier `0`：全部检查通过；`1`：任一检查失败或无法完成，仍尽量写 `verification_summary.json`。

verifier 会重算清洗行数、核心描述统计、omnibus p（连续模式另核 Spearman/OLS），核对契约、路径、源/图/图底数据 SHA256、PNG 尺寸，并用同一模板逐字节重渲染报告。报告被手改、图底数据被换或源文件变化都会失败。

## 合成示例

```bash
python3 /skills/weekly-skill/examples/run_synthetic.py --output /app/work/synthetic-output
```

该三组数据是**合成示例，不是正式案例或成绩**。它会真实调用管线与 verifier；不得把其路由、数值或列名当正式答案。
