# 离线 HTML 交互、无障碍与安全

## 打开与操作

直接用现代浏览器打开 `workbench.html`，无需服务器。页面包含内嵌 CSS、JavaScript 和 JSON 数据；CSP 禁止网络连接、表单外部提交和外部脚本。无字体、图片、CDN、分析或远程链接依赖。

1. 从“载入已运行问题”选择题，载入原始查询、字段和版本/重复开关。
2. 或输入新查询，选择 auto/exact/token/CJK bigram 与 body/title/path/metadata/tags。
3. 提交后查看可见数、屏蔽数、tried_forms/同义词、命中路径、哈希、字段、matched terms 和 snippet。
4. 展开命中卡片的“批注与原文定位”，查看批注类型、审阅状态、quote、note、原文偏移/声明页码/section、JSON pointer、上下文与 `needs_review`；再展开“知识卡片回链”跳到页面卡片区。
5. 在“知识卡片与原文回链”区核对 claim、原文 quote、来源路径/哈希、定位与批注 ID；卡片有“回到 … 检索”链接，会用该 quote（或路径）重新运行检索。`needs_review` 卡片仍显示，但明确提示定位/声明哈希/来源未核验。
6. 展开 suppressed hits 查看屏蔽原因；开启开关后重新检索以审阅旧版或重复文本。
7. 查询轨迹只保存在当前页面内存，可导出本地 JSON。新查询不会自动改写定稿答案。
8. 覆盖矩阵是 finalize 时的快照；manifest 区显示实际索引规模和哈希。

## 无障碍

- `lang=zh-CN`、语义 header/main/section/aside、唯一标题层级、跳转链接。
- 所有输入均有显式 label；字段组使用 fieldset/legend；表格有 caption 和列头 scope。
- 结果状态使用 `role=status`/`aria-live=polite`；不只依赖颜色表达状态。
- 原生键盘可操作控件、明显 focus-visible、44px 最小按钮高度、响应式布局和减少动态效果偏好。
- snippet 与原文上下文保留可换行空白，长路径和哈希可断行；状态同时用文字（located / needs_review / 定位待核）表达；窄屏表格允许横向滚动。卡片的同页锚点跳转遵循原生链接行为。

## 注入防护

嵌入 JSON 前转义 `& < >` 及 U+2028/U+2029，避免数据闭合 script。动态结果一律通过 `textContent` 创建，不将来源文本赋给 innerHTML。HTML 抽取器忽略 script/style/noscript/template；纯文本里的 `<script>` 只作为字面内容。即使数据含账号样式字符串，也应按来源内容处理，不要在交付中新增凭证。

## 浏览器一致性边界

浏览器用 `toLowerCase()` 近似 Python `casefold()`，复杂 Unicode 大小写（如某些扩展字符）可能有差异；常规 ASCII/CJK 验收使用同规则。浏览器查询轨迹的时间不写入稳定产物。官方答案状态只能由 Agent finalize，不由页面交互自动推断。
