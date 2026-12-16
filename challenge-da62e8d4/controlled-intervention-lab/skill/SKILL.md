---
name: controlled-intervention-lab
description: 对论文数值方法的两个候选执行事前登记的单因素干预实验，以候选自身基线量化参数、环境或输入变化对指标的影响，并保留论文目标比较与原始日志。适用于结果不一致需要受控差异归因的场景；不用于来源证据链建账、独立数学真值构造或无额外设计的通用运行。
---

# Controlled Intervention Lab

## 目标与最近非触发场景

本 Skill 把“两个结果不同”转化为可复核的单因素实验：固定基线，只改变一个 CLI 参数、一个环境变量或一个输入文件，观察各候选相对自身基线的指标变化。输出同时保留实际命令、环境、日志、论文目标比较、效应量和未排除解释。

若任务只需要证明参数来自何处、实际运行了什么，应使用来源/执行证据链而非本 Skill；若需要独立数学真值，应另建 Oracle。本 controller 不计算数学真值，不自动发现候选入口，不把跨候选差异全部归因于被干预因素，也不以一次效应证明普遍因果规律。

组织方合成候选必须标为合成夹具，不得称为作者代码；合成试验不得称为原作者运行、物理实验或全量 PMLB 复现。原始数据、作者仓库、论文目标或原始环境缺失时明确保留。

## 平台契约与依赖

- 只读输入：`/input/case.json`、`/input/task.md`、实际 PDF/补充材料/仓库/数据及两个候选。
- 中间文件：`/app/work`，包括实验计划和每次运行独立目录；不得修改 `/input`。
- 最终文件：`/app/output/intervention_report.json`、`intervention_report.md`、`result.json` 及任务要求的其他可编辑产物。
- 时间：总预算最多 900 秒；启动前落盘 `partial`，每次运行后更新已有证据，避免在预算末尾才写结果。
- controller：Python 3.10+ 标准库。候选的库、硬件和依赖需从实际环境另查，不得由 controller 的环境替代。

## 强制实验流程

### 1. 界定问题与材料

读取实际材料而非文件名标签。记录论文公式、参数、表图目标、数据切分、统计口径和候选真实入口，关键值保留 PDF 页码/段落/表图/公式或仓库 commit + 路径 + 行号。区分论文作者代码、第三方适配和组织方合成候选。

先确定要解释的差异是执行失败、候选间指标差、候选与论文差，还是环境/输入不稳定。每个实验只回答一个可判定问题，不能把全部可能原因塞进一次大变更加载。

### 2. 事前登记基线、干预与容差

在任何候选启动前创建 `experiment.json`：

1. `metrics`：从候选输出读取的有限数值字段；先核对其与论文指标的定义、单位、切分和聚合是否一致。
2. `effect_tolerances`：每个指标的最小可报告变化，含 `abs/rel`，用于判断干预前后是否有可检测效应。
3. `paper_targets`：论文值、来源、定位及独立声明的比较容差；没有则省略，不能用另一个候选代替论文。
4. `baseline`：固定输入与选定环境；候选 argv 包含实际参数，不能依赖未知默认值。
5. `interventions`：每项含唯一 id 和事前 `hypothesis`，且只能含 `argv_overrides`、`environment`、`input_file` 三类变化之一。一个 CLI 干预只能改一个 flag，一个环境干预只能改一个变量。

假设可以写“可能有效、无效或方向未知”，不得把预期显著性写成已观察事实。容差必须在看到输出前确定；计划有误时停止并另存修订版及原因，不能为通过而事后调宽。字段细节见 `references/experiment_contract.md`。

### 3. 运行基线和每个干预

```bash
python3 /actual/skill/path/scripts/intervention_lab.py run \
  --plan /app/work/experiment.json \
  --case /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --budget-seconds 900
```

将 `/actual/skill/path` 替换为当前 Skill 的真实加载路径。controller 先校验全部干预是否确为单因素、CLI flag 是否存在于目标候选基线 argv，再计算计划哈希。argv 数组直接执行，不经过 shell。

每次运行保存：候选、基线/干预 id、事前假设、实际 argv、cwd、观察到的选定环境、退出码、timeout、耗时、stdout、stderr、JSON 解析、指标和论文目标比较。候选或单次干预失败不阻止其他运行；缺指标不能按 0 处理。进程退出码 0 不等于数值正确。

