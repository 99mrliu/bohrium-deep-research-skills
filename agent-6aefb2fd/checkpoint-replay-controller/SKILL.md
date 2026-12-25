---
name: checkpoint-replay-controller
description: 为导入、清洗、统计、绘图、报告等多阶段科研数据分析提供原子 checkpoint、代码与输入 SHA256 指纹、失败现场、依赖失效、断点续跑和输出契约封口；适用于需要防错跳、可恢复、可复核的执行链，不用于数据源真实性审计或预置案例答案。
---

# Checkpoint Replay Controller

## 何时触发

当任务具有以下任一特征时使用本 Skill：

- 数据分析包含两个以上有依赖关系的阶段，尤其是“导入 → 清洗 → 统计 → 绘图 → 报告”。
- 阶段可能超时、非零退出、缺列、缺文件或只写出部分结果，需要保留 stdout、stderr、退出码和现场。
- 修改原始表、清洗规则、统计代码或图形代码后，需要精确重跑受影响阶段及其下游，而不是盲目全跑或错误跳过。
- 需要恢复上次运行、核验已有产物是否被改动，并在交付前确认 `result.json` 的契约字段非空且文件齐全。
- 需要机器可读的 `run_ledger.json`、逐文件 SHA256 和诚实 `partial` 结果。

### 附近但不触发／不承诺的场景

- 单次纯问答、无需执行文件的简单计算，不必建立阶段工作流。
- 数据源真实性、论文真伪、实验是否真实实施、防伪溯源或审计签名：SHA256 只证明“本次读到的字节是否变化”，不证明来源真实。
- 统计方法是否适合科学问题、因果结论是否成立：控制器只保证执行和产物一致，领域判断仍由 Agent 明确论证。
- 不可信代码安全沙箱：本控制器禁止 `shell=True` 并检查声明路径，但不是操作系统沙箱，不能阻止恶意阶段进行未声明的副作用。
- 查找或回填正式案例参考答案：本 Skill 不含正式答案，所有结果必须来自当前输入的实际执行。

## 正式案例的固定边界

正式运行时按平台实际挂载读取：

- `/input/case.json`：保留原始 `case_id`，读取完整 `output_contract` 和实际数据／材料定位。
- `/input/task.md`：读取任务、字段语义、约束、图表和报告要求；同时读取题目实际提供的数据字典与原始材料，不按标签猜内容。
- `/app/work`：阶段脚本、plan、中间表、checkpoint 和失败现场。
- `/app/output`：最终可交付产物、`run_ledger.json` 和 `result.json`。

`/input` 视为只读。不得把阶段输出声明到 `/input`，不得修改原始材料来让流程通过。可编辑 Office／slide／diagram 产物如由正式任务要求，应同时生成真实 PDF／PNG 预览；本控制器示例不替代这些领域产物。

## 启动与预算纪律

1. 先解析 `case_id` 和 `output_contract`，把契约字段逐项映射到最终输出路径或非空结构化值。字段名必须来自当前案例，不自造一套替代字段；直接映射、`output_contract.fields`、字段数组与 JSON-Schema 风格 `properties`／`required` 均由控制器解析。
2. 在 `/app/work/stages/` 分别编写阶段脚本，在 `/app/work/plan.json` 写执行计划。每个代码文件和每个输入文件都列入对应阶段的 `inputs`。
3. 立即运行控制器。控制器在每次 `run`／`finalize` 开始就以原子写生成 `status=partial` 的 `/app/output/result.json`，随后每个成功 checkpoint 都原子落盘。不要等到最后才保存结果。
4. 单次运行总预算默认且上限建议为 **900 秒**，同时遵守平台模型请求和响应 token 限制。给每阶段设置小于剩余预算的 `timeout_seconds`；预留最终审计、报告和契约封口时间。先完成诚实的最小链条，再增加分析深度。
5. 失败时保留已有产物和失败现场，修复后使用同一命令续跑。禁止通过手改 `result.json`、清空契约字段、伪造空文件或删除失败记录来制造成功。

## Agent 如何编写五个独立阶段

每个阶段是独立可执行的 `argv` 数组，使用 `python3 /app/work/stages/xxx.py ...`，不用拼接 shell 命令。脚本只依赖当前环境中实际存在的工具；控制器自身只用 Python 标准库。每个脚本应：

