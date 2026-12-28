# 好任务

科研文献抽取结果常见的风险不只是“数值没换算”，还包括列名漂移、属性同义、区间被压成中点、缺值被填零、未知单位被猜测，以及不同实验条件被重复检测错误合并。下游统计需要的是可机读、可复算、能回到原行的数据产品，而不只是一个看起来整齐的表格。

本作品选择“事务式质量门与下游契约渲染”这一明确子场景：对已有结构化记录做确定性标准化，保留全部行和原值，让每处变化有规则编号和公式，并以机器门阻止行丢失、raw 篡改、换算错误、跨上下文合并、CSV/JSON 分叉、契约缺字段和 artifact 不可校验。它不复刻通用 lineage，也不承担上游 PDF 证据抽取。

# 好作品

入口是 `SKILL.md`，执行器是 `scripts/render.py`，仅使用 Python 3 标准库。默认读取 `/input/case.json` 和 `/input/task.md`，在 `/app/work` 工作并写入 `/app/output`；支持嵌套 `rows` / `records` 与 CSV/制表符 TXT 共同发现，也支持显式 CLI 覆盖路径。重复 JSON 键、空列名和重复表格列会被明确拒绝，避免静默丢失字段。

独立 `references/rules.json` 维护字段、属性、单位、missing tokens 和重复 core/context 字段；`references/RULEBOOK.md` 说明优先级、冲突边界、精度、维护方法和限制。处理顺序为字段映射、缺失、属性归一、数字/区间解析、显式单位转换、异常、上下文安全候选、事务渲染与 gates。

输出包括 `cleaned_rows.csv/json`、`change_records.json`、`review_queue.json`、`quality_gates.json`、`quality_report.md` 和 `result.json`。CSV、Markdown、JSON 来自同一最终结果对象。`result.json` 覆盖原 output_contract 顶层字段并适配 dict/list/string；未知字段为 null 且 unresolved。脚本启动先写 honest partial，最终任何 gate 失败或输入/契约错误均非零退出。

本最终版额外修复了提交资源预检问题：表格资源统一使用 CSV 或制表符 `.txt`，变更记录改为 `change_records.json` JSON 数组；包内不含 `.tsv`、`.jsonl`、`.log`、`.xml`、二进制或符号链接。重复 JSON 键、空列名和重复表格列会明确失败并写出 honest partial。

# 好效果

不声称正式测评分数或相对基础 Agent 的官方增益；本提交只报告可复现的合成实测。

对 `examples/input` 实际执行 `examples/EXAMPLE.md` 中命令：8 个 JSON/CSV/制表符 TXT 合成输入行全部保留，7 个 gates 全过，退出码 0，生成 34 条 change records 和 8 条 unresolved review items。关键复算包括 `25 °C = 298.15 K`、`5 % = 0.05 fraction`、`20–30 °C = [293.15, 303.15] K`；区间没有中点，未知单位没有转换，缺值没有插补，`120 %` 转为 1.2 后保留并标越界。精确重复候选仍保留两行，same-core-different-context 三行未合并。未知字段进入复核，CSV/JSON 逐单元格一致，全部六个非自身 artifacts 有 SHA-256。

这些数字证明合成夹具上的可运行性和既定 postconditions，不代表正式隐藏案例成绩。主要限制是规则表覆盖范围有限、context 文本不做主值式单位换算、不支持误差棒/约数等复杂语义，以及不能自动裁决科学冲突；这些情况应保留、标记并交由人工复核。

最终版回归共 10 项：7 项输入/资源策略测试与 3 项 CLI 端到端测试全部通过；合成示例连续两次运行的 7 个产物逐字节一致。失败先行记录见工作区 `validation/before-fix-tests.txt`，修复后记录见 `validation/full-regression.txt` 与 `validation/determinism.txt`。
