---
name: source-grounded-slides
description: Scope-preserving claim compiler for academic presentations. Use when a real paper/material set and PPTX template under /input must become an editable, source-traceable deck under /app/output. Builds an atomic claim ledger before slide order, checks page-local verbatim quotes, claim-local numbers, figure/table references, scope/qualifier retention and research-question/method/result/limitation closure, optionally inserts Agent-declared faithful source-PDF figure regions, then renders honest PDF/PNG previews.
---

# 保域论断编译器（scope-preserving claim compiler）

本 Skill 的创新点不是“先写页面再找引文”，而是**先编译原子论断台账，再组织页序**。标题、正文和事实性讲稿中的每个科学论断都必须有 `claim_id`；生成器只能把台账中的 `statement` 放到页面上。压缩、换受众或翻译时，Agent 必须保留原强度、会改变解释的范围/条件、数字和限定词，并区分观察与推断。

机器门禁是保守的一致性检查，不是科学真值判断。它能发现引文页不符、数字不在该论断自己的引文中、引用编号不匹配、显式限定词丢失等问题；不能证明释义完整、因果成立、强度标注恰当或所有隐含条件均已登记。

## 适用与不适用

适用：真实论文 PDF/文本材料 + 真实 PPTX 模板；需要可编辑学术汇报、页级证据、讲稿备注、PDF/PNG 和可复核版本记录；包括压缩、换受众、翻译后的保域重排。

不适用：无来源的自由创作；论文精读/系统综述；从位图曲线反推数据；自动科研绘图或美化竞赛；科学同行评审；扫描件无文本层且没有可用 OCR/人工转写；要求绕过模板直接修改母版。图表只能按原引用陈述；可选 source visual 仅忠实复制 Agent 指定的 PDF 连续区域，不自动选 crop、不取数、不重绘。

## 环境与预算

- 安装位置：`/skills/weekly-skill`；输入：`/input`；中间文件：`/app/work`；交付：`/app/output`。
- Python 3，已安装 `python-pptx`、`PyMuPDF(pymupdf)`、Pillow、ReportLab（ReportLab 仅合成示例使用）。
- 动态发现 LibreOffice：环境变量 `SOFFICE`、macOS 标准应用路径或 `PATH`；`pdftoppm` 从 `PATH` 发现。无 `pdftoppm` 时用 PyMuPDF 对**真实 PDF**栅格化并记录降级。
- 不联网、不自动 `pip install`。缺依赖时非零退出并指出修复位置。
- 总预算：900 秒、64 次模型请求、每次响应含推理 16384 tokens。建议：prepare 1 次调用；读页文本并建台账 2–4 次；finish 1 次；看审计/修页 1–2 次。先保证 partial 和证据闭包，再润色。

## 标准两步调用

```bash
S=/skills/weekly-skill
python3 "$S/scripts/claim_compiler.py" prepare \
  --input /input --work /app/work --output /app/output

cp /app/work/claim_ledger.template.json /app/work/claim_ledger.json
# Agent：先读 extracted_pages.json/source_manifest.json，填写原子 claims，再填 slides。
# 字段与证据规则：$S/references/ledger-schema.md 和 evidence-rules.md。

python3 "$S/scripts/claim_compiler.py" finish \
  --input /input --work /app/work --output /app/output
```

可选 `--template /path/to/real-template.pptx` 显式指定模板。可选只验证、不构建：

```bash
python3 "$S/scripts/claim_compiler.py" check --input /input --work /app/work
```

`prepare` 必须读取真实 `/input/case.json`、`/input/task.md` 和材料，抽取 PDF 逐页文本（1-based 页码），并写：

- `/app/work/extracted_pages.json`：页文本，Agent 不得改动；
- `/app/work/source_manifest.json`：来源相对路径、SHA-256、页数；
- `/app/work/contract_snapshot.json`、`tools.json`；
- `/app/work/claim_ledger.template.json`：待 Agent 填写的台账；
- `/app/output/result.json`：**立即写入的诚实 partial**，此时不伪装有 deck。

`finish` 先验证台账；任何硬错误均返回非零、列出 `claims[i](ID)` 或 `slides[i]` 修复位置，不生成成功 deck。验证通过后才用真实模板的 master/layout/theme 构建 PPTX。无 `visuals` 时沿用原布局；有图页使用左文右图分栏，图片及来源 caption 位于页脚上方，正文保持可读字号，不以极端缩字代替排版。

## Agent 的保域工作法

