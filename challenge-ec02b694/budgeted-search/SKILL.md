---
name: budgeted-search
description: 面向“实验参数优化建议/实验方案设计”的下游、可复跑有限域多目标搜索。读取实际 case、论文和设备/资源约束，以 Decimal 校验网格与成本，比较三个版本化候选，生成 Pareto 支配/分层、明确权重和容差、预算与时间累计、maximin 下一点、逐轮 stopping trace、计划 Markdown/JSON 和文本 SVG。适用于有明确离散或 min/max/step 参数域、成本/响应/预算约束的案例；不用于来源账本、状态机/故障注入、连续无限域黑箱优化或把假设冒充实测。
---

# 预算约束有限域多目标实验搜索

## 1. 何时使用、何时不用

### 触发

用户要求以下任一项，且存在可枚举或可按步长离散化的参数域时使用：

- 在给定设备、材料、安全边界、机时、试剂、预算或 deadline 内提出实验参数建议；
- 比较多个候选实验方案，权衡收率/纯度/性能与成本、时间；
- 把已有观测转成下一轮网格搜索、分批筛选、Pareto 取舍或 stopping 规则；
- 需要“每个点怎么来、每轮用了多少成本、为什么停”的可复核轨迹。

### 相近但不触发/不要强行套用

- **不是**文件或出处的 provenance ledger；哈希和定位只服务于参数、响应、成本的可核验性。
- **不是**状态机、故障注入或软件可靠性测试 Skill。
- 连续无限域、需要训练复杂代理模型、没有成本口径、没有响应定义的问题，先缩小为有限域规划；不得伪造离散精度。
- 不替代实验室 SOP、安全审查、伦理审批、设备所有者确认、采购/预约，也不实际启动实验。
- 不为追求 `complete` 而猜测论文数值、历史观测、官方答案、供应商报价或未来响应。

## 2. 独立运行契约

安装位置：`/skills/weekly-skill`。脚本只依赖 Python 3 标准库；所有引用均相对本 Skill。正式运行**不联网，不运行外部评测，不使用 `--synthetic`**。

默认输入/输出：

| 项目 | 路径 |
|---|---|
| 结构化案例 | `/input/case.json` |
| 原任务 | `/input/task.md` |
| 实际论文/附件 | `/input`（递归发现，包含直接位于 `/input` 的 PDF；显式 `--materials` 可指定其他文件/目录） |
| 中间规范、来源哈希、PDF 文本 | `/app/work/` |
| 最终结果与可编辑产物 | `/app/output/` |

执行预算为 900 秒、最多 64 次模型请求。通常两次脚本调用加一次有依据的规范编辑即可完成；先保存 partial，再读材料、填规范、运行和检查，不要耗时构造连续代理模型。

## 3. 必须按顺序执行

### 3.1 Bootstrap：真实文件、哈希、早期 partial

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/optimize.py bootstrap \
  --case /input/case.json \
  --task /input/task.md \
  --materials /input \
  --work /app/work \
  --output /app/output
