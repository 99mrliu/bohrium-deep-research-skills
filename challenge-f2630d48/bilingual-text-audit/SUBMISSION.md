# 好任务

本 Skill 面向科研图片中“已有权威正确文字，但需要纠错、补符号、扩展长标签或制作中英双语版”的局部编辑任务。典型输入是原图、目标标签及对象/位置、确认后的替换文本或中英对照、语言与字体要求；期望产出是实际修正后的指定语言图片、逐标签核对结果和符合案例 `output_contract` 的 `result.json`。

它重点处理拼写、大小写、希腊字母、上下标、符号、数字与单位的逐字符保真，以及短标签变长后的换行、间距和遮挡问题。非目标图形、未要求的文字、颜色和指示关系必须保留。它不自行决定科学翻译，不删除科学限定语，不做整图美化或数据重绘；模型不可用、权威文字歧义或无法核验时应如实输出部分结果。

这一任务值得做，因为生成模型常把“视觉上像标签”误当成“科学文字完全正确”，而双语扩展又容易同时造成术语缺失和版式破坏。将权威标签台账、受约束局部生成编辑和独立审计串联，可以直接对应本题的准确性、语言、可读性和非目标保持要求。

# 好作品

入口 `SKILL.md` 给出运行时强制流程：先读取案例和输出约定，建立包含未改标签的权威台账；再规划最小目标区域；**实际调用运行时提供的图像生成/编辑模型**并保存返回结果；最后从最终图独立 OCR/视觉核对、验证非目标保持并生成交付元数据。提示词只作为真实模型调用的载荷，不能冒充执行结果。

资源分工如下：

- `references/label_ledger.md`：逐码点目标、双语配对、观察记录和换行规则；
- `references/prompt_templates.md`：局部文字替换、背景重建、长双语标签、失败修复及独立审计的实用模板；
- `references/editing_audit.md`：布局优先级、最终图审计和发布检查表；
- `references/output_contract.md`：动态字段、候选值和诚实部分结果的处理；
- `scripts/validate_labels.py`：stdlib 精确文字/换行/语言结构/边界框验证，区分通过、失败和输入错误；
- `scripts/build_result.py`：stdlib 从案例 JSON-Schema 风格约定生成结果，支持嵌套必填字段、候选值合并、实际文件检查及非成功回退；
- `scripts/run_synthetic_example.py`：离线 ElementTree 定向 SVG 编辑与 Pillow PNG 绘制后端，真实调用上述两个 CLI；
- `scripts/test_tools.py`：精确符号、Unicode 不规范化、合法/非法换行、缺失标签、双语配对及动态结果的回归测试；
- `examples/minimal/`：可编辑源 SVG、案例、权威台账和候选元数据。

复用时，运行时 agent 只需按新案例重建台账与目标区域，用实际暴露的编辑工具执行模板，再以最终图的观察值运行脚本。通用脚本不认识的新必填字段由案例候选 JSON 提供，不能编造值换取成功状态。

# 好效果

实际完成了以下本地验证，均为合成离线测试：

1. `PYTHONDONTWRITEBYTECODE=1 python skill/scripts/test_tools.py`：11 项 unittest 全部通过。覆盖精确匹配、`IL-6`/`IL6` 与上标错误、预组合/分解 Unicode 不混同、英文只能在既有分隔符处换行、中文无空格换行、缺失标签、双语缺配对、动态成功结果及缺失文件的部分结果。
2. `PYTHONDONTWRITEBYTECODE=1 python skill/scripts/run_synthetic_example.py`：真实执行后生成 `outputs/example/corrected.svg`、840×400 的 `corrected.png`、观察记录、标签审计、编辑清单和 `result.json`。
3. 合成例的 6 个可见标签（5 个修正目标及未改的 `n = 3`）均通过 SVG DOM 逐字/换行核对；错误和警告均为 0。排除目标标签组后，源/输出非目标 XML 的规范化 SHA-256 均为 `d5780c88072316bb3e2f75f9ac550ea20ebdfbdc67dfaba4d0715de77e50983e`。
4. PNG 已由 Pillow 重新打开并完成格式、尺寸检查；`result.json` 含案例约定的全部 7 个必填字段，状态为 `success`，两个图文件与审计路径均实际存在。运行日志位于 `outputs/example/run.log`，测试日志位于 `outputs/example/unit_tests.log`。

限制：没有调用或评价真实生图/编辑模型，没有运行 OCR，也没有使用真实科研案例；合成 PNG 是直接绘制而非 SVG 渲染结果。SVG DOM 核对不能证明独立 OCR 可读性，非目标 XML 一致不能证明所有真实栅格编辑都能保持像素。结果脚本不是完整 JSON Schema 验证器，遇到高级或未知约定必须按原始合同人工补齐。合成测试的成功状态只表示该离线流程完成，不代表真实模型效果。
