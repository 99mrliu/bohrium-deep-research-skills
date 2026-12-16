---
name: numeric-evidence-audit
description: 审计论文数值方法复现中的来源真实性、参数冲突与实际执行证据；将论文/附录/仓库定位、文件哈希、环境、真实 argv、日志和事前容差绑定成证据链。适用于需实际运行两个候选并回答“究竟运行了什么、指标为何可比”的任务；不替代独立数学 Oracle、受控因果干预或通用代码自动发现。
---

# Numeric Evidence Audit

## 责任与边界

本 Skill 解决“数字有结果但来源和运行条件无法复核”的问题。核心产物是来源到参数、参数到命令、命令到原始输出、输出到论文表图指标的连续证据链。候选是否数学正确、差异是否由某因素造成，必须由额外证据支持。

组织方适配代码和合成候选只能标为夹具，不得称为作者实现。合成运行不得称为原作者运行、物理实验、原始数据复现或全量 PMLB 复现。缺失论文、原始数据、仓库、许可证、评价脚本或环境信息时逐项登记，不补造。

本 Skill 不自动识别任意候选入口，不猜测命令，不计算独立数学真值，也不凭单次相关变化宣称根因。需要独立真值时使用另外的数学验证方法；需要干预归因时使用受控实验。

## 正式运行契约

- 输入：只读 `/input/case.json`、`/input/task.md`、实际 PDF/补充材料/仓库/数据及两个候选。先读取 `case.json.output_contract` 和任务限定，再决定计划。
- 工作：`/app/work` 保存计划、候选 JSON 输出和中间记录；不得写入 `/input`。
- 输出：`/app/output/evidence_ledger.json`、`evidence_report.md`、`result.json` 及案例要求的其他可编辑产物。
- 预算：最多 900 秒。先写诚实 `partial`，每完成一个候选立即更新，再补齐分析；不要把长时间计算放在首个落盘点之前。
- 依赖：Python 3.10+ 标准库。候选自身依赖必须单独核查、记录实际版本；不能因 runner 无第三方依赖而声称候选环境也可重建。

## 强制流程

### 1. 读取实际材料并建立来源表

逐个记录材料路径、角色、是否作者来源、版本/commit、SHA-256、可用性和精确定位。PDF 关键参数与指标至少保留页码及段落/表图/公式；文本保留标题、段落或行；仓库保留路径、commit、配置键或代码行。解析文本与 PDF 页面冲突时回到页面渲染核查，并保留冲突。

先回答原始代码、数据、依赖、许可证和评价脚本是否存在。找不到是 `not_found_after_search`，不可访问是 `inaccessible`，未报告是 `not_reported`；三者不可混写为“无”。

### 2. 冻结参数决策与比较口径

把正文、附录、仓库默认值、CLI 实际默认值和任务指定值并列。每个关键参数标为：

- `paper_explicit` 或 `supplement_explicit`：论文材料明确给出；
- `repository_explicit`：仓库配置明确给出；
- `inferred_from_code`：由源码推断，不是论文明示；
- `operator_choice`：复现者选择，必须给理由。

冲突不能只保留最终值。说明选用依据、影响范围和未解决歧义。论文指标与候选输出必须同名只是起点，还要核对定义、单位、数据切分、聚合方式、统计样本和有效数字。

在候选启动前写入 `plan.json`，声明所有 `paper_targets` 的来源、定位与 `abs/rel` 容差。容差来源于任务、论文或事前分析；不得看到结果后放宽。无论文目标时省略该指标并在报告中写 `not_provided`，不得用候选互相同意替代论文目标。完整结构见 `references/plan_schema.md`。

### 3. 实际运行两个候选

阅读源码和任务后填写真实 argv、cwd、输出模式与 timeout；不得假定为 `main.py`、`--input` 或固定 JSON 字段。argv 是数组，直接执行且不经过 shell。占位符仅用于明确路径，不能代替入口发现。

```bash
python3 /actual/skill/path/scripts/evidence_run.py run \
  --plan /app/work/plan.json \
  --case /input/case.json \
  --work-dir /app/work \
  --output-dir /app/output \
  --budget-seconds 900
```

