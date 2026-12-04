# 好任务

本作品选择“**已有科研 SVG 系列图的下游风格编译与增量复用**”：输入是一组科学文字、几何和对象关系已经确定但字体、颜色、描边、箭头、图标画法不一致的图稿，以及明确样式和素材/阶段对应要求；输出是实际可编辑的统一 SVG、真实 PNG 预览、冻结设计令牌/CSS、素材注册表和审计结果。新增或替换图稿时，沿用同一风格快照，并证明未变化的已批准图稿字节不变。

这一任务值得做，因为系列图维护中最容易重复出错的是“同一条规则是否落实到每一张图以及下一次增补”，而不是再次生成科学内容。稳定语义角色和可执行回归检查把风格统一从一次性视觉建议变成可复用流程。

适用对象包括流程图、机制示意、简单实验对象图标和基础图表的 SVG 原稿。不自行创造科学数据，不擅自改字、改方向、改节点数，不把任意位图描摹声称为可编辑矢量，也不以确定性脚本替代复杂光栅对象所需的图像生成/编辑。后者由 `SKILL.md` 明确要求带参考图调用 `generate_image`，随后再回到同一令牌与审计流程；无法忠实矢量化时保留内容并报告部分完成。

# 好作品

- `SKILL.md`：运行时操作入口，覆盖输入清点、工作副本语义标注、样式冻结、编译、真实 PNG 渲染、模型介入边界、增量回归及动态 `result.json`。
- `scripts/style_compiler.py`：仅 Python 标准库。编译令牌/CSS，按 `data-role` 统一字体、字号、颜色、描边和 marker；保留受保护文本/几何/方向/原节点数；解析 SVG/XLink 命名空间、本地 symbol 和注册素材；输出 SHA-256 审计；通过只读 `--approved-dir` 复用未变化图稿；`verify` 检测角色和令牌漂移。
- `scripts/render_png.py`：探测已有 `rsvg-convert`、Inkscape、Chrome/Chromium、macOS `sips` 或 CairoSVG，生成并检查真实 PNG；无后端或渲染失败时写部分完成报告，不写占位图，不安装依赖。
- `scripts/finalize_result.py`：支持 dict、JSON-Schema-like 和 list 动态 `output_contract`，原样复制 `case_id`，每个动态字段均写入结果；检查类型与声明的文件产物，缺失时诚实输出 `status: partial`。
- `references/`：语义角色与受保护内容契约、style/manifest/asset-stage 格式、验证和限制。
- `examples/input/`：原创且明确标注 SYNTHETIC 的三张不一致源图、三个 SVG 素材、一个替换图和一个新增图；不含旧作品内容，不调用模型。
- `examples/run_example.sh`：唯一参数为包外输出目录，串联完整基线、增补/替换、渲染、验证、预期失败和契约测试。

样式源格式、清单和素材对应关系见 `references/asset-and-style-schema.md`。典型调用为：

```bash
python3 scripts/style_compiler.py compile --manifest series.json --style style.json --output-dir /app/output/series
python3 scripts/render_png.py /app/output/series/*.svg --output-dir /app/output/series --backend auto
python3 scripts/style_compiler.py verify --manifest series.json --style style.json --output-dir /app/output/series
```

新增/替换时使用新清单和新输出目录，并传入 `--approved-dir <只读批准目录>`。源哈希和风格哈希均未变的面板直接复制批准 SVG；新增/替换面板以同一 `style_sha256` 编译。批准目录不会被写入。

# 好效果

以下均为 2026-12-04 在本机对**原创合成、无模型调用**样例实际执行的检查，不是公开案例成绩或模型效果基准。完整驱动命令：

```bash
bash skill/examples/run_example.sh outputs/final
```

实际结果保存在项目 `outputs/final`，不在文本提交包内：

1. 三张源图成功编译为 SVG，并由本机 Chrome headless 后端生成 3 张真实 PNG。
2. 将 `incubation` 面板替换并新增 `replication` 后，最终 4 张 SVG 和 4 张 PNG 全部生成；每张 PNG 均为 960×560。`verify` 报告 `panels_verified: 4`，冻结风格 SHA-256 为 `4da40d86bb064fdb6fee2d5ef52fea5c27685417a38f85c8019182a62840c551`。
3. `incremental_report.json` 实际列出 `unchanged_panels_reused_byte_identically: [input, readout]`，以及 `panels_compiled_from_current_sources: [incubation, replication]`。驱动脚本逐文件比较 SHA-256，确认两张未变化批准 SVG 字节一致，并确认增量运行前后批准目录中全部 SVG 的哈希集合完全相同。
4. 已用图像读取工具逐张检查最终 4 张 PNG：统一字体/字号层级、配色、描边和实心箭头可见；试管、培养箱、酶标仪 symbol 均显示；原文字、数值、左右/分支方向和节点均可见，未发现裁切或重叠。此为人工视觉检查，不是自动美学评分。
5. 未映射角色负例以退出码 2 失败，日志含 `unmapped semantic role`。
6. 在一次性副本中把 label 的 `font-size` 改为 `99px`，验证以退出码 2 失败，日志明确指出 `token drift` 和 `font-size`。
7. `--backend none --allow-missing` 实际得到 `status: partial`、0 张 PNG，且无占位图。
8. list 形式的主示例契约和 dict/JSON-Schema-like 测试契约均成功生成完整结果；缺失所有必填值的测试实际生成含全部动态字段、`case_id` 原值和明确错误的 partial 结果。主 `result.json` 的 `case_id` 为 `synthetic-direction-B-01`，状态为 complete，7 个动态产物字段均指向存在的非空文件。
9. 本机最初探测到 CairoSVG Python 模块，但其原生 `libcairo` 不可用，真实渲染失败；没有将此记为成功。随后加入并使用已安装的 Chrome，最终渲染全部成功。这一经历也保留为后端能力不能仅靠模块导入判断的限制说明。

仍有限制：脚本只编译已正确标注的支持 SVG 元素；不支持 `foreignObject`，不会自动推断科学语义或遗漏的素材数量要求；审计证明“编译未改源内容”，不证明源内容科学正确；不同渲染器的 SVG 特性有差异，必须检查 PNG；复杂位图仍需要带参考图的模型/人工矢量重建，且可能只能部分完成。
