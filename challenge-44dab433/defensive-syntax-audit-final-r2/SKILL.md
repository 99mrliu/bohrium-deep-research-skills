---
name: defensive-syntax-audit
description: 用于科研讨论正文的句法/语篇诊断与逐项编辑，特别是“先提出全称或普遍强主张再否认”、hedge stacking、无据机制疑虑、重复退让及空泛元话语；在编辑要求要求精简冗余防御性表达、且提供完整原稿与研究材料时触发。不用于证据账本、文献真实性审计、统计复算、一般语法润色、全文改写、事实增补或没有材料可回查的批量删句；真实科学限定、阴性结果、非随机设计、数值、比较对象、后续建议、忠实翻译及锁定文本不是待清除的防御性表达。
---

# 科研写作：冗余防御性句法审计

## 目标与边界

你的任务是完成**全文通读 → 句法/语篇诊断 → 材料回查 → 候选与补充改动逐项处置 → 完整正文生成**，不是按词语命中批量删减。最终文本必须仍是完整、连贯的讨论正文；最终回复本身也应交付完整修订正文及主要改动依据，而不是只给文件路径。原稿已经准确、简洁时，全部 `retain` 且不改正文是合格结果。

只使用 case、随附材料和编辑要求。不得联网，不得读取或使用个人凭据，不得虚构文献、实验记录、引文、结果或解释。脚本与参考文件均通过本 Skill 的相对路径调用；不要假设某台机器的绝对路径。

## 1. 完整读取并识别原稿

1. 读取 `/input/case.json` 的全部字段、`/input/materials/` 中全部相关材料以及编辑要求，不能只读摘要或开头。
2. 根据 case 的 draft/manuscript 指示、材料角色和文件内容识别**完整原稿**。若 case 只给出 `materials` 列表而没有 draft 字段，逐份读取后按内容识别：`original`/原稿/完整讨论稿通常是待修订正文，`evidence`/研究记录/编辑要求是核验材料；不得把证据摘要或编辑清单当成正文。若存在多个稿件，按编辑要求选择；无法可靠判定时选择最有依据者，把歧义写入 `uncertainties`，不得悄悄拼接版本。
3. 区分研究记录、原稿、忠实翻译、编辑要求和锁定文本。忠实翻译与 locked text 必须逐字保留；真实设计限制、数据、比较对象、阴性结果和后续建议也属于保护内容。
4. 在 `/app/work` 中操作，最终只向 `/app/output` 写交付物。材料不足或流程异常时仍尽可能写出完整原稿作为安全正文，并诚实输出 `status=partial` 和非空 `uncertainties`。
5. 通读后先写一份内部必要信息清单：数值及单位、比较对象与方向、阴性结果、设计/因果边界、研究范围、后续建议、忠实翻译与锁定文本。这份清单先于任何删改；把其中最重要的原句登记到 revision 的 `preservations`，以便 finalize 逐字守门。

## 2. 扫描候选，不把命中当作删除建议

运行：

```sh
python3 <SKILL>/scripts/defense_diagnostics.py scan \
  --case /input/case.json \
  --draft /input/materials/<draft> \
  --out /app/work/scan.json
```

脚本实际加载 `<SKILL>/references/defense_patterns.json`，保留段落、句子及原稿字符 offsets，识别：

- `universal_then_denial`：同句或相邻句先扩大为全称、共识或普遍强主张，再撤回或否认；
- `hedge_stacking`：同句多个 hedge 信号叠用；
- `unsupported_speculation`：机制、原因或解释性推测候选，而非已判定无据；
- `empty_meta_discourse` / `repetitive_concession_or_meta`：空泛元话语或重复退让候选。

扫描结果只用于定位。候选中的 `deletion_recommended=false` 是有意设计：**任何候选都只能由 Agent 结合完整材料决定 `retain`、`rewrite` 或 `delete`，不得按规则命中自动删除。** 同区间次级诊断合并在一个候选下，应一并处置。真实阴性、非随机设计或未来建议即使出现 hedge，也不能仅因词形建议删除。

**扫描不是召回率上限。** 通读 scan 的全部段落和句子，检查规则未命中的空泛退让、无据疑虑、重复防御和拗口框架。对确认冗余且规则未覆盖的原文，使用 revision 顶层 `additional_changes`；不要为了完成指标改写准确内容，也不要把补充通道当成全文重写许可证。

## 3. 逐句科学判断

参考 `<SKILL>/references/judgment_guide.md`，对每个 candidate_id 独立回答：