将 `/actual/skill/path` 换为当前加载 Skill 的真实目录。runner 启动前验证计划并计算规范化计划哈希；记录选定环境变量，不导出全部环境以免泄露凭据。每个候选记录实际 argv、cwd、退出码、耗时、timeout、stdout、stderr、JSON 解析和源文件哈希。某个候选失败仍继续另一个。

退出码 0 和 JSON 可解析只表示执行/解析完成，不表示数值一致。 runner 的退出码：0=审计流程结束（可为 `partial` 或含失败候选），2=计划/输入非法，1=runner 自身异常。

### 4. 比较并限制结论

对每个论文目标分别保存 `actual_value`、`paper_value`、绝对误差、容差界限、来源与定位：

$$
\left|y_{\mathrm{run}}-y_{\mathrm{paper}}\right|
\leq \tau_{\mathrm{abs}}+\tau_{\mathrm{rel}}\max\left(\left|y_{\mathrm{run}}\right|,\left|y_{\mathrm{paper}}\right|\right).
$$

`matched` 只表示该指标在该口径与事前容差内一致；`mismatched` 是可报告的复现结论，不等同 runner 失败；`not_available` 表示缺指标或不可比较。论文目标不参与候选计算，也不是独立数学真值。

差异归因至少区分：已观察事实、源码/材料提供的解释、尚未排除的替代原因。没有单因素实验时，写“与……一致，但未分离……”，不要写“由……导致”。原始数据或仓库缺失时，复现结论最多限定于现有合成/适配材料。

### 5. 完成结构化交付

`result.json` 顶层必须有 `case_id`、`status`、`sources`、`uncertainty`、`change_records`，并将 `output_contract` 的**每个字段原样平铺到顶层**。支持字段 mapping、字符串列表、`fields`/`required_fields`、JSON Schema `properties`/`required` 及含 `name`/`key` 的字段项。

- 用 `plan.contract_values` 填入已有案例证据的字段；不得为追求 `success` 编造值。
- 未由 runner 或 `contract_values` 填充的字段会保留 `not_populated_by_evidence_runner`，列入 `missing_required_evidence` 并强制 `partial`；Agent 应根据实际证据补齐，不能删字段。
- `status` 仅用 `success/partial/unable/refused`。`success` 要求 case_id 可用、至少两个候选均执行并解析、来源可读、契约字段有证据、`completion_witness` 五类记录齐全且非合成。指标不一致本身不妨碍一次完整审计为 `success`。
- `completion_status: complete` 只表示 runner 跑完，不等于论文复现成功。合成示例始终 `partial`。
- `sources` 带路径与哈希；`uncertainty` 写材料、环境、参数和统计边界；`change_records` 写明 runner 自身未修改候选/输入及实际生成文件。

`completion_witness` 必须含非空的 `materials_reviewed`、`parameter_provenance_complete`、`paper_comparisons_reviewed`、`difference_attribution`、`raw_data_repository_status`。这些记录必须对应真实检查，不是状态开关。

## 异常接管

- 仓库/数据不可访问：保留 URL、版本线索、错误与缺失影响，继续可做的材料审计并标 `partial`。
- 依赖冲突/算力不足：记录实际错误和已尝试命令，不伪称安装或运行成功。
- 候选超时/非零/输出无效：保存日志，继续另一个，指出人工接管入口。
- 指标定义或单位不一致：标不可直接比较，先核对口径；不得只做数值相减。
- 计划有误：停止并另存修订计划，保留原因；不得运行后静默改容差或参数。

## 文件与合成示例

- `scripts/evidence_run.py`：计划校验、文件哈希、环境快照、隔离执行、论文目标比较、动态契约输出。
- `references/plan_schema.md`：计划字段、占位符和完成门槛。
- `references/evidence_rules.md`：来源、冲突、容差、归因措辞与自查。
- `examples/`：显式标注的合成积分夹具；两种方法与 n=100/n=12 冲突，不是预写正式案例答案；`example_output.md` 是本地实测摘要。

本地最小示例（两个目录必须显式指定且可写）：

```bash
bash examples/run_example.sh /tmp/evidence-example-output /tmp/evidence-example-work
```

预期：两个候选均实际运行；梯形法超出 0.00005 绝对容差，Simpson 法在容差内；整体因合成材料而为 `partial`。实际完整输出见交付目录的 `outputs/final/synthetic-example/`。
