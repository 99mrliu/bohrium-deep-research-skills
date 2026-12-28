---
name: causal-verification-planner
description: 当已有观测证据、需要鉴别竞争机制并设计复核或后续实验时，验证证据—机制—判别动作链、反证、混杂与成本/风险约束，并用来源 SHA-256、可解析 JSON 定位和可观察预测阻止伪证据；仅在需要解释/复核实验证据时触发，不用于纯数值统计、曲线重算或纯文献综述。
---

# causal-verification-planner：因果鉴别与复核设计

## 用途与边界

本 Skill 解决的是**已有观测之后该信哪种机制、下一步做什么才能区分它们**，不是再实现一条统计管线。

它要求把每个机制写成可被观测结果支持或反对的候选，把每个复核/实验写成带具体目标来源、可观察判据、成本、时间和风险的判别动作。脚本只做确定性校验与计数：

- 不读取原始材料后自动猜原因；
- 不从自由文本提取趋势或异常数值；
- 不拟合因果效应、不生成 p 值或伪概率；
- 不编造日志、湿实验、设备状态、专家意见或安全许可；
- 不把“相关”改写成“已证明的因果”。

**应触发**：实验现象存在多个竞争解释；需要区分仪器漂移与样品/批次效应；需要判断论文阈值与工作簿结果是否一致；需要为异常设计反证检查；需要按资源约束安排复核顺序。

**不应触发**：任务只需描述统计、显著性检验、曲线拟合或重算既有指标；任务只是文献综述、论文总结或格式转换；没有观测证据、只能凭空提出机理。遇到这些情况，应使用相应统计/文献 Skill，而不是本 Skill。

## 运行时契约

- 输入：`/input/case.json`（含 `case_id` 与 `output_contract`）、`/input/task.md`，以及任务材料。
- 工作目录：`/app/work`；成果目录：`/app/output`。
- 必交：`/app/output/result.json`，并生成 `/app/output/review.md`。
- 中间产物：`/app/work/review.json`（由 Agent 依据真实材料撰写）、`/app/work/adjudication.json`（脚本生成）。
- `result.json` 保留原始 `case_id` 和完整 `output_contract`，并包含 `status`、`sources`、`uncertainty`、`change_records`、`limitations`。
- 状态只能是 `success`、`partial`、`unable_to_determine`。
- 脚本仅用 Python 3 标准库，路径均由命令行显式给出。下文 `$SKILL_DIR` 指本 bundle 根目录；不要假设固定的安装前缀。
- 每个 `source`/`target_source` 自动记录文件 SHA-256、字节数和定位语义。JSON 文件支持 `/materials/run_log/0` 与 `$.materials.run_log[0:4].reference_delta_mm` 等定位；不存在的 JSON 定位会阻止 success。读取材料后应把当时的 SHA-256 写入 `expected_sha256`，版本变化后旧计划不能冒充当前证据。

## 固定工作流

### 1. Partial-first

先落盘骨架，任何中断都留下诚实结果：

```bash
python3 "$SKILL_DIR/scripts/adjudicate.py" init \
  --case /input/case.json --work-dir /app/work --output-dir /app/output
```

此时 `result.json` 必为 `partial`，五段为空，不得把空结果说成分析完成。

### 2. 阅读真实材料并撰写 review

1. 读 `/input/task.md` 与 `case.json`，明确决策问题、允许动作、资源和合同字段。
2. 打开实际材料，记录**具体定位**：xlsx 的 sheet/cell/range、PDF 的 page/table/figure、代码的 symbol/line、JSON 的 pointer、曲线的文件与区间。
3. 按 `references/review_schema.md` 写 `/app/work/review.json`。候选必须有变量与方向；观测必须带 `source{file,locator}` 和 `quality`；检查必须有 `target_source`、`predictions`、`observable_criterion`、正数 `cost`/`time`、`risk` 和 `required_confirmation`。
4. 只有真实存在且可回查的专家确认才能写入 `expert_confirmations`。计划中的检查不是已执行结果。
5. 不把官方答案、常识或模型记忆当作证据；示例只演示结构，不含正式案例结论。

### 3. 校验并生成结果