1. **句法功能**：是否存在“先树立无人持有的全称命题，再否认”的稻草人结构？多个 hedge 是否分别承担不同校准功能？退让是否重复且无新增信息？
2. **材料支持**：推测、原因、机制和替代解释是否在研究记录中有直接依据？证据的 `source+quote` 能否逐字回查？没有依据时不得补造证据。
3. **科学保护**：句中是否有数据、比较对象、阴性/无效结果、真实限制（如非随机、观察性设计）、后续建议、忠实翻译或 locked text？有实质科学内容时，优先保留或只移除外围框架；若无法无损修改则 `retain`。
4. **语篇效果**：删除后是否改变论断强度、因果含义、比较方向、段落衔接或结论边界？准确且必要的校准不是冗余。
5. **处置**：
   - `retain`：原句准确、有必要、受保护或材料不足；`after` 省略或等于 `before`；
   - `rewrite`：能依据材料保留全部实质并去掉冗余；提供非空且不同的 `after`；
   - `delete`：整个候选区间都没有必须保留的信息，且有材料依据支持删除；`after` 为空。

逐候选写 `rationale` 和至少一条 `evidence: [{source, quote}]`。`quote` 必须来自对应 source 的逐字片段；保留决定也需要材料理由。删除或改写必须有研究记录、case 或编辑要求依据，不能引用原稿自身证明编辑合理。不得用“脚本命中”代替材料依据。

## 4. 生成 revision 并验证完整正文

按 `<SKILL>/references/runtime.md` 的 schema 写 `/app/work/revision.json`，必须覆盖 scan 中每个 candidate_id。`before` 逐字等于候选原文。可以附 `revised_text` 作交叉检查；若提供，它必须与按各项 after 生成的正文完全一致。删除整个段落时不要留下空段：finalize 会折叠该整段删除留下的段间空行后再比对（提供未折叠的 `revised_text` 只要其余正文一致也可通过）。全部保留或无候选时，填写非空 `no_change_reason`。

补充改动每项包含 `before`、`after`（删除时为空串）、`rationale`、`evidence`。`before` 必须逐字来自原稿，且不得与任何 scan 候选区间重叠；命中区间的编辑仍走 candidate decision。补充区间限于局部：`before` 与 `after` 都不跨段、均不超过两句、不覆盖整篇；`after` 为空表示删除，不能借此做全文重写或扩写。唯一命中可省略 `occurrence`；同一文本出现多次时，必须为每处写明从 1 开始的 `occurrence`，分别说明理由，不能用一个记录全局替换。补充改动不得引用 draft 自证，并接受同样的锁定文本、数值和保护句检查。

`preservations` 登记关键必要信息，每项含 `original_quote`、`revised_quote`（默认同原文）、`rationale` 和材料 `evidence`。原文必须逐字存在于原稿，修订稿也必须保留相同文字和出现次数（不能减少，也不能为强调而复制增加）；数据、比较方向、阴性结果、非随机因果边界、末段建议等应优先登记。锁定范围不只来自 case 时，也用此账本明确保护编辑要求中的原句。

完整正文质量优先：只做有材料依据的最小修改。删除整个防御句前，先试能否去掉无实质的框架而保留真实信息；同一发现的多余退让可合并，但不同真实限制不得合并丢失。保持段落顺序、结尾和原有信息密度，不新增文献、机制、数字或更强结论。`examples/run_additional_synthetic.sh` 展示候选改写、未命中句改写、重复文本逐处删除和必要信息账本的完整流程。

运行：

```sh
python3 <SKILL>/scripts/defense_diagnostics.py finalize \
  --case /input/case.json \
  --draft /input/materials/<draft> \
  --scan /app/work/scan.json \
  --revision /app/work/revision.json \
  --output /app/output
```

finalize 会验证：候选覆盖、before/after、原稿与 scan 一致性、证据 source+quote、锁定文本、数值多重集合、受保护科学句、必要信息账本、完整正文及 partial 不确定性。验证失败返回非零，同时尽量以原稿作为安全正文输出 `status=partial`；必须阅读错误并修正，不得把失败结果当作成功交付。

## 5. 交付前复核

`/app/output` 必须包含：

- `result.json`：至少含 `case_id`、嵌套的 `result.text`（完整修订讨论正文）、`evidence`、`status`、`uncertainties`；
- `revised_discussion.md`：与 `result.text` 完全一致的完整正文，不是摘要、建议清单或 diff；
- `diagnostic_report.md`：逐候选定位与依据、补充改动、必要信息账本、完整逐段映射和覆盖首末段的句级 diff。

最后逐段对照原稿与材料：确认没有遗漏正文，没有误删真实限制或数据，没有新增无据主张，locked text 与忠实翻译逐字不变。删改后通读相邻句与段落，确认指代明确、衔接自然、没有孤句、重复或残留空段；整段删除后段落数与保留内容相符。最终回复必须完整复述 `result.text` 的修订讨论正文，再简述主要改动和材料依据；不能只交摘要、diff、建议清单或文件位置。仍有材料缺失、稿件歧义或未能验证之处时，使用 `status=partial` 并具体列出非空 `uncertainties`，不得宣称完全解决。
