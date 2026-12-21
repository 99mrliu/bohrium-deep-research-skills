---
name: template-render-regression-slides
description: 模板原生且经过真实渲染回归的论文转学术 PPT。适用于 /input 提供论文、case.json/task.md、PPTX 模板或起始 deck，要求固定页数、可编辑文本/备注、PDF/PNG 预览及 /app/output/result.json 的任务；重点解决占位符几何、字体溢出、跨软件文字丢失、模板身份破坏和重复导出差异。不用于无模板自由美化，也不替代论文内容真实性审查。
---

# Template + render regression slides

以**真实导出件的回归证据**控制版面。先在模板自身的版式和占位符中排布，再用 LibreOffice 独立导出两次，比较 PDF 文本、字体、几何和逐页像素。不是“PPTX 能保存”就算完成，也不是以页面计划直接画一张图冒充 Office 渲染。

## 契约与依赖

- 输入只读 `/input`；中间产物在 `/app/work`；最终 deck、PDF、PNG、审计和 `result.json` 在 `/app/output`。
- 首先读真实 `case.json`、`task.md`、论文和模板/起始 deck。页数、听众、语言、时长、create/edit/adapt、必需页及 output_contract 以任务为准。
- `prepare` 立即写含真实 `case_id`、全部 output_contract 根字段和 `status: partial` 的 `result.json`。缺失材料、渲染失败和目检未完成分别记录。
- 依赖 Python 3.10+、`python-pptx`、PyMuPDF、Pillow；Office 导出使用 `soffice`。不联网安装。无 Office 渲染器时保留 PPTX 和 partial，不生成伪 Office PDF。
- 科研事实必须来自实际论文；本技能的自动审计不替代原句、数值、图号和单位核对。每页仍须填写 `evidence` 定位，讲稿写入 notes。

## 调用顺序

```bash
S=/skills/weekly-skill
python3 "$S/scripts/run_case.py" prepare --input /input --work /app/work --output /app/output
# Agent 阅读论文、task.md、template_report.json，编辑 work/layout_plan.json
python3 "$S/scripts/run_case.py" finish --input /input --work /app/work --output /app/output
# 打开 output/contact_sheet.png 和必要的单页 PNG，写 work/visual_review.json
python3 "$S/scripts/run_case.py" finalize --input /input --work /app/work --output /app/output
```

也可以分别运行 `template_survey.py`、`fit_layout.py`、`render_audit.py` 定位问题。任何 fit/audit 失败都应修复计划或模板适配，不得直接标记 complete。

## 1. 解剖模板并冻结约束

`prepare` 写出 `work/template_report.json`：

- 页面尺寸、每个 layout 的名称及占位符 `idx/type/geometry`；
- 主题字体和主题/母版文件哈希；
- 起始 deck 的页数、既有页面标题与 source_slide 映射；
- 可用渲染器和版本。

Agent 对照任务核实自动识别的页数与模式。create 使用模板版式并移除示例页；edit/adapt 保留未要求的页面、母版和顺序，只改 `source_slide` 指向的页面。不得通过把模板截图设为背景来“保留模板”。

## 2. 先完成学术主线，再填写版面计划

按 `references/layout-plan.md` 填 `layout_plan.json`。页面 claim 和 bullets 由论文证据支持，一页一个主张，备注补充解释和过渡而非复写页面。此处的内容组织服从论文，不把渲染指标当作省略限制或关键对照的理由。

为每页指定真实 `layout_name`；正文默认进入第一个 body/object 占位符。双栏结果页可用第二个 object 占位符放源图裁切。源图先生成到 `/app/work/assets`，保留完整坐标轴、图例、单位和面板标识，并在 evidence 中记录论文文件、页码、图/表号。

## 3. 几何适配，不无限缩字

`fit_layout.py` 使用实际占位符宽度/高度和可用字体文件测量换行：

- 标题、claim、正文分别计算；备注不投影，不做页内适配。正文从任务或计划指定字号开始，只能降到设定的最小字号。
- 标题低于 22 pt、正文低于 16 pt 仍放不下时返回失败和需要删减的字符/行数；不得自动压成不可读小字。
- 检查页边界、占位符重叠和图片等比缩放。文本不栅格化，仍为 PPTX 可编辑对象。
- 字体不可用时记录替代，不假装找到；实际字体以 PDF 审计为准。

输出 `work/resolved_layout.json`，构建器只使用该解析结果。修改内容后必须重新 fit。

## 4. 真实双导出与回归审计

`finish` 构建 `presentation.pptx`，调用两个隔离的 LibreOffice profile 导出到不同工作目录。首份 PDF 复制到输出，两个版本均栅格化。`render_audit.py` 执行：

1. **页数一致性**：PPTX、PDF、PNG 页数相等；
2. **文字存活**：标题、claim、每个 bullet 在对应 PDF 页可提取，空白归一化后匹配；
3. **页面几何**：PDF 文本 span 不越界，检测异常文本块重叠；
4. **空白/密度**：栅格非白像素比例和亮度方差，标记空白或异常密页；
5. **字体记录**：列出实际 PDF 字体，与计划字体比较；替换必须解释并目检；
6. **重复渲染**：同页两张栅格的 RMS 和变化像素比例；非零差异必须报告；
7. **模板身份**：输入模板与输出 PPTX 的主题/母版 XML 哈希对比；
8. **可编辑性**：重新打开 PPTX，检查文本形状、notes 和页数。

指标与限制见 `references/qa-metrics.md`。自动指标不能识别所有科学误读或视觉层级问题，所以 finish 后状态最多为 `partial: awaiting_visual_review`。

## 5. 目检与 finalize

逐页查看 `preview/slide-*.png`，至少打开最密集页和含图页的单页 PNG。写 `/app/work/visual_review.json`：

```json
{"reviewer": "Agent visual inspection of actual LibreOffice PNG renders",
 "slides": [{"slide_id": "s01", "status": "pass", "issues": []}],
 "residual_issues": []}
```

所有页面必须出现。发现溢出、遮挡、不可读小字或错误裁切时，先修计划并重跑 finish；无法修复则保留问题并将对应页标 fail。finalize 仅在自动门禁通过且所有页面目检 pass 时写 `complete`，否则保留 `partial` 和具体 uncertainty。

## 输出与异常

输出至少包括：`presentation.pptx`、`presentation.pdf`、`preview/`、`contact_sheet.png`、`render_qa.json`、`template_fidelity.json`、`evidence_map.json`、`change_log.json`、`result.json`。真实导出不可用时不会创建伪 PDF，result 为 partial。

- PDF 加密或扫描：用可用 OCR/页面渲染读内容；无法核验的事实标不确定。
- 模板无 body 占位符：回退为同版式可编辑文本框，模板门禁降级并记录。
- 字体缺失：选择任务允许的替代字体并重跑双导出；不得只修改字体名称字符串。
- 两次导出像素不同：保留两版差异指标，检查字段、时间戳或动态内容；未定位时 partial。
- 页数/时长冲突：优先保留主线、关键证据和限制，记录无法同时满足的约束。
- 900 秒预算：先保证完整 deck 与第一次真实导出，再做第二导出；中途中断保留 partial 和已存在审计。

## 合成最小示例

`examples/minimal/run_example.sh` 现场生成合成论文、双栏模板和图像，执行 prepare、页面计划、字体适配、PPTX 构建、两次真实 LibreOffice 导出、像素回归、文字存活检查及一个超长文本负例。所有科学内容均标注为合成示例；bundle 不含预生成二进制结果。