```bash
python3 "$SKILL_DIR/scripts/adjudicate.py" adjudicate \
  --case /input/case.json --review /app/work/review.json \
  --input-dir /input --work-dir /app/work --output-dir /app/output
```

随后目检 `work/adjudication.json`、`output/result.json`、`output/review.md`，确认：

- 所有 `sources` 都能按 file/locator 回查；
- 高区分与低区分检查的计数符合预测文本；
- 共享混杂、无支持候选、无反证测试候选被如实标出；
- 成本/时间没有 0、缺失或“默认无限”；
- `limitations` 精确说明缺什么，而不是用空泛免责声明掩盖。

### 4. 退出码与状态

- `0`：`success`。引用、schema、合同字段、资源和判别动作均通过。
- `2`：`partial`。有可用复核内容，但存在引用失败、字段空缺、缺 cost/time/risk、无判别动作、超预算或待确认等错误。
- `3`：`unable_to_determine`。review 缺失、不可读或不是 JSON 对象。
- `4`：case 不可读或缺 `case_id`。

`success` 时若合同字段为空、引用失败或无判别动作，必须非零退出；不得强行改状态。`partial` 可保留诚实限制和已完成的可用部分。

## 核心数据结构

完整定义见 `references/review_schema.md`。最小对象：

- `research_goal`：要做的因果决策。
- `hypotheses[]`：`id`、`variables`、`direction`。
- `observations[]`：`id`、`observation_type`（trend/anomaly/context）、`statement`、`source{file,locator}`、可选 `value`/`unit`、`quality`。
- `candidates[]`：`id`、`statement`、`support_ids`、`oppose_ids`、`untested_assumptions`。
- `controls[]`：`id`、`kind`、`statement`、`candidate_ids`、可选 `source`。
- `checks[]`：`id`、`stage`（recheck/next_experiment）、`action`、`target_source`、`observable_criterion`、`predictions`（candidate→expected observation）、`cost`、`time`、`risk`、`required_confirmation`。
- `resources`：显式上限、设备与约束。
- `expert_confirmations[]`：真实确认及其来源。

`observation_type` 由 Agent 根据材料选择，脚本不自动分类。`trends` 与 `anomalies` 只复制对应观测，绝不生成未提供的数值。

## 判别与排序规则

详见 `references/decision_rules.md`。要点：

1. 对每个 check，将每个候选的预测文本规范化后两两比较；不同预测构成一个“被区分的候选对”。
2. 报告 `distinct_candidate_count`、`distinguished_pair_count` 和具体 pair；这是覆盖计数，不是概率。
3. 有效 check 先按区分 pair 数降序、再按区分候选数降序，然后按 cost、time、risk、id 升序确定性排序。
4. 明确声明该顺序**不是因果概率**，也不是“第一项必然正确”。
5. 找出无有效支持、无有效反证测试、以及被同一混杂因子共同影响的候选。
6. `cost`/`time` 必须是显式正有限数；缺失、0、无穷和隐藏默认值都是错误。`risk` 必须显式；高风险需真实确认，否则只能保持待确认的 partial。
7. 每个 check 的 `target_source` 必须能回查，`observable_criterion` 必须能说明什么观测算支持哪一预测。

## 三类官方任务形态的适配

以下只说明**如何组织证据和判别动作**，不预制任何答案、数值或结论。

### A. 原始弯曲曲线 + MATLAB/workbook

- 先区分证据层级：原始 trace 文件、MATLAB 脚本/变量、workbook 派生表。分别引用，不把派生表当原始测量。
- 观测可涉及曲线段、峰值/斜率/残余变形、重复间差异；locator 写到文件与区间、sheet/cell 或脚本 symbol/line。
- 竞争机制可包括仪器漂移、夹具/对中、试样差异、批次/环境、预处理或单位/对齐错误；只在材料支持时列为候选。
- 判别动作可重跑固定原始 trace 的分析、回放校准记录、交换夹具/试样顺序，或补做空白/标准件对照。每个动作写明预期观测差异、成本、时间和风险。
- 不因曲线“看起来像”某机制就自动归因；不伪造 MATLAB 运行日志或设备记录。

### B. Iris 5 split × 2 estimator 的计算复核

