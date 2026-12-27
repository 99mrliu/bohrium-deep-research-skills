---
name: deep-paper-storyboard
description: 将论文编译为“章节—论证节拍—页面”三级 storyboard 驱动的可编辑学术 PPT；适用于 /input 中有 case.json、task.md、论文 PDF/文本及可选 PPTX 模板或起始 deck，要求在 /app/output 交付可编辑演示、逐页证据映射、讲稿备注、渲染预览和 result.json 的任务。核心是论证顺序、主章节覆盖、关键图表复用、逐字数值、页级来源和真实渲染门禁；不用于无来源创作、科研绘图美化或单纯模板换肤。
---

# Evidence-compiled slides

把页面视为一组**有证据血缘的主张**，而不是论文段落的缩写。先建立来源索引，再写页面计划；证据门禁通过后才构建 deck。模板的母版、配色与占位符保持原样，页面文字和备注可编辑，源图以带定位的忠实裁切插入。

## 运行契约

- 只读 `/input`；中间文件写入 `/app/work`；交付写入 `/app/output`。不得把技能目录当作输出目录。
- 首先读取真实 `/input/case.json`、`task.md` 以及材料清单。`case_id` 与 `output_contract` 以 case 为准；不得根据文件名猜论文结论。
- `prepare` 完成后必须已有 `/app/output/result.json`，含真实 `case_id`、`output_contract` 声明的全部根字段、`status: partial`、来源和不确定性。即使后续失败也保留它。
- 正式结果至少包括 `presentation.pptx`、真实可得的 PDF/PNG、`evidence_map.json`、`render_record.json`、`change_log.json` 和 `result.json`。Office 导出不可用时可以交付计划直绘预览，但必须标 `partial`，不能称为 PPTX 的导出结果。
- 依赖：Python 3.10+、`python-pptx`、PyMuPDF、Pillow；真实 Office 导出优先使用 `soffice`，PDF 栅格化使用 PyMuPDF。不要联网安装依赖；缺失时记录并降级。

## 标准调用

```bash
S=/skills/weekly-skill
python3 "$S/scripts/run_case.py" prepare --input /input --work /app/work --output /app/output
# Agent 阅读 /app/work/source_index.json 和原论文；用 storyboard.py 生成可编辑映射骨架
python3 "$S/scripts/storyboard.py" --plan /app/work/deck_plan.json --index /app/work/source_index.json --contract /app/work/contract.json --output /app/work/deck_plan.json
# Agent 填写研究问题、mainline、argument_beats、每页 storyboard、证据与备注
python3 "$S/scripts/evidence_gate.py" --plan /app/work/deck_plan.json --index /app/work/source_index.json --contract /app/work/contract.json --report /app/work/evidence_gate.json
python3 "$S/scripts/run_case.py" finish --input /input --work /app/work --output /app/output
# 自测：DEEP_SKILL_DIR="$S" python3 "$S/tests/test_regression.py"
```

`finish` 会再次执行门禁；失败时按报告定位到具体页面、字段和证据 ID，修复计划后重跑。不要把门禁失败改成警告，也不要为通过门禁删去关键限制。

## 1. 固定契约并保存 partial

阅读 `case.json` 的原始 `output_contract`，不要套用其他题目的字段。记录任务规定的听众、语言、时长、页数、必需章节、create/edit/adapt 模式、模板和起始 deck、来源保留规则、导出格式。任务书优先于本技能的默认排版。

`prepare` 自动写入：

- `work/contract.json`：原始契约及识别出的约束；自动识别仅作提示，Agent 必须对照 task.md 核实。
- `work/source_index.json`：每个来源的 SHA-256、页数、逐块原句及坐标。
- `work/deck_plan.json`：待 Agent 完成的页面计划骨架。
- `output/result.json`：合法、诚实的 partial。

## 2. 建立证据台账，而非先写标题

`source_index.json` 的每条文本记录含 `evidence_id, source_path, page, block, bbox, quote`。ID 只用于定位，事实仍以原文为准。阅读论文时同时查看相关 PDF 页的渲染图；文本层可能漏掉图内标签、上下标、负号或表格列关系。

先在计划中填写 `research_question`、`mainline` 和 `source_limitations`：

- 研究问题、方法、关键结果、结论和限制必须来自实际材料。
- 区分本文结果、他人工作和作者推测；不得把示意图当实验数据。
- 数值保留原符号、有效数字、单位、样本/条件和比较基准。`0.42` 与 `42%` 不自动互换，显著性与因果性不互相升级。
- 不能从文本层确认的图内数值写为未决项，不猜读。

## 3. 编写证据驱动页面计划

严格按 `references/plan-schema.md` 编辑 `deck_plan.json`。每页只有一个可复述的 `claim`；标题可以短，但 claim 必须是证据强度相符的完整主张。每个项目符号单独列 `evidence_ids`，每个非仪式页都有页级证据。图表页另给 `visual`，其 `caption_evidence_id` 指向原文图注或对应段落。

### 3.1 论文结构 → storyboard → 页面

不要按 PDF 页序或论文章节顺序机械切页。先读 `source_index.json` 的 `structure` 与 `sources[].assets`，再写 `paper_structure` 的取舍：