1. **读契约与真实材料**：记录实际 `case_id`、固定页数、受众/语言/模板要求。不得根据文件名或领域标签猜科学内容。
2. **先建 claims**：每条只表达一个可核验论断。必填 `claim_id, statement, role, claim_type, strength, subject, scope, conditions, evidence`。`strength ∈ established/preliminary/inference/context/limitation`。
3. **绑定本页逐字证据**：每条显示论断至少一条 `{source_path,page,quote}`；`quote` 是该页连续逐字片段，允许 PDF 换行差异，不允许拼接不同段落。数字、单位、比较方向、范围和条件随论断保留。
4. **显式登记解释边界**：把改变解释的短语列入 `required_qualifiers`，把人群/任务/数据/时间等列入 `required_scope_terms`；这些词必须仍出现在最终 `statement`。可用 `counter_evidence` 和 `limitation_links` 链接反证与限制。
5. **观察与推断分开**：`claim_type=observation/result` 不得暗含机制；推断使用 `inference`，保留 `may/suggest/cannot establish` 等等级。翻译时术语和符号必须回查原文。
6. **再排 slides**：每页用 `title_claim_id + claim_ids + notes_claim_ids` 引用已存在论断；不得另写事实性标题或讲稿。`transition` 只能是非事实性的导航语。固定页数优先；非结构页必须有证据。
7. **闭包**：实际显示的 claims 必须覆盖 `research_question / method / result / limitation`。结论不得比结果强；限制链接不能替代显示限制页。
8. **处置不确定内容**：`disposition=exclude` 表示不显示且不得被页面引用；`unverified` 必须填 `unverified_reason`，生成器在标题/正文/备注中显示 `[UNVERIFIED]` 和原因，并强制最终 `status=partial`。不得用它们绕过坏引文或编造事实。
9. **可选插入忠实源图**：在对应 slide 填 `visuals`。每项必须有 `visual_id, claim_id, source_path, page, figure_ref, rect_pt=[x0,y0,x1,y1]`；claim 必须已解析到本页，Figure ref 必须由该 claim 声明，source/page 必须匹配该 claim 自己的 evidence。**原最小实现不会自动选择 crop**：Agent 必须打开真实 PDF、逐页渲染并目检，按 PyMuPDF 的 top-left page-point 坐标手工确定包含完整目标图及图注的连续矩形。只允许忠实引用源区域；不得从位图取数、改值或重绘。
10. **渲染后逐页目检**：检查裁切、溢出、字体替换、页脚与图表编号；必要时精简台账 statement（仍须过门禁）并重跑 finish。

完整 JSON 字段定义见 `references/ledger-schema.md`；机器检查的精确定义和边界见 `references/evidence-rules.md`。

## 输出与 result.json 契约

`/app/output/` 包含：

- `presentation.pptx`：真实模板派生，文本框可编辑；非结构页有 claim-locked 讲稿备注、逐字引文和页级来源页脚；source visual 是可移动/缩放的 picture shape，等比居中、不二次裁切；
- `presentation.pdf`、`rendered/slide-*.png`：仅在真实导出/栅格化成功时出现；
- `/app/work/visuals/<visual_id>.png`：PyMuPDF 以 240 DPI 从真实 PDF 指定连续矩形渲染的源区域，不是生成图；
- `claim_ledger.json`、`evidence_map.json`：论断、页级来源及 visual 映射；visual 记录 crop、源 PDF/PNG SHA-256、像素尺寸和实际插入框；
- `audit_report.json`：9 类机器检查、工具版本、PPTX 文本/备注/picture shape 检查、build visual 记录、页数一致性及语义/目检边界；
- `render_report.json`、`version_history.json`、`change_log.json`；
- `result.json`：真实 `case_id`、`output_contract.fields` 的**所有根字段**，以及 `status/sources/uncertainty/change_log`。

契约字段可为字符串或 `{name,type}`。已映射字段填实际产物；未知字符串留 `""`、数组留 `[]`、对象留 `{}`、其他未知标量留 `null`，并在 `uncertainty` 明示未映射，绝不编造。`success` 只表示本机门禁和真实导出页数一致，不表示科学/视觉质量获认证。

## 异常与 partial

| 情况 | 行为与修复 |
|---|---|
| 缺 case/task/模板/台账或 JSON 损坏 | 非零退出；按错误中的绝对路径补齐或修正 |
| PDF 页无文本层 | source manifest/result 记录；OCR 或人工转写后再引用，不猜文字 |
| quote 不在本页、数字被改、Figure/Table 不匹配 | finish 返回 3；修 `claim_ledger.json` 指定 claim/evidence |
| visual 未绑定本页 claim/evidence、ref 不符、rect 非法或越出 PDF 页面 | 并入 `figure_table_refs`，finish 返回 3；回真实 PDF 目检后修 visual |
| 缺研究问题/方法/结果/限制 | closure 失败；补真实 claim 并放入显示页，不能编造 |
| required qualifier/scope term 丢失 | qualifiers_scope 失败；恢复词或回到原文重新界定 |
| 显示 unverified | 页面和备注可见标记 + 原因；保留产物，强制 partial |
| LibreOffice 不存在/导出失败 | 保留 PPTX，写 render_report 和 partial；不伪造 PDF/PNG |
| 缺 pdftoppm | 对真实 PDF 用 PyMuPDF 栅格化，记录降级；仍可 partial |
| PDF/PNG 页数不一致 | partial；检查 render_report 和逐页 PNG，不声称渲染通过 |
| 预算将尽 | 停止润色；prepare 后已有合法 partial，列清缺口 |

## 最小合成示例（非正式案例答案）

`examples/run_minimal.sh` 在新的运行目录中生成 3 页合成论文 PDF 和真实 PPTX 模板，执行 prepare → 填入 9 条合成 claims / 5 页页序 → finish。示例含数字、条件、限定词、Figure 1 和 limitation；第 4 页把 C05 绑定到 `synthetic_paper.pdf` p.2 的 `rect_pt=[60,505,365,650]`，裁出两根柱、数值标签和原图注。

```bash
bash /skills/weekly-skill/examples/run_minimal.sh /tmp/claim-compiler-example
```

完整自检（含删限定词、改数字两个反例和朴素摘段对照）：

```bash
python3 /skills/weekly-skill/scripts/self_test.py --root /tmp/claim-compiler-selftest
```

二者都要求目标目录不存在，避免覆盖旧结果；生成的 PDF/PPTX/PNG 是运行时产物，不在文本提交 bundle 中。