- 这是计算证据审计，不设计湿实验，也不另造统计管线。引用数据文件、split 定义/索引、随机种子、预处理代码、estimator 实现与指标输出。
- 竞争机制可包括划分敏感性、estimator 实现差异、预处理/泄漏、聚合或指标口径错误；以材料中真实存在的实现为依据。
- 判别动作应固定 seed、split 编号、预处理和指标，再做可复现重跑或单因素替换。预测要写成“固定同一 split 时两 estimator 指标是否一致”“替换 split 后排序是否翻转”等可观察判据。
- `cost`/`time` 可用计算资源单位，但仍须显式正数；不把计算复核写成需要安全许可的湿实验。
- 不预制“哪个 estimator 更好”，也不把 5×2 的重复当成因果独立样本。

### C. Cefixime workbook + paper

- 严格区分论文阈值/方法声明与工作簿计算证据：论文引用 page/section/table，工作簿引用 sheet/cell/formula/命名区域。两者不得混为同一来源。
- 观测可包括工作簿标曲、回收率、精密度、判定列与论文阈值的对应关系；数值只在真实单元格存在时记录。
- 竞争机制可包括阈值转录错误、公式/引用范围错误、单位或稀释换算、批次/样品制备差异、论文与工作簿版本不一致；没有材料时不得补造批次或实验记录。
- 判别动作可回查公式依赖、用固定输入复算单个单元格、对照论文表格重建判定列，或补做有来源的对照测量。预测必须指向具体单元格/表项或可观察实验判据。
- 不把“工作簿显示合格”直接说成“论文方法已验证”，也不把论文阈值当成工作簿实测结果。

## 五段输出与扩展字段

`result.json` 与 `review.md` 必须包含：

1. `trends`：只来自 `observation_type=trend` 的 observations，保留 id、statement、source、quality、可选 value/unit。
2. `anomalies`：只来自 `observation_type=anomaly` 的 observations。
3. `cause_candidates`：候选陈述、支持/反对证据 id、未检验假设、是否有判别测试、共享混杂。
4. `recheck_steps`：`stage=recheck` 的有效检查，带判别计数和资源。
5. `next_experiments`：`stage=next_experiment` 的有效检查。

另含：

- `experimental_plan`：全部有效检查的确定性排序；
- `evidence_and_risks`：覆盖缺口、共享混杂、资源使用、验证问题；
- `confirmations`：只复制真实专家确认，列出缺失确认，明确脚本不授予许可。

五段中的趋势与异常不得由脚本从文本推断；没有对应观测就为空，并在 `limitations` 说明。`output_contract` 支持常见形态（字段列表、`required_fields`、`fields`、JSON Schema `properties/required`、嵌套 schema、直接字段映射）。无法解析时保持 `partial`，不得猜合同。

## 质量底线

- 每个候选至少有清晰的变量/方向或可检验陈述；每个检查至少能回查目标来源和一个可观察判据。
- 预测必须写可观察结果（对象、变量、方向、阈值/区间），不能只写“更可能”“更不可能”。文本规范化只用于计数，不是语义理解或概率。
- 支持、反对、未检验假设分开写；反证不是“没有支持”的同义词。
- 共享混杂必须显式：同一批次、同一时间段、同一操作员或同一次校准不能当作独立证据。
- 资源受限时缩小检查范围或拆分阶段，不能把成本写成 0 或省略。
- 高风险动作只作为待确认计划；没有真实确认就保留 `partial`。
- 合成示例明确标注“合成示例，非正式案例结果”，不得对应任何官方答案。

## 最小示例

`examples/case.json`、`examples/review.json`、`examples/example.md` 是一个**合成示例，非正式案例结果**：虚拟仪器漂移与批次混杂两个候选，包含多个带具体定位的观测，以及一个高区分检查和一个低区分检查。运行方法见 `examples/example.md`。

## 自查与回归

```bash
python3 "$SKILL_DIR/tests/test_adjudicate.py"
```

回归覆盖成功路径、确定性、来源哈希过期、JSON 定位失败、非观测预测、候选覆盖、缺成本、缺确认、无判别动作、坏合同和不可读 review。测试只使用本目录的合成材料。
