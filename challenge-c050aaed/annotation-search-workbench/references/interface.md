# 离线 HTML 交互、无障碍与安全

## 打开与操作

直接用现代浏览器打开 `workbench.html`，无需服务器。页面包含内嵌 CSS、JavaScript 和 JSON 数据；CSP 禁止网络连接、表单外部提交和外部脚本。无字体、图片、CDN、分析或远程链接依赖。

1. 从“载入已运行问题”选择题，载入原始查询、字段和版本/重复开关。
2. 或输入新查询，选择 auto/exact/token/CJK bigram 与 body/title/path/metadata/tags。
3. 提交后查看可见数、屏蔽数、tried_forms/同义词、命中路径、哈希、字段、matched terms 和 snippet；展开“字段、匹配项与权重理由”可核对每个字段和词项的实际贡献、查询覆盖率及总分。该解释只说明排序，不是答案置信度。
4. 展开 suppressed hits 查看屏蔽原因；开启开关后重新检索以审阅旧版或重复文本。
5. 查询轨迹只保存在当前页面内存，可导出本地 JSON。新查询不会自动改写定稿答案。
6. 覆盖矩阵是 finalize 时的快照；manifest 区显示实际索引规模和哈希。

Python 生成的 `search_report.json` 对可见与屏蔽候选都保存同一类 `score_explanation`；浏览器对新查询即时重算对应解释。复杂 Unicode 小写规则差异仍见下文。

## 无障碍

- `lang=zh-CN`、语义 header/main/section/aside、唯一标题层级、跳转链接。
- 所有输入均有显式 label；字段组使用 fieldset/legend；表格有 caption 和列头 scope。
- 结果状态使用 `role=status`/`aria-live=polite`；不只依赖颜色表达状态。
- 原生键盘可操作控件、明显 focus-visible、44px 最小按钮高度、响应式布局和减少动态效果偏好。
- snippet 保留可换行空白，长路径和哈希可断行；窄屏表格允许横向滚动。

## 注入防护

嵌入 JSON 前转义 `& < >` 及 U+2028/U+2029，避免数据闭合 script。动态结果一律通过 `textContent` 创建，不将来源文本赋给 innerHTML。HTML 抽取器忽略 script/style/noscript/template；纯文本里的 `<script>` 只作为字面内容。即使数据含账号样式字符串，也应按来源内容处理，不要在交付中新增凭证。

## 浏览器一致性边界

浏览器用 `toLowerCase()` 近似 Python `casefold()`，复杂 Unicode 大小写（如某些扩展字符）可能有差异；常规 ASCII/CJK 验收使用同规则。浏览器查询轨迹的时间不写入稳定产物。官方答案状态只能由 Agent finalize，不由页面交互自动推断。