### 4. 计算候选内效应与候选间基线差

候选 $c$ 在干预 $j$ 下的效应为：

$$
\Delta_{c,j,m}=y_{c,j,m}-y_{c,0,m}.
$$

当

$$
|\Delta_{c,j,m}|>\tau_{m,\mathrm{abs}}+\tau_{m,\mathrm{rel}}\max(|y_{c,j,m}|,|y_{c,0,m}|)
$$

时标为 `effect_detected`，否则标 `no_effect_detected`。后者仅表示未超过该次筛查阈值，不证明严格不变。缺基线或缺干预指标时为 `not_available`。

论文目标比较另算绝对误差和事前界限，`matched/mismatched/not_available` 与效应状态分栏。候选间基线 range 只描述实现组合的差异，不与候选内单因素效应混为同一证据。随机方法需要事前重复设计与离散度；本 controller 的单次运行不能替代随机不确定性分析。

### 5. 证据受限的归因

归因条目按“干预—观察—解释—替代原因—结论范围”组织：

- 改参数后指标变化：支持该候选在该输入/范围内的参数敏感性；不能自动证明论文差异全由该参数造成。
- 改环境后指标变化：支持该环境键与结果关联；还需核查库和线程实现，不能仅凭变量名推断底层机制。
- 改输入后指标变化：支持输入版本敏感性；必须同时保留两个输入版本和哈希。
- 无效应：说明该次设计未检测到变化，不证明因素普遍无关。
- 启动/解析失败：归为执行层观察，不能伪装成科学指标差。

跨候选算法、实现和数据差异若未分别控制，必须列为替代解释。没有干预证据的差异写“未定位”，不要写成确定根因。设计判读规则见 `references/attribution_rules.md`。

### 6. 输出与诚实状态

`result.json` 顶层必须含 `case_id`、`status`、`sources`、`uncertainty`、`change_records`，并将 `/input/case.json.output_contract` 的**全部字段平铺到顶层**。支持字段 mapping、列表、`fields/required_fields` 和 JSON Schema `properties/required`。

`contract_values` 仅填有实际案例证据的值。未填字段保留 `not_populated_by_intervention_runner` 并强制 `partial`，Agent 应依据报告和材料补齐，不得删除字段或伪造完成见证。

状态只能为 `success/partial/unable/refused`：

- `success` 要求全部计划运行成功且指标可解析、来源可读、契约字段完整、五类 witness 齐全、非合成；指标 `mismatched` 本身不妨碍实验执行完整。
- `partial` 用于合成示例、运行/指标失败、来源缺失、证据不全或提前终止。
- `unable` 用于 case_id 缺失或致命执行问题。
- `completion_status: complete` 只表示计划结束，不表示论文复现成功。

五类 `completion_witness` 为 `baseline_and_interventions_reviewed`、`single_factor_design_reviewed`、`paper_comparisons_reviewed`、`difference_attribution`、`raw_data_repository_status`，每项必须有真实非空记录。

## 异常与接管

仓库不可访问、数据需申请、依赖冲突、算力不足、候选 timeout、输出非 JSON、指标定义冲突时，保存实际错误与已有运行，继续可独立执行的部分并标 `partial`。不得伪造安装、作者版本、原始环境或科学数据。环境变量只记录实验明确操作的键，拒绝记录疑似 token/password/secret/credential/API key。

## 文件与合成示例

- `scripts/intervention_lab.py`：单因素校验、基线/干预运行、效应计算、论文目标比较、动态契约输出。
- `references/experiment_contract.md`：完整计划结构、占位符、状态与契约规则。
- `references/attribution_rules.md`：设计、统计口径、归因边界和自查。
- `examples/`：合成 bisection/Newton 方程求解；两个事前干预为迭代次数 8 和 OMP 线程数 2，不是正式案例答案；`example_output.md` 是本地实测摘要。

本地运行（显式提供两个可写目录）：

```bash
bash examples/run_example.sh /tmp/intervention-example-output /tmp/intervention-example-work
```

预期实际生成 2 个基线和 4 个干预运行；整体始终因合成材料为 `partial`。完整实测输出位于交付目录的 `outputs/final/synthetic-example/`。