```

`--materials` 默认就是 `/input`，可省略；也可用显式文件或目录覆盖。默认递归会发现直接位于 `/input` 及其 `materials/` 子目录的论文，按 resolved identity 去除重复 case/task，并跳过 `work/`、`output/`、`outputs/`。task 不存在时脚本会跳过缺失 task，但 `case.json` 必须有效。所有路径也可用相对路径。

这一步立即完成：

1. 读取实际 case/task/附件；拒绝材料 symlink；
2. 对每个文件计算 SHA-256，写 `/app/work/source_manifest.json`；输出来源使用相对/明示的便携 locator，运行时绝对路径仅供哈希复核且不会进入交付产物；
3. 对实际 PDF 调用 `pdftotext -layout -enc UTF-8`，文本置于 `/app/work/source_text/Sxxx.txt`；工具缺失、失败或空文本会留痕并令最终结果 partial；
4. 先写诚实的 `/app/output/result.json`（`status=partial`）及动态 required fields；
5. 生成 `/app/work/search_spec.template.json` 和首次 `search_spec.json`。再次 bootstrap 不覆盖已填的 `search_spec.json`。

**即使后续失败，也不要删除 early partial。** 结构性非法输入返回非零；业务上无可行点/预算耗尽可以返回 0，但结果仍是 partial。

### 3.2 Agent：读实际来源并填写 `search_spec.json`

必须读 `/app/work/source_manifest.json`，再读实际 PDF 抽取文本/文本附件，而不是根据文件名或领域标签推断。逐页可用换页符 `\f` 定位 PDF；把页码、表号、章节、JSON pointer 或文本行范围写进 `source_locators[].locator`，用 `supports` 说明支持哪一条参数/方法/约束，`quote` 放短原文。论文方法不能直接证明 organizer 的设备量程或未来结果。

规范的最小字段和示例见：

- `references/input_schema.md`：输入结构与逐字段规则；
- `references/method.md`：支配、归一化、选点、预算、停止和状态公式；
- `examples/synthetic_search_spec.json`：完整的**纯合成**示范，不能复制其价值到正式案例。

填写要求：

1. **研究问题**：`hypotheses` 可证伪且有来源；`variables` 区分 factor、control、response，给单位；`controls` 有空白/参考/阴性或说明为何不需要。
2. **硬可行域**：保留 case 的 range/enum；把设备、材料或安全阈值写成 `hard_constraints`。`<,<=,>,>=` 需要数值，`in/not_in` 需要列表。安全边界只能收紧，不能为了得到答案放宽。候选越过硬约束会被排除并记录，不会偷偷 clip；候选越出 domain/grid 是非法输入，返回 2。
3. **响应**：每个 `response_metrics` 必须有单位、方向、target、acceptable tolerance、dominance tolerance、测量方法、QC/acceptance rule。`objectives` 给每个响应权重，`scalarization` 另给成本和时间权重及容差；不得依赖隐藏的“默认最优”。
4. **响应事实分层**：
   - `measured`：只用于实际历史/附件中存在的值，必须给数值和 `source_refs`；没有直接证据就不得使用；
   - `prospective_assumption`：可以做情景算术，但必须有 `rationale`，结果保持 partial；
   - `unmeasured`：`value=null`，没有单位一致的证据不能补值；
   - `synthetic_example`：只供本 Skill 回归例，正式运行会拒绝。
5. **协议**：`experimental_steps` 写准备、对照、处理、测量、QC、偏差记录的顺序；写清 replicate、randomization/blocking、blinding。若重复测量影响成本/天数，必须把数量和累计口径纳入 cost model，不能免费重复。
6. **资源**：候选 `cost_items` 须满足 `unit_price × quantity = subtotal`，总和等于 `total_cost`。新增点用 `search.per_point_cost_model`；没有它就不猜测下一点成本。所有成本/时长是 prospective planning estimate。
7. **搜索**：通常 `max_enumerated_points=512`、`batch_size=1`、`max_rounds=3`、`next_point_rule=maximin`。如全域过大，可降到有界子集，但 trace 会标记非完全枚举。停止阈值需明确，不要把“预算用完”写成“科学收敛”。
8. **风险/确认**：为设备冲突、越界、QC 失败、缺失响应、预算不足写 trigger/action；列出安全、伦理、设备可用性、预约、价格和领域专家确认项。未确认不等于被批准。

候选 ID 按 `plan_id,candidate_id,id,version` 顺序解析且必须唯一；version-only 同时作为 `plan_id/version`，其他 ID-only 以 ID 作为 identity version。候选的响应写在 `candidate_responses.<resolved_plan_id>.<metric_id>`。额外观测写 `observations[]`，给 `observation_id`、正整数 `round`、`parameters` 或候选 `plan_id`、完整或部分 `responses`。任意网格点若没有候选成本，会统一采用显式 `per_point_cost_model`。重复观测是新的 evaluation；只有硬约束可行且在剩余预算/deadline 内的 evaluation 才按记录累计，违规或资源超支的比较保留其自身成本和 would-be 算术但不消耗执行预算。不要把不同 replicate 覆盖成一条。

`output_contract.required_fields` 支持字符串数组、含 `name/field/key` 的对象数组及字段名 map；early partial 与 run 共用规范化，保留 `case_id`、重复拒绝和未知字段的 partial marker。

### 3.3 Evaluate：正式生成

```bash
python3 /skills/weekly-skill/scripts/optimize.py run \
  --case /input/case.json \
  --spec /app/work/search_spec.json \
  --work /app/work \
  --output /app/output