- 用 `argparse` 明确输入和输出；执行前检查列、类型、单位、主键、空表和有限数值。
- 对输出采用同目录临时文件 + `os.replace` 的原子替换；失败时返回非零，不把“写了文件”当作“分析正确”。
- 只写 plan 中声明的路径；规则、行数、假设、异常和来源写入结构化产物。
- 不把科学不确定性藏在控制器日志里；将其写入统计 JSON、图表说明和报告。

| 阶段脚本 | 必做工作 | 典型声明输出 |
|---|---|---|
| `import_data.py` | 读取实际表／数据库／材料，核对字段与类型，保留原始文件 SHA256、行列数、字段映射和导入异常 | `/app/work/imported.csv`、`/app/work/import_manifest.json` |
| `clean_data.py` | 将缺失、重复、异常规则写成确定顺序；记录每一步删改行数，保留原值定位，不静默丢数据 | `/app/output/cleaned.csv`、`/app/work/cleaning_rules.json` |
| `analyze_data.py` | 根据真实数据结构做描述／推断，检查样本量、独立性、分布和多重比较等适用前提；除零或前提失败要显式报告 | `/app/output/statistics.json` |
| `plot_data.py` | 从统计输入或其同源表绘图，核对聚合层级、轴、单位和误差表示；缺绘图库时使用可用的文本 SVG 方案或诚实说明 | `/app/output/figure.svg` 及必要的图源数据 |
| `report_results.py` | 只从清洗规则、统计 JSON 和图源数据回填数字，记录来源、规则、不确定性、异常与未完成项 | `/app/output/report.md` 或题目要求的实际格式 |

统计脚本失败时，绘图和报告必须被依赖关系阻断。绘图失败不能用一张旧图继续封口。报告阶段应检查读到的统计值与图表来源一致，而不是让模型手工抄数。

## 编写 plan

plan 顶层必须包含 `stages` 和 `contract`。下面是结构示意，不是任何正式案例答案；实际字段、文件名和分析方法必须按当前 `task.md` 与数据调整：

```json
{
  "stages": [
    {
      "name": "import",
      "argv": ["python3", "{plan_dir}/stages/import_data.py", "--input-root", "{input}", "--output", "{work}/imported.csv", "--manifest", "{work}/import_manifest.json"],
      "inputs": ["{plan_dir}/stages/import_data.py", "{input}/case.json", "{input}/task.md"],
      "outputs": ["{work}/imported.csv", "{work}/import_manifest.json"],
      "timeout_seconds": 120
    },
    {
      "name": "clean",
      "argv": ["python3", "{plan_dir}/stages/clean_data.py", "--input", "{work}/imported.csv", "--output", "{output}/cleaned.csv", "--rules", "{work}/cleaning_rules.json"],
      "inputs": ["{plan_dir}/stages/clean_data.py", "{work}/imported.csv", "{input}/task.md"],
      "outputs": ["{output}/cleaned.csv", "{work}/cleaning_rules.json"],
      "timeout_seconds": 120,
      "depends_on": ["import"]
    },
    {
      "name": "analyze",
      "argv": ["python3", "{plan_dir}/stages/analyze_data.py", "--input", "{output}/cleaned.csv", "--rules", "{work}/cleaning_rules.json", "--output", "{output}/statistics.json"],
      "inputs": ["{plan_dir}/stages/analyze_data.py", "{output}/cleaned.csv", "{work}/cleaning_rules.json"],
      "outputs": ["{output}/statistics.json"],
      "timeout_seconds": 180,
      "depends_on": ["clean"]
    },
    {
      "name": "plot",
      "argv": ["python3", "{plan_dir}/stages/plot_data.py", "--input", "{output}/cleaned.csv", "--stats", "{output}/statistics.json", "--output", "{output}/figure.svg"],
      "inputs": ["{plan_dir}/stages/plot_data.py", "{output}/cleaned.csv", "{output}/statistics.json"],
      "outputs": ["{output}/figure.svg"],
      "timeout_seconds": 120,
      "depends_on": ["analyze"]
    },
    {
      "name": "report",
      "argv": ["python3", "{plan_dir}/stages/report_results.py", "--stats", "{output}/statistics.json", "--rules", "{work}/cleaning_rules.json", "--figure", "{output}/figure.svg", "--task", "{input}/task.md", "--output", "{output}/report.md"],
      "inputs": ["{plan_dir}/stages/report_results.py", "{output}/statistics.json", "{work}/cleaning_rules.json", "{output}/figure.svg", "{input}/task.md"],
      "outputs": ["{output}/report.md"],
      "timeout_seconds": 120,
      "depends_on": ["plot"]
    }
  ],
  "contract": {
    "cleaned_table": {"path": "cleaned.csv"},
    "statistics": {"path": "statistics.json"},
    "figure": {"path": "figure.svg"},
    "report": {"path": "report.md"}
  }
}
```

