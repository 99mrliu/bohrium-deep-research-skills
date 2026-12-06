# 论文逻辑与论证审查报告：SYNTHETIC-ML-SPLIT-001

> **SYNTHETIC / 合成示例：虚构计算材料与机器学习论文，仅验证裁决工作流，非正式审查结果。**

- **运行状态**：partial
- **正式 findings**：1（仅 confirmed；允许为 0）
- **主动驳回**：1；**待复核**：1
- **质量门**：通过；候选格式/覆盖错误 0 项
- **逐段通读**：pass，16/16 passages

## 覆盖矩阵

| 分面 | 状态 | 说明 | 覆盖 passage 数 |
| --- | --- | --- | ---: |
| 事实核验 | pass | 核对摘要与结果中的 0.91、negative control 0.48 及结论口径；未发现另一项事实数值矛盾，假设句误报已驳回。 | 4 |
| 引用支持 | pending | 已核对正文 [1] 与虚构书目对应关系，但被引全文未提供，无法判断 proves/sufficient 的真实支持范围。 | 2 |
| 方法设计 | issues | 检查样本族、记录级随机划分与研究问题；同族横跨 train/test 不能支撑 unseen chemistries，由 C001 正式记录。 | 4 |
| 统计报告 | pass | 仅核对稿件报告的 0.91 与 negative control 0.48 口径一致；本任务不做原始数据复算，未把未报告置信区间强行凑成缺陷。 | 2 |
| 论证链 | issues | 从记录级划分到族外泛化存在推理跳跃；已排除未见构型这一最强无辜解释，并在 C001 给出逐句降级。 | 4 |
| 学术规范 | pass | 检查合成标识、negative control 角色、讨论限制与结论收窄；未发现论证相关透明度的新增独立根因，不评价文献格式。 | 4 |
| 跨章节对应 | issues | 已对照摘要、引言、方法、结果、讨论和结论；摘要强主张与方法/结果不符由 C001 记录，结论的较窄表述不被误报为另一矛盾。 | 6 |

## 正式 findings（经对抗式裁决）

### SYNTHETIC-C001｜unsupported_generalization｜high

- **root_cause_id**：`random-split-family-overlap`
- **分面**：方法设计
- **位置**：manuscript.md / abstract / p-4de940b28daa64c3
- **指控原文**：
> Our random-split model generalizes to unseen chemistries, achieving 0.91 accuracy on materials not represented in training.
- **指控与裁决理由**：主张的测试独立性与实际划分单位不一致；同族横跨两侧是稿件内部直接证据，因此结论强度超过设计能够支撑的范围。
- **上下文复核**：完整摘要段落仍把 unseen chemistries 与 not represented in training 作为作者自己的性能主张，后一句没有把其限定为族内插值。
- **作者角色**：author
- **最强无辜解释**：最宽松解读是作者把 unseen chemistries 不严谨地用作 unseen strain configurations 的同义词，仅想表达同族内未见过构型的插值性能。
- **为何替代解释不成立**：若作者实际意指未见应变构型，则必须使用 configurations 而非 chemistries/materials not represented；结果明确列出 F07、F03、F11 同时位于两侧，且讨论承认没有 family-disjoint 实验，所以族外泛化这一替代解释没有文本依据。
- **反证检查**：已检查方法、结果、讨论和结论；结论虽收窄为随机划分性能，但没有独立的族 disjoint 实验来挽救摘要中的 unseen chemistries 主张。
- **严重度三因素**：主结论影响=high；可复现性影响=moderate；修复范围=localized。摘要核心卖点受影响，划分目标也会被误读；但可通过逐句降级摘要并明确评估范围完成局部修复，不需伪造新实验。
- **逐条证据**：
  - `accusation` / `p-4de940b28daa64c3` / author：这是被指控的强泛化主张，包含 unseen 与 not represented 两个明确范围表述。
> Our random-split model generalizes to unseen chemistries, achieving 0.91 accuracy on materials not represented in training.
  - `comparison` / `p-7ad05a779dc03fe0` / author：方法说明划分单位是所有记录，并明确没有按材料族分组，不能推出化学体系独立。
> We randomly split all records 80/20 into training and test sets without grouping by material family.
  - `comparison` / `p-5931b610c936559d` / author：结果直接列出三个同族记录横跨训练与测试的反证，排除测试材料族均未出现的解释。
> Family F07 appears in both training and test partitions; F03 and F11 also have records on both sides.
- **可执行修订**：对 `p-4de940b28daa64c3` 中下列 target_quote 执行 **downgrade**：
> Our random-split model generalizes to unseen chemistries, achieving 0.91 accuracy on materials not represented in training.
- **replacement_text**：
> On a random record-level split, the model achieves 0.91 test accuracy; this evaluates interpolation within represented material families rather than generalization to unseen chemistries.
- **完成测试**：摘要不再出现 unseen chemistries 或 materials not represented in training 的族外主张，并同时写明 random record-level split 与 represented material families；若保留族外主张，则必须新增按材料族隔离的测试结果。

## 被驳回候选（不进入正式 findings）

### SYNTHETIC-R001｜rejected

- **位置**：manuscript.md / discussion / p-790cf11f366de892
- **原指控**：初看可把讨论中的 accuracy could decrease 错报为与摘要 0.91 相互矛盾的实测性能陈述。
- **作者角色**：hypothesis
- **最强无辜解释**：作者是在说明一个未来族隔离实验的可能结果，而非报告与 0.91 冲突的第二项观测。
- **驳回依据**：该句被明确标为 hypothetical/hypothesize 且特别声明不是观测结果，后续句子也否认存在单独实验；把它报成性能矛盾会正是需要避免的误报。
- **反证检查**：结果节只有随机划分的 0.91 和 negative control 0.48；讨论与结论均未把假设下降当作实测值。

## 待复核候选（不进入正式 findings）

### SYNTHETIC-P001｜pending

- **位置**：manuscript.md / introduction / p-7397618db95d95c1
- **原指控**：引言用 proves 和 sufficient 强述文献 [1] 支持随机划分足以化学外推，但没有全文就不能确认该文献是否真正给出这一结论。
- **当前裁决理由**：引用是否存在支持关系必须读取被引全文才能裁决；当前只能确认稿件作出了强转述，不能确认其错误，也不能把书目存在当作支持。
- **仍缺材料/下一步**：
  - 获取合成参考文献 [1] 的全文或包含相关结论的完整章节，并核对其是否实际研究 random splits、chemical extrapolation 及充分性条件。
  - 若全文不可得，正式修订只能将 proves/sufficient 降级并明确未验证，不得声称引用错误。

## 材料、抽取界限与不确定性

- `manuscript.md`：ok；抽取 16 个 passages。；passages=16
- SYNTHETIC-P001 pending：引用是否存在支持关系必须读取被引全文才能裁决；当前只能确认稿件作出了强转述，不能确认其错误，也不能把书目存在当作支持。
- 覆盖项 citation_support=pending：已核对正文 [1] 与虚构书目对应关系，但被引全文未提供，无法判断 proves/sufficient 的真实支持范围。

## 方法边界

本报告只交付通过对抗式裁决的问题；rejected 是反误报记录，pending 是材料或质量缺口。未进行查重、语言润色、参考文献格式评价或原始数据复算。
