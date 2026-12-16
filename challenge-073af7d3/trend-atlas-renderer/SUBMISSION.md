# SUBMISSION｜trend-atlas-renderer

## 任务

本 Skill 面向“研究前沿与趋势分析”的下游交付阶段：Agent 已完成文献事实核验、年度统计、阶段划分、代表作选择和空白判断后，将 `case.json` 与 `atlas.json` 渲染为可访问、可复核、证据互联的 HTML/SVG/CSV 图谱。

实现范围刻意区别于上游方案：不做文献去重、日期或版本归一、趋势统计算法，也不实现排除证据法庭、冲突配对或研究空白再裁决。核心是安全渲染、证据锚点、输入连接到图边的一一对应、年度图数守恒、合同字段动态保留和诚实状态。

## 好作品

- `SKILL.md` 给出正式 `/input`、`/app/work`、`/app/output` 工作流、边界、退出语义和平台 PNG 目检要求。
- `references/atlas_schema.md` 定义完整中文接口，包括研究问题、实际材料范围、年份口径、检索与纳排协议、年度独立总数、transition 端点、证据定位、事实/推断/未决、有界空白及 result_fields 合同投影。
- `scripts/render_atlas.py` 只用 Python 3 标准库，从任意 cwd 运行，产出：
  - 自包含 `atlas.html`；
  - `trend.svg`（grouped/stacked/line 三种原值绘制模式）与图下精确数表；
  - `evolution.svg`（阶段—主题节点和仅来自输入的有向连接）；
  - `evidence_matrix.csv`（证据锚点和反向引用）；
  - `render_manifest.json`（六份非自指文本产物的 SHA256/字节数、输入哈希、图数与连接核对、零外链）；
  - `review.md` 和动态保留全部 output_contract 字段的 `result.json`。
- 所有 HTML/SVG 输入文本均转义；表格有 caption 与 scope；SVG 有固定尺寸、viewBox、title/desc。没有外部 JS、CSS、字体或图片依赖，也没有时间戳导致的非确定性。
- 缺引用、断链、未知节点、缺不确定性、缺/重年度单元、年度计数不守恒均非零拒绝。空代表作/空白/结论、上游 partial 或合同字段未映射则明确降级为 partial。
- `examples/synthetic_case` 含两个主题、三个阶段、九条完全虚构证据、六件虚构代表作、两个有界空白和五条输入连接。`examples/synthetic_bad_case` 故意同时包含断链与计数不守恒。所有示例明确 synthetic，未使用真实文献。

## 好效果与本地验证事实

在本地真实执行：

```bash
bash examples/run_example.sh
```

结果：**通过**。具体观察到：

1. 好例返回 0，真实生成七份文本产物，`result.json.status == "ok"`。
2. 同一输入向 `examples/example_output` 与临时目录各渲染一次，七份文件经 `diff -u` 逐字节一致。
3. 好例 manifest 核对为：12/12 个年度—主题单元、年度守恒通过、输入/渲染总计 51/51、5/5 条演化连接、9 行证据矩阵、31 个已解析 record 引用、0 个未解析引用、0 个外部依赖。
4. 自动重算并比对 manifest 中六份文件的 SHA256 和字节数，全部一致；output_contract 的七个原字段均保留。
5. 自动检查 HTML 的 caption、col/row scope、lang、ARIA，以及两个 SVG 的固定宽高、role、title、desc，均通过。
6. 临时注入 `</text><script>` 与 `<img ... onerror=...>` 虚构载荷后，HTML/SVG 中没有可执行原始标签，转义文本存在，检查通过。
7. `stacked` 和 `line` 两个附加模式均真实运行返回 0；好例本身使用 `grouped`。
8. 临时删除一个合同映射后仍返回 0，但结果与 manifest 均降为 `partial`，原字段保留且值为“未提供”，并出现 `CONTRACT_FIELD_UNMAPPED` 警告。
9. 坏例返回预期退出码 2，stderr 与 `render_errors.json` 同时包含 `COUNT_NOT_CONSERVED`、`BROKEN_RECORD_REF`；坏例 `result.json.status == "blocked"`，且未生成 atlas.html。
10. 模拟 case 输入缺失时返回 2，仍保留 `render_errors.json` 和 `status=blocked` 的 `result.json`，失败路径可机器读取。

另在 bundle 外的临时目录使用 Chrome 将 HTML 打印预览及两幅 SVG 实际渲染为图像并目检：中文字体、柱形与年份、连接箭头、证据卡片、空白卡片和矩阵均可读，未见裁切；临时图像随后清理，不进入提交包。

这里只报告上述**本地合成渲染与校验事实**，没有隐藏案例结果、平台分数或真实文献结论。bundle 不含 PNG；正式运行仍须按 SKILL.md 使用平台浏览器/渲染工具在 `/app/output` 生成预览并人工目检。
