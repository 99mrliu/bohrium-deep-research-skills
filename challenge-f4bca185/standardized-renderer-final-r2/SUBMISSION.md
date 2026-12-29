# 好任务

科研文献抽取结果常见的风险不只是“数值没换算”，还包括列名漂移、属性同义、单位维度混淆、区间被压成中点、缺值被填零、类别/布尔值类型不一致，以及不同实验条件或不同来源文件被重复检测错误合并。下游统计需要可机读、可复算、能回到原行的数据产品，而不只是看起来整齐的表格。

本作品选择“规则驱动的清洗与事务式质量门”这一明确子场景：对已有结构化记录做确定性标准化，保留全部行和原值，让每处变化有规则编号和公式，并以机器门阻止行丢失、raw 篡改、换算错误、跨上下文合并、CSV/JSON 分叉、契约缺字段或错类型、规则库无效、来源覆盖缺失和 artifact 不可校验。它不复刻通用 lineage，也不承担上游 PDF 证据抽取或科学冲突裁决。

# 好作品

入口是 `SKILL.md`，执行器是 `scripts/render.py`，仅使用 Python 3 标准库。默认读取 `/input/case.json` 和 `/input/task.md`，在 `/app/work` 工作并写入 `/app/output`；支持嵌套 `rows` / `records` 与 CSV/制表符 TXT 共同发现，也支持显式 CLI 覆盖路径。重复 JSON 键、空列名和重复表格列会被明确拒绝；输出和工作目录不会作为材料重复读取。UTF-8 优先，UTF-16 BOM/GB18030/CP1252 只作无损回退并显式复核。

独立 `references/rules.json` 维护字段、属性、类型、单位、missing tokens 和重复 core/context 字段；`references/RULEBOOK.md` 说明优先级、冲突边界、精度、维护方法和限制。Case 可通过顶层 `rules` 按稳定 ID 覆盖或新增同名规则，因此换一套列名、指标或单位不必改执行器。单位 alias 按维度作用域解析，支持 SI 前缀的显式复合单位、Unicode µ/μ 与上下标。处理顺序为字段映射、缺失、属性/类型归一、数字/区间解析、显式单位转换、异常、上下文安全候选、事务渲染与九个 gates。

类别使用 canonical/allowed-values 映射，布尔值输出 JSON boolean；`≈`、`<`、`>`、`≤` 等限定符保留并复核。重复键包含来源文件、实验、样本和重复号，跨文件无 source_id 的记录不会错并；重复输入 ID 与同上下文不同值进入复核但不自动裁决。

输出包括 `cleaned_rows.csv/json`、`change_records.json`、`review_queue.json`、`quality_gates.json`、`quality_report.md` 和 `result.json`。CSV、Markdown、JSON 来自同一最终结果对象。`result.json` 覆盖原 output_contract 顶层字段，并严格检查 object/array/string/boolean/integer/number 类型；未知字段为 null 且 unresolved。来源文件记录 SHA-256 和编码，结果含 `source_coverage`。脚本启动先写 honest partial，最终任何 gate 失败或输入/契约错误均非零退出。

# 好效果

不声称正式测评分数或相对基础 Agent 的官方增益；本提交只报告可复现的合成实测。

首组夹具实际执行：8 个 JSON/CSV/制表符 TXT 合成输入行全部保留，9 个 gates 全过，退出码 0，生成 34 条 change records 和 8 条 unresolved review items。关键复算包括 `25 °C = 298.15 K`、`5 % = 0.05 fraction`、`20–30 °C = [293.15,303.15] K`；区间没有中点，未知单位没有转换，缺值没有插补，`120 %` 转为 1.2 后保留并标越界。

R2 夹具实际执行：12 行全部保留，9/9 gates 通过，32 条 change records、7 条 unresolved review items。新增验证了 case 自定义规则、`2 μg/L = 0.002 mg/L`、`250 mg = 0.00025 kg`、负温度区间、Unicode 摩尔能量、类别/布尔类型、限定符、等价单位重复候选，以及 integer/object output_contract。编码回退、跨文件防错并、重复输入 ID、同上下文值冲突和非法规则均有失败或复核断言。

两组同路径连续重跑均得到 7 个逐字节一致产物。完整回归 19/19 通过。以上数字证明合成夹具上的可运行性和既定 postconditions，不代表正式隐藏案例成绩。限制是规则表仍不覆盖所有学科、误差棒/复杂表格和带不确定度数值；context 文本不做主值式单位换算；科学冲突必须保留并人工复核。
