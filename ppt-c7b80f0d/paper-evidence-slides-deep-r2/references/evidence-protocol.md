# 证据协议与复核边界

## 主张—原句闭包

证据门禁对 claim 和每条 bullet 分开检查。设一条可见文本为 $t$，其引用记录集合为 $E(t)$，则其中的数字、百分比、科学计数法和带符号小数必须逐一出现在 $E(t)$ 的原句并集中。匹配前仅归一化 Unicode 兼容字符和空白，不执行单位换算、四舍五入或同义词推断。

该规则能发现无来源数字和转录漂移，但不能证明：

- 数字对应正确的实验组或表格列；
- 图内数字与正文数字语义相同；
- 相关结果被正确表述为因果；
- 引用覆盖了句子中的所有定性限定。

因此构建前必须做一次语义抽查：每个结果页至少打开一个原 PDF 页，核对图号、面板、坐标、误差定义、样本量与比较基准。

## 图表血缘

视觉对象记录源文件、PDF 页、裁切坐标和图注证据。源图在 deck 中是图片，但所有标题、解释、图注和备注仍为可编辑文本。禁止用生成式图片替代论文实验图，禁止把方法示意图标成结果。

若论文图是多面板图，而页面只讨论一个面板：

1. 裁切必须保留面板字母及其轴/图例；
2. 图注引用仍指向完整原图；
3. 页面 claim 不得推广到未展示或未支撑的其他面板。

## 强度词

- `established`：材料在该实验/分析范围内直接报告的结果；不等于普遍定律。
- `preliminary`：作者使用 suggest、may、potential、初步、提示等措辞，或证据仅为有限探索。
- `contextual`：背景、他人结果、与某解释一致但不能排除其他解释。
- `not_applicable`：标题、目录等仪式页。

不得因为结果数值显著就自动升级为机制已被证明。结论页保持关键限定词，不能为了简洁删去适用条件。

## 失败报告

`evidence_gate.json` 的每条错误含 `slide_id`、`field`、`code` 和可读详情。典型代码：

- `unknown_evidence`：ID 不存在；
- `page_mismatch`：记录不在声明页；
- `ungrounded_number`：数值未出现在引用原句；
- `missing_claim_evidence`：主张无证据；
- `invalid_crop`：裁切框越界或面积为非正；
- `visual_claim_unlinked`：图注存在但没有进入该页 claim 或 bullet 的引用集合；
- `narrative_order`：结果先于方法，或结论不是最后一个非备份页；
- `unmapped_source_slide` / `duplicate_source_slide` / `source_slide_order`：edit/adapt 页映射缺失、重复或乱序；
- `notes_echo`：备注只是可见文字的复制；
- `slide_count`：与任务页数约束不符。

修复内容或证据，不要修改检查器来绕过错误。门禁通过后将报告复制到输出，供评审复核。

## 渲染新鲜度

每次渲染先删除输出目录中的旧 `presentation.pdf` 和旧 `preview/slide-*.png`。只有本次 LibreOffice 进程成功退出且重新生成 PDF 时，才设置 `office_export_verified: true`；否则使用计划直绘回退并保持 `partial`。

## result.json 诚实性

未知字段保留契约要求的类型和空值，并同时在 uncertainty 中说明，不能删除字段。`complete` 只表示本技能定义的运行与导出检查完成，不表示论文科学结论经过独立复现。