```

`evaluate` 是 `run` 的别名。脚本重新核对 case 和其他 manifest 来源哈希；若输入在 bootstrap 后被改动，返回 2，必须重新 bootstrap 并复查依据。默认网格/成本/支配/效用/选点均用 Decimal；SVG 坐标转 float 只负责显示，不参与决策。

正式命令不得带 `--synthetic`。只有本地算法示例外：

```bash
python3 /skills/weekly-skill/scripts/optimize.py run ... --synthetic
```

即使 synthetic 示例也始终 `partial`，图的标题和所有响应 basis 均有 synthetic 标识。

## 4. 输出及完成标准

`/app/output/` 至少包含：

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、**全部**动态 output fields、状态、来源、风险不确定性、变更记录 |
| `plan.json` | 假设、变量、对照、步骤、响应定义/单位/方法/acceptance、候选最佳已给观测、下一点、逐轮协议、成本与 stopping |
| `plan.md` | 可人工审阅的完整中文计划、三候选成本比较、逐轮记录、来源、风险和确认门 |
| `search_trace.json` | 网格/子集规则、哈希、成本累计、每轮评估、Pareto 层、每个支配者、归一化区间/权重/效用、下一点及停止理由 |
| `tradeoff.svg` | 确定性的文本 SVG：成本—主响应 Pareto 图 + 各轮最佳 utility 轨迹 + stopping/枚举摘要；无响应时明确留空 |

`result.json.revised_plan` 内嵌计划主体而非只有链接；`candidate_assessment` 恰有三个版本化候选。`validation.artifact_hashes` 是其他四个产物的 SHA-256，复核者可重算。

### 状态语义

- `complete` 仅表示**机器可检查的规划/搜索产物完整**，不表示实验已完成或科学最优已证实。要有预算路径内、响应完整且 basis 全为 measured 的观测，且关键章节无 TODO、无未知动态字段、无阻断性提取/资源问题。
- 缺实测响应、只有 prospective/synthetic 情景、无可行点、预算/时间耗尽、PDF 无法读取、TODO 未清、缺少必要协议段时保持 `partial`，并解释限制。
- output contract 中未知字段仍必须出现，写成 `{status:"partial", reason:...}`，并强制总体 `partial`；不得猜字段语义。
- `best_supplied_observation` 只是在已接纳值上按明确权重的选择，不是全局物理最优；下一轮点永远没有虚构预测响应。

## 5. 独立复核与自检

```bash
python3 -B /skills/weekly-skill/scripts/self_test.py \
  --work /app/work/budgeted-search-self-test \
  --report /app/output/self_test_report.json