1. 把论文各节归为 `question/context/method/result/limitation/conclusion`；一篇论文有多个结果节时，把最强直接证据放进主线，其余进入 backup 或在 `storyboard.omitted_sections` 写明省略理由。
2. 写 3–5 个 `mainline` 论证节拍，每拍是一个可复述的推理步骤，不是“Introduction/Methods/Results”目录。
3. 为每个非标题、非备份页建 `storyboard.argument_beats`：`slide_ids` 指向承接该推理步骤的页面，`evidence_ids` 必须出现在这些页的 claim 或 bullets 引用中。一个页面只属于一个节拍。
4. 每页的 `storyboard.section_ids` 指回论文章节，`narrative_function` 说明该页在论证中的动作（提出疑问、建立可比性、展示直接证据、限定外推、回答问题），`source_evidence_ids` 必须已在本页引用。
5. 页序必须满足 title → question → method → result → limitation → conclusion；允许同角色连续多页。主章节不能被静默丢弃。任务明确要求不同章节时，以任务要求为准并记录冲突。

页数不足时，合并上下文页和次要方法页；不要用删掉限制页或把两套实验结果塞进一页来凑数。时长预算优先给关键结果和限制。

### 3.2 关键图表复用与支撑关系

每张图都必须回答“它证明这一页的哪一部分”。`visual.supports_evidence_ids` 只能引用本页已引用的记录，`relationship` 要写明直接测量、对照、机制示意或边界证据；示意图不得支撑定量实验结论。优先复用索引中带 `asset_id` 的原始嵌入图；矢量图使用包含完整坐标轴、单位、图例、面板标签和原图号的页面裁切。`evidence_map.json` 的 `evidence_reuse` 会列出同一证据被哪些页复用，避免一图多义或重复贴图。

页序按论证依赖组织：问题 → 方法可信性 → 关键证据 → 边界 → 回答问题的结论。听众和时长决定取舍，不机械照搬论文目录。结果页优先保留最强直接证据、必要对照和解释条件；次要稳健性结果可放备份页，但仅在任务允许额外页时加入。

讲稿备注分三项：`explanation` 解释页面上没有展开的因果关系，`transition` 连接下一页，`caveat` 说明会改变解释的限制。备注不得仅复制 claim 和 bullets。

## 4. 证据门禁

门禁逐项检查：

1. 页数、连续编号、case_id、主线、必备角色与论证顺序；
2. 所有证据 ID 可解析，引用确实位于所声明的来源页；
3. 每个非空数值 token 能在该条主张所引原句的并集中逐字找到（空白归一化）；
4. 主章节覆盖、页级 section 映射和 argument beat 完整；图表页码/裁切合法，图注存在，且支撑 ID 已在本页引用；
5. 结果与限制有相应来源，备注含解释和过渡且不是页面文字复写；
6. create/edit/adapt 约束与任务一致。

详细判定和人工抽查见 `references/evidence-protocol.md`。门禁通过不等于科学审查完成；Agent 仍须回到原页核对图例、单位、因果措辞和限制。

## 5. 模板内构建与编辑

- **create**：以真实 PPTX 模板为底，删除模板示例页但保留母版、版式和主题；使用任务指定或模板现有的 title/body 占位符。
- **edit/adapt**：打开起始 deck 的副本，只修改计划中列出的 `source_slide`；未要求的页面、顺序和母版不动。新增页使用同一模板的版式。每页在 `change_log.json` 记录来源页与操作。
- 页面文字使用可编辑文本框；备注写入 PowerPoint notes。源图只裁切，不重绘实验曲线，不裁掉坐标轴、单位、图例和面板标签。图下注明原编号与 PDF 页码。
- 无模板时使用简洁的 16:9 白底学术版式，并在结果中注明 `template_status: absent_default_used`；不得伪称应用了指定模板。

## 6. 导出、复核与终态

优先执行：

```bash
soffice --headless --convert-to pdf --outdir /app/output /app/output/presentation.pptx
```

随后将 PDF 每页栅格化为 `preview/slide-001.png` 等，并生成联系表。逐页目检文字溢出、图注重叠、空白页、字体替换和裁切缺失。若使用计划直绘回退，文件名仍为 `presentation.pdf`，但 `render_record.json` 必须写 `renderer: plan-direct-fallback`、`office_export_verified: false`，且终态只能是 partial。

最终 `evidence_map.json` 复制每页 claim、bullets、视觉对象、storyboard、原句 ID、来源路径、页码和坐标，并记录跨页证据复用；`render_record.json` 记录工具版本、PPTX/PDF/PNG SHA-256、页数一致性、字体和预览路径。`deck_qa.json` 重新打开 PPTX，检查计划文字确实可编辑、每页有可见来源和非空 notes、图形不越界、字号不低于 8 pt、裁切哈希未变，并检查 PDF 每页有文字、PNG 非空白。`result.json` 的全部原始契约字段填真实路径或检查结果，并保留 `sources`、`uncertainty`、`change_log`。仅当证据门禁、结构 QA、渲染 QA 均通过且真实 Office 导出完成时才标 `complete`；其余情况标 `partial` 并非零退出。

## 异常与预算

- 加密/扫描 PDF：先尝试可用 OCR；仍无文本层时保留页面预览，列明无法核验的页面，不能编造证据 ID。
- 图表无法单独提取：使用含完整图注的页面裁切；无法确认时不用该图支撑定量主张。
- 模板占位符不足：使用同版式内的可编辑文本框，记录 fallback；不覆盖母版。
- 页数不足：优先合并背景与次要方法，不删除关键证据和限制；仍矛盾时在 uncertainty 记录。
- 900 秒预算内先完成全页可核验版本，再修最密集页面。不要在导出失败后反复重建全部内容。

## 合成最小示例

`examples/minimal/run_example.sh` 现场生成一份明确标注为合成的论文 PDF 和 PPTX 模板，执行 prepare、自动填写仅用于演示的计划、门禁、构建、导出/回退预览及一个预期的坏数值失败测试。示例不是正式案例，不包含预生成二进制成果；运行产物写到调用者指定的临时目录。