上例 `contract` 的四个名字只是示意。正式 plan 必须**精确覆盖**当前 `case.json/output_contract` 的全部键，不多也不少。映射形式：

- `{"path": "report.md"}`：最终文件必须位于 `/app/output` 且由某一阶段声明产出；`result.json` 中该字段写相对路径 `report.md`。
- `{"path": "{output}/report.md"}`：等价绝对占位写法。
- `{"value": {"method": "actual_method", "reviewed": true}}`：直接写结构化值。`null`、空白字符串、空数组／对象，以及含这些空叶子的值均不能 seal success；数值 `0` 和布尔 `false` 是有效非空值。

四个占位符为 `{plan_dir}`、`{input}`、`{work}`、`{output}`。阶段相对路径以 plan 所在目录解析，契约相对路径以 output 解析。所有声明输出必须位于 work 或 output；契约文件必须位于 output。详见 `references/plan-schema.md`。

## 运行、恢复与封口

平台安装路径下的典型命令：

```bash
python3 /skills/weekly-skill/scripts/checkpoint_runner.py \
  --case /input/case.json \
  --plan /app/work/plan.json \
  --work /app/work \
  --output /app/output \
  --budget-seconds 900
```

- **首次运行与续跑使用完全相同的 `run` 命令**。有效前置阶段显示 `skipped`；失败、变更、输出被篡改或依赖刚重跑的阶段会执行。
- 失败后先读 `/app/output/run_ledger.json`，再读 `/app/work/failures/<stage>/attempt_NNNN/failure.json`、`stdout.txt`、`stderr.txt`。部分产物不会被控制器悄然删除。
- 修改阶段代码后，该代码必须在 `inputs` 中，指纹才会改变。输入变化使当前阶段失效，并通过 `depends_on` 强制所有下游重跑，即使上游确定性地产出了相同字节。
- 如果只需要根据已有 checkpoint 和文件重新写结果，不执行任何阶段：

```bash
python3 /skills/weekly-skill/scripts/checkpoint_runner.py --case /input/case.json --plan /app/work/plan.json --work /app/work --output /app/output --mode finalize
```

- 只读核验当前指纹、输出哈希、契约和已有 `result.json`：

```bash
python3 /skills/weekly-skill/scripts/checkpoint_runner.py --case /input/case.json --plan /app/work/plan.json --work /app/work --output /app/output --mode verify
```

退出码：`0` 表示完整成功／核验通过；`2` 表示阶段失败、被阻断、产物不完整或契约拒绝，结果是诚实 `partial`；`3` 表示参数、case、plan、路径或控制器配置错误。`finalize` 不会替失败阶段补跑。

## result.json 与证据语义

控制器保留原始 `case_id` 的值和类型，并写入 `output_contract` 的每一个原始字段。另含：

- `status`：只有全阶段成功或有效跳过、最终输出哈希复审通过、契约完整非空时才是 `success`；其他可交付情况为 `partial`。
- `sources`：case、plan 和各阶段代码／输入的实际路径、SHA256、大小；缺文件明确标记。它是字节来源定位，不是真实性认证。
- `uncertainty`：控制器和运行限制。领域不确定性、统计前提和人工确认项还必须进入领域产物与报告；控制器层面的空数组不表示科研上没有不确定性。
- `change_records`：本次运行的事件序列，包括执行、跳过及原因、失败、阻断和最终状态；完整跨次历史在 `run_ledger.json`。
- `exceptions`：超时、退出码、持续时间、失败现场、缺输出、指纹变化和空契约字段等机器可读问题。

`partial` 中尚未验证的契约路径字段为 `null`，已有路径可以保留用于检查，但必须结合 `exceptions` 和 `uncertainty` 解读。不要把 partial 报告包装成完整科研结论。

## 合成示例与详细规则

`examples/` 是“**合成示例，不是正式案例或成绩**”。运行：

```bash
python3 examples/run_synthetic.py --output /tmp/checkpoint-replay-synthetic
```

该命令真实测试一次性 analyze 失败、断点恢复、全部跳过、输入变更的下游失效、输出篡改重跑，以及空契约字段拒绝成功。输出目录必须不存在或为空，驱动不会清空用户文件。规则与限制见 `references/checkpoint-semantics.md`、`references/formal-case-boundaries.md`。
