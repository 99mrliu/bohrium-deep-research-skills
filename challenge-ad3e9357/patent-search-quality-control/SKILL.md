---
name: patent-search-quality-control
description: 用于专利与技术文献检索的过程质量控制、覆盖闭环和运行契约韧性；在已有查询与候选记录上检查契约字段镜像、检索覆盖、排除理由、遗漏、异常、冲突和最终 result.json，尤其适合空结果、限流、权限失败、材料缺失或需要尽早保存部分结果的任务。
---

# 专利检索过程质量控制

## 何时触发

用户要求完成专利或技术文献检索，并出现以下任一需求时使用本 Skill：

- 控制检索过程质量，核对查询是否覆盖既定范围，而不只罗列文献；
- 建立“覆盖要求 → 查询 → 候选 → 排除 → 遗漏 → 补救”的可审计链路；
- 处理空结果、限流、鉴权/权限失败、接口异常、材料或字段缺失、候选冲突；
- 在 900 秒运行预算内先保存可用的部分交付，再增量完善；
- 按原始 `output_contract` 生成并校验 `/app/output/result.json`。

本 Skill 是**运行记录的质量控制器**，不是联网检索器。Agent 应在授权来源中实际检索并如实记录，脚本只规范化、交叉检查和校验这些记录。

## 何时不触发

- 仅需核验某来源本身是否真实、某网页是否伪造，或鉴定上游证据真伪；
- 仅需解释优先权日、申请日、公开日等日期语义；
- 仅需专利号归一化、专利族归并或法律状态登记核验；
- 需要重新建设一套抓取、抽取或证据生成管线；
- 专利撰写、侵权判定、自由实施分析或法律意见。

这些事项可作为输入中的限制或冲突被记录，但本 Skill 不替代相应专门流程，也不绕过权限、付费墙或限流。

## 固定运行位置与输入

平台运行时读取真实文件，不根据文件名猜内容：

- `/input/case.json`：只读的案例事实、`case_id` 与原始 `output_contract`；
- `/input/task.md`：只读的原始任务要求；
- `/app/work/runtime_record.json`：Agent 在实际检索中增量维护的运行记录；
- `/app/work`：运行记录、增量检查点和临时中间状态；
- `/app/output`：最终结果，主结果固定为 `/app/output/result.json`。

不得改写 `/input`。先建立仅含 `research_question`、覆盖要求和空查询列表的运行记录并执行一次脚本，以保存骨架；实际检索后，再把真实执行记录增量写入 `/app/work/runtime_record.json` 并重跑。记录中不得替换 `case_id` 或 `output_contract`。

运行记录应尽量提供：

- `research_question`、`scope.required_coverage` 或 `coverage_requirements`；
- `queries`：每项含 `query_id`、`source`、`query`、`coverage_ids`、`status`，以及实际存在的版本、查询时间、过滤条件和异常信息；状态用 `completed`、`empty`、`planned`、`permission_denied`、`rate_limited`、`interface_error`、`timeout`；
- `candidates`：每项含 `candidate_id`、`title`、`source`、`locator`、`matched_query_ids`、`coverage_ids`、`relevance`、`decision`；排除项还须 `exclusion_reason`；
- 可选 `exclusions`、`omissions`、`conflicts`、`materials`。缺失的可选集合不会被补造成已执行工作。

空数组表示实际为空；缺字段表示不知道，两者不得混用。脚本不会自行生成文献、来源、查询日期、访问结果或覆盖结论。

## 必须执行的工作流

1. **立即建骨架**：开始运行即创建 `/app/work` 与 `/app/output`，先写出诚实的 `partial` 骨架和运行记录。读取案例后再递归镜像契约，不能等到检索结束才首次保存。
2. **读取并登记**：读取实际 `case.json`、`task.md`，记录任务文件摘要与材料可用性。材料缺失、无权限和读取异常分别记录，不把“未读取”写成“无相关内容”。
3. **规范化运行记录**：只规范查询状态、标识和关联字段；保留异常。不得将失败查询改为空结果，也不得将计划查询改为已执行。
4. **建立覆盖矩阵**：逐条连接覆盖要求、查询、候选、排除及遗漏；无映射项进入 `UNMAPPED` 并触发质量门失败。遗漏必须有关闭依据或后续动作。
5. **执行质量门**：检查输入、查询、候选可追溯性、排除理由、遗漏闭环、冲突和输出契约。具体判定见 `references/quality-gates.md` 与 `references/omission-closure.md`。
6. **保存阶段检查点**：初始化、输入加载、覆盖矩阵、质量门、最终校验后均原子写入 `/app/work/checkpoints/`，同步更新 `/app/work/work_record.json` 和 `/app/output/result.json`。后续阶段失败时保留最近一个可恢复状态。
7. **递归镜像并校验契约**：保留 `case_id` 以及原 `output_contract` 声明的全部字段和嵌套结构。按声明类型安全缺省：对象 `{}`、数组 `[]`、字符串 `""`、数值 `0`、布尔 `false`、可空值 `null`；缺省不等于完成，未填字段写入 `missing_fields` 或 `defaulted_fields`。规则见 `references/contract-mirroring.md`。
8. **尽早交付、增量改进**：900 秒是总上限，不是等待目标。先确保骨架、异常和限制可恢复，再补充矩阵与校验；接近预算时停止扩展，保存当前诚实状态。

在 Skill 根目录运行（路径可按实际安装位置替换，但四个参数都必须显式给出）：

```bash
python3 scripts/run_case.py \
  --case /input/case.json \
  --task /input/task.md \
  --record /app/work/runtime_record.json \
  --work /app/work \
  --output /app/output
```

脚本仅使用 Python 3 标准库，不安装依赖。退出码：`0 = ok`，`2 = partial`，`1 = failed`；命令参数错误也为非零。即使结果为 `partial`，也会先落盘结果和缺失说明。

## 最终输出契约

`result.json` 至少包含：

- `case_id`：原案例标识，不可编造；
- 原 `output_contract` 的**全部字段**，包括所有嵌套声明字段；
- 可审计的 `queries`、`candidates`、`exclusions`、`coverage_matrix`、`quality_gates`；
- `sources`、`uncertainties`、`limitations`、`missing_fields`、`errors`、`change_records` 和最终校验信息。

若原契约的根对象声明 `additionalProperties: false`，只输出契约字段及强制的 `case_id`，不擅自添加其他根字段。数组元素也按契约裁剪或镜像。

`status` 必须诚实：

- `ok`：所有质量门通过，契约结构有效且没有未说明的必填字段缺失；空结果可以 `ok`，但只表示所述查询已执行且零命中，不表示文献不存在；
- `partial`：仍有可用结果，但存在未执行/失败查询、未闭环覆盖、待定候选、冲突、材料缺失、未填契约字段或其他质量门失败；
- `failed`：案例无法解析、缺少案例标识或输出契约等导致核心交付无法成立。能写文件时仍保存失败原因；无法写输出时向标准错误报告并非零退出。

不得用类型默认值、空数组或模板文字掩盖缺失。不得把来源可追溯性检查声称为来源真实性、法律状态或日期语义已核验。

## 合成示例与自测

`examples/` 内全部为明确标注的“合成示例”，不是平台正式案例或预写答案。`examples/COMMANDS.md` 给出成功与部分结果的复现命令；`tests/test_synthetic.py` 实际端到端运行脚本，检查成功退出、部分结果退出码、契约字段以及缺失字段说明。