```

自检使用随附且显式标记的 synthetic fixture，不访问正式输入，不联网。12 项测试验证 early partial、直接 `/input` UTF-8 材料发现/去重及输出目录排除、三候选/三轮/Pareto/admitted=320 与拒绝行零资源消耗、version-only 三候选端到端、SVG XML、不同 cwd 独立 bootstrap/run 的五件产物及 manifest 逐字节一致和便携 locator、正式模式拒绝 synthetic、off-grid 非零退出、资源超支不扣预算、未知动态字段及 required_fields 对象数组/map、有界子集声明和来源哈希门。

手工复核最小集合：

1. `result.json` required fields 与 `/input/case.json.output_contract.required_fields` 一致；状态不为假 complete。
2. 任一参数满足 domain，range 值为 `min+k×step` 且不超 max；硬约束违规点未进入 selection。
3. 逐项重算成本 subtotal 与 total；累计成本/天数与 rounds 一致。
4. 用 `search_trace.json` 的 dominance tolerances 验证分层，用 normalization ranges 和 weights 重算 utility；缺失响应不参与响应排名。
5. 下一点是未测点，maximin 可由坐标和 anchors 重算；资源不足、无可行点和 stopping 互相一致。
6. 重跑同一输入，比较 `result/search_trace/plan.json/plan.md/tradeoff.svg` 字节或哈希。
7. SVG 是可读取文本；无需 pandas/numpy/matplotlib 或外部图床。

## 6. 依赖、限制与失败处置

依赖：Python 3（建议 3.9+）、标准库；PDF 抽取利用环境已有 `pdftotext`。没有 NumPy/SciPy/pandas 等 Python 依赖，无安装、无网络、无评测命令。脚本不得调用模型；Agent 请求仅用于理解真实材料和填写规范，单次案例应远低于 64 次。

方法边界详见 `references/method.md`，尤其：

- 只支持离散 enum 和有步长 range，及逐参数硬约束；不会自动推断复杂因子交互、安全兼容性。
- capped subset 是确定性的覆盖策略，不保证找到全域最优；全域计数很大时报告 examined/total。
- enum 的序号仅用于 space-filling 距离，不声称类别有科学顺序；同距离以 canonical JSON tie-break。
- 不拟合 surrogate，不给未测点预测响应。即使实测很多，也只把历史值用于排序，不自动证明预测精度。
- utility 依赖显式权重和当前已接纳集合；不同回合归一化区间可变。它用于透明取舍，不是统计显著性或机制因果证据。
- 累计预算按 evaluations 的确定顺序作 prospective path 检查：只有无硬约束违规且累计后不超 cap/deadline 的行才 admitted 并消耗资源；违规或超支行保留 `admitted=false`、自身成本和 `would_be_cumulative_*`，不增加 planned cumulative/remaining 扣减。若真实任务把历史成本视为 sunk cost，Agent 必须在规范/确认项中说明并改列预算口径，不能暗中重置。
- PDF OCR、图片表格、手册单位换算和实验适用性仍需 Agent/专家核对；哈希只证明文件身份。

| 情况 | 行为/退出 | 必须保留的信息 |
|---|---|---|
| case/spec JSON 缺失、非 UTF-8、结构错误 | 2 | stderr 的 `INPUT ERROR`，early partial（若已 bootstrap） |
| Decimal 非有限、step<=0、值越界/off-grid、成本乘法/求和不一致、候选数不是 3 | 2 | 具体字段/候选；不 snap、不补值 |
| bootstrap 后来源内容改变 | 2 | 要重新 bootstrap 和复查来源定位 |
| `measured` 无来源、synthetic 未显式开关 | 2 | 响应 basis 错误；不能改成 measured 来绕过 |
| 硬约束彼此冲突/全子集无可行点 | 0 + partial | 冲突点、`no_feasible_point*`；不自动放松安全边界 |
| 无完整响应或全部 unmeasured | 0 + partial；若协议足以提出下一点则给出 | `unranked_missing_responses`、无 best optimum 声明 |
| 剩余预算/deadline 不足 | 0 + partial | remaining/cap、无下一点或不可负担点，并不意味着科学收敛 |
| 有界子集用尽/截断 | 根据是否有计划可 partial 或 complete planning | `complete_enumeration=false`、subset hash、examined/total；不作全域不存在证明 |
| PDF 工具缺失/失败/抽取为空 | 搜索可继续但 partial | source manifest 和 uncertainty；Agent 不得臆测 PDF 内容 |
| 未知动态 required field | 0 + overall partial | 字段原样保留、unhandled marker；不猜语义 |
| 权限/I/O 错误 | 3 | 错误类型和路径；不声称产物写入成功 |
| 数值完整但值为假设或 synthetic | 0 + partial | basis、rationale、停止仅为 scenario/stopping，不称实测收敛 |

## 7. 最小合成示例

`examples/README.md` 给出从 bootstrap 到 run 的两条完整命令。`examples/synthetic_output/` 是实际执行当前 CLI 后生成的产物，所有 case/任务/spec/响应均标为 synthetic，仅验证算法，不是正式 benchmark、真实实验数据或官方答案。

该例故意让 P-C 的 80°C 与合成的 75°C 设备阈值冲突；它被记录并排除，120 成本只出现在该比较行及 would-be 算术，不进入执行预算。其余 synthetic 值用于演示 Pareto 与三轮轨迹，之后提出两个响应未知的 maximin 下一点。候选成本、预算 700、admitted 累计成本 **320 (=60+80+60+60+60)** 都是合成算术，不是真实金额；全部六条比较的成本简单相加 440 仅用于对照，绝不是 planned expenditure。
