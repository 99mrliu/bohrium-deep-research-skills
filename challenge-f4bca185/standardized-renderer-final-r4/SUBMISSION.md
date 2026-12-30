# 好任务

科研文献抽取结果常见的风险不只是“数值没换算”，还包括列名漂移、属性同义、单位维度混淆、区间被压成中点、缺值被填零、类别/布尔值类型不一致，以及不同实验条件或不同来源文件被重复检测错误合并。下游统计需要可机读、可复算、能回到原行的数据产品，而不只是看起来整齐的表格。

本作品选择“规则驱动的清洗与事务式质量门”这一明确子场景：对已有结构化记录做确定性标准化，保留全部行和原值，让每处变化有规则编号和公式，并以机器门阻止行丢失、raw 篡改、换算错误、跨上下文合并、CSV/JSON 分叉、契约缺字段或错类型、规则库无效、来源覆盖缺失和 artifact 不可校验。它不复刻通用 lineage，也不承担上游 PDF 证据抽取或科学冲突裁决。

# 好作品

入口是 `SKILL.md`，执行器是 `scripts/render.py`，仅使用 Python 3 标准库。默认读取 `/input/case.json` 和 `/input/task.md`，在 `/app/work` 工作并写入 `/app/output`；支持扩展 JSON 记录容器、带列声明的列表行与 CSV/制表符 TXT 共同发现，也支持显式 CLI 覆盖路径。列表行的原 JSON 数组保持不变，另建字段映射视图。重复 JSON 键、空列名和重复表格列会被明确拒绝；输出和工作目录不会作为材料重复读取。UTF-8 优先，UTF-16 BOM/GB18030/CP1252 只作无损回退并显式复核。

独立 `references/rules.json` 维护字段、属性、类型、单位、missing tokens 和重复 core/context 字段；`references/RULEBOOK.md` 说明优先级、冲突边界、精度、维护方法和限制。Case 可通过顶层 `rules` 按稳定 ID 覆盖或新增同名规则，因此换一套列名、指标或单位不必改执行器。单位 alias 按维度作用域解析，支持 SI 前缀的显式复合单位、Unicode µ/μ 与上下标。处理顺序为字段映射、缺失、属性/类型归一、数字/区间解析、显式单位转换、异常、上下文安全候选、事务渲染与九个 gates。

类别使用 canonical/allowed-values 映射，布尔值输出 JSON boolean；`≈`、`<`、`>`、`≤` 等限定符保留并复核。表头默认单位按值后缀、独立单位列、表头默认值的次序回退；能量、ks/ms 与 MPa 均由显式规则换算。重复键以 source_id 或来源路径界定来源身份；有 experiment_id 时允许识别同一实验的跨文件候选，无 source_id 的跨文件记录仍不会错并。重复输入 ID 进入复核；只有实体明确时才报告同上下文值冲突，不自动裁决。

输出包括 `cleaned_rows.csv/json`、`change_records.json`、`review_queue.json`、`quality_gates.json`、`quality_report.md` 和 `result.json`。CSV、Markdown、JSON 来自同一最终结果对象。`result.json` 覆盖原 output_contract 顶层字段，并严格检查 object/array/string/boolean/integer/number 类型；未知字段为 null 且 unresolved。`fields` 与 `required_fields` 同时出现时取并集。除标准字段外，实际产物路径、异常、错误、partial/success、未解析字段清单和案例输入 SHA-256 均可按契约输出。来源文件记录 SHA-256 和编码，结果含 `source_coverage`。脚本启动先写 honest partial，最终任何 gate 失败或输入/契约错误均非零退出。

R3 保留上述主流程，针对失败复现修复五个输入与契约边界：等价单位 alias 不再误报冲突；未映射属性的明确数值字面量恢复数字解析；普通 TXT 不再伪作表格行；独立 JSON 材料与根案例共同读取且不并入其他案例入口；组合契约不再遗漏 `required_fields`。

R4 不重写主流程，新增六类有失败反例的适配：扩展 JSON 容器与列表行、表头默认单位、同实验跨文件重复候选、产物/状态/指纹契约字段、能量与 ks/ms/MPa 规则，以及未知实体不产生同上下文值冲突假阳性。

# 好效果

不声称正式测评分数或相对基础 Agent 的官方增益；本提交只报告可复现的合成实测。

首组夹具实际执行：8 个 JSON/CSV/制表符 TXT 合成输入行全部保留，9 个 gates 全过，退出码 0，生成 34 条 change records 和 8 条 unresolved review items。关键复算包括 `25 °C = 298.15 K`、`5 % = 0.05 fraction`、`20–30 °C = [293.15,303.15] K`；区间没有中点，未知单位没有转换，缺值没有插补，`120 %` 转为 1.2 后保留并标越界。

R2 夹具实际执行：12 行全部保留，9/9 gates 通过，32 条 change records、7 条 unresolved review items。新增验证了 case 自定义规则、`2 μg/L = 0.002 mg/L`、`250 mg = 0.00025 kg`、负温度区间、Unicode 摩尔能量、类别/布尔类型、限定符、等价单位重复候选，以及 integer/object output_contract。编码回退、跨文件防错并、重复输入 ID、同上下文值冲突和非法规则均有失败或复核断言。

R3 先在未修复代码上复现 5/5 失败，再实施针对性修复；完整回归 24/24 通过。新增测试覆盖 `25 °C` 与单位列 `C` 的等价换算、未知属性的 `12 furlong` 数字解析及未知单位阻断、普通说明文本不增加行、独立 JSON 材料共读，以及 `fields + required_fields` 契约并集。

R4 的五个新适配测试和未知实体反例均先失败，再完成修复；另补 honest partial 契约故障路径。完整回归 31/31 通过，三组示例重复运行逐字节一致。R4 示例保留 8/8 行，包含 `1 ks = 1000 s`、`0.05 kJ = 50 J`、`1 eV = 0.0000000000000000001602176634 J`、`250 ms = 0.25 s` 和 `2 MPa = 2000000 Pa`；列表行原值保持 JSON 数组，同实验跨文件候选只标记不合并，新增契约字段均取实际运行产物或状态。以上数字只证明合成夹具上的可运行性和既定 postconditions，不代表正式隐藏案例成绩。限制是规则表仍不覆盖所有学科、误差棒/复杂表格和带不确定度数值；context 文本不做主值式单位换算；科学冲突必须保留并人工复核。
